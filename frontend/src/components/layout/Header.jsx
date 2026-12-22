import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Menu,
  Bell,
  ChevronDown,
  Settings as SettingsIcon,
  LogOut,
} from "lucide-react";

function getInitials(fullName, email, roleName) {
  const trimmedName = String(fullName || "").trim();
  if (trimmedName) {
    const parts = trimmedName.split(/\s+/).filter(Boolean);
    if (parts.length >= 2) {
      return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
    }
    return trimmedName.slice(0, 2).toUpperCase();
  }
  if (email && email.length >= 2) {
    return email.slice(0, 2).toUpperCase();
  }
  return roleName.slice(0, 2).toUpperCase();
}

function Header({
  onMenuClick,
  userFullName = "",
  userEmail = "",
  role = "",
  title = "Dashboard",
  breadcrumb,
  onLogout,
  loggingOut = false,
}) {
  const navigate = useNavigate();
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef(null);

  const roleName = role
    ? role.charAt(0).toUpperCase() + role.slice(1)
    : "Staff";

  const displayIdentity = String(userFullName || "").trim() || roleName;
  const initials = getInitials(userFullName, userEmail, roleName);

  useEffect(() => {
    if (!menuOpen) return;

    const handleClickOutside = (event) => {
      if (menuRef.current && !menuRef.current.contains(event.target)) {
        setMenuOpen(false);
      }
    };

    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        setMenuOpen(false);
      }
    };

    document.addEventListener("mousedown", handleClickOutside);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [menuOpen]);

  return (
    <header className="app-header">
      <div className="app-header__left">
        {/* Mobile sidebar toggle */}
        <button
          type="button"
          className="app-header__mobile-menu"
          onClick={onMenuClick}
          aria-label="Open navigation"
        >
          <Menu size={23} />
        </button>

        <div className="app-header__heading">
          <h1>{title}</h1>

          <p>Swift Logistics / {breadcrumb || title}</p>
        </div>
      </div>

      <div className="app-header__right">
        <button
          type="button"
          className="app-header__icon-button"
          aria-label="Notifications"
          onClick={() => {
            if (role === "admin") navigate("/notifications");
          }}
        >
          <Bell size={20} />
        </button>

        <div className="relative" ref={menuRef}>
          <button
            type="button"
            onClick={() => setMenuOpen((prev) => !prev)}
            aria-expanded={menuOpen}
            aria-haspopup="menu"
            aria-label={`Account menu for ${userEmail || roleName}`}
            title={userEmail || roleName}
            className="flex items-center gap-2 rounded-full py-1 pl-1 pr-2 transition hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3144D3]"
          >
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#3144D3] text-xs font-bold text-white">
              {initials}
            </span>

            <span className="hidden text-sm font-semibold text-[#111A33] sm:inline">
              {displayIdentity}
            </span>

            <ChevronDown
              size={15}
              className="hidden text-slate-500 sm:inline"
            />
          </button>

          {menuOpen && (
            <div
              role="menu"
              className="absolute right-0 z-50 mt-2 w-60 rounded-xl border border-slate-200 bg-white py-1.5 shadow-lg"
            >
              <div className="border-b border-slate-100 px-3.5 py-2.5">
                <p className="truncate text-xs font-semibold text-[#111A33]">
                  {displayIdentity}
                </p>
                <p className="mt-0.5 text-[11px] font-medium text-[#3144D3]">
                  {roleName}
                </p>
                {userEmail && (
                  <p className="mt-0.5 truncate text-xs text-slate-500">
                    {userEmail}
                  </p>
                )}
              </div>

              {role === "admin" && (
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setMenuOpen(false);
                    navigate("/settings");
                  }}
                  className="flex w-full items-center gap-2.5 px-3.5 py-2 text-left text-xs font-medium text-slate-700 transition hover:bg-slate-50 focus-visible:bg-slate-100 focus-visible:outline-none"
                >
                  <SettingsIcon size={15} className="text-slate-500" />
                  Account &amp; System Settings
                </button>
              )}

              {onLogout && (
                <button
                  type="button"
                  role="menuitem"
                  disabled={loggingOut}
                  onClick={() => {
                    setMenuOpen(false);
                    onLogout();
                  }}
                  className="flex w-full items-center gap-2.5 px-3.5 py-2 text-left text-xs font-medium text-red-600 transition hover:bg-red-50 focus-visible:bg-red-50 focus-visible:outline-none disabled:opacity-50"
                >
                  <LogOut size={15} />
                  {loggingOut ? "Logging out..." : "Logout"}
                </button>
              )}
            </div>
          )}
        </div>
      </div>
    </header>
  );
}

export default Header;
