import { createSystem, defaultConfig, defineConfig } from "@chakra-ui/react"
import { buttonRecipe } from "./theme/button.recipe"

/**
 * CIL brand theme. Single source of truth for colors and fonts.
 * Use semantic tokens in components (bg, bg.panel, fg, fg.muted, border,
 * colorPalette="brand" | "gold" | "sage"). Never hardcode hex values.
 * Docs: docs/brain/theme.md
 */
const config = defineConfig({
  globalCss: {
    html: { fontSize: "16px" },
    body: {
      fontSize: "0.875rem",
      margin: 0,
      padding: 0,
      bg: "bg",
      color: "fg",
      fontFamily: "body",
      lineHeight: "1.6",
    },
    "h1, h2, h3, .editorial-title": {
      fontFamily: "heading",
      letterSpacing: "-0.02em",
    },
    ".main-link": { color: "brand.fg", fontWeight: "bold" },
  },
  theme: {
    tokens: {
      fonts: {
        heading: { value: "'Playfair Display Variable', Georgia, serif" },
        body: {
          value:
            "'Plus Jakarta Sans Variable', -apple-system, BlinkMacSystemFont, sans-serif",
        },
      },
      radii: {
        sm: { value: "6px" },
        md: { value: "12px" },
        lg: { value: "20px" },
      },
      shadows: {
        card: { value: "0 8px 24px rgba(22, 25, 30, 0.06)" },
        hover: { value: "0 14px 32px rgba(22, 25, 30, 0.12)" },
      },
      colors: {
        // Bordeaux Crimson: primary actions, active states
        brand: {
          50: { value: "#F4EBEB" },
          100: { value: "#E3C8CA" },
          200: { value: "#D1A6A9" },
          300: { value: "#C08488" },
          400: { value: "#AE6266" },
          500: { value: "#9D4045" },
          600: { value: "#8B1E24" },
          700: { value: "#6E151A" },
          800: { value: "#5E171A" },
          900: { value: "#481316" },
          950: { value: "#310F11" },
        },
        // Gilded Brass: badges, accents, highlights (never as text on light bg)
        gold: {
          50: { value: "#F9F4EB" },
          100: { value: "#EEE2CB" },
          200: { value: "#E4D1AA" },
          300: { value: "#DABF89" },
          400: { value: "#CFAD69" },
          500: { value: "#C59B48" },
          600: { value: "#A9843E" },
          700: { value: "#8D6E35" },
          800: { value: "#71572B" },
          900: { value: "#554021" },
          950: { value: "#392A18" },
        },
        // Herb Sage: success, active/positive status
        sage: {
          50: { value: "#ECF0EE" },
          100: { value: "#CCD7D2" },
          200: { value: "#ADBEB5" },
          300: { value: "#8DA599" },
          400: { value: "#6D8C7D" },
          500: { value: "#4E7360" },
          600: { value: "#2E5A44" },
          700: { value: "#294B39" },
          800: { value: "#243C2F" },
          900: { value: "#1E2E24" },
          950: { value: "#191F19" },
        },
        cil: {
          canvas: { value: "#FAF8F5" },
          card: { value: "#FFFFFF" },
          tint: { value: "#F2EDE4" },
          dark: { value: "#16191E" },
          darkPanel: { value: "#1F2329" },
          text: { value: "#1C1F24" },
          muted: { value: "#575D68" },
          inverse: { value: "#FAF8F5" },
          stone: { value: "#E6E1D8" },
        },
        // Backward-compat alias for the old template token
        ui: { main: { value: "{colors.brand.600}" } },
      },
    },
    semanticTokens: {
      colors: {
        bg: {
          DEFAULT: {
            value: { _light: "{colors.cil.canvas}", _dark: "{colors.cil.dark}" },
          },
          panel: {
            value: {
              base: "{colors.cil.card}",
              _dark: "{colors.cil.darkPanel}",
            },
          },
          subtle: { value: { _light: "{colors.cil.tint}", _dark: "#1A1D22" } },
          muted: { value: { _light: "{colors.cil.tint}", _dark: "#262A31" } },
        },
        fg: {
          DEFAULT: {
            value: { _light: "{colors.cil.text}", _dark: "{colors.cil.inverse}" },
          },
          muted: { value: { _light: "{colors.cil.muted}", _dark: "#A3A9B3" } },
        },
        border: {
          DEFAULT: { value: { _light: "{colors.cil.stone}", _dark: "#2E333B" } },
        },
        brand: {
          solid: {
            value: { _light: "{colors.brand.600}", _dark: "{colors.brand.500}" },
          },
          contrast: { value: "#FFFFFF" },
          fg: {
            value: { _light: "{colors.brand.600}", _dark: "{colors.brand.300}" },
          },
          muted: {
            value: { _light: "{colors.brand.100}", _dark: "{colors.brand.900}" },
          },
          subtle: {
            value: { _light: "{colors.brand.50}", _dark: "{colors.brand.950}" },
          },
          emphasized: {
            value: { _light: "{colors.brand.200}", _dark: "{colors.brand.800}" },
          },
          focusRing: {
            value: { _light: "{colors.brand.600}", _dark: "{colors.brand.400}" },
          },
        },
        gold: {
          solid: { value: "{colors.gold.500}" },
          contrast: { value: "{colors.cil.text}" },
          fg: {
            value: { _light: "{colors.gold.800}", _dark: "{colors.gold.300}" },
          },
          muted: {
            value: { _light: "{colors.gold.100}", _dark: "{colors.gold.900}" },
          },
          subtle: {
            value: { _light: "{colors.gold.50}", _dark: "{colors.gold.950}" },
          },
          emphasized: {
            value: { _light: "{colors.gold.200}", _dark: "{colors.gold.800}" },
          },
          focusRing: { value: "{colors.gold.500}" },
        },
        sage: {
          solid: { value: "{colors.sage.600}" },
          contrast: { value: "#FFFFFF" },
          fg: {
            value: { _light: "{colors.sage.600}", _dark: "{colors.sage.300}" },
          },
          muted: {
            value: { _light: "{colors.sage.100}", _dark: "{colors.sage.900}" },
          },
          subtle: {
            value: { _light: "{colors.sage.50}", _dark: "{colors.sage.950}" },
          },
          emphasized: {
            value: { _light: "{colors.sage.200}", _dark: "{colors.sage.800}" },
          },
          focusRing: { value: "{colors.sage.600}" },
        },
      },
    },
    recipes: {
      button: buttonRecipe,
    },
  },
})

export const system = createSystem(defaultConfig, config)
