import {
  Button,
  Container,
  EmptyState,
  Flex,
  Heading,
  Table,
  Text,
  VStack,
} from "@chakra-ui/react"
import {
  keepPreviousData,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query"
import { createFileRoute, useNavigate } from "@tanstack/react-router"
import { useEffect, useState } from "react"
import { FiFileText } from "react-icons/fi"

import { PurchaseOrderService, type PurchaseOrderStatus } from "@/client"
import {
  PurchaseOrderStatusBadge,
  money,
  poNumber,
} from "@/components/Orders/status"
import useSemesterPicker from "@/components/Orders/useSemesterPicker"
import FilterSelect from "@/components/Resource/FilterSelect"
import { apiErrorMessage } from "@/components/Resource/apiError"
import { dateOnly } from "@/components/Resource/format"
import useCustomToast from "@/hooks/useCustomToast"
import usePermissions from "@/hooks/usePermissions"

type Search = { semesterId?: string; week?: number }

export const Route = createFileRoute("/_layout/purchase-orders/")({
  component: PurchaseOrders,
  validateSearch: (s: Record<string, unknown>): Search => ({
    semesterId: typeof s.semesterId === "string" ? s.semesterId : undefined,
    week: Number(s.week) > 0 ? Number(s.week) : undefined,
  }),
})

const STATUSES: { value: PurchaseOrderStatus; label: string }[] = [
  { value: "draft", label: "Draft" },
  { value: "sent", label: "Sent" },
  { value: "cancelled", label: "Cancelled" },
]

function PurchaseOrders() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { can } = usePermissions()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const initial = Route.useSearch()
  const { semesters, semesterId, setSemesterId, weeks } = useSemesterPicker()
  const [week, setWeek] = useState(initial.week ? String(initial.week) : "")
  const [status, setStatus] = useState("")
  const [creating, setCreating] = useState(false)
  // A link from an order passes its semester and week.
  useEffect(() => {
    if (initial.semesterId) setSemesterId(initial.semesterId)
  }, [initial.semesterId, setSemesterId])
  const sem = semesterId

  const { data, error, isPlaceholderData } = useQuery({
    queryKey: ["purchase-orders", sem, week, status],
    queryFn: () =>
      PurchaseOrderService.readPurchaseOrders({
        semesterId: sem || undefined,
        weekNo: week ? Number(week) : undefined,
        status: (status || undefined) as PurchaseOrderStatus | undefined,
        limit: 200,
      }),
    placeholderData: keepPreviousData,
  })
  const rows = data?.data ?? []

  const create = async () => {
    setCreating(true)
    try {
      const r = await PurchaseOrderService.generatePurchaseOrders({
        requestBody: { semester_id: sem, week_no: Number(week) },
      })
      showSuccessToast(
        r.lines_assigned
          ? `${r.lines_assigned} lines put on ${r.purchase_orders.length} purchase order(s).`
          : "Every line is already on a purchase order.",
      )
      if (r.lines_without_supplier)
        showErrorToast(
          `${r.lines_without_supplier} line(s) have no supplier: set one on the item and adjust the order.`,
        )
      queryClient.invalidateQueries({ queryKey: ["purchase-orders"] })
    } catch (err) {
      showErrorToast(apiErrorMessage(err))
    } finally {
      setCreating(false)
    }
  }

  return (
    <Container maxW="full" pb={12}>
      <Heading size="lg" pt={12}>
        Purchase Orders
      </Heading>
      <Text color="fg.muted" mt={1}>
        One purchase order per supplier for a week, covering every program's
        approved order. Sending all of an order's purchase orders marks it
        ordered.
      </Text>
      <Flex gap={3} my={4} wrap="wrap" align="center">
        <FilterSelect
          label="Semester"
          value={sem}
          onChange={setSemesterId}
          options={semesters.map((s) => ({
            value: s.semester_id,
            label: s.semester_name,
          }))}
        />
        <FilterSelect
          label="Week"
          value={week}
          onChange={setWeek}
          allLabel="All weeks"
          options={Array.from({ length: Math.max(weeks, 1) }, (_, i) => ({
            value: String(i + 1),
            label: `Week ${i + 1}`,
          }))}
        />
        <FilterSelect
          label="Status"
          value={status}
          onChange={setStatus}
          allLabel="Draft and sent"
          options={STATUSES}
        />
        {can("orders:approve_purchasing") && (
          <Button
            size="sm"
            onClick={create}
            loading={creating}
            disabled={!sem || !week}
            title={!week ? "Choose a week first" : undefined}
          >
            Create purchase orders for the week
          </Button>
        )}
      </Flex>
      {error ? (
        <Text color="red.fg">{apiErrorMessage(error)}</Text>
      ) : rows.length === 0 ? (
        <EmptyState.Root>
          <EmptyState.Content>
            <EmptyState.Indicator>
              <FiFileText />
            </EmptyState.Indicator>
            <VStack textAlign="center">
              <EmptyState.Title>No purchase orders</EmptyState.Title>
              <EmptyState.Description>
                Approve the week's orders for purchasing, then choose the week
                and create them here.
              </EmptyState.Description>
            </VStack>
          </EmptyState.Content>
        </EmptyState.Root>
      ) : (
        <Table.Root size="sm" bg="bg.panel" borderRadius="md">
          <Table.Header>
            <Table.Row>
              <Table.ColumnHeader>Number</Table.ColumnHeader>
              <Table.ColumnHeader>Supplier</Table.ColumnHeader>
              <Table.ColumnHeader>Semester</Table.ColumnHeader>
              <Table.ColumnHeader>Week</Table.ColumnHeader>
              <Table.ColumnHeader>Status</Table.ColumnHeader>
              <Table.ColumnHeader textAlign="end">Lines</Table.ColumnHeader>
              <Table.ColumnHeader textAlign="end">Total</Table.ColumnHeader>
              <Table.ColumnHeader>Deliver by</Table.ColumnHeader>
              <Table.ColumnHeader>Sent</Table.ColumnHeader>
              <Table.ColumnHeader w="1%" />
            </Table.Row>
          </Table.Header>
          <Table.Body>
            {rows.map((p) => (
              <Table.Row key={p.id} opacity={isPlaceholderData ? 0.5 : 1}>
                <Table.Cell fontWeight="medium">
                  {poNumber(p.number)}
                </Table.Cell>
                <Table.Cell>{p.supplier_name}</Table.Cell>
                <Table.Cell>{p.semester_name}</Table.Cell>
                <Table.Cell>{p.week_no}</Table.Cell>
                <Table.Cell>
                  <PurchaseOrderStatusBadge
                    status={p.status}
                    received={p.fully_received}
                  />
                </Table.Cell>
                <Table.Cell textAlign="end">{p.line_count}</Table.Cell>
                <Table.Cell textAlign="end">{money(p.total_cost)}</Table.Cell>
                <Table.Cell>{dateOnly(p.expected_date)}</Table.Cell>
                <Table.Cell>{dateOnly(p.sent_at)}</Table.Cell>
                <Table.Cell>
                  <Button
                    size="xs"
                    variant="outline"
                    onClick={() =>
                      navigate({
                        to: "/purchase-orders/$poId",
                        params: { poId: p.id },
                      })
                    }
                  >
                    Open
                  </Button>
                </Table.Cell>
              </Table.Row>
            ))}
          </Table.Body>
        </Table.Root>
      )}
    </Container>
  )
}
