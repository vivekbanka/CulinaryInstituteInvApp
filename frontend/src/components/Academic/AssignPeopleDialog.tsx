import {
  Badge,
  Button,
  HStack,
  NativeSelect,
  Text,
  VStack,
} from "@chakra-ui/react"
import { useQuery } from "@tanstack/react-query"
import { useState } from "react"

import type { PersonRef } from "@/client"
import { apiErrorMessage } from "@/components/Resource/apiError"
import {
  DialogBody,
  DialogCloseTrigger,
  DialogContent,
  DialogHeader,
  DialogRoot,
  DialogTitle,
} from "@/components/ui/dialog"
import useCustomToast from "@/hooks/useCustomToast"

export const personLabel = (p: PersonRef) =>
  p.full_name ? `${p.full_name} (${p.email})` : p.email

type Props = {
  open: boolean
  onClose: () => void
  title: string
  description?: string
  /** "Director", "Faculty": used in labels and the empty-picker hint. */
  roleName: string
  assigned: PersonRef[]
  canWrite: boolean
  optionsKey: string
  loadOptions: () => Promise<PersonRef[]>
  assign: (userId: string) => Promise<unknown>
  remove: (userId: string) => Promise<unknown>
  /** Called after a successful change, to refresh lists. */
  onChanged: () => void
}

/** List the people assigned to something (program directors, offering faculty) and add or remove them. */
export default function AssignPeopleDialog(p: Props) {
  const [selected, setSelected] = useState("")
  const [busy, setBusy] = useState(false)
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const { data: options = [] } = useQuery({
    queryKey: [p.optionsKey],
    queryFn: p.loadOptions,
    enabled: p.open && p.canWrite,
  })
  const assignedIds = new Set(p.assigned.map((a) => a.user_id))
  const available = options.filter((o) => !assignedIds.has(o.user_id))

  const run = async (action: () => Promise<unknown>, done: string) => {
    setBusy(true)
    try {
      await action()
      showSuccessToast(done)
      setSelected("")
      p.onChanged()
    } catch (err) {
      showErrorToast(apiErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <DialogRoot
      open={p.open}
      onOpenChange={({ open }) => !open && p.onClose()}
      placement="center"
      size={{ base: "xs", md: "md" }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{p.title}</DialogTitle>
        </DialogHeader>
        <DialogBody pb={6}>
          {p.description && (
            <Text color="fg.muted" mb={4}>
              {p.description}
            </Text>
          )}
          <VStack align="stretch" gap={2}>
            {p.assigned.length === 0 && (
              <Text color="fg.muted">
                No {p.roleName.toLowerCase()} assigned yet.
              </Text>
            )}
            {p.assigned.map((person) => (
              <HStack
                key={person.user_id}
                justify="space-between"
                borderWidth="1px"
                borderColor="border"
                borderRadius="sm"
                px={3}
                py={2}
              >
                <Text>{personLabel(person)}</Text>
                {p.canWrite && (
                  <Button
                    size="xs"
                    variant="ghost"
                    colorPalette="red"
                    disabled={busy}
                    onClick={() =>
                      run(
                        () => p.remove(person.user_id),
                        `${p.roleName} removed.`,
                      )
                    }
                  >
                    Remove
                  </Button>
                )}
              </HStack>
            ))}
          </VStack>
          {p.canWrite && (
            <HStack mt={5} align="end">
              <NativeSelect.Root flex="1">
                <NativeSelect.Field
                  value={selected}
                  onChange={(e) => setSelected(e.target.value)}
                  aria-label={`Add ${p.roleName.toLowerCase()}`}
                >
                  <option value="">
                    {available.length
                      ? `Add ${p.roleName.toLowerCase()}…`
                      : `No other users with the ${p.roleName} role`}
                  </option>
                  {available.map((o) => (
                    <option key={o.user_id} value={o.user_id}>
                      {personLabel(o)}
                    </option>
                  ))}
                </NativeSelect.Field>
                <NativeSelect.Indicator />
              </NativeSelect.Root>
              <Button
                disabled={!selected || busy}
                loading={busy}
                onClick={() =>
                  run(() => p.assign(selected), `${p.roleName} assigned.`)
                }
              >
                Assign
              </Button>
            </HStack>
          )}
          {p.canWrite && (
            <Text fontSize="sm" color="fg.muted" mt={2}>
              Only users holding the <Badge size="sm">{p.roleName}</Badge> role
              are listed. Give the role on the User Roles page.
            </Text>
          )}
        </DialogBody>
        <DialogCloseTrigger />
      </DialogContent>
    </DialogRoot>
  )
}
