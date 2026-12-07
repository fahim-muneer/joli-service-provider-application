import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  getAdminCustomer,
  reinstateAdminCustomer,
  suspendAdminCustomer,
} from "../../api/admin";


import Button from "../../components/Button";
import ErrorMessage from "../../components/ErrorMessage";
import Spinner from "../../components/Spinner";
import StatusBadge from "../../components/StatusBadge";
import { useLoad } from "../../hooks";
import { getErrorMessage } from "../../utils/errors";
import { formatDate, initials } from "../../utils/status";

const CUSTOMER_STATUS = {
  active: { label: "Active", tone: "ok" },
  suspended: { label: "Suspended", tone: "bad" },
  inactive: { label: "Inactive", tone: "muted" },
};

const BOOKING_STATUS = {
  requested: { label: "Requested", tone: "info" },
  accepted: { label: "Accepted", tone: "info" },
  in_progress: { label: "In progress", tone: "info" },
  completed: { label: "Completed", tone: "ok" },
  cancelled: { label: "Cancelled", tone: "bad" },
  expired: { label: "Expired", tone: "muted" },
};

function customerStatus(customer) {
  if (customer.suspended_at) return "suspended";
  return customer.is_active ? "active" : "inactive";
}

function money(value, currency = "INR") {
  if (value === null || value === undefined || value === "") return "—";

  const amount = Number(value);
  if (!Number.isFinite(amount)) return "—";

  try {
    return new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency,
      maximumFractionDigits: 2,
    }).format(amount);
  } catch {
    return `${currency} ${amount.toFixed(2)}`;
  }
}

