import { Badge } from "@chakra-ui/react"

import type { StockAuditReason, StockAuditStatus } from "@/client"

const STATUS: Record<StockAuditStatus, { label: string; palette: string }> = {
  draft: { label: "Not started", palette: "gray" },
  counting: { label: "Counting", palette: "brand" },
  submitted: { label: "Awaiting approval", palette: "gold" },
  posted: { label: "Posted", palette: "sage" },
  cancelled: { label: "Cancelled", palette: "gray" },
}

export function AuditStatusBadge({
  status,
}: { status?: StockAuditStatus | null }) {
  if (!status) return <Badge variant="outline">No audit yet</Badge>
  const s = STATUS[status]
  return <Badge colorPalette={s.palette}>{s.label}</Badge>
}

export const REASONS: { value: StockAuditReason; label: string }[] = [
  { value: "count_error", label: "Count error" },
  { value: "waste_spoilage", label: "Waste / spoilage" },
  { value: "unrecorded_use", label: "Unrecorded use" },
  { value: "receiving_error", label: "Receiving error" },
  { value: "transfer_error", label: "Transfer error" },
  { value: "unexplained", label: "Unexplained" },
]

export const reasonLabel = (r?: StockAuditReason | null) =>
  REASONS.find((x) => x.value === r)?.label ?? "–"

/** "December 2026" from "2026-12-01". */
export const monthLabel = (period: string) =>
  new Date(`${period.slice(0, 10)}T00:00:00`).toLocaleDateString(undefined, {
    month: "long",
    year: "numeric",
  })
