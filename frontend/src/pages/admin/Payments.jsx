
import { useCallback, useEffect, useState } from "react";
import {
  cancelAdminPayout,
  confirmAdminPayout,
  createAdminPayout,
  failAdminPayout,
  getAdminPayout,
  getAdminPayoutEligibility,
  listAdminPayouts,
  listProviders,
  processAdminPayout,
} from "../../api/admin";
import Button from "../../components/Button";
import ErrorMessage from "../../components/ErrorMessage";
import Spinner from "../../components/Spinner";
import StatusBadge from "../../components/StatusBadge";

const TABS = [
  ["", "All"],
  ["draft", "Draft"],
  ["processing", "Processing"],
  ["paid", "Paid"],
  ["failed", "Failed"],
  ["cancelled", "Cancelled"],
];

const PAYOUT_STATUS = {
  draft: { label: "Draft", tone: "muted" },
  processing: { label: "Processing", tone: "info" },
  paid: { label: "Paid", tone: "ok" },
  failed: { label: "Failed", tone: "bad" },
  cancelled: { label: "Cancelled", tone: "muted" },
};

const money = (amount, currency = "INR") =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency,
    maximumFractionDigits: 2,
  }).format(Number(amount || 0));

const dateTime = (value) =>
  value
    ? new Date(value).toLocaleString("en-IN", {
        day: "numeric",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "—";

const errorText = (error) => {
  const data = error.response?.data;

  if (typeof data === "string") return data;
  if (data?.detail) return data.detail;
  if (data?.message) return data.message;

  if (data && typeof data === "object") {
    return Object.entries(data)
      .map(([key, value]) => {
        const message = Array.isArray(value) ? value.join(", ") : value;
        return `${key}: ${message}`;
      })
      .join(" | ");
  }

  return "Something went wrong. Please try again.";
};

export default function AdminPayments() {
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [payouts, setPayouts] = useState(null);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState("");

  const [providers, setProviders] = useState([]);
  const [providersError, setProvidersError] = useState("");

  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const [showCreate, setShowCreate] = useState(false);
  const [providerId, setProviderId] = useState("");
  const [currency, setCurrency] = useState("INR");
  const [method, setMethod] = useState("bank_transfer");
  const [note, setNote] = useState("");

  const [eligibility, setEligibility] = useState(null);
  const [eligibilityLoading, setEligibilityLoading] = useState(false);
  const [eligibilityError, setEligibilityError] = useState("");

  const [earningAmounts, setEarningAmounts] = useState({});
  const [recoveryAmounts, setRecoveryAmounts] = useState({});
  const [recoveryEarnings, setRecoveryEarnings] = useState({});

  const [submitting, setSubmitting] = useState(false);
  const [actionError, setActionError] = useState("");
  const [actionMessage, setActionMessage] = useState("");

  const loadPayouts = useCallback(async () => {
    try {
        const result = await listAdminPayouts({
        status,
        page,
        pageSize: 20,
        });

        setPayouts(result);
        setPageError("");
    } catch (error) {
        setPageError(errorText(error));
    } finally {
        setLoading(false);
    }
    }, [status, page]);

  useEffect(() => {
    let active = true;

    const fetchPayouts = async () => {
      try {
        const result = await listAdminPayouts({
          status,
          page,
          pageSize: 20,
        });

        if (active) {
          setPayouts(result);
          setPageError("");
        }
      } catch (error) {
        if (active) {
          setPageError(errorText(error));
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    };

    fetchPayouts();

    return () => {
      active = false;
    };
  }, [status, page]);

  useEffect(() => {
    let active = true;

    listProviders({ status: "approved", pageSize: 100 })
      .then((result) => {
        if (active) setProviders(result.results || []);
      })
      .catch((error) => {
        if (active) setProvidersError(errorText(error));
      });

    return () => {
      active = false;
    };
  }, []);

  const loadDetail = async (id) => {
    setSelectedId(id);
    setDetail(null);
    setDetailLoading(true);
    setActionError("");
    setActionMessage("");

    try {
      const result = await getAdminPayout(id);
      setDetail(result);
    } catch (error) {
      setActionError(errorText(error));
    } finally {
      setDetailLoading(false);
    }
  };

  const loadEligibility = async (id, selectedCurrency = currency) => {
    if (!id) {
      setEligibility(null);
      return;
    }

    setEligibilityLoading(true);
    setEligibilityError("");
    setEligibility(null);
    setEarningAmounts({});
    setRecoveryAmounts({});
    setRecoveryEarnings({});

    try {
      const result = await getAdminPayoutEligibility(id, selectedCurrency);

      setEligibility(result);

      const initialAmounts = {};
      result.earnings.forEach((earning) => {
        initialAmounts[earning.earning_id] = earning.available_amount;
      });
      setEarningAmounts(initialAmounts);

      const initialRecoveryEarnings = {};
      result.recoveries.forEach((recovery) => {
        initialRecoveryEarnings[recovery.debit_transaction_id] =
          result.earnings[0]?.earning_id?.toString() || "";
      });
      setRecoveryEarnings(initialRecoveryEarnings);
    } catch (error) {
      setEligibilityError(errorText(error));
    } finally {
      setEligibilityLoading(false);
    }
  };

  const openCreate = () => {
    setShowCreate(true);
    setActionError("");
    setActionMessage("");
    setProviderId("");
    setCurrency("INR");
    setEligibility(null);
    setEarningAmounts({});
    setRecoveryAmounts({});
    setRecoveryEarnings({});
  };

  const closeCreate = () => {
    if (submitting) return;
    setShowCreate(false);
    setEligibility(null);
  };

  const changeProvider = (value) => {
    setProviderId(value);
    setEligibility(null);
    setEarningAmounts({});
    setRecoveryAmounts({});
    setRecoveryEarnings({});

    if (value) loadEligibility(value, currency);
  };

  const changeCurrency = (value) => {
    setCurrency(value.toUpperCase());
    if (providerId) loadEligibility(providerId, value.toUpperCase());
  };

  const createDraft = async (event) => {
    event.preventDefault();
    setActionError("");
    setActionMessage("");

    const earningAllocations = Object.entries(earningAmounts)
      .filter(([, amount]) => Number(amount) > 0)
      .map(([earningId, amount]) => ({
        earning_id: Number(earningId),
        amount: String(amount),
      }));

    const recoveryAllocations = Object.entries(recoveryAmounts)
      .filter(([, amount]) => Number(amount) > 0)
      .map(([debitId, amount]) => ({
        debit_transaction_id: Number(debitId),
        earning_id: Number(recoveryEarnings[debitId]),
        amount: String(amount),
      }));

    if (!earningAllocations.length) {
      setActionError("Select at least one earning allocation.");
      return;
    }

    if (
      recoveryAllocations.some(
        (item) => !item.earning_id || !Number.isFinite(item.earning_id),
      )
    ) {
      setActionError("Choose an earning for each recovery allocation.");
      return;
    }

    setSubmitting(true);

    try {
      const result = await createAdminPayout({
        provider_id: Number(providerId),
        currency,
        method,
        earning_allocations: earningAllocations,
        recovery_allocations: recoveryAllocations,
        transaction_note: note.trim(),
      });

      setShowCreate(false);
      setActionMessage(`Payout draft #${result.id} created successfully.`);
      setSelectedId(result.id);
      await loadPayouts();
      await loadDetail(result.id);
    } catch (error) {
      setActionError(errorText(error));
    } finally {
      setSubmitting(false);
    }
  };

  const runAction = async (action, successMessage) => {
    if (!selectedId) return;

    setSubmitting(true);
    setActionError("");
    setActionMessage("");

    try {
      await action();
      setActionMessage(successMessage);
      await loadPayouts();

      const updated = await getAdminPayout(selectedId);
      setDetail(updated);
    } catch (error) {
      setActionError(errorText(error));
    } finally {
      setSubmitting(false);
    }
  };

  const startProcessing = () =>
    runAction(
      () => processAdminPayout(selectedId),
      "Payout moved to processing.",
    );

  const confirmPayment = () => {
    const reference = window.prompt(
      "Enter the bank transfer or UPI transaction reference:",
    );

    if (!reference?.trim()) return;

    if (
      !window.confirm(
        "Confirm that the external payment has actually been transferred to the provider?",
      )
    ) {
      return;
    }

    runAction(
      () => confirmAdminPayout(selectedId, reference.trim()),
      "Payout payment confirmed successfully.",
    );
  };

  const failPayment = () => {
    const reason = window.prompt("Enter the reason for payout failure:");
    if (!reason?.trim()) return;

    runAction(
      () => failAdminPayout(selectedId, reason.trim()),
      "Payout marked as failed.",
    );
  };

  const cancelPayment = () => {
    if (!window.confirm("Cancel this payout?")) return;

    runAction(
      () => cancelAdminPayout(selectedId),
      "Payout cancelled.",
    );
  };

  const availableEarnings = eligibility?.earnings || [];
  const availableRecoveries = eligibility?.recoveries || [];

  const selectedGross = Object.values(earningAmounts).reduce(
    (total, amount) => total + Math.max(Number(amount) || 0, 0),
    0,
  );

  const selectedRecovery = Object.values(recoveryAmounts).reduce(
    (total, amount) => total + Math.max(Number(amount) || 0, 0),
    0,
  );

  const estimatedTransfer = Math.max(selectedGross - selectedRecovery, 0);

  return (
    <>
      <div className="page-head">
        <div className="panel__head">
          <div>
            <h1>Collections &amp; Payouts</h1>
            <p>Manage provider earnings, payout drafts and transfer records.</p>
          </div>
          <Button onClick={openCreate}>Create payout</Button>
        </div>
      </div>

      {actionMessage && (
        <div className="notice" role="status">{actionMessage}</div>
      )}

      {actionError && (
        <div className="alert--error" role="alert">
          <span>{actionError}</span>
          <button type="button" onClick={() => setActionError("")}>
            Dismiss
          </button>
        </div>
      )}

      <div className="tabs" role="tablist" aria-label="Payout status">
        {TABS.map(([value, label]) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={status === value}
            className={`tab ${status === value ? "tab--on" : ""}`}
            onClick={() => {
              setStatus(value);
              setPage(1);
            }}
          >
            {label}
          </button>
        ))}
      </div>

      {loading && <Spinner label="Loading payouts…" />}

      {!loading && pageError && (
        <ErrorMessage message={pageError} onRetry={loadPayouts} />
      )}

      {!loading && !pageError && payouts?.results?.length === 0 && (
        <p className="empty">No payouts found for this status.</p>
      )}

      {!loading && !pageError && payouts?.results?.length > 0 && (
        <>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Payout</th>
                  <th>Provider</th>
                  <th>Amount</th>
                  <th>Method</th>
                  <th>Status</th>
                  <th>Created</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {payouts.results.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <strong>{item.reference || `Draft #${item.id}`}</strong>
                    </td>
                    <td>Provider #{item.provider_id}</td>
                    <td>{money(item.amount, item.currency)}</td>
                    <td>{item.method.replaceAll("_", " ")}</td>
                    <td>
                      <StatusBadge table={PAYOUT_STATUS} value={item.status} />
                    </td>
                    <td>{dateTime(item.created_at)}</td>
                    <td>
                      <Button
                        variant="ghost"
                        size="small"
                        onClick={() => loadDetail(item.id)}
                      >
                        View
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {(payouts.previous || payouts.next) && (
            <div className="pager">
              <Button
                size="small"
                variant="ghost"
                disabled={!payouts.previous}
                onClick={() => setPage((value) => value - 1)}
              >
                Previous
              </Button>
              <span>Page {page}</span>
              <Button
                size="small"
                variant="ghost"
                disabled={!payouts.next}
                onClick={() => setPage((value) => value + 1)}
              >
                Next
              </Button>
            </div>
          )}
        </>
      )}

      {selectedId && (
        <section className="panel payout-detail">
          <div className="panel__head">
            <h2>Payout details — #{selectedId}</h2>
            <Button
              variant="ghost"
              size="small"
              onClick={() => {
                setSelectedId(null);
                setDetail(null);
                setActionMessage("");
                setActionError("");
              }}
            >
              Close
            </Button>
          </div>

          {detailLoading && <Spinner label="Loading payout details…" />}

          {detail && (
            <>
              <div className="stats">
                <div className="stat">
                  <small>Transfer amount</small>
                  <strong>{money(detail.amount, detail.currency)}</strong>
                </div>
                <div className="stat">
                  <small>Status</small>
                  <strong>
                    <StatusBadge
                      table={PAYOUT_STATUS}
                      value={detail.status}
                    />
                  </strong>
                </div>
                <div className="stat">
                  <small>Payment method</small>
                  <strong>{detail.method.replaceAll("_", " ")}</strong>
                </div>
              </div>

              <p><strong>Provider:</strong> #{detail.provider_id}</p>
              <p><strong>Payment reference:</strong> {detail.payment_reference || "Not recorded"}</p>
              <p><strong>Internal reference:</strong> {detail.reference || "Not assigned yet"}</p>
              <p><strong>Created:</strong> {dateTime(detail.created_at)}</p>
              <p><strong>Processed:</strong> {dateTime(detail.processed_at)}</p>

              {detail.transaction_note && (
                <p><strong>Note:</strong> {detail.transaction_note}</p>
              )}

              {detail.failure_reason && (
                <p><strong>Failure reason:</strong> {detail.failure_reason}</p>
              )}

              <h3 className="section-title">Earning allocations</h3>
              {detail.items?.length ? (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Earning</th>
                        <th>Booking</th>
                        <th>Allocated amount</th>
                        <th>Current status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {detail.items.map((item) => (
                        <tr key={item.id}>
                          <td>#{item.earning_id}</td>
                          <td>#{item.booking_id}</td>
                          <td>{money(item.amount, detail.currency)}</td>
                          <td>{item.earning_status}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <p className="empty">No earning allocations.</p>}

              <h3 className="section-title">Recovery allocations</h3>
              {detail.recovery_items?.length ? (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Debit</th>
                        <th>Earning</th>
                        <th>Recovered amount</th>
                      </tr>
                    </thead>
                    <tbody>
                      {detail.recovery_items.map((item) => (
                        <tr key={item.id}>
                          <td>#{item.debit_transaction_id}</td>
                          <td>#{item.earning_id}</td>
                          <td>{money(item.amount, detail.currency)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <p className="empty">No recovery deductions.</p>}

              <div className="row payout-actions">
                {detail.status === "draft" && (
                  <>
                    <Button onClick={startProcessing} disabled={submitting}>
                      Move to processing
                    </Button>
                    <Button
                      variant="ghost"
                      onClick={cancelPayment}
                      disabled={submitting}
                    >
                      Cancel draft
                    </Button>
                  </>
                )}

                {detail.status === "processing" && (
                  <>
                    <Button onClick={confirmPayment} disabled={submitting}>
                      Confirm external payment
                    </Button>
                    <Button
                      variant="ghost"
                      onClick={failPayment}
                      disabled={submitting}
                    >
                      Mark failed
                    </Button>
                    <Button
                      variant="ghost"
                      onClick={cancelPayment}
                      disabled={submitting}
                    >
                      Cancel payout
                    </Button>
                  </>
                )}
              </div>
            </>
          )}
        </section>
      )}

      {showCreate && (
        <section className="panel payout-create">
          <div className="panel__head">
            <h2>Create provider payout</h2>
            <Button variant="ghost" size="small" onClick={closeCreate}>
              Close
            </Button>
          </div>

          <p className="muted">
            This creates a draft and reserves the selected balances. It does
            not transfer money to the provider.
          </p>

          {providersError && (
            <ErrorMessage message={providersError} />
          )}

          <form onSubmit={createDraft}>
            <div className="payout-form-grid">
              <label>
                Approved provider
                <select
                  value={providerId}
                  onChange={(event) => changeProvider(event.target.value)}
                  required
                >
                  <option value="">Select provider</option>
                  {providers.map((provider) => (
                    <option key={provider.id} value={provider.id}>
                      {provider.business_name || provider.full_name} — #{provider.id}
                    </option>
                  ))}
                </select>
              </label>

              <label>
                Currency
                <input
                  value={currency}
                  maxLength={3}
                  onChange={(event) => changeCurrency(event.target.value)}
                  required
                />
              </label>

              <label>
                Transfer method
                <select
                  value={method}
                  onChange={(event) => setMethod(event.target.value)}
                >
                  <option value="bank_transfer">Bank transfer</option>
                  <option value="upi">UPI</option>
                  <option value="other">Other</option>
                </select>
              </label>
            </div>

            {eligibilityLoading && (
              <Spinner label="Checking provider balances…" />
            )}

            {eligibilityError && (
              <ErrorMessage message={eligibilityError} />
            )}

            {eligibility && (
              <>
                <div className="notice">
                  <strong>{eligibility.provider.name}</strong>
                  <span> · Approved provider</span>
                  <br />
                  Available earnings:{" "}
                  <strong>
                    {money(
                      eligibility.summary.available_earnings,
                      eligibility.currency,
                    )}
                  </strong>
                  {" · "}
                  Outstanding recoveries:{" "}
                  <strong>
                    {money(
                      eligibility.summary.outstanding_recoveries,
                      eligibility.currency,
                    )}
                  </strong>
                </div>

                <h3 className="section-title">Select earning allocations</h3>

                {availableEarnings.length === 0 ? (
                  <p className="empty">
                    This provider has no available earnings for this currency.
                  </p>
                ) : (
                  <div className="table-wrap">
                    <table className="table">
                      <thead>
                        <tr>
                          <th>Earning</th>
                          <th>Booking</th>
                          <th>Available</th>
                          <th>Allocate</th>
                        </tr>
                      </thead>
                      <tbody>
                        {availableEarnings.map((earning) => (
                          <tr key={earning.earning_id}>
                            <td>#{earning.earning_id}</td>
                            <td>#{earning.booking_id}</td>
                            <td>
                              {money(earning.available_amount, currency)}
                            </td>
                            <td>
                              <input
                                type="number"
                                min="0"
                                max={earning.available_amount}
                                step="0.01"
                                value={earningAmounts[earning.earning_id] ?? ""}
                                onChange={(event) =>
                                  setEarningAmounts((current) => ({
                                    ...current,
                                    [earning.earning_id]: event.target.value,
                                  }))
                                }
                              />
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                <h3 className="section-title">Optional refund recovery</h3>
                <p className="muted">
                  A recovery reduces the actual transfer amount. Select the
                  earning against which each recovery should be settled.
                </p>

                {availableRecoveries.length === 0 ? (
                  <p className="empty">No outstanding recovery debits.</p>
                ) : (
                  <div className="table-wrap">
                    <table className="table">
                      <thead>
                        <tr>
                          <th>Debit</th>
                          <th>Outstanding</th>
                          <th>Deduct from earning</th>
                          <th>Recovery amount</th>
                        </tr>
                      </thead>
                      <tbody>
                        {availableRecoveries.map((recovery) => (
                          <tr key={recovery.debit_transaction_id}>
                            <td>#{recovery.debit_transaction_id}</td>
                            <td>
                              {money(recovery.available_amount, currency)}
                            </td>
                            <td>
                              <select
                                value={
                                  recoveryEarnings[recovery.debit_transaction_id] || ""
                                }
                                onChange={(event) =>
                                  setRecoveryEarnings((current) => ({
                                    ...current,
                                    [recovery.debit_transaction_id]: event.target.value,
                                  }))
                                }
                              >
                                <option value="">Select earning</option>
                                {availableEarnings.map((earning) => (
                                  <option
                                    key={earning.earning_id}
                                    value={earning.earning_id}
                                  >
                                    Earning #{earning.earning_id}
                                  </option>
                                ))}
                              </select>
                            </td>
                            <td>
                              <input
                                type="number"
                                min="0"
                                max={recovery.available_amount}
                                step="0.01"
                                value={
                                  recoveryAmounts[recovery.debit_transaction_id] ?? ""
                                }
                                onChange={(event) =>
                                  setRecoveryAmounts((current) => ({
                                    ...current,
                                    [recovery.debit_transaction_id]: event.target.value,
                                  }))
                                }
                              />
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                <label className="payout-note">
                  Internal transaction note
                  <textarea
                    rows={3}
                    value={note}
                    onChange={(event) => setNote(event.target.value)}
                    placeholder="Optional admin note"
                  />
                </label>

                <div className="payout-summary">
                  <div>
                    <span>Gross allocation</span>
                    <strong>{money(selectedGross, currency)}</strong>
                  </div>
                  <div>
                    <span>Recovery deduction</span>
                    <strong>{money(selectedRecovery, currency)}</strong>
                  </div>
                  <div>
                    <span>Estimated transfer</span>
                    <strong>{money(estimatedTransfer, currency)}</strong>
                  </div>
                </div>

                {actionError && (
                  <div className="alert--error">{actionError}</div>
                )}

                <div className="row payout-actions">
                  <Button
                    type="submit"
                    disabled={
                      submitting ||
                      !availableEarnings.length ||
                      estimatedTransfer <= 0
                    }
                  >
                    {submitting ? "Creating…" : "Create payout draft"}
                  </Button>
                  <Button
                    variant="ghost"
                    onClick={closeCreate}
                    disabled={submitting}
                  >
                    Close
                  </Button>
                </div>
              </>
            )}
          </form>
        </section>
      )}
    </>
  );
}
