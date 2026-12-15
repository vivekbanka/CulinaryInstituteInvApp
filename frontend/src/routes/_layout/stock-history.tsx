import {
  Badge,
  Button,
  Container,
  Flex,
  Heading,
  Input,
  NativeSelect,
  Table,
  Text,
} from "@chakra-ui/react"
import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { createFileRoute, useNavigate } from "@tanstack/react-router"

import { InventoryItemService, StockService, type StockTxnType } from "@/client"
import LocationSelect from "@/components/Inventory/LocationSelect"
import { formatQty } from "@/components/Resource/format"
import {
  PaginationItems,
  PaginationNextTrigger,
  PaginationPrevTrigger,
  PaginationRoot,
} from "@/components/ui/pagination.tsx"

type HistorySearch = {
  itemId?: string
  locationId?: string
  txnType?: StockTxnType
  dateFrom?: string
  dateTo?: string
  page?: number
}

const TXN_LABELS: Record<StockTxnType, string> = {
  opening: "Opening",
  receive: "Receive",
  consume: "Consume",
  adjust: "Adjust",
  transfer_in: "Transfer in",
  transfer_out: "Transfer out",
  waste: "Waste",
}

const str = (v: unknown) => (typeof v === "string" && v ? v : undefined)

export const Route = createFileRoute("/_layout/stock-history")({
  component: StockHistory,
  validateSearch: (s: Record<string, unknown>): HistorySearch => ({
    itemId: str(s.itemId),
    locationId: str(s.locationId),
    txnType:
      str(s.txnType) && str(s.txnType)! in TXN_LABELS
        ? (s.txnType as StockTxnType)
        : undefined,
    dateFrom: str(s.dateFrom),
    dateTo: str(s.dateTo),
    page: Number(s.page) > 0 ? Number(s.page) : undefined,
  }),
})

const PER_PAGE = 25

function formatWhen(iso: string) {
  return new Date(iso).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  })
}

