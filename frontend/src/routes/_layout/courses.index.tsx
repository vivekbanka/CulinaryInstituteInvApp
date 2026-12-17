import { Link, NativeSelect, Text } from "@chakra-ui/react"
import { Link as RouterLink, createFileRoute } from "@tanstack/react-router"
import { useState } from "react"

import { CourseService, type CoursesPublic } from "@/client"
import { LEVEL_OPTIONS } from "@/components/Academic/levels"
import usePrograms from "@/components/Academic/usePrograms"
import ResourcePage from "@/components/Resource/ResourcePage"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/courses/")({
  component: Courses,
})

function Courses() {
  const { can } = usePermissions()
  const { programs, manageable, programName } = usePrograms()
  const [programId, setProgramId] = useState("")
  const manageableIds = new Set(manageable.map((p) => p.id))
  const canWrite = can("academic:write") && manageable.length > 0

  return (
    <ResourcePage<CoursesPublic>
      title="Courses"
      description="Each course has a level (1–5) and belongs to one program. Open a course to plan the recipes for each week; new order requests start from that plan."
      queryKey="courses"
      noun="Course"
      defaultSort="course_name"
      filters={{ programId }}
      fetchPage={(p) =>
        CourseService.readCourses({ ...p, programId: programId || undefined })
      }
      rowId={(r) => r.course_id}
      isActive={(r) => r.is_active !== false}
      canWrite={canWrite}
      lockedLabel="Read only"
      locked={(r) =>
        can("academic:all") || (r.program_id && manageableIds.has(r.program_id))
          ? null
          : "Only Directors of this course's program can change it"
      }
      toolbar={
        <NativeSelect.Root w="200px" flexShrink={0}>
          <NativeSelect.Field
            value={programId}
            onChange={(e) => setProgramId(e.target.value)}
            aria-label="Filter by program"
            bg="bg.panel"
          >
            <option value="">All programs</option>
            {programs.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </NativeSelect.Field>
          <NativeSelect.Indicator />
        </NativeSelect.Root>
      }
      columns={[
        {
          header: "Name",
          render: (r) => (
            <Link asChild color="brand.fg" fontWeight="medium">
              <RouterLink
                to="/courses/$courseId"
                params={{ courseId: r.course_id }}
              >
                {r.course_name}
              </RouterLink>
            </Link>
          ),
          sortKey: "course_name",
        },
        {
          header: "Program",
          render: (r) =>
            programName(r.program_id) ?? <Text color="fg.muted">–</Text>,
          sortKey: "program_id",
        },
        {
          header: "Level",
          render: (r) => (r.level ? `Level ${r.level}` : "–"),
          sortKey: "level",
        },
        {
          header: "Description",
          render: (r) => (
            <Text color="fg.muted" lineClamp={1}>
              {r.course_description}
            </Text>
          ),
        },
      ]}
      fields={[
        { name: "course_name", label: "Name", required: true },
        {
          name: "program_id",
          label: "Program",
          type: "select",
          required: true,
          options: manageable.map((p) => ({ value: p.id, label: p.name })),
        },
        {
          name: "level",
          label: "Level",
          type: "select",
          required: true,
          options: LEVEL_OPTIONS,
        },
        { name: "course_description", label: "Description", type: "textarea" },
      ]}
      defaults={{
        course_name: "",
        program_id: programId,
        level: "",
        course_description: "",
      }}
      toValues={(r) => ({
        course_name: r.course_name,
        program_id: r.program_id ?? "",
        level: r.level ? String(r.level) : "",
        course_description: r.course_description ?? "",
      })}
      create={(body) =>
        CourseService.createCourse({ requestBody: body as never })
      }
      update={(r, body) =>
        CourseService.updateCourse({
          id: r.course_id,
          requestBody: body as never,
        })
      }
      deactivate={(r) => CourseService.deactivateCourse({ id: r.course_id })}
      activate={(r) => CourseService.activateCourse({ id: r.course_id })}
    />
  )
}