export default function AdminCustomerDetail() {
  const { id } = useParams();
  const customer = useLoad(() => getAdminCustomer(id), [id]);

  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (customer.status === "loading") {
    return <Spinner label="Loading customer…" />;
  }

  if (customer.status === "error") {
    return (
      <>
        <Link to="/admin/customers" className="back-link">
          ← Customers
        </Link>
        <ErrorMessage
          message={customer.error}
          onRetry={customer.reload}
        />
      </>
    );
  }

  const c = customer.data;
  const status = customerStatus(c);

  async function suspend() {
    setError("");

    if (!reason.trim()) {
      setError("Please provide a reason before suspending this customer.");
      return;
    }

    if (!window.confirm(`Suspend the account for ${c.full_name || "this customer"}?`)) {
      return;
    }

    setBusy(true);
    try {
      const updated = await suspendAdminCustomer(c.id, reason.trim());
      customer.setData(updated);
      setReason("");
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function reinstate() {
    setError("");

    if (!window.confirm(`Reinstate the account for ${c.full_name || "this customer"}?`)) {
      return;
    }

    setBusy(true);
    try {
      const updated = await reinstateAdminCustomer(c.id, note.trim());
      customer.setData(updated);
      setNote("");
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <p className="muted">
        <Link to="/admin/customers" className="back-link">
          Customers
        </Link>
        {" / "}
        Customer #{c.id}
      </p>

      <div
        className="page-head row"
        style={{ justifyContent: "space-between" }}
      >
        <div>
          <h1>Customer details</h1>
          <p>Review account information, verification and booking activity.</p>
        </div>
        <Link className="btn btn--ghost" to="/admin/customers">
          Back to customers
        </Link>
      </div>

      <div className="panel">
        <div className="panel__head">
          <div className="who">
            <span className="avatar">
              {initials(c.full_name)}
            </span>
            <div>
              <h2>{c.full_name || "Unnamed customer"}</h2>
              <small className="muted">Customer #{c.id}</small>
            </div>
          </div>

          <StatusBadge table={CUSTOMER_STATUS} value={status} />
        </div>

        <p className="muted">
          Joined {formatDate(c.date_joined) || "—"}
          {" · "}
          {c.booking_count} bookings
        </p>

        {c.suspended_at && (
          <div className="alert alert--error">
            <strong>Account suspended</strong>
            <p>
              Suspended on {formatDate(c.suspended_at) || "—"}
            </p>
            {c.suspension_reason && (
              <p>Reason: {c.suspension_reason}</p>
            )}
          </div>
        )}
      </div>

      <div className="ad-grid">
        <div>
          <div className="panel">
            <h2>Personal information</h2>

            <dl className="facts">
              <div>
                <dt>Full name</dt>
                <dd>{c.full_name || "—"}</dd>
              </div>

              <div>
                <dt>Phone number</dt>
                <dd>{c.phone || "—"}</dd>
              </div>

              <div>
                <dt>Phone verification</dt>
                <dd>{c.is_phone_verified ? "Verified" : "Not verified"}</dd>
              </div>

              <div>
                <dt>Email address</dt>
                <dd>{c.email || "—"}</dd>
              </div>

              <div>
                <dt>Email verification</dt>
                <dd>{c.is_email_verified ? "Verified" : "Not verified"}</dd>
              </div>

              <div>
                <dt>Account created</dt>
                <dd>{formatDate(c.date_joined) || "—"}</dd>
              </div>

              <div>
                <dt>Total bookings</dt>
                <dd>{c.booking_count}</dd>
              </div>
            </dl>
          </div>

          <div className="panel">
            <div className="panel__head">
              <h2>Booking history</h2>
              <span className="muted">{c.bookings.length} recent records</span>
            </div>

            {c.bookings.length === 0 ? (
              <p className="muted">This customer has no bookings yet.</p>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Reference</th>
                      <th>Service</th>
                      <th>Status</th>
                      <th>Payment</th>
                      <th>Total</th>
                      <th>Scheduled</th>
                    </tr>
                  </thead>
                  <tbody>
                    {c.bookings.map((booking) => (
                      <tr key={booking.id}>
                        <td>{booking.reference || `#${booking.id}`}</td>
                        <td>{booking.service_name || "—"}</td>
                        <td>
                          <StatusBadge
                            table={BOOKING_STATUS}
                            value={booking.status}
                          />
                        </td>
                        <td>{booking.payment_mode || "—"}</td>
                        <td>
                          {money(booking.estimated_total, booking.currency)}
                        </td>
                        <td>
                          {formatDate(booking.scheduled_at) || "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>

        <div>
          <div className="panel">
            <h2>Account management</h2>

            {status === "active" && (
              <>
                <p className="muted">
                  Suspending this account prevents the customer from using
                  the account while preserving their booking and payment
                  records.
                </p>

                <label className="stack">
                  Suspension reason (required)
                  <textarea
                    rows={4}
                    maxLength={1000}
                    value={reason}
                    onChange={(event) => setReason(event.target.value)}
                    placeholder="Explain why this customer account is being suspended."
                  />
                </label>

                <Button
                  className="btn--danger"
                  disabled={busy || !reason.trim()}
                  onClick={suspend}
                >
                  {busy ? "Please wait…" : "Suspend customer"}
                </Button>
              </>
            )}

            {status === "suspended" && (
              <>
                <p className="muted">
                  Reinstate this account to allow the customer to use Joli
                  again.
                </p>

                <label className="stack">
                  Admin note (optional)
                  <textarea
                    rows={3}
                    maxLength={1000}
                    value={note}
                    onChange={(event) => setNote(event.target.value)}
                    placeholder="Optional reinstatement note."
                  />
                </label>

                <Button disabled={busy} onClick={reinstate}>
                  {busy ? "Please wait…" : "Reinstate customer"}
                </Button>
              </>
            )}

            {status === "inactive" && (
              <p className="muted">
                This account is inactive but does not have a recorded
                suspension. It cannot be reinstated through the suspension
                workflow.
              </p>
            )}

            <ErrorMessage message={error} />
          </div>
        </div>
      </div>
    </>
  );
}
