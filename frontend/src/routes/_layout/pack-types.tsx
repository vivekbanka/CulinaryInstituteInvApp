import { Text } from "@chakra-ui/react"
import { createFileRoute } from "@tanstack/react-router"

import { type PackTypePublic, PackTypeService } from "@/client"
import ResourcePage from "@/components/Resource/ResourcePage"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/pack-types")({
  component: PackTypes,
})

function PackTypes() {
  const { can } = usePermissions()
  return (
    <ResourcePage<PackTypePublic>
      title="Pack Types"
      description="What an order unit is called on supplier orders: case, box, bag, bottle…"
      queryKey="pack-types"
      noun="Pack type"
      defaultSort="code"
      fetchPage={(p) => PackTypeService.readPackTypes({ ...p })}
      rowId={(r) => r.id}
      isActive={(r) => r.is_active}
      canWrite={can("master_data:write")}
      columns={[
        {
          header: "Code",
          render: (r) => <Text fontWeight="medium">{r.code}</Text>,
          sortKey: "code",
        },
        { header: "Name", render: (r) => r.name, sortKey: "name" },
        {
          header: "Description",
          render: (r) => <Text color="fg.muted">{r.description ?? ""}</Text>,
        },
      ]}
      fields={[
        {
          name: "code",
          label: "Code",
          required: true,
          placeholder: "e.g. crate",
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
        PackTypeService.createPackType({ requestBody: body as never })
      }
      update={(r, body) =>
        PackTypeService.updatePackType({ id: r.id, requestBody: body as never })
      }
      deactivate={(r) => PackTypeService.deactivatePackType({ id: r.id })}
      activate={(r) => PackTypeService.activatePackType({ id: r.id })}
    />
  )
}
