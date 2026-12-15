import {
  Box,
  Flex,
  HStack,
  Heading,
  Input,
  Table,
  Text,
} from "@chakra-ui/react"
import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { useEffect, useState } from "react"

import { RecipeService } from "@/client"
import { apiErrorMessage } from "@/components/Resource/apiError"
import { formatQty, trimDecimal } from "@/components/Resource/format"

/** What the recipe needs for N students, with the first-choice supplier pack.
 *  A preview only: an order also subtracts stock on hand. */
export default function RecipeTotals({
  recipeId,
  version,
}: {
  recipeId: string
  /** Changes when the ingredients change, so the totals reload. */
  version: string
}) {
  const [input, setInput] = useState("10")
  const [students, setStudents] = useState(10)

  useEffect(() => {
    const n = Number(input)
    if (!Number.isInteger(n) || n < 0 || n > 10000) return
    const t = setTimeout(() => setStudents(n), 300)
    return () => clearTimeout(t)
  }, [input])

  const { data, error, isPlaceholderData } = useQuery({
    queryKey: ["recipes", "totals", recipeId, students, version],
    queryFn: () => RecipeService.readRecipeTotals({ id: recipeId, students }),
    placeholderData: keepPreviousData,
  })
  const lines = data?.lines ?? []

  return (
    <Box>
      <Flex justify="space-between" align="center" mb={3} wrap="wrap" gap={2}>
        <Heading size="md">Total for a class</Heading>
        <HStack>
          <Text fontSize="sm" color="fg.muted">
            Students
          </Text>
          <Input
            size="sm"
            w="90px"
            type="number"
            min={0}
            max={10000}
            step={1}
            value={input}
            bg="bg.panel"
            aria-label="Number of students"
            onChange={(e) => setInput(e.target.value)}
          />
        </HStack>
      </Flex>
      <Text fontSize="sm" color="fg.muted" mb={3}>
        Preview of what an order would need. Packs use the item's first-choice
        supplier; the real order also subtracts stock on hand.
      </Text>
      {error ? (
        <Text color="red.fg" fontSize="sm">
          {apiErrorMessage(error)}
        </Text>
      ) : lines.length === 0 ? (
        <Text color="fg.muted" fontSize="sm">
          Add ingredients to see totals.
        </Text>
      ) : (
        <Table.Root
          size="sm"
          bg="bg.panel"
          borderRadius="md"
          opacity={isPlaceholderData ? 0.6 : 1}
        >
          <Table.Header>
            <Table.Row>
              <Table.ColumnHeader>Item</Table.ColumnHeader>
              <Table.ColumnHeader textAlign="end">
                Per student
              </Table.ColumnHeader>
              <Table.ColumnHeader textAlign="end">
                For {data?.students ?? students}
              </Table.ColumnHeader>
              <Table.ColumnHeader>Order pack</Table.ColumnHeader>
              <Table.ColumnHeader textAlign="end">Packs</Table.ColumnHeader>
            </Table.Row>
          </Table.Header>
          <Table.Body>
            {lines.map((l) => (
              <Table.Row key={l.item_id}>
                <Table.Cell>
                  <Text fontWeight="medium">{l.item_name}</Text>
                  <Text fontSize="xs" color="fg.muted">
                    {l.item_code}
                  </Text>
                </Table.Cell>
                <Table.Cell textAlign="end">
                  {formatQty(l.qty_base_per_student, l.base_unit_code)}
                </Table.Cell>
                <Table.Cell textAlign="end" fontWeight="semibold">
                  {formatQty(l.total_base, l.base_unit_code)}
                </Table.Cell>
                <Table.Cell>
                  {l.pack_label ?? <Text color="fg.muted">No supplier</Text>}
                </Table.Cell>
                <Table.Cell textAlign="end">
                  {l.packs != null ? trimDecimal(l.packs) : "–"}
                </Table.Cell>
              </Table.Row>
            ))}
          </Table.Body>
        </Table.Root>
      )}
    </Box>
  )
}
