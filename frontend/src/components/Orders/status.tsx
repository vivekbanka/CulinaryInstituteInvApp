import { Badge } from "@chakra-ui/react"

import type { OrderStatus, PurchaseOrderStatus, RequestStatus } from "@/client"

const REQUEST: Record<RequestStatus, { label: string; palette: string }> = {
  draft: { label: "Draft", palette: "gray" },
  submitted: { label: "Submitted", palette: "gold" },
  returned: { label: "Returned", palette: "red" },
  consolidated: { label: "Consolidated", palette: "sage" },
}

const ORDER: Record<OrderStatus, { label: string; palette: string }> = {
  draft: { label: "Draft", palette: "gray" },
  finalized: { label: "Finalized", palette: "gold" },
  purchasing_approved: { label: "Approved for purchasing", palette: "brand" },
  ordered: { label: "Ordered", palette: "brand" },
  received: { label: "Received", palette: "sage" },
  cancelled: { label: "Cancelled", palette: "gray" },
}

export function RequestStatusBadge({
  status,
}: { status?: RequestStatus | null }) {
  if (!status) return <Badge variant="outline">Not started</Badge>
  const s = REQUEST[status]
  return <Badge colorPalette={s.palette}>{s.label}</Badge>
}

export function OrderStatusBadge({ status }: { status: OrderStatus }) {
  const s = ORDER[status]
  return <Badge colorPalette={s.palette}>{s.label}</Badge>
}

export const money = (v?: string | number | null) =>
  v === null || v === undefined
    ? "–"
    : Number(v).toLocaleString(undefined, {
        style: "currency",
        currency: "USD",
      })

const PO: Record<PurchaseOrderStatus, { label: string; palette: string }> = {
  draft: { label: "Draft", palette: "gray" },
  sent: { label: "Sent", palette: "brand" },
  cancelled: { label: "Cancelled", palette: "gray" },
}

export function PurchaseOrderStatusBadge({
  status,
  received,
}: { status: PurchaseOrderStatus; received?: boolean }) {
  if (status === "sent" && received)
    return <Badge colorPalette="sage">Received</Badge>
  const s = PO[status]
  return <Badge colorPalette={s.palette}>{s.label}</Badge>
}

export const poNumber = (n: number) => `PO-${n}`
