
import { NavLink } from "react-router-dom";

const TABS = [
  ["/provider/profile", "Profile"],
  ["/provider/services", "Services"],
  ["/provider/areas", "Areas"],
  ["/provider/documents", "Document"],
  ["/provider/bank-details", "Bank Details"],
];

export default function AccountCard({ children }) {
  return (
    <div className="acct">
      <nav className="acct__tabs" aria-label="Account sections">
        {TABS.map(([to, label]) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) => (isActive ? "is-active" : "")}
          >
            {label}
          </NavLink>
        ))}
      </nav>
      <div className="acct__body">{children}</div>
    </div>
  );
}
