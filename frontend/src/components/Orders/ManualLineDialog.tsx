import { useQuery } from "@tanstack/react-query"
import { useMemo } from "react"

import { type InventoryItemPublic, UnitService } from "@/client"
import ResourceFormDialog from "@/components/Resource/ResourceFormDialog"

const ALLOWED: Record<string, string[]> = {
  mass: ["mass", "volume"],
  volume: ["volume", "mass"],
  count: ["count"],
}

/** Quantity, unit and note for an item added by hand (whole class, not per student). */
export default function ManualLineDialog({
  item,
  description = "Quantity for the whole class this week.",
  onClose,
  onSave,
}: {
  item: InventoryItemPublic | null
  description?: string
  onClose: () => void
  onSave: (body: {
    qty: string
    unit_id: string
    note: string | null
  }) => Promise<unknown>
}) {
  const { data } = useQuery({
    queryKey: ["units", "all"],
    queryFn: () => UnitService.readUnits({ limit: 500 }),
    staleTime: 5 * 60 * 1000,
  })
  const units = data?.data ?? []
  const base = units.find((u) => u.code === item?.base_unit_code)
  const options = units
    .filter((u) => !base || ALLOWED[base.dimension].includes(u.dimension))
    .map((u) => ({ value: u.id, label: u.code }))
  // biome-ignore lint/correctness/useExhaustiveDependencies: reset when another item is chosen
  const initial = useMemo(
    () => ({ qty: "", unit_id: base?.id ?? "", note: "" }),
    [item, base?.id],
  )

  return (
    <ResourceFormDialog
      open={!!item}
      onOpenChange={(o) => !o && onClose()}
      title={`Add ${item?.name ?? "item"}`}
      description={description}
      fields={[
        {
          name: "qty",
          label: "Quantity",
          type: "number",
          required: true,
          min: 0,
        },
        {
          name: "unit_id",
          label: "Unit",
          type: "select",
          required: true,
          options,
        },
        { name: "note", label: "Note", placeholder: "e.g. for the demo" },
      ]}
      initial={initial}
      mode="create"
      submitLabel="Add"
      onSubmit={(v) =>
        onSave({ qty: v.qty, unit_id: v.unit_id, note: v.note.trim() || null })
      }
    />
  )
}
