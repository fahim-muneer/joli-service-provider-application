
import { Link, useParams } from "react-router-dom";
import { useRef, useState } from "react";

import ErrorMessage from "../../components/ErrorMessage";
import Spinner from "../../components/Spinner";
import StatusBadge from "../../components/StatusBadge";
import { useLoad } from "../../hooks";

import {
  cancelAdminRefund,
  confirmAdminCashPayment,
  confirmAdminCashRefund,
  createAdminRefundRequest,
  getAdminCustomerPayment,
  processAdminRazorpayRefund,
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

const REFUND_STATUS = {
  requested: { label: "Requested", tone: "info" },
  processing: { label: "Processing", tone: "info" },
  succeeded: { label: "Succeeded", tone: "ok" },
  failed: { label: "Failed", tone: "bad" },
  cancelled: { label: "Cancelled", tone: "muted" },
};

const RESERVED_REFUND_STATUSES = new Set([
  "requested",
  "processing",
  "succeeded",
]);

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

function getErrorMessage(error, fallback) {
  const data = error?.response?.data;

  if (typeof data?.detail === "string") return data.detail;
  if (typeof data?.message === "string") return data.message;

  if (data && typeof data === "object") {
    return Object.entries(data)
      .map(([field, value]) => {
        const message = Array.isArray(value)
          ? value.join(" ")
          : typeof value === "string"
            ? value
            : JSON.stringify(value);

        return `${field}: ${message}`;
      })
      .join(" ");
  }

  return error?.message || fallback;
}

function createIdempotencyKey(paymentId) {
  const randomId =
    globalThis.crypto?.randomUUID?.() ||
    `${Date.now()}-${Math.random().toString(36).slice(2)}`;

  return `admin-refund-${paymentId}-${randomId}`;
}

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

  const payment = useLoad(
    () => getAdminCustomerPayment(id),
    [id],
  );

  const [receiptReference, setReceiptReference] = useState("");
  const [serviceAmount, setServiceAmount] = useState("");
  const [taxAmount, setTaxAmount] = useState("0.00");
  const [refundReason, setRefundReason] = useState("");

  const [busyAction, setBusyAction] = useState("");
  const [actionError, setActionError] = useState("");
  const [actionMessage, setActionMessage] = useState("");

  // Keep the same key after an uncertain network/server outcome.
  // This prevents an accidental duplicate refund reservation on retry.
  const refundIdempotencyKey = useRef("");
  const [refundRequestLocked, setRefundRequestLocked] = useState(false);

  async function handleConfirmCashPayment() {
    setBusyAction("cash-payment");
    setActionError("");
    setActionMessage("");

    try {
      await confirmAdminCashPayment(id, receiptReference);
      setActionMessage("Cash payment confirmed successfully.");
      setReceiptReference("");
      await payment.reload();
    } catch (error) {
      setActionError(
        getErrorMessage(error, "Unable to confirm this cash payment."),
      );
    } finally {
      setBusyAction("");
    }
  }

  async function handleCreateRefund(event) {
    event.preventDefault();

    const service = Number(serviceAmount);
    const tax = Number(taxAmount);

    if (
      !Number.isFinite(service) ||
      !Number.isFinite(tax) ||
      service < 0 ||
      tax < 0 ||
      service + tax <= 0
    ) {
      setActionError("Enter valid service and tax amounts. The total must be greater than zero.");
      return;
    }

    if (!refundReason.trim()) {
      setActionError("A refund reason is required.");
      return;
    }

    if (!refundIdempotencyKey.current) {
      refundIdempotencyKey.current = createIdempotencyKey(id);
    }

    setBusyAction("create-refund");
    setActionError("");
    setActionMessage("");

    try {
      const result = await createAdminRefundRequest(
        id,
        {
          service_amount: service.toFixed(2),
          tax_amount: tax.toFixed(2),
          reason: refundReason.trim(),
        },
        refundIdempotencyKey.current,
      );

      refundIdempotencyKey.current = "";
      setRefundRequestLocked(false);
      setServiceAmount("");
      setTaxAmount("0.00");
      setRefundReason("");

      setActionMessage(
        result?.message || "Refund request created successfully.",
      );

      await payment.reload();
    } catch (error) {
      // A validation response means the request was rejected.
      // A timeout or server error is uncertain, so retain the key
      // and lock the payload to make retries identical.
      if (error?.response?.status === 400) {
        refundIdempotencyKey.current = "";
        setRefundRequestLocked(false);
      } else {
        setRefundRequestLocked(true);
      }

      setActionError(
        getErrorMessage(error, "Unable to create the refund request."),
      );
    } finally {
      setBusyAction("");
    }
  }

  async function runRefundAction(action, refundId, successMessage) {
    setBusyAction(`${action}-${refundId}`);
    setActionError("");
    setActionMessage("");

    try {
      if (action === "process") {
        const result = await processAdminRazorpayRefund(refundId);
        setActionMessage(
          result?.message || successMessage,
        );
      } else if (action === "cash-confirm") {
        const result = await confirmAdminCashRefund(refundId);
        setActionMessage(
          result?.message || successMessage,
        );
      } else if (action === "cancel") {
        const result = await cancelAdminRefund(refundId);
        setActionMessage(
          result?.message || successMessage,
        );
      }

      await payment.reload();
    } catch (error) {
      setActionError(
        getErrorMessage(error, "Unable to complete the refund action."),
      );
      await payment.reload();
    } finally {
      setBusyAction("");
    }
  }

  if (payment.status === "loading") {
    return <Spinner label="Loading payment details…" />;
  }

  if (payment.status === "error") {
    return (
      <>
        <Link to="/admin/customer-payments" className="back-link">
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
  const refunds = p.refunds || [];

  const reservedRefundAmount = refunds
    .filter((refund) =>
      RESERVED_REFUND_STATUSES.has(refund.status),
    )
    .reduce(
      (total, refund) => total + Number(refund.amount || 0),
      0,
    );

  const remainingRefundableAmount = Math.max(
    0,
    Number(p.amount || 0) - reservedRefundAmount,
  );

  const canRequestRefund =
    ["captured", "partially_refunded"].includes(p.status) &&
    remainingRefundableAmount > 0;

  const isBusy = Boolean(busyAction);

  return (
    <>
      <p className="muted">
        <Link to="/admin/customer-payments" className="back-link">
          Customer Payments
        </Link>
        {" / "}Payment #{p.id}
      </p>

      <div
        className="page-head row"
        style={{ justifyContent: "space-between" }}
      >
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

      <div className="panel">
        <div className="panel__head">
          <h2>Payment overview</h2>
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

      {p.method === "cash" && p.status === "pending" && (
        <div className="panel">
          <h2>Cash payment confirmation</h2>

          <p className="muted">
            Confirm this only after Joli has actually received the cash.
          </p>

          <label>
            Cash receipt reference (optional)
            <input
              type="text"
              maxLength={100}
              value={receiptReference}
              onChange={(event) =>
                setReceiptReference(event.target.value)
              }
              placeholder="Enter receipt or transaction reference"
              disabled={isBusy}
            />
          </label>

          <button
            type="button"
            className="btn btn--primary"
            onClick={handleConfirmCashPayment}
            disabled={isBusy}
          >
            {busyAction === "cash-payment"
              ? "Confirming..."
              : "Confirm cash received"}
          </button>
        </div>
      )}

      {canRequestRefund && (
        <div className="panel">
          <h2>Create refund request</h2>

          <p className="muted">
            Remaining refundable payment amount:{" "}
            <strong>
              {money(remainingRefundableAmount, p.currency)}
            </strong>
          </p>

          <p className="muted">
            Requested, processing, and successful refunds are included
            in the reserved amount. Enter the service and tax portions
            separately. The server validates both against the invoice.
          </p>

          <form onSubmit={handleCreateRefund}>
            <div className="payout-form-grid">
              <label>
                Service refund amount
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={serviceAmount}
                  onChange={(event) =>
                    setServiceAmount(event.target.value)
                  }
                  required
                  disabled={isBusy || refundRequestLocked}
                />
              </label>

              <label>
                Tax refund amount
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={taxAmount}
                  onChange={(event) =>
                    setTaxAmount(event.target.value)
                  }
                  required
                  disabled={isBusy || refundRequestLocked}
                />
              </label>
            </div>

            <label>
              Refund reason
              <textarea
                rows={3}
                maxLength={2000}
                value={refundReason}
                onChange={(event) =>
                  setRefundReason(event.target.value)
                }
                required
                disabled={isBusy || refundRequestLocked}
                placeholder="Explain why this refund is being issued"
              />
            </label>

            {refundRequestLocked && (
              <p className="muted">
                The previous request outcome is uncertain. Retry with
                the same details to avoid creating a duplicate request.
              </p>
            )}

            <button
              type="submit"
              className="btn btn--primary"
              disabled={isBusy}
            >
              {busyAction === "create-refund"
                ? "Submitting..."
                : refundRequestLocked
                  ? "Retry same refund request"
                  : "Create refund request"}
            </button>
          </form>
        </div>
      )}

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
              <Fact label="Gateway">
                {p.method === "razorpay" ? "Razorpay" : "Cash"}
              </Fact>
              <Fact label="Razorpay order ID">{p.gateway_order_id}</Fact>
              <Fact label="Razorpay payment ID">{p.gateway_payment_id}</Fact>
              <Fact label="Cash receipt reference">
                {p.cash_receipt_reference}
              </Fact>
              <Fact label="Cash confirmed at">
                {formatDateTime(p.cash_confirmed_at)}
              </Fact>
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

            <p className="muted">
              Reserved refund amount:{" "}
              {money(reservedRefundAmount, p.currency)}
            </p>

            {!refunds.length ? (
              <p className="muted">No refunds recorded.</p>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Refund</th>
                      <th>Service</th>
                      <th>Tax</th>
                      <th>Total</th>
                      <th>Status</th>
                      <th>Reason</th>
                      <th>Created</th>
                      <th>Actions</th>
                    </tr>
                  </thead>

                  <tbody>
                    {refunds.map((refund) => {
                      const isRequested =
                        refund.status === "requested";
                      const isProcessing =
                        refund.status === "processing";

                      const canProcessRazorpay =
                        p.method === "razorpay" &&
                        (isRequested || isProcessing);

                      const canConfirmCash =
                        p.method === "cash" && isRequested;

                      const canCancel = isRequested;

                      return (
                        <tr key={refund.id}>
                          <td>#{refund.id}</td>
                          <td>
                            {money(refund.service_amount, refund.currency)}
                          </td>
                          <td>
                            {money(refund.tax_amount, refund.currency)}
                          </td>
                          <td>
                            {money(refund.amount, refund.currency)}
                          </td>
                          <td>
                            <StatusBadge
                              table={REFUND_STATUS}
                              value={refund.status}
                            />
                          </td>
                          <td>{refund.reason}</td>
                          <td>{formatDateTime(refund.created_at)}</td>
                          <td>
                            <div className="row" style={{ gap: 8 }}>
                              {canProcessRazorpay && (
                                <button
                                  type="button"
                                  className="btn btn--primary"
                                  disabled={isBusy}
                                  onClick={() =>
                                    runRefundAction(
                                      "process",
                                      refund.id,
                                      "Razorpay refund status checked.",
                                    )
                                  }
                                >
                                  {busyAction === `process-${refund.id}`
                                    ? "Checking..."
                                    : isProcessing
                                      ? "Retry / check"
                                      : "Process Razorpay refund"}
                                </button>
                              )}

                              {canConfirmCash && (
                                <button
                                  type="button"
                                  className="btn btn--primary"
                                  disabled={isBusy}
                                  onClick={() =>
                                    runRefundAction(
                                      "cash-confirm",
                                      refund.id,
                                      "Cash refund confirmed.",
                                    )
                                  }
                                >
                                  {busyAction === `cash-confirm-${refund.id}`
                                    ? "Confirming..."
                                    : "Confirm cash returned"}
                                </button>
                              )}

                              {canCancel && (
                                <button
                                  type="button"
                                  className="btn btn--ghost"
                                  disabled={isBusy}
                                  onClick={() => {
                                    if (
                                      window.confirm(
                                        "Cancel this refund request? This releases its reserved amount.",
                                      )
                                    ) {
                                      runRefundAction(
                                        "cancel",
                                        refund.id,
                                        "Refund request cancelled.",
                                      );
                                    }
                                  }}
                                >
                                  {busyAction === `cancel-${refund.id}`
                                    ? "Cancelling..."
                                    : "Cancel request"}
                                </button>
                              )}

                              {!canProcessRazorpay &&
                                !canConfirmCash &&
                                !canCancel && "—"}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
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
