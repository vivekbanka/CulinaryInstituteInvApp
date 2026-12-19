import { Box, Flex, Icon, Text } from "@chakra-ui/react"
import { useQueryClient } from "@tanstack/react-query"
import { Link as RouterLink, useRouterState } from "@tanstack/react-router"
import { BiCategoryAlt } from "react-icons/bi"
import { FaCriticalRole, FaUsersCog } from "react-icons/fa"
import { FaLocationDot, FaUsersViewfinder } from "react-icons/fa6"
import {
  FiBarChart2,
  FiBook,
  FiBookOpen,
  FiBox,
  FiCalendar,
  FiCheckCircle,
  FiCheckSquare,
  FiChevronDown,
  FiChevronRight,
  FiClipboard,
  FiClock,
  FiCoffee,
  FiEdit3,
  FiFileText,
  FiGift,
  FiGrid,
  FiHome,
  FiLayers,
  FiPackage,
  FiRepeat,
  FiSettings,
  FiShoppingCart,
  FiTag,
  FiTruck,
  FiUsers,
} from "react-icons/fi"
import type { IconType } from "react-icons/lib"
import { PiChefHat } from "react-icons/pi"
import { TbRulerMeasure } from "react-icons/tb"

import type { UserPublic } from "@/client"
import useLocalStorage from "@/hooks/useLocalStorage"
import usePermissions from "@/hooks/usePermissions"

interface Item {
  icon: IconType
  title: string
  path: string
}

interface Group {
  key: string
  title: string
  items: Item[]
}

interface SidebarItemsProps {
  onClose?: () => void
  /** Icon-only rail: group headers hidden, every item shown. */
  collapsed?: boolean
}

function useNavGroups(): Group[] {
  const queryClient = useQueryClient()
  const currentUser = queryClient.getQueryData<UserPublic>(["currentUser"])
  const { can } = usePermissions()

  // Shown by permission; the server enforces the same rules.
  const menu: Item[] = [
    { icon: FiHome, title: "Dashboard", path: "/" },
    { icon: FiSettings, title: "User Settings", path: "/settings" },
    ...(currentUser?.is_superuser
      ? [
          { icon: FaLocationDot, title: "Location", path: "/location" },
          { icon: FaUsersCog, title: "Roles", path: "/roles" },
          {
            icon: FaUsersViewfinder,
            title: "Roles Claims",
            path: "/rolesclaims",
          },
          { icon: FaCriticalRole, title: "User Roles", path: "/userrole" },
          { icon: FiUsers, title: "Admin", path: "/admin" },
        ]
      : []),
  ]
  // Everyone can read these; Faculty see only offerings they teach.
  const academic: Item[] = [
    { icon: FiLayers, title: "Programs", path: "/programs" },
    { icon: FiCalendar, title: "Semesters", path: "/semesters" },
    { icon: FiBook, title: "Courses", path: "/courses" },
    { icon: FiBookOpen, title: "Offerings", path: "/offerings" },
    ...(can("recipes:read")
      ? [{ icon: PiChefHat, title: "Recipes", path: "/recipes" }]
      : []),
  ]
  const ordering: Item[] = [
    ...(can("orders:request_own") ||
    can("orders:request_program") ||
    can("orders:view_program")
      ? [{ icon: FiEdit3, title: "My Courses", path: "/my-courses" }]
      : []),
    ...(can("orders:view_program")
      ? [{ icon: FiCheckSquare, title: "Order Board", path: "/order-board" }]
      : []),
    ...(can("orders:request_own") ||
    can("orders:request_program") ||
    can("orders:view_program") ||
    can("orders:approve_purchasing")
      ? [{ icon: FiGift, title: "Events", path: "/events" }]
      : []),
    ...(can("orders:view_program") ||
    can("orders:approve_purchasing") ||
    can("stock:receive")
      ? [{ icon: FiShoppingCart, title: "Orders", path: "/orders" }]
      : []),
    ...(can("orders:view_program") ||
    can("orders:approve_purchasing") ||
    can("prices:write")
      ? [{ icon: FiBarChart2, title: "Reports", path: "/reports" }]
      : []),
    ...(can("orders:approve_purchasing") || can("stock:receive")
      ? [
          {
            icon: FiFileText,
            title: "Purchase Orders",
            path: "/purchase-orders",
          },
        ]
      : []),
  ]
  const inventory: Item[] = [
    { icon: FiBox, title: "Inventory Items", path: "/inventory" },
    { icon: FiLayers, title: "Stock", path: "/stock" },
    { icon: FiClock, title: "Stock History", path: "/stock-history" },
    ...(can("stock:audit") || can("stock:audit_approve")
      ? [{ icon: FiCheckCircle, title: "Stock Audits", path: "/stock-audits" }]
      : []),
    // Spot counts post without review: approvers only.
    ...(can("stock:audit_approve")
      ? [{ icon: FiClipboard, title: "Stock Count", path: "/stock-count" }]
      : []),
    ...(can("stock:count")
      ? [{ icon: FiCoffee, title: "Consumption", path: "/consumption" }]
      : []),
    { icon: FiRepeat, title: "Stock Transfers", path: "/stock-transfers" },
    { icon: FiTruck, title: "Suppliers", path: "/suppliers" },
    // Category writes are still superuser-only on the server.
    ...(currentUser?.is_superuser
      ? [
          { icon: BiCategoryAlt, title: "Item Categories", path: "/category" },
          {
            icon: FiGrid,
            title: "Item Subcategories",
            path: "/subcategory",
          },
        ]
      : []),
  ]
  const masterData: Item[] = can("master_data:write")
    ? [
        { icon: TbRulerMeasure, title: "Units", path: "/units" },
        { icon: FiPackage, title: "Pack Types", path: "/pack-types" },
        { icon: FiTag, title: "Unit Aliases", path: "/unit-aliases" },
      ]
    : []

  return [
    { key: "menu", title: "Menu", items: menu },
    { key: "ordering", title: "Ordering", items: ordering },
    { key: "academic", title: "Academic", items: academic },
    { key: "inventory", title: "Inventory", items: inventory },
    { key: "master", title: "Master Data", items: masterData },
  ].filter((g) => g.items.length > 0)
}

