
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  getAdminPayoutDestination,
  reviewAdminPayoutDestination,
} from "../../api/admin";
import Button from "../../components/Button";
import ErrorMessage from "../../components/ErrorMessage";
import Spinner from "../../components/Spinner";
import { useLoad } from "../../hooks";
import { getErrorMessage } from "../../utils/errors";
import { formatDate } from "../../utils/status";

const STATUS_STYLE = {
  pending: "status--info",
  approved: "status--ok",
  rejected: "status--bad",
  superseded: "status--muted",
};

function DestinationStatus({ value }) {
  return (
    <span className={`status ${STATUS_STYLE[value] || "status--muted"}`}>
      {value?.replace(/_/g, " ") || "Unknown"}
    </span>
  );
}

function Detail({ label, children }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{children || "—"}</dd>
    </div>
  );
}

export default function PayoutDestinationDetail() {
  const { id } = useParams();
  const destination = useLoad(
    () => getAdminPayoutDestination(id),
    [id],
  );

  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (destination.status === "loading") {
    return <Spinner label="Loading payout account…" />;
  }

  if (destination.status === "error") {
    return (
      <>
        <Link to="/admin/payout-destinations" className="back-link">
          ← Payout Accounts
        </Link>
        <ErrorMessage
          message={destination.error}
          onRetry={destination.reload}
        />
      </>
    );
  }

  const item = destination.data;
  const isPending = item.status === "pending";

  async function decide(decision) {
    setError("");

    if (decision === "rejected" && !reason.trim()) {
      setError("A rejection reason is required.");
      return;
    }

    setBusy(true);

    try {
      const updated = await reviewAdminPayoutDestination(item.id, {
        decision,
        reason: reason.trim(),
      });

      destination.setData(updated);
      setReason("");
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <p className="muted">
        <Link to="/admin/payout-destinations" className="back-link">
          Payout Accounts
        </Link>{" "}
        / Account #{item.id}
      </p>

      <div
        className="page-head row"
        style={{ justifyContent: "space-between" }}
      >
        <div>
          <h1>Payout Account Review</h1>
          <p>Review the provider's submitted payment destination.</p>
        </div>
        <Link
          className="btn btn--ghost"
          to="/admin/payout-destinations"
        >
          Back to accounts
        </Link>
      </div>

      <div className="panel">
        <div className="panel__head">
          <h2 style={{ fontSize: 22 }}>
            {item.provider_name || "Provider"}
          </h2>
          <DestinationStatus value={item.status} />
        </div>
        <p className="muted">
          Provider #{item.provider_id} · Submitted{" "}
          {formatDate(item.submitted_at)}
        </p>
      </div>

      <div className="ad-grid">
        <div className="panel">
          <h2>Submitted payout details</h2>

          <dl className="facts">
            <Detail label="Destination type">
              {item.method === "bank_transfer"
                ? "Bank transfer"
                : "UPI"}
            </Detail>

            {item.method === "bank_transfer" ? (
              <>
                <Detail label="Account holder">
                  {item.account_holder_name}
                </Detail>
                <Detail label="Bank name">{item.bank_name}</Detail>
                <Detail label="Account number">
                  {item.account_number}
                </Detail>
                <Detail label="IFSC code">{item.ifsc_code}</Detail>
              </>
            ) : (
              <Detail label="UPI ID">{item.upi_id}</Detail>
            )}

            <Detail label="Reviewed by">
              {item.reviewed_by_name}
            </Detail>
            <Detail label="Reviewed at">
              {item.reviewed_at
                ? formatDate(item.reviewed_at)
                : "Not reviewed"}
            </Detail>
          </dl>

          {item.status === "rejected" && item.rejection_reason && (
            <div className="info-box">
              <strong>Rejection reason</strong>
              {item.rejection_reason}
            </div>
          )}
        </div>

        <div className="panel decision">
          <h2>Review decision</h2>

          {isPending ? (
            <>
              <div className="info-box">
                Confirm that the submitted bank or UPI details are correct
                before approving this payout destination.
              </div>

              <label className="stack">
                Rejection reason (required when rejecting)
                <textarea
                  rows={4}
                  value={reason}
                  maxLength={1000}
                  onChange={(event) => setReason(event.target.value)}
                  disabled={busy}
                />
              </label>

              <Button
                disabled={busy}
                onClick={() => decide("approved")}
              >
                Approve account
              </Button>

              <Button
                variant="ghost"
                className="btn--danger"
                disabled={busy}
                onClick={() => decide("rejected")}
              >
                Reject account
              </Button>

              <ErrorMessage message={error} />
            </>
          ) : (
            <>
              <p>
                This payout destination has already been reviewed.
              </p>
              <p className="muted">
                Current status: {item.status.replace(/_/g, " ")}
              </p>
            </>
          )}
        </div>
      </div>
    </>
  );
}
