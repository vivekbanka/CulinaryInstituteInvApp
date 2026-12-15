import { Button, Text } from "@chakra-ui/react"
import { type ReactNode, useCallback, useRef, useState } from "react"

import {
  DialogBody,
  DialogCloseTrigger,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogRoot,
  DialogTitle,
} from "@/components/ui/dialog"

type Options = {
  title: string
  body: ReactNode
  confirmLabel?: string
  danger?: boolean
}

/** `const [dialog, confirm] = useConfirm()`; render `dialog`, then `if (await confirm({...}))`. */
export function useConfirm(): [ReactNode, (opts: Options) => Promise<boolean>] {
  const [opts, setOpts] = useState<Options | null>(null)
  const resolver = useRef<(value: boolean) => void>()

  const confirm = useCallback((o: Options) => {
    setOpts(o)
    return new Promise<boolean>((resolve) => {
      resolver.current = resolve
    })
  }, [])

  const close = (value: boolean) => {
    resolver.current?.(value)
    setOpts(null)
  }

  const dialog = (
    <DialogRoot
      open={!!opts}
      onOpenChange={({ open }) => !open && close(false)}
      placement="center"
      size={{ base: "xs", md: "md" }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{opts?.title}</DialogTitle>
        </DialogHeader>
        <DialogBody>
          {typeof opts?.body === "string" ? (
            <Text>{opts.body}</Text>
          ) : (
            opts?.body
          )}
        </DialogBody>
        <DialogFooter gap={2}>
          <Button
            variant="subtle"
            colorPalette="gray"
            onClick={() => close(false)}
          >
            Cancel
          </Button>
          <Button
            colorPalette={opts?.danger ? "red" : "brand"}
            onClick={() => close(true)}
          >
            {opts?.confirmLabel ?? "Confirm"}
          </Button>
        </DialogFooter>
        <DialogCloseTrigger />
      </DialogContent>
    </DialogRoot>
  )
  return [dialog, confirm]
}
