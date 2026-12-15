import {
  Badge,
  Button,
  Container,
  Flex,
  HStack,
  Heading,
  Input,
  Table,
  Text,
} from "@chakra-ui/react"
import {
  keepPreviousData,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query"
import { Link as RouterLink, createFileRoute } from "@tanstack/react-router"
import { useState } from "react"

import {
  InventoryItemService,
  LocationService,
  type StockLevelPublic,
  StockService,
} from "@/client"
import LocationSelect from "@/components/Inventory/LocationSelect"
import ResourceFormDialog, {
  type FieldDef,
} from "@/components/Resource/ResourceFormDialog"
import { formatQty, trimDecimal } from "@/components/Resource/format"
import { Checkbox } from "@/components/ui/checkbox"
import {
  PaginationItems,
  PaginationNextTrigger,
  PaginationPrevTrigger,
  PaginationRoot,
} from "@/components/ui/pagination.tsx"
import useCustomToast from "@/hooks/useCustomToast"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/stock")({ component: Stock })
const PER_PAGE = 15

function Stock() {
  const { can } = usePermissions()
  const queryClient = useQueryClient()
  const { showSuccessToast } = useCustomToast()
  const [locationId, setLocationId] = useState("")
  const [searchInput, setSearchInput] = useState("")
  const [search, setSearch] = useState("")
  const [belowPar, setBelowPar] = useState(false)
  const [page, setPage] = useState(1)
  const [movement, setMovement] = useState<{
    item_id?: string
    location_id?: string
  } | null>(null)
  const [par, setPar] = useState<StockLevelPublic | null>(null)

  const params = {
    skip: (page - 1) * PER_PAGE,
    limit: PER_PAGE,
    locationId: locationId || undefined,
    search: search || undefined,
    belowPar,
  }
  const { data, isPlaceholderData } = useQuery({
    queryKey: ["stock", params],
    queryFn: () => StockService.readStockLevels(params),
    placeholderData: keepPreviousData,
  })
  const { data: items } = useQuery({
    queryKey: ["inventory-items", "all"],
    queryFn: () => InventoryItemService.readInventoryItems({ limit: 500 }),
    enabled: !!movement,
  })
  const { data: locations } = useQuery({
    queryKey: ["locations", "all"],
    queryFn: () => LocationService.readLocations({ limit: 500 }),
    enabled: !!movement,
  })

  const types = [
    can("stock:receive") && { value: "receive", label: "Receive (delivery)" },
    can("stock:receive") && { value: "opening", label: "Opening balance" },
    can("stock:count") && {
      value: "waste",
      label: "Waste (spoiled, dropped…)",
    },
    can("stock:count") && { value: "adjust", label: "Adjustment (+ or −)" },
  ].filter(Boolean) as { value: string; label: string }[]
  const canMove = types.length > 0

  const movementFields: FieldDef[] = [
    {
      name: "item_id",
      label: "Item",
      type: "select",
      required: true,
      options: items?.data.map((i) => ({
        value: i.id,
        label: `${i.name} (${i.base_unit_code})`,
      })),
    },
    {
      name: "location_id",
      label: "Location",
      type: "select",
      required: true,
      options: locations?.data.map((l) => ({
        value: l.location_id,
        label: l.location_name,
      })),
    },
    {
      name: "txn_type",
      label: "Type",
      type: "select",
      required: true,
      options: types,
    },
    {
      name: "qty",
      label: "Quantity in base unit (g, ml or pieces)",
      type: "number",
      required: true,
      help: "Positive number. For an adjustment, use − to remove stock.",
    },
    { name: "note", label: "Note", type: "textarea" },
  ]
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["stock"] })

  return (
    <Container maxW="full">
      <Heading size="lg" pt={12}>
        Stock
      </Heading>
      <Text color="fg.muted" mt={1}>
        On-hand quantities by location. Every change is recorded in the stock
        history.
      </Text>
      <Flex gap={3} my={4} wrap="wrap" align="center">
        {canMove && (
          <Button
            onClick={() =>
              setMovement({ location_id: locationId || undefined })
            }
          >
            Record movement
          </Button>
        )}
        <LocationSelect
          value={locationId}
          onChange={(v) => {
            setLocationId(v)
            setPage(1)
          }}
          allowAll
        />
        <form
          onSubmit={(e) => {
            e.preventDefault()
            setSearch(searchInput.trim())
            setPage(1)
          }}
        >
          <HStack>
            <Input
              placeholder="Search items…"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              maxW="240px"
              bg="bg.panel"
            />
            <Button type="submit" variant="outline">
              Search
            </Button>
          </HStack>
        </form>
        <Checkbox
          checked={belowPar}
          onCheckedChange={(e) => {
            setBelowPar(!!e.checked)
            setPage(1)
          }}
        >
          Below par only
        </Checkbox>
      </Flex>

      {(data?.data.length ?? 0) === 0 ? (
        <Text color="fg.muted" py={8} textAlign="center">
          No stock recorded yet. Use "Record movement" or a stock count to set
          opening balances.
        </Text>
      ) : (
        <Table.Root
          size={{ base: "sm", md: "md" }}
          bg="bg.panel"
          borderRadius="md"
        >
          <Table.Header>
            <Table.Row>
              <Table.ColumnHeader>Item</Table.ColumnHeader>
              <Table.ColumnHeader>Location</Table.ColumnHeader>
              <Table.ColumnHeader textAlign="end">On hand</Table.ColumnHeader>
              <Table.ColumnHeader textAlign="end">Par level</Table.ColumnHeader>
              <Table.ColumnHeader />
              <Table.ColumnHeader w="1%" />
            </Table.Row>
          </Table.Header>
          <Table.Body>
            {data?.data.map((s) => (
              <Table.Row key={s.id} opacity={isPlaceholderData ? 0.5 : 1}>
                <Table.Cell>
                  <Text fontWeight="medium">{s.item_name}</Text>
                  <Text fontSize="xs" color="fg.muted">
                    {s.item_code}
                  </Text>
                </Table.Cell>
                <Table.Cell>{s.location_name}</Table.Cell>
                <Table.Cell textAlign="end">
                  {formatQty(s.on_hand, s.base_unit_code)}
                </Table.Cell>
                <Table.Cell textAlign="end">
                  {s.par_level ? formatQty(s.par_level, s.base_unit_code) : "–"}
                </Table.Cell>
                <Table.Cell>
                  {s.below_par && <Badge colorPalette="gold">Below par</Badge>}
                </Table.Cell>
                <Table.Cell>
                  <HStack gap={1} justify="flex-end">
                    {canMove && (
                      <Button
                        size="xs"
                        variant="ghost"
                        onClick={() =>
                          setMovement({
                            item_id: s.item_id,
                            location_id: s.location_id,
                          })
                        }
                      >
                        Movement
                      </Button>
                    )}
                    {can("stock:count") && (
                      <Button
                        size="xs"
                        variant="ghost"
                        onClick={() => setPar(s)}
                      >
                        Set par
                      </Button>
                    )}
                    <Button size="xs" variant="ghost" asChild>
                      <RouterLink
                        to="/stock-history"
                        search={{
                          itemId: s.item_id,
                          locationId: s.location_id,
                        }}
                      >
                        History
                      </RouterLink>
                    </Button>
                  </HStack>
                </Table.Cell>
              </Table.Row>
            ))}
          </Table.Body>
        </Table.Root>
      )}
      {(data?.count ?? 0) > PER_PAGE && (
        <Flex justify="flex-end" mt={4}>
          <PaginationRoot
            count={data?.count ?? 0}
            pageSize={PER_PAGE}
            page={page}
            onPageChange={({ page }) => setPage(page)}
          >
            <Flex>
              <PaginationPrevTrigger />
              <PaginationItems />
              <PaginationNextTrigger />
            </Flex>
          </PaginationRoot>
        </Flex>
      )}

      <ResourceFormDialog
        open={!!movement}
        onOpenChange={(open) => !open && setMovement(null)}
        title="Record stock movement"
        fields={movementFields}
        initial={{
          item_id: movement?.item_id ?? "",
          location_id: movement?.location_id ?? "",
          txn_type: types[0]?.value ?? "",
          qty: "",
          note: "",
        }}
        mode="create"
        submitLabel="Record"
        onSubmit={async (v) => {
          const qty = Number(v.qty)
          const signed =
            v.txn_type === "waste"
              ? -Math.abs(qty)
              : ["receive", "opening"].includes(v.txn_type)
                ? Math.abs(qty)
                : qty
          await StockService.createAdjustment({
            requestBody: {
              item_id: v.item_id,
              location_id: v.location_id,
              txn_type: v.txn_type as never,
              qty: String(signed),
              note: v.note || null,
            },
          })
          showSuccessToast("Stock updated.")
          refresh()
        }}
      />
      <ResourceFormDialog
        open={!!par}
        onOpenChange={(open) => !open && setPar(null)}
        title={`Par level: ${par?.item_name ?? ""} at ${
          par?.location_name ?? ""
        }`}
        description="The amount to keep on hand. Leave empty to remove it."
        fields={[
          {
            name: "par_level",
            label: `Par level (${par?.base_unit_code ?? ""})`,
            type: "number",
            min: 0,
          },
        ]}
        initial={{ par_level: trimDecimal(par?.par_level) }}
        mode="edit"
        onSubmit={async (v) => {
          await StockService.setParLevel({
            requestBody: {
              item_id: par!.item_id,
              location_id: par!.location_id,
              par_level: v.par_level || null,
            },
          })
          refresh()
        }}
      />
    </Container>
  )
}
