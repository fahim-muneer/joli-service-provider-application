import { useCallback, useEffect, useMemo, useState } from "react";
import {
  createAdminCommissionRule,
  createAdminPaymentPolicy,
  listAdminCommissionRules,
  listAdminPaymentPolicies,
  listAdminServices,
  updateAdminPaymentPolicy,
} from "../../api/admin";
import Button from "../../components/Button";
import ErrorMessage from "../../components/ErrorMessage";
import Spinner from "../../components/Spinner";
import { getErrorMessage } from "../../utils/errors";
import "../../styles/admin-settings.css";

const emptyPolicy = {
  is_global: true,
  service: "",
  mode: "post_service",
  advance_percentage: "0",
  allow_cash: true,
  is_active: true,
};

const emptyRule = {
  is_global: true,
  service: "",
  percentage: "",
  effective_from: "",
  effective_until: "",
  notes: "",
  is_active: true,
};

function rowsOf(data) {
  if (Array.isArray(data)) return data;
  if (Array.isArray(data?.results)) return data.results;
  return [];
}

function formatDate(value) {
  if (!value) return "—";

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";

  return new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function formatMode(mode) {
  return {
    post_service: "Pay after service",
    advance: "Advance + remaining balance",
    full_upfront: "Full payment upfront",
  }[mode] || mode;
}

function PolicyForm({
  policy,
  services,
  saving,
  onSave,
  onCancel,
}) {
  const [form, setForm] = useState(policy);

  function change(field, value) {
    setForm((current) => ({ ...current, [field]: value }));
  }

  function submit(event) {
    event.preventDefault();

    onSave({
      ...form,
      service: form.is_global ? null : Number(form.service),
      advance_percentage:
        form.mode === "advance"
          ? form.advance_percentage
          : "0",
    });
  }

  return (
    <form className="settings-form" onSubmit={submit}>
      <div className="settings-form__heading">
        <div>
          <h3>{form.id ? "Edit payment policy" : "Create payment policy"}</h3>
          <p>
            Changes apply to future bookings. Existing booking payment plans
            keep their original policy snapshot.
          </p>
        </div>
      </div>

      <label className="settings-check">
        <input
          type="checkbox"
          checked={Boolean(form.is_global)}
          onChange={(event) => {
            const isGlobal = event.target.checked;
            setForm((current) => ({
              ...current,
              is_global: isGlobal,
              service: isGlobal ? "" : current.service,
            }));
          }}
          disabled={Boolean(form.id)}
        />
        Use as the global default policy
      </label>

      {!form.is_global && (
        <label>
          Service
          <select
            required
            value={form.service || ""}
            onChange={(event) => change("service", event.target.value)}
            disabled={Boolean(form.id)}
          >
            <option value="">Select a service</option>
            {services.map((service) => (
              <option key={service.id} value={service.id}>
                {service.name}
              </option>
            ))}
          </select>
        </label>
      )}

      <label>
        Online payment mode
        <select
          value={form.mode}
          onChange={(event) => change("mode", event.target.value)}
        >
          <option value="post_service">Pay after service</option>
          <option value="advance">Advance + remaining balance</option>
          <option value="full_upfront">Full payment upfront</option>
        </select>
      </label>

      {form.mode === "advance" && (
        <label>
          Advance percentage
          <input
            type="number"
            min="0.01"
            max="100"
            step="0.01"
            required
            value={form.advance_percentage}
            onChange={(event) =>
              change("advance_percentage", event.target.value)
            }
          />
        </label>
      )}

      <label className="settings-check">
        <input
          type="checkbox"
          checked={Boolean(form.allow_cash)}
          onChange={(event) => change("allow_cash", event.target.checked)}
        />
        Allow cash payments
      </label>

      <label className="settings-check">
        <input
          type="checkbox"
          checked={Boolean(form.is_active)}
          onChange={(event) => change("is_active", event.target.checked)}
        />
        Policy is active
      </label>

      <div className="settings-form__actions">
        <Button type="submit" disabled={saving}>
          {saving ? "Saving..." : "Save policy"}
        </Button>
        <Button variant="ghost" onClick={onCancel} disabled={saving}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function CommissionForm({ services, saving, onSave }) {
  const [form, setForm] = useState(emptyRule);

  function change(field, value) {
    setForm((current) => ({ ...current, [field]: value }));
  }

  function submit(event) {
    event.preventDefault();

    onSave({
      ...form,
      service: form.is_global ? null : Number(form.service),
      effective_from: new Date(form.effective_from).toISOString(),
      effective_until: form.effective_until
        ? new Date(form.effective_until).toISOString()
        : null,
    });
  }

  return (
    <form
      className="settings-form settings-form--commission"
      onSubmit={submit}
    >
      <div className="settings-form__heading">
        <div>
          <h3>Create commission rule</h3>
          <p>
            New rules are dated records. Previous rules remain available in
            the history below.
          </p>
        </div>
      </div>

      <label className="settings-check">
        <input
          type="checkbox"
          checked={form.is_global}
          onChange={(event) => {
            const isGlobal = event.target.checked;
            setForm((current) => ({
              ...current,
              is_global: isGlobal,
              service: isGlobal ? "" : current.service,
            }));
          }}
        />
        Apply globally
      </label>

      {!form.is_global && (
        <label>
          Service
          <select
            required
            value={form.service}
            onChange={(event) => change("service", event.target.value)}
          >
            <option value="">Select a service</option>
            {services.map((service) => (
              <option key={service.id} value={service.id}>
                {service.name}
              </option>
            ))}
          </select>
        </label>
      )}

      <label>
        Commission percentage
        <input
          type="number"
          min="0"
          max="100"
          step="0.01"
          required
          value={form.percentage}
          onChange={(event) => change("percentage", event.target.value)}
        />
      </label>

      <label>
        Effective from
        <input
          type="datetime-local"
          required
          value={form.effective_from}
          onChange={(event) => change("effective_from", event.target.value)}
        />
      </label>

      <label>
        Effective until (optional)
        <input
          type="datetime-local"
          value={form.effective_until}
          min={form.effective_from || undefined}
          onChange={(event) => change("effective_until", event.target.value)}
        />
      </label>

      <label>
        Notes
        <textarea
          rows="3"
          maxLength="5000"
          value={form.notes}
          onChange={(event) => change("notes", event.target.value)}
          placeholder="Reason or description for this commission rule"
        />
      </label>

      <div className="settings-form__actions">
        <Button type="submit" disabled={saving}>
          {saving ? "Creating..." : "Create commission rule"}
        </Button>
      </div>
    </form>
  );
}

export default function AdminSettings() {
  const [policies, setPolicies] = useState([]);
  const [rules, setRules] = useState([]);
  const [services, setServices] = useState([]);
  const [editingPolicy, setEditingPolicy] = useState(null);
  const [showNewPolicy, setShowNewPolicy] = useState(false);
  const [activeTab, setActiveTab] = useState("payments");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadSettings = useCallback(async () => {
    try {
      const [policyData, ruleData, serviceData] = await Promise.all([
        listAdminPaymentPolicies(),
        listAdminCommissionRules(),
        listAdminServices({ page: 1, pageSize: 100 }),
      ]);

      setPolicies(rowsOf(policyData));
      setRules(rowsOf(ruleData));
      setServices(rowsOf(serviceData));
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void Promise.resolve().then(loadSettings);
  }, [loadSettings]);

  const retrySettings = useCallback(() => {
    setLoading(true);
    setError("");
    loadSettings();
  }, [loadSettings]);

  const sortedPolicies = useMemo(
    () => [...policies].sort((a, b) => {
      if (a.is_global !== b.is_global) return a.is_global ? -1 : 1;
      return (a.service_name || "").localeCompare(b.service_name || "");
    }),
    [policies],
  );

  async function savePolicy(payload) {
    setSaving(true);
    setError("");
    setNotice("");

    try {
      if (payload.id) {
        await updateAdminPaymentPolicy(payload.id, payload);
        setNotice("Payment policy updated.");
      } else {
        await createAdminPaymentPolicy(payload);
        setNotice("Payment policy created.");
      }

      setEditingPolicy(null);
      setShowNewPolicy(false);
      await loadSettings();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  async function saveCommissionRule(payload) {
    setSaving(true);
    setError("");
    setNotice("");

    try {
      await createAdminCommissionRule(payload);
      setNotice("Commission rule created.");
      await loadSettings();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return <Spinner label="Loading financial settings..." />;
  }

  return (
    <section className="admin-settings">
      <header className="page-head">
        <h1>Settings</h1>
        <p>Manage payment policies and provider commission rules.</p>
      </header>

      <ErrorMessage message={error} onRetry={retrySettings} />
      {notice && <div className="settings-notice" role="status">{notice}</div>}

      <nav className="settings-tabs" aria-label="Settings sections">
        <button
          type="button"
          className={activeTab === "payments" ? "is-active" : ""}
          onClick={() => {
            setActiveTab("payments");
            setEditingPolicy(null);
            setShowNewPolicy(false);
          }}
        >
          Payment policies
        </button>
        <button
          type="button"
          className={activeTab === "commissions" ? "is-active" : ""}
          onClick={() => setActiveTab("commissions")}
        >
          Commission rules
        </button>
      </nav>

      {activeTab === "payments" && (
        <div className="settings-section">
          <div className="settings-section__head">
            <div>
              <h2>Payment policies</h2>
              <p>
                Configure how customers pay online and whether cash is
                accepted.
              </p>
            </div>
            {!editingPolicy && !showNewPolicy && (
              <Button onClick={() => {
                setShowNewPolicy(true);
                setNotice("");
              }}>
                Add policy
              </Button>
            )}
          </div>

          {showNewPolicy && (
            <PolicyForm
              policy={emptyPolicy}
              services={services}
              saving={saving}
              onSave={savePolicy}
              onCancel={() => setShowNewPolicy(false)}
            />
          )}

          {editingPolicy && (
            <PolicyForm
              policy={{
                ...editingPolicy,
                service: editingPolicy.service || "",
                advance_percentage: String(editingPolicy.advance_percentage),
              }}
              services={services}
              saving={saving}
              onSave={savePolicy}
              onCancel={() => setEditingPolicy(null)}
            />
          )}

          {!showNewPolicy && !editingPolicy && (
            <div className="settings-policy-list">
              {sortedPolicies.length === 0 ? (
                <p className="settings-empty">
                  No payment policies have been configured.
                </p>
              ) : (
                sortedPolicies.map((policy) => (
                  <article className="settings-policy" key={policy.id}>
                    <div className="settings-policy__main">
                      <div className="settings-policy__title">
                        <h3>
                          {policy.is_global
                            ? "Global default"
                            : policy.service_name || `Service #${policy.service}`}
                        </h3>
                        <span className={policy.is_active ? "settings-status settings-status--active" : "settings-status"}>
                          {policy.is_active ? "Active" : "Inactive"}
                        </span>
                      </div>
                      <p>{formatMode(policy.mode)}</p>
                      {policy.mode === "advance" && (
                        <p>Advance: {policy.advance_percentage}%</p>
                      )}
                      <p>Cash payments: {policy.allow_cash ? "Allowed" : "Not allowed"}</p>
                    </div>
                    <Button
                      variant="ghost"
                      size="small"
                      onClick={() => {
                        setEditingPolicy(policy);
                        setShowNewPolicy(false);
                        setNotice("");
                      }}
                    >
                      Edit
                    </Button>
                  </article>
                ))
              )}
            </div>
          )}
        </div>
      )}

      {activeTab === "commissions" && (
        <div className="settings-section">
          <div className="settings-section__head">
            <div>
              <h2>Commission rules</h2>
              <p>
                Set the platform commission for future eligible bookings.
                Service-specific rules take priority over global rules.
              </p>
            </div>
          </div>

          <CommissionForm
            services={services}
            saving={saving}
            onSave={saveCommissionRule}
          />

          <div className="settings-history">
            <h3>Commission rule history</h3>

            {rules.length === 0 ? (
              <p className="settings-empty">No commission rules found.</p>
            ) : (
              <div className="settings-table-wrap">
                <table className="settings-table">
                  <thead>
                    <tr>
                      <th>Scope</th>
                      <th>Commission</th>
                      <th>Effective from</th>
                      <th>Effective until</th>
                      <th>Status</th>
                      <th>Created by</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rules.map((rule) => (
                      <tr key={rule.id}>
                        <td>
                          {rule.is_global
                            ? "Global"
                            : rule.service_name || `Service #${rule.service}`}
                        </td>
                        <td>{rule.percentage}%</td>
                        <td>{formatDate(rule.effective_from)}</td>
                        <td>{formatDate(rule.effective_until)}</td>
                        <td>
                          {rule.is_active ? "Active" : "Inactive"}
                        </td>
                        <td>{rule.created_by_name || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
