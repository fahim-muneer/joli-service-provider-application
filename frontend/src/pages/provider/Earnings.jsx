import { useCallback, useEffect, useState } from "react";
import { getProviderFinancialOverview } from "../../api/providerPayments";
import Button from "../../components/Button";
import ErrorMessage from "../../components/ErrorMessage";
import Spinner from "../../components/Spinner";
import { getErrorMessage } from "../../utils/errors";
import "../../styles/provider-earnings.css";

const money = (value, currency = "INR") => {
  const amount = Number(value);
  if (!Number.isFinite(amount)) return "—";
  return new Intl.NumberFormat("en-IN", {
    style: "currency", currency, maximumFractionDigits: 2,
  }).format(amount);
};

const date = (value) => value
  ? new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short" }).format(new Date(value))
  : "—";

const label = (value) => String(value || "unknown")
  .replaceAll("_", " ")
  .replace(/\b\w/g, (letter) => letter.toUpperCase());

function Metric({ title, value, note }) {
  return <article className="provider-earnings-metric">
    <span>{title}</span><strong>{value}</strong><small>{note}</small>
  </article>;
}

function EarningDetails({ earning }) {
  const rows = [
    ["Approved service amount", earning.approved_service_amount],
    ["Refunded service amount", earning.refunded_service_amount],
    ["Commissionable amount", earning.commissionable_amount],
    ["Commission rate", earning.commission_rate == null ? "—" : `${earning.commission_rate}%`],
    ["Joli commission", earning.commission_amount],
    ["Your net earning", earning.provider_net_amount],
    ["Successfully paid to you", earning.paid_amount],
    ["Settled through recovery", earning.recovered_amount],
    ["Remaining entitlement", earning.remaining_payout_amount],
  ];
  return <details className="provider-earning-detail">
    <summary>
      <span>Booking #{earning.booking_id} · Invoice #{earning.invoice_id}</span>
      <strong>{money(earning.provider_net_amount, earning.currency)}</strong>
    </summary>
    <div className="provider-earning-detail__grid">
      {rows.map(([name, value]) => (
        <div key={name}><span>{name}</span><strong>
          {name === "Commission rate" ? value : money(value, earning.currency)}
        </strong></div>
      ))}
      <div><span>Status</span><strong>{label(earning.status)}</strong></div>
      <div><span>Approved</span><strong>{date(earning.approved_at)}</strong></div>
      <div><span>Available from</span><strong>{date(earning.available_at)}</strong></div>
      <div><span>Recorded</span><strong>{date(earning.created_at)}</strong></div>
    </div>
  </details>;
}

export default function ProviderEarnings() {
  const [data, setData] = useState({ currencies: [], earnings: [] });
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async (refresh = false) => {
    if (refresh) setRefreshing(true);
    setError("");
    try {
      const response = await getProviderFinancialOverview();
      setData({
        currencies: response?.summary?.currencies ?? [],
        earnings: response?.earnings ?? [],
      });
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  if (loading) return <Spinner label="Loading your earnings…" />;

  return <section className="provider-earnings-page">
    <header className="provider-earnings-heading">
      <div><h2>Your earnings</h2>
        <p>See how each completed and approved service contributes to your provider balance.</p>
      </div>
      <Button variant="ghost" disabled={refreshing} onClick={() => load(true)}>
        {refreshing ? "Refreshing…" : "Refresh"}
      </Button>
    </header>

    {error && <ErrorMessage message={error} onRetry={() => load(true)} />}

    <div className="provider-earnings-notice">
      Payouts are managed by Joli administrators. An earning is not a completed bank transfer;
      only confirmed payouts count as money paid to you.
    </div>

    {data.currencies.length === 0 ? (
      <p className="provider-earnings-empty">No earnings have been recorded yet. Eligible earnings will appear after a booking is completed, approved and invoiced.</p>
    ) : data.currencies.map((item) => <section className="provider-earnings-currency" key={item.currency}>
      <h3>{item.currency} summary</h3>
      <div className="provider-earnings-metrics">
        <Metric title="Total net earnings" value={money(item.total_earnings, item.currency)} note="Your entitlement after Joli commission." />
        <Metric title="Available for payout" value={money(item.available_for_payout, item.currency)} note="Eligible balance not reserved for a payout." />
        <Metric title="Reserved for payout" value={money(item.reserved_for_payout, item.currency)} note="Allocated to draft or processing payouts." />
        <Metric title="Already paid" value={money(item.paid_out, item.currency)} note="Confirmed transfers to you." />
        <Metric title="Outstanding recovery" value={money(item.outstanding_recovery, item.currency)} note="Refund-related amount still to be recovered." />
        <Metric title="Recovered" value={money(item.recovered, item.currency)} note="Amount settled through recovery deductions." />
      </div>
    </section>)}

    <section className="provider-earnings-history">
      <div><h3>Earning breakdown</h3><p>Latest 50 earning records, with the commission and payout calculation for each booking.</p></div>
      {data.earnings.length ? data.earnings.map((earning) => (
        <EarningDetails key={earning.id} earning={earning} />
      )) : <p className="provider-earnings-empty">No individual earning records are available yet.</p>}
    </section>
  </section>;
}
