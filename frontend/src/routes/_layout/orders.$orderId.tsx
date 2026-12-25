import {
  Badge,
  Box,
  Button,
  Container,
  Flex,
  HStack,
  Heading,
  Link,
  Skeleton,
  Table,
  Text,
} from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { Link as RouterLink, createFileRoute } from "@tanstack/react-router"
import { Fragment, useMemo, useState } from "react"
import { FiArrowLeft, FiDownload } from "react-icons/fi"

import { type OrderDetail, type OrderLinePublic, OrderService } from "@/client"
import { personLabel } from "@/components/Academic/AssignPeopleDialog"
import ReceiveDialog from "@/components/Orders/ReceiveDialog"
import { downloadOrder } from "@/components/Orders/download"
import {
  OrderStatusBadge,
  RequestStatusBadge,
  money,
} from "@/components/Orders/status"
import { useConfirm } from "@/components/Resource/ConfirmDialog"
import ResourceFormDialog from "@/components/Resource/ResourceFormDialog"
import { apiErrorMessage } from "@/components/Resource/apiError"
import { dateOnly, formatQty, trimDecimal } from "@/components/Resource/format"
import useCustomToast from "@/hooks/useCustomToast"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/orders/$orderId")({
  component: OrderPage,
})

type Action = {
  key: string
  label: string
  show: boolean
  run: () => Promise<OrderDetail>
  confirm?: string
  danger?: boolean
}

