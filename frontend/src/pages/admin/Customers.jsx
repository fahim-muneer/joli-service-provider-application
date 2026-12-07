import { useState } from "react";
import { Link } from "react-router-dom";
import { listAdminCustomers } from "../../api/admin";
import Button from "../../components/Button";
import ErrorMessage from "../../components/ErrorMessage";
import Spinner from "../../components/Spinner";
import StatusBadge from "../../components/StatusBadge";
import { useLoad } from "../../hooks";
import { formatDate, initials } from "../../utils/status";

const TABS = [
  ["active", "Active"],
  ["suspended", "Suspended"],
  ["all", "All customers"],
];

const CUSTOMER_STATUS = {
  active: { label: "Active", tone: "ok" },
  suspended: { label: "Suspended", tone: "bad" },
  inactive: { label: "Inactive", tone: "muted" },
};

function customerStatus(customer) {
  if (customer.suspended_at) return "suspended";
  return customer.is_active ? "active" : "inactive";
}

export default function AdminCustomers() {
  const [status, setStatus] = useState("active");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);

  const list = useLoad(
    () =>
      listAdminCustomers({
        status,
        search: query,
        page,
        pageSize: 20,
      }),
    [status, query, page],
  );

  const pickStatus = (value) => {
    setStatus(value);
    setPage(1);
  };

  const submitSearch = (event) => {
    event.preventDefault();
    setQuery(search.trim());
    setPage(1);
  };

  return (
    <>
      <div className="page-head">
        <h1>Customers</h1>
        <p>
          {list.status === "ready"
            ? `${list.data.count} customers`
            : "Manage customer accounts and activity"}
        </p>
      </div>

      <div className="tabs" role="tablist" aria-label="Customer status">
        {TABS.map(([value, label]) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={status === value}
            className={`tab ${status === value ? "tab--on" : ""}`}
            onClick={() => pickStatus(value)}
          >
            {label}
          </button>
        ))}
      </div>

      <form className="filters row" onSubmit={submitSearch}>
        <label className="grow">
          Search by name, phone or email
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Enter customer name, phone or email"
          />
        </label>
        <Button type="submit" size="small">
          Search
        </Button>
      </form>

      {list.status === "loading" && (
        <Spinner label="Loading customers…" />
      )}

      {list.status === "error" && (
        <ErrorMessage message={list.error} onRetry={list.reload} />
      )}

      {list.status === "ready" && list.data.results.length === 0 && (
        <p className="empty">No customers found.</p>
      )}

      {list.status === "ready" && list.data.results.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Customer</th>
                <th>Phone</th>
                <th>Email</th>
                <th>Bookings</th>
                <th>Verification</th>
                <th>Status</th>
                <th>Joined</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {list.data.results.map((customer) => (
                <tr key={customer.id}>
                  <td>
                    <div className="who">
                      <span className="avatar">
                        {initials(customer.full_name)}
                      </span>
                      <span>{customer.full_name || "Unnamed customer"}</span>
                    </div>
                  </td>

                  <td>
                    {customer.phone || "—"}
                    {!customer.is_phone_verified && (
                      <small className="muted" style={{ display: "block" }}>
                        Not verified
                      </small>
                    )}
                  </td>

                  <td>
                    {customer.email || "—"}
                    {customer.email && !customer.is_email_verified && (
                      <small className="muted" style={{ display: "block" }}>
                        Not verified
                      </small>
                    )}
                  </td>

                  <td>{customer.booking_count}</td>

                  <td>
                    <div>
                      <small>
                        Phone: {customer.is_phone_verified ? "Verified" : "Pending"}
                      </small>
                      <small style={{ display: "block" }}>
                        Email: {customer.is_email_verified ? "Verified" : "Pending"}
                      </small>
                    </div>
                  </td>

                  <td>
                    <StatusBadge
                      table={CUSTOMER_STATUS}
                      value={customerStatus(customer)}
                    />
                  </td>

                  <td>{formatDate(customer.date_joined) || "—"}</td>

                  <td>
                    <Link
                      className="btn btn--ghost btn--small"
                      to={`/admin/customers/${customer.id}`}
                    >
                      View
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {list.status === "ready" &&
        (list.data.previous || list.data.next) && (
          <div className="pager">
            <Button
              variant="ghost"
              size="small"
              disabled={!list.data.previous}
              onClick={() => setPage((current) => current - 1)}
            >
              Previous
            </Button>

            <span>
              Page {page} · {list.data.count} customers
            </span>

            <Button
              variant="ghost"
              size="small"
              disabled={!list.data.next}
              onClick={() => setPage((current) => current + 1)}
            >
              Next
            </Button>
          </div>
        )}
    </>
  );
}
