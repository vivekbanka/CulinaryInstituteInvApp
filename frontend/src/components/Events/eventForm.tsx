import { Badge } from "@chakra-ui/react"
import { useQuery } from "@tanstack/react-query"

import {
  type EventPublic,
  type EventStatus,
  type EventType,
  LocationService,
} from "@/client"
import usePrograms from "@/components/Academic/usePrograms"
import type {
  FieldDef,
  FormValues,
} from "@/components/Resource/ResourceFormDialog"
import { trimDecimal } from "@/components/Resource/format"

export const EVENT_TYPES: { value: EventType; label: string }[] = [
  { value: "open_house", label: "Open House" },
  { value: "graduation", label: "Graduation" },
  { value: "catering", label: "Catering" },
  { value: "competition", label: "Competition" },
  { value: "demo", label: "Demo" },
  { value: "other", label: "Other" },
]

export const eventTypeLabel = (t: string) =>
  EVENT_TYPES.find((x) => x.value === t)?.label ?? t

const STATUS: Record<EventStatus, { label: string; palette: string }> = {
  planned: { label: "Planned", palette: "gray" },
  requested: { label: "Requested", palette: "gold" },
  done: { label: "Done", palette: "sage" },
  cancelled: { label: "Cancelled", palette: "red" },
}

export function EventStatusBadge({ status }: { status: EventStatus | string }) {
  const s = STATUS[status as EventStatus] ?? { label: status, palette: "gray" }
  return <Badge colorPalette={s.palette}>{s.label}</Badge>
}

/** Fields of the create / edit dialog, limited to programs the user manages. */
export default function useEventForm() {
  const { manageable } = usePrograms()
  const { data: locations } = useQuery({
    queryKey: ["locations", "all"],
    queryFn: () => LocationService.readLocations({ limit: 500 }),
  })
  const fields: FieldDef[] = [
    { name: "name", label: "Name", required: true },
    {
      name: "event_type",
      label: "Type",
      type: "select",
      required: true,
      options: EVENT_TYPES,
    },
    {
      name: "program_id",
      label: "Program",
      type: "select",
      required: true,
      options: manageable.map((p) => ({ value: p.id, label: p.name })),
      help: "The event is ordered with this program's weekly order",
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
      help: "Where it's prepared; stock is used from here",
    },
    { name: "event_date", label: "Event date", type: "date", required: true },
    {
      name: "need_by_date",
      label: "Need by",
      type: "date",
      help: "Default: the event date. The order week is the semester week of this date; set it a week earlier if the delivery must come before the event week.",
    },
    {
      name: "portions",
      label: "Portions",
      type: "number",
      required: true,
      min: 0,
      step: "1",
      help: "Recipes are calculated per portion",
    },
    {
      name: "budget",
      label: "Budget ($)",
      type: "number",
      min: 0,
      step: "0.01",
    },
    { name: "contact", label: "Contact / client" },
    { name: "note", label: "Note", type: "textarea" },
  ]
  const defaults: FormValues = {
    name: "",
    event_type: "other",
    program_id: manageable.length === 1 ? manageable[0].id : "",
    location_id: "",
    event_date: "",
    need_by_date: "",
    portions: "0",
    budget: "",
    contact: "",
    note: "",
  }
  const toValues = (e: EventPublic): FormValues => ({
    name: e.name,
    event_type: e.event_type ?? "other",
    program_id: e.program_id,
    location_id: e.location_id,
    event_date: e.event_date,
    // Empty when it's the default (the event date), so it follows date changes.
    need_by_date: e.need_by_date === e.event_date ? "" : e.need_by_date,
    portions: String(e.portions ?? 0),
    budget: trimDecimal(e.budget),
    contact: e.contact ?? "",
    note: e.note ?? "",
  })
  return { fields, defaults, toValues, canCreate: manageable.length > 0 }
}
