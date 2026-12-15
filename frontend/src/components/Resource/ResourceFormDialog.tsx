import {
  Button,
  Input,
  NativeSelect,
  Text,
  Textarea,
  VStack,
} from "@chakra-ui/react"
import { useEffect, useState } from "react"
import { type SubmitHandler, useForm } from "react-hook-form"

import {
  DialogBody,
  DialogCloseTrigger,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogRoot,
  DialogTitle,
} from "@/components/ui/dialog"
import { Field } from "@/components/ui/field"
import { apiErrorMessage } from "./apiError"

export type FieldDef = {
  name: string
  label: string
  type?: "text" | "number" | "select" | "textarea" | "date"
  required?: boolean
  options?: { value: string; label: string }[]
  placeholder?: string
  help?: string
  /** Shown only when creating (e.g. fields that can't change later). */
  createOnly?: boolean
  min?: number
  step?: string
}

export type FormValues = Record<string, string>

type Props = {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  description?: string
  fields: FieldDef[]
  initial: FormValues
  mode: "create" | "edit"
  submitLabel?: string
  onSubmit: (values: FormValues) => Promise<unknown>
  /** Live note under the form, e.g. computed pack contents. */
  footerNote?: (values: FormValues) => string | null
}

export default function ResourceFormDialog({
  open,
  onOpenChange,
  title,
  description,
  fields,
  initial,
  mode,
  submitLabel,
  onSubmit,
  footerNote,
}: Props) {
  const [serverError, setServerError] = useState<string | null>(null)
  const {
    register,
    handleSubmit,
    reset,
    watch,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({
    mode: "onBlur",
    defaultValues: initial,
  })

  useEffect(() => {
    if (open) {
      reset(initial)
      setServerError(null)
    }
  }, [open, initial, reset])

  const submit: SubmitHandler<FormValues> = async (values) => {
    setServerError(null)
    try {
      await onSubmit(values)
      onOpenChange(false)
    } catch (err) {
      setServerError(apiErrorMessage(err))
    }
  }

  const visible = fields.filter((f) => mode === "create" || !f.createOnly)
  const note = footerNote?.(watch())

  return (
    <DialogRoot
      open={open}
      onOpenChange={({ open }) => onOpenChange(open)}
      placement="center"
      size={{ base: "xs", md: "md" }}
    >
      <DialogContent>
        <form onSubmit={handleSubmit(submit)}>
          <DialogHeader>
            <DialogTitle>{title}</DialogTitle>
          </DialogHeader>
          <DialogBody>
            {description && (
              <Text mb={4} color="fg.muted">
                {description}
              </Text>
            )}
            <VStack gap={4}>
              {visible.map((f) => (
                <Field
                  key={f.name}
                  label={f.label}
                  required={f.required}
                  invalid={!!errors[f.name]}
                  errorText={errors[f.name]?.message as string | undefined}
                  helperText={f.help}
                >
                  {f.type === "select" ? (
                    <NativeSelect.Root>
                      <NativeSelect.Field
                        {...register(f.name, {
                          required: f.required
                            ? `${f.label} is required`
                            : false,
                        })}
                      >
                        <option value="">{f.placeholder ?? "Select…"}</option>
                        {f.options?.map((o) => (
                          <option key={o.value} value={o.value}>
                            {o.label}
                          </option>
                        ))}
                      </NativeSelect.Field>
                      <NativeSelect.Indicator />
                    </NativeSelect.Root>
                  ) : f.type === "textarea" ? (
                    <Textarea
                      {...register(f.name)}
                      placeholder={f.placeholder}
                    />
                  ) : (
                    <Input
                      type={
                        f.type === "number"
                          ? "number"
                          : f.type === "date"
                            ? "date"
                            : "text"
                      }
                      step={f.step ?? (f.type === "number" ? "any" : undefined)}
                      min={f.min}
                      placeholder={f.placeholder}
                      {...register(f.name, {
                        required: f.required ? `${f.label} is required` : false,
                      })}
                    />
                  )}
                </Field>
              ))}
            </VStack>
            {note && (
              <Text mt={4} fontSize="sm" color="fg.muted">
                {note}
              </Text>
            )}
            {serverError && (
              <Text mt={4} color="red.fg" fontSize="sm">
                {serverError}
              </Text>
            )}
          </DialogBody>
          <DialogFooter gap={2}>
            <Button
              variant="subtle"
              colorPalette="gray"
              onClick={() => onOpenChange(false)}
              disabled={isSubmitting}
            >
              Cancel
            </Button>
            <Button type="submit" loading={isSubmitting}>
              {submitLabel ?? (mode === "create" ? "Add" : "Save")}
            </Button>
          </DialogFooter>
        </form>
        <DialogCloseTrigger />
      </DialogContent>
    </DialogRoot>
  )
}

/** Turn form strings into an API body: "" → undefined (or null for edits), numbers stay strings for Decimals. */
export function toBody(
  values: FormValues,
  fields: FieldDef[],
  mode: "create" | "edit",
): Record<string, unknown> {
  const body: Record<string, unknown> = {}
  for (const f of fields) {
    if (mode === "edit" && f.createOnly) continue
    const v = values[f.name]
    if (v === undefined) continue
    if (v === "") {
      if (mode === "edit" && !f.required) body[f.name] = null
      continue
    }
    body[f.name] =
      f.type === "number" && /^\d+$/.test(v) && f.step === "1" ? Number(v) : v
  }
  return body
}
