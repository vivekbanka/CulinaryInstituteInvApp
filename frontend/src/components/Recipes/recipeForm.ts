import type { ProgramPublic, RecipePublic } from "@/client"
import type {
  FieldDef,
  FormValues,
} from "@/components/Resource/ResourceFormDialog"

/** Name, program and description: used by Add, Edit and Copy. */
export function recipeFields(programs: ProgramPublic[]): FieldDef[] {
  return [
    {
      name: "name",
      label: "Name",
      required: true,
      placeholder: "e.g. Pâte à choux",
    },
    {
      name: "program_id",
      label: "Program",
      type: "select",
      placeholder: "All programs",
      options: programs.map((p) => ({ value: p.id, label: p.name })),
      help: "Optional. Leave empty for a recipe any program can use.",
    },
    { name: "description", label: "Description", type: "textarea" },
  ]
}

export const recipeDefaults: FormValues = {
  name: "",
  program_id: "",
  description: "",
}

export const recipeValues = (r: RecipePublic): FormValues => ({
  name: r.name,
  program_id: r.program_id ?? "",
  description: r.description ?? "",
})
