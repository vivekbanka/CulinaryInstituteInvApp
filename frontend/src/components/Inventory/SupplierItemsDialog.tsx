import {
  Badge,
  Box,
  Button,
  HStack,
  Table,
  Text,
  VStack,
} from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { useMemo, useState } from "react"

import {
  type InventoryItemPublic,
  InventoryItemService,
  PackTypeService,
  type SupplierItemPublic,
  SupplierService,
  UnitService,
} from "@/client"
import ResourceFormDialog, {
  type FieldDef,
  type FormValues,
  toBody,
} from "@/components/Resource/ResourceFormDialog"
import { apiErrorMessage } from "@/components/Resource/apiError"
import {
  formatQty,
  localToday,
  trimDecimal,
} from "@/components/Resource/format"
import {
  DialogBody,
  DialogCloseTrigger,
  DialogContent,
  DialogHeader,
  DialogRoot,
  DialogTitle,
} from "@/components/ui/dialog"
import useCustomToast from "@/hooks/useCustomToast"
import usePermissions from "@/hooks/usePermissions"

const DIM_BASE = { mass: "g", volume: "ml", count: "piece" } as const

function PriceHistory({
  si,
  canWrite,
}: { si: SupplierItemPublic; canWrite: boolean }) {
  const queryClient = useQueryClient()
  const [adding, setAdding] = useState(false)
  const { data } = useQuery({
    queryKey: ["prices", si.id],
    queryFn: () => InventoryItemService.readPrices({ id: si.id }),
  })
  const fields: FieldDef[] = [
    {
      name: "unit_price",
      label: "Price per pack",
      type: "number",
      required: true,
      min: 0,
    },
    {
      name: "effective_from",
      label: "Starts on",
      type: "date",
      required: true,
      help: "The current price ends on this date. Past prices are kept.",
    },
  ]
  return (
    <Box bg="bg.subtle" p={3} borderRadius="sm">
      <HStack justify="space-between" mb={2}>
        <Text fontWeight="semibold" fontSize="sm">
          Price history
        </Text>
        {canWrite && (
          <Button size="xs" onClick={() => setAdding(true)}>
            Add new price
          </Button>
        )}
      </HStack>
      {(data?.data.length ?? 0) === 0 ? (
        <Text fontSize="sm" color="fg.muted">
          No prices yet.
        </Text>
      ) : (
        <Table.Root size="sm">
          <Table.Body>
            {data?.data.map((p) => (
              <Table.Row key={p.id}>
                <Table.Cell>${Number(p.unit_price).toFixed(2)}</Table.Cell>
                <Table.Cell>
                  {p.effective_from} → {p.effective_to ?? "current"}
                </Table.Cell>
                <Table.Cell>
                  {p.effective_to ? (
                    ""
                  ) : p.effective_from > localToday() ? (
                    <Badge colorPalette="gold">Scheduled</Badge>
                  ) : (
                    <Badge colorPalette="sage">Current</Badge>
                  )}
                </Table.Cell>
              </Table.Row>
            ))}
          </Table.Body>
        </Table.Root>
      )}
      <ResourceFormDialog
        open={adding}
        onOpenChange={setAdding}
        title="Add new price"
        fields={fields}
        initial={{ unit_price: "", effective_from: localToday() }}
        mode="create"
        onSubmit={async (v) => {
          await InventoryItemService.createPrice({
            id: si.id,
            requestBody: v as never,
          })
          queryClient.invalidateQueries({ queryKey: ["prices", si.id] })
          queryClient.invalidateQueries({
            queryKey: ["supplier-items", si.item_id],
          })
        }}
      />
    </Box>
  )
}

