import {
  Badge,
  Box,
  Button,
  Container,
  Flex,
  Heading,
  SimpleGrid,
  Table,
  Tabs,
  Text,
} from "@chakra-ui/react"
import { useQuery } from "@tanstack/react-query"
import { createFileRoute, useNavigate } from "@tanstack/react-router"
import { useEffect, useState } from "react"
import { FiDownload } from "react-icons/fi"

import { type OrderStatus, ReportsService } from "@/client"
import usePrograms from "@/components/Academic/usePrograms"
import { downloadFile } from "@/components/Orders/download"
import { OrderStatusBadge, money } from "@/components/Orders/status"
import useSemesterPicker from "@/components/Orders/useSemesterPicker"
import DistributionReport from "@/components/Reports/DistributionReport"
import FilterSelect from "@/components/Resource/FilterSelect"
import { apiErrorMessage } from "@/components/Resource/apiError"
import { formatQty } from "@/components/Resource/format"
import useCustomToast from "@/hooks/useCustomToast"
import usePermissions from "@/hooks/usePermissions"

type Search = {
  tab?: "distribution"
  programId?: string
  semesterId?: string
  week?: number
  poId?: string
}
const text = (v: unknown) => (typeof v === "string" ? v : undefined)

export const Route = createFileRoute("/_layout/reports")({
  component: Reports,
  // Order and purchase order pages link here with their week or purchase order.
  validateSearch: (s: Record<string, unknown>): Search => ({
    tab: s.tab === "distribution" ? "distribution" : undefined,
    programId: text(s.programId),
    semesterId: text(s.semesterId),
    week: Number(s.week) > 0 ? Number(s.week) : undefined,
    poId: text(s.poId),
  }),
})

