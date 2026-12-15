# CIL brand theme

Source of truth: `frontend/src/theme.tsx` (Chakra v3 system). Button defaults: `frontend/src/theme/button.recipe.ts`.
Fonts are self-hosted via @fontsource-variable (imported in `main.tsx`): Playfair Display for headings, Plus Jakarta Sans for body.

## Rules
- Never hardcode hex or Chakra stock palettes (`teal`, `gray.600`, ...) in components. Use the tokens below.
- Semantic tokens must use the `_light` / `_dark` keys, not `base`. Chakra's defaults use `_light`, and `base` loses to it.
- Gold has poor contrast on light backgrounds (2.6:1). Use it for badges and borders only, with `gold.fg` or dark text.

## Tokens to use
| Need | Token |
|---|---|
| Page background | `bg` (#FAF8F5 parchment / dark #16191E) |
| Cards, modals, tables | `bg.panel` (#FFFFFF) |
| Header, sidebar, tinted areas | `bg.subtle` / `bg.muted` (#F2EDE4) |
| Text / secondary text | `fg` (#1C1F24) / `fg.muted` (#575D68) |
| Borders, dividers, inputs | `border` (#E6E1D8 warm stone) |
| Primary action, active, links | `colorPalette="brand"` (crimson #8B1E24, hover #6E151A); `brand.fg` for text |
| Prestige badge, highlight | `colorPalette="gold"` (#C59B48) |
| Success, active status | `colorPalette="sage"` (#2E5A44) |
| Destructive (delete) | `colorPalette="red"` (kept as stock) |
| Neutral / cancel | `colorPalette="gray"` or `variant="ghost"` |
| Headings | `fontFamily="heading"` (h1–h3 get it automatically) |
| Radius / shadow | `sm` 6px, `md` 12px, `lg` 20px / `shadow="card"`, `"hover"` |

Full 50–950 scales exist for `brand`, `gold`, `sage`. `cil.*` holds the raw palette (canvas, card, tint, dark, text, muted, stone).
