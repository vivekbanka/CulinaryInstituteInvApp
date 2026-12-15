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

import { type RecipePublic, RecipeService } from "@/client"
import {
  DialogBody,
  DialogCloseTrigger,
  DialogContent,
  DialogHeader,
  DialogRoot,
  DialogTitle,
} from "@/components/ui/dialog"

/** Search the recipe library. Recipes of the course's program come first. */
export default function RecipePickerDialog({
  open,
  onClose,
  onPick,
  programId,
  chosen,
}: {
  open: boolean
  onClose: () => void
  onPick: (recipe: RecipePublic) => void
  programId?: string | null
  chosen?: Set<string>
}) {
  const [input, setInput] = useState("")
  const [search, setSearch] = useState("")
  useEffect(() => {
    const t = setTimeout(() => setSearch(input.trim()), 250)
    return () => clearTimeout(t)
  }, [input])
  useEffect(() => {
    if (open) setInput("")
  }, [open])

  const { data, isFetching } = useQuery({
    queryKey: ["recipes", "picker", search],
    queryFn: () =>
      RecipeService.readRecipes({
        search: search || undefined,
        limit: 50,
        sortBy: "name",
      }),
    enabled: open,
    placeholderData: keepPreviousData,
  })
  const recipes = [...(data?.data ?? [])].sort(
    (a, b) =>
      Number(b.program_id === programId) - Number(a.program_id === programId),
  )

  return (
    <DialogRoot
      open={open}
      onOpenChange={({ open }) => !open && onClose()}
      placement="center"
      size={{ base: "xs", md: "md" }}
      initialFocusEl={() => document.getElementById("recipe-picker-search")}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Add recipe</DialogTitle>
        </DialogHeader>
        <DialogBody>
          <Flex gap={2} align="center" mb={3}>
            <Input
              id="recipe-picker-search"
              placeholder="Search recipes…"
              value={input}
              onChange={(e) => setInput(e.target.value)}
            />
            {isFetching && <Spinner size="sm" color="fg.muted" />}
          </Flex>
          <VStack align="stretch" gap={1} maxH="50vh" overflowY="auto">
            {recipes.length === 0 && !isFetching && (
              <Text color="fg.muted" fontSize="sm">
                No recipes found.
              </Text>
            )}
            {recipes.map((r) => (
              <Box
                key={r.id}
                as="button"
                textAlign="left"
                px={3}
                py={2}
                borderRadius="sm"
                borderWidth="1px"
                borderColor="border"
                bg="bg.panel"
                _hover={{ bg: "bg.muted" }}
                onClick={() => onPick(r)}
              >
                <Flex justify="space-between" gap={2}>
                  <Text fontWeight="medium">{r.name}</Text>
                  <Flex gap={1}>
                    {chosen?.has(r.id) && (
                      <Badge colorPalette="gold">Added</Badge>
                    )}
                    <Badge colorPalette="gray">
                      {r.program_name ?? "All programs"}
                    </Badge>
                  </Flex>
                </Flex>
                <Text fontSize="xs" color="fg.muted">
                  {r.ingredient_count ?? 0} ingredient(s)
                  {r.owner ? ` · ${r.owner.full_name ?? r.owner.email}` : ""}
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
