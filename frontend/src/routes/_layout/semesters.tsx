import { Text } from "@chakra-ui/react"
import { createFileRoute } from "@tanstack/react-router"

import { SemesterService, type SemestersPublic } from "@/client"
import ResourcePage from "@/components/Resource/ResourcePage"
import { dateOnly, semesterWeeks } from "@/components/Resource/format"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/semesters")({
  component: Semesters,
})

function Semesters() {
  const { can } = usePermissions()
  return (
    <ResourcePage<SemestersPublic>
      title="Semesters"
      description="Terms that courses are offered in. Semesters can't overlap. Offering weeks count from the start date."
      queryKey="semesters"
      noun="Semester"
      defaultSort="start_date"
      fetchPage={(p) => SemesterService.readSemesters({ ...p })}
      rowId={(r) => r.semester_id}
      isActive={(r) => r.is_active !== false}
      canWrite={can("academic:write")}
      columns={[
        {
          header: "Name",
          render: (r) => <Text fontWeight="medium">{r.semester_name}</Text>,
          sortKey: "semester_name",
        },
        {
          header: "Starts",
          render: (r) => dateOnly(r.start_date),
          sortKey: "start_date",
        },
        {
          header: "Ends",
          render: (r) => dateOnly(r.end_date),
          sortKey: "end_date",
        },
        {
          header: "Weeks",
          render: (r) => semesterWeeks(r.start_date, r.end_date),
        },
      ]}
      fields={[
        {
          name: "semester_name",
          label: "Name",
          required: true,
          placeholder: "e.g. Fall 2027",
        },
        {
          name: "start_date",
          label: "Start date",
          type: "date",
          required: true,
        },
        { name: "end_date", label: "End date", type: "date", required: true },
      ]}
      defaults={{ semester_name: "", start_date: "", end_date: "" }}
      toValues={(r) => ({
        semester_name: r.semester_name,
        start_date: dateOnly(r.start_date),
        end_date: dateOnly(r.end_date),
      })}
      footerNote={(v) =>
        v.start_date && v.end_date && v.end_date > v.start_date
          ? `${semesterWeeks(v.start_date, v.end_date)} weeks`
          : null
      }
      create={(body) =>
        SemesterService.createSemester({ requestBody: body as never })
      }
      update={(r, body) =>
        SemesterService.updateSemester({
          id: r.semester_id,
          requestBody: body as never,
        })
      }
      deactivate={(r) =>
        SemesterService.deactivateSemester({ id: r.semester_id })
      }
      activate={(r) => SemesterService.activateSemester({ id: r.semester_id })}
    />
  )
}
