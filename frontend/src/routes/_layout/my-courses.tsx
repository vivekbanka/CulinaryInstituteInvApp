import {
  Badge,
  Box,
  Button,
  Container,
  EmptyState,
  Flex,
  HStack,
  Heading,
  Text,
  VStack,
} from "@chakra-ui/react"
import { useQuery } from "@tanstack/react-query"
import { createFileRoute, useNavigate } from "@tanstack/react-router"
import { useState } from "react"
import { FiBookOpen } from "react-icons/fi"

import {
  type CourseOfferingPublic,
  OfferingService,
  type OrderRequestPublic,
  OrderRequestService,
} from "@/client"
import { personLabel } from "@/components/Academic/AssignPeopleDialog"
import usePrograms from "@/components/Academic/usePrograms"
import { RequestStatusBadge } from "@/components/Orders/status"
import useSemesterPicker from "@/components/Orders/useSemesterPicker"
import FilterSelect from "@/components/Resource/FilterSelect"
import { apiErrorMessage } from "@/components/Resource/apiError"
import useCustomToast from "@/hooks/useCustomToast"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/my-courses")({
  component: MyCourses,
})

const CHIP: Record<string, string> = {
  draft: "gray",
  submitted: "gold",
  returned: "red",
  consolidated: "sage",
}

function MyCourses() {
  const { can } = usePermissions()
  const { programs } = usePrograms()
  const navigate = useNavigate()
  const { showErrorToast } = useCustomToast()
  const { semesters, semesterId, setSemesterId } = useSemesterPicker()
  const [programId, setProgramId] = useState("")
  const [mine, setMine] = useState(false)
  const [opening, setOpening] = useState<string | null>(null)

  const { data: offerings, isLoading } = useQuery({
    queryKey: ["offerings", "my-courses", semesterId, programId, mine],
    queryFn: () =>
      OfferingService.readOfferings({
        semesterId,
        programId: programId || undefined,
        mine,
        limit: 500,
        sortBy: "course_name",
      }),
    enabled: !!semesterId,
  })
  const { data: requests } = useQuery({
    queryKey: ["order-requests", "semester", semesterId],
    queryFn: () =>
      OrderRequestService.readOrderRequests({ semesterId, limit: 500 }),
    enabled: !!semesterId,
  })

  const byOffering = new Map<string, Map<number, OrderRequestPublic>>()
  for (const r of requests?.data ?? []) {
    if (!r.offering_id) continue // event requests live on the Events page
    if (!byOffering.has(r.offering_id)) byOffering.set(r.offering_id, new Map())
    byOffering.get(r.offering_id)?.set(r.week_no, r)
  }
  const canRequest = can("orders:request_own") || can("orders:request_program")

  const open = async (o: CourseOfferingPublic, week: number) => {
    const key = `${o.id}:${week}`
    setOpening(key)
    try {
      const r = await OrderRequestService.openOrderRequest({
        requestBody: { offering_id: o.id, week_no: week },
      })
      navigate({ to: "/requests/$requestId", params: { requestId: r.id } })
    } catch (err) {
      showErrorToast(apiErrorMessage(err))
    } finally {
      setOpening(null)
    }
  }

  const rows = offerings?.data ?? []
  return (
    <Container maxW="full" pb={12}>
      <Heading size="lg" pt={12}>
        My Courses
      </Heading>
      <Text color="fg.muted" mt={1}>
        Weekly order requests for the courses you teach
        {can("orders:request_program") ? " or direct" : ""}. Pick a week to
        build or review its request.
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
          label="Program"
          value={programId}
          onChange={setProgramId}
          allLabel="All programs"
          options={programs.map((p) => ({ value: p.id, label: p.name }))}
        />
        <Button
          size="sm"
          variant={mine ? "solid" : "outline"}
          onClick={() => setMine(!mine)}
        >
          I teach
        </Button>
        <HStack gap={2} ml="auto" fontSize="xs" color="fg.muted">
          {(["draft", "submitted", "returned", "consolidated"] as const).map(
            (s) => (
              <RequestStatusBadge key={s} status={s} />
            ),
          )}
        </HStack>
      </Flex>

      {!isLoading && rows.length === 0 ? (
        <EmptyState.Root>
          <EmptyState.Content>
            <EmptyState.Indicator>
              <FiBookOpen />
            </EmptyState.Indicator>
            <VStack textAlign="center">
              <EmptyState.Title>No courses this semester</EmptyState.Title>
              <EmptyState.Description>
                Courses appear here once a Director assigns you to an offering.
              </EmptyState.Description>
            </VStack>
          </EmptyState.Content>
        </EmptyState.Root>
      ) : (
        <VStack align="stretch" gap={3}>
          {rows.map((o) => {
            const weeks = byOffering.get(o.id)
            return (
              <Box
                key={o.id}
                bg="bg.panel"
                borderRadius="md"
                borderWidth="1px"
                borderColor="border"
                p={4}
              >
                <Flex justify="space-between" wrap="wrap" gap={2}>
                  <Box>
                    <HStack gap={2}>
                      <Text fontWeight="semibold">{o.course_name}</Text>
                      {o.course_level && (
                        <Badge colorPalette="brand">L{o.course_level}</Badge>
                      )}
                      <Badge variant="outline">{o.location_name}</Badge>
                    </HStack>
                    <Text fontSize="sm" color="fg.muted">
                      {o.program_name ?? "No program"} · {o.student_count}{" "}
                      students ·{" "}
                      {o.faculty?.length
                        ? o.faculty.map(personLabel).join(", ")
                        : "No faculty assigned"}
                    </Text>
                  </Box>
                </Flex>
                <Flex gap={2} mt={3} wrap="wrap">
                  {Array.from(
                    { length: (o.end_week ?? 1) - (o.start_week ?? 1) + 1 },
                    (_, i) => (o.start_week ?? 1) + i,
                  ).map((week) => {
                    const r = weeks?.get(week)
                    const disabled = !r && !canRequest
                    return (
                      <Button
                        key={week}
                        size="sm"
                        minW="84px"
                        variant={r ? "subtle" : "outline"}
                        colorPalette={r ? CHIP[r.status] : "gray"}
                        title={
                          r
                            ? `${r.status} · ${r.line_count} item line(s)`
                            : disabled
                              ? "No request"
                              : "Start a request"
                        }
                        disabled={disabled}
                        loading={opening === `${o.id}:${week}`}
                        onClick={() =>
                          r
                            ? navigate({
                                to: "/requests/$requestId",
                                params: { requestId: r.id },
                              })
                            : open(o, week)
                        }
                      >
                        Week {week}
                      </Button>
                    )
                  })}
                </Flex>
              </Box>
            )
          })}
        </VStack>
      )}
    </Container>
  )
}