function Reports() {
  const search = Route.useSearch()
  const navigate = useNavigate()
  return (
    <Container maxW="full" pb={12}>
      <Tabs.Root
        value={search.tab ?? "program"}
        onValueChange={(e) =>
          navigate({
            to: "/reports",
            search: e.value === "distribution" ? { tab: "distribution" } : {},
          })
        }
        variant="subtle"
        pt={8}
        lazyMount
        unmountOnExit
      >
        <Tabs.List>
          <Tabs.Trigger value="program">Program report</Tabs.Trigger>
          <Tabs.Trigger value="distribution">Distribution</Tabs.Trigger>
        </Tabs.List>
        <Tabs.Content value="program">
          <ProgramReport />
        </Tabs.Content>
        <Tabs.Content value="distribution">
          <DistributionReport
            key={`${search.poId}:${search.semesterId}:${search.week}:${search.programId}`}
            initial={search}
          />
        </Tabs.Content>
      </Tabs.Root>
    </Container>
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

function ProgramReport() {
  const { can } = usePermissions()
  const { programs, manageable } = usePrograms()
  const choices = can("orders:approve_purchasing") ? programs : manageable
  const { semesters, semesterId, setSemesterId, weeks } = useSemesterPicker()
  const [programId, setProgramId] = useState("")
  const [weekFrom, setWeekFrom] = useState("1")
  const [weekTo, setWeekTo] = useState("")
  const [busy, setBusy] = useState(false)
  const { showErrorToast } = useCustomToast()

  useEffect(() => {
    if (!programId && choices.length) setProgramId(choices[0].id)
  }, [choices, programId])
  useEffect(() => {
    if (weeks) setWeekTo(String(weeks))
    setWeekFrom("1")
  }, [weeks])

  const from = Number(weekFrom)
  const to = Number(weekTo || weeks || 1)
  const ready = !!programId && !!semesterId && from <= to
  const { data, error, isFetching } = useQuery({
    queryKey: ["reports", "program", programId, semesterId, from, to],
    queryFn: () =>
      ReportsService.readProgramReport({
        programId,
        semesterId,
        weekFrom: from,
        weekTo: to,
      }),
    enabled: ready,
  })

  const weekOptions = Array.from({ length: Math.max(weeks, 1) }, (_, i) => ({
    value: String(i + 1),
    label: `Week ${i + 1}`,
  }))

  const download = async () => {
    setBusy(true)
    try {
      const q = new URLSearchParams({
        program_id: programId,
        semester_id: semesterId,
        week_from: String(from),
        week_to: String(to),
      })
      await downloadFile(
        `/reports/program/export?${q.toString()}`,
        "program-report.xlsx",
      )
    } catch (e) {
      showErrorToast(e instanceof Error ? e.message : "Download failed")
    } finally {
      setBusy(false)
    }
  }

  const rows = (data?.categories ?? []).flatMap((c) => c.rows)
  const noSupplier = rows.filter((r) => !r.supplier_name).length
  const unpriced = rows.filter((r) => Number(r.unpriced_packs) > 0).length

  return (
    <Box>
      <Heading size="lg" pt={4}>
        Program report
      </Heading>
      <Text color="fg.muted" mb={4}>
        What a program ordered over a range of weeks: quantities, packs, price
        and cost per item, with category subtotals.
      </Text>
      <Flex gap={3} mb={4} wrap="wrap" align="center">
        <FilterSelect
          label="Program"
          value={programId}
          onChange={setProgramId}
          options={choices.map((p) => ({ value: p.id, label: p.name }))}
        />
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
          label="From week"
          value={weekFrom}
          onChange={setWeekFrom}
          options={weekOptions}
        />
        <FilterSelect
          label="To week"
          value={String(to)}
          onChange={setWeekTo}
          options={weekOptions}
        />
        <Button
          variant="outline"
          colorPalette="brand"
          onClick={download}
          loading={busy}
          disabled={!ready || !data?.item_count}
        >
          <FiDownload /> Download (.xlsx)
        </Button>
      </Flex>

      {from > to ? (
        <Text color="red.fg">"From week" must not be after "To week".</Text>
      ) : error ? (
        <Text color="red.fg">{apiErrorMessage(error)}</Text>
      ) : !data ? (
        <Text color="fg.muted">{isFetching ? "Loading…" : ""}</Text>
      ) : (
        <>
          <SimpleGrid columns={{ base: 1, md: 3 }} gap={4} mb={4}>
            <Stat label="Total cost" value={money(data.total)} />
            <Stat label="Items" value={String(data.item_count)} />
            <Stat label="Weekly orders" value={String(data.orders.length)} />
          </SimpleGrid>
          {data.orders.length > 0 && (
            <Flex gap={2} wrap="wrap" mb={4} align="center">
              <Text fontSize="sm" color="fg.muted">
                Orders included:
              </Text>
              {data.orders.map((o) => (
                <Flex key={o.order_id} gap={1} align="center">
                  <Text fontSize="sm">Week {o.week_no}</Text>
                  <OrderStatusBadge status={o.status as OrderStatus} />
                </Flex>
              ))}
            </Flex>
          )}
          {data.item_count === 0 ? (
            <Text color="fg.muted" py={8} textAlign="center">
              No orders for this program in these weeks.
            </Text>
          ) : (
            <Table.Root size="sm" bg="bg.panel" borderRadius="md">
              <Table.Header>
                <Table.Row>
                  <Table.ColumnHeader>Item</Table.ColumnHeader>
                  <Table.ColumnHeader textAlign="end">
                    Needed
                  </Table.ColumnHeader>
                  <Table.ColumnHeader textAlign="end">
                    On hand used
                  </Table.ColumnHeader>
                  <Table.ColumnHeader textAlign="end">
                    To order
                  </Table.ColumnHeader>
                  <Table.ColumnHeader textAlign="end">Packs</Table.ColumnHeader>
                  <Table.ColumnHeader>Pack</Table.ColumnHeader>
                  <Table.ColumnHeader>Supplier</Table.ColumnHeader>
                  <Table.ColumnHeader textAlign="end">
                    Avg price / pack
                  </Table.ColumnHeader>
                  <Table.ColumnHeader textAlign="end">Cost</Table.ColumnHeader>
                  <Table.ColumnHeader>Weeks</Table.ColumnHeader>
                </Table.Row>
              </Table.Header>
              <Table.Body>
                {data.categories.flatMap((cat) => [
                  <Table.Row key={`h-${cat.name}`} bg="bg.muted">
                    <Table.Cell colSpan={10} fontWeight="semibold">
                      {cat.name}
                    </Table.Cell>
                  </Table.Row>,
                  ...cat.rows.map((r) => (
                    <Table.Row key={r.item_id}>
                      <Table.Cell>
                        <Text>{r.item_name}</Text>
                        <Text fontSize="xs" color="fg.muted">
                          {r.item_code}
                          {r.subcategory_name ? ` · ${r.subcategory_name}` : ""}
                        </Text>
                      </Table.Cell>
                      <Table.Cell textAlign="end">
                        {formatQty(r.requested_qty, r.unit)}
                      </Table.Cell>
                      <Table.Cell textAlign="end">
                        {formatQty(r.on_hand_used, r.unit)}
                      </Table.Cell>
                      <Table.Cell textAlign="end">
                        {formatQty(r.net_qty, r.unit)}
                      </Table.Cell>
                      <Table.Cell textAlign="end">
                        {Number(r.packs).toLocaleString()}
                      </Table.Cell>
                      <Table.Cell>
                        {r.pack_label ?? (Number(r.packs) ? "Several" : "–")}
                      </Table.Cell>
                      <Table.Cell>
                        {r.supplier_name ?? (
                          <Badge colorPalette="gold">No supplier</Badge>
                        )}
                      </Table.Cell>
                      <Table.Cell textAlign="end">
                        {money(r.unit_price)}
                      </Table.Cell>
                      <Table.Cell textAlign="end">{money(r.cost)}</Table.Cell>
                      <Table.Cell>{r.weeks.join(", ")}</Table.Cell>
                    </Table.Row>
                  )),
                  <Table.Row key={`t-${cat.name}`}>
                    <Table.Cell colSpan={8} textAlign="end" color="fg.muted">
                      {cat.name} total
                    </Table.Cell>
                    <Table.Cell textAlign="end" fontWeight="semibold">
                      {money(cat.cost)}
                    </Table.Cell>
                    <Table.Cell />
                  </Table.Row>,
                ])}
                <Table.Row>
                  <Table.Cell colSpan={8} textAlign="end" fontWeight="semibold">
                    Program total
                  </Table.Cell>
                  <Table.Cell textAlign="end" fontWeight="bold">
                    {money(data.total)}
                  </Table.Cell>
                  <Table.Cell />
                </Table.Row>
              </Table.Body>
            </Table.Root>
          )}
          <Text fontSize="xs" color="fg.muted" mt={2}>
            Cost is packs × the price frozen on each order; cancelled orders are
            left out.
            {noSupplier > 0 &&
              ` ${noSupplier} item(s) have no supplier, so no packs or cost.`}
            {unpriced > 0 &&
              ` ${unpriced} item(s) have packs without a price; those packs aren't in the cost.`}
          </Text>
        </>
      )}
    </Box>
  )
}
