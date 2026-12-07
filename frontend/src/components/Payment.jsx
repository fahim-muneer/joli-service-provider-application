
import { useCallback, useEffect, useState } from "react";
import { getProviderFinancialOverview } from "../../api/providerPayments";
import Button from "../../components/Button";
import ErrorMessage from "../../components/ErrorMessage";
import Spinner from "../../components/Spinner";
import { getErrorMessage } from "../../utils/errors";
import "../../styles/provider-payment.css";

function formatMoney(value, currency = "INR") {
  const amount = Number(value);

  if (!Number.isFinite(amount)) return "Not available";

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

function formatDate(value) {
  if (!value) return "Not available";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) return "Not available";

  return new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function formatLabel(value) {
  if (!value) return "Unknown";

  return String(value)
    .split("_")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

function Status({ value }) {
  const status = String(value || "unknown").toLowerCase();

  const tone =
    ["paid", "available"].includes(status)
      ? "success"
      : ["failed", "reversed", "on_hold"].includes(status)
        ? "danger"
        : ["processing", "pending", "partially_paid", "draft"].includes(status)
          ? "warning"
          : "neutral";

  return (
    <span className={`provider-payment-status provider-payment-status--${tone}`}>
      {formatLabel(status)}
    </span>
  );
}

function SummaryCard({ title, value, description }) {
  return (
    <article className="provider-payment-summary-card">
      <span>{title}</span>
      <strong>{value}</strong>
      <small>{description}</small>
    </article>
  );
}

function EmptyState({ children }) {
  return <p className="provider-payment-empty">{children}</p>;
}

export default function ProviderPayment() {
  const [financialData, setFinancialData] = useState({
    summary: { currencies: [] },
    earnings: [],
    payouts: [],
    balance_transactions: [],
  });

  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");

  const loadFinancialData = useCallback(async (showLoading = false) => {
    if (showLoading) setRefreshing(true);

    setError("");

    try {
      const data = await getProviderFinancialOverview();

      setFinancialData({
        summary: {
          currencies: Array.isArray(data?.summary?.currencies)
            ? data.summary.currencies
            : [],
        },
        earnings: Array.isArray(data?.earnings) ? data.earnings : [],
        payouts: Array.isArray(data?.payouts) ? data.payouts : [],
        balance_transactions: Array.isArray(data?.balance_transactions)
          ? data.balance_transactions
          : [],
      });
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    Promise.resolve().then(() => loadFinancialData());
  }, [loadFinancialData]);

  if (loading) {
    return <Spinner label="Loading your payment information…" />;
  }

  const currencies = financialData.summary.currencies;

  return (
    <section className="provider-payment-page">
      <div className="provider-payment-heading">
        <div>
          <h2>Payment overview</h2>
          <p>
            Track your service earnings, available payouts, completed transfers,
            and account recoveries.
          </p>
        </div>

        <Button
          variant="ghost"
          disabled={refreshing}
          onClick={() => loadFinancialData(true)}
        >
          {refreshing ? "Refreshing…" : "Refresh"}
        </Button>
      </div>

      {error && (
        <ErrorMessage
          message={error}
          onRetry={() => loadFinancialData(true)}
        />
      )}

      <div className="provider-payment-notice">
        <strong>About provider payments</strong>
        <p>
          Payouts are processed and confirmed by Joli administrators.
          Amounts under processing are not counted as completed transfers.
        </p>
      </div>

      <section className="provider-payment-section">
        <div className="provider-payment-section__heading">
          <div>
            <h3>Financial summary</h3>
            <p>All-time figures grouped by currency.</p>
          </div>
        </div>

        {currencies.length === 0 ? (
          <EmptyState>
            No financial records are available yet. Your earnings will appear
            here after eligible bookings are completed and invoiced.
          </EmptyState>
        ) : (
          <div className="provider-payment-currency-list">
            {currencies.map((item) => (
              <article
                className="provider-payment-currency"
                key={item.currency}
              >
                <div className="provider-payment-currency__heading">
                  <h4>{item.currency} account</h4>
                  <span>{item.currency}</span>
                </div>

                <div className="provider-payment-summary-grid">
                  <SummaryCard
                    title="Total earnings"
                    value={formatMoney(item.total_earnings, item.currency)}
                    description="Recognized provider entitlement, including amounts not yet eligible for payout."
                  />

                  <SummaryCard
                    title="Available for payout"
                    value={formatMoney(item.available_for_payout, item.currency)}
                    description="Eligible amount after active payout reservations."
                  />

                  <SummaryCard
                    title="Reserved for payout"
                    value={formatMoney(item.reserved_for_payout, item.currency)}
                    description="Allocated to draft or processing payouts."
                  />

                  <SummaryCard
                    title="Paid out"
                    value={formatMoney(item.paid_out, item.currency)}
                    description="Confirmed transfers to you."
                  />

                  <SummaryCard
                    title="Outstanding recovery"
                    value={formatMoney(item.outstanding_recovery, item.currency)}
                    description="Unsettled recovery balance."
                  />

                  <SummaryCard
                    title="Recovered"
                    value={formatMoney(item.recovered, item.currency)}
                    description="Recovery deductions already settled."
                  />
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="provider-payment-section">
        <div className="provider-payment-section__heading">
          <div>
            <h3>Earnings history</h3>
            <p>Your latest 50 earning records.</p>
          </div>
        </div>

        {financialData.earnings.length === 0 ? (
          <EmptyState>No earnings have been recorded yet.</EmptyState>
        ) : (
          <div className="provider-payment-table-wrap">
            <table className="provider-payment-table">
              <thead>
                <tr>
                  <th>Booking</th>
                  <th>Provider amount</th>
                  <th>Paid</th>
                  <th>Remaining</th>
                  <th>Status</th>
                  <th>Date</th>
                </tr>
              </thead>

              <tbody>
                {financialData.earnings.map((earning) => (
                  <tr key={earning.id}>
                    <td>
                      #{earning.booking_id ?? "—"}
                      <small>Invoice #{earning.invoice_id ?? "—"}</small>
                    </td>
                    <td>
                      {formatMoney(
                        earning.provider_net_amount,
                        earning.currency,
                      )}
                    </td>
                    <td>
                      {formatMoney(earning.paid_amount, earning.currency)}
                    </td>
                    <td>
                      {formatMoney(
                        earning.remaining_payout_amount,
                        earning.currency,
                      )}
                    </td>
                    <td>
                      <Status value={earning.status} />
                    </td>
                    <td>{formatDate(earning.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="provider-payment-section">
        <div className="provider-payment-section__heading">
          <div>
            <h3>Payout history</h3>
            <p>Your latest 50 payout records.</p>
          </div>
        </div>

        {financialData.payouts.length === 0 ? (
          <EmptyState>
            No payouts have been created for your account yet.
          </EmptyState>
        ) : (
          <div className="provider-payment-table-wrap">
            <table className="provider-payment-table">
              <thead>
                <tr>
                  <th>Reference</th>
                  <th>Amount</th>
                  <th>Method</th>
                  <th>Status</th>
                  <th>Payment reference</th>
                  <th>Processed</th>
                </tr>
              </thead>

              <tbody>
                {financialData.payouts.map((payout) => (
                  <tr key={payout.id}>
                    <td>{payout.reference || `Payout #${payout.id}`}</td>
                    <td>{formatMoney(payout.amount, payout.currency)}</td>
                    <td>{formatLabel(payout.method)}</td>
                    <td>
                      <Status value={payout.status} />
                    </td>
                    <td>{payout.payment_reference || "—"}</td>
                    <td>{formatDate(payout.processed_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="provider-payment-section">
        <div className="provider-payment-section__heading">
          <div>
            <h3>Balance transactions</h3>
            <p>Your latest 50 recovery and balance entries.</p>
          </div>
        </div>

        {financialData.balance_transactions.length === 0 ? (
          <EmptyState>
            No balance transactions have been recorded.
          </EmptyState>
        ) : (
          <div className="provider-payment-table-wrap">
            <table className="provider-payment-table">
              <thead>
                <tr>
                  <th>Type</th>
                  <th>Amount</th>
                  <th>Description</th>
                  <th>Date</th>
                </tr>
              </thead>

              <tbody>
                {financialData.balance_transactions.map((transaction) => (
                  <tr key={transaction.id}>
                    <td>
                      <Status value={transaction.direction} />
                    </td>
                    <td>
                      {formatMoney(transaction.amount, transaction.currency)}
                    </td>
                    <td>{transaction.description || "—"}</td>
                    <td>{formatDate(transaction.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </section>
  );
}
