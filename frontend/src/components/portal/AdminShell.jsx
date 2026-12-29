
import { useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { getUnreadNotificationCount } from "../../api/notifications";
import { useAuth } from "../../context/useAuth";
import NavIcon from "./NavIcons";

// Admin navigation
const NAV = [
  // Overview
  ["/admin", "Dashboard", "grid", true],

  // Booking operations
  ["/admin/bookings", "Bookings", "calendar"],
  ["/admin/completion-reports", "Completion Reports", "clipboard"],
  ["/admin/providers", "Service Providers", "users"],
  ["/admin/customers", "Customers", "user"],
  ["/admin/reviews", "Reviews & Ratings", "star"],

  // Service catalogue and locations
  ["/admin/categories", "Categories", "grid"],
  ["/admin/services", "Services", "tool"],
  ["/admin/cities", "Cities", "pin"],
  ["/admin/areas", "Areas", "pin"],

  // Finance
  ["/admin/customer-payments", "Customer Payments", "wallet"],
  ["/admin/payments", "Provider Payouts", "wallet"],
  ["/admin/payout-destinations", "Payout Accounts", "wallet"],

  // Administration
  ["/admin/notifications", "Notifications", "bell"],
  ["/admin/settings", "Settings", "settings"],
];

const initials = (name = "") =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((word) => word[0].toUpperCase())
    .join("");

export default function AdminShell() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [unreadCount, setUnreadCount] = useState(0);

  useEffect(() => {
    let active = true;

    async function loadUnreadCount() {
      try {
        const data = await getUnreadNotificationCount();

        if (active) {
          setUnreadCount(data.unread_count ?? 0);
        }
      } catch (error) {
        console.error("Unable to load admin notification count:", error);
      }
    }

    loadUnreadCount();

    const intervalId = window.setInterval(loadUnreadCount, 15000);

    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, []);

  async function handleLogout() {
    await logout();
    navigate("/admin/login");
  }

  return (
    <div className="portal portal--admin shell">
      <aside className="shell__side">
        <div className="shell__brand">
          <span className="shell__mark" aria-hidden="true">
            <NavIcon name="home2" size={16} />
          </span>
          <span>
            <strong>Joli</strong>
            <small>ADMIN PORTAL</small>
          </span>
        </div>

        <div className="shell__section">WORKSPACE</div>

        <nav className="shell__nav" aria-label="Admin menu">
          {NAV.map(([to, label, icon, end]) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) => (isActive ? "is-active" : "")}
            >
              <NavIcon name={icon} />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <button
          type="button"
          className="shell__logout"
          onClick={handleLogout}
        >
          <NavIcon name="logout" />
          <span>Logout</span>
        </button>
      </aside>

      <div className="shell__body">
        <header className="topbar">
          <div className="topbar__search">
            <NavIcon name="search" size={15} />
            <span>Search bookings, people, services…</span>
          </div>

          <NavLink
            to="/admin/notifications"
            className="topbar__bell"
            aria-label={`Notifications${
              unreadCount > 0 ? `, ${unreadCount} unread` : ""
            }`}
          >
            <span style={{ fontSize: "24px", color: "#facc15" }}>
              🔔
            </span>

            {unreadCount > 0 && (
              <span className="topbar__bell-count">
                {unreadCount > 99 ? "99+" : unreadCount}
              </span>
            )}
          </NavLink>

          <span
            className="topbar__avatar topbar__avatar--initials"
            aria-hidden="true"
          >
            {initials(user.full_name)}
          </span>

          <span className="topbar__who">
            <strong>{user.full_name}</strong>
            <small>Super Admin</small>
          </span>
        </header>

        <main id="content" className="shell__main">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
