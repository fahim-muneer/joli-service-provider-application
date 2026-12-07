import { useState } from "react";
import { listAdminCustomerPayments } from "../../api/admin";
import Button from "../../components/Button";
import ErrorMessage from "../../components/ErrorMessage";
import Spinner from "../../components/Spinner";
import StatusBadge from "../../components/StatusBadge";
import { useLoad } from "../../hooks";
import { Link } from "react-router-dom";
const PAYMENT_STATUS = {
  pending: { label: "Pending", tone: "info" },
  processing: { label: "Processing", tone: "info" },
  authorized: { label: "Authorized", tone: "info" },
  captured: { label: "Captured", tone: "ok" },
  failed: { label: "Failed", tone: "bad" },
  cancelled: { label: "Cancelled", tone: "muted" },
  partially_refunded: { label: "Partially refunded", tone: "info" },
  refunded: { label: "Refunded", tone: "muted" },
};

const STATUS_TABS = [
  ["", "All"],
  ["pending", "Pending"],
  ["authorized", "Authorized"],
  ["captured", "Captured"],
  ["failed", "Failed"],
  ["refunded", "Refunded"],
];

const formatDateTime = (value) =>
  value
    ? new Date(value).toLocaleString("en-IN", {
        day: "numeric",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "—";

const money = (amount, currency = "INR") =>
  amount == null
    ? "—"
    : new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency,
        maximumFractionDigits: 2,
      }).format(Number(amount));

const PURPOSE_LABELS = {
  advance: "Advance",
  full: "Full payment",
  balance: "Remaining balance",
};

const METHOD_LABELS = {
  razorpay: "Razorpay",
  cash: "Cash",
};

export default function CustomerPayments() {
  const [status, setStatus] = useState("");
  const [method, setMethod] = useState("");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);

  const list = useLoad(
    () =>
      listAdminCustomerPayments({
        status,
        method,
        search: query,
        page,
        pageSize: 20,
      }),
    [status, method, query, page],
  );

  const applySearch = (event) => {
    event.preventDefault();
    setQuery(search.trim());
    setPage(1);
  };

  const pickStatus = (value) => {
    setStatus(value);
    setPage(1);
  };

  const pickMethod = (value) => {
    setMethod(value);
    setPage(1);
  };

  return (
    <>
      <div className="page-head">
        <h1>Customer Payments</h1>
        <p>
          {list.status === "ready"
            ? `${list.data.count} customer payment transactions`
            : "Customer payments received through Joli"}
        </p>
      </div>

      <div className="tabs" role="tablist" aria-label="Payment status">
        {STATUS_TABS.map(([value, label]) => (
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

      <form className="filters row" onSubmit={applySearch}>
        <label className="grow">
          Search customer, booking reference or Razorpay ID
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Name, phone, booking reference or payment ID"
          />
        </label>

        <label>
          Payment method
          <select
            value={method}
            onChange={(event) => pickMethod(event.target.value)}
          >
            <option value="">All methods</option>
            <option value="razorpay">Razorpay</option>
            <option value="cash">Cash</option>
          </select>
        </label>

        <Button type="submit" size="small">
          Search
        </Button>
      </form>

      {list.status === "loading" && (
        <Spinner label="Loading customer payments…" />
      )}

      {list.status === "error" && (
        <ErrorMessage message={list.error} onRetry={list.reload} />
      )}

      {list.status === "ready" && list.data.results.length === 0 && (
        <p className="empty">No customer payments found.</p>
      )}

      {list.status === "ready" && list.data.results.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Payment</th>
                <th>Customer</th>
                <th>Booking</th>
                <th>Purpose</th>
                <th>Method</th>
                <th>Amount</th>
                <th>Status</th>
                <th>Gateway reference</th>
                <th>Created</th>
                <th>Action</th>
              </tr>
            </thead>

            <tbody>
              {list.data.results.map((item) => (
                <tr key={item.id}>
                  <td>#{item.id}</td>

                  <td>
                    <strong>{item.customer_name || "—"}</strong>
                    <small
                      className="muted"
                      style={{ display: "block" }}
                    >
                      {item.customer_phone || ""}
                    </small>
                  </td>

                  <td>{item.booking_reference || "—"}</td>

                  <td>{PURPOSE_LABELS[item.purpose] || item.purpose}</td>

                  <td>{METHOD_LABELS[item.method] || item.method}</td>

                  <td>
                    <strong>{money(item.amount, item.currency)}</strong>
                  </td>

                  <td>
                    <StatusBadge
                      table={PAYMENT_STATUS}
                      value={item.status}
                    />
                  </td>

                  <td>
                    <small>
                      {item.gateway_payment_id ||
                        item.gateway_order_id ||
                        item.cash_receipt_reference ||
                        "—"}
                    </small>
                  </td>

                  <td>{formatDateTime(item.created_at)}</td>
                    <td>
                        <Link
                            className="btn btn--ghost"
                            to={`/admin/customer-payments/${item.id}`}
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
              Page {page} · {list.data.count} payments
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