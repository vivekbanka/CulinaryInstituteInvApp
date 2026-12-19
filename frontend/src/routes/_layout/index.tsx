import {
  Badge,
  Box,
  Container,
  Flex,
  Heading,
  Link,
  SimpleGrid,
  Table,
  Text,
} from "@chakra-ui/react"
import { useQuery } from "@tanstack/react-query"
import { Link as RouterLink, createFileRoute } from "@tanstack/react-router"
import { useMemo, useState } from "react"

import {
  type CostRow,
  DashboardService,
  EventService,
  StockAuditService,
  StockService,
} from "@/client"
import usePrograms from "@/components/Academic/usePrograms"
import { EventStatusBadge } from "@/components/Events/eventForm"
import { RequestStatusBadge, money } from "@/components/Orders/status"
import useSemesterPicker from "@/components/Orders/useSemesterPicker"
import FilterSelect from "@/components/Resource/FilterSelect"
import { apiErrorMessage } from "@/components/Resource/apiError"
import { dateOnly, formatQty } from "@/components/Resource/format"
import useAuth from "@/hooks/useAuth"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/")({
  component: Dashboard,
})

const PRICE_VIEWERS = [
  "orders:view_program",
  "orders:approve_purchasing",
  "prices:write",
]

function Dashboard() {
  const { user: currentUser } = useAuth()
  const { can } = usePermissions()
  const seesCosts = PRICE_VIEWERS.some(can)

  return (
    <Container maxW="full" pb={12}>
      <Box pt={12} mb={6}>
        <Text fontSize="2xl">
          Hi, {currentUser?.full_name || currentUser?.email} 👋🏼
        </Text>
        <Text color="fg.muted">Welcome back, nice to see you again!</Text>
      </Box>
      {(can("stock:audit") || can("stock:audit_approve")) && <AuditsDue />}
      {seesCosts && <CostSection />}
      {(can("orders:view_program") ||
        can("orders:request_own") ||
        can("orders:approve_purchasing")) && <UpcomingEvents />}
      <SimpleGrid columns={{ base: 1, xl: seesCosts ? 2 : 1 }} gap={6} mt={8}>
        <LowStock />
        {seesCosts && <PriceChanges />}
      </SimpleGrid>
    </Container>
  )
}

function Panel({
  title,
  children,
  action,
}: {
  title: string
  children: React.ReactNode
  action?: React.ReactNode
}) {
  return (
    <Box bg="bg.panel" borderRadius="md" shadow="card" p={5}>
      <Flex justify="space-between" align="baseline" mb={3} gap={3}>
        <Heading size="md">{title}</Heading>
        {action}
      </Flex>
      {children}
    </Box>
  )
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <Box bg="bg.panel" borderRadius="md" shadow="card" p={4}>
      <Text fontSize="sm" color="fg.muted">
        {label}
      </Text>
      <Text fontSize="2xl" fontWeight="semibold">
        {value}
      </Text>
    </Box>
  )
}

/** Sum cost by a key, largest first, with each group's share of the total. */
function groupBy(rows: CostRow[], key: (r: CostRow) => string) {
  const m = new Map<string, number>()
  for (const r of rows) m.set(key(r), (m.get(key(r)) ?? 0) + Number(r.cost))
  const total = [...m.values()].reduce((a, b) => a + b, 0) || 1
  return [...m.entries()]
    .map(([label, cost]) => ({ label, cost, share: cost / total }))
    .sort((a, b) => b.cost - a.cost)
}

