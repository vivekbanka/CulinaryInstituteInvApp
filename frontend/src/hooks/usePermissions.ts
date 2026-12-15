import { useQuery } from "@tanstack/react-query"

import { UsersService } from "@/client"
import { isLoggedIn } from "./useAuth"

/** Current user's permissions ("type:value"). Superusers get "*".
 *  Only for showing or hiding UI: the server checks every request. */
export default function usePermissions() {
  const { data = [], isLoading } = useQuery({
    queryKey: ["myPermissions"],
    queryFn: () => UsersService.readMyPermissions(),
    enabled: isLoggedIn(),
    staleTime: 5 * 60 * 1000,
  })
  const can = (permission: string) =>
    data.includes("*") || data.includes(permission)
  return { permissions: data, can, isLoading }
}
