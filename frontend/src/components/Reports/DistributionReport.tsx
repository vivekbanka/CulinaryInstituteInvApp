import {
  Alert,
  Badge,
  Box,
  Button,
  Flex,
  Heading,
  Stack,
  Table,
  Text,
} from "@chakra-ui/react"
import { useQuery } from "@tanstack/react-query"
import { Link as RouterLink } from "@tanstack/react-router"
import { useEffect, useState } from "react"
import { FiDownload } from "react-icons/fi"

import {
  type DistributionGroup,
  type DistributionLeftover,
  LocationService,
  type OrderStatus,
  ReportsService,
} from "@/client"
import usePrograms from "@/components/Academic/usePrograms"
import { downloadFile } from "@/components/Orders/download"
import { OrderStatusBadge, poNumber } from "@/components/Orders/status"
import useSemesterPicker from "@/components/Orders/useSemesterPicker"
import FilterSelect from "@/components/Resource/FilterSelect"
import { apiErrorMessage } from "@/components/Resource/apiError"
import { formatQty } from "@/components/Resource/format"
import useCustomToast from "@/hooks/useCustomToast"
import usePermissions from "@/hooks/usePermissions"

type Level = "1" | "2" | "3" | "4" | "5" | "none" | "event"
const LEVELS: { value: Level; label: string }[] = [
  { value: "1", label: "Level 1" },
  { value: "2", label: "Level 2" },
  { value: "3", label: "Level 3" },
  { value: "4", label: "Level 4" },
  { value: "5", label: "Level 5" },
  { value: "none", label: "No level" },
  { value: "event", label: "Events" },
]

function GroupTable({ group }: { group: DistributionGroup }) {
  return (
    <Box>
      <Heading size="sm">{group.label}</Heading>
      <Text fontSize="sm" color="fg.muted" mb={2}>
        {group.courses
          .map(
            (c) =>
              `${c.name} (${c.count} ${
                group.is_event ? "portions" : "students"
              })`,
          )
          .join(", ")}
      </Text>
      <Table.Root size="sm" bg="bg.panel" borderRadius="md">
        <Table.Header>
          <Table.Row>
            <Table.ColumnHeader>Item</Table.ColumnHeader>
            <Table.ColumnHeader textAlign="end">Needed</Table.ColumnHeader>
            <Table.ColumnHeader textAlign="end">From stock</Table.ColumnHeader>
            <Table.ColumnHeader textAlign="end">
              From delivery
            </Table.ColumnHeader>
            <Table.ColumnHeader textAlign="end">Short</Table.ColumnHeader>
          </Table.Row>
        </Table.Header>
        <Table.Body>
          {group.rows.map((r) => (
            <Table.Row key={r.item_id}>
              <Table.Cell>
                <Text>{r.item_name}</Text>
                <Text fontSize="xs" color="fg.muted">
                  {r.item_code}
                </Text>
              </Table.Cell>
              <Table.Cell textAlign="end">
                {formatQty(r.needed, r.unit)}
              </Table.Cell>
              <Table.Cell textAlign="end">
                {formatQty(r.from_stock, r.unit)}
              </Table.Cell>
              <Table.Cell textAlign="end" fontWeight="semibold">
                {formatQty(r.from_delivery, r.unit)}
              </Table.Cell>
              <Table.Cell textAlign="end">
                {r.status === "complete" ? (
                  "–"
                ) : (
                  <>
                    {r.status === "not_received" && (
                      <Badge colorPalette="gold" mr={2}>
                        Not received
                      </Badge>
                    )}
                    <Text as="span" color="red.fg" fontWeight="semibold">
                      {formatQty(r.short, r.unit)}
                    </Text>
                  </>
                )}
              </Table.Cell>
            </Table.Row>
          ))}
        </Table.Body>
      </Table.Root>
    </Box>
  )
}

function Leftovers({ rows }: { rows: DistributionLeftover[] }) {
  return (
    <Box>
      <Heading size="sm">Return to storage</Heading>
      <Text fontSize="sm" color="fg.muted" mb={2}>
        Delivered beyond what the week needs.
      </Text>
      <Table.Root size="sm" bg="bg.panel" borderRadius="md">
        <Table.Body>
          {rows.map((x) => (
            <Table.Row key={x.item_id}>
              <Table.Cell>
                <Text>{x.item_name}</Text>
                <Text fontSize="xs" color="fg.muted">
                  {x.item_code}
                </Text>
              </Table.Cell>
              <Table.Cell textAlign="end">
                {formatQty(x.qty, x.unit)}
              </Table.Cell>
            </Table.Row>
          ))}
        </Table.Body>
      </Table.Root>
    </Box>
  )
}

/** A received delivery split by location, then course level or event. Shows one
 *  purchase order when `initial.poId` is set, else a week's deliveries. */
