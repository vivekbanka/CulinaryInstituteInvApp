import {
  Badge,
  Box,
  Button,
  Container,
  Flex,
  Heading,
  Link,
  Progress,
  Table,
  Text,
} from "@chakra-ui/react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  Link as RouterLink,
  createFileRoute,
  useNavigate,
} from "@tanstack/react-router"
import { useMemo, useState } from "react"
import { FiPlus } from "react-icons/fi"

import {
  LocationService,
  StockAuditService,
  type StockAuditStatus,
} from "@/client"
import { money } from "@/components/Orders/status"
import FilterSelect from "@/components/Resource/FilterSelect"
import ResourceFormDialog from "@/components/Resource/ResourceFormDialog"
import { apiErrorMessage } from "@/components/Resource/apiError"
import { AuditStatusBadge, monthLabel } from "@/components/Stock/audit"
import useCustomToast from "@/hooks/useCustomToast"

export const Route = createFileRoute("/_layout/stock-audits/")({
  component: StockAudits,
})

const STATUSES: { value: StockAuditStatus; label: string }[] = [
  { value: "draft", label: "Not started" },
  { value: "counting", label: "Counting" },
  { value: "submitted", label: "Awaiting approval" },
  { value: "posted", label: "Posted" },
  { value: "cancelled", label: "Cancelled" },
]

