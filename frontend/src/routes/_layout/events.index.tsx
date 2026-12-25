import { Button, HStack, Link, Text } from "@chakra-ui/react"
import {
  Link as RouterLink,
  createFileRoute,
  useNavigate,
} from "@tanstack/react-router"
import { useState } from "react"

import { type EventPublic, EventService } from "@/client"
import usePrograms from "@/components/Academic/usePrograms"
import useEventForm, {
  EventStatusBadge,
  eventTypeLabel,
} from "@/components/Events/eventForm"
import { money } from "@/components/Orders/status"
import FilterSelect from "@/components/Resource/FilterSelect"
import ResourcePage from "@/components/Resource/ResourcePage"
import usePermissions from "@/hooks/usePermissions"

export const Route = createFileRoute("/_layout/events/")({
  component: Events,
})

function Events() {
  const { can } = usePermissions()
  const navigate = useNavigate()
  const { programs } = usePrograms()
  const form = useEventForm()
  const [when, setWhen] = useState<"upcoming" | "past">("upcoming")
  const [programId, setProgramId] = useState("")
  const showCost =
    can("orders:view_program") ||
    can("orders:approve_purchasing") ||
    can("prices:write")

  return (
    <ResourcePage<EventPublic>
      title="Events"
      description="Open House, graduation, catering and other events outside the course weeks. An event's menu is ordered with its program's weekly order."
      queryKey="events"
      noun="Event"
      filters={{ when, programId }}
      fetchPage={(p) =>
        EventService.readEvents({
          skip: p.skip,
          limit: p.limit,
          search: p.search,
          upcoming: when === "upcoming",
          programId: programId || undefined,
        })
      }
      rowId={(r) => r.id}
      isActive={(r) => r.status !== "cancelled"}
      showActive={false}
      canWrite={can("events:manage") && form.canCreate}
      lockedLabel="Read only"
      locked={(r) =>
        r.can_manage ? null : "Only Directors of this program can change it"
      }
      rowActions={(r) => (
        <Button size="xs" variant="outline" asChild>
          <RouterLink to="/events/$eventId" params={{ eventId: r.id }}>
            Open
          </RouterLink>
        </Button>
      )}
      toolbar={
        <HStack gap={3}>
          <HStack gap={1}>
            {(["upcoming", "past"] as const).map((w) => (
              <Button
                key={w}
                size="sm"
                variant={when === w ? "solid" : "outline"}
                onClick={() => setWhen(w)}
              >
                {w === "upcoming" ? "Upcoming" : "Past"}
              </Button>
            ))}
          </HStack>
          <FilterSelect
            label="Program"
            value={programId}
            onChange={setProgramId}
            allLabel="All programs"
            options={programs.map((p) => ({ value: p.id, label: p.name }))}
          />
        </HStack>
      }
      columns={[
        { header: "Date", render: (r) => r.event_date },
        {
          header: "Event",
          render: (r) => (
            <>
              <Link asChild color="brand.fg" fontWeight="medium">
                <RouterLink to="/events/$eventId" params={{ eventId: r.id }}>
                  {r.name}
                </RouterLink>
              </Link>
              <Text fontSize="xs" color="fg.muted">
                {eventTypeLabel(r.event_type ?? "other")}
              </Text>
            </>
          ),
        },
        { header: "Program", render: (r) => r.program_name },
        { header: "Location", render: (r) => r.location_name },
        { header: "Portions", render: (r) => r.portions },
        {
          header: "Order week",
          render: (r) => `${r.semester_name}, week ${r.week_no}`,
        },
        {
          header: "Status",
          render: (r) => <EventStatusBadge status={r.status} />,
        },
        ...(showCost
          ? [{ header: "Cost", render: (r: EventPublic) => money(r.cost) }]
          : []),
      ]}
      fields={form.fields}
      defaults={form.defaults}
      toValues={form.toValues}
      create={async (body) => {
        const ev = await EventService.createEvent({
          requestBody: body as never,
        })
        navigate({ to: "/events/$eventId", params: { eventId: ev.id } })
        return ev
      }}
      update={(r, body) =>
        EventService.updateEvent({ id: r.id, requestBody: body as never })
      }
    />
  )
}