export default function DistributionReport({
  initial,
}: {
  initial: {
    programId?: string
    semesterId?: string
    week?: number
    poId?: string
  }
}) {
  const { poId } = initial
  const { can } = usePermissions()
  const { programs, manageable } = usePrograms()
  const choices =
    can("orders:approve_purchasing") || can("stock:receive")
      ? programs
      : manageable
  const { semesters, semesterId, setSemesterId, weeks } = useSemesterPicker()
  const [programId, setProgramId] = useState(initial.programId ?? "")
  const [week, setWeek] = useState(String(initial.week ?? 1))
  const [locationId, setLocationId] = useState("")
  const [level, setLevel] = useState("")
  const [busy, setBusy] = useState<string | null>(null)
  const { showErrorToast } = useCustomToast()

  useEffect(() => {
    if (initial.semesterId) setSemesterId(initial.semesterId)
  }, [initial.semesterId, setSemesterId])

  const { data: locations } = useQuery({
    queryKey: ["locations", "all"],
    queryFn: () => LocationService.readLocations({ limit: 500 }),
  })
  const ready = !!poId || !!semesterId
  const { data, error, isFetching } = useQuery({
    queryKey: [
      "reports",
      "distribution",
      poId ?? [semesterId, week, programId],
      locationId,
      level,
    ],
    queryFn: () =>
      ReportsService.readDistributionReport({
        ...(poId
          ? { purchaseOrderId: poId }
          : {
              semesterId,
              weekNo: Number(week),
              programId: programId || undefined,
            }),
        locationId: locationId || undefined,
        level: (level || undefined) as Level | undefined,
      }),
    enabled: ready,
  })

  const download = async (format: "xlsx" | "pdf") => {
    setBusy(format)
    try {
      const q = new URLSearchParams({ format })
      if (poId) q.set("purchase_order_id", poId)
      else {
        q.set("semester_id", semesterId)
        q.set("week_no", week)
        if (programId) q.set("program_id", programId)
      }
      if (locationId) q.set("location_id", locationId)
      if (level) q.set("level", level)
      await downloadFile(
        `/reports/distribution/export?${q.toString()}`,
        `distribution.${format}`,
      )
    } catch (e) {
      showErrorToast(e instanceof Error ? e.message : "Download failed")
    } finally {
      setBusy(null)
    }
  }

  return (
    <Box>
      <Heading size="lg" pt={4}>
        Distribution
        {data?.purchase_order_number
          ? `: ${poNumber(data.purchase_order_number)} ${
              data.supplier_name ?? ""
            }`
          : ""}
      </Heading>
      <Text color="fg.muted" mb={4}>
        What was delivered, split by location and course level. Short deliveries
        are shared in proportion to what each level needs.
      </Text>
      <Flex gap={3} mb={4} wrap="wrap" align="center">
        {poId ? (
          <Button variant="outline" asChild>
            <RouterLink to="/reports" search={{ tab: "distribution" }}>
              Show all suppliers
            </RouterLink>
          </Button>
        ) : (
          <>
            <FilterSelect
              label="Program"
              value={programId}
              onChange={setProgramId}
              allLabel="All programs"
              options={choices.map((p) => ({ value: p.id, label: p.name }))}
            />
            <FilterSelect
              label="Semester"
              value={semesterId}
              onChange={(v) => {
                setSemesterId(v)
                setWeek("1")
              }}
              options={semesters.map((s) => ({
                value: s.semester_id,
                label: s.semester_name,
              }))}
            />
            <FilterSelect
              label="Week"
              value={week}
              onChange={setWeek}
              options={Array.from({ length: Math.max(weeks, 1) }, (_, i) => ({
                value: String(i + 1),
                label: `Week ${i + 1}`,
              }))}
            />
          </>
        )}
        <FilterSelect
          label="Location"
          value={locationId}
          onChange={setLocationId}
          allLabel="All locations"
          options={(locations?.data ?? []).map((l) => ({
            value: l.location_id,
            label: l.location_name,
          }))}
        />
        <FilterSelect
          label="Level"
          value={level}
          onChange={setLevel}
          allLabel="All levels"
          options={LEVELS}
        />
        {(["pdf", "xlsx"] as const).map((f) => (
          <Button
            key={f}
            variant="outline"
            colorPalette="brand"
            onClick={() => download(f)}
            loading={busy === f}
            disabled={!data?.locations.length || !!busy}
          >
            <FiDownload /> {f === "pdf" ? "PDF" : "Excel (.xlsx)"}
          </Button>
        ))}
      </Flex>

      {error ? (
        <Text color="red.fg">{apiErrorMessage(error)}</Text>
      ) : !data ? (
        <Text color="fg.muted">{isFetching ? "Loading…" : ""}</Text>
      ) : data.orders.length === 0 ? (
        <Text color="fg.muted" py={8} textAlign="center">
          Nothing has been received yet. Record the delivery on the week's order
          first.
        </Text>
      ) : (
        <>
          <Flex gap={4} wrap="wrap" mb={4} align="center" fontSize="sm">
            <Text color="fg.muted">
              {data.semester_name}, week {data.week_no}
            </Text>
            {data.orders.map((o) => (
              <Flex key={o.order_id} gap={2} align="center">
                <Text>{o.program_name}</Text>
                <OrderStatusBadge status={o.status as OrderStatus} />
              </Flex>
            ))}
          </Flex>
          {data.partial && (
            <Alert.Root status="warning" mb={4} borderRadius="md">
              <Alert.Indicator />
              <Alert.Title>
                Partial delivery: more packs are still expected, so these
                quantities can change.
              </Alert.Title>
            </Alert.Root>
          )}
          {data.locations.length === 0 && (
            <Text color="fg.muted" py={8} textAlign="center">
              Nothing for this location and level.
            </Text>
          )}
          <Stack gap={10}>
            {data.locations.map((loc) => (
              <Stack key={loc.location_id} gap={6}>
                <Heading size="md">{loc.location_name}</Heading>
                {loc.groups.map((g) => (
                  <GroupTable
                    key={`${g.label}:${g.courses[0]?.name ?? ""}`}
                    group={g}
                  />
                ))}
                {loc.leftovers.length > 0 && <Leftovers rows={loc.leftovers} />}
              </Stack>
            ))}
          </Stack>
        </>
      )}
    </Box>
  )
}
