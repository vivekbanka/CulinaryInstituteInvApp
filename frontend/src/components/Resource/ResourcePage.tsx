import {
  Badge,
  Button,
  Container,
  EmptyState,
  Flex,
  HStack,
  Heading,
  Input,
  Table,
  Text,
  VStack,
} from "@chakra-ui/react"
import {
  keepPreviousData,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query"
import { type ReactNode, useEffect, useMemo, useState } from "react"
import { FaPlus } from "react-icons/fa"
import { FiSearch } from "react-icons/fi"

import { Checkbox } from "@/components/ui/checkbox"
import {
  PaginationItems,
  PaginationNextTrigger,
  PaginationPrevTrigger,
  PaginationRoot,
} from "@/components/ui/pagination.tsx"
import useCustomToast from "@/hooks/useCustomToast"
import { useConfirm } from "./ConfirmDialog"
import ResourceFormDialog, {
  type FieldDef,
  type FormValues,
  toBody,
} from "./ResourceFormDialog"
import { apiErrorMessage } from "./apiError"

export type ListParams = {
  skip: number
  limit: number
  search?: string
  includeInactive: boolean
  sortBy?: string
  sortOrder: "asc" | "desc"
}

export type Column<T> = {
  header: string
  render: (row: T) => ReactNode
  sortKey?: string
  width?: string
}

type Props<T> = {
  title: string
  description?: string
  queryKey: string
  fetchPage: (p: ListParams) => Promise<{ data: T[]; count: number }>
  rowId: (row: T) => string
  columns: Column<T>[]
  isActive: (row: T) => boolean
  canWrite: boolean
  noun: string
  fields: FieldDef[]
  defaults: FormValues
  toValues: (row: T) => FormValues
  create?: (body: Record<string, unknown>) => Promise<unknown>
  update?: (
    row: T,
    body: Record<string, unknown>,
    values: FormValues,
  ) => Promise<unknown>
  /** Return a reason to block editing a row (e.g. system unit). */
  locked?: (row: T) => string | null
  /** Badge shown on locked rows (default "System"). */
  lockedLabel?: string
  deactivate?: (row: T) => Promise<unknown>
  activate?: (row: T) => Promise<unknown>
  rowActions?: (row: T) => ReactNode
  toolbar?: ReactNode
  footerNote?: (values: FormValues) => string | null
  defaultSort?: string
  pageSize?: number
  /** Extra filters (e.g. a semester picker in the toolbar); part of the query key. */
  filters?: Record<string, unknown>
  /** Show the Active / Inactive column and the "Show inactive" toggle (default true).
   *  Turn off for lists with their own status, e.g. events. */
  showActive?: boolean
}

export default function ResourcePage<T>(p: Props<T>) {
  const pageSize = p.pageSize ?? 25
  const showActive = p.showActive ?? true
  const [page, setPage] = useState(1)
  const [searchInput, setSearchInput] = useState("")
  const [search, setSearch] = useState("")
  const [includeInactive, setIncludeInactive] = useState(false)
  const [sortBy, setSortBy] = useState<string | undefined>(p.defaultSort)
  const [sortOrder, setSortOrder] = useState<"asc" | "desc">("asc")
  const [dialog, setDialog] = useState<{
    mode: "create" | "edit"
    row?: T
  } | null>(null)
  const [confirmDialog, confirm] = useConfirm()
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()

  const filterKey = JSON.stringify(p.filters ?? {})
  // biome-ignore lint/correctness/useExhaustiveDependencies: go back to page 1 when a filter changes
  useEffect(() => setPage(1), [filterKey])

  const params: ListParams = {
    skip: (page - 1) * pageSize,
    limit: pageSize,
    search: search || undefined,
    includeInactive,
    sortBy,
    sortOrder,
  }
  const { data, isLoading, isPlaceholderData } = useQuery({
    queryKey: [p.queryKey, params, p.filters],
    queryFn: () => p.fetchPage(params),
    placeholderData: keepPreviousData,
  })
  const refresh = () =>
    queryClient.invalidateQueries({ queryKey: [p.queryKey] })

  // biome-ignore lint/correctness/useExhaustiveDependencies: compute once per dialog open, so re-renders don't reset the form
  const initial = useMemo(
    () =>
      dialog?.mode === "edit" && dialog.row
        ? p.toValues(dialog.row)
        : p.defaults,
    [dialog],
  )

  const onSort = (key?: string) => {
    if (!key) return
    if (sortBy === key) setSortOrder(sortOrder === "asc" ? "desc" : "asc")
    else {
      setSortBy(key)
      setSortOrder("asc")
    }
  }

  const toggleActive = async (row: T) => {
    const active = p.isActive(row)
    const ok = await confirm({
      title: `${active ? "Deactivate" : "Activate"} ${p.noun}`,
      body: active
        ? "It will be hidden from lists and pickers. You can activate it again later."
        : "It will be available again.",
      confirmLabel: active ? "Deactivate" : "Activate",
      danger: active,
    })
    if (!ok) return
    try {
      await (active ? p.deactivate?.(row) : p.activate?.(row))
      showSuccessToast(`${p.noun} ${active ? "deactivated" : "activated"}.`)
      refresh()
    } catch (err) {
      showErrorToast(apiErrorMessage(err))
    }
  }

  const rows = data?.data ?? []
  return (
    <Container maxW="full">
      <Heading size="lg" pt={12}>
        {p.title}
      </Heading>
      {p.description && (
        <Text color="fg.muted" mt={1}>
          {p.description}
        </Text>
      )}
      <Flex gap={3} my={4} wrap="wrap" align="center">
        {p.canWrite && p.create && (
          <Button onClick={() => setDialog({ mode: "create" })}>
            <FaPlus fontSize="14px" /> Add {p.noun}
          </Button>
        )}
        <form
          onSubmit={(e) => {
            e.preventDefault()
            setPage(1)
            setSearch(searchInput.trim())
          }}
        >
          <HStack>
            <Input
              placeholder="Search…"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              maxW="260px"
              bg="bg.panel"
            />
            <Button type="submit" variant="outline">
              Search
            </Button>
          </HStack>
        </form>
        {showActive && (
          <Checkbox
            checked={includeInactive}
            onCheckedChange={(e) => {
              setIncludeInactive(!!e.checked)
              setPage(1)
            }}
          >
            Show inactive
          </Checkbox>
        )}
        {p.toolbar}
      </Flex>

      {!isLoading && rows.length === 0 ? (
        <EmptyState.Root>
          <EmptyState.Content>
            <EmptyState.Indicator>
              <FiSearch />
            </EmptyState.Indicator>
            <VStack textAlign="center">
              <EmptyState.Title>
                No {p.noun.toLowerCase()}s found
              </EmptyState.Title>
              <EmptyState.Description>
                {search
                  ? "Try another search."
                  : p.canWrite
                    ? "Add one to get started."
                    : ""}
              </EmptyState.Description>
            </VStack>
          </EmptyState.Content>
        </EmptyState.Root>
      ) : (
        <Table.Root
          size={{ base: "sm", md: "md" }}
          bg="bg.panel"
          borderRadius="md"
        >
          <Table.Header>
            <Table.Row>
              {p.columns.map((c) => (
                <Table.ColumnHeader
                  key={c.header}
                  w={c.width}
                  cursor={c.sortKey ? "pointer" : undefined}
                  onClick={() => onSort(c.sortKey)}
                >
                  {c.header}
                  {c.sortKey && sortBy === c.sortKey
                    ? sortOrder === "asc"
                      ? " ↑"
                      : " ↓"
                    : ""}
                </Table.ColumnHeader>
              ))}
              {showActive && (
                <Table.ColumnHeader w="1%">Status</Table.ColumnHeader>
              )}
              <Table.ColumnHeader w="1%" />
            </Table.Row>
          </Table.Header>
          <Table.Body>
            {rows.map((row) => {
              const lockReason = p.locked?.(row) ?? null
              return (
                <Table.Row
                  key={p.rowId(row)}
                  opacity={isPlaceholderData ? 0.5 : 1}
                >
                  {p.columns.map((c) => (
                    <Table.Cell key={c.header}>{c.render(row)}</Table.Cell>
                  ))}
                  {showActive && (
                    <Table.Cell>
                      {p.isActive(row) ? (
                        <Badge colorPalette="sage">Active</Badge>
                      ) : (
                        <Badge colorPalette="gray">Inactive</Badge>
                      )}
                    </Table.Cell>
                  )}
                  <Table.Cell>
                    <HStack justify="flex-end" gap={1}>
                      {p.rowActions?.(row)}
                      {lockReason ? (
                        <Badge colorPalette="gold" title={lockReason}>
                          {p.lockedLabel ?? "System"}
                        </Badge>
                      ) : (
                        p.canWrite && (
                          <>
                            {p.update && (
                              <Button
                                size="xs"
                                variant="ghost"
                                onClick={() => setDialog({ mode: "edit", row })}
                              >
                                Edit
                              </Button>
                            )}
                            {(p.deactivate || p.activate) && (
                              <Button
                                size="xs"
                                variant="ghost"
                                colorPalette={p.isActive(row) ? "red" : "sage"}
                                onClick={() => toggleActive(row)}
                              >
                                {p.isActive(row) ? "Deactivate" : "Activate"}
                              </Button>
                            )}
                          </>
                        )
                      )}
                    </HStack>
                  </Table.Cell>
                </Table.Row>
              )
            })}
          </Table.Body>
        </Table.Root>
      )}

      {(data?.count ?? 0) > pageSize && (
        <Flex justify="flex-end" mt={4}>
          <PaginationRoot
            count={data?.count ?? 0}
            pageSize={pageSize}
            page={page}
            onPageChange={({ page }) => setPage(page)}
          >
            <Flex>
              <PaginationPrevTrigger />
              <PaginationItems />
              <PaginationNextTrigger />
            </Flex>
          </PaginationRoot>
        </Flex>
      )}

      <ResourceFormDialog
        open={!!dialog}
        onOpenChange={(open) => !open && setDialog(null)}
        title={dialog?.mode === "edit" ? `Edit ${p.noun}` : `Add ${p.noun}`}
        fields={p.fields}
        initial={initial}
        mode={dialog?.mode ?? "create"}
        footerNote={p.footerNote}
        onSubmit={async (values) => {
          const body = toBody(values, p.fields, dialog?.mode ?? "create")
          if (dialog?.mode === "edit" && dialog.row)
            await p.update?.(dialog.row, body, values)
          else await p.create?.(body)
          showSuccessToast(`${p.noun} saved.`)
          refresh()
        }}
      />
      {confirmDialog}
    </Container>
  )
}