const SidebarItems = ({ onClose, collapsed = false }: SidebarItemsProps) => {
  const groups = useNavGroups()
  const pathname = useRouterState({ select: (s) => s.location.pathname })
  // Closed groups, remembered across visits. All groups start open.
  const [closed, setClosed] = useLocalStorage<string[]>("nav.closedGroups", [])

  const toggle = (key: string) =>
    setClosed(
      closed.includes(key) ? closed.filter((k) => k !== key) : [...closed, key],
    )

  const renderItem = ({ icon, title, path }: Item) => {
    const active = path === "/" ? pathname === "/" : pathname.startsWith(path)
    return (
      <RouterLink key={path} to={path} onClick={onClose} title={title}>
        <Flex
          gap={4}
          px={collapsed ? 0 : 4}
          py={2}
          justify={collapsed ? "center" : "flex-start"}
          alignItems="center"
          fontSize="sm"
          borderRadius="sm"
          bg={active ? "bg.muted" : undefined}
          color={active ? "brand.fg" : undefined}
          fontWeight={active ? "semibold" : undefined}
          _hover={{ background: "bg.muted" }}
        >
          <Icon as={icon} alignSelf="center" />
          {!collapsed && <Text ml={2}>{title}</Text>}
        </Flex>
      </RouterLink>
    )
  }

  if (collapsed) {
    return (
      <Box>
        {groups.map((g, i) => (
          <Box
            key={g.key}
            borderTopWidth={i ? "1px" : 0}
            borderColor="border"
            pt={i ? 2 : 0}
            mt={i ? 2 : 0}
          >
            {g.items.map(renderItem)}
          </Box>
        ))}
      </Box>
    )
  }

  return (
    <Box>
      {groups.map((g, i) => {
        const open = !closed.includes(g.key)
        return (
          <Box key={g.key} mt={i ? 3 : 0}>
            <Flex
              as="button"
              w="100%"
              align="center"
              justify="space-between"
              px={4}
              py={2}
              fontSize="xs"
              fontWeight="bold"
              textTransform="uppercase"
              letterSpacing="wide"
              color="fg.muted"
              borderRadius="sm"
              _hover={{ background: "bg.muted" }}
              onClick={() => toggle(g.key)}
              aria-expanded={open}
            >
              {g.title}
              <Icon as={open ? FiChevronDown : FiChevronRight} />
            </Flex>
            {open && <Box>{g.items.map(renderItem)}</Box>}
          </Box>
        )
      })}
    </Box>
  )
}

export default SidebarItems
