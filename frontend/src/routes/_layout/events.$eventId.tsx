import {
  Alert,
  Badge,
  Box,
  Button,
  Container,
  Flex,
  HStack,
  Heading,
  Link,
  SimpleGrid,
  Skeleton,
  Stack,
  Table,
  Text,
} from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import {
  Link as RouterLink,
  createFileRoute,
  useNavigate,
} from "@tanstack/react-router"
import { useMemo, useState } from "react"
import { FiArrowLeft, FiDownload } from "react-icons/fi"

import { EventService, OfferingService } from "@/client"
import AssignPeopleDialog, {
  personLabel,
} from "@/components/Academic/AssignPeopleDialog"
import useEventForm, {
  EventStatusBadge,
  eventTypeLabel,
} from "@/components/Events/eventForm"
import { downloadFile } from "@/components/Orders/download"
import {
  OrderStatusBadge,
  RequestStatusBadge,
  money,
} from "@/components/Orders/status"
import { useConfirm } from "@/components/Resource/ConfirmDialog"
import ResourceFormDialog, {
  toBody,
} from "@/components/Resource/ResourceFormDialog"
import { apiErrorMessage } from "@/components/Resource/apiError"
import { formatQty } from "@/components/Resource/format"
import useCustomToast from "@/hooks/useCustomToast"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/events/$eventId")({
  component: EventPage,
})

function Fact({
  label,
  children,
}: { label: string; children: React.ReactNode }) {
  return (
    <Box>
      <Text fontSize="xs" color="fg.muted">
        {label}
      </Text>
      <Box fontSize="sm">{children}</Box>
    </Box>
  )
}