export default function SupplierItemsDialog({
  item,
  onClose,
}: { item: InventoryItemPublic | null; onClose: () => void }) {
  const { can } = usePermissions()
  const canWrite = can("master_data:write")
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const [form, setForm] = useState<{
    mode: "create" | "edit"
    row?: SupplierItemPublic
  } | null>(null)
  const [openPrices, setOpenPrices] = useState<string | null>(null)

  const { data } = useQuery({
    queryKey: ["supplier-items", item?.id],
    queryFn: () =>
      InventoryItemService.readItemSupplierItems({
        id: item!.id,
        includeInactive: true,
      }),
    enabled: !!item,
  })
  const { data: suppliers } = useQuery({
    queryKey: ["suppliers", "all"],
    queryFn: () => SupplierService.readSuppliers({ limit: 500 }),
    enabled: !!item,
  })
  const { data: units } = useQuery({
    queryKey: ["units", "all"],
    queryFn: () => UnitService.readUnits({ limit: 500 }),
    enabled: !!item,
  })
  const { data: packs } = useQuery({
    queryKey: ["pack-types", "all"],
    queryFn: () => PackTypeService.readPackTypes({ limit: 500 }),
    enabled: !!item,
  })
  const supplierName = new Map(
    suppliers?.data.map((s) => [
      s.supplier_id,
      s.code ? `${s.code} · ${s.supplier_name}` : s.supplier_name,
    ]),
  )
  const unitById = new Map(units?.data.map((u) => [u.id, u]))

  // biome-ignore lint/correctness/useExhaustiveDependencies: supplierName is derived from suppliers, which is listed
  const fields: FieldDef[] = useMemo(
    () => [
      {
        name: "supplier_id",
        label: "Supplier",
        type: "select",
        required: true,
        createOnly: true,
        options: suppliers?.data.map((s) => ({
          value: s.supplier_id,
          label: supplierName.get(s.supplier_id) ?? s.supplier_name,
        })),
      },
      {
        name: "supplier_sku",
        label: "Supplier item code",
        placeholder: "e.g. 155135-1",
      },
      {
        name: "priority",
        label: "Priority",
        type: "select",
        required: true,
        options: [
          { value: "1", label: "1 – first choice" },
          { value: "2", label: "2 – backup" },
        ],
      },
      {
        name: "pack_type_id",
        label: "Pack type",
        type: "select",
        required: true,
        options: packs?.data.map((p) => ({ value: p.id, label: p.name })),
      },
      {
        name: "inner_count",
        label: "Inner count",
        type: "number",
        required: true,
        min: 1,
        step: "1",
        help: "e.g. 12 for a case of 12 × 3 oz",
      },
      {
        name: "inner_qty",
        label: "Quantity each",
        type: "number",
        required: true,
      },
      {
        name: "inner_unit_id",
        label: "Unit",
        type: "select",
        required: true,
        options: units?.data.map((u) => ({
          value: u.id,
          label: `${u.code} (${u.name})`,
        })),
      },
      {
        name: "min_order_packs",
        label: "Minimum order (packs)",
        type: "number",
        required: true,
      },
      {
        name: "order_increment",
        label: "Order step (packs)",
        type: "number",
        required: true,
        help: "e.g. 0.5 for meat sold by the half pound",
      },
      {
        name: "pack_label",
        label: "Label on orders",
        placeholder: "Leave empty to generate, e.g. case 12 × 3 oz",
      },
      // eslint-disable-next-line react-hooks/exhaustive-deps
    ],
    [suppliers, units, packs],
  )

  const preview = (v: FormValues) => {
    const unit = unitById.get(v.inner_unit_id)
    const count = Number(v.inner_count || 0)
    const qty = Number(v.inner_qty || 0)
    if (!unit || !count || !qty || !item) return null
    const base = item.base_unit_code ?? ""
    const sameDim = DIM_BASE[unit.dimension] === base
    if (!sameDim && unit.dimension === "count")
      return "This unit measures count, but the item is measured by weight or volume."
    const factor = Number(unit.factor_to_base)
    const density = Number(item.density_g_per_ml ?? 1)
    let total = count * qty * factor
    if (!sameDim) total = base === "g" ? total * density : total / density
    return `One pack ≈ ${formatQty(
      total,
      base,
    )} (server calculates the exact amount)`
  }

  const initial: FormValues =
    form?.mode === "edit" && form.row
      ? {
          supplier_id: form.row.supplier_id,
          supplier_sku: form.row.supplier_sku ?? "",
          priority: String(form.row.priority),
          pack_type_id: form.row.pack_type_id,
          inner_count: String(form.row.inner_count),
          inner_qty: trimDecimal(form.row.inner_qty),
          inner_unit_id: form.row.inner_unit_id,
          min_order_packs: trimDecimal(form.row.min_order_packs),
          order_increment: trimDecimal(form.row.order_increment),
          pack_label: form.row.pack_label ?? "",
        }
      : {
          supplier_id: "",
          supplier_sku: "",
          priority: "1",
          pack_type_id: "",
          inner_count: "1",
          inner_qty: "",
          inner_unit_id: "",
          min_order_packs: "1",
          order_increment: "1",
          pack_label: "",
        }

  const refresh = () =>
    queryClient.invalidateQueries({ queryKey: ["supplier-items", item?.id] })

  return (
    <DialogRoot
      open={!!item}
      onOpenChange={({ open }) => !open && onClose()}
      size="xl"
      placement="center"
      scrollBehavior="inside"
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Suppliers & prices: {item?.name}</DialogTitle>
        </DialogHeader>
        <DialogBody>
          <HStack justify="space-between" mb={3}>
            <Text color="fg.muted" fontSize="sm">
              Base unit: {item?.base_unit_code}. Packs convert recipe quantities
              into what we order.
            </Text>
            {canWrite && (
              <Button size="sm" onClick={() => setForm({ mode: "create" })}>
                Add supplier
              </Button>
            )}
          </HStack>
          <VStack align="stretch" gap={3}>
            {(data?.data.length ?? 0) === 0 && (
              <Text color="fg.muted">No suppliers linked yet.</Text>
            )}
            {data?.data.map((si) => (
              <Box
                key={si.id}
                borderWidth="1px"
                borderColor="border"
                borderRadius="md"
                p={3}
                bg="bg.panel"
                opacity={si.is_active ? 1 : 0.6}
              >
                <HStack justify="space-between" wrap="wrap" gap={2}>
                  <VStack align="start" gap={0}>
                    <HStack>
                      <Text fontWeight="semibold">
                        {supplierName.get(si.supplier_id) ?? "Supplier"}
                      </Text>
                      <Badge
                        colorPalette={si.priority === 1 ? "brand" : "gray"}
                      >
                        {si.priority === 1 ? "First choice" : "Backup"}
                      </Badge>
                      {!si.is_active && <Badge>Inactive</Badge>}
                    </HStack>
                    <Text fontSize="sm" color="fg.muted">
                      {si.pack_label ?? si.pack_display} ·{" "}
                      {formatQty(si.pack_qty_base, item?.base_unit_code)} per
                      pack
                      {si.supplier_sku ? ` · code ${si.supplier_sku}` : ""}
                      {Number(si.min_order_packs) !== 1
                        ? ` · min ${trimDecimal(si.min_order_packs)}`
                        : ""}
                      {Number(si.order_increment) !== 1
                        ? ` · step ${trimDecimal(si.order_increment)}`
                        : ""}
                    </Text>
                  </VStack>
                  <HStack>
                    <Text fontWeight="semibold">
                      {si.current_price
                        ? `$${Number(si.current_price).toFixed(2)}`
                        : "No price"}
                    </Text>
                    <Button
                      size="xs"
                      variant="ghost"
                      onClick={() =>
                        setOpenPrices(openPrices === si.id ? null : si.id)
                      }
                    >
                      Prices
                    </Button>
                    {canWrite && (
                      <Button
                        size="xs"
                        variant="ghost"
                        onClick={() => setForm({ mode: "edit", row: si })}
                      >
                        Edit
                      </Button>
                    )}
                    {canWrite && (
                      <Button
                        size="xs"
                        variant="ghost"
                        colorPalette={si.is_active ? "red" : "sage"}
                        onClick={async () => {
                          try {
                            await (si.is_active
                              ? InventoryItemService.deactivateSupplierItem({
                                  id: si.id,
                                })
                              : InventoryItemService.activateSupplierItem({
                                  id: si.id,
                                }))
                            refresh()
                          } catch (err) {
                            showErrorToast(apiErrorMessage(err))
                          }
                        }}
                      >
                        {si.is_active ? "Deactivate" : "Activate"}
                      </Button>
                    )}
                  </HStack>
                </HStack>
                {openPrices === si.id && (
                  <Box mt={3}>
                    <PriceHistory si={si} canWrite={can("prices:write")} />
                  </Box>
                )}
              </Box>
            ))}
          </VStack>
        </DialogBody>
        <DialogCloseTrigger />
        <ResourceFormDialog
          open={!!form}
          onOpenChange={(open) => !open && setForm(null)}
          title={form?.mode === "edit" ? "Edit supplier pack" : "Add supplier"}
          fields={fields}
          initial={initial}
          mode={form?.mode ?? "create"}
          footerNote={preview}
          onSubmit={async (values) => {
            const body = toBody(values, fields, form?.mode ?? "create")
            body.priority = Number(values.priority)
            body.inner_count = Number(values.inner_count)
            if (form?.mode === "edit" && form.row)
              await InventoryItemService.updateSupplierItem({
                id: form.row.id,
                requestBody: body as never,
              })
            else
              await InventoryItemService.createSupplierItem({
                id: item!.id,
                requestBody: body as never,
              })
            showSuccessToast("Supplier pack saved.")
            refresh()
          }}
        />
      </DialogContent>
    </DialogRoot>
  )
}
