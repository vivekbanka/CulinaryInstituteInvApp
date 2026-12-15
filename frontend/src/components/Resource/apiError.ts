import type { ApiError } from "@/client/core/ApiError"

export type UsageEntry = { kind: string; id: string; label: string }

/** Readable message from any API error shape (string, validation list, {message, usage}). */
export function apiErrorMessage(err: unknown): string {
  const detail =
    (err as ApiError)?.body &&
    ((err as ApiError).body as { detail?: unknown }).detail
  if (typeof detail === "string") return detail
  if (Array.isArray(detail) && detail.length > 0)
    return String(detail[0]?.msg ?? "Invalid input")
  if (detail && typeof detail === "object" && "message" in detail) {
    const d = detail as { message: string; usage?: { entries: UsageEntry[] } }
    const used = d.usage?.entries?.map((e) => e.label).slice(0, 5) ?? []
    return used.length
      ? `${d.message}: ${used.join(", ")}${
          (d.usage?.entries.length ?? 0) > 5 ? "…" : ""
        }`
      : d.message
  }
  return "Something went wrong."
}
