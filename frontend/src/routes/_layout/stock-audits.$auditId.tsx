import {
  Badge,
  Box,
  Button,
  Container,
  Flex,
  Heading,
  Input,
  Link,
  NativeSelect,
  Progress,
  SimpleGrid,
  Table,
  Text,
} from "@chakra-ui/react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Link as RouterLink, createFileRoute } from "@tanstack/react-router"
import { Fragment, useEffect, useMemo, useState } from "react"
import { FiArrowLeft, FiDownload, FiPlus } from "react-icons/fi"

import {
  type StockAuditDetail,
  type StockAuditLineIn,
  type StockAuditLinePublic,
  type StockAuditReason,
  StockAuditService,
} from "@/client"
import { downloadFile } from "@/components/Orders/download"
import { money } from "@/components/Orders/status"
import ItemPickerDialog from "@/components/Recipes/ItemPickerDialog"
import { useConfirm } from "@/components/Resource/ConfirmDialog"
import ResourceFormDialog from "@/components/Resource/ResourceFormDialog"
import { apiErrorMessage } from "@/components/Resource/apiError"
import { formatQty } from "@/components/Resource/format"
import {
  AuditStatusBadge,
  REASONS,
  monthLabel,
  reasonLabel,
} from "@/components/Stock/audit"
import { Checkbox } from "@/components/ui/checkbox"
import useAuth from "@/hooks/useAuth"
import useCustomToast from "@/hooks/useCustomToast"

export const Route = createFileRoute("/_layout/stock-audits/$auditId")({
  component: AuditPage,
})

const toIn = (l: StockAuditLinePublic): StockAuditLineIn => ({
  item_id: l.item_id,
  counted_qty: l.counted_qty,
  skipped: l.skipped,
  reason_code: l.reason_code,
  note: l.note,
})

function Stat({
  label,
  value,
  color,
}: { label: string; value: string; color?: string }) {
  return (
    <Box bg="bg.panel" borderRadius="md" shadow="card" p={4}>
      <Text fontSize="sm" color="fg.muted">
        {label}
      </Text>
      <Text fontSize="xl" fontWeight="semibold" color={color}>
        {value}
      </Text>
    </Box>
  )
}

