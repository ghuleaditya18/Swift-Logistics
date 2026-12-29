import {
  Activity,
  CalendarClock,
  Kanban,
  LayoutDashboard,
  PanelLeftClose,
  PanelLeftOpen,
  ScrollText,
  Settings,
  UserCog,
  Users,
  X,
} from 'lucide-react'
import { useEffect, useRef } from 'react'
import { NavLink } from 'react-router-dom'
import { getVisibleNavItems } from '../../utils/permissions'

const NAV_ICONS = {
  dashboard: LayoutDashboard,
  customers: Users,
  leads: Kanban,
  'follow-ups': CalendarClock,
  activities: Activity,
  users: UserCog,
  'audit-logs': ScrollText,
  settings: Settings,
}

function SidebarContent({
  user,
  collapsed = false,
  onToggleCollapse,
  onNavigate,
  onClose,
  showDesktopToggle = false,
}) {
  const navItems = getVisibleNavItems(user?.role)

  return (
    <div className="flex h-full flex-col bg-navy-900 text-white">
      <div
        className={`flex h-16 shrink-0 items-center border-b border-navy-800 ${
          collapsed ? 'justify-center px-2' : 'justify-between px-4'
        }`}
      >
        {!collapsed && (
          <div className="min-w-0 leading-tight">
            <p className="truncate text-[15px] font-semibold tracking-tight text-white">
              Swift Logistics
            </p>
            <p className="truncate text-[12px] font-medium text-orange-400">
              CRM Workspace
            </p>
          </div>
        )}

        {showDesktopToggle && (
          <button
            type="button"
            onClick={onToggleCollapse}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            aria-expanded={!collapsed}
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            className="crm-control inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-slate-300 transition-colors hover:bg-navy-800 hover:text-white cursor-pointer"
          >
            {collapsed ? (
              <PanelLeftOpen className="h-4 w-4" aria-hidden="true" />
            ) : (
              <PanelLeftClose className="h-4 w-4" aria-hidden="true" />
            )}
          </button>
        )}

        {onClose && (
          <button
            type="button"
            onClick={onClose}
            aria-label="Close navigation menu"
            className="crm-control inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-slate-300 transition-colors hover:bg-navy-800 hover:text-white lg:hidden cursor-pointer"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        )}
      </div>

      <nav
        aria-label="Primary navigation"
        className={`flex-1 py-4 ${
          collapsed
            ? 'overflow-visible px-2'
            : 'overflow-y-auto overflow-x-hidden px-3'
        }`}
      >
        <ul className="space-y-1">
          {navItems.map((item) => {
            const Icon = NAV_ICONS[item.key] || LayoutDashboard
            return (
              <li key={item.key} className="relative">
                <NavLink
                  to={item.path}
                  onClick={onNavigate}
                  aria-label={collapsed ? item.label : undefined}
                  title={collapsed ? item.label : undefined}
                  className={({ isActive }) =>
                    `crm-control group relative flex items-center rounded-lg text-sm font-medium transition-colors duration-150 ${
                      collapsed
                        ? 'mx-auto h-10 w-10 justify-center px-0'
                        : 'gap-3 px-3 py-2.5'
                    } ${
                      isActive
                        ? collapsed
                          ? 'bg-navy-800 text-white ring-1 ring-orange-500/70'
                          : 'border-l-3 border-orange-500 bg-navy-800 pl-2.5 text-white'
                        : 'text-slate-300 hover:bg-navy-800/70 hover:text-white'
                    }`
                  }
                >
                  {({ isActive }) => (
                    <>
                      <Icon
                        className={`h-4 w-4 shrink-0 ${
                          isActive ? 'text-orange-400' : 'text-slate-400 group-hover:text-slate-200'
                        }`}
                        aria-hidden="true"
                      />
                      {!collapsed && (
                        <span className="truncate">{item.label}</span>
                      )}
                      {collapsed && (
                        <span
                          aria-hidden="true"
                          className="pointer-events-none absolute left-full z-40 ml-3 whitespace-nowrap rounded-md border border-navy-700 bg-navy-950 px-2.5 py-1 text-xs font-medium text-white opacity-0 shadow-md transition-opacity duration-150 group-hover:opacity-100 group-focus-visible:opacity-100"
                        >
                          {item.label}
                        </span>
                      )}
                    </>
                  )}
                </NavLink>
              </li>
            )
          })}
        </ul>
      </nav>
    </div>
  )
}

export function Sidebar({
  user,
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
}) {
  const drawerDialogRef = useRef(null)
  const drawerId = 'mobile-crm-navigation-drawer'

  useEffect(() => {
    const dialog = drawerDialogRef.current
    if (!dialog) return

    if (mobileOpen && !dialog.open) {
      dialog.showModal()
    } else if (!mobileOpen && dialog.open) {
      dialog.close()
    }
  }, [mobileOpen])

  useEffect(() => {
    const dialog = drawerDialogRef.current
    if (!dialog) return

    const handleClose = () => {
      if (mobileOpen) {
        onCloseMobile()
      }
    }

    dialog.addEventListener('close', handleClose)
    return () => dialog.removeEventListener('close', handleClose)
  }, [mobileOpen, onCloseMobile])

  return (
    <>
      <aside
        className={`hidden lg:flex lg:shrink-0 lg:flex-col lg:border-r lg:border-navy-800 bg-navy-900 transition-[width] duration-200 ease-in-out ${
          collapsed ? 'lg:w-[60px]' : 'lg:w-[240px]'
        }`}
      >
        <SidebarContent
          user={user}
          collapsed={collapsed}
          onToggleCollapse={onToggleCollapse}
          showDesktopToggle
        />
      </aside>

      <dialog
        id={drawerId}
        ref={drawerDialogRef}
        aria-label="CRM Navigation Drawer"
        closedby="any"
        onClick={(event) => {
          if (event.target === drawerDialogRef.current) {
            onCloseMobile()
          }
        }}
        className="m-0 h-dvh max-h-dvh w-64 max-w-[85vw] border-0 bg-transparent p-0 lg:hidden"
      >
        {mobileOpen && (
          <div className="h-full w-full shadow-2xl">
            <SidebarContent
              user={user}
              collapsed={false}
              onNavigate={onCloseMobile}
              onClose={onCloseMobile}
            />
          </div>
        )}
      </dialog>
    </>
  )
}
