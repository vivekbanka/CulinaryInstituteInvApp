import { Text } from "@chakra-ui/react"
import { createFileRoute } from "@tanstack/react-router"

import { SupplierService, type SuppliersPublic } from "@/client"
import ResourcePage from "@/components/Resource/ResourcePage"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/suppliers")({
  component: Suppliers,
})

function Suppliers() {
  const { can } = usePermissions()
  return (
    <ResourcePage<SuppliersPublic>
      title="Suppliers"
      queryKey="suppliers"
      noun="Supplier"
      defaultSort="supplier_name"
      fetchPage={({ includeInactive: _i, ...p }) =>
        SupplierService.readSuppliers({ ...p })
      }
      rowId={(r) => r.supplier_id}
      isActive={(r) => r.is_active ?? true}
      canWrite={can("master_data:write")}
      columns={[
        {
          header: "Code",
          render: (r) => <Text fontWeight="medium">{r.code ?? ""}</Text>,
          sortKey: "code",
        },
        {
          header: "Name",
          render: (r) => r.supplier_name,
          sortKey: "supplier_name",
        },
        { header: "Contact", render: (r) => r.contact_person ?? "" },
        { header: "Phone", render: (r) => r.phone_number ?? "" },
        { header: "Email", render: (r) => r.email ?? "" },
      ]}
      fields={[
        { name: "code", label: "Code", placeholder: "e.g. RD, S, MF" },
        { name: "supplier_name", label: "Name", required: true },
        { name: "contact_person", label: "Contact person" },
        { name: "phone_number", label: "Phone" },
        { name: "email", label: "Email" },
        { name: "address", label: "Address", type: "textarea" },
      ]}
      defaults={{
        code: "",
        supplier_name: "",
        contact_person: "",
        phone_number: "",
        email: "",
        address: "",
      }}
      toValues={(r) => ({
        code: r.code ?? "",
        supplier_name: r.supplier_name,
        contact_person: r.contact_person ?? "",
        phone_number: r.phone_number ?? "",
        email: r.email ?? "",
        address: r.address ?? "",
      })}
      create={(body) =>
        SupplierService.createSupplier({ requestBody: body as never })
      }
      update={(r, body) =>
        SupplierService.updateSupplier({
          id: r.supplier_id,
          requestBody: body as never,
        })
      }
      deactivate={(r) => SupplierService.deleteSupplier({ id: r.supplier_id })}
    />
  )
}
