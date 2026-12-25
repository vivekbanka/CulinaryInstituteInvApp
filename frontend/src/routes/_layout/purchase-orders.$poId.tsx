import {
  Box,
  Button,
  Container,
  Flex,
  HStack,
  Heading,
  Input,
  Link,
  Skeleton,
  Table,
  Text,
} from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { Link as RouterLink, createFileRoute } from "@tanstack/react-router"
import { useEffect, useState } from "react"
import { FiArrowLeft, FiDownload } from "react-icons/fi"

import { type PurchaseOrderDetail, PurchaseOrderService } from "@/client"
import { downloadPurchaseOrder } from "@/components/Orders/download"
import {
  PurchaseOrderStatusBadge,
  money,
  poNumber,
} from "@/components/Orders/status"
import { useConfirm } from "@/components/Resource/ConfirmDialog"
import { apiErrorMessage } from "@/components/Resource/apiError"
import { dateOnly, trimDecimal } from "@/components/Resource/format"
import useCustomToast from "@/hooks/useCustomToast"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/purchase-orders/$poId")({
  component: PurchaseOrderPage,
})

function PurchaseOrderPage() {
  const { poId } = Route.useParams()
  const queryClient = useQueryClient()
  const { can } = usePermissions()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const [confirmDialog, confirm] = useConfirm()
  const [busy, setBusy] = useState<string | null>(null)
  const [expected, setExpected] = useState("")
  const [note, setNote] = useState("")
  const key = ["purchase-orders", "detail", poId]
  const { data: po, error } = useQuery({
    queryKey: key,
    queryFn: () => PurchaseOrderService.readPurchaseOrder({ id: poId }),
  })
  useEffect(() => {
    setExpected(po?.expected_date ?? "")
    setNote(po?.note ?? "")
  }, [po?.expected_date, po?.note])

  if (error)
    return (
      <Container maxW="full" pt={12}>
        <Text color="red.fg">{apiErrorMessage(error)}</Text>
      </Container>
    )
  if (!po)
    return (
      <Container maxW="full" pt={12}>
        <Skeleton h="40px" w="300px" mb={4} />
        <Skeleton h="300px" />
      </Container>
    )

  const canAct = can("orders:approve_purchasing")
  const run = async (
    name: string,
    fn: () => Promise<PurchaseOrderDetail | undefined>,
    done?: string,
  ) => {
    setBusy(name)
    try {
      const updated = await fn()
      if (updated) {
        queryClient.setQueryData(key, updated)
        queryClient.invalidateQueries({ queryKey: ["purchase-orders"] })
        queryClient.invalidateQueries({ queryKey: ["orders"] })
      }
      if (done) showSuccessToast(done)
    } catch (err) {
      showErrorToast(
        err instanceof Error && !("body" in err)
          ? err.message
          : apiErrorMessage(err),
      )
    } finally {
      setBusy(null)
    }
  }
  const send = async () => {
    if (
      await confirm({
        title: "Mark as sent",
        body: `Confirm that ${poNumber(po.number)} was sent to ${
          po.supplier_name
        }. It can't be changed or cancelled afterwards.`,
        confirmLabel: "Mark as sent",
      })
    )
      run(
        "send",
        () => PurchaseOrderService.sendPurchaseOrder({ id: po.id }),
        "Marked as sent.",
      )
  }
  const cancel = async () => {
    if (
      await confirm({
        title: "Cancel purchase order",
        body: "Its lines are released; create purchase orders for the week again to put them on a new one.",
        confirmLabel: "Cancel purchase order",
        danger: true,
      })
    )
      run(
        "cancel",
        () => PurchaseOrderService.cancelPurchaseOrder({ id: po.id }),
        "Cancelled.",
      )
  }
  const save = () =>
    run(
      "save",
      () =>
        PurchaseOrderService.updatePurchaseOrder({
          id: po.id,
          requestBody: { expected_date: expected || null, note: note || null },
        }),
      "Saved.",
    )
  const dirty =
    (expected || "") !== (po.expected_date ?? "") ||
    (note || "") !== (po.note ?? "")

  return (
    <Container maxW="full" pb={12}>
      {confirmDialog}
      <Link asChild fontSize="sm" color="fg.muted" mt={6} display="inline-flex">
        <RouterLink to="/purchase-orders" search={{}}>
          <FiArrowLeft /> Purchase Orders
        </RouterLink>
      </Link>
      <Flex justify="space-between" align="flex-start" wrap="wrap" gap={3}>
        <Box>
          <Heading size="lg" pt={4}>
            {poNumber(po.number)}: {po.supplier_name}
          </Heading>
          <HStack mt={2} gap={2} wrap="wrap">
            <PurchaseOrderStatusBadge
              status={po.status}
              received={po.fully_received}
            />
            <Text fontSize="sm" color="fg.muted">
              {po.semester_name} · week {po.week_no} · created{" "}
              {dateOnly(po.created_at)}
              {po.sent_at && ` · sent ${dateOnly(po.sent_at)}`}
            </Text>
          </HStack>
          <Text fontSize="sm" color="fg.muted" mt={1}>
            {[po.supplier_contact, po.supplier_phone, po.supplier_email]
              .filter(Boolean)
              .join(" · ") || "No supplier contact on file"}
          </Text>
          <Text mt={2} fontSize="xl" fontWeight="semibold">
            {money(po.total_cost)}
          </Text>
        </Box>
        <HStack pt={4} wrap="wrap">
          {(po.lines ?? []).some((l) => Number(l.received_packs) > 0) && (
            <Button size="sm" variant="outline" asChild>
              <RouterLink
                to="/reports"
                search={{ tab: "distribution", poId: po.id }}
              >
                Distribution
              </RouterLink>
            </Button>
          )}
          <Button
            size="sm"
            variant="outline"
            loading={busy === "download"}
            onClick={() =>
              run("download", async () => {
                await downloadPurchaseOrder(po.id)
                return undefined
              })
            }
          >
            <FiDownload /> Download (.xlsx)
          </Button>
          {canAct && po.status === "draft" && (
            <>
              <Button
                size="sm"
                onClick={send}
                loading={busy === "send"}
                disabled={!!busy}
              >
                Mark as sent
              </Button>
              <Button
                size="sm"
                variant="ghost"
                colorPalette="red"
                onClick={cancel}
                loading={busy === "cancel"}
                disabled={!!busy}
              >
                Cancel
              </Button>
            </>
          )}
        </HStack>
      </Flex>

      {canAct && po.status !== "cancelled" && (
        <Flex gap={3} mt={6} wrap="wrap" align="flex-end">
          <Box>
            <Text fontSize="sm" mb={1}>
              Deliver by
            </Text>
            <Input
              type="date"
              size="sm"
              bg="bg.panel"
              value={expected}
              onChange={(e) => setExpected(e.target.value)}
            />
          </Box>
          <Box flex="1" minW="240px" maxW="520px">
            <Text fontSize="sm" mb={1}>
              Note for the supplier
            </Text>
            <Input
              size="sm"
              bg="bg.panel"
              maxLength={1000}
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          </Box>
          <Button
            size="sm"
            variant="outline"
            onClick={save}
            loading={busy === "save"}
            disabled={!dirty || !!busy}
          >
            Save
          </Button>
        </Flex>
      )}

      <Table.Root size="sm" bg="bg.panel" borderRadius="md" mt={6}>
        <Table.Header>
          <Table.Row>
            <Table.ColumnHeader>Deliver to</Table.ColumnHeader>
            <Table.ColumnHeader>Item</Table.ColumnHeader>
            <Table.ColumnHeader>SKU</Table.ColumnHeader>
            <Table.ColumnHeader>Pack</Table.ColumnHeader>
            <Table.ColumnHeader>Program</Table.ColumnHeader>
            <Table.ColumnHeader textAlign="end">Packs</Table.ColumnHeader>
            <Table.ColumnHeader textAlign="end">Received</Table.ColumnHeader>
            <Table.ColumnHeader textAlign="end">Unit price</Table.ColumnHeader>
            <Table.ColumnHeader textAlign="end">Cost</Table.ColumnHeader>
            <Table.ColumnHeader w="1%" />
          </Table.Row>
        </Table.Header>
        <Table.Body>
          {(po.lines ?? []).map((ln) => (
            <Table.Row key={ln.order_line_id}>
              <Table.Cell>{ln.location_name}</Table.Cell>
              <Table.Cell>
                <Text fontWeight="medium">{ln.item_name}</Text>
                <Text fontSize="xs" color="fg.muted">
                  {ln.item_code}
                </Text>
              </Table.Cell>
              <Table.Cell>{ln.supplier_sku ?? "–"}</Table.Cell>
              <Table.Cell>{ln.pack_label ?? "–"}</Table.Cell>
              <Table.Cell>{ln.program_name}</Table.Cell>
              <Table.Cell textAlign="end">{trimDecimal(ln.packs)}</Table.Cell>
              <Table.Cell textAlign="end">
                {trimDecimal(ln.received_packs)}
              </Table.Cell>
              <Table.Cell textAlign="end">{money(ln.unit_price)}</Table.Cell>
              <Table.Cell textAlign="end">{money(ln.line_cost)}</Table.Cell>
              <Table.Cell>
                <Link asChild fontSize="sm" color="brand.fg">
                  <RouterLink
                    to="/orders/$orderId"
                    params={{ orderId: ln.order_id }}
                  >
                    Order
                  </RouterLink>
                </Link>
              </Table.Cell>
            </Table.Row>
          ))}
        </Table.Body>
      </Table.Root>
      <Text fontSize="sm" color="fg.muted" mt={3}>
        Record deliveries on each order ("Record delivery"); received packs show
        here.
      </Text>
    </Container>
  )
}
