import {
  Box,
  Button,
  Container,
  EmptyState,
  Flex,
  HStack,
  Heading,
  Stat,
  Table,
  Text,
  VStack,
} from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, useNavigate } from "@tanstack/react-router"
import { useEffect, useState } from "react"
import { FiClipboard } from "react-icons/fi"

import { type BoardRow, OrderRequestService, OrderService } from "@/client"
import { personLabel } from "@/components/Academic/AssignPeopleDialog"
import usePrograms from "@/components/Academic/usePrograms"
import {
  OrderStatusBadge,
  RequestStatusBadge,
  money,
} from "@/components/Orders/status"
import useSemesterPicker from "@/components/Orders/useSemesterPicker"
import FilterSelect from "@/components/Resource/FilterSelect"
import ResourceFormDialog from "@/components/Resource/ResourceFormDialog"
import { apiErrorMessage } from "@/components/Resource/apiError"
import useCustomToast from "@/hooks/useCustomToast"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/order-board")({
  component: OrderBoardPage,
})

const RETURN_FIELDS = [
  {
    name: "note",
    label: "What needs to change?",
    type: "textarea" as const,
    required: true,
  },
]
const RETURN_INITIAL = { note: "" }

function OrderBoardPage() {
  const { can } = usePermissions()
  const { manageable } = usePrograms()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const { semesters, semesterId, setSemesterId, weeks } = useSemesterPicker()
  const [programId, setProgramId] = useState("")
  const [week, setWeek] = useState(1)
  const [returning, setReturning] = useState<BoardRow | null>(null)
  const [busy, setBusy] = useState<string | null>(null)

  useEffect(() => {
    if (!programId && manageable.length) setProgramId(manageable[0].id)
  }, [manageable, programId])

  const ready = !!programId && !!semesterId
  const { data: board, error } = useQuery({
    queryKey: ["orders", "board", programId, semesterId, week],
    queryFn: () =>
      OrderService.readOrderBoard({ programId, semesterId, weekNo: week }),
    enabled: ready,
  })
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["orders"] })
    queryClient.invalidateQueries({ queryKey: ["order-requests"] })
  }

  const rows = board?.rows ?? []
  const submitted = rows.filter(
    (r) =>
      r.request?.status === "submitted" || r.request?.status === "consolidated",
  ).length
  const missing = rows.filter(
    (r) =>
      !r.request ||
      r.request.status === "draft" ||
      r.request.status === "returned",
  ).length
  const waiting = rows.filter((r) => r.request?.status === "submitted").length
  const order = board?.order
  const canConsolidate =
    can("orders:consolidate") && (!order || order.status === "draft")

  const openRequest = async (row: BoardRow) => {
    if (row.request) {
      navigate({
        to: "/requests/$requestId",
        params: { requestId: row.request.id },
      })
      return
    }
    setBusy(row.offering_id)
    try {
      const r = await OrderRequestService.openOrderRequest({
        requestBody: { offering_id: row.offering_id, week_no: week },
      })
      navigate({ to: "/requests/$requestId", params: { requestId: r.id } })
    } catch (err) {
      showErrorToast(apiErrorMessage(err))
    } finally {
      setBusy(null)
    }
  }

  /** Create and submit every missing request from the course plans, then
   *  consolidate the week (all levels) and open the order. */
  const orderFromPlans = async () => {
    const week_ = {
      program_id: programId,
      semester_id: semesterId,
      week_no: week,
    }
    setBusy("plans")
    try {
      const res = await OrderService.createRequestsFromPlans({
        requestBody: week_,
      })
      refresh()
      const notes = [
        res.drafts_left?.length &&
          `left as draft (not in the order): ${res.drafts_left.join(", ")}`,
        res.no_plan?.length &&
          `no plan for this week: ${res.no_plan.join(", ")}`,
      ].filter(Boolean)
      if (res.errors?.length) showErrorToast(res.errors.join("; "))
      if (!res.created?.length && !res.already?.length) {
        showErrorToast(
          notes.length
            ? `Nothing to order. ${notes.join("; ")}.`
            : "No course of this program runs in this week.",
        )
        return
      }
      const o = await OrderService.consolidateOrder({ requestBody: week_ })
      refresh()
      showSuccessToast(
        `${
          res.created?.length ?? 0
        } request(s) created from course plans; order consolidated.` +
          (notes.length ? ` Note: ${notes.join("; ")}.` : ""),
      )
      navigate({ to: "/orders/$orderId", params: { orderId: o.id } })
    } catch (err) {
      showErrorToast(apiErrorMessage(err))
    } finally {
      setBusy(null)
    }
  }

  const consolidate = async () => {
    setBusy("consolidate")
    try {
      const o = await OrderService.consolidateOrder({
        requestBody: {
          program_id: programId,
          semester_id: semesterId,
          week_no: week,
        },
      })
      refresh()
      showSuccessToast("Order consolidated.")
      navigate({ to: "/orders/$orderId", params: { orderId: o.id } })
    } catch (err) {
      showErrorToast(apiErrorMessage(err))
    } finally {
      setBusy(null)
    }
  }

  return (
    <Container maxW="full" pb={12}>
      <Heading size="lg" pt={12}>
        Order Board
      </Heading>
      <Text color="fg.muted" mt={1}>
        Who has submitted for the week, who is missing, and the week's
        consolidated order.
      </Text>
      <Flex gap={3} my={4} wrap="wrap" align="center">
        <FilterSelect
          label="Program"
          value={programId}
          onChange={setProgramId}
          options={manageable.map((p) => ({ value: p.id, label: p.name }))}
        />
        <FilterSelect
          label="Semester"
          value={semesterId}
          onChange={(v) => {
            setSemesterId(v)
            setWeek(1)
          }}
          options={semesters.map((s) => ({
            value: s.semester_id,
            label: s.semester_name,
          }))}
        />
        <FilterSelect
          label="Week"
          value={String(week)}
          onChange={(v) => setWeek(Number(v))}
          options={Array.from({ length: Math.max(weeks, 1) }, (_, i) => ({
            value: String(i + 1),
            label: `Week ${i + 1}`,
          }))}
        />
      </Flex>

      {error && <Text color="red.fg">{apiErrorMessage(error)}</Text>}
      {!manageable.length && (
        <Text color="fg.muted">You don't direct any program yet.</Text>
      )}

      {ready && board && (
        <>
          <Flex
            gap={6}
            wrap="wrap"
            align="center"
            bg="bg.panel"
            borderRadius="md"
            borderWidth="1px"
            borderColor="border"
            p={4}
            mb={4}
          >
            <Stat.Root maxW="160px">
              <Stat.Label>Submitted</Stat.Label>
              <Stat.ValueText>
                {submitted} / {rows.length}
              </Stat.ValueText>
            </Stat.Root>
            <Stat.Root maxW="160px">
              <Stat.Label>Missing</Stat.Label>
              <Stat.ValueText color={missing ? "red.fg" : undefined}>
                {missing}
              </Stat.ValueText>
            </Stat.Root>
            <Box flex="1" />
            {order && (
              <HStack gap={3}>
                <OrderStatusBadge status={order.status} />
                <Text fontSize="sm" color="fg.muted">
                  {order.line_count} line(s) · {money(order.total_cost)}
                </Text>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    navigate({
                      to: "/orders/$orderId",
                      params: { orderId: order.id },
                    })
                  }
                >
                  Open order
                </Button>
              </HStack>
            )}
            {canConsolidate && (
              <Button
                size="sm"
                variant="outline"
                colorPalette="sage"
                onClick={orderFromPlans}
                loading={busy === "plans"}
                disabled={rows.length === 0}
                title="Create every missing request from its course plan, then consolidate all levels into the week's order"
              >
                Order from course plans
              </Button>
            )}
            {canConsolidate && (
              <Button
                size="sm"
                onClick={consolidate}
                loading={busy === "consolidate"}
                disabled={!waiting && !order}
                title={
                  !waiting && !order ? "No submitted requests yet" : undefined
                }
              >
                {order ? "Re-consolidate" : "Consolidate"}
              </Button>
            )}
          </Flex>

          {rows.length === 0 ? (
            <EmptyState.Root>
              <EmptyState.Content>
                <EmptyState.Indicator>
                  <FiClipboard />
                </EmptyState.Indicator>
                <VStack textAlign="center">
                  <EmptyState.Title>No courses run this week</EmptyState.Title>
                  <EmptyState.Description>
                    Offerings appear here for the weeks they run.
                  </EmptyState.Description>
                </VStack>
              </EmptyState.Content>
            </EmptyState.Root>
          ) : (
            <Table.Root size="sm" bg="bg.panel" borderRadius="md">
              <Table.Header>
                <Table.Row>
                  <Table.ColumnHeader>Course</Table.ColumnHeader>
                  <Table.ColumnHeader>Level</Table.ColumnHeader>
                  <Table.ColumnHeader>Location</Table.ColumnHeader>
                  <Table.ColumnHeader>Students</Table.ColumnHeader>
                  <Table.ColumnHeader>Faculty</Table.ColumnHeader>
                  <Table.ColumnHeader>Request</Table.ColumnHeader>
                  <Table.ColumnHeader>Entered by</Table.ColumnHeader>
                  <Table.ColumnHeader w="1%" />
                </Table.Row>
              </Table.Header>
              <Table.Body>
                {rows.map((row) => (
                  <Table.Row key={row.offering_id}>
                    <Table.Cell fontWeight="medium">
                      {row.course_name}
                    </Table.Cell>
                    <Table.Cell>
                      {row.course_level ? `L${row.course_level}` : "–"}
                    </Table.Cell>
                    <Table.Cell>{row.location_name}</Table.Cell>
                    <Table.Cell>{row.student_count}</Table.Cell>
                    <Table.Cell>
                      {row.faculty?.length ? (
                        row.faculty.map(personLabel).join(", ")
                      ) : (
                        <Text color="fg.muted">Unassigned</Text>
                      )}
                    </Table.Cell>
                    <Table.Cell>
                      <RequestStatusBadge status={row.request?.status} />
                    </Table.Cell>
                    <Table.Cell>
                      {row.request?.created_by
                        ? personLabel(row.request.created_by)
                        : "–"}
                    </Table.Cell>
                    <Table.Cell>
                      <HStack justify="flex-end" gap={1}>
                        {(row.request || can("orders:request_program")) && (
                          <Button
                            size="xs"
                            variant="outline"
                            loading={busy === row.offering_id}
                            onClick={() => openRequest(row)}
                          >
                            {row.request ? "Open" : "Enter request"}
                          </Button>
                        )}
                        {can("orders:consolidate") &&
                          (row.request?.status === "submitted" ||
                            (row.request?.status === "consolidated" &&
                              order?.status === "draft")) && (
                            <Button
                              size="xs"
                              variant="ghost"
                              colorPalette="red"
                              onClick={() => setReturning(row)}
                            >
                              Return
                            </Button>
                          )}
                      </HStack>
                    </Table.Cell>
                  </Table.Row>
                ))}
              </Table.Body>
            </Table.Root>
          )}
        </>
      )}

      <ResourceFormDialog
        open={!!returning}
        onOpenChange={(o) => !o && setReturning(null)}
        title={`Return: ${returning?.course_name ?? ""}`}
        description="The faculty member sees your note, changes the request and submits it again."
        fields={RETURN_FIELDS}
        initial={RETURN_INITIAL}
        mode="create"
        submitLabel="Return"
        onSubmit={async (v) => {
          await OrderRequestService.returnOrderRequest({
            id: returning?.request?.id as string,
            requestBody: { note: v.note },
          })
          refresh()
          showSuccessToast("Request returned.")
        }}
      />
    </Container>
  )
}
