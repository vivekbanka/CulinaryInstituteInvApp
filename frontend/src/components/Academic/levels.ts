export const LEVELS = [1, 2, 3, 4, 5] as const

export const LEVEL_OPTIONS = LEVELS.map((l) => ({
  value: String(l),
  label: `Level ${l}`,
}))