function CostSection() {
  const { manageable } = usePrograms()
  const { semesters, semesterId, setSemesterId, weeks } = useSemesterPicker()
  const [programId, setProgramId] = useState("")
  const { data, error } = useQuery({
    queryKey: ["dashboard", "costs", semesterId, programId],
    queryFn: () =>
      DashboardService.readCosts({
        semesterId,
        programId: programId || undefined,
      }),
    enabled: !!semesterId,
  })
  const rows = data?.rows ?? []
  const byWeek = useMemo(() => {
    const m = new Map<number, number>()
    for (const r of rows)
      m.set(r.week_no, (m.get(r.week_no) ?? 0) + Number(r.cost))
    const last = Math.max(weeks, ...m.keys(), 1)
    return Array.from({ length: last }, (_, i) => ({
      week: i + 1,
      cost: m.get(i + 1) ?? 0,
    }))
  }, [rows, weeks])
  const total = Number(data?.total ?? 0)
  const weeksWithOrders = byWeek.filter((w) => w.cost > 0).length

  return (
    <Box>
      <Flex gap={3} mb={4} wrap="wrap" align="center">
        <Heading size="lg" mr={2}>
          Order costs
        </Heading>
        <FilterSelect
          label="Semester"
          value={semesterId}
          onChange={setSemesterId}
          options={semesters.map((s) => ({
            value: s.semester_id,
            label: s.semester_name,
          }))}
        />
        <FilterSelect
          label="Program"
          value={programId}
          onChange={setProgramId}
          allLabel="All my programs"
          options={manageable.map((p) => ({ value: p.id, label: p.name }))}
        />
      </Flex>
      {error ? (
        <Text color="red.fg">{apiErrorMessage(error)}</Text>
      ) : (
        <>
          <SimpleGrid columns={{ base: 1, md: 3 }} gap={4} mb={4}>
            <Stat label="Semester total" value={money(total)} />
            <Stat label="Weeks with orders" value={String(weeksWithOrders)} />
            <Stat
              label="Average per ordered week"
              value={money(weeksWithOrders ? total / weeksWithOrders : 0)}
            />
          </SimpleGrid>
          <Panel title="Cost by week">
            <WeekBars data={byWeek} />
            <Text fontSize="xs" color="fg.muted" mt={2}>
              Packs × the price frozen on each order; cancelled orders are left
              out.
            </Text>
          </Panel>
          <SimpleGrid columns={{ base: 1, lg: 3 }} gap={6} mt={6}>
            <Breakdown
              title="By program"
              items={groupBy(rows, (r) => r.program_name)}
            />
            <Breakdown
              title="By course level and events"
              items={groupBy(rows, (r) =>
                r.is_event
                  ? "Events"
                  : r.level
                    ? `Level ${r.level}`
                    : "No level",
              )}
            />
            <Breakdown
              title="By location"
              items={groupBy(rows, (r) => r.location_name || "–")}
            />
          </SimpleGrid>
        </>
      )}
    </Box>
  )
}

/** Single-series column chart in plain boxes: one brand hue, values on hover. */
function WeekBars({ data }: { data: { week: number; cost: number }[] }) {
  const [hover, setHover] = useState<number | null>(null)
  const max = Math.max(...data.map((d) => d.cost), 1)
  const shown = hover === null ? null : data.find((d) => d.week === hover)
  if (data.every((d) => d.cost === 0))
    return (
      <Text color="fg.muted" py={8} textAlign="center">
        No orders in this semester yet.
      </Text>
    )
  return (
    <Box>
      <Text fontSize="sm" color="fg.muted" h="20px">
        {shown ? `Week ${shown.week}: ${money(shown.cost)}` : "Hover a week"}
      </Text>
      <Flex
        h="180px"
        align="flex-end"
        gap="2px"
        borderBottomWidth="1px"
        borderColor="border"
        role="img"
        aria-label={`Order cost by week, highest ${money(max)}`}
      >
        {data.map((d) => (
          <Flex
            key={d.week}
            flex="1"
            h="100%"
            align="flex-end"
            cursor="default"
            onMouseEnter={() => setHover(d.week)}
            onMouseLeave={() => setHover(null)}
            title={`Week ${d.week}: ${money(d.cost)}`}
          >
            <Box
              w="100%"
              maxW="48px"
              mx="auto"
              h={`${(d.cost / max) * 100}%`}
              minH={d.cost > 0 ? "2px" : 0}
              bg="brand.solid"
              opacity={hover === null || hover === d.week ? 1 : 0.55}
              borderTopRadius="4px"
            />
          </Flex>
        ))}
      </Flex>
      <Flex gap="2px" mt={1}>
        {data.map((d) => (
          <Text
            key={d.week}
            flex="1"
            textAlign="center"
            fontSize="xs"
            color="fg.muted"
          >
            {data.length <= 16 || d.week % 2 === 1 ? d.week : ""}
          </Text>
        ))}
      </Flex>
    </Box>
  )
}

