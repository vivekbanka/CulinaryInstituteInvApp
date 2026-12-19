import {
  Box,
  Button,
  Container,
  EmptyState,
  Flex,
  HStack,
  Heading,
  Link,
  Stat,
  Table,
  Text,
  VStack,
} from "@chakra-ui/react"
import { useQueries, useQueryClient } from "@tanstack/react-query"
import {
  Link as RouterLink,
  createFileRoute,
  useNavigate,
} from "@tanstack/react-router"
import { useState } from "react"
import { FiClipboard } from "react-icons/fi"

import {
  type BoardRow,
  type OrderBoard,
  OrderRequestService,
  OrderService,
} from "@/client"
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
  // "" = all programs the user manages; each program keeps its own order.
  const [programId, setProgramId] = useState("")
  const [week, setWeek] = useState(1)
  const [returning, setReturning] = useState<{
    name: string
    requestId: string
  } | null>(null)
  const [busy, setBusy] = useState<string | null>(null)

  const allPrograms = !programId
  const targets = allPrograms
    ? manageable
    : manageable.filter((p) => p.id === programId)
  const ready = targets.length > 0 && !!semesterId
  const results = useQueries({
    queries: targets.map((p) => ({
      queryKey: ["orders", "board", p.id, semesterId, week],
      queryFn: () =>
        OrderService.readOrderBoard({
          programId: p.id,
          semesterId,
          weekNo: week,
        }),
      enabled: ready,
    })),
  })
  const error = results.find((r) => r.error)?.error
  const loaded = ready && results.every((r) => r.data)
  const boards: {
    programId: string
    programName: string
    board: OrderBoard
  }[] = loaded
    ? targets.map((p, i) => ({
        programId: p.id,
        programName: p.name,
        board: results[i].data as OrderBoard,
      }))
    : []
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["orders"] })
    queryClient.invalidateQueries({ queryKey: ["order-requests"] })
  }

  const rows = boards.flatMap((b) =>
    b.board.rows.map((row) => ({
      row,
      programName: b.programName,
      order: b.board.order,
    })),
  )
  const events = boards.flatMap((b) =>
    (b.board.events ?? []).map((ev) => ({
      ev,
      programName: b.programName,
      order: b.board.order,
    })),
  )
  const submitted = rows.filter(
    ({ row: r }) =>
      r.request?.status === "submitted" || r.request?.status === "consolidated",
  ).length
  const missing = rows.filter(
    ({ row: r }) =>
      !r.request ||
      r.request.status === "draft" ||
      r.request.status === "returned",
  ).length
  const orders = boards.filter((b) => b.board.order)
  // Programs whose week can still be (re)consolidated: no order yet, or a draft.
  const open = boards.filter(
    (b) => !b.board.order || b.board.order.status === "draft",
  )
  const waitingIn = (b: OrderBoard) =>
    [...b.rows, ...(b.events ?? [])].filter(
      (r) => r.request?.status === "submitted",
    ).length
  const toConsolidate = open.filter(
    (b) => b.board.order || waitingIn(b.board) > 0,
  )
  const canConsolidate = can("orders:consolidate") && open.length > 0
  const weekOf = (id: string) => ({
    program_id: id,
    semester_id: semesterId,
    week_no: week,
  })
  const finish = (orderIds: string[], message: string) => {
    refresh()
    showSuccessToast(message)
    // One program: open its order, as before. All programs: stay on the board.
    if (!allPrograms && orderIds.length === 1)
      navigate({ to: "/orders/$orderId", params: { orderId: orderIds[0] } })
  }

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

  /** For each program whose week is still open: create and submit every
   *  missing request from the course plans, then consolidate the week. */
  const orderFromPlans = async () => {
    setBusy("plans")
    const orderIds: string[] = []
    const notes: string[] = []
    const errors: string[] = []
    let created = 0
    for (const b of open) {
      const eventsIn = (b.board.events ?? []).filter(
        (e) =>
          e.request?.status === "submitted" ||
          e.request?.status === "consolidated",
      ).length
      if (!b.board.rows.length && !eventsIn) continue
      const tag = allPrograms ? `${b.programName}: ` : ""
      try {
        const res = b.board.rows.length
          ? await OrderService.createRequestsFromPlans({
              requestBody: weekOf(b.programId),
            })
          : {}
        created += res.created?.length ?? 0
        if (res.drafts_left?.length)
          notes.push(
            `${tag}left as draft (not in the order): ${res.drafts_left.join(
              ", ",
            )}`,
          )
        if (res.no_plan?.length)
          notes.push(`${tag}no plan for this week: ${res.no_plan.join(", ")}`)
        for (const e of res.errors ?? []) errors.push(`${tag}${e}`)
        if (!res.created?.length && !res.already?.length && !eventsIn) continue
        const o = await OrderService.consolidateOrder({
          requestBody: weekOf(b.programId),
        })
        orderIds.push(o.id)
      } catch (err) {
        errors.push(`${tag}${apiErrorMessage(err)}`)
      }
    }
    setBusy(null)
    refresh()
    if (errors.length) showErrorToast(errors.join("; "))
    const skipped = boards.length - open.length
    const skippedNote =
      allPrograms && skipped
        ? ` ${skipped} program(s) skipped: the week's order is past draft.`
        : ""
    if (!orderIds.length) {
      if (!errors.length)
        showErrorToast(
          notes.length
            ? `Nothing to order. ${notes.join("; ")}.${skippedNote}`
            : `No course runs in this week.${skippedNote}`,
        )
      return
    }
    const noteText = notes.length ? ` Note: ${notes.join("; ")}.` : ""
    finish(
      orderIds,
      `${created} request(s) created from course plans; ${orderIds.length} order(s) consolidated.${noteText}${skippedNote}`,
    )
  }

  const consolidate = async () => {
    setBusy("consolidate")
    const orderIds: string[] = []
    const errors: string[] = []
    for (const b of toConsolidate) {
      try {
        const o = await OrderService.consolidateOrder({
          requestBody: weekOf(b.programId),
        })
        orderIds.push(o.id)
      } catch (err) {
        errors.push(
          `${allPrograms ? `${b.programName}: ` : ""}${apiErrorMessage(err)}`,
        )
      }
    }
    setBusy(null)
    if (errors.length) showErrorToast(errors.join("; "))
    if (orderIds.length)
      finish(
        orderIds,
        allPrograms
          ? `${orderIds.length} order(s) consolidated.`
          : "Order consolidated.",
      )
    else refresh()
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
          allLabel="All programs"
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

      {loaded && (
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
            {orders.length > 0 && (
              <VStack align="stretch" gap={2}>
                {orders.map(({ programId: id, programName, board: b }) => {
                  const order = b.order
                  if (!order) return null
                  return (
                    <HStack key={id} gap={3}>
                      {allPrograms && (
                        <Text fontSize="sm" fontWeight="medium">
                          {programName}
                        </Text>
                      )}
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
                  )
                })}
              </VStack>
            )}
            {canConsolidate && (
              <Button
                size="sm"
                variant="outline"
                colorPalette="sage"
                onClick={orderFromPlans}
                loading={busy === "plans"}
                disabled={rows.length === 0}
                title={
                  allPrograms
                    ? "For every program: create each missing request from its course plan, then consolidate the program's week order"
                    : "Create every missing request from its course plan, then consolidate all levels into the week's order"
                }
              >
                Order from course plans
              </Button>
            )}
            {canConsolidate && (
              <Button
                size="sm"
                onClick={consolidate}
                loading={busy === "consolidate"}
                disabled={!toConsolidate.length}
                title={
                  !toConsolidate.length
                    ? "No submitted requests yet"
                    : undefined
                }
              >
                {allPrograms
                  ? "Consolidate all"
                  : toConsolidate[0]?.board.order
                    ? "Re-consolidate"
                    : "Consolidate"}
              </Button>
            )}
          </Flex>

          {rows.length === 0 && events.length === 0 ? (
            <EmptyState.Root>
              <EmptyState.Content>
                <EmptyState.Indicator>
                  <FiClipboard />
                </EmptyState.Indicator>
                <VStack textAlign="center">
                  <EmptyState.Title>
                    No courses or events this week
                  </EmptyState.Title>
                  <EmptyState.Description>
                    Offerings appear here for the weeks they run, events for
                    their order week.
                  </EmptyState.Description>
                </VStack>
              </EmptyState.Content>
            </EmptyState.Root>
          ) : (
            <>
              {rows.length > 0 && (
                <Table.Root size="sm" bg="bg.panel" borderRadius="md">
                  <Table.Header>
                    <Table.Row>
                      {allPrograms && (
                        <Table.ColumnHeader>Program</Table.ColumnHeader>
                      )}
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
                    {rows.map(({ row, programName, order }) => (
                      <Table.Row key={row.offering_id}>
                        {allPrograms && <Table.Cell>{programName}</Table.Cell>}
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
                                  onClick={() =>
                                    setReturning({
                                      name: row.course_name,
                                      requestId: row.request?.id as string,
                                    })
                                  }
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
              {events.length > 0 && (
                <Box mt={8}>
                  <Heading size="md" mb={1}>
                    Events
                  </Heading>
                  <Text fontSize="sm" color="fg.muted" mb={3}>
                    Events ordered with this week's order. Submitted menus are
                    consolidated with the course requests.
                  </Text>
                  <Table.Root size="sm" bg="bg.panel" borderRadius="md">
                    <Table.Header>
                      <Table.Row>
                        {allPrograms && (
                          <Table.ColumnHeader>Program</Table.ColumnHeader>
                        )}
                        <Table.ColumnHeader>Event</Table.ColumnHeader>
                        <Table.ColumnHeader>Date</Table.ColumnHeader>
                        <Table.ColumnHeader>Location</Table.ColumnHeader>
                        <Table.ColumnHeader>Portions</Table.ColumnHeader>
                        <Table.ColumnHeader>Menu</Table.ColumnHeader>
                        <Table.ColumnHeader w="1%" />
                      </Table.Row>
                    </Table.Header>
                    <Table.Body>
                      {events.map(({ ev, programName, order }) => (
                        <Table.Row key={ev.event_id}>
                          {allPrograms && (
                            <Table.Cell>{programName}</Table.Cell>
                          )}
                          <Table.Cell fontWeight="medium">
                            <Link asChild color="brand.fg">
                              <RouterLink
                                to="/events/$eventId"
                                params={{ eventId: ev.event_id }}
                              >
                                {ev.name}
                              </RouterLink>
                            </Link>
                          </Table.Cell>
                          <Table.Cell>{ev.event_date}</Table.Cell>
                          <Table.Cell>{ev.location_name}</Table.Cell>
                          <Table.Cell>{ev.portions}</Table.Cell>
                          <Table.Cell>
                            <RequestStatusBadge status={ev.request?.status} />
                          </Table.Cell>
                          <Table.Cell>
                            <HStack justify="flex-end" gap={1}>
                              {ev.request && (
                                <Button size="xs" variant="outline" asChild>
                                  <RouterLink
                                    to="/requests/$requestId"
                                    params={{ requestId: ev.request.id }}
                                  >
                                    Open
                                  </RouterLink>
                                </Button>
                              )}
                              {can("orders:consolidate") &&
                                (ev.request?.status === "submitted" ||
                                  (ev.request?.status === "consolidated" &&
                                    order?.status === "draft")) && (
                                  <Button
                                    size="xs"
                                    variant="ghost"
                                    colorPalette="red"
                                    onClick={() =>
                                      setReturning({
                                        name: ev.name,
                                        requestId: ev.request?.id as string,
                                      })
                                    }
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
                </Box>
              )}
            </>
          )}
        </>
      )}

      <ResourceFormDialog
        open={!!returning}
        onOpenChange={(o) => !o && setReturning(null)}
        title={`Return: ${returning?.name ?? ""}`}
        description="The faculty member sees your note, changes the request and submits it again."
        fields={RETURN_FIELDS}
        initial={RETURN_INITIAL}
        mode="create"
        submitLabel="Return"
        onSubmit={async (v) => {
          await OrderRequestService.returnOrderRequest({
            id: returning?.requestId as string,
            requestBody: { note: v.note },
          })
          refresh()
          showSuccessToast("Request returned.")
        }}
      />
    </Container>
  )
}
