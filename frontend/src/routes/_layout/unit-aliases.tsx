import { Badge, Button, HStack, Input, Text } from "@chakra-ui/react"
import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useState } from "react"

import {
  type AliasResolution,
  PackTypeService,
  type UnitAliasPublic,
  UnitAliasService,
  UnitService,
} from "@/client"
import ResourcePage from "@/components/Resource/ResourcePage"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/unit-aliases")({
  component: UnitAliases,
})

function TestText() {
  const [text, setText] = useState("")
  const [result, setResult] = useState<AliasResolution | null>(null)
  return (
    <HStack>
      <Input
        placeholder='Test text, e.g. "50 lbs bag"'
        value={text}
        onChange={(e) => setText(e.target.value)}
        maxW="240px"
        bg="bg.panel"
      />
      <Button
        variant="outline"
        onClick={async () =>
          setResult(await UnitAliasService.resolveText({ text }))
        }
        disabled={!text.trim()}
      >
        Test
      </Button>
      {result &&
        (result.resolved ? (
          <Badge colorPalette="sage">
            {result.pack_type_code}
            {result.unit_code
              ? ` · ${
                  result.inner_count && result.inner_count > 1
                    ? `${result.inner_count} × `
                    : ""
                }${Number(result.inner_qty)} ${result.unit_code}`
              : ""}
          </Badge>
        ) : (
          <Badge colorPalette="red">{result.message}</Badge>
        ))}
    </HStack>
  )
}

function UnitAliases() {
  const { can } = usePermissions()
  const { data: units } = useQuery({
    queryKey: ["units", "all"],
    queryFn: () => UnitService.readUnits({ limit: 500 }),
  })
  const { data: packs } = useQuery({
    queryKey: ["pack-types", "all"],
    queryFn: () => PackTypeService.readPackTypes({ limit: 500 }),
  })
  const unitName = new Map(units?.data.map((u) => [u.id, u.code]))
  const packName = new Map(packs?.data.map((p) => [p.id, p.code]))
  const options = [
    ...(units?.data ?? []).map((u) => ({
      value: `unit:${u.id}`,
      label: `Unit: ${u.code}`,
    })),
    ...(packs?.data ?? []).map((p) => ({
      value: `pack:${p.id}`,
      label: `Pack type: ${p.code}`,
    })),
  ]
  const toTarget = (body: Record<string, unknown>) => {
    const [kind, id] = String(body.target ?? "").split(":")
    const { target: _t, ...rest } = body
    return {
      ...rest,
      unit_id: kind === "unit" ? id : null,
      pack_type_id: kind === "pack" ? id : null,
    }
  }
  return (
    <ResourcePage<UnitAliasPublic>
      title="Unit Aliases"
      description="How free-text units from spreadsheets map to units and pack types (e.g. lbs → lb, cs → case)."
      queryKey="unit-aliases"
      noun="Alias"
      defaultSort="alias"
      fetchPage={(p) => UnitAliasService.readUnitAliases({ ...p })}
      rowId={(r) => r.id}
      isActive={(r) => r.is_active}
      canWrite={can("master_data:write")}
      toolbar={<TestText />}
      columns={[
        {
          header: "Alias",
          render: (r) => <Text fontWeight="medium">{r.alias}</Text>,
          sortKey: "alias",
        },
        {
          header: "Means",
          render: (r) =>
            r.unit_id
              ? `Unit: ${unitName.get(r.unit_id) ?? "…"}`
              : `Pack type: ${packName.get(r.pack_type_id ?? "") ?? "…"}`,
        },
      ]}
      fields={[
        { name: "alias", label: "Alias text", required: true },
        {
          name: "target",
          label: "Means",
          type: "select",
          required: true,
          options,
        },
      ]}
      defaults={{ alias: "", target: "" }}
      toValues={(r) => ({
        alias: r.alias,
        target: r.unit_id ? `unit:${r.unit_id}` : `pack:${r.pack_type_id}`,
      })}
      create={(body) =>
        UnitAliasService.createUnitAlias({
          requestBody: toTarget(body) as never,
        })
      }
      update={(r, body) =>
        UnitAliasService.updateUnitAlias({
          id: r.id,
          requestBody: toTarget(body) as never,
        })
      }
      deactivate={(r) => UnitAliasService.deactivateUnitAlias({ id: r.id })}
      activate={(r) => UnitAliasService.activateUnitAlias({ id: r.id })}
    />
  )
}
