import { NativeSelect } from "@chakra-ui/react"
import { useQuery } from "@tanstack/react-query"

import { LocationService } from "@/client"

export default function LocationSelect({
  value,
  onChange,
  allowAll,
}: { value: string; onChange: (v: string) => void; allowAll?: boolean }) {
  const { data } = useQuery({
    queryKey: ["locations", "all"],
    queryFn: () => LocationService.readLocations({ limit: 500 }),
  })
  return (
    <NativeSelect.Root maxW="220px" bg="bg.panel">
      <NativeSelect.Field
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        <option value="">
          {allowAll ? "All locations" : "Choose location…"}
        </option>
        {data?.data.map((l) => (
          <option key={l.location_id} value={l.location_id}>
            {l.location_name}
          </option>
        ))}
      </NativeSelect.Field>
      <NativeSelect.Indicator />
    </NativeSelect.Root>
  )
}
