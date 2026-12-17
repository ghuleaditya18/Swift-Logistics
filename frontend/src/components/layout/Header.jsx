import {
  Menu,
  Search,
  Bell,
  UserCircle,
} from "lucide-react";

function Header({
  onMenuClick,
  userName = "Admin Preview",
  role = "admin",
  title = "Dashboard",
  breadcrumb,
}) {
  const roleName = role.charAt(0).toUpperCase() + role.slice(1);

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

          <p>
            Swift Logistics / {breadcrumb || title}
          </p>
        </div>

      </div>

      <div className="app-header__right">

        <button
          type="button"
          className="app-header__icon-button"
          aria-label="Search"
        >
          <Search size={21} />
        </button>

        <button
          type="button"
          className="app-header__icon-button"
          aria-label="Notifications"
        >
          <Bell size={21} />
        </button>

        <div className="app-header__divider" />

        <div className="app-header__profile">

          <div className="app-header__avatar">
            <UserCircle size={23} />
          </div>

          <div className="app-header__profile-info">
            <strong>{userName}</strong>
            <span>{roleName}</span>
          </div>

        </div>

      </div>

    </header>
  );
}

export default Header;