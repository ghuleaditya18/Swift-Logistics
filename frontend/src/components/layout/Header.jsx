import { Menu } from 'lucide-react'

export function Header({ mobileMenuOpen, onOpenMobileMenu }) {
  return (
    <header className="sticky top-0 z-20 flex h-14 shrink-0 items-center border-b border-slate-200 bg-white px-4 lg:hidden">
      <button
        type="button"
        onClick={onOpenMobileMenu}
        aria-label="Open navigation menu"
        aria-expanded={mobileMenuOpen}
        aria-controls="mobile-crm-navigation-drawer"
        className="crm-control inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-700 hover:bg-slate-50 cursor-pointer"
      >
        <Menu className="h-5 w-5" aria-hidden="true" />
      </button>
    </header>
  )
}