function StockAudits() {
  const [locationId, setLocationId] = useState("")
  const [status, setStatus] = useState("")
  const [adding, setAdding] = useState(false)
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { showErrorToast } = useCustomToast()

  const { data, error } = useQuery({
    queryKey: ["stock-audits", locationId, status],
    queryFn: () =>
      StockAuditService.readStockAudits({
        locationId: locationId || undefined,
        status: (status || undefined) as StockAuditStatus | undefined,
        limit: 200,
      }),
  })
  const { data: due } = useQuery({
    queryKey: ["stock-audits", "due"],
    queryFn: () => StockAuditService.readAuditsDue(),
  })
  const { data: locs } = useQuery({
    queryKey: ["locations", "all"],
    queryFn: () => LocationService.readLocations({ limit: 500 }),
  })
  // Only locations the user can audit (the due list is already filtered).
  const auditable = (due ?? []).map((d) => ({
    value: d.location_id,
    label: d.location_name,
  }))
  const locationOptions = (locs?.data ?? [])
    .filter((l) => auditable.some((a) => a.value === l.location_id))
    .map((l) => ({ value: l.location_id, label: l.location_name }))

  const create = useMutation({
    mutationFn: (v: Record<string, string>) =>
      StockAuditService.createStockAudit({
        requestBody: {
          location_id: v.location_id,
          period: v.period,
          blind: v.blind === "yes",
          note: v.note.trim() || null,
        },
      }),
    onSuccess: (a) => {
      queryClient.invalidateQueries({ queryKey: ["stock-audits"] })
      navigate({ to: "/stock-audits/$auditId", params: { auditId: a.id } })
    },
    onError: (e) => showErrorToast(apiErrorMessage(e)),
  })
  const initial = useMemo(
    () => ({
      location_id: auditable[0]?.value ?? "",
      period: new Date().toISOString().slice(0, 10),
      blind: "no",
      note: "",
    }),
    [auditable[0]?.value],
  )

  const audits = data?.data ?? []
  return (
    <Container maxW="full" pb={12}>
      <Flex pt={12} mb={2} justify="space-between" align="center" gap={3}>
        <Heading size="lg">Stock audits</Heading>
        {auditable.length > 0 && (
          <Button colorPalette="brand" onClick={() => setAdding(true)}>
            <FiPlus /> New audit
          </Button>
        )}
      </Flex>
      <Text color="fg.muted" mb={4}>
        Each location is counted once a month. Counts are reviewed and approved
        before stock is adjusted. This month's audits are created on the 1st.
      </Text>

      {(due ?? []).length > 0 && (
        <Flex gap={3} wrap="wrap" mb={6}>
          {(due ?? []).map((d) => (
            <Box
              key={d.location_id}
              bg="bg.panel"
              borderRadius="md"
              shadow="card"
              p={4}
              minW="220px"
              borderLeftWidth="4px"
              borderLeftColor={
                d.overdue
                  ? "red.solid"
                  : d.status === "posted"
                    ? "sage.solid"
                    : "border"
              }
            >
              <Text fontSize="sm" color="fg.muted">
                {d.location_name} · {monthLabel(d.period)}
              </Text>
              <Flex gap={2} mt={1} align="center">
                <AuditStatusBadge status={d.status} />
                {d.overdue && <Badge colorPalette="red">Overdue</Badge>}
              </Flex>
              {d.audit_id && (
                <Link asChild fontSize="sm" mt={2} color="brand.fg">
                  <RouterLink
                    to="/stock-audits/$auditId"
                    params={{ auditId: d.audit_id }}
                  >
                    Open
                  </RouterLink>
                </Link>
              )}
            </Box>
          ))}
        </Flex>
      )}

      <Flex gap={3} mb={4} wrap="wrap">
        <FilterSelect
          label="Location"
          value={locationId}
          onChange={setLocationId}
          allLabel="All locations"
          options={locationOptions}
        />
        <FilterSelect
          label="Status"
          value={status}
          onChange={setStatus}
          allLabel="All statuses"
          options={STATUSES}
        />
      </Flex>

      {error ? (
        <Text color="red.fg">{apiErrorMessage(error)}</Text>
      ) : audits.length === 0 ? (
        <Text color="fg.muted" py={8} textAlign="center">
          No audits yet.
        </Text>
      ) : (
        <Table.Root size="sm" bg="bg.panel" borderRadius="md">
          <Table.Header>
            <Table.Row>
              <Table.ColumnHeader>Month</Table.ColumnHeader>
              <Table.ColumnHeader>Location</Table.ColumnHeader>
              <Table.ColumnHeader>Status</Table.ColumnHeader>
              <Table.ColumnHeader>Progress</Table.ColumnHeader>
              <Table.ColumnHeader textAlign="end">Net value</Table.ColumnHeader>
              <Table.ColumnHeader>Submitted by</Table.ColumnHeader>
              <Table.ColumnHeader>Posted by</Table.ColumnHeader>
            </Table.Row>
          </Table.Header>
          <Table.Body>
            {audits.map((a) => (
              <Table.Row key={a.id}>
                <Table.Cell>
                  <Link asChild color="brand.fg" fontWeight="medium">
                    <RouterLink
                      to="/stock-audits/$auditId"
                      params={{ auditId: a.id }}
                    >
                      {monthLabel(a.period)}
                    </RouterLink>
                  </Link>
                </Table.Cell>
                <Table.Cell>{a.location_name}</Table.Cell>
                <Table.Cell>
                  <Flex gap={1} wrap="wrap">
                    <AuditStatusBadge status={a.status} />
                    {a.overdue && <Badge colorPalette="red">Overdue</Badge>}
                    {a.blind && <Badge variant="outline">Blind</Badge>}
                  </Flex>
                </Table.Cell>
                <Table.Cell minW="160px">
                  {a.lines_total > 0 ? (
                    <Flex align="center" gap={2}>
                      <Progress.Root
                        value={(a.lines_done / a.lines_total) * 100}
                        size="sm"
                        flex="1"
                        colorPalette="sage"
                      >
                        <Progress.Track>
                          <Progress.Range />
                        </Progress.Track>
                      </Progress.Root>
                      <Text fontSize="xs" color="fg.muted">
                        {a.lines_done}/{a.lines_total}
                      </Text>
                    </Flex>
                  ) : (
                    <Text color="fg.muted">–</Text>
                  )}
                </Table.Cell>
                <Table.Cell
                  textAlign="end"
                  color={Number(a.net_value) < 0 ? "red.fg" : undefined}
                >
                  {a.net_value === null ? "Hidden" : money(a.net_value)}
                </Table.Cell>
                <Table.Cell>{a.submitted_by_name ?? "–"}</Table.Cell>
                <Table.Cell>{a.posted_by_name ?? "–"}</Table.Cell>
              </Table.Row>
            ))}
          </Table.Body>
        </Table.Root>
      )}

      <ResourceFormDialog
        open={adding}
        onOpenChange={setAdding}
        title="New stock audit"
        description="One audit per location and month. Any day picks its month."
        fields={[
          {
            name: "location_id",
            label: "Location",
            type: "select",
            required: true,
            options: auditable,
          },
          { name: "period", label: "Month", type: "date", required: true },
          {
            name: "blind",
            label: "Blind count",
            type: "select",
            required: true,
            options: [
              { value: "no", label: "No: counters see expected stock" },
              { value: "yes", label: "Yes: hide expected stock from counters" },
            ],
          },
          { name: "note", label: "Note", placeholder: "Optional" },
        ]}
        initial={initial}
        mode="create"
        submitLabel="Create"
        onSubmit={(v) => create.mutateAsync(v)}
      />
    </Container>
  )
}
