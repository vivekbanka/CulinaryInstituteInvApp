import { NativeSelect } from "@chakra-ui/react"

/** Toolbar dropdown for list filters. `allLabel` adds an empty "all" option. */
export default function FilterSelect({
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
    <NativeSelect.Root w="200px" flexShrink={0}>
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
