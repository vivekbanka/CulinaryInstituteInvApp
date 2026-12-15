import {
  Badge,
  Box,
  Flex,
  Input,
  Spinner,
  Text,
  VStack,
} from "@chakra-ui/react"
import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { useEffect, useState } from "react"

import { type InventoryItemPublic, InventoryItemService } from "@/client"
import {
  DialogBody,
  DialogCloseTrigger,
  DialogContent,
  DialogHeader,
  DialogRoot,
  DialogTitle,
} from "@/components/ui/dialog"

type Props = {
  open: boolean
  onClose: () => void
  onPick: (item: InventoryItemPublic) => void
  /** Items already in the grid get a badge (they can still be added twice). */
  inGrid?: Set<string>
  /** Only items allowed for this course level. */
  level?: number | null
  title?: string
}

/** Search active inventory items by code or name and pick one. */
export default function ItemPickerDialog({
  open,
  onClose,
  onPick,
  inGrid,
  level,
  title = "Add ingredient",
}: Props) {
  const [input, setInput] = useState("")
  const [search, setSearch] = useState("")

  // Debounce typing so each keystroke doesn't hit the API.
  useEffect(() => {
    const t = setTimeout(() => setSearch(input.trim()), 250)
    return () => clearTimeout(t)
  }, [input])
  useEffect(() => {
    if (open) setInput("")
  }, [open])

  const { data, isFetching } = useQuery({
    queryKey: ["inventory-items", "picker", search, level],
    queryFn: () =>
      InventoryItemService.readInventoryItems({
        search: search || undefined,
        level: level ?? undefined,
        limit: 30,
        sortBy: "name",
      }),
    enabled: open,
    placeholderData: keepPreviousData,
  })
  const items = data?.data ?? []

  return (
    <DialogRoot
      open={open}
      onOpenChange={({ open }) => !open && onClose()}
      placement="center"
      size={{ base: "xs", md: "md" }}
      initialFocusEl={() => document.getElementById("item-picker-search")}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
        </DialogHeader>
        <DialogBody>
          <Flex gap={2} align="center" mb={3}>
            <Input
              id="item-picker-search"
              placeholder="Search items by name or code…"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && items.length === 1) {
                  e.preventDefault()
                  onPick(items[0])
                }
              }}
            />
            {isFetching && <Spinner size="sm" color="fg.muted" />}
          </Flex>
          <VStack align="stretch" gap={1} maxH="50vh" overflowY="auto">
            {items.length === 0 && !isFetching && (
              <Text color="fg.muted" fontSize="sm">
                No items found.
              </Text>
            )}
            {items.map((item) => (
              <Box
                key={item.id}
                as="button"
                textAlign="left"
                px={3}
                py={2}
                borderRadius="sm"
                borderWidth="1px"
                borderColor="border"
                bg="bg.panel"
                _hover={{ bg: "bg.muted" }}
                onClick={() => onPick(item)}
              >
                <Flex justify="space-between" gap={2}>
                  <Text fontWeight="medium">{item.name}</Text>
                  <Flex gap={1}>
                    {inGrid?.has(item.id) && (
                      <Badge colorPalette="gold">In recipe</Badge>
                    )}
                    <Badge colorPalette="gray">{item.base_unit_code}</Badge>
                  </Flex>
                </Flex>
                <Text fontSize="xs" color="fg.muted">
                  {item.code}
                </Text>
              </Box>
            ))}
          </VStack>
        </DialogBody>
        <DialogCloseTrigger />
      </DialogContent>
    </DialogRoot>
  )
}
