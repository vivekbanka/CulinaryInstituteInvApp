import { Box, Flex, IconButton, Text } from "@chakra-ui/react"
import { useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { FaBars } from "react-icons/fa"
import { FiChevronsLeft, FiChevronsRight, FiLogOut } from "react-icons/fi"

import type { UserPublic } from "@/client"
import useAuth from "@/hooks/useAuth"
import useLocalStorage from "@/hooks/useLocalStorage"
import {
  DrawerBackdrop,
  DrawerBody,
  DrawerCloseTrigger,
  DrawerContent,
  DrawerRoot,
  DrawerTrigger,
} from "../ui/drawer"
import SidebarItems from "./SidebarItems"

const Sidebar = () => {
  const queryClient = useQueryClient()
  const currentUser = queryClient.getQueryData<UserPublic>(["currentUser"])
  const { logout } = useAuth()
  const [open, setOpen] = useState(false)
  const [collapsed, setCollapsed] = useLocalStorage("nav.collapsed", false)

  const handleLogout = async () => {
    logout()
  }

  return (
    <>
      {/* Mobile */}
      <DrawerRoot
        placement="start"
        open={open}
        onOpenChange={(e) => setOpen(e.open)}
      >
        <DrawerBackdrop />
        <DrawerTrigger asChild>
          <IconButton
            variant="ghost"
            color="inherit"
            display={{ base: "flex", md: "none" }}
            aria-label="Open Menu"
            position="absolute"
            zIndex="100"
            m={4}
          >
            <FaBars />
          </IconButton>
        </DrawerTrigger>
        <DrawerContent maxW="280px">
          <DrawerCloseTrigger />
          <DrawerBody>
            <Flex flexDir="column" justify="space-between">
              <Box>
                <SidebarItems onClose={() => setOpen(false)} />
                <Flex
                  as="button"
                  onClick={handleLogout}
                  alignItems="center"
                  gap={4}
                  px={4}
                  py={2}
                >
                  <FiLogOut />
                  <Text>Log Out</Text>
                </Flex>
              </Box>
              {currentUser?.email && (
                <Text fontSize="sm" p={2}>
                  Logged in as: {currentUser.email}
                </Text>
              )}
            </Flex>
          </DrawerBody>
          <DrawerCloseTrigger />
        </DrawerContent>
      </DrawerRoot>

      {/* Desktop */}

      <Flex
        display={{ base: "none", md: "flex" }}
        direction="column"
        bg="bg.subtle"
        w={collapsed ? "72px" : "260px"}
        flexShrink={0}
        h="100%"
        transition="width 0.2s ease"
        borderRightWidth="1px"
        borderColor="border"
      >
        <Flex justify={collapsed ? "center" : "flex-end"} px={2} pt={2}>
          <IconButton
            variant="ghost"
            size="sm"
            aria-label={collapsed ? "Expand menu" : "Collapse menu"}
            title={collapsed ? "Expand menu" : "Collapse menu"}
            onClick={() => setCollapsed(!collapsed)}
          >
            {collapsed ? <FiChevronsRight /> : <FiChevronsLeft />}
          </IconButton>
        </Flex>
        {/* Stays in place while the page scrolls; scrolls on its own when long. */}
        <Box flex="1" overflowY="auto" px={collapsed ? 2 : 3} pb={4}>
          <SidebarItems collapsed={collapsed} />
        </Box>
      </Flex>
    </>
  )
}

export default Sidebar
