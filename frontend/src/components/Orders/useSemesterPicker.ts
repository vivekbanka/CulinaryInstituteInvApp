import { useQuery } from "@tanstack/react-query"
import { useEffect, useState } from "react"

import { SemesterService } from "@/client"
import { semesterWeeks } from "@/components/Resource/format"

/** Semester filter that defaults to the semester running today, else the latest. */
export default function useSemesterPicker() {
  const [semesterId, setSemesterId] = useState("")
  const { data } = useQuery({
    queryKey: ["semesters", "all"],
    queryFn: () => SemesterService.readSemesters({ limit: 500 }),
  })
  const semesters = data?.data ?? []
  useEffect(() => {
    if (semesterId || !semesters.length) return
    const today = new Date().toISOString().slice(0, 10)
    const current = semesters.find(
      (s) =>
        s.start_date.slice(0, 10) <= today && s.end_date.slice(0, 10) >= today,
    )
    setSemesterId((current ?? semesters[0]).semester_id)
  }, [semesters, semesterId])
  const semester = semesters.find((s) => s.semester_id === semesterId)
  return {
    semesters,
    semesterId,
    setSemesterId,
    semester,
    weeks: semester ? semesterWeeks(semester.start_date, semester.end_date) : 0,
  }
}
