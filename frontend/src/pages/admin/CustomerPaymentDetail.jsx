
import { Link, useParams } from "react-router-dom";
import ErrorMessage from "../../components/ErrorMessage";
import Spinner from "../../components/Spinner";
import StatusBadge from "../../components/StatusBadge";
import { useLoad } from "../../hooks";

import { useState } from "react";

import {
  confirmAdminCashPayment,
  getAdminCustomerPayment,
} from "../../api/admin";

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

const PURPOSE_LABELS = {
  advance: "Advance",
  full: "Full payment",
  balance: "Remaining balance",
};

const METHOD_LABELS = {
  razorpay: "Razorpay",
  cash: "Cash",
};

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

function Fact({ label, children }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{children ?? "—"}</dd>
    </div>
  );
}

export default function CustomerPaymentDetail() {
    const { id } = useParams();
    const [receiptReference, setReceiptReference] = useState("");
    const [confirmingCash, setConfirmingCash] = useState(false);
    const [actionError, setActionError] = useState("");
    const [actionMessage, setActionMessage] = useState("");

    async function handleConfirmCash() {
    setConfirmingCash(true);
    setActionError("");
    setActionMessage("");

    try {
        await confirmAdminCashPayment(id, receiptReference);
        setActionMessage("Cash payment confirmed successfully.");
        setReceiptReference("");
        await payment.reload();
    } catch (error) {
        const data = error?.response?.data;
        setActionError(
        data?.detail ||
            data?.message ||
            "Unable to confirm this cash payment.",
        );
    } finally {
        setConfirmingCash(false);
    }
    }

  const payment = useLoad(
    () => getAdminCustomerPayment(id),
    [id],
  );

  if (payment.status === "loading") {
    return <Spinner label="Loading payment details…" />;
  }

  if (payment.status === "error") {
    return (
      <>
        <Link
          to="/admin/customer-payments"
          className="back-link"
        >
          ← Customer Payments
        </Link>

        <ErrorMessage
          message={payment.error}
          onRetry={payment.reload}
        />
      </>
    );
  }

  const p = payment.data;

  return (
    <>
      <p className="muted">
        <Link
          to="/admin/customer-payments"
          className="back-link"
        >
          Customer Payments
        </Link>
        {" / "}Payment #{p.id}
      </p>

      <div className="page-head row" style={{ justifyContent: "space-between" }}>
        <div>
          <h1>Payment #{p.id}</h1>
          <p>Transaction details and payment history.</p>
        </div>

        <Link
          className="btn btn--ghost"
          to="/admin/customer-payments"
        >
          Back to payments
        </Link>
      </div>

      <div className="panel">
        <div className="panel__head">
          <h2>Payment overview</h2>
          {p.method === "cash" && p.status === "pending" && (
  <div className="panel">
    <h2>Cash payment confirmation</h2>

    <p className="muted">
      Confirm this only after Joli has actually received the cash.
    </p>

    {actionError && (
      <p role="alert" className="bookings-message bookings-message--error">
        {actionError}
      </p>
    )}

    {actionMessage && (
      <p role="status" className="bookings-message">
        {actionMessage}
      </p>
    )}

            <label>
            Cash receipt reference (optional)
            <input
                type="text"
                maxLength={100}
                value={receiptReference}
                onChange={(event) => setReceiptReference(event.target.value)}
                placeholder="Enter receipt or transaction reference"
                disabled={confirmingCash}
            />
            </label>

            <button
            type="button"
            className="btn btn--primary"
            onClick={handleConfirmCash}
            disabled={confirmingCash}
            >
            {confirmingCash ? "Confirming..." : "Confirm cash received"}
            </button>
        </div>
        )}
          <StatusBadge
            table={PAYMENT_STATUS}
            value={p.status}
          />
        </div>

        <dl className="facts">
          <Fact label="Payment ID">#{p.id}</Fact>
          <Fact label="Booking reference">{p.booking_reference}</Fact>
          <Fact label="Amount">
            <strong>{money(p.amount, p.currency)}</strong>
          </Fact>
          <Fact label="Currency">{p.currency}</Fact>
          <Fact label="Purpose">
            {PURPOSE_LABELS[p.purpose] || p.purpose}
          </Fact>
          <Fact label="Payment method">
            {METHOD_LABELS[p.method] || p.method}
          </Fact>
          <Fact label="Created">{formatDateTime(p.created_at)}</Fact>
          <Fact label="Last updated">{formatDateTime(p.updated_at)}</Fact>
          <Fact label="Captured at">{formatDateTime(p.captured_at)}</Fact>
        </dl>
      </div>

      <div className="ad-grid">
        <div>
          <div className="panel">
            <h2>Customer information</h2>

            <dl className="facts">
              <Fact label="Customer name">{p.customer_name}</Fact>
              <Fact label="Phone number">{p.customer_phone}</Fact>
              <Fact label="Booking reference">{p.booking_reference}</Fact>
            </dl>
          </div>

          <div className="panel">
            <h2>Gateway information</h2>

            <dl className="facts">
              <Fact label="Gateway">{
                p.method === "razorpay" ? "Razorpay" : "Cash"
              }</Fact>
              <Fact label="Razorpay order ID">{p.gateway_order_id}</Fact>
              <Fact label="Razorpay payment ID">{p.gateway_payment_id}</Fact>
              <Fact label="Cash receipt reference">{p.cash_receipt_reference}</Fact>
              <Fact label="Cash confirmed at">{formatDateTime(p.cash_confirmed_at)}</Fact>
            </dl>
          </div>

          {p.failure_reason && (
            <div className="panel">
              <h2>Failure information</h2>
              <p>{p.failure_reason}</p>
            </div>
          )}

          <div className="panel">
            <h2>Payment attempts</h2>

            {!p.attempts?.length ? (
              <p className="muted">No payment attempts recorded.</p>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Attempt</th>
                      <th>Status</th>
                      <th>Gateway order</th>
                      <th>Gateway payment</th>
                      <th>Created</th>
                    </tr>
                  </thead>

                  <tbody>
                    {p.attempts.map((attempt) => (
                      <tr key={attempt.id}>
                        <td>#{attempt.attempt_number}</td>
                        <td>{attempt.status}</td>
                        <td>{attempt.gateway_order_id || "—"}</td>
                        <td>{attempt.gateway_payment_id || "—"}</td>
                        <td>{formatDateTime(attempt.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="panel">
            <h2>Refund history</h2>

            {!p.refunds?.length ? (
              <p className="muted">No refunds recorded.</p>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Refund</th>
                      <th>Amount</th>
                      <th>Status</th>
                      <th>Reason</th>
                      <th>Created</th>
                    </tr>
                  </thead>

                  <tbody>
                    {p.refunds.map((refund) => (
                      <tr key={refund.id}>
                        <td>#{refund.id}</td>
                        <td>{money(refund.amount, refund.currency)}</td>
                        <td>{refund.status}</td>
                        <td>{refund.reason}</td>
                        <td>{formatDateTime(refund.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </div>
    </>
  );
}
