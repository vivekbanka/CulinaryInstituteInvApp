import { OpenAPI } from "@/client"

/** Download the order form (.xlsx). The generated client can't save a binary file,
 *  so this calls the endpoint with the same token and base URL. */
export async function downloadOrder(orderId: string): Promise<void> {
  const token =
    typeof OpenAPI.TOKEN === "function"
      ? await OpenAPI.TOKEN({} as never)
      : OpenAPI.TOKEN ?? ""
  const res = await fetch(`${OpenAPI.BASE}/api/v1/orders/${orderId}/export`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    throw new Error(body?.detail ?? `Download failed (${res.status})`)
  }
  const name =
    /filename="([^"]+)"/.exec(
      res.headers.get("content-disposition") ?? "",
    )?.[1] ?? "order.xlsx"
  const url = URL.createObjectURL(await res.blob())
  const a = document.createElement("a")
  a.href = url
  a.download = name
  a.click()
  URL.revokeObjectURL(url)
}