function Breakdown({
  title,
  items,
}: {
  title: string
  items: { label: string; cost: number; share: number }[]
}) {
  return (
    <Panel title={title}>
      {items.length === 0 ? (
        <Text color="fg.muted">No data.</Text>
      ) : (
        <Table.Root size="sm">
          <Table.Body>
            {items.map((i) => (
              <Table.Row key={i.label}>
                <Table.Cell>
                  <Text>{i.label}</Text>
                  <Box h="6px" bg="bg.muted" borderRadius="4px" mt={1}>
                    <Box
                      h="100%"
                      w={`${i.share * 100}%`}
                      bg="brand.solid"
                      borderRadius="4px"
                    />
                  </Box>
                </Table.Cell>
                <Table.Cell textAlign="end" whiteSpace="nowrap">
                  {money(i.cost)}
                  <Text fontSize="xs" color="fg.muted">
                    {Math.round(i.share * 100)}%
                  </Text>
                </Table.Cell>
              </Table.Row>
            ))}
          </Table.Body>
        </Table.Root>
      )}
    </Panel>
  )
}

/** This month's stock audits that still need work (hidden when all are posted). */
function AuditsDue() {
  const { data } = useQuery({
    queryKey: ["stock-audits", "due"],
    queryFn: () => StockAuditService.readAuditsDue(),
  })
  const open = (data ?? []).filter((d) => d.status !== "posted")
  if (open.length === 0) return null
  const overdue = open.filter((d) => d.overdue).length
  return (
    <Box
      bg="bg.panel"
      borderRadius="md"
      shadow="card"
      p={4}
      mb={6}
      borderLeftWidth="4px"
      borderLeftColor={overdue ? "red.solid" : "gold.solid"}
    >
      <Flex justify="space-between" align="center" gap={3} wrap="wrap">
        <Text fontWeight="semibold">
          Monthly stock audit: {open.length} location(s) not posted yet
          {overdue > 0 && `, ${overdue} overdue`}
        </Text>
        <Link asChild color="brand.fg" fontSize="sm">
          <RouterLink to="/stock-audits">Open stock audits</RouterLink>
        </Link>
      </Flex>
      <Flex gap={2} mt={2} wrap="wrap">
        {open.map((d) => (
          <Badge key={d.location_id} colorPalette={d.overdue ? "red" : "gray"}>
            {d.location_name}: {d.status ? d.status : "no audit"}
          </Badge>
        ))}
      </Flex>
    </Box>
  )
}

function UpcomingEvents() {
  const { data } = useQuery({
    queryKey: ["events", "upcoming", "dashboard"],
    queryFn: () => EventService.readEvents({ upcoming: true, limit: 8 }),
  })
  const rows = (data?.data ?? []).filter((e) => e.status !== "cancelled")
  if (rows.length === 0) return null
  return (
    <Box mt={8}>
      <Panel
        title="Upcoming events"
        action={
          <Link asChild color="brand.fg" fontSize="sm">
            <RouterLink to="/events">All events</RouterLink>
          </Link>
        }
      >
        <Table.Root size="sm">
          <Table.Header>
            <Table.Row>
              <Table.ColumnHeader>Date</Table.ColumnHeader>
              <Table.ColumnHeader>Event</Table.ColumnHeader>
              <Table.ColumnHeader>Program</Table.ColumnHeader>
              <Table.ColumnHeader>Portions</Table.ColumnHeader>
              <Table.ColumnHeader>Status</Table.ColumnHeader>
              <Table.ColumnHeader>Menu</Table.ColumnHeader>
            </Table.Row>
          </Table.Header>
          <Table.Body>
            {rows.map((e) => (
              <Table.Row key={e.id}>
                <Table.Cell>{e.event_date}</Table.Cell>
                <Table.Cell>
                  <Link asChild color="brand.fg">
                    <RouterLink
                      to="/events/$eventId"
                      params={{ eventId: e.id }}
                    >
                      {e.name}
                    </RouterLink>
                  </Link>
                </Table.Cell>
                <Table.Cell>{e.program_name}</Table.Cell>
                <Table.Cell>{e.portions}</Table.Cell>
                <Table.Cell>
                  <EventStatusBadge status={e.status} />
                </Table.Cell>
                <Table.Cell>
                  <RequestStatusBadge status={e.request_status} />
                </Table.Cell>
              </Table.Row>
            ))}
          </Table.Body>
        </Table.Root>
      </Panel>
    </Box>
  )
}

