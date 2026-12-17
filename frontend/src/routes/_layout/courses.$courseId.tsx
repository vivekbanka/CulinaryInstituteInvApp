import {
  Badge,
  Box,
  Button,
  CloseButton,
  Container,
  Flex,
  HStack,
  Heading,
  Link,
  Skeleton,
  Table,
  Text,
} from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { Link as RouterLink, createFileRoute } from "@tanstack/react-router"
import { useState } from "react"
import { FaPlus } from "react-icons/fa"
import { FiArrowLeft } from "react-icons/fi"

import {
  type CoursePlanPublic,
  type CoursePlanRecipePublic,
  CoursePlanService,
} from "@/client"
import RecipePickerDialog from "@/components/Orders/RecipePickerDialog"
import { apiErrorMessage } from "@/components/Resource/apiError"
import useCustomToast from "@/hooks/useCustomToast"

export const Route = createFileRoute("/_layout/courses/$courseId")({
  component: CoursePlanPage,
})

function CoursePlanPage() {
  const { courseId } = Route.useParams()
  const queryClient = useQueryClient()
  const { showErrorToast } = useCustomToast()
  const [extraWeeks, setExtraWeeks] = useState(0)
  const [pickWeek, setPickWeek] = useState<number | null>(null)
  const [busyWeek, setBusyWeek] = useState<number | null>(null)

  const key = ["course-plan", courseId]
  const { data: plan, error } = useQuery({
    queryKey: key,
    queryFn: () => CoursePlanService.readCoursePlan({ id: courseId }),
  })

  if (error)
    return (
      <Container maxW="full" pt={12}>
        <Text color="red.fg">{apiErrorMessage(error)}</Text>
      </Container>
    )
  if (!plan)
    return (
      <Container maxW="full" pt={12}>
        <Skeleton h="40px" w="300px" mb={4} />
        <Skeleton h="200px" />
      </Container>
    )

  const byWeek = new Map<number, CoursePlanRecipePublic[]>()
  for (const p of plan.recipes ?? []) {
    byWeek.set(p.week_no, [...(byWeek.get(p.week_no) ?? []), p])
  }
  const weeks = plan.weeks + extraWeeks
  const recipeIds = (week: number) =>
    (byWeek.get(week) ?? []).map((p) => p.recipe_id)

  const saveWeek = async (week: number, ids: string[]) => {
    setBusyWeek(week)
    try {
      const updated: CoursePlanPublic =
        await CoursePlanService.setCoursePlanWeek({
          id: courseId,
          weekNo: week,
          requestBody: { recipe_ids: ids },
        })
      queryClient.setQueryData(key, updated)
      setExtraWeeks(Math.max(0, weeks - updated.weeks))
    } catch (err) {
      showErrorToast(apiErrorMessage(err))
    } finally {
      setBusyWeek(null)
    }
  }

  const planned = (plan.recipes ?? []).length

  return (
    <Container maxW="full" pb={12}>
      <Link asChild fontSize="sm" color="fg.muted" mt={6} display="inline-flex">
        <RouterLink to="/courses">
          <FiArrowLeft /> Courses
        </RouterLink>
      </Link>
      <Heading size="lg" pt={4}>
        {plan.course_name}: weekly plan
      </Heading>
      <HStack mt={2} gap={2} wrap="wrap">
        {plan.level && <Badge colorPalette="brand">L{plan.level}</Badge>}
        <Text fontSize="sm" color="fg.muted">
          {plan.program_name ?? "No program"} · {planned} recipe(s) planned
        </Text>
      </HStack>
      <Text fontSize="sm" color="fg.muted" mt={2} maxW="3xl">
        The recipes taught in each week of the course. Week 1 is the first week
        of each offering. A new order request for that week starts with these
        recipes at the offering's student count; faculty can still change them
        before submitting.
        {!plan.can_edit &&
          " Only Directors of this course's program can change the plan."}
      </Text>

      <Table.Root size="sm" bg="bg.panel" borderRadius="md" mt={6}>
        <Table.Header>
          <Table.Row>
            <Table.ColumnHeader w="100px">Week</Table.ColumnHeader>
            <Table.ColumnHeader>Recipes</Table.ColumnHeader>
            {plan.can_edit && <Table.ColumnHeader w="1%" />}
          </Table.Row>
        </Table.Header>
        <Table.Body>
          {Array.from({ length: weeks }, (_, i) => i + 1).map((week) => {
            const rows = byWeek.get(week) ?? []
            return (
              <Table.Row key={week}>
                <Table.Cell fontWeight="medium" verticalAlign="top">
                  Week {week}
                </Table.Cell>
                <Table.Cell>
                  {rows.length === 0 ? (
                    <Text color="fg.muted" fontSize="sm">
                      Nothing planned
                    </Text>
                  ) : (
                    <Flex gap={2} wrap="wrap">
                      {rows.map((p) => (
                        <Badge
                          key={p.id}
                          variant="outline"
                          colorPalette={p.recipe_is_active ? "sage" : "red"}
                          size="lg"
                          title={
                            p.recipe_is_active
                              ? undefined
                              : "Recipe is inactive; it won't be added to requests"
                          }
                        >
                          <Link asChild>
                            <RouterLink
                              to="/recipes/$recipeId"
                              params={{ recipeId: p.recipe_id }}
                            >
                              {p.recipe_name}
                            </RouterLink>
                          </Link>
                          {plan.can_edit && (
                            <CloseButton
                              size="2xs"
                              aria-label={`Remove ${p.recipe_name}`}
                              disabled={busyWeek === week}
                              onClick={() =>
                                saveWeek(
                                  week,
                                  recipeIds(week).filter(
                                    (id) => id !== p.recipe_id,
                                  ),
                                )
                              }
                            />
                          )}
                        </Badge>
                      ))}
                    </Flex>
                  )}
                </Table.Cell>
                {plan.can_edit && (
                  <Table.Cell verticalAlign="top">
                    <Button
                      size="xs"
                      variant="outline"
                      loading={busyWeek === week}
                      onClick={() => setPickWeek(week)}
                    >
                      <FaPlus /> Add recipe
                    </Button>
                  </Table.Cell>
                )}
              </Table.Row>
            )
          })}
        </Table.Body>
      </Table.Root>
      {plan.can_edit && (
        <Box mt={3}>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => setExtraWeeks(extraWeeks + 1)}
          >
            <FaPlus /> Add week
          </Button>
        </Box>
      )}

      <RecipePickerDialog
        open={pickWeek !== null}
        onClose={() => setPickWeek(null)}
        programId={plan.program_id}
        chosen={new Set(pickWeek ? recipeIds(pickWeek) : [])}
        onPick={(recipe) => {
          const week = pickWeek
          setPickWeek(null)
          if (week === null) return
          const ids = recipeIds(week)
          if (!ids.includes(recipe.id)) saveWeek(week, [...ids, recipe.id])
        }}
      />
    </Container>
  )
}
