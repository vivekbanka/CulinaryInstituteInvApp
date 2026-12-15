import {
  Badge,
  Box,
  Button,
  EmptyState,
  Flex,
  HStack,
  Heading,
  IconButton,
  Input,
  NativeSelect,
  Table,
  Text,
  VStack,
} from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { useMemo, useState } from "react"
import { FaPlus } from "react-icons/fa"
import { FiArrowDown, FiArrowUp, FiList, FiTrash2 } from "react-icons/fi"

import {
  type InventoryItemPublic,
  type RecipeDetailPublic,
  RecipeService,
  type UnitPublic,
  UnitService,
} from "@/client"
import { apiErrorMessage } from "@/components/Resource/apiError"
import { formatQty, trimDecimal } from "@/components/Resource/format"
import useCustomToast from "@/hooks/useCustomToast"
import ItemPickerDialog from "./ItemPickerDialog"

type Row = {
  key: string
  id?: string
  item_id: string
  item_name: string
  item_code: string
  item_is_active: boolean
  base_unit_code: string
  qty: string
  unit_id: string
  note: string
}

// Units an ingredient may be entered in, by the dimension of the item's base unit.
// Mass and volume convert through the item's density; count stays count.
const ALLOWED = {
  mass: ["mass", "volume"],
  volume: ["volume", "mass"],
  count: ["count"],
} as const

const toRows = (recipe: RecipeDetailPublic): Row[] =>
  (recipe.ingredients ?? []).map((i) => ({
    key: i.id,
    id: i.id,
    item_id: i.item_id,
    item_name: i.item_name,
    item_code: i.item_code,
    item_is_active: i.item_is_active,
    base_unit_code: i.base_unit_code,
    qty: trimDecimal(i.qty_per_student),
    unit_id: i.unit_id,
    note: i.note ?? "",
  }))