function OrderPage() {
  const { orderId } = Route.useParams()
  const { can } = usePermissions()
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const [confirmDialog, confirm] = useConfirm()
  const [busy, setBusy] = useState<string | null>(null)
  const [adjusting, setAdjusting] = useState<OrderLinePublic | null>(null)
  const [receiving, setReceiving] = useState(false)

  const key = ["orders", "detail", orderId]
  const { data: o, error } = useQuery({
    queryKey: key,
    queryFn: () => OrderService.readOrder({ id: orderId }),
  })
  const adjustInitial = useMemo(
    () => ({
      packs: adjusting ? trimDecimal(adjusting.packs) : "",
      note: adjusting?.note ?? "",
    }),
    [adjusting],
  )
  const set = (updated: OrderDetail) => {
    queryClient.setQueryData(key, updated)
    queryClient.invalidateQueries({ queryKey: ["orders"] })
    queryClient.invalidateQueries({ queryKey: ["order-requests"] })
  }

  if (error)
    return (
      <Container maxW="full" pt={12}>
        <Text color="red.fg">{apiErrorMessage(error)}</Text>
      </Container>
    )
  if (!o)
    return (
      <Container maxW="full" pt={12}>
        <Skeleton h="40px" w="300px" mb={4} />
        <Skeleton h="300px" />
      </Container>
    )

  const s = o.status
  const actions: Action[] = [
    {
      key: "reconsolidate",
      label: "Re-consolidate",
      show: s === "draft" && can("orders:consolidate"),
      run: () =>
        OrderService.consolidateOrder({
          requestBody: {
            program_id: o.program_id,
            semester_id: o.semester_id,
            week_no: o.week_no,
          },
        }),
    },
    {
      key: "finalize",
      label: "Finalize",
      show: s === "draft" && can("orders:consolidate"),
      run: () => OrderService.finalizeOrder({ id: o.id }),
      confirm:
        "Requests stay locked and lines can't be adjusted until the order is reopened.",
    },
    {
      key: "reopen",
      label: "Reopen",
      show: s === "finalized" && can("orders:consolidate"),
      run: () => OrderService.reopenOrder({ id: o.id }),
    },
    {
      key: "approve",
      label: "Approve for purchasing",
      show: s === "finalized" && can("orders:approve_purchasing"),
      run: () => OrderService.approveOrder({ id: o.id }),
    },
    {
      key: "ordered",
      label: "Mark ordered",
      show: s === "purchasing_approved" && can("orders:approve_purchasing"),
      run: () => OrderService.markOrderOrdered({ id: o.id }),
    },
    {
      key: "cancel",
      label: "Cancel order",
      danger: true,
      show:
        (["draft", "finalized"].includes(s) && can("orders:consolidate")) ||
        (["purchasing_approved", "ordered"].includes(s) &&
          can("orders:approve_purchasing")),
      run: () => OrderService.cancelOrder({ id: o.id }),
      confirm:
        "Its requests go back to submitted, so the week can be consolidated again.",
    },
  ]

  const act = async (a: Action) => {
    if (
      a.confirm &&
      !(await confirm({
        title: a.label,
        body: a.confirm,
        confirmLabel: a.label,
        danger: a.danger,
      }))
    )
      return
    setBusy(a.key)
    try {
      set(await a.run())
      showSuccessToast(`${a.label}: done.`)
    } catch (err) {
      showErrorToast(apiErrorMessage(err))
    } finally {
      setBusy(null)
    }
  }

  const download = async () => {
    setBusy("download")
    try {
      await downloadOrder(o.id)
    } catch (err) {
      showErrorToast(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(null)
    }
  }

  const lines = o.lines ?? []
  const showReceived = s === "ordered" || s === "received"
  let lastSection: string | null | undefined
  const cols = showReceived ? 11 : 10

  return (
    <Container maxW="full" pb={12}>
      <Link asChild fontSize="sm" color="fg.muted" mt={6} display="inline-flex">
        <RouterLink to="/orders">
          <FiArrowLeft /> Orders
        </RouterLink>
      </Link>
      <Flex justify="space-between" align="flex-start" wrap="wrap" gap={3}>
        <Box>
          <Heading size="lg" pt={4}>
            {o.program_name}: week {o.week_no}
          </Heading>
          <HStack mt={2} gap={2} wrap="wrap">
            <OrderStatusBadge status={s} />
            <Text fontSize="sm" color="fg.muted">
              {o.semester_name} · consolidated {dateOnly(o.consolidated_at)}
              {o.consolidated_by && ` by ${personLabel(o.consolidated_by)}`}
              {o.finalized_at && ` · finalized ${dateOnly(o.finalized_at)}`}
              {o.approved_at && ` · approved ${dateOnly(o.approved_at)}`}
              {o.ordered_at && ` · ordered ${dateOnly(o.ordered_at)}`}
              {o.received_at && ` · received ${dateOnly(o.received_at)}`}
            </Text>
          </HStack>
          <Text mt={2} fontSize="xl" fontWeight="semibold">
            {money(o.total_cost)}
          </Text>
        </Box>
        <HStack pt={4} wrap="wrap">
          {can("orders:export") && (
            <Button
              size="sm"
              variant="outline"
              onClick={download}
              loading={busy === "download"}
            >
              <FiDownload /> Download (.xlsx)
            </Button>
          )}
          {["purchasing_approved", "ordered", "received"].includes(s) &&
            (can("orders:approve_purchasing") || can("stock:receive")) && (
              <Button size="sm" variant="outline" asChild>
                <RouterLink
                  to="/purchase-orders"
                  search={{ semesterId: o.semester_id, week: o.week_no }}
                >
                  Purchase orders
                </RouterLink>
              </Button>
            )}
          {["ordered", "received"].includes(s) &&
            lines.some((l) => Number(l.received_packs) > 0) && (
              <Button size="sm" variant="outline" asChild>
                <RouterLink
                  to="/reports"
                  search={{
                    tab: "distribution",
                    programId: o.program_id,
                    semesterId: o.semester_id,
                    week: o.week_no,
                  }}
                >
                  Distribution
                </RouterLink>
              </Button>
            )}
          {s === "ordered" && can("stock:receive") && (
            <Button size="sm" onClick={() => setReceiving(true)}>
              Record delivery
            </Button>
          )}
          {actions
            .filter((a) => a.show)
            .map((a) => (
              <Button
                key={a.key}
                size="sm"
                variant={
                  a.danger
                    ? "ghost"
                    : a.key === "reconsolidate"
                      ? "outline"
                      : "solid"
                }
                colorPalette={a.danger ? "red" : undefined}
                loading={busy === a.key}
                disabled={!!busy && busy !== a.key}
                onClick={() => act(a)}
              >
                {a.label}
              </Button>
            ))}
        </HStack>
      </Flex>

      <Text fontSize="sm" color="fg.muted" mt={6} mb={2}>
        Quantities are in base units. Packs = needed minus stock on hand,
        rounded up to the first-choice supplier's pack.
        {s === "draft" && can("orders:consolidate")
          ? " Adjust a line's packs if needed; every change is recorded."
          : ""}
      </Text>
      <Table.Root size="sm" bg="bg.panel" borderRadius="md">
        <Table.Header>
          <Table.Row>
            <Table.ColumnHeader>Item</Table.ColumnHeader>
            <Table.ColumnHeader>Location</Table.ColumnHeader>
            <Table.ColumnHeader textAlign="end">Needed</Table.ColumnHeader>
            <Table.ColumnHeader textAlign="end">
              On hand used
            </Table.ColumnHeader>
            <Table.ColumnHeader textAlign="end">To buy</Table.ColumnHeader>
            <Table.ColumnHeader>Pack</Table.ColumnHeader>
            <Table.ColumnHeader textAlign="end">Packs</Table.ColumnHeader>
            <Table.ColumnHeader>Supplier</Table.ColumnHeader>
            <Table.ColumnHeader textAlign="end">Price</Table.ColumnHeader>
            <Table.ColumnHeader textAlign="end">Cost</Table.ColumnHeader>
            {showReceived && (
              <Table.ColumnHeader textAlign="end">Received</Table.ColumnHeader>
            )}
          </Table.Row>
        </Table.Header>
        <Table.Body>
          {lines.map((l) => {
            const header = l.section !== lastSection
            lastSection = l.section
            return (
              <Fragment key={l.id}>
                {header && (
                  <Table.Row bg="bg.muted">
                    <Table.Cell colSpan={cols} fontWeight="semibold">
                      {l.section ?? "Other"}
                    </Table.Cell>
                  </Table.Row>
                )}
                <Table.Row>
                  <Table.Cell>
                    <Text fontWeight="medium">{l.item_name}</Text>
                    <Text fontSize="xs" color="fg.muted">
                      {l.item_code}
                      {l.note ? ` · ${l.note}` : ""}
                    </Text>
                    {(l.events ?? []).map((name) => (
                      <Badge
                        key={name}
                        colorPalette="gold"
                        size="sm"
                        mr={1}
                        title="Includes this event's menu"
                      >
                        Event: {name}
                      </Badge>
                    ))}
                  </Table.Cell>
                  <Table.Cell>{l.location_name}</Table.Cell>
                  <Table.Cell textAlign="end">
                    {formatQty(l.requested_qty, l.base_unit_code)}
                  </Table.Cell>
                  <Table.Cell textAlign="end" color="fg.muted">
                    {formatQty(l.on_hand_used, l.base_unit_code)}
                  </Table.Cell>
                  <Table.Cell textAlign="end">
                    {formatQty(l.net_qty, l.base_unit_code)}
                  </Table.Cell>
                  <Table.Cell>
                    {l.pack_label ?? (
                      <Badge colorPalette="red" size="sm">
                        No supplier
                      </Badge>
                    )}
                  </Table.Cell>
                  <Table.Cell textAlign="end">
                    <HStack justify="flex-end" gap={1}>
                      {l.manual_adjustment && (
                        <Badge
                          colorPalette="gold"
                          size="sm"
                          title={`Calculated: ${trimDecimal(
                            l.calculated_packs,
                          )}`}
                        >
                          adjusted
                        </Badge>
                      )}
                      <Text fontWeight="semibold">{trimDecimal(l.packs)}</Text>
                      {s === "draft" && can("orders:consolidate") && (
                        <Button
                          size="2xs"
                          variant="ghost"
                          onClick={() => setAdjusting(l)}
                        >
                          Adjust
                        </Button>
                      )}
                    </HStack>
                  </Table.Cell>
                  <Table.Cell>
                    {l.supplier_name ?? "–"}
                    {l.supplier_sku && (
                      <Text fontSize="xs" color="fg.muted">
                        {l.supplier_sku}
                      </Text>
                    )}
                  </Table.Cell>
                  <Table.Cell textAlign="end">{money(l.unit_price)}</Table.Cell>
                  <Table.Cell textAlign="end">{money(l.line_cost)}</Table.Cell>
                  {showReceived && (
                    <Table.Cell textAlign="end">
                      {trimDecimal(l.received_packs)}
                    </Table.Cell>
                  )}
                </Table.Row>
              </Fragment>
            )
          })}
        </Table.Body>
      </Table.Root>

      <Heading size="md" mt={10} mb={3}>
        Requests in this order
      </Heading>
      <Table.Root size="sm" bg="bg.panel" borderRadius="md">
        <Table.Header>
          <Table.Row>
            <Table.ColumnHeader>Course</Table.ColumnHeader>
            <Table.ColumnHeader>Location</Table.ColumnHeader>
            <Table.ColumnHeader>Status</Table.ColumnHeader>
            <Table.ColumnHeader>Submitted by</Table.ColumnHeader>
            <Table.ColumnHeader w="1%" />
          </Table.Row>
        </Table.Header>
        <Table.Body>
          {(o.requests ?? []).map((r) => (
            <Table.Row key={r.id}>
              <Table.Cell fontWeight="medium">
                {r.course_name}
                {r.course_level ? ` (L${r.course_level})` : ""}
                {r.event_id && (
                  <Badge ml={2} colorPalette="gold" size="sm">
                    Event
                  </Badge>
                )}
              </Table.Cell>
              <Table.Cell>{r.location_name}</Table.Cell>
              <Table.Cell>
                <RequestStatusBadge status={r.status} />
              </Table.Cell>
              <Table.Cell>
                {r.submitted_by ? personLabel(r.submitted_by) : "–"}
              </Table.Cell>
              <Table.Cell>
                <Button size="xs" variant="outline" asChild>
                  <RouterLink
                    to="/requests/$requestId"
                    params={{ requestId: r.id }}
                  >
                    Open
                  </RouterLink>
                </Button>
              </Table.Cell>
            </Table.Row>
          ))}
        </Table.Body>
      </Table.Root>

      <ResourceFormDialog
        open={!!adjusting}
        onOpenChange={(open) => !open && setAdjusting(null)}
        title={`Adjust ${adjusting?.item_name ?? ""} (${
          adjusting?.location_name ?? ""
        })`}
        description={
          adjusting
            ? `Calculated: ${trimDecimal(adjusting.calculated_packs)} × ${
                adjusting.pack_label ?? "pack"
              }. A reason is required and kept with the order.`
            : undefined
        }
        fields={[
          {
            name: "packs",
            label: "Packs",
            type: "number",
            required: true,
            min: 0,
          },
          { name: "note", label: "Reason", required: true },
        ]}
        initial={adjustInitial}
        mode="edit"
        onSubmit={async (v) => {
          set(
            await OrderService.adjustOrderLine({
              id: o.id,
              lineId: adjusting?.id as string,
              requestBody: { packs: v.packs, note: v.note },
            }),
          )
          showSuccessToast("Line adjusted.")
        }}
      />
      <ReceiveDialog
        order={o}
        open={receiving}
        onClose={() => setReceiving(false)}
        onSave={async (body) => {
          set(await OrderService.receiveOrder({ id: o.id, requestBody: body }))
          queryClient.invalidateQueries({ queryKey: ["stock"] })
          showSuccessToast("Delivery recorded.")
        }}
      />
      {confirmDialog}
    </Container>
  )
}
