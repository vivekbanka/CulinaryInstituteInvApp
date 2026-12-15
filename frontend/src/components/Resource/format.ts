/** Show a base-unit quantity in a friendly unit: g → kg, ml → l, piece → pcs. */
export function formatQty(
  qty: string | number | null | undefined,
  baseUnit?: string | null,
): string {
  if (qty === null || qty === undefined || qty === "") return "–"
  const n = Number(qty)
  if (!Number.isFinite(n)) return String(qty)
  const fmt = (v: number, max = 2) =>
    v.toLocaleString(undefined, { maximumFractionDigits: max })
  if (baseUnit === "g" && Math.abs(n) >= 1000) return `${fmt(n / 1000, 3)} kg`
  if (baseUnit === "ml" && Math.abs(n) >= 1000) return `${fmt(n / 1000, 3)} l`
  if (baseUnit === "piece") return `${fmt(n, 3)} pcs`
  return `${fmt(n, 3)} ${baseUnit ?? ""}`.trim()
}

export const trimDecimal = (v: string | number | null | undefined) =>
  v === null || v === undefined ? "" : String(Number(v))

/** Today's date as YYYY-MM-DD in the user's time zone (toISOString would give the UTC date). */
export function localToday(): string {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(
    2,
    "0",
  )}-${String(d.getDate()).padStart(2, "0")}`
}
