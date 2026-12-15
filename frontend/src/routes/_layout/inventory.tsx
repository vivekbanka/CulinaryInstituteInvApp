import { Button, Text } from "@chakra-ui/react"
import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useState } from "react"

import {
  type InventoryItemPublic,
  InventoryItemService,
  ItemSubCategoryService,
  UnitService,
} from "@/client"
import ItemLevelsDialog, {
  levelsLabel,
} from "@/components/Inventory/ItemLevelsDialog"
import SupplierItemsDialog from "@/components/Inventory/SupplierItemsDialog"
import ResourcePage from "@/components/Resource/ResourcePage"
import { trimDecimal } from "@/components/Resource/format"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/inventory")({
  component: Inventory,
})

function Inventory() {
  const { can } = usePermissions()
  const [open, setOpen] = useState<InventoryItemPublic | null>(null)
  const [levelsFor, setLevelsFor] = useState<InventoryItemPublic | null>(null)
  const { data: units } = useQuery({
    queryKey: ["units", "all"],
    queryFn: () => UnitService.readUnits({ limit: 500 }),
  })
  const { data: subs } = useQuery({
    queryKey: ["subcategories", "all"],
    queryFn: () => ItemSubCategoryService.readItemSubcategories({ limit: 500 }),
  })
  const baseUnits = (units?.data ?? []).filter((u) => u.is_system)
  const subName = new Map(
    subs?.data.map((s) => [s.item_subcategory_id, s.item_subcategory_name]),
  )
  return (
    <>
      <ResourcePage<InventoryItemPublic>
        title="Inventory Items"
        description="Ingredients and supplies. Quantities are kept in the base unit (g, ml or piece)."
        queryKey="inventory-items"
        noun="Item"
        defaultSort="name"
        fetchPage={(p) => InventoryItemService.readInventoryItems({ ...p })}
        rowId={(r) => r.id}
        isActive={(r) => r.is_active}
        canWrite={can("master_data:write")}
        rowActions={(r) => (
          <>
            <Button size="xs" variant="outline" onClick={() => setLevelsFor(r)}>
              Levels
            </Button>
            <Button size="xs" variant="outline" onClick={() => setOpen(r)}>
              Suppliers & prices
            </Button>
          </>
        )}
        columns={[
          {
            header: "Code",
            render: (r) => <Text fontWeight="medium">{r.code}</Text>,
            sortKey: "code",
          },
          { header: "Name", render: (r) => r.name, sortKey: "name" },
          {
            header: "Subcategory",
            render: (r) => subName.get(r.item_subcategory_id ?? "") ?? "–",
          },
          { header: "Base unit", render: (r) => r.base_unit_code },
          { header: "Levels", render: (r) => levelsLabel(r.levels) },
          {
            header: "Density",
            render: (r) =>
              r.density_g_per_ml
                ? `${trimDecimal(r.density_g_per_ml)} g/ml`
                : "–",
          },
        ]}
        fields={[
          { name: "code", label: "Code", required: true, createOnly: true },
          { name: "name", label: "Name", required: true },
          { name: "description", label: "Description", type: "textarea" },
          {
            name: "item_subcategory_id",
            label: "Subcategory",
            type: "select",
            options: subs?.data.map((s) => ({
              value: s.item_subcategory_id,
              label: s.item_subcategory_name,
            })),
          },
          {
            name: "base_unit_id",
            label: "Base unit",
            type: "select",
            required: true,
            createOnly: true,
            options: baseUnits.map((u) => ({
              value: u.id,
              label: `${u.code} (${u.dimension})`,
            })),
            help: "Can't be changed later",
          },
          {
            name: "density_g_per_ml",
            label: "Density (g per ml)",
            type: "number",
            help: "Only for liquids bought by volume but used by weight (oil ≈ 0.92). Empty = 1.",
          },
        ]}
        defaults={{
          code: "",
          name: "",
          description: "",
          item_subcategory_id: "",
          base_unit_id: "",
          density_g_per_ml: "",
        }}
        toValues={(r) => ({
          code: r.code,
          name: r.name,
          description: r.description ?? "",
          item_subcategory_id: r.item_subcategory_id ?? "",
          base_unit_id: r.base_unit_id,
          density_g_per_ml: trimDecimal(r.density_g_per_ml),
        })}
        create={(body) =>
          InventoryItemService.createInventoryItem({
            requestBody: body as never,
          })
        }
        update={(r, body) =>
          InventoryItemService.updateInventoryItem({
            id: r.id,
            requestBody: body as never,
          })
        }
        deactivate={(r) =>
          InventoryItemService.deactivateInventoryItem({ id: r.id })
        }
        activate={(r) =>
          InventoryItemService.activateInventoryItem({ id: r.id })
        }
      />
      <SupplierItemsDialog item={open} onClose={() => setOpen(null)} />
      <ItemLevelsDialog
        item={levelsFor}
        canWrite={can("master_data:write") || can("academic:write")}
        onClose={() => setLevelsFor(null)}
      />
    </>
  )
}
