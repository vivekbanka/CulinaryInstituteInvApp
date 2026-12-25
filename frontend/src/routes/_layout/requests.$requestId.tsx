import {
  Alert,
  Badge,
  Box,
  Button,
  Container,
  Flex,
  HStack,
  Heading,
  IconButton,
  Input,
  Link,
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
import { useState } from "react"
import { FaPlus } from "react-icons/fa"
import { FiArrowLeft, FiTrash2 } from "react-icons/fi"

import {
  type InventoryItemPublic,
  type OrderRequestDetail,
  OrderRequestService,
} from "@/client"
import { personLabel } from "@/components/Academic/AssignPeopleDialog"
import ManualLineDialog from "@/components/Orders/ManualLineDialog"
import RecipePickerDialog from "@/components/Orders/RecipePickerDialog"
import { RequestStatusBadge } from "@/components/Orders/status"
import ItemPickerDialog from "@/components/Recipes/ItemPickerDialog"
import { useConfirm } from "@/components/Resource/ConfirmDialog"
import ResourceFormDialog from "@/components/Resource/ResourceFormDialog"
import { apiErrorMessage } from "@/components/Resource/apiError"
import { formatQty } from "@/components/Resource/format"
import useCustomToast from "@/hooks/useCustomToast"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/requests/$requestId")({
  component: RequestPage,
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

function StudentsInput({
  value,
  disabled,
  onSave,
}: {
  value: number
  disabled: boolean
  onSave: (n: number) => void
}) {
  const [text, setText] = useState(String(value))
  const commit = () => {
    const n = Number(text)
    if (Number.isInteger(n) && n >= 0 && n !== value) onSave(n)
    else setText(String(value))
  }
  return (
    <Input
      size="sm"
      w="90px"
      type="number"
      min={0}
      step={1}
      value={text}
      disabled={disabled}
      aria-label="Students"
      onChange={(e) => setText(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => e.key === "Enter" && commit()}
    />
  )
}

function RequestPage() {
  const { requestId } = Route.useParams()
  const { can } = usePermissions()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const [confirmDialog, confirm] = useConfirm()
  const [busy, setBusy] = useState(false)
  const [pickRecipe, setPickRecipe] = useState(false)
  const [pickItem, setPickItem] = useState(false)
  const [manualItem, setManualItem] = useState<InventoryItemPublic | null>(null)
  const [returning, setReturning] = useState(false)

  const key = ["order-requests", "detail", requestId]
  const { data: r, error } = useQuery({
    queryKey: key,
    queryFn: () => OrderRequestService.readOrderRequest({ id: requestId }),
  })

  /** Run a change that returns the updated request; show errors as toasts. */
  const run = async (
    fn: () => Promise<OrderRequestDetail>,
    success?: string,
  ) => {
    setBusy(true)
    try {
      const updated = await fn()
      queryClient.setQueryData(key, updated)
      queryClient.invalidateQueries({ queryKey: ["order-requests"] })
      queryClient.invalidateQueries({ queryKey: ["orders"] })
      if (success) showSuccessToast(success)
      return updated
    } catch (err) {
      showErrorToast(apiErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  if (error)
    return (
      <Container maxW="full" pt={12}>
        <Text color="red.fg">{apiErrorMessage(error)}</Text>
      </Container>
    )
  if (!r)
    return (
      <Container maxW="full" pt={12}>
        <Skeleton h="40px" w="300px" mb={4} />
        <Skeleton h="200px" />
      </Container>
    )

  const editable = !!r.can_edit
  const eventId = r.event_id ?? null
  const people = eventId ? "portions" : "students"
  const canReturn =
    can("orders:consolidate") &&
    (r.status === "submitted" || r.status === "consolidated")
  const recipeName = new Map(
    (r.recipes ?? []).map((x) => [x.id, x.recipe_name]),
  )
  const onRequest = new Set((r.recipes ?? []).map((x) => x.recipe_id))
  const planned = new Set(r.plan_recipe_ids ?? [])
  const missingPlanned = [...planned].filter((id) => !onRequest.has(id)).length

  const discard = async () => {
    const ok = await confirm({
      title: "Discard request",
      body: "The request for this week will be removed. You can start a new one later.",
      confirmLabel: "Discard",
      danger: true,
    })
    if (!ok) return
    try {
      await OrderRequestService.deleteOrderRequest({ id: r.id })
      queryClient.invalidateQueries({ queryKey: ["order-requests"] })
      showSuccessToast("Request discarded.")
      if (eventId) navigate({ to: "/events/$eventId", params: { eventId } })
      else navigate({ to: "/my-courses" })
    } catch (err) {
      showErrorToast(apiErrorMessage(err))
    }
  }

  return (
    <Container maxW="full" pb={12}>
      <Link asChild fontSize="sm" color="fg.muted" mt={6} display="inline-flex">
        {eventId ? (
          <RouterLink to="/events/$eventId" params={{ eventId }}>
            <FiArrowLeft /> Event
          </RouterLink>
        ) : (
          <RouterLink to="/my-courses">
            <FiArrowLeft /> My Courses
          </RouterLink>
        )}
      </Link>
      <Flex justify="space-between" align="flex-start" wrap="wrap" gap={3}>
        <Box>
          <Heading size="lg" pt={4}>
            {eventId
              ? `${r.course_name}: menu`
              : `${r.course_name}: week ${r.week_no}`}
          </Heading>
          <HStack mt={2} gap={2} wrap="wrap">
            <RequestStatusBadge status={r.status} />
            {eventId && <Badge colorPalette="gold">Event</Badge>}
            {r.course_level && (
              <Badge colorPalette="brand">L{r.course_level}</Badge>
            )}
            <Badge variant="outline">{r.location_name}</Badge>
            <Text fontSize="sm" color="fg.muted">
              {r.program_name ?? "No program"} · {r.semester_name}
              {eventId ? `, order week ${r.week_no}` : ""} ·{" "}
              {r.offering_students} {eventId ? "portions" : "students enrolled"}
            </Text>
          </HStack>
          <Text fontSize="sm" color="fg.muted" mt={1}>
            Started by {r.created_by ? personLabel(r.created_by) : "–"}
            {r.submitted_by &&
              ` · submitted by ${personLabel(
                r.submitted_by,
              )} on ${r.submitted_at?.slice(0, 10)}`}
          </Text>
        </Box>
        <HStack pt={4} wrap="wrap">
          {r.order_id && can("orders:view_program") && (
            <Button size="sm" variant="outline" asChild>
              <RouterLink
                to="/orders/$orderId"
                params={{ orderId: r.order_id }}
              >
                View order
              </RouterLink>
            </Button>
          )}
          {canReturn && (
            <Button
              size="sm"
              variant="outline"
              colorPalette="red"
              onClick={() => setReturning(true)}
            >
              {eventId ? "Return" : "Return to faculty"}
            </Button>
          )}
          {editable && (
            <>
              <Button
                size="sm"
                variant="ghost"
                colorPalette="red"
                onClick={discard}
                disabled={busy}
              >
                Discard
              </Button>
              <Button
                size="sm"
                loading={busy}
                onClick={() =>
                  run(
                    () => OrderRequestService.submitOrderRequest({ id: r.id }),
                    "Request submitted.",
                  )
                }
              >
                Submit request
              </Button>
            </>
          )}
        </HStack>
      </Flex>

      {r.status === "returned" && r.return_note && (
        <Alert.Root status="warning" mt={4} borderRadius="md">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>Returned by the Director</Alert.Title>
            <Alert.Description>{r.return_note}</Alert.Description>
          </Alert.Content>
        </Alert.Root>
      )}
      {!editable && r.status !== "returned" && (
        <Text mt={4} fontSize="sm" color="fg.muted">
          {r.status === "draft"
            ? "You can view this request but not change it."
            : "This request is locked. A Director can return it if something needs to change."}
        </Text>
      )}

      <Stack gap={10} mt={8}>
        {/* Recipes ---------------------------------------------------------- */}
        <Box>
          <Flex justify="space-between" align="center" mb={3}>
            <Box>
              <Heading size="md">1. Recipes</Heading>
              <Text fontSize="xs" color="fg.muted">
                {eventId
                  ? "Recipe quantities are per portion"
                  : `Course week ${r.course_week}${
                      planned.size > 0
                        ? ` · ${planned.size} recipe(s) in the course plan`
                        : " · no recipes in the course plan"
                    }`}
              </Text>
            </Box>
            {editable && (
              <HStack>
                {missingPlanned > 0 && (
                  <Button
                    size="sm"
                    variant="outline"
                    colorPalette="sage"
                    loading={busy}
                    onClick={() =>
                      run(
                        () => OrderRequestService.applyCoursePlan({ id: r.id }),
                        "Planned recipes added.",
                      )
                    }
                  >
                    Add planned recipes ({missingPlanned})
                  </Button>
                )}
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => setPickRecipe(true)}
                >
                  <FaPlus /> Add recipe
                </Button>
              </HStack>
            )}
          </Flex>
          {(r.recipes ?? []).length === 0 ? (
            <Text color="fg.muted" fontSize="sm">
              {eventId
                ? "No recipes yet. Add the event's recipes; quantities are calculated from the number of portions."
                : "No recipes yet. Add the recipes taught this week; quantities are calculated from the number of students."}
            </Text>
          ) : (
            <Table.Root size="sm" bg="bg.panel" borderRadius="md">
              <Table.Header>
                <Table.Row>
                  <Table.ColumnHeader>Recipe</Table.ColumnHeader>
                  <Table.ColumnHeader w="140px">
                    {eventId ? "Portions" : "Students"}
                  </Table.ColumnHeader>
                  <Table.ColumnHeader w="1%" />
                </Table.Row>
              </Table.Header>
              <Table.Body>
                {r.recipes?.map((x) => (
                  <Table.Row key={x.id}>
                    <Table.Cell>
                      <Link asChild color="brand.fg">
                        <RouterLink
                          to="/recipes/$recipeId"
                          params={{ recipeId: x.recipe_id }}
                        >
                          {x.recipe_name}
                        </RouterLink>
                      </Link>
                      {planned.has(x.recipe_id) && (
                        <Badge ml={2} colorPalette="sage" size="sm">
                          Planned
                        </Badge>
                      )}
                      {!x.recipe_is_active && (
                        <Badge ml={2} colorPalette="red" size="sm">
                          Recipe inactive
                        </Badge>
                      )}
                    </Table.Cell>
                    <Table.Cell>
                      <StudentsInput
                        key={`${x.id}:${x.student_count}`}
                        value={x.student_count}
                        disabled={!editable || busy}
                        onSave={(n) =>
                          run(() =>
                            OrderRequestService.updateRequestRecipe({
                              id: r.id,
                              rrId: x.id,
                              requestBody: { student_count: n },
                            }),
                          )
                        }
                      />
                    </Table.Cell>
                    <Table.Cell>
                      {editable && (
                        <IconButton
                          size="xs"
                          variant="ghost"
                          colorPalette="red"
                          aria-label={`Remove ${x.recipe_name}`}
                          onClick={() =>
                            run(() =>
                              OrderRequestService.removeRequestRecipe({
                                id: r.id,
                                rrId: x.id,
                              }),
                            )
                          }
                        >
                          <FiTrash2 />
                        </IconButton>
                      )}
                    </Table.Cell>
                  </Table.Row>
                ))}
              </Table.Body>
            </Table.Root>
          )}
        </Box>

        {/* Items --------------------------------------------------------------- */}
        <Box>
          <Flex justify="space-between" align="center" mb={1}>
            <Heading size="md">2. Items needed</Heading>
            {editable && (
              <Button
                size="sm"
                variant="outline"
                onClick={() => setPickItem(true)}
              >
                <FaPlus /> Add item by hand
              </Button>
            )}
          </Flex>
          <Text fontSize="sm" color="fg.muted" mb={3}>
            Recipe lines follow the recipes and{" "}
            {eventId ? "portion" : "student"} counts; change those to change
            them. Extra items you add by hand can be removed.
          </Text>
          {(r.items ?? []).length === 0 ? (
            <Text color="fg.muted" fontSize="sm">
              Nothing yet.
            </Text>
          ) : (
            <Table.Root size="sm" bg="bg.panel" borderRadius="md">
              <Table.Header>
                <Table.Row>
                  <Table.ColumnHeader>Item</Table.ColumnHeader>
                  <Table.ColumnHeader textAlign="end">Total</Table.ColumnHeader>
                  <Table.ColumnHeader>From</Table.ColumnHeader>
                </Table.Row>
              </Table.Header>
              <Table.Body>
                {r.items?.map((t) => (
                  <Table.Row key={t.item_id} verticalAlign="top">
                    <Table.Cell>
                      <Text fontWeight="medium">{t.item_name}</Text>
                      <Text fontSize="xs" color="fg.muted">
                        {t.item_code}
                      </Text>
                    </Table.Cell>
                    <Table.Cell textAlign="end" fontWeight="semibold">
                      {formatQty(t.qty, t.base_unit_code)}
                    </Table.Cell>
                    <Table.Cell>
                      <Stack gap={1}>
                        {t.lines.map((line) => (
                          <HStack key={line.id} gap={2} fontSize="sm">
                            <Text>
                              {formatQty(line.qty, t.base_unit_code)}{" "}
                              <Text as="span" color="fg.muted">
                                {line.source === "recipe"
                                  ? `· ${
                                      recipeName.get(
                                        line.request_recipe_id ?? "",
                                      ) ?? "recipe"
                                    }`
                                  : `· added by hand${
                                      line.note ? ` (${line.note})` : ""
                                    }`}
                              </Text>
                            </Text>
                            {editable && line.source === "manual" && (
                              <IconButton
                                size="2xs"
                                variant="ghost"
                                colorPalette="red"
                                aria-label="Remove line"
                                onClick={() =>
                                  run(() =>
                                    OrderRequestService.removeManualLine({
                                      id: r.id,
                                      lineId: line.id,
                                    }),
                                  )
                                }
                              >
                                <FiTrash2 />
                              </IconButton>
                            )}
                          </HStack>
                        ))}
                      </Stack>
                    </Table.Cell>
                  </Table.Row>
                ))}
              </Table.Body>
            </Table.Root>
          )}
        </Box>
      </Stack>

      <RecipePickerDialog
        open={pickRecipe}
        onClose={() => setPickRecipe(false)}
        programId={r.program_id}
        chosen={new Set((r.recipes ?? []).map((x) => x.recipe_id))}
        onPick={(recipe) => {
          setPickRecipe(false)
          run(
            () =>
              OrderRequestService.addRequestRecipe({
                id: r.id,
                requestBody: { recipe_id: recipe.id },
              }),
            `${recipe.name} added for ${r.offering_students} ${people}.`,
          )
        }}
      />
      <ItemPickerDialog
        open={pickItem}
        title="Add item by hand"
        level={r.course_level}
        onClose={() => setPickItem(false)}
        onPick={(item) => {
          setPickItem(false)
          setManualItem(item)
        }}
        inGrid={new Set((r.items ?? []).map((t) => t.item_id))}
      />
      <ManualLineDialog
        item={manualItem}
        description={eventId ? "Quantity for the whole event." : undefined}
        onClose={() => setManualItem(null)}
        onSave={async (body) => {
          const updated = await OrderRequestService.addManualLine({
            id: r.id,
            requestBody: { item_id: manualItem?.id as string, ...body },
          })
          queryClient.setQueryData(key, updated)
          queryClient.invalidateQueries({ queryKey: ["order-requests"] })
        }}
      />
      <ResourceFormDialog
        open={returning}
        onOpenChange={setReturning}
        title="Return to faculty"
        description={
          r.status === "consolidated"
            ? "The request leaves the week's draft order, and the order is recalculated without it."
            : "The faculty member can change and resubmit it."
        }
        fields={RETURN_FIELDS}
        initial={RETURN_INITIAL}
        mode="create"
        submitLabel="Return"
        onSubmit={async (v) => {
          const updated = await OrderRequestService.returnOrderRequest({
            id: r.id,
            requestBody: { note: v.note },
          })
          queryClient.setQueryData(key, updated)
          queryClient.invalidateQueries({ queryKey: ["order-requests"] })
          queryClient.invalidateQueries({ queryKey: ["orders"] })
          showSuccessToast("Request returned.")
        }}
      />
      {confirmDialog}
    </Container>
  )
}
