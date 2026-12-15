import { useState } from "react"

/** useState that is saved in localStorage (JSON). For UI preferences only, never secrets. */
export default function useLocalStorage<T>(key: string, initial: T) {
  const [value, setValue] = useState<T>(() => {
    try {
      const raw = localStorage.getItem(key)
      return raw === null ? initial : (JSON.parse(raw) as T)
    } catch {
      return initial
    }
  })
  const save = (next: T) => {
    setValue(next)
    try {
      localStorage.setItem(key, JSON.stringify(next))
    } catch {
      // storage full or blocked: keep the in-memory value
    }
  }
  return [value, save] as const
}