function AuditPage() {
  const { auditId } = Route.useParams()
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const [dialog, confirm] = useConfirm()
  const [filter, setFilter] = useState("")
  const [onlyOpen, setOnlyOpen] = useState(false)
  const [onlyVariance, setOnlyVariance] = useState(false)
  const [picking, setPicking] = useState(false)
  const [returning, setReturning] = useState(false)
  const [busy, setBusy] = useState("")

  const key = ["stock-audits", auditId]
  const { data: a, error } = useQuery({
    queryKey: key,
    queryFn: () => StockAuditService.readStockAudit({ id: auditId }),
  })
  const put = (d: StockAuditDetail) => {
    queryClient.setQueryData(key, d)
    queryClient.invalidateQueries({ queryKey: ["stock-audits"], exact: false })
  }

  const save = useMutation({
    mutationFn: (line: StockAuditLineIn) =>
      StockAuditService.updateStockAuditLines({
        id: auditId,
        requestBody: { lines: [line] },
      }),
    onSuccess: put,
    onError: (e) => showErrorToast(apiErrorMessage(e)),
  })

  const act = async (
    name: string,
    fn: () => Promise<StockAuditDetail>,
    done: string,
  ) => {
    setBusy(name)
    try {
      put(await fn())
      showSuccessToast(done)
    } catch (e) {
      showErrorToast(apiErrorMessage(e))
    } finally {
      setBusy("")
    }
  }

  const lines = a?.lines ?? []
  const shown = useMemo(() => {
    const q = filter.trim().toLowerCase()
    return lines.filter(
      (l) =>
        (!q ||
          l.item_name.toLowerCase().includes(q) ||
          l.item_code.toLowerCase().includes(q)) &&
        (!onlyOpen || (l.counted_qty === null && !l.skipped)) &&
        (!onlyVariance || (l.variance !== null && Number(l.variance) !== 0)),
    )
  }, [lines, filter, onlyOpen, onlyVariance])

  if (error)
    return (
      <Container maxW="full" pt={12}>
        <Text color="red.fg">{apiErrorMessage(error)}</Text>
      </Container>
    )
  if (!a) return null

  const counting = a.status === "counting" && a.can_count
  const reviewing = a.status === "submitted" && a.can_approve
  const ownSubmission = !!a.submitted_by_id && a.submitted_by_id === user?.id
  const missingReasons = lines.filter((l) => l.needs_reason && !l.reason_code)

  return (
    <Container maxW="full" pb={12}>
      <Link asChild color="fg.muted" fontSize="sm" mt={8} display="block">
        <RouterLink to="/stock-audits">
          <FiArrowLeft style={{ display: "inline" }} /> Stock audits
        </RouterLink>
      </Link>
      <Flex mt={2} mb={2} justify="space-between" align="center" wrap="wrap">
        <Box>
          <Heading size="lg">
            {a.location_name}: {monthLabel(a.period)}
          </Heading>
          <Flex gap={2} mt={1} align="center" wrap="wrap">
            <AuditStatusBadge status={a.status} />
            {a.overdue && <Badge colorPalette="red">Overdue</Badge>}
            {a.blind && <Badge variant="outline">Blind count</Badge>}
            {a.note && (
              <Text fontSize="sm" color="fg.muted">
                {a.note}
              </Text>
            )}
          </Flex>
        </Box>
        <Flex gap={2} wrap="wrap">
          <Button
            variant="outline"
            onClick={() =>
              downloadFile(`/stock-audits/${a.id}/export`, "audit.xlsx").catch(
                (e) => showErrorToast(e.message),
              )
            }
          >
            <FiDownload /> Count sheet (.xlsx)
          </Button>
          {a.status === "draft" && a.can_count && (
            <Button
              colorPalette="brand"
              loading={busy === "start"}
              onClick={() =>
                act(
                  "start",
                  () => StockAuditService.startStockAudit({ id: a.id }),
                  "Counting started: expected stock recorded.",
                )
              }
            >
              Start counting
            </Button>
          )}
          {counting && (
            <>
              <Button variant="outline" onClick={() => setPicking(true)}>
                <FiPlus /> Add item
              </Button>
              <Button
                colorPalette="brand"
                loading={busy === "submit"}
                onClick={() =>
                  act(
                    "submit",
                    () => StockAuditService.submitStockAudit({ id: a.id }),
                    "Submitted for approval.",
                  )
                }
              >
                Submit for approval
              </Button>
            </>
          )}
          {reviewing && (
            <>
              <Button variant="outline" onClick={() => setReturning(true)}>
                Return for recount
              </Button>
              <Button
                colorPalette="sage"
                loading={busy === "approve"}
                disabled={ownSubmission}
                title={
                  ownSubmission
                    ? "Someone other than the submitter must approve"
                    : undefined
                }
                onClick={async () => {
                  if (
                    await confirm({
                      title: "Approve and post?",
                      body: "Stock at this location is adjusted by the differences found. This can't be undone (fix later with another count).",
                      confirmLabel: "Approve and post",
                    })
                  )
                    act(
                      "approve",
                      () => StockAuditService.approveStockAudit({ id: a.id }),
                      "Audit posted: stock adjusted.",
                    )
                }}
              >
                Approve and post
              </Button>
            </>
          )}
          {["draft", "counting", "submitted"].includes(a.status) &&
            a.can_count && (
              <Button
                variant="ghost"
                colorPalette="red"
                onClick={async () => {
                  if (
                    await confirm({
                      title: "Cancel this audit?",
                      body: "Nothing is posted. You can start a new audit for this month afterwards.",
                      confirmLabel: "Cancel audit",
                      danger: true,
                    })
                  )
                    act(
                      "cancel",
                      () => StockAuditService.cancelStockAudit({ id: a.id }),
                      "Audit cancelled.",
                    )
                }}
              >
                Cancel audit
              </Button>
            )}
        </Flex>
      </Flex>

      {a.review_note && a.status === "counting" && (
        <Box
          bg="gold.subtle"
          color="gold.fg"
          borderRadius="md"
          p={3}
          my={3}
          fontSize="sm"
        >
          Returned for recount: {a.review_note}
        </Box>
      )}
      {ownSubmission && reviewing && (
        <Text fontSize="sm" color="fg.muted" mb={2}>
          You submitted this audit, so another approver must post it.
        </Text>
      )}

      {a.status === "draft" ? (
        <Text color="fg.muted" py={8}>
          Not started. "Start counting" records what the system expects at{" "}
          {a.location_name} right now (every item with stock or a par level) and
          opens the count sheet.
        </Text>
      ) : (
        <>
          <SimpleGrid columns={{ base: 2, md: 4 }} gap={4} my={4}>
            <Box bg="bg.panel" borderRadius="md" shadow="card" p={4}>
              <Text fontSize="sm" color="fg.muted">
                Counted
              </Text>
              <Text fontSize="xl" fontWeight="semibold">
                {a.lines_done} / {a.lines_total}
              </Text>
              <Progress.Root
                value={a.lines_total ? (a.lines_done / a.lines_total) * 100 : 0}
                size="xs"
                mt={2}
                colorPalette="sage"
              >
                <Progress.Track>
                  <Progress.Range />
                </Progress.Track>
              </Progress.Root>
            </Box>
            <Stat
              label="Gains"
              value={a.gains_value === null ? "Hidden" : money(a.gains_value)}
            />
            <Stat
              label="Losses"
              value={a.losses_value === null ? "Hidden" : money(a.losses_value)}
              color={Number(a.losses_value) < 0 ? "red.fg" : undefined}
            />
            <Stat
              label="Net"
              value={a.net_value === null ? "Hidden" : money(a.net_value)}
              color={Number(a.net_value) < 0 ? "red.fg" : undefined}
            />
          </SimpleGrid>
          {counting && (
            <Text fontSize="sm" color="fg.muted" mb={3}>
              Counts save when you leave a field. Enter what is on the shelf in
              the item's unit. A reason is needed when a count is off by more
              than {a.variance_pct_limit} % and ${a.variance_value_limit}.
              {a.expected_hidden &&
                " Blind count: expected stock is hidden until you submit."}
              {missingReasons.length > 0 &&
                ` ${missingReasons.length} item(s) still need a reason.`}
            </Text>
          )}
          <Flex gap={4} mb={3} wrap="wrap" align="center">
            <Input
              placeholder="Filter items…"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              maxW="280px"
              bg="bg.panel"
            />
            <Checkbox
              checked={onlyOpen}
              onCheckedChange={(e) => setOnlyOpen(!!e.checked)}
            >
              Not counted yet
            </Checkbox>
            {!a.expected_hidden && (
              <Checkbox
                checked={onlyVariance}
                onCheckedChange={(e) => setOnlyVariance(!!e.checked)}
              >
                Differences only
              </Checkbox>
            )}
          </Flex>
          <Table.Root size="sm" bg="bg.panel" borderRadius="md">
            <Table.Header>
              <Table.Row>
                <Table.ColumnHeader>Item</Table.ColumnHeader>
                {!a.expected_hidden && (
                  <Table.ColumnHeader textAlign="end">
                    Expected
                  </Table.ColumnHeader>
                )}
                <Table.ColumnHeader>Counted</Table.ColumnHeader>
                <Table.ColumnHeader>Skip</Table.ColumnHeader>
                {!a.expected_hidden && (
                  <>
                    <Table.ColumnHeader textAlign="end">
                      Difference
                    </Table.ColumnHeader>
                    <Table.ColumnHeader textAlign="end">
                      Value
                    </Table.ColumnHeader>
                  </>
                )}
                <Table.ColumnHeader>Reason</Table.ColumnHeader>
                <Table.ColumnHeader>Note</Table.ColumnHeader>
                {a.status === "posted" && (
                  <Table.ColumnHeader textAlign="end">
                    Posted
                  </Table.ColumnHeader>
                )}
              </Table.Row>
            </Table.Header>
            <Table.Body>
              {shown.map((l, i) => (
                <Fragment key={l.id}>
                  {(i === 0 ||
                    shown[i - 1].category_name !== l.category_name) && (
                    <Table.Row bg="bg.muted">
                      <Table.Cell colSpan={10} fontWeight="semibold">
                        {l.category_name}
                      </Table.Cell>
                    </Table.Row>
                  )}
                  <LineRow
                    line={l}
                    editable={counting}
                    hidden={a.expected_hidden}
                    posted={a.status === "posted"}
                    onSave={(line) => save.mutate(line)}
                  />
                </Fragment>
              ))}
            </Table.Body>
          </Table.Root>
          {shown.length === 0 && (
            <Text color="fg.muted" py={6} textAlign="center">
              No items match.
            </Text>
          )}
        </>
      )}

      <ItemPickerDialog
        open={picking}
        onClose={() => setPicking(false)}
        title="Add an item found on the shelf"
        inGrid={new Set(lines.map((l) => l.item_id))}
        onPick={(item) => {
          setPicking(false)
          act(
            "add",
            () =>
              StockAuditService.addStockAuditItem({
                id: a.id,
                requestBody: { item_id: item.id },
              }),
            `${item.name} added.`,
          )
        }}
      />
      <ResourceFormDialog
        open={returning}
        onOpenChange={setReturning}
        title="Return for recount"
        description="The counters see this note at the top of the audit."
        fields={[
          {
            name: "note",
            label: "What to recount",
            type: "textarea",
            required: true,
          },
        ]}
        initial={{ note: "" }}
        mode="create"
        submitLabel="Return"
        onSubmit={(v) =>
          act(
            "return",
            () =>
              StockAuditService.returnStockAudit({
                id: a.id,
                requestBody: { note: v.note.trim() },
              }),
            "Returned for recount.",
          )
        }
      />
      {dialog}
    </Container>
  )
}

