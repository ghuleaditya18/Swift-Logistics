import { useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'
import { NAV_ITEMS } from '../../utils/permissions'
import { Header } from './Header'
import { Sidebar } from './Sidebar'

const SIDEBAR_STORAGE_KEY = 'swift_crm_sidebar_collapsed'

function getInitialCollapsedState() {
  try {
    return window.localStorage.getItem(SIDEBAR_STORAGE_KEY) === 'true'
  } catch {
    return false
  }
}

function resolvePageTitle(pathname) {
  const matched = NAV_ITEMS.find(
    (item) => pathname === item.path || pathname.startsWith(`${item.path}/`)
  )
  return matched ? matched.label : 'CRM Workspace'
}

export function AppLayout() {
  const { user, logout, isLoggingOut } = useAuth()
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(getInitialCollapsedState)
  const location = useLocation()

  const pageTitle = resolvePageTitle(location.pathname)

  const handleToggleSidebar = () => {
    setSidebarCollapsed((prev) => {
      const next = !prev
      try {
        window.localStorage.setItem(SIDEBAR_STORAGE_KEY, String(next))
      } catch {
        // Ignore storage errors in restricted environments
      }
      return next
    })
  }

  return (
    <div className="flex min-h-dvh w-full bg-slate-50 text-slate-900">
      <Sidebar
        user={user}
        collapsed={sidebarCollapsed}
        onToggleCollapse={handleToggleSidebar}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <Header
          title={pageTitle}
          user={user}
          mobileMenuOpen={mobileMenuOpen}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
          onLogout={logout}
          isLoggingOut={isLoggingOut}
        />

        <main className="flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <div className="mx-auto w-full max-w-7xl">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  )
}