function StockHistory() {
  const search = Route.useSearch()
  const navigate = useNavigate({ from: Route.fullPath })
  const page = search.page ?? 1
  const set = (patch: Partial<HistorySearch>) =>
    navigate({
      search: (prev: HistorySearch) => ({ ...prev, page: undefined, ...patch }),
    })

  const params = {
    skip: (page - 1) * PER_PAGE,
    limit: PER_PAGE,
    itemId: search.itemId,
    locationId: search.locationId,
    txnType: search.txnType,
    dateFrom: search.dateFrom,
    dateTo: search.dateTo,
  }
  const { data, isLoading } = useQuery({
    queryKey: ["stock", "history", params],
    queryFn: () => StockService.readTransactions(params),
    placeholderData: keepPreviousData,
  })
  const { data: items } = useQuery({
    queryKey: ["inventory-items", "all"],
    queryFn: () => InventoryItemService.readInventoryItems({ limit: 500 }),
  })
  const filtered = Boolean(
    search.itemId ||
      search.locationId ||
      search.txnType ||
      search.dateFrom ||
      search.dateTo,
  )

  return (
    <Container maxW="full">
      <Heading size="lg" pt={12}>
        Stock History
      </Heading>
      <Text color="fg.muted" mb={4}>
        Every stock movement, newest first. Entries can't be edited or deleted;
        a correction is a new adjustment.
      </Text>

      <Flex gap={3} wrap="wrap" mb={4} align="center">
        <NativeSelect.Root maxW="260px" bg="bg.panel">
          <NativeSelect.Field
            aria-label="Item"
            value={search.itemId ?? ""}
            onChange={(e) => set({ itemId: e.target.value || undefined })}
          >
            <option value="">All items</option>
            {items?.data.map((i) => (
              <option key={i.id} value={i.id}>
                {i.name} ({i.code})
              </option>
            ))}
          </NativeSelect.Field>
          <NativeSelect.Indicator />
        </NativeSelect.Root>
        <LocationSelect
          allowAll
          value={search.locationId ?? ""}
          onChange={(v) => set({ locationId: v || undefined })}
        />
        <NativeSelect.Root maxW="180px" bg="bg.panel">
          <NativeSelect.Field
            aria-label="Type"
            value={search.txnType ?? ""}
            onChange={(e) =>
              set({ txnType: (e.target.value || undefined) as StockTxnType })
            }
          >
            <option value="">All types</option>
            {Object.entries(TXN_LABELS).map(([v, label]) => (
              <option key={v} value={v}>
                {label}
              </option>
            ))}
          </NativeSelect.Field>
          <NativeSelect.Indicator />
        </NativeSelect.Root>
        <Input
          type="date"
          aria-label="From"
          maxW="170px"
          bg="bg.panel"
          value={search.dateFrom ?? ""}
          onChange={(e) => set({ dateFrom: e.target.value || undefined })}
        />
        <Text color="fg.muted">to</Text>
        <Input
          type="date"
          aria-label="To"
          maxW="170px"
          bg="bg.panel"
          value={search.dateTo ?? ""}
          onChange={(e) => set({ dateTo: e.target.value || undefined })}
        />
        {filtered && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => navigate({ search: {} })}
          >
            Clear filters
          </Button>
        )}
      </Flex>

      <Table.Root size={{ base: "sm", md: "md" }}>
        <Table.Header>
          <Table.Row>
            <Table.ColumnHeader>When</Table.ColumnHeader>
            <Table.ColumnHeader>Item</Table.ColumnHeader>
            <Table.ColumnHeader>Location</Table.ColumnHeader>
            <Table.ColumnHeader>Type</Table.ColumnHeader>
            <Table.ColumnHeader textAlign="end">Change</Table.ColumnHeader>
            <Table.ColumnHeader textAlign="end">Balance</Table.ColumnHeader>
            <Table.ColumnHeader>By</Table.ColumnHeader>
            <Table.ColumnHeader>Note</Table.ColumnHeader>
          </Table.Row>
        </Table.Header>
        <Table.Body>
          {data?.data.map((t) => {
            const qty = Number(t.qty)
            return (
              <Table.Row key={t.id}>
                <Table.Cell whiteSpace="nowrap">
                  {formatWhen(t.created_at)}
                </Table.Cell>
                <Table.Cell>
                  <Text>{t.item_name}</Text>
                  <Text fontSize="xs" color="fg.muted">
                    {t.item_code}
                  </Text>
                </Table.Cell>
                <Table.Cell>{t.location_name}</Table.Cell>
                <Table.Cell>
                  <Badge
                    colorPalette={
                      qty > 0
                        ? "sage"
                        : t.txn_type === "waste"
                          ? "brand"
                          : "gold"
                    }
                  >
                    {TXN_LABELS[t.txn_type]}
                  </Badge>
                </Table.Cell>
                <Table.Cell
                  textAlign="end"
                  color={qty < 0 ? "fg.error" : undefined}
                  whiteSpace="nowrap"
                >
                  {qty > 0 ? "+" : "−"}
                  {formatQty(Math.abs(qty), t.base_unit_code)}
                </Table.Cell>
                <Table.Cell textAlign="end" whiteSpace="nowrap">
                  {formatQty(Number(t.balance_after), t.base_unit_code)}
                </Table.Cell>
                <Table.Cell>{t.created_by_name ?? "–"}</Table.Cell>
                <Table.Cell color="fg.muted" maxW="260px" truncate>
                  {t.note ??
                    (t.ref_type === "stock_count" ? "Stock count" : "")}
                </Table.Cell>
              </Table.Row>
            )
          })}
        </Table.Body>
      </Table.Root>
      {!isLoading && (data?.count ?? 0) === 0 && (
        <Text color="fg.muted" py={8} textAlign="center">
          No stock movements{filtered ? " match these filters" : " yet"}.
        </Text>
      )}
      {(data?.count ?? 0) > PER_PAGE && (
        <Flex justify="flex-end" mt={4}>
          <PaginationRoot
            count={data?.count ?? 0}
            pageSize={PER_PAGE}
            page={page}
            onPageChange={({ page }) =>
              navigate({
                search: (prev: HistorySearch) => ({ ...prev, page }),
              })
            }
          >
            <Flex>
              <PaginationPrevTrigger />
              <PaginationItems />
              <PaginationNextTrigger />
            </Flex>
          </PaginationRoot>
        </Flex>
      )}
    </Container>
  )
}
