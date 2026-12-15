import { Button, HStack, Text } from "@chakra-ui/react"
import { useQueryClient } from "@tanstack/react-query"
import { useEffect, useState } from "react"

import { type InventoryItemPublic, InventoryItemService } from "@/client"
import { LEVELS } from "@/components/Academic/levels"
import { apiErrorMessage } from "@/components/Resource/apiError"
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
import useCustomToast from "@/hooks/useCustomToast"

export const levelsLabel = (levels?: number[]) =>
  levels?.length ? levels.join(" ") : "All"

/** Edit which course levels may order an item (the Cuisine "levels allowed" column). */
export default function ItemLevelsDialog({
  item,
  canWrite,
  onClose,
}: {
  item: InventoryItemPublic | null
  canWrite: boolean
  onClose: () => void
}) {
  const [levels, setLevels] = useState<number[]>([])
  const [saving, setSaving] = useState(false)
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()

  useEffect(() => setLevels(item?.levels ?? []), [item])

  const toggle = (level: number, on: boolean) =>
    setLevels((prev) =>
      on ? [...prev, level].sort() : prev.filter((l) => l !== level),
    )

  const save = async () => {
    if (!item) return
    setSaving(true)
    try {
      await InventoryItemService.updateItemLevels({
        id: item.id,
        requestBody: { levels },
      })
      showSuccessToast("Levels saved.")
      queryClient.invalidateQueries({ queryKey: ["inventory-items"] })
      onClose()
    } catch (err) {
      showErrorToast(apiErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  return (
    <DialogRoot
      open={!!item}
      onOpenChange={({ open }) => !open && onClose()}
      placement="center"
      size={{ base: "xs", md: "sm" }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Levels allowed: {item?.name}</DialogTitle>
        </DialogHeader>
        <DialogBody>
          <Text color="fg.muted" mb={4}>
            Course levels that may order this item. Leave all unchecked to allow
            every level.
          </Text>
          <HStack gap={4} wrap="wrap">
            {LEVELS.map((level) => (
              <Checkbox
                key={level}
                checked={levels.includes(level)}
                disabled={!canWrite}
                onCheckedChange={(e) => toggle(level, !!e.checked)}
              >
                Level {level}
              </Checkbox>
            ))}
          </HStack>
        </DialogBody>
        <DialogFooter gap={2}>
          <Button variant="subtle" colorPalette="gray" onClick={onClose}>
            {canWrite ? "Cancel" : "Close"}
          </Button>
          {canWrite && (
            <Button onClick={save} loading={saving}>
              Save
            </Button>
          )}
        </DialogFooter>
        <DialogCloseTrigger />
      </DialogContent>
    </DialogRoot>
  )
}
