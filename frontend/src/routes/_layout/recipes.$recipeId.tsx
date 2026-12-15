import {
  Badge,
  Box,
  Button,
  Container,
  Flex,
  HStack,
  Heading,
  Link,
  Skeleton,
  Stack,
  Text,
} from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import {
  Link as RouterLink,
  createFileRoute,
  useNavigate,
} from "@tanstack/react-router"
import { useMemo, useState } from "react"
import { FiArrowLeft } from "react-icons/fi"

import { RecipeService } from "@/client"
import { personLabel } from "@/components/Academic/AssignPeopleDialog"
import usePrograms from "@/components/Academic/usePrograms"
import IngredientGrid from "@/components/Recipes/IngredientGrid"
import RecipeTotals from "@/components/Recipes/RecipeTotals"
import { recipeFields, recipeValues } from "@/components/Recipes/recipeForm"
import { useConfirm } from "@/components/Resource/ConfirmDialog"
import ResourceFormDialog, {
  toBody,
} from "@/components/Resource/ResourceFormDialog"
import { apiErrorMessage } from "@/components/Resource/apiError"
import useCustomToast from "@/hooks/useCustomToast"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/recipes/$recipeId")({
  component: RecipeDetail,
})

function RecipeDetail() {
  const { recipeId } = Route.useParams()
  const { can } = usePermissions()
  const { programs } = usePrograms()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const [confirmDialog, confirm] = useConfirm()
  const [dialog, setDialog] = useState<"edit" | "copy" | null>(null)

  const { data: recipe, error } = useQuery({
    queryKey: ["recipes", "detail", recipeId],
    queryFn: () => RecipeService.readRecipe({ id: recipeId }),
  })
  const { data: source } = useQuery({
    queryKey: ["recipes", "detail", recipe?.copied_from_id],
    queryFn: () =>
      RecipeService.readRecipe({ id: recipe?.copied_from_id as string }),
    enabled: !!recipe?.copied_from_id,
  })

  const canAuthor = can("recipes:write_own") || can("recipes:write_any")
  const fields = recipeFields(programs)
  const copyFields = fields.filter((f) => f.name !== "description")
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["recipes"] })
  // Computed when a dialog opens, so a background refetch doesn't reset the form.
  // biome-ignore lint/correctness/useExhaustiveDependencies: see above
  const initial = useMemo(
    () =>
      recipe
        ? dialog === "copy"
          ? {
              name: `Copy of ${recipe.name}`,
              program_id: recipe.program_id ?? "",
            }
          : recipeValues(recipe)
        : {},
    [dialog],
  )

  if (error)
    return (
      <Container maxW="full" pt={12}>
        <Text color="red.fg">{apiErrorMessage(error)}</Text>
      </Container>
    )
  if (!recipe)
    return (
      <Container maxW="full" pt={12}>
        <Skeleton h="40px" w="300px" mb={4} />
        <Skeleton h="200px" />
      </Container>
    )

  const canEdit = !!recipe.can_edit
  const toggleActive = async () => {
    const active = recipe.is_active
    const ok = await confirm({
      title: `${active ? "Deactivate" : "Activate"} recipe`,
      body: active
        ? "It will be hidden from the library and can't be added to new order requests. You can activate it again later."
        : "It will be available again.",
      confirmLabel: active ? "Deactivate" : "Activate",
      danger: active,
    })
    if (!ok) return
    try {
      await (active
        ? RecipeService.deactivateRecipe({ id: recipe.id })
        : RecipeService.activateRecipe({ id: recipe.id }))
      showSuccessToast(`Recipe ${active ? "deactivated" : "activated"}.`)
      refresh()
    } catch (err) {
      showErrorToast(apiErrorMessage(err))
    }
  }

  return (
    <Container maxW="full" pb={12}>
      <Link asChild fontSize="sm" color="fg.muted" mt={6} display="inline-flex">
        <RouterLink to="/recipes">
          <FiArrowLeft /> Recipes
        </RouterLink>
      </Link>
      <Flex justify="space-between" align="flex-start" wrap="wrap" gap={3}>
        <Box>
          <Heading size="lg" pt={4}>
            {recipe.name}
          </Heading>
          <HStack mt={2} gap={2} wrap="wrap">
            <Badge colorPalette={recipe.program_name ? "brand" : "gray"}>
              {recipe.program_name ?? "All programs"}
            </Badge>
            {!recipe.is_active && <Badge colorPalette="gray">Inactive</Badge>}
            {!canEdit && <Badge colorPalette="gold">Read only</Badge>}
            <Text fontSize="sm" color="fg.muted">
              Owner: {recipe.owner ? personLabel(recipe.owner) : "–"}
            </Text>
          </HStack>
          {recipe.copied_from_id && (
            <Text fontSize="sm" color="fg.muted" mt={1}>
              Copied from{" "}
              <Link asChild color="brand.fg">
                <RouterLink
                  to="/recipes/$recipeId"
                  params={{ recipeId: recipe.copied_from_id }}
                >
                  {source?.name ?? "another recipe"}
                </RouterLink>
              </Link>
            </Text>
          )}
          {recipe.description && (
            <Text mt={3} maxW="3xl" whiteSpace="pre-wrap">
              {recipe.description}
            </Text>
          )}
        </Box>
        <HStack pt={4}>
          {canEdit && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => setDialog("edit")}
            >
              Edit details
            </Button>
          )}
          {canAuthor && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => setDialog("copy")}
            >
              Copy
            </Button>
          )}
          {canEdit && (
            <Button
              size="sm"
              variant="ghost"
              colorPalette={recipe.is_active ? "red" : "sage"}
              onClick={toggleActive}
            >
              {recipe.is_active ? "Deactivate" : "Activate"}
            </Button>
          )}
        </HStack>
      </Flex>

      <Stack gap={10} mt={8}>
        <IngredientGrid recipe={recipe} canEdit={canEdit} />
        <RecipeTotals
          recipeId={recipe.id}
          version={recipe.updated_at ?? recipe.created_at}
        />
      </Stack>

      <ResourceFormDialog
        open={dialog === "edit"}
        onOpenChange={(o) => !o && setDialog(null)}
        title="Edit recipe"
        fields={fields}
        initial={initial}
        mode="edit"
        onSubmit={async (values) => {
          await RecipeService.updateRecipe({
            id: recipe.id,
            requestBody: toBody(values, fields, "edit") as never,
          })
          showSuccessToast("Recipe saved.")
          refresh()
        }}
      />
      <ResourceFormDialog
        open={dialog === "copy"}
        onOpenChange={(o) => !o && setDialog(null)}
        title="Copy recipe"
        description="The copy is yours to edit. Ingredients are copied as they are now."
        fields={copyFields}
        initial={initial}
        mode="create"
        submitLabel="Copy"
        onSubmit={async (values) => {
          const r = await RecipeService.copyRecipe({
            id: recipe.id,
            requestBody: {
              name: values.name,
              program_id: values.program_id || null,
            },
          })
          refresh()
          navigate({ to: "/recipes/$recipeId", params: { recipeId: r.id } })
        }}
      />
      {confirmDialog}
    </Container>
  )
}
