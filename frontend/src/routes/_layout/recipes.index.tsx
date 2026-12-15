import { Button, HStack, Link, Text } from "@chakra-ui/react"
import { useQueryClient } from "@tanstack/react-query"
import {
  Link as RouterLink,
  createFileRoute,
  useNavigate,
} from "@tanstack/react-router"
import { useMemo, useState } from "react"

import { type RecipePublic, RecipeService } from "@/client"
import { personLabel } from "@/components/Academic/AssignPeopleDialog"
import usePrograms from "@/components/Academic/usePrograms"
import {
  recipeDefaults,
  recipeFields,
  recipeValues,
} from "@/components/Recipes/recipeForm"
import FilterSelect from "@/components/Resource/FilterSelect"
import ResourceFormDialog from "@/components/Resource/ResourceFormDialog"
import ResourcePage from "@/components/Resource/ResourcePage"
import { dateOnly } from "@/components/Resource/format"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/recipes/")({
  component: Recipes,
})

function Recipes() {
  const { can } = usePermissions()
  const { programs } = usePrograms()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [programId, setProgramId] = useState("")
  const [mine, setMine] = useState(false)
  const [copying, setCopying] = useState<RecipePublic | null>(null)

  const canAuthor = can("recipes:write_own") || can("recipes:write_any")
  const fields = recipeFields(programs)
  const copyFields = fields.filter((f) => f.name !== "description")
  const copyInitial = useMemo(
    () => ({
      name: copying ? `Copy of ${copying.name}` : "",
      program_id: copying?.program_id ?? "",
    }),
    [copying],
  )
  const open = (id: string) =>
    navigate({ to: "/recipes/$recipeId", params: { recipeId: id } })

  return (
    <>
      <ResourcePage<RecipePublic>
        title="Recipes"
        description="Ingredient quantities per student. Order requests are built from these. Faculty edit their own recipes; Directors can edit any."
        queryKey="recipes"
        noun="Recipe"
        defaultSort="name"
        filters={{ programId, mine }}
        fetchPage={(p) =>
          RecipeService.readRecipes({
            ...p,
            programId: programId || undefined,
            mine,
          })
        }
        rowId={(r) => r.id}
        isActive={(r) => r.is_active}
        canWrite={canAuthor}
        lockedLabel="Read only"
        locked={(r) =>
          r.can_edit ? null : "Only the owner or a Director can change it"
        }
        rowActions={(r) => (
          <>
            <Button size="xs" variant="outline" onClick={() => open(r.id)}>
              Open
            </Button>
            {canAuthor && (
              <Button size="xs" variant="ghost" onClick={() => setCopying(r)}>
                Copy
              </Button>
            )}
          </>
        )}
        toolbar={
          <HStack gap={3}>
            <FilterSelect
              label="Program"
              value={programId}
              onChange={setProgramId}
              allLabel="All programs"
              options={programs.map((p) => ({ value: p.id, label: p.name }))}
            />
            {canAuthor && (
              <Button
                size="sm"
                variant={mine ? "solid" : "outline"}
                onClick={() => setMine(!mine)}
              >
                My recipes
              </Button>
            )}
          </HStack>
        }
        columns={[
          {
            header: "Name",
            sortKey: "name",
            render: (r) => (
              <Link asChild fontWeight="medium" color="brand.fg">
                <RouterLink to="/recipes/$recipeId" params={{ recipeId: r.id }}>
                  {r.name}
                </RouterLink>
              </Link>
            ),
          },
          {
            header: "Program",
            render: (r) =>
              r.program_name ?? <Text color="fg.muted">All programs</Text>,
          },
          {
            header: "Owner",
            render: (r) => (r.owner ? personLabel(r.owner) : "–"),
          },
          {
            header: "Ingredients",
            render: (r) => r.ingredient_count ?? 0,
          },
          {
            header: "Updated",
            sortKey: "updated_at",
            render: (r) => dateOnly(r.updated_at ?? r.created_at),
          },
        ]}
        fields={fields}
        defaults={{ ...recipeDefaults, program_id: programId }}
        toValues={recipeValues}
        create={async (body) => {
          const r = await RecipeService.createRecipe({
            requestBody: body as never,
          })
          open(r.id)
        }}
        update={(r, body) =>
          RecipeService.updateRecipe({ id: r.id, requestBody: body as never })
        }
        deactivate={(r) => RecipeService.deactivateRecipe({ id: r.id })}
        activate={(r) => RecipeService.activateRecipe({ id: r.id })}
      />
      <ResourceFormDialog
        open={!!copying}
        onOpenChange={(o) => !o && setCopying(null)}
        title="Copy recipe"
        description="The copy is yours to edit. Ingredients are copied as they are now."
        fields={copyFields}
        initial={copyInitial}
        mode="create"
        submitLabel="Copy"
        onSubmit={async (values) => {
          if (!copying) return
          const r = await RecipeService.copyRecipe({
            id: copying.id,
            requestBody: {
              name: values.name,
              program_id: values.program_id || null,
            },
          })
          queryClient.invalidateQueries({ queryKey: ["recipes"] })
          open(r.id)
        }}
      />
    </>
  )
}