function LineRow({
  line: l,
  editable,
  hidden,
  posted,
  onSave,
}: {
  line: StockAuditLinePublic
  editable: boolean
  hidden: boolean
  posted: boolean
  onSave: (line: StockAuditLineIn) => void
}) {
  const [qty, setQty] = useState(l.counted_qty ?? "")
  const [note, setNote] = useState(l.note ?? "")
  useEffect(() => setQty(l.counted_qty ?? ""), [l.counted_qty])
  useEffect(() => setNote(l.note ?? ""), [l.note])
  const base = toIn(l)
  const variance = Number(l.variance ?? 0)
  const missing = l.needs_reason && !l.reason_code

  return (
    <Table.Row bg={missing ? "red.subtle" : undefined}>
      <Table.Cell>
        <Text>{l.item_name}</Text>
        <Text fontSize="xs" color="fg.muted">
          {l.item_code} · {l.unit}
          {l.added_by_hand && " · added during count"}
          {l.counted_by_name && ` · counted by ${l.counted_by_name}`}
        </Text>
      </Table.Cell>
      {!hidden && (
        <Table.Cell textAlign="end">
          {formatQty(l.expected_qty, l.unit)}
        </Table.Cell>
      )}
      <Table.Cell>
        {editable && !l.skipped ? (
          <Input
            size="sm"
            type="number"
            min={0}
            step="any"
            w="110px"
            value={qty}
            aria-label={`Counted ${l.item_name}`}
            onChange={(e) => setQty(e.target.value)}
            onBlur={() => {
              const next = qty === "" ? null : qty
              if (String(next ?? "") !== String(l.counted_qty ?? ""))
                onSave({ ...base, counted_qty: next })
            }}
          />
        ) : l.skipped ? (
          <Text color="fg.muted">Skipped</Text>
        ) : (
          formatQty(l.counted_qty, l.unit)
        )}
      </Table.Cell>
      <Table.Cell>
        <Checkbox
          size="sm"
          checked={l.skipped}
          disabled={!editable}
          aria-label={`Skip ${l.item_name}`}
          onCheckedChange={(e) =>
            onSave({
              ...base,
              skipped: !!e.checked,
              counted_qty: e.checked ? null : base.counted_qty,
            })
          }
        />
      </Table.Cell>
      {!hidden && (
        <>
          <Table.Cell
            textAlign="end"
            color={
              variance < 0 ? "red.fg" : variance > 0 ? "sage.fg" : undefined
            }
          >
            {l.variance === null
              ? "–"
              : `${variance > 0 ? "+" : ""}${formatQty(l.variance, l.unit)}`}
            {l.variance_pct !== null && variance !== 0 && (
              <Text as="span" fontSize="xs" color="fg.muted">
                {" "}
                ({Number(l.variance_pct).toFixed(0)} %)
              </Text>
            )}
          </Table.Cell>
          <Table.Cell textAlign="end">
            {l.value === null
              ? l.variance && variance !== 0
                ? "no price"
                : "–"
              : money(l.value)}
          </Table.Cell>
        </>
      )}
      <Table.Cell>
        {editable ? (
          <NativeSelect.Root size="sm" w="170px">
            <NativeSelect.Field
              value={l.reason_code ?? ""}
              aria-label={`Reason for ${l.item_name}`}
              onChange={(e) =>
                onSave({
                  ...base,
                  reason_code: (e.target.value ||
                    null) as StockAuditReason | null,
                })
              }
            >
              <option value="">{missing ? "Reason needed…" : "–"}</option>
              {REASONS.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </NativeSelect.Field>
            <NativeSelect.Indicator />
          </NativeSelect.Root>
        ) : (
          reasonLabel(l.reason_code)
        )}
      </Table.Cell>
      <Table.Cell>
        {editable ? (
          <Input
            size="sm"
            w="180px"
            value={note}
            placeholder="Note"
            aria-label={`Note for ${l.item_name}`}
            onChange={(e) => setNote(e.target.value)}
            onBlur={() => {
              if ((note.trim() || null) !== (l.note ?? null))
                onSave({ ...base, note: note.trim() || null })
            }}
          />
        ) : (
          l.note ?? "–"
        )}
      </Table.Cell>
      {posted && (
        <Table.Cell textAlign="end">
          {l.posted_qty === null ? "–" : formatQty(l.posted_qty, l.unit)}
        </Table.Cell>
      )}
    </Table.Row>
  )
}
