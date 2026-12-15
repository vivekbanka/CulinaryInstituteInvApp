import { OpenAPI } from "@/client"

/** Download a binary file (.xlsx) from the API. The generated client can't save a
 *  binary file, so this calls the endpoint with the same token and base URL. */
export async function downloadFile(
  path: string,
  fallbackName: string,
): Promise<void> {
  const token =
    typeof OpenAPI.TOKEN === "function"
      ? await OpenAPI.TOKEN({} as never)
      : OpenAPI.TOKEN ?? ""
  const res = await fetch(`${OpenAPI.BASE}/api/v1${path}`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    throw new Error(body?.detail ?? `Download failed (${res.status})`)
  }
  const name =
    /filename="([^"]+)"/.exec(
      res.headers.get("content-disposition") ?? "",
    )?.[1] ?? fallbackName
  const url = URL.createObjectURL(await res.blob())
  const a = document.createElement("a")
  a.href = url
  a.download = name
  a.click()
  URL.revokeObjectURL(url)
}

/** The order form (.xlsx). */
export const downloadOrder = (orderId: string) =>
  downloadFile(`/orders/${orderId}/export`, "order.xlsx")

/** One supplier's purchase order (.xlsx). */
export const downloadPurchaseOrder = (poId: string) =>
  downloadFile(`/purchase-orders/${poId}/export`, "purchase-order.xlsx")
