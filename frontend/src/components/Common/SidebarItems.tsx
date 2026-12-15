import { Box, Flex, Icon, Text } from "@chakra-ui/react"
import { useQueryClient } from "@tanstack/react-query"
import { Link as RouterLink } from "@tanstack/react-router"
import { BiCategoryAlt } from "react-icons/bi"
import { FaUsersCog } from "react-icons/fa"
import { FaCriticalRole } from "react-icons/fa"
import { FaLocationDot, FaUsersViewfinder } from "react-icons/fa6"
import { FiBriefcase, FiHome, FiSettings, FiUsers } from "react-icons/fi"
import type { IconType } from "react-icons/lib"

import type { UserPublic } from "@/client"
import usePermissions from "@/hooks/usePermissions"
import {
  FiBook,
  FiBookOpen,
  FiBox,
  FiCalendar,
  FiClipboard,
  FiClock,
  FiLayers,
  FiPackage,
  FiTag,
  FiTruck,
} from "react-icons/fi"
import { TbRulerMeasure } from "react-icons/tb"

const items = [
  { icon: FiHome, title: "Dashboard", path: "/" },
  { icon: FiSettings, title: "User Settings", path: "/settings" },
]

interface SidebarItemsProps {
  onClose?: () => void
}

interface Item {
  icon: IconType
  title: string
  path: string
}

const SidebarItems = ({ onClose }: SidebarItemsProps) => {
  const queryClient = useQueryClient()
  const currentUser = queryClient.getQueryData<UserPublic>(["currentUser"])
  const { can } = usePermissions()

  // Shown by permission; the server enforces the same rules.
  const inventory: Item[] = [
    { icon: FiBox, title: "Inventory Items", path: "/inventory" },
    { icon: FiLayers, title: "Stock", path: "/stock" },
    { icon: FiClock, title: "Stock History", path: "/stock-history" },
    ...(can("stock:count")
      ? [{ icon: FiClipboard, title: "Stock Count", path: "/stock-count" }]
      : []),
    { icon: FiTruck, title: "Suppliers", path: "/suppliers" },
  ]
  // Everyone can read these; Faculty see only offerings they teach.
  const academic: Item[] = [
    { icon: FiLayers, title: "Programs", path: "/programs" },
    { icon: FiCalendar, title: "Semesters", path: "/semesters" },
    { icon: FiBook, title: "Courses", path: "/courses" },
    { icon: FiBookOpen, title: "Offerings", path: "/offerings" },
  ]
  const masterData: Item[] = can("master_data:write")
    ? [
        { icon: TbRulerMeasure, title: "Units", path: "/units" },
        { icon: FiPackage, title: "Pack Types", path: "/pack-types" },
        { icon: FiTag, title: "Unit Aliases", path: "/unit-aliases" },
      ]
    : []

  const finalItems: Item[] = currentUser?.is_superuser
    ? [
        ...items,
        { icon: FiBriefcase, title: "Items", path: "/items" },
        { icon: BiCategoryAlt, title: "Category", path: "/category" },
        // {icon:MdOutlineCategory, title:"Sub Category", path:"/subcategory"},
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
    : items

  const renderItems = (list: Item[]) =>
    list.map(({ icon, title, path }) => (
      <RouterLink key={title} to={path} onClick={onClose}>
        <Flex
          gap={4}
          px={4}
          py={2}
          _hover={{
            background: "bg.muted",
          }}
          alignItems="center"
          fontSize="sm"
        >
          <Icon as={icon} alignSelf="center" />
          <Text ml={2}>{title}</Text>
        </Flex>
      </RouterLink>
    ))

  return (
    <>
      <Text fontSize="xs" px={4} py={2} fontWeight="bold">
        Menu
      </Text>
      <Box>{renderItems(finalItems)}</Box>
      <Text fontSize="xs" px={4} pt={4} pb={2} fontWeight="bold">
        Academic
      </Text>
      <Box>{renderItems(academic)}</Box>
      <Text fontSize="xs" px={4} pt={4} pb={2} fontWeight="bold">
        Inventory
      </Text>
      <Box>{renderItems(inventory)}</Box>
      {masterData.length > 0 && (
        <>
          <Text fontSize="xs" px={4} pt={4} pb={2} fontWeight="bold">
            Master Data
          </Text>
          <Box>{renderItems(masterData)}</Box>
        </>
      )}
    </>
  )
}

export default SidebarItems
