import { Button, Input, Table, Text } from "@chakra-ui/react"
import { useEffect, useState } from "react"

import type { OrderDetail } from "@/client"
import { apiErrorMessage } from "@/components/Resource/apiError"
import { trimDecimal } from "@/components/Resource/format"
import { Checkbox } from "@/components/ui/checkbox"
import {
  DialogBody,
  DialogCloseTrigger,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogRoot,
  DialogTitle,
} from "@/components/ui/dialog"

type Delivery = { line_id: string; packs: string }

/** Packs received per line. Each line posts a `receive` stock transaction. */
export default function ReceiveDialog({
  order,
  open,
  onClose,
  onSave,
}: {
  order: OrderDetail
  open: boolean
  onClose: () => void
  onSave: (body: {
    lines: Delivery[]
    complete: boolean
    note: string | null
  }) => Promise<unknown>
}) {
  const lines = (order.lines ?? []).filter((l) => l.pack_qty_base)
  const [qty, setQty] = useState<Record<string, string>>({})
  const [complete, setComplete] = useState(true)
  const [note, setNote] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  // biome-ignore lint/correctness/useExhaustiveDependencies: prefill only when the dialog opens
  useEffect(() => {
    if (!open) return
    setQty(
      Object.fromEntries(
        lines.map((l) => [
          l.id,
          trimDecimal(Math.max(0, Number(l.packs) - Number(l.received_packs))),
        ]),
      ),
    )
    setComplete(true)
    setNote("")
    setError(null)
  }, [open])

  const save = async () => {
    const delivered = Object.entries(qty)
      .filter(([, v]) => Number(v) > 0)
      .map(([line_id, packs]) => ({ line_id, packs }))
    if (Object.values(qty).some((v) => v !== "" && !(Number(v) >= 0))) {
      setError("Packs must be zero or more.")
      return
    }
    setSaving(true)
    setError(null)
    try {
      await onSave({ lines: delivered, complete, note: note.trim() || null })
      onClose()
    } catch (err) {
      setError(apiErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  return (
    <DialogRoot
      open={open}
      onOpenChange={({ open }) => !open && onClose()}
      placement="center"
      size="xl"
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Record delivery</DialogTitle>
        </DialogHeader>
        <DialogBody>
          <Text color="fg.muted" fontSize="sm" mb={3}>
            Enter the packs that arrived. Stock goes up at each line's location.
            Lines without a supplier pack aren't listed; use a stock adjustment
            for those.
          </Text>
          <Table.Root size="sm">
            <Table.Header>
              <Table.Row>
                <Table.ColumnHeader>Item</Table.ColumnHeader>
                <Table.ColumnHeader>Location</Table.ColumnHeader>
                <Table.ColumnHeader>Pack</Table.ColumnHeader>
                <Table.ColumnHeader textAlign="end">Ordered</Table.ColumnHeader>
                <Table.ColumnHeader textAlign="end">So far</Table.ColumnHeader>
                <Table.ColumnHeader w="110px">Received now</Table.ColumnHeader>
              </Table.Row>
            </Table.Header>
            <Table.Body>
              {lines.map((l) => (
                <Table.Row key={l.id}>
                  <Table.Cell>{l.item_name}</Table.Cell>
                  <Table.Cell>{l.location_name}</Table.Cell>
                  <Table.Cell>{l.pack_label}</Table.Cell>
                  <Table.Cell textAlign="end">
                    {trimDecimal(l.packs)}
                  </Table.Cell>
                  <Table.Cell textAlign="end">
                    {trimDecimal(l.received_packs)}
                  </Table.Cell>
                  <Table.Cell>
                    <Input
                      size="sm"
                      type="number"
                      min={0}
                      step="any"
                      value={qty[l.id] ?? ""}
                      aria-label={`Packs of ${l.item_name} received`}
                      onChange={(e) =>
                        setQty({ ...qty, [l.id]: e.target.value })
                      }
                    />
                  </Table.Cell>
                </Table.Row>
              ))}
            </Table.Body>
          </Table.Root>
          <Input
            mt={4}
            placeholder="Note (e.g. delivery slip number)"
            value={note}
            maxLength={500}
            onChange={(e) => setNote(e.target.value)}
          />
          <Checkbox
            mt={3}
            checked={complete}
            onCheckedChange={(e) => setComplete(!!e.checked)}
          >
            Everything has arrived: mark the order received
          </Checkbox>
          {error && (
            <Text mt={3} color="red.fg" fontSize="sm">
              {error}
            </Text>
          )}
        </DialogBody>
        <DialogFooter gap={2}>
          <Button variant="subtle" colorPalette="gray" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={save} loading={saving}>
            Record delivery
          </Button>
        </DialogFooter>
        <DialogCloseTrigger />
      </DialogContent>
    </DialogRoot>
  )
}
