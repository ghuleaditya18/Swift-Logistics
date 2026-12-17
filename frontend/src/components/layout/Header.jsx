import { ChevronDown, LogOut, Menu } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import { formatRole } from '../../utils/formatters'

export function Header({
  title,
  user,
  mobileMenuOpen,
  onOpenMobileMenu,
  onLogout,
  isLoggingOut,
}) {
  const [menuOpen, setMenuOpen] = useState(false)
  const containerRef = useRef(null)
  const triggerRef = useRef(null)
  const menuItemRef = useRef(null)
  const menuId = useId()
  const triggerId = useId()

  useEffect(() => {
    if (!menuOpen) return

    const handlePointerDown = (event) => {
      if (containerRef.current && !containerRef.current.contains(event.target)) {
        setMenuOpen(false)
      }
    }

    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        setMenuOpen(false)
        triggerRef.current?.focus()
      }
    }

    document.addEventListener('pointerdown', handlePointerDown)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [menuOpen])

  const handleTriggerKeyDown = (event) => {
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setMenuOpen(true)
      window.requestAnimationFrame(() => {
        menuItemRef.current?.focus()
      })
    }
  }

  const handleLogoutClick = () => {
    setMenuOpen(false)
    onLogout()
  }

  return (
    <header className="sticky top-0 z-20 flex h-16 shrink-0 items-center justify-between gap-4 border-b border-slate-200 bg-white px-4 sm:px-6 lg:px-8">
      <div className="flex min-w-0 items-center gap-3">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
          aria-expanded={mobileMenuOpen}
          aria-controls="mobile-crm-navigation-drawer"
          className="crm-control inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-700 hover:bg-slate-50 lg:hidden cursor-pointer"
        >
          <Menu className="h-5 w-5" aria-hidden="true" />
        </button>

        <h1 className="truncate text-lg font-semibold text-navy-900">
          {title}
        </h1>
      </div>

      <div ref={containerRef} className="relative shrink-0">
        <button
          id={triggerId}
          ref={triggerRef}
          type="button"
          onClick={() => setMenuOpen((prev) => !prev)}
          onKeyDown={handleTriggerKeyDown}
          aria-haspopup="menu"
          aria-expanded={menuOpen}
          aria-controls={menuId}
          className="crm-control flex items-center gap-2.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-left transition-colors hover:bg-slate-50 cursor-pointer"
        >
          <div className="min-w-0 text-right">
            <p className="max-w-[140px] truncate text-[13px] font-medium text-navy-900 sm:max-w-[220px]">
              {user?.email}
            </p>
            <p className="text-[11px] font-medium text-slate-500">
              {formatRole(user?.role)}
            </p>
          </div>
          <ChevronDown
            className={`h-4 w-4 shrink-0 text-slate-400 transition-transform duration-150 ${
              menuOpen ? 'rotate-180' : ''
            }`}
            aria-hidden="true"
          />
        </button>

        {menuOpen && (
          <div
            id={menuId}
            role="menu"
            aria-labelledby={triggerId}
            className="absolute right-0 mt-2 w-44 rounded-lg border border-slate-200 bg-white py-1 shadow-lg"
          >
            <button
              ref={menuItemRef}
              type="button"
              role="menuitem"
              disabled={isLoggingOut}
              onClick={handleLogoutClick}
              className="crm-control flex w-full items-center gap-2.5 px-3.5 py-2 text-left text-sm font-medium text-slate-700 transition-colors hover:bg-slate-50 hover:text-navy-900 disabled:opacity-60 cursor-pointer"
            >
              <LogOut className="h-4 w-4 text-orange-600" aria-hidden="true" />
              <span>{isLoggingOut ? 'Signing out...' : 'Logout'}</span>
            </button>
          </div>
        )}
      </div>
    </header>
  )
}
