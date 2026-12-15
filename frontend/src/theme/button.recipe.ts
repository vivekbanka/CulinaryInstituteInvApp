import { defineRecipe } from "@chakra-ui/react"

export const buttonRecipe = defineRecipe({
  base: {
    fontWeight: "semibold",
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    colorPalette: "brand",
    borderRadius: "sm",
    transition: "all 0.2s ease",
  },
  variants: {
    variant: {
      solid: {
        _hover: { transform: "translateY(-1px)" },
      },
      ghost: {
        bg: "transparent",
        _hover: { bg: "bg.muted" },
      },
    },
  },
})