function EventPage() {
  const { eventId } = Route.useParams()
  const { can } = usePermissions()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const [confirmDialog, confirm] = useConfirm()
  const form = useEventForm()
  const [editing, setEditing] = useState(false)
  const [staffOpen, setStaffOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const showCost =
    can("orders:view_program") ||
    can("orders:approve_purchasing") ||
    can("prices:write")

  const key = ["events", "detail", eventId]
  const { data: ev, error } = useQuery({
    queryKey: key,
    queryFn: () => EventService.readEvent({ id: eventId }),
  })
  const { data: cost } = useQuery({
    queryKey: ["events", "cost", eventId],
    queryFn: () => EventService.readEventCost({ id: eventId }),
    enabled: showCost && !!ev,
    retry: false,
  })
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["events"] })
  // biome-ignore lint/correctness/useExhaustiveDependencies: compute once per dialog open, so re-renders don't reset the form
  const editValues = useMemo(
    () => (ev ? form.toValues(ev) : form.defaults),
    [editing, ev],
  )

  if (error)
    return (
      <Container maxW="full" pt={12}>
        <Text color="red.fg">{apiErrorMessage(error)}</Text>
      </Container>
    )
  if (!ev)
    return (
      <Container maxW="full" pt={12}>
        <Skeleton h="40px" w="300px" mb={4} />
        <Skeleton h="200px" />
      </Container>
    )

  const openMenu = async () => {
    setBusy(true)
    try {
      const r = await EventService.openEventRequest({ id: ev.id })
      refresh()
      navigate({ to: "/requests/$requestId", params: { requestId: r.id } })
    } catch (err) {
      showErrorToast(apiErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const cancelEvent = async () => {
    const ok = await confirm({
      title: "Cancel event",
      body: "The event's menu is taken out of the week's order (the draft order is recalculated). This can't be undone.",
      confirmLabel: "Cancel event",
      danger: true,
    })
    if (!ok) return
    try {
      await EventService.cancelEvent({ id: ev.id })
      refresh()
      queryClient.invalidateQueries({ queryKey: ["orders"] })
      showSuccessToast("Event cancelled.")
    } catch (err) {
      showErrorToast(apiErrorMessage(err))
    }
  }

  const setStaff = async (ids: string[]) => {
    await EventService.setEventStaff({
      id: ev.id,
      requestBody: { user_ids: ids },
    })
  }
  const staffIds = (ev.staff ?? []).map((p) => p.user_id)
  const cancelled = ev.status === "cancelled"

  return (
    <Container maxW="full" pb={12}>
      <Link asChild fontSize="sm" color="fg.muted" mt={6} display="inline-flex">
        <RouterLink to="/events">
          <FiArrowLeft /> Events
        </RouterLink>
      </Link>
      <Flex justify="space-between" align="flex-start" wrap="wrap" gap={3}>
        <Box>
          <Heading size="lg" pt={4}>
            {ev.name}
          </Heading>
          <HStack mt={2} gap={2} wrap="wrap">
            <EventStatusBadge status={ev.status} />
            <Badge colorPalette="gold">
              {eventTypeLabel(ev.event_type ?? "other")}
            </Badge>
            <Badge variant="outline">{ev.location_name}</Badge>
            <Text fontSize="sm" color="fg.muted">
              {ev.program_name} · {ev.event_date} · {ev.portions} portions
            </Text>
          </HStack>
        </Box>
        <HStack pt={4} wrap="wrap">
          {showCost && cost && (cost.lines ?? []).length > 0 && (
            <Button
              size="sm"
              variant="outline"
              onClick={() =>
                downloadFile(
                  `/events/${ev.id}/cost/export`,
                  "event-cost.xlsx",
                ).catch((err) => showErrorToast(apiErrorMessage(err)))
              }
            >
              <FiDownload /> Cost sheet
            </Button>
          )}
          {ev.can_manage && (
            <>
              <Button
                size="sm"
                variant="outline"
                onClick={() => setStaffOpen(true)}
              >
                Staff
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={() => setEditing(true)}
              >
                Edit
              </Button>
              <Button
                size="sm"
                variant="ghost"
                colorPalette="red"
                onClick={cancelEvent}
              >
                Cancel event
              </Button>
            </>
          )}
        </HStack>
      </Flex>

      <SimpleGrid
        columns={{ base: 2, md: 4 }}
        gap={4}
        mt={6}
        p={4}
        bg="bg.panel"
        borderRadius="md"
        borderWidth="1px"
        borderColor="border"
      >
        <Fact label="Need by">{ev.need_by_date}</Fact>
        <Fact label="Order week">
          {ev.semester_name}, week {ev.week_no} (ends {ev.week_ends})
        </Fact>
        <Fact label="Contact / client">{ev.contact || "–"}</Fact>
        <Fact label="Staff">
          {ev.staff?.length ? ev.staff.map(personLabel).join(", ") : "–"}
        </Fact>
        {ev.note && (
          <Box gridColumn="1 / -1">
            <Fact label="Note">{ev.note}</Fact>
          </Box>
        )}
      </SimpleGrid>

      <Stack gap={8} mt={8}>
        {/* Menu ------------------------------------------------------------- */}
        <Box>
          <Flex justify="space-between" align="center" mb={2} gap={3}>
            <Box>
              <Heading size="md">Menu</Heading>
              <Text fontSize="sm" color="fg.muted">
                Recipes × portions plus extra items (paper goods, rentals…).
                Submitted menus are ordered with the program's week {ev.week_no}{" "}
                order.
              </Text>
            </Box>
            {!cancelled &&
              (ev.request_id ? (
                <Button size="sm" asChild>
                  <RouterLink
                    to="/requests/$requestId"
                    params={{ requestId: ev.request_id }}
                  >
                    {ev.can_request &&
                    (ev.request_status === "draft" ||
                      ev.request_status === "returned")
                      ? "Edit menu"
                      : "View menu"}
                  </RouterLink>
                </Button>
              ) : (
                ev.can_request && (
                  <Button size="sm" loading={busy} onClick={openMenu}>
                    Plan the menu
                  </Button>
                )
              ))}
          </Flex>
          <HStack gap={4} wrap="wrap" fontSize="sm">
            <HStack>
              <Text color="fg.muted">Menu</Text>
              <RequestStatusBadge status={ev.request_status} />
            </HStack>
            <HStack>
              <Text color="fg.muted">Week order</Text>
              {ev.order_status ? (
                <OrderStatusBadge status={ev.order_status} />
              ) : (
                <Badge variant="outline">Not consolidated</Badge>
              )}
              {ev.order_id && can("orders:view_program") && (
                <Link asChild color="brand.fg">
                  <RouterLink
                    to="/orders/$orderId"
                    params={{ orderId: ev.order_id }}
                  >
                    View order
                  </RouterLink>
                </Link>
              )}
            </HStack>
          </HStack>
        </Box>

        {/* Cost ------------------------------------------------------------- */}
        {showCost && cost && (
          <Box>
            <Heading size="md" mb={2}>
              Cost
            </Heading>
            <Text fontSize="sm" color="fg.muted" mb={3}>
              {cost.kind === "actual"
                ? "Actual: the event's share of the week's order lines (shared lines split by requested quantity) at the prices on the order."
                : cost.kind === "estimated"
                  ? "Estimated at today's prices until the menu is on the week's order."
                  : "No menu yet."}
            </Text>
            {cost.over_budget && (
              <Alert.Root status="warning" mb={3} borderRadius="md">
                <Alert.Indicator />
                <Alert.Title>
                  Over budget: {money(cost.total)} of {money(cost.budget)}
                </Alert.Title>
              </Alert.Root>
            )}
            <SimpleGrid columns={{ base: 2, md: 4 }} gap={4} mb={4}>
              <Fact label="Total">
                <Text fontWeight="semibold">{money(cost.total)}</Text>
              </Fact>
              <Fact label="Per portion">{money(cost.per_portion)}</Fact>
              <Fact label="Budget">{money(cost.budget)}</Fact>
              <Fact label="Unpriced items">{cost.unpriced_lines}</Fact>
            </SimpleGrid>
            {(cost.lines ?? []).length > 0 && (
              <Table.Root size="sm" bg="bg.panel" borderRadius="md">
                <Table.Header>
                  <Table.Row>
                    <Table.ColumnHeader>Item</Table.ColumnHeader>
                    <Table.ColumnHeader textAlign="end">Qty</Table.ColumnHeader>
                    <Table.ColumnHeader textAlign="end">
                      Cost
                    </Table.ColumnHeader>
                  </Table.Row>
                </Table.Header>
                <Table.Body>
                  {(cost.lines ?? []).map((l) => (
                    <Table.Row key={l.item_id}>
                      <Table.Cell>
                        {l.item_name}{" "}
                        <Text as="span" fontSize="xs" color="fg.muted">
                          {l.item_code}
                        </Text>
                      </Table.Cell>
                      <Table.Cell textAlign="end">
                        {formatQty(l.qty, l.base_unit_code)}
                      </Table.Cell>
                      <Table.Cell textAlign="end">
                        {l.cost === null || l.cost === undefined ? (
                          <Text as="span" color="fg.muted">
                            No price
                          </Text>
                        ) : (
                          money(l.cost)
                        )}
                      </Table.Cell>
                    </Table.Row>
                  ))}
                </Table.Body>
              </Table.Root>
            )}
          </Box>
        )}
      </Stack>

      <ResourceFormDialog
        open={editing}
        onOpenChange={setEditing}
        title="Edit event"
        fields={form.fields}
        initial={editValues}
        mode="edit"
        onSubmit={async (values) => {
          const updated = await EventService.updateEvent({
            id: ev.id,
            requestBody: toBody(values, form.fields, "edit") as never,
          })
          queryClient.setQueryData(key, updated)
          refresh()
          showSuccessToast("Event saved.")
        }}
      />
      <AssignPeopleDialog
        open={staffOpen}
        onClose={() => setStaffOpen(false)}
        title={`Staff: ${ev.name}`}
        description="Assigned faculty can plan and submit the event's menu."
        roleName="Faculty"
        assigned={ev.staff ?? []}
        canWrite={!!ev.can_manage}
        optionsKey="faculty-options"
        loadOptions={() => OfferingService.readFacultyOptions()}
        assign={(userId) => setStaff([...staffIds, userId])}
        remove={(userId) => setStaff(staffIds.filter((id) => id !== userId))}
        onChanged={refresh}
      />
      {confirmDialog}
    </Container>
  )
}
