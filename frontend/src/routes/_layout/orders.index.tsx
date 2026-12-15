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
import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { createFileRoute, useNavigate } from "@tanstack/react-router"
import { useState } from "react"
import { FiShoppingCart } from "react-icons/fi"

import { OrderService, type OrderStatus } from "@/client"
import usePrograms from "@/components/Academic/usePrograms"
import { OrderStatusBadge, money } from "@/components/Orders/status"
import useSemesterPicker from "@/components/Orders/useSemesterPicker"
import FilterSelect from "@/components/Resource/FilterSelect"
import { apiErrorMessage } from "@/components/Resource/apiError"
import { dateOnly } from "@/components/Resource/format"
import {
  PaginationItems,
  PaginationNextTrigger,
  PaginationPrevTrigger,
  PaginationRoot,
} from "@/components/ui/pagination.tsx"

export const Route = createFileRoute("/_layout/orders/")({
  component: Orders,
})

const PAGE = 25
const STATUSES: { value: OrderStatus; label: string }[] = [
  { value: "draft", label: "Draft" },
  { value: "finalized", label: "Finalized" },
  { value: "purchasing_approved", label: "Approved for purchasing" },
  { value: "ordered", label: "Ordered" },
  { value: "received", label: "Received" },
  { value: "cancelled", label: "Cancelled" },
]

function Orders() {
  const navigate = useNavigate()
  const { manageable } = usePrograms()
  const { semesters } = useSemesterPicker()
  const [programId, setProgramId] = useState("")
  const [semesterId, setSemesterId] = useState("")
  const [status, setStatus] = useState("")
  const [page, setPage] = useState(1)

  const { data, error, isPlaceholderData } = useQuery({
    queryKey: ["orders", "list", programId, semesterId, status, page],
    queryFn: () =>
      OrderService.readOrders({
        programId: programId || undefined,
        semesterId: semesterId || undefined,
        status: (status || undefined) as OrderStatus | undefined,
        skip: (page - 1) * PAGE,
        limit: PAGE,
      }),
    placeholderData: keepPreviousData,
  })
  const rows = data?.data ?? []
  const filter = (set: (v: string) => void) => (v: string) => {
    set(v)
    setPage(1)
  }

  return (
    <Container maxW="full" pb={12}>
      <Heading size="lg" pt={12}>
        Orders
      </Heading>
      <Text color="fg.muted" mt={1}>
        Consolidated weekly orders: finalize, download, approve for purchasing
        and record deliveries.
      </Text>
      <Flex gap={3} my={4} wrap="wrap">
        <FilterSelect
          label="Program"
          value={programId}
          onChange={filter(setProgramId)}
          allLabel="All programs"
          options={manageable.map((p) => ({ value: p.id, label: p.name }))}
        />
        <FilterSelect
          label="Semester"
          value={semesterId}
          onChange={filter(setSemesterId)}
          allLabel="All semesters"
          options={semesters.map((s) => ({
            value: s.semester_id,
            label: s.semester_name,
          }))}
        />
        <FilterSelect
          label="Status"
          value={status}
          onChange={filter(setStatus)}
          allLabel="Open and closed (not cancelled)"
          options={STATUSES}
        />
      </Flex>
      {error ? (
        <Text color="red.fg">{apiErrorMessage(error)}</Text>
      ) : rows.length === 0 ? (
        <EmptyState.Root>
          <EmptyState.Content>
            <EmptyState.Indicator>
              <FiShoppingCart />
            </EmptyState.Indicator>
            <VStack textAlign="center">
              <EmptyState.Title>No orders</EmptyState.Title>
              <EmptyState.Description>
                Consolidate a week on the Order Board to create one.
              </EmptyState.Description>
            </VStack>
          </EmptyState.Content>
        </EmptyState.Root>
      ) : (
        <Table.Root size="sm" bg="bg.panel" borderRadius="md">
          <Table.Header>
            <Table.Row>
              <Table.ColumnHeader>Program</Table.ColumnHeader>
              <Table.ColumnHeader>Semester</Table.ColumnHeader>
              <Table.ColumnHeader>Week</Table.ColumnHeader>
              <Table.ColumnHeader>Status</Table.ColumnHeader>
              <Table.ColumnHeader textAlign="end">Requests</Table.ColumnHeader>
              <Table.ColumnHeader textAlign="end">Lines</Table.ColumnHeader>
              <Table.ColumnHeader textAlign="end">Cost</Table.ColumnHeader>
              <Table.ColumnHeader>Consolidated</Table.ColumnHeader>
              <Table.ColumnHeader w="1%" />
            </Table.Row>
          </Table.Header>
          <Table.Body>
            {rows.map((o) => (
              <Table.Row key={o.id} opacity={isPlaceholderData ? 0.5 : 1}>
                <Table.Cell fontWeight="medium">{o.program_name}</Table.Cell>
                <Table.Cell>{o.semester_name}</Table.Cell>
                <Table.Cell>{o.week_no}</Table.Cell>
                <Table.Cell>
                  <OrderStatusBadge status={o.status} />
                </Table.Cell>
                <Table.Cell textAlign="end">{o.request_count}</Table.Cell>
                <Table.Cell textAlign="end">{o.line_count}</Table.Cell>
                <Table.Cell textAlign="end">{money(o.total_cost)}</Table.Cell>
                <Table.Cell>{dateOnly(o.consolidated_at)}</Table.Cell>
                <Table.Cell>
                  <Button
                    size="xs"
                    variant="outline"
                    onClick={() =>
                      navigate({
                        to: "/orders/$orderId",
                        params: { orderId: o.id },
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
      {(data?.count ?? 0) > PAGE && (
        <Flex justify="flex-end" mt={4}>
          <PaginationRoot
            count={data?.count ?? 0}
            pageSize={PAGE}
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
    </Container>
  )
}
