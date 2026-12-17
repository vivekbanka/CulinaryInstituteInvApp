import {
  Button,
  Container,
  Flex,
  HStack,
  Heading,
  Input,
  Table,
  Text,
  Textarea,
} from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useMemo, useState } from "react"

import { InventoryItemService, StockService } from "@/client"
import LocationSelect from "@/components/Inventory/LocationSelect"
import { apiErrorMessage } from "@/components/Resource/apiError"
import { formatQty } from "@/components/Resource/format"
import useCustomToast from "@/hooks/useCustomToast"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/stock-count")({
  component: StockCount,
})

function StockCount() {
  const { can } = usePermissions()
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const [locationId, setLocationId] = useState("")
  const [filter, setFilter] = useState("")
  const [counts, setCounts] = useState<Record<string, string>>({})
  const [note, setNote] = useState("")
  const [saving, setSaving] = useState(false)

  const { data: items } = useQuery({
    queryKey: ["inventory-items", "all"],
    queryFn: () => InventoryItemService.readInventoryItems({ limit: 500 }),
  })
  const { data: levels } = useQuery({
    queryKey: ["stock", "count", locationId],
    queryFn: () => StockService.readStockLevels({ locationId, limit: 500 }),
    enabled: !!locationId,
  })
  const onHand = useMemo(
    () => new Map(levels?.data.map((l) => [l.item_id, l.on_hand])),
    [levels],
  )
  const shown = (items?.data ?? []).filter(
    (i) =>
      !filter ||
      `${i.code} ${i.name}`.toLowerCase().includes(filter.toLowerCase()),
  )
  const entered = Object.entries(counts).filter(([, v]) => v.trim() !== "")

  if (!can("stock:audit_approve"))
    return (
      <Container pt={12}>
        <Text>
          Spot counts are for approvers. Use Stock Audits for the monthly count.
        </Text>
      </Container>
    )

  const submit = async () => {
    setSaving(true)
    try {
      const r = await StockService.createStockCount({
        requestBody: {
          location_id: locationId,
          note: note || null,
          lines: entered.map(([item_id, v]) => ({ item_id, counted_qty: v })),
        },
      })
      showSuccessToast(
        `Count saved: ${r.adjusted} adjusted, ${r.unchanged} unchanged.`,
      )
      setCounts({})
      setNote("")
      queryClient.invalidateQueries({ queryKey: ["stock"] })
    } catch (err) {
      showErrorToast(apiErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Container maxW="full">
      <Heading size="lg" pt={12}>
        Stock Count
      </Heading>
      <Text color="fg.muted" mt={1}>
        Enter what's physically on the shelf. Items you leave empty aren't
        changed. Differences are posted as adjustments.
      </Text>
      <Flex gap={3} my={4} wrap="wrap" align="center">
        <LocationSelect
          value={locationId}
          onChange={(v) => {
            setLocationId(v)
            setCounts({})
          }}
        />
        <Input
          placeholder="Filter items…"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          maxW="240px"
          bg="bg.panel"
        />
      </Flex>
      {!locationId ? (
        <Text color="fg.muted" py={8} textAlign="center">
          Choose a location to start counting.
        </Text>
      ) : (
        <>
          <Table.Root size="sm" bg="bg.panel" borderRadius="md">
            <Table.Header>
              <Table.Row>
                <Table.ColumnHeader>Item</Table.ColumnHeader>
                <Table.ColumnHeader textAlign="end">
                  System on hand
                </Table.ColumnHeader>
                <Table.ColumnHeader w="200px">Counted</Table.ColumnHeader>
              </Table.Row>
            </Table.Header>
            <Table.Body>
              {shown.map((i) => (
                <Table.Row key={i.id}>
                  <Table.Cell>
                    <Text fontWeight="medium">{i.name}</Text>
                    <Text fontSize="xs" color="fg.muted">
                      {i.code}
                    </Text>
                  </Table.Cell>
                  <Table.Cell textAlign="end">
                    {formatQty(onHand.get(i.id) ?? 0, i.base_unit_code)}
                  </Table.Cell>
                  <Table.Cell>
                    <HStack>
                      <Input
                        size="sm"
                        type="number"
                        min={0}
                        step="any"
                        value={counts[i.id] ?? ""}
                        onChange={(e) =>
                          setCounts({ ...counts, [i.id]: e.target.value })
                        }
                      />
                      <Text fontSize="sm" color="fg.muted">
                        {i.base_unit_code}
                      </Text>
                    </HStack>
                  </Table.Cell>
                </Table.Row>
              ))}
            </Table.Body>
          </Table.Root>
          <Textarea
            mt={4}
            placeholder="Note (optional), e.g. Monthly count"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            maxW="600px"
            bg="bg.panel"
          />
          <HStack mt={4} mb={8}>
            <Button
              onClick={submit}
              loading={saving}
              disabled={entered.length === 0}
            >
              Save count ({entered.length} item{entered.length === 1 ? "" : "s"}
              )
            </Button>
          </HStack>
        </>
      )}
    </Container>
  )
}
