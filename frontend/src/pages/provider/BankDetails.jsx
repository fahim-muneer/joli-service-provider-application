
import { useState } from "react";
import {
  listMyPayoutDestinations,
  submitMyPayoutDestination,
} from "../../api/provider";
import AccountCard from "../../components/portal/AccountCard";
import Button from "../../components/Button";
import ErrorMessage from "../../components/ErrorMessage";
import Spinner from "../../components/Spinner";
import { useLoad } from "../../hooks";
import { getErrorMessage } from "../../utils/errors";
import { formatDate } from "../../utils/status";

const INITIAL_FORM = {
  method: "bank_transfer",
  account_holder_name: "",
  bank_name: "",
  account_number: "",
  ifsc_code: "",
  upi_id: "",
};

const STATUS_LABELS = {
  pending: "Pending review",
  approved: "Approved",
  rejected: "Rejected",
  superseded: "Replaced by a newer account",
};

export default function BankDetails() {
  const destinations = useLoad(listMyPayoutDestinations);

  const [form, setForm] = useState(INITIAL_FORM);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  function update(field, value) {
    setForm((current) => ({ ...current, [field]: value }));
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setBusy(true);

    const payload =
      form.method === "bank_transfer"
        ? {
            method: form.method,
            account_holder_name: form.account_holder_name.trim(),
            bank_name: form.bank_name.trim(),
            account_number: form.account_number.trim(),
            ifsc_code: form.ifsc_code.trim().toUpperCase(),
          }
        : {
            method: form.method,
            upi_id: form.upi_id.trim(),
          };

    try {
      const created = await submitMyPayoutDestination(payload);

      destinations.setData([created, ...(destinations.data || [])]);
      setForm(INITIAL_FORM);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AccountCard>
      <h2 className="section-title">Payout details</h2>

      <p className="muted">
        Submit the bank account or UPI ID where you want to receive your
        earnings. An administrator must review and approve the details
        before they can be used for payouts.
      </p>

      <form className="form" onSubmit={handleSubmit}>
        <label>
          Payout method
          <select
            value={form.method}
            onChange={(event) => update("method", event.target.value)}
            disabled={busy}
          >
            <option value="bank_transfer">Bank transfer</option>
            <option value="upi">UPI</option>
          </select>
        </label>

        {form.method === "bank_transfer" ? (
          <>
            <label>
              Account holder name
              <input
                type="text"
                autoComplete="name"
                maxLength={150}
                required
                value={form.account_holder_name}
                onChange={(event) =>
                  update("account_holder_name", event.target.value)
                }
              />
            </label>

            <label>
              Bank name
              <input
                type="text"
                maxLength={150}
                required
                value={form.bank_name}
                onChange={(event) => update("bank_name", event.target.value)}
              />
            </label>

            <label>
              Account number
              <input
                type="text"
                inputMode="numeric"
                autoComplete="off"
                minLength={8}
                maxLength={18}
                pattern="[0-9]{8,18}"
                required
                value={form.account_number}
                onChange={(event) =>
                  update("account_number", event.target.value)
                }
              />
            </label>

            <label>
              IFSC code
              <input
                type="text"
                autoComplete="off"
                maxLength={11}
                minLength={11}
                pattern="[A-Za-z]{4}0[A-Za-z0-9]{6}"
                required
                value={form.ifsc_code}
                onChange={(event) =>
                  update("ifsc_code", event.target.value.toUpperCase())
                }
              />
            </label>
          </>
        ) : (
          <label>
            UPI ID
            <input
              type="text"
              autoComplete="off"
              maxLength={320}
              required
              placeholder="example@bank"
              value={form.upi_id}
              onChange={(event) => update("upi_id", event.target.value)}
            />
          </label>
        )}

        <ErrorMessage message={error} />

        <Button type="submit" disabled={busy}>
          {busy ? "Submitting…" : "Submit for review"}
        </Button>
      </form>

      <h2 className="section-title">Submitted payout details</h2>

      {destinations.status === "loading" && <Spinner />}

      {destinations.status === "error" && (
        <ErrorMessage
          message={destinations.error}
          onRetry={destinations.reload}
        />
      )}

      {destinations.status === "ready" &&
        destinations.data.length === 0 && (
          <p className="empty">You haven't submitted payout details yet.</p>
        )}

      {destinations.status === "ready" &&
        destinations.data.length > 0 && (
          <ul className="rows">
            {destinations.data.map((destination) => (
              <li className="row" key={destination.id}>
                <div>
                  <strong>
                    {destination.method === "bank_transfer"
                      ? "Bank transfer"
                      : "UPI"}
                  </strong>

                  {destination.method === "bank_transfer" ? (
                    <div className="muted">
                      {destination.bank_name} · {destination.account_holder_name}
                      <br />
                      Account: {destination.masked_account_number}
                      <br />
                      IFSC: {destination.ifsc_code}
                    </div>
                  ) : (
                    <div className="muted">
                      UPI: {destination.masked_upi_id}
                    </div>
                  )}

                  <div className="muted">
                    Submitted: {formatDate(destination.submitted_at)}
                  </div>

                  {destination.reviewed_at && (
                    <div className="muted">
                      Reviewed: {formatDate(destination.reviewed_at)}
                    </div>
                  )}

                  {destination.status === "rejected" &&
                    destination.rejection_reason && (
                      <div className="alert alert--error">
                        Rejection reason: {destination.rejection_reason}
                      </div>
                    )}
                </div>

                <strong>
                  {STATUS_LABELS[destination.status] || destination.status}
                </strong>
              </li>
            ))}
          </ul>
        )}
    </AccountCard>
  );
}
