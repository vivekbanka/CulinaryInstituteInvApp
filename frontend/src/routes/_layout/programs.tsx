import { Button, Text } from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useState } from "react"

import { type ProgramPublic, ProgramService } from "@/client"
import AssignPeopleDialog, {
  personLabel,
} from "@/components/Academic/AssignPeopleDialog"
import ResourcePage from "@/components/Resource/ResourcePage"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/programs")({
  component: Programs,
})

function Programs() {
  const { can } = usePermissions()
  const queryClient = useQueryClient()
  const canWrite = can("academic:all")
  const [openId, setOpenId] = useState<string | null>(null)
  // Read the open program fresh, so the dialog updates after each change.
  const { data: openProgram } = useQuery({
    queryKey: ["programs", "detail", openId],
    queryFn: () => ProgramService.readProgram({ id: openId as string }),
    enabled: !!openId,
  })

  return (
    <>
      <ResourcePage<ProgramPublic>
        title="Programs"
        description="Culinary, Bakery/Pastry… Each course belongs to one program, and each program's Directors consolidate its orders."
        queryKey="programs"
        noun="Program"
        defaultSort="name"
        fetchPage={(p) => ProgramService.readPrograms({ ...p })}
        rowId={(r) => r.id}
        isActive={(r) => r.is_active}
        canWrite={canWrite}
        rowActions={(r) => (
          <Button size="xs" variant="outline" onClick={() => setOpenId(r.id)}>
            Directors
          </Button>
        )}
        columns={[
          {
            header: "Code",
            render: (r) => <Text fontWeight="medium">{r.code}</Text>,
            sortKey: "code",
          },
          { header: "Name", render: (r) => r.name, sortKey: "name" },
          {
            header: "Directors",
            render: (r) =>
              r.directors?.length ? (
                r.directors.map(personLabel).join(", ")
              ) : (
                <Text color="fg.muted">None</Text>
              ),
          },
        ]}
        fields={[
          {
            name: "code",
            label: "Code",
            required: true,
            placeholder: "e.g. CUL",
          },
          { name: "name", label: "Name", required: true },
          { name: "description", label: "Description", type: "textarea" },
        ]}
        defaults={{ code: "", name: "", description: "" }}
        toValues={(r) => ({
          code: r.code,
          name: r.name,
          description: r.description ?? "",
        })}
        create={(body) =>
          ProgramService.createProgram({ requestBody: body as never })
        }
        update={(r, body) =>
          ProgramService.updateProgram({ id: r.id, requestBody: body as never })
        }
        deactivate={(r) => ProgramService.deactivateProgram({ id: r.id })}
        activate={(r) => ProgramService.activateProgram({ id: r.id })}
      />
      <AssignPeopleDialog
        open={!!openId}
        onClose={() => setOpenId(null)}
        title={`Directors: ${openProgram?.name ?? ""}`}
        description="Directors see this program's courses and offerings, assign faculty, and consolidate its orders."
        roleName="Director"
        assigned={openProgram?.directors ?? []}
        canWrite={canWrite}
        optionsKey="director-options"
        loadOptions={() => ProgramService.readDirectorOptions()}
        assign={(userId) =>
          ProgramService.assignDirector({
            id: openId as string,
            requestBody: { user_id: userId },
          })
        }
        remove={(userId) =>
          ProgramService.removeDirector({ id: openId as string, userId })
        }
        onChanged={() =>
          queryClient.invalidateQueries({ queryKey: ["programs"] })
        }
      />
    </>
  )
}
