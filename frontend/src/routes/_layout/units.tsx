import { Text, VStack } from "@chakra-ui/react"
import { createFileRoute } from "@tanstack/react-router"

import { type UnitPublic, UnitService } from "@/client"
import { useConfirm } from "@/components/Resource/ConfirmDialog"
import type { FieldDef } from "@/components/Resource/ResourceFormDialog"
import ResourcePage from "@/components/Resource/ResourcePage"
import { trimDecimal } from "@/components/Resource/format"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/units")({ component: Units })

const BASE = { mass: "g", volume: "ml", count: "piece" } as const

const fields: FieldDef[] = [
  {
    name: "code",
    label: "Code",
    required: true,
    placeholder: "e.g. lb, case-12, tub",
  },
  { name: "name", label: "Name", required: true },
  {
    name: "dimension",
    label: "Measures",
    type: "select",
    required: true,
    createOnly: true,
    options: [
      { value: "mass", label: "Weight (base: g)" },
      { value: "volume", label: "Volume (base: ml)" },
      { value: "count", label: "Count (base: piece)" },
    ],
  },
  {
    name: "factor_to_base",
    label: "Equals how many base units",
    type: "number",
    required: true,
    help: "e.g. 1 lb = 453.59237 g",
  },
]

function Units() {
  const { can } = usePermissions()
  const [confirmDialog, confirm] = useConfirm()
  return (
    <>
      <ResourcePage<UnitPublic>
        title="Units"
        description="Units used in recipes and supplier packs. g, ml and piece are the base units and can't be changed."
        queryKey="units"
        noun="Unit"
        defaultSort="code"
        fetchPage={(p) => UnitService.readUnits({ ...p })}
        rowId={(u) => u.id}
        isActive={(u) => u.is_active}
        canWrite={can("master_data:write")}
        locked={(u) => (u.is_system ? "Base unit: can't be changed" : null)}
        columns={[
          {
            header: "Code",
            render: (u) => <Text fontWeight="medium">{u.code}</Text>,
            sortKey: "code",
          },
          { header: "Name", render: (u) => u.name, sortKey: "name" },
          {
            header: "Measures",
            render: (u) => u.dimension,
            sortKey: "dimension",
          },
          {
            header: "Equals",
            render: (u) =>
              `${trimDecimal(u.factor_to_base)} ${BASE[u.dimension]}`,
            sortKey: "factor_to_base",
          },
        ]}
        fields={fields}
        defaults={{ code: "", name: "", dimension: "", factor_to_base: "" }}
        toValues={(u) => ({
          code: u.code,
          name: u.name,
          dimension: u.dimension,
          factor_to_base: trimDecimal(u.factor_to_base),
        })}
        create={(body) =>
          UnitService.createUnit({ requestBody: body as never })
        }
        update={async (u, body) => {
          const factorChanged =
            body.factor_to_base !== undefined &&
            Number(body.factor_to_base) !== Number(u.factor_to_base)
          if (factorChanged) {
            const affected = await UnitService.previewUnitChange({
              id: u.id,
              requestBody: { factor_to_base: body.factor_to_base as string },
            })
            if (affected.length > 0) {
              const ok = await confirm({
                title: "This changes supplier packs",
                confirmLabel: "Save and recalculate",
                body: (
                  <VStack align="stretch" gap={1}>
                    <Text mb={2}>
                      Pack contents will be recalculated for {affected.length}{" "}
                      supplier item(s). Past orders keep their original values.
                    </Text>
                    {affected.slice(0, 8).map((a) => (
                      <Text key={a.supplier_item_id} fontSize="sm">
                        {a.item_code} {a.item_name}:{" "}
                        {trimDecimal(a.old_pack_qty_base)} →{" "}
                        {trimDecimal(a.new_pack_qty_base)}
                      </Text>
                    ))}
                    {affected.length > 8 && (
                      <Text fontSize="sm">…and {affected.length - 8} more</Text>
                    )}
                  </VStack>
                ),
              })
              if (!ok) throw { body: { detail: "Not saved" } }
            }
          }
          return UnitService.updateUnit({
            id: u.id,
            requestBody: body as never,
          })
        }}
        deactivate={(u) => UnitService.deactivateUnit({ id: u.id })}
        activate={(u) => UnitService.activateUnit({ id: u.id })}
      />
      {confirmDialog}
    </>
  )
}