export default function IngredientGrid({
  recipe,
  canEdit,
}: { recipe: RecipeDetailPublic; canEdit: boolean }) {
  const queryClient = useQueryClient()
  const { showSuccessToast } = useCustomToast()
  const [draft, setDraft] = useState<Row[] | null>(null)
  const [picking, setPicking] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const { data: unitsData } = useQuery({
    queryKey: ["units", "all"],
    queryFn: () => UnitService.readUnits({ limit: 500 }),
    staleTime: 5 * 60 * 1000,
  })
  const units = unitsData?.data ?? []
  const byCode = useMemo(() => new Map(units.map((u) => [u.code, u])), [units])
  const byId = useMemo(() => new Map(units.map((u) => [u.id, u])), [units])

  const unitOptions = (baseCode: string): UnitPublic[] => {
    const dim = byCode.get(baseCode)?.dimension
    if (!dim) return units
    const order: readonly string[] = ALLOWED[dim]
    return units
      .filter((u) => order.includes(u.dimension))
      .sort(
        (a, b) =>
          order.indexOf(a.dimension) - order.indexOf(b.dimension) ||
          Number(a.factor_to_base) - Number(b.factor_to_base),
      )
  }

  /** Base-unit preview while editing (same dimension only; the server handles density). */
  const preview = (row: Row): string => {
    const unit = byId.get(row.unit_id)
    const base = byCode.get(row.base_unit_code)
    const qty = Number(row.qty)
    if (!unit || !base || !(qty > 0) || unit.dimension !== base.dimension)
      return ""
    if (unit.id === base.id) return ""
    return `= ${formatQty(qty * Number(unit.factor_to_base), base.code)}`
  }

  const editing = draft !== null
  const rows = draft ?? toRows(recipe)
  const update = (key: string, patch: Partial<Row>) =>
    setDraft(
      (d) => d?.map((r) => (r.key === key ? { ...r, ...patch } : r)) ?? d,
    )
  const move = (index: number, by: number) =>
    setDraft((d) => {
      if (!d) return d
      const next = [...d]
      const [row] = next.splice(index, 1)
      next.splice(index + by, 0, row)
      return next
    })

  const addItem = (item: InventoryItemPublic) => {
    setPicking(false)
    const base = byCode.get(item.base_unit_code ?? "")
    setDraft((d) => [
      ...(d ?? []),
      {
        key: crypto.randomUUID(),
        item_id: item.id,
        item_name: item.name,
        item_code: item.code,
        item_is_active: item.is_active,
        base_unit_code: item.base_unit_code ?? "",
        qty: "",
        unit_id: base?.id ?? "",
        note: "",
      },
    ])
  }

  const save = async () => {
    if (!draft) return
    const bad = draft.find((r) => !(Number(r.qty) > 0) || !r.unit_id)
    if (bad) {
      setError(`Enter a quantity above zero and a unit for ${bad.item_name}.`)
      return
    }
    setSaving(true)
    setError(null)
    try {
      const saved = await RecipeService.replaceIngredients({
        id: recipe.id,
        requestBody: {
          ingredients: draft.map((r) => ({
            id: r.id ?? null,
            item_id: r.item_id,
            qty_per_student: r.qty,
            unit_id: r.unit_id,
            note: r.note.trim() || null,
          })),
        },
      })
      queryClient.setQueryData(["recipes", "detail", recipe.id], saved)
      queryClient.invalidateQueries({ queryKey: ["recipes"] })
      setDraft(null)
      showSuccessToast("Ingredients saved.")
    } catch (err) {
      setError(apiErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Box>
      <Flex justify="space-between" align="center" mb={3} wrap="wrap" gap={2}>
        <Heading size="md">Ingredients per student</Heading>
        {canEdit && recipe.is_active && (
          <HStack>
            {editing ? (
              <>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => setPicking(true)}
                >
                  <FaPlus /> Add ingredient
                </Button>
                <Button
                  size="sm"
                  variant="subtle"
                  colorPalette="gray"
                  onClick={() => {
                    setDraft(null)
                    setError(null)
                  }}
                  disabled={saving}
                >
                  Cancel
                </Button>
                <Button size="sm" onClick={save} loading={saving}>
                  Save ingredients
                </Button>
              </>
            ) : (
              <Button size="sm" onClick={() => setDraft(toRows(recipe))}>
                Edit ingredients
              </Button>
            )}
          </HStack>
        )}
      </Flex>
      {error && (
        <Text color="red.fg" fontSize="sm" mb={2}>
          {error}
        </Text>
      )}

      {rows.length === 0 ? (
        <EmptyState.Root bg="bg.panel" borderRadius="md">
          <EmptyState.Content>
            <EmptyState.Indicator>
              <FiList />
            </EmptyState.Indicator>
            <VStack textAlign="center">
              <EmptyState.Title>No ingredients yet</EmptyState.Title>
              <EmptyState.Description>
                {editing
                  ? "Use Add ingredient to pick items from inventory."
                  : canEdit
                    ? "Use Edit ingredients to add them."
                    : ""}
              </EmptyState.Description>
            </VStack>
          </EmptyState.Content>
        </EmptyState.Root>
      ) : (
        <Table.Root size="sm" bg="bg.panel" borderRadius="md">
          <Table.Header>
            <Table.Row>
              <Table.ColumnHeader>Item</Table.ColumnHeader>
              <Table.ColumnHeader w={editing ? "140px" : undefined}>
                Qty / student
              </Table.ColumnHeader>
              <Table.ColumnHeader w={editing ? "160px" : undefined}>
                Unit
              </Table.ColumnHeader>
              <Table.ColumnHeader>In base unit</Table.ColumnHeader>
              <Table.ColumnHeader>Note</Table.ColumnHeader>
              {editing && <Table.ColumnHeader w="1%" />}
            </Table.Row>
          </Table.Header>
          <Table.Body>
            {rows.map((row, index) => {
              const saved = recipe.ingredients?.find((i) => i.id === row.id)
              return (
                <Table.Row key={row.key}>
                  <Table.Cell>
                    <Text fontWeight="medium">{row.item_name}</Text>
                    <HStack gap={1}>
                      <Text fontSize="xs" color="fg.muted">
                        {row.item_code}
                      </Text>
                      {!row.item_is_active && (
                        <Badge colorPalette="red" size="sm">
                          Item inactive
                        </Badge>
                      )}
                    </HStack>
                  </Table.Cell>
                  <Table.Cell>
                    {editing ? (
                      <Input
                        size="sm"
                        type="number"
                        min={0}
                        step="any"
                        value={row.qty}
                        aria-label={`Quantity of ${row.item_name}`}
                        onChange={(e) =>
                          update(row.key, { qty: e.target.value })
                        }
                      />
                    ) : (
                      row.qty
                    )}
                  </Table.Cell>
                  <Table.Cell>
                    {editing ? (
                      <NativeSelect.Root size="sm">
                        <NativeSelect.Field
                          value={row.unit_id}
                          aria-label={`Unit of ${row.item_name}`}
                          onChange={(e) =>
                            update(row.key, { unit_id: e.target.value })
                          }
                        >
                          {unitOptions(row.base_unit_code).map((u) => (
                            <option key={u.id} value={u.id}>
                              {u.code}
                            </option>
                          ))}
                        </NativeSelect.Field>
                        <NativeSelect.Indicator />
                      </NativeSelect.Root>
                    ) : (
                      byId.get(row.unit_id)?.code ?? saved?.unit_code
                    )}
                  </Table.Cell>
                  <Table.Cell color="fg.muted">
                    {editing
                      ? preview(row)
                      : saved?.qty_base_per_student
                        ? formatQty(
                            saved.qty_base_per_student,
                            row.base_unit_code,
                          )
                        : "–"}
                  </Table.Cell>
                  <Table.Cell>
                    {editing ? (
                      <Input
                        size="sm"
                        value={row.note}
                        maxLength={255}
                        placeholder="e.g. for the glaze"
                        aria-label={`Note for ${row.item_name}`}
                        onChange={(e) =>
                          update(row.key, { note: e.target.value })
                        }
                      />
                    ) : (
                      <Text color="fg.muted">{row.note}</Text>
                    )}
                  </Table.Cell>
                  {editing && (
                    <Table.Cell>
                      <HStack gap={0}>
                        <IconButton
                          size="xs"
                          variant="ghost"
                          aria-label="Move up"
                          disabled={index === 0}
                          onClick={() => move(index, -1)}
                        >
                          <FiArrowUp />
                        </IconButton>
                        <IconButton
                          size="xs"
                          variant="ghost"
                          aria-label="Move down"
                          disabled={index === rows.length - 1}
                          onClick={() => move(index, 1)}
                        >
                          <FiArrowDown />
                        </IconButton>
                        <IconButton
                          size="xs"
                          variant="ghost"
                          colorPalette="red"
                          aria-label={`Remove ${row.item_name}`}
                          onClick={() =>
                            setDraft(
                              (d) => d?.filter((r) => r.key !== row.key) ?? d,
                            )
                          }
                        >
                          <FiTrash2 />
                        </IconButton>
                      </HStack>
                    </Table.Cell>
                  )}
                </Table.Row>
              )
            })}
          </Table.Body>
        </Table.Root>
      )}
      <ItemPickerDialog
        open={picking}
        onClose={() => setPicking(false)}
        onPick={addItem}
        inGrid={new Set(rows.map((r) => r.item_id))}
      />
    </Box>
  )
}
