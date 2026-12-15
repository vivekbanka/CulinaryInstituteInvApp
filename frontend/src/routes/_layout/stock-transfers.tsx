import {
  Box,
  Button,
  Container,
  Flex,
  HStack,
  Heading,
  Input,
  Table,
  Text,
} from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useState } from "react"
import { FiArrowRight } from "react-icons/fi"

import { StockService } from "@/client"
import { personLabel } from "@/components/Academic/AssignPeopleDialog"
import LocationSelect from "@/components/Inventory/LocationSelect"
import { apiErrorMessage } from "@/components/Resource/apiError"
import { dateOnly, formatQty } from "@/components/Resource/format"
import useCustomToast from "@/hooks/useCustomToast"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/stock-transfers")({
  component: StockTransfers,
})

function StockTransfers() {
  const { can } = usePermissions()
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const [fromId, setFromId] = useState("")
  const [toId, setToId] = useState("")
  const [filter, setFilter] = useState("")
  const [qtys, setQtys] = useState<Record<string, string>>({})
  const [note, setNote] = useState("")
  const [saving, setSaving] = useState(false)

  const { data: levels } = useQuery({
    queryKey: ["stock", "transfer-source", fromId],
    queryFn: () =>
      StockService.readStockLevels({ locationId: fromId, limit: 500 }),
    enabled: !!fromId,
  })
  const { data: history } = useQuery({
    queryKey: ["stock", "transfers"],
    queryFn: () => StockService.readTransfers({ limit: 50 }),
  })
  const available = (levels?.data ?? []).filter(
    (l) =>
      Number(l.on_hand) > 0 &&
      (!filter ||
        `${l.item_code} ${l.item_name}`
          .toLowerCase()
          .includes(filter.toLowerCase())),
  )
  const entered = Object.entries(qtys).filter(([, v]) => Number(v) > 0)
  const canTransfer = can("stock:transfer")

  const submit = async () => {
    setSaving(true)
    try {
      const t = await StockService.createTransfer({
        requestBody: {
          from_location_id: fromId,
          to_location_id: toId,
          note: note || null,
          lines: entered.map(([item_id, qty]) => ({ item_id, qty })),
        },
      })
      showSuccessToast(
        `Moved ${t.lines?.length ?? 0} item(s) from ${
          t.from_location_name
        } to ${t.to_location_name}.`,
      )
      setQtys({})
      setNote("")
      queryClient.invalidateQueries({ queryKey: ["stock"] })
    } catch (err) {
      showErrorToast(apiErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Container maxW="full" pb={12}>
      <Heading size="lg" pt={12}>
        Stock Transfers
      </Heading>
      <Text color="fg.muted" mt={1}>
        Move stock between locations, e.g. North → South. Both locations are
        updated at once.
      </Text>

      {canTransfer && (
        <>
          <Flex gap={3} my={4} wrap="wrap" align="center">
            <LocationSelect
              value={fromId}
              onChange={(v) => {
                setFromId(v)
                setQtys({})
              }}
            />
            <FiArrowRight />
            <LocationSelect value={toId} onChange={setToId} />
            <Input
              placeholder="Filter items…"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              maxW="240px"
              bg="bg.panel"
            />
          </Flex>
          {!fromId ? (
            <Text color="fg.muted" py={6} textAlign="center">
              Choose the location to move stock from.
            </Text>
          ) : available.length === 0 ? (
            <Text color="fg.muted" py={6} textAlign="center">
              No stock on hand at this location
              {filter ? " matching the filter" : ""}.
            </Text>
          ) : (
            <Table.Root size="sm" bg="bg.panel" borderRadius="md">
              <Table.Header>
                <Table.Row>
                  <Table.ColumnHeader>Item</Table.ColumnHeader>
                  <Table.ColumnHeader textAlign="end">
                    On hand
                  </Table.ColumnHeader>
                  <Table.ColumnHeader w="220px">Move</Table.ColumnHeader>
                </Table.Row>
              </Table.Header>
              <Table.Body>
                {available.map((l) => {
                  const over = Number(qtys[l.item_id] ?? 0) > Number(l.on_hand)
                  return (
                    <Table.Row key={l.item_id}>
                      <Table.Cell>
                        <Text fontWeight="medium">{l.item_name}</Text>
                        <Text fontSize="xs" color="fg.muted">
                          {l.item_code}
                        </Text>
                      </Table.Cell>
                      <Table.Cell textAlign="end">
                        {formatQty(l.on_hand, l.base_unit_code)}
                      </Table.Cell>
                      <Table.Cell>
                        <HStack>
                          <Input
                            size="sm"
                            type="number"
                            min={0}
                            step="any"
                            aria-invalid={over}
                            borderColor={over ? "red.solid" : undefined}
                            value={qtys[l.item_id] ?? ""}
                            onChange={(e) =>
                              setQtys({ ...qtys, [l.item_id]: e.target.value })
                            }
                          />
                          <Text fontSize="sm" color="fg.muted">
                            {l.base_unit_code}
                          </Text>
                        </HStack>
                      </Table.Cell>
                    </Table.Row>
                  )
                })}
              </Table.Body>
            </Table.Root>
          )}
          {fromId && (
            <HStack mt={4} gap={3} wrap="wrap">
              <Input
                placeholder="Note (optional)"
                value={note}
                maxLength={500}
                onChange={(e) => setNote(e.target.value)}
                maxW="400px"
                bg="bg.panel"
              />
              <Button
                onClick={submit}
                loading={saving}
                disabled={!toId || toId === fromId || entered.length === 0}
              >
                Transfer ({entered.length} item
                {entered.length === 1 ? "" : "s"})
              </Button>
              {toId && toId === fromId && (
                <Text fontSize="sm" color="red.fg">
                  Choose two different locations.
                </Text>
              )}
            </HStack>
          )}
        </>
      )}

      <Heading size="md" mt={10} mb={3}>
        Recent transfers
      </Heading>
      {(history?.data ?? []).length === 0 ? (
        <Text color="fg.muted">No transfers yet.</Text>
      ) : (
        <Table.Root size="sm" bg="bg.panel" borderRadius="md">
          <Table.Header>
            <Table.Row>
              <Table.ColumnHeader>Date</Table.ColumnHeader>
              <Table.ColumnHeader>From → To</Table.ColumnHeader>
              <Table.ColumnHeader>Items</Table.ColumnHeader>
              <Table.ColumnHeader>By</Table.ColumnHeader>
              <Table.ColumnHeader>Note</Table.ColumnHeader>
            </Table.Row>
          </Table.Header>
          <Table.Body>
            {history?.data.map((t) => (
              <Table.Row key={t.id}>
                <Table.Cell>{dateOnly(t.created_at)}</Table.Cell>
                <Table.Cell>
                  {t.from_location_name} → {t.to_location_name}
                </Table.Cell>
                <Table.Cell>
                  {t.lines?.map((ln) => (
                    <Box key={ln.item_id} fontSize="sm">
                      {ln.item_name}: {formatQty(ln.qty, ln.base_unit_code)}
                    </Box>
                  ))}
                </Table.Cell>
                <Table.Cell>
                  {t.created_by ? personLabel(t.created_by) : "–"}
                </Table.Cell>
                <Table.Cell>{t.note ?? ""}</Table.Cell>
              </Table.Row>
            ))}
          </Table.Body>
        </Table.Root>
      )}
    </Container>
  )
}
