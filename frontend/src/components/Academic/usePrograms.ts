import { useQuery } from "@tanstack/react-query"

import { ProgramService } from "@/client"
import useAuth from "@/hooks/useAuth"
import usePermissions from "@/hooks/usePermissions"

/** Active programs, plus the ones the current user may manage
 *  (all with `academic:all`, otherwise the ones they direct). */
export default function usePrograms() {
  const { user } = useAuth()
  const { can } = usePermissions()
  const { data } = useQuery({
    queryKey: ["programs", "all"],
    queryFn: () => ProgramService.readPrograms({ limit: 500 }),
  })
  const programs = data?.data ?? []
  const manageable = can("academic:all")
    ? programs
    : programs.filter((p) => p.directors?.some((d) => d.user_id === user?.id))
  const name = new Map(programs.map((p) => [p.id, p.name]))
  return {
    programs,
    manageable,
    programName: (id?: string | null) => (id ? name.get(id) : undefined),
  }
}
