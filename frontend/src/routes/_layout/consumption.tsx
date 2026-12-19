import {
  Badge,
  Button,
  Container,
  EmptyState,
  Flex,
  Heading,
  Table,
  Text,
  VStack,
} from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useState } from "react"
import { FiCoffee } from "react-icons/fi"

import { type ConsumptionResult, ConsumptionService } from "@/client"
import { OrderStatusBadge } from "@/components/Orders/status"
import useSemesterPicker from "@/components/Orders/useSemesterPicker"
import { useConfirm } from "@/components/Resource/ConfirmDialog"
import FilterSelect from "@/components/Resource/FilterSelect"
import { apiErrorMessage } from "@/components/Resource/apiError"
import { dateOnly } from "@/components/Resource/format"
import useCustomToast from "@/hooks/useCustomToast"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/consumption")({
  component: Consumption,
})

const STATES: Record<string, { label: string; palette: string }> = {
  due: { label: "Due", palette: "gold" },
  waiting_delivery: { label: "Waiting for delivery", palette: "gray" },
  upcoming: { label: "Week not over", palette: "gray" },
  consumed: { label: "Consumed", palette: "sage" },
}

function Consumption() {
  const { can } = usePermissions()
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const [confirmDialog, confirm] = useConfirm()
  const { semesters, semesterId, setSemesterId } = useSemesterPicker()
  const [state, setState] = useState("")
  const [busy, setBusy] = useState<string | null>(null)

  const { data, error } = useQuery({
    queryKey: ["consumption", semesterId, state],
    queryFn: () =>
      ConsumptionService.readConsumption({
        semesterId: semesterId || undefined,
        state: state || undefined,
        limit: 500,
      }),
    enabled: can("stock:count"),
  })
  const rows = data?.data ?? []
  const due = rows.filter((r) => r.state === "due").length

  if (!can("stock:count"))
    return (
      <Container pt={12}>
        <Text>You don't have permission to record consumption.</Text>
      </Container>
    )

  const report = (r: ConsumptionResult) => {
    showSuccessToast(
      r.requests_consumed
        ? `${r.requests_consumed} request(s) consumed: ${r.transactions} stock transactions.`
        : "Nothing was due.",
    )
    if (r.shortfall_lines)
      showErrorToast(
        `${r.shortfall_lines} item(s) had less stock than the class needed. Check them with a stock count.`,
      )
    queryClient.invalidateQueries({ queryKey: ["consumption"] })
    queryClient.invalidateQueries({ queryKey: ["stock"] })
  }
  const run = async (key: string, fn: () => Promise<ConsumptionResult>) => {
    setBusy(key)
    try {
      report(await fn())
    } catch (err) {
      showErrorToast(apiErrorMessage(err))
    } finally {
      setBusy(null)
    }
  }
  const consumeOne = async (requestId: string, label: string) => {
    if (
      await confirm({
        title: "Consume now",
        body: `Take ${label}'s class use out of stock now, before the week ends? This can't be undone (fix mistakes with a stock count).`,
        confirmLabel: "Consume now",
      })
    )
      run(requestId, () => ConsumptionService.consumeOne({ requestId }))
  }

  return (
    <Container maxW="full" pb={12}>
      {confirmDialog}
      <Heading size="lg" pt={12}>
        Consumption
      </Heading>
      <Text color="fg.muted" mt={1} maxW="800px">
        When a week is over and its order was received, what each class used
        (recipes × students, plus extra items) is taken out of stock at the
        course's location. This runs automatically every hour; you can also run
        it now. Stock never goes below zero: missing quantities are reported.
      </Text>
      <Flex gap={3} my={4} wrap="wrap" align="center">
        <FilterSelect
          label="Semester"
          value={semesterId}
          onChange={setSemesterId}
          options={semesters.map((s) => ({
            value: s.semester_id,
            label: s.semester_name,
          }))}
        />
        <FilterSelect
          label="State"
          value={state}
          onChange={setState}
          allLabel="All states"
          options={Object.entries(STATES).map(([value, s]) => ({
            value,
            label: s.label,
          }))}
        />
        <Button
          size="sm"
          onClick={() => run("all", () => ConsumptionService.runConsumption())}
          loading={busy === "all"}
          disabled={!!busy}
        >
          Consume due weeks now{due ? ` (${due})` : ""}
        </Button>
      </Flex>
      {error ? (
        <Text color="red.fg">{apiErrorMessage(error)}</Text>
      ) : rows.length === 0 ? (
        <EmptyState.Root>
          <EmptyState.Content>
            <EmptyState.Indicator>
              <FiCoffee />
            </EmptyState.Indicator>
            <VStack textAlign="center">
              <EmptyState.Title>Nothing here</EmptyState.Title>
              <EmptyState.Description>
                Requests appear once they are on an order.
              </EmptyState.Description>
            </VStack>
          </EmptyState.Content>
        </EmptyState.Root>
      ) : (
        <Table.Root size="sm" bg="bg.panel" borderRadius="md">
          <Table.Header>
            <Table.Row>
              <Table.ColumnHeader>Course</Table.ColumnHeader>
              <Table.ColumnHeader>Program</Table.ColumnHeader>
              <Table.ColumnHeader>Location</Table.ColumnHeader>
              <Table.ColumnHeader>Week</Table.ColumnHeader>
              <Table.ColumnHeader>Week ends</Table.ColumnHeader>
              <Table.ColumnHeader>Order</Table.ColumnHeader>
              <Table.ColumnHeader>State</Table.ColumnHeader>
              <Table.ColumnHeader textAlign="end">Items</Table.ColumnHeader>
              <Table.ColumnHeader w="1%" />
            </Table.Row>
          </Table.Header>
          <Table.Body>
            {rows.map((r) => {
              const st = STATES[r.state] ?? STATES.upcoming
              const early =
                r.state === "upcoming" &&
                (r.order_status === "ordered" || r.order_status === "received")
              return (
                <Table.Row key={r.request_id}>
                  <Table.Cell fontWeight="medium">
                    {r.course_name}
                    {r.course_level ? ` (L${r.course_level})` : ""}
                    {r.event_id && (
                      <Badge ml={2} colorPalette="gold" size="sm">
                        Event
                      </Badge>
                    )}
                  </Table.Cell>
                  <Table.Cell>{r.program_name}</Table.Cell>
                  <Table.Cell>{r.location_name}</Table.Cell>
                  <Table.Cell>{r.week_no}</Table.Cell>
                  <Table.Cell>{dateOnly(r.week_ends)}</Table.Cell>
                  <Table.Cell>
                    {r.order_status && (
                      <OrderStatusBadge status={r.order_status} />
                    )}
                  </Table.Cell>
                  <Table.Cell>
                    <Badge colorPalette={st.palette}>{st.label}</Badge>
                    {r.state === "consumed" && (
                      <Text fontSize="xs" color="fg.muted">
                        {dateOnly(r.consumed_at)}
                      </Text>
                    )}
                  </Table.Cell>
                  <Table.Cell textAlign="end">
                    {r.required_lines}
                    {(r.shortfall_lines ?? 0) > 0 && (
                      <Text fontSize="xs" color="red.fg">
                        {r.shortfall_lines} short
                      </Text>
                    )}
                  </Table.Cell>
                  <Table.Cell>
                    {(r.state === "due" || early) && (
                      <Button
                        size="xs"
                        variant="outline"
                        loading={busy === r.request_id}
                        disabled={!!busy}
                        onClick={() =>
                          consumeOne(
                            r.request_id,
                            r.event_id
                              ? r.course_name
                              : `${r.course_name} week ${r.week_no}`,
                          )
                        }
                      >
                        Consume now
                      </Button>
                    )}
                  </Table.Cell>
                </Table.Row>
              )
            })}
          </Table.Body>
        </Table.Root>
      )}
    </Container>
  )
}