function LowStock() {
  const { data, error } = useQuery({
    queryKey: ["stock", "below-par"],
    queryFn: () => StockService.readStockLevels({ belowPar: true, limit: 500 }),
  })
  const rows = data?.data ?? []
  return (
    <Panel
      title="Low stock"
      action={
        rows.length > 0 && (
          <Badge colorPalette="red">{data?.count} below par</Badge>
        )
      }
    >
      {error ? (
        <Text color="red.fg">{apiErrorMessage(error)}</Text>
      ) : rows.length === 0 ? (
        <Text color="fg.muted">
          Every item with a par level is at or above it.
        </Text>
      ) : (
        <Table.Root size="sm">
          <Table.Header>
            <Table.Row>
              <Table.ColumnHeader>Item</Table.ColumnHeader>
              <Table.ColumnHeader>Location</Table.ColumnHeader>
              <Table.ColumnHeader textAlign="end">On hand</Table.ColumnHeader>
              <Table.ColumnHeader textAlign="end">Par</Table.ColumnHeader>
            </Table.Row>
          </Table.Header>
          <Table.Body>
            {rows.slice(0, 12).map((l) => (
              <Table.Row key={l.id}>
                <Table.Cell>
                  <Text fontWeight="medium">{l.item_name}</Text>
                  <Text fontSize="xs" color="fg.muted">
                    {l.item_code}
                  </Text>
                </Table.Cell>
                <Table.Cell>{l.location_name}</Table.Cell>
                <Table.Cell textAlign="end">
                  {formatQty(l.on_hand, l.base_unit_code)}
                </Table.Cell>
                <Table.Cell textAlign="end">
                  {formatQty(l.par_level, l.base_unit_code)}
                </Table.Cell>
              </Table.Row>
            ))}
          </Table.Body>
        </Table.Root>
      )}
      {rows.length > 12 && (
        <Link asChild fontSize="sm" color="brand.fg" mt={2}>
          <RouterLink to="/stock">See all on the Stock page</RouterLink>
        </Link>
      )}
    </Panel>
  )
}

function PriceChanges() {
  const { data, error } = useQuery({
    queryKey: ["dashboard", "price-changes"],
    queryFn: () => DashboardService.readPriceChanges({ days: 365, limit: 12 }),
  })
  const rows = data ?? []
  return (
    <Panel title="Price changes (last 12 months)">
      {error ? (
        <Text color="red.fg">{apiErrorMessage(error)}</Text>
      ) : rows.length === 0 ? (
        <Text color="fg.muted">
          No supplier price changed in the last year.
        </Text>
      ) : (
        <Table.Root size="sm">
          <Table.Header>
            <Table.Row>
              <Table.ColumnHeader>Item</Table.ColumnHeader>
              <Table.ColumnHeader>Since</Table.ColumnHeader>
              <Table.ColumnHeader textAlign="end">Old → new</Table.ColumnHeader>
              <Table.ColumnHeader textAlign="end">Change</Table.ColumnHeader>
            </Table.Row>
          </Table.Header>
          <Table.Body>
            {rows.map((c) => {
              const pct = Number(c.change_pct)
              return (
                <Table.Row key={c.supplier_item_id}>
                  <Table.Cell>
                    <Text fontWeight="medium">{c.item_name}</Text>
                    <Text fontSize="xs" color="fg.muted">
                      {c.supplier_name}
                      {c.pack_label ? ` · ${c.pack_label}` : ""}
                    </Text>
                  </Table.Cell>
                  <Table.Cell>{dateOnly(c.effective_from)}</Table.Cell>
                  <Table.Cell textAlign="end" whiteSpace="nowrap">
                    {money(c.old_price)} → {money(c.new_price)}
                  </Table.Cell>
                  <Table.Cell textAlign="end">
                    <Badge colorPalette={pct > 0 ? "red" : "sage"}>
                      {pct > 0 ? "▲" : "▼"} {Math.abs(pct)}%
                    </Badge>
                  </Table.Cell>
                </Table.Row>
              )
            })}
          </Table.Body>
        </Table.Root>
      )}
    </Panel>
  )
}
