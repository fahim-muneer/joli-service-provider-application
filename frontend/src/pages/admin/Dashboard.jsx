import { Link } from "react-router-dom";
import {
  getAdminDashboardSummary,
  listProviders,
} from "../../api/admin";
import ErrorMessage from "../../components/ErrorMessage";
import Spinner from "../../components/Spinner";
import StatusBadge from "../../components/StatusBadge";
import { useLoad } from "../../hooks";
import { ADMIN_PROVIDER_STATUS, formatDate, initials } from "../../utils/status";

const count = (status) =>
  listProviders({ status, pageSize: 1 }).then((result) => result.count);

const load = () =>
  Promise.all([
    count(""),
    count("under_review"),
    count("approved"),
    count("suspended"),
    listProviders({ status: "under_review", pageSize: 5 }),
    getAdminDashboardSummary(),
  ]);

const BOOKING_STATUSES = [
  ["requested", "Requested"],
  ["accepted", "Accepted"],
  ["in_progress", "In progress"],
  ["completed", "Completed"],
  ["cancelled", "Cancelled"],
  ["expired", "Expired"],
];

const PAYMENT_STATUSES = [
  ["pending", "Pending"],
  ["processing", "Processing"],
  ["authorized", "Authorized"],
  ["captured", "Captured"],
  ["partially_refunded", "Partially refunded"],
  ["refunded", "Refunded"],
  ["failed", "Failed"],
  ["cancelled", "Cancelled"],
];

const formatMoney = (amount, currency) => {
  try {
    return new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(Number(amount));
  } catch {
    return `${amount} ${currency}`;
  }
};

export default function AdminDashboard() {
  const dash = useLoad(load);

  if (dash.status === "loading") {
    return <Spinner label="Loading dashboard…" />;
  }
  if (dash.status === "error") {
    return <ErrorMessage message={dash.error} onRetry={dash.reload} />;
  }

  const [total, review, active, suspended, waiting, summary] = dash.data;
  const bookings = summary.bookings;
  const payments = summary.payments;

  return (
    <>
      <div className="page-head">
        <h1>Dashboard</h1>
        <p>An overview of the marketplace.</p>
      </div>

      <div className="stats">
        <div className="stat">
          <small>Total providers</small>
          <strong>{total}</strong>
          <span>all applications</span>
        </div>
        <div className="stat">
          <small>Awaiting approval</small>
          <strong>{review}</strong>
          <span>need your review</span>
        </div>
        <div className="stat">
          <small>Active providers</small>
          <strong>{active}</strong>
          <span>can receive bookings</span>
        </div>
        <div className="stat">
          <small>Suspended</small>
          <strong>{suspended}</strong>
          <span>currently blocked</span>
        </div>
      </div>

      <div className="panel">
        <div className="panel__head">
          <h2>Applications waiting for review</h2>
          <Link to="/admin/providers">View all</Link>
        </div>
        {waiting.results.length === 0 ? (
          <p className="muted">Nothing is waiting. Well done.</p>
        ) : (
          <ul className="rows">
            {waiting.results.map((provider) => (
              <li key={provider.id} className="row">
                <div className="who">
                  <span className="avatar">{initials(provider.full_name)}</span>
                  <div>
                    <strong>{provider.business_name || provider.full_name}</strong>
                    <small className="muted" style={{ display: "block" }}>
                      {provider.phone} · applied {formatDate(provider.applied_at)}
                    </small>
                  </div>
                </div>
                <StatusBadge
                  table={ADMIN_PROVIDER_STATUS}
                  value={provider.approval_status}
                />
                <Link
                  className="btn btn--ghost btn--small"
                  to={`/admin/providers/${provider.id}`}
                >
                  View
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="panel">
        <div className="panel__head">
          <h2>Bookings</h2>
          <Link to="/admin/bookings">View all</Link>
        </div>
        <div className="stats">
          <div className="stat">
            <small>Total bookings</small>
            <strong>{bookings.total}</strong>
            <span>all statuses</span>
          </div>
          {BOOKING_STATUSES.map(([key, label]) => (
            <div className="stat" key={key}>
              <small>{label}</small>
              <strong>{bookings.by_status[key] ?? 0}</strong>
              <span>bookings</span>
            </div>
          ))}
        </div>
      </div>

      <div className="panel">
        <div className="panel__head">
          <h2>Customer payments</h2>
          <Link to="/admin/customer-payments">View all</Link>
        </div>
        <p className="muted">Payment transactions: {payments.total}</p>
        <div className="stats">
          {PAYMENT_STATUSES.map(([key, label]) => (
            <div className="stat" key={key}>
              <small>{label}</small>
              <strong>{payments.by_status[key] ?? 0}</strong>
              <span>payments</span>
            </div>
          ))}
        </div>
      </div>

      <div className="panel">
        <h2>Customer collections</h2>
        <p className="muted">
          Captured customer payments minus successfully processed refunds.
          These figures are not profit or provider payouts.
        </p>
        {summary.collections.length === 0 ? (
          <p className="muted">No customer collections have been recorded yet.</p>
        ) : (
          <ul className="rows">
            {summary.collections.map((item) => (
              <li className="row" key={item.currency}>
                <div>
                  <strong>{item.currency}</strong>
                  <small className="muted" style={{ display: "block" }}>
                    Gross collected: {formatMoney(item.gross_collected, item.currency)}
                    {" · "}Refunded: {formatMoney(item.refunded, item.currency)}
                  </small>
                </div>
                <strong>
                  Net: {formatMoney(item.net_collected, item.currency)}
                </strong>
              </li>
            ))}
          </ul>
        )}
      </div>
    </>
  );
}
