import { Button, HStack, NativeSelect, Text } from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useEffect, useState } from "react"

import {
  type CourseOfferingPublic,
  CourseService,
  LocationService,
  OfferingService,
  SemesterService,
} from "@/client"
import AssignPeopleDialog, {
  personLabel,
} from "@/components/Academic/AssignPeopleDialog"
import usePrograms from "@/components/Academic/usePrograms"
import ResourcePage from "@/components/Resource/ResourcePage"
import { semesterWeeks } from "@/components/Resource/format"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/offerings")({
  component: Offerings,
})

function FilterSelect({
  label,
  value,
  onChange,
  options,
  allLabel,
}: {
  label: string
  value: string
  onChange: (v: string) => void
  options: { value: string; label: string }[]
  allLabel?: string
}) {
  return (
    <NativeSelect.Root maxW="220px">
      <NativeSelect.Field
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-label={label}
        bg="bg.panel"
      >
        {allLabel !== undefined && <option value="">{allLabel}</option>}
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </NativeSelect.Field>
      <NativeSelect.Indicator />
    </NativeSelect.Root>
  )
}

function Offerings() {
  const { can } = usePermissions()
  const queryClient = useQueryClient()
  const { programs, manageable } = usePrograms()
  const [semesterId, setSemesterId] = useState("")
  const [programId, setProgramId] = useState("")
  const [mine, setMine] = useState(false)
  const [openId, setOpenId] = useState<string | null>(null)

  const { data: semesters } = useQuery({
    queryKey: ["semesters", "all"],
    queryFn: () => SemesterService.readSemesters({ limit: 500 }),
  })
  const { data: courses } = useQuery({
    queryKey: ["courses", "all"],
    queryFn: () => CourseService.readCourses({ limit: 500 }),
  })
  const { data: locations } = useQuery({
    queryKey: ["locations", "all"],
    queryFn: () => LocationService.readLocations({ limit: 500 }),
  })
  const { data: openOffering } = useQuery({
    queryKey: ["offerings", "detail", openId],
    queryFn: () => OfferingService.readOffering({ id: openId as string }),
    enabled: !!openId,
  })

  // Default to the semester running today, else the most recent one.
  useEffect(() => {
    if (semesterId || !semesters?.data.length) return
    const today = new Date().toISOString().slice(0, 10)
    const current = semesters.data.find(
      (s) =>
        s.start_date.slice(0, 10) <= today && s.end_date.slice(0, 10) >= today,
    )
    setSemesterId((current ?? semesters.data[0]).semester_id)
  }, [semesters, semesterId])

  const manageableIds = new Set(manageable.map((p) => p.id))
  const canManage = (r: CourseOfferingPublic) =>
    can("academic:all") || (!!r.program_id && manageableIds.has(r.program_id))
  const canWrite = can("academic:write") && manageable.length > 0
  const semester = semesters?.data.find((s) => s.semester_id === semesterId)
  const weeks = semester
    ? semesterWeeks(semester.start_date, semester.end_date)
    : undefined
  const courseOptions = (courses?.data ?? [])
    .filter((c) => c.program_id && manageableIds.has(c.program_id))
    .map((c) => ({
      value: c.course_id,
      label: `${c.course_name}${c.level ? ` (L${c.level})` : ""}`,
    }))

  return (
    <>
      <ResourcePage<CourseOfferingPublic>
        title="Offerings"
        description="A course taught in a semester at a location, with its student count and weeks. Faculty see only the offerings they're assigned to."
        queryKey="offerings"
        noun="Offering"
        defaultSort="course_name"
        filters={{ semesterId, programId, mine }}
        fetchPage={(p) =>
          OfferingService.readOfferings({
            ...p,
            semesterId: semesterId || undefined,
            programId: programId || undefined,
            mine,
          })
        }
        rowId={(r) => r.id}
        isActive={(r) => r.is_active}
        canWrite={canWrite}
        lockedLabel="Read only"
        locked={(r) =>
          canManage(r) ? null : "Only Directors of this program can change it"
        }
        rowActions={(r) => (
          <Button size="xs" variant="outline" onClick={() => setOpenId(r.id)}>
            Faculty
          </Button>
        )}
        toolbar={
          <HStack gap={3} wrap="wrap">
            <FilterSelect
              label="Semester"
              value={semesterId}
              onChange={setSemesterId}
              allLabel="All semesters"
              options={(semesters?.data ?? []).map((s) => ({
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
          </HStack>
        }
        columns={[
          {
            header: "Course",
            render: (r) => <Text fontWeight="medium">{r.course_name}</Text>,
            sortKey: "course_name",
          },
          {
            header: "Level",
            render: (r) => (r.course_level ? `L${r.course_level}` : "–"),
          },
          { header: "Program", render: (r) => r.program_name ?? "–" },
          { header: "Semester", render: (r) => r.semester_name },
          { header: "Location", render: (r) => r.location_name },
          {
            header: "Students",
            render: (r) => r.student_count,
            sortKey: "student_count",
          },
          {
            header: "Weeks",
            render: (r) => `${r.start_week}–${r.end_week}`,
            sortKey: "start_week",
          },
          {
            header: "Faculty",
            render: (r) =>
              r.faculty?.length ? (
                r.faculty.map(personLabel).join(", ")
              ) : (
                <Text color="fg.muted">Unassigned</Text>
              ),
          },
        ]}
        fields={[
          {
            name: "semester_id",
            label: "Semester",
            type: "select",
            required: true,
            createOnly: true,
            options: (semesters?.data ?? []).map((s) => ({
              value: s.semester_id,
              label: s.semester_name,
            })),
          },
          {
            name: "course_id",
            label: "Course",
            type: "select",
            required: true,
            createOnly: true,
            options: courseOptions,
            help: "Courses in programs you manage",
          },
          {
            name: "location_id",
            label: "Location",
            type: "select",
            required: true,
            options: (locations?.data ?? []).map((l) => ({
              value: l.location_id,
              label: l.location_name,
            })),
          },
          {
            name: "student_count",
            label: "Students",
            type: "number",
            required: true,
            min: 0,
            step: "1",
          },
          {
            name: "start_week",
            label: "Start week",
            type: "number",
            required: true,
            min: 1,
            step: "1",
          },
          {
            name: "end_week",
            label: "End week",
            type: "number",
            required: true,
            min: 1,
            step: "1",
            help: weeks
              ? `The selected semester has ${weeks} weeks`
              : undefined,
          },
        ]}
        defaults={{
          semester_id: semesterId,
          course_id: "",
          location_id: "",
          student_count: "0",
          start_week: "1",
          end_week: weeks ? String(weeks) : "1",
        }}
        toValues={(r) => ({
          semester_id: r.semester_id,
          course_id: r.course_id,
          location_id: r.location_id,
          student_count: String(r.student_count),
          start_week: String(r.start_week),
          end_week: String(r.end_week),
        })}
        create={(body) =>
          OfferingService.createOffering({ requestBody: body as never })
        }
        update={(r, body) =>
          OfferingService.updateOffering({
            id: r.id,
            requestBody: body as never,
          })
        }
        deactivate={(r) => OfferingService.deactivateOffering({ id: r.id })}
        activate={(r) => OfferingService.activateOffering({ id: r.id })}
      />
      <AssignPeopleDialog
        open={!!openId}
        onClose={() => setOpenId(null)}
        title={`Faculty: ${openOffering?.course_name ?? ""}`}
        description={
          openOffering
            ? `${openOffering.semester_name} · ${openOffering.location_name}. Assigned faculty create the weekly order requests for this offering.`
            : undefined
        }
        roleName="Faculty"
        assigned={openOffering?.faculty ?? []}
        canWrite={
          can("academic:write") && !!openOffering && canManage(openOffering)
        }
        optionsKey="faculty-options"
        loadOptions={() => OfferingService.readFacultyOptions()}
        assign={(userId) =>
          OfferingService.assignFaculty({
            id: openId as string,
            requestBody: { user_id: userId },
          })
        }
        remove={(userId) =>
          OfferingService.removeFaculty({ id: openId as string, userId })
        }
        onChanged={() =>
          queryClient.invalidateQueries({ queryKey: ["offerings"] })
        }
      />
    </>
  )
}
