
import { useState } from "react";
import { Link } from "react-router-dom";
import { listAdminPayoutDestinations } from "../../api/admin";
import Button from "../../components/Button";
import ErrorMessage from "../../components/ErrorMessage";
import Spinner from "../../components/Spinner";
import { useLoad } from "../../hooks";
import { formatDate } from "../../utils/status";

const STATUS_TABS = [
  ["pending", "Pending review"],
  ["approved", "Approved"],
  ["rejected", "Rejected"],
  ["superseded", "Superseded"],
  ["", "All"],
];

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

export default function PayoutDestinations() {
  const [status, setStatus] = useState("pending");
  const [method, setMethod] = useState("");
  const [page, setPage] = useState(1);

  const list = useLoad(
    () =>
      listAdminPayoutDestinations({
        status,
        method,
        page,
        pageSize: 20,
      }),
    [status, method, page],
  );

  function changeStatus(value) {
    setStatus(value);
    setPage(1);
  }

  function changeMethod(value) {
    setMethod(value);
    setPage(1);
  }

  return (
    <>
      <div className="page-head">
        <h1>Payout Accounts</h1>
        <p>
          {list.status === "ready"
            ? `${list.data.count} payout accounts`
            : "Review provider bank and UPI account submissions."}
        </p>
      </div>

      <div className="tabs" role="tablist" aria-label="Payout account status">
        {STATUS_TABS.map(([value, label]) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={status === value}
            className={`tab ${status === value ? "tab--on" : ""}`}
            onClick={() => changeStatus(value)}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="filters row">
        <label>
          Payment destination type
          <select
            value={method}
            onChange={(event) => changeMethod(event.target.value)}
          >
            <option value="">All methods</option>
            <option value="bank_transfer">Bank transfer</option>
            <option value="upi">UPI</option>
          </select>
        </label>
      </div>

      {list.status === "loading" && (
        <Spinner label="Loading payout accounts…" />
      )}

      {list.status === "error" && (
        <ErrorMessage message={list.error} onRetry={list.reload} />
      )}

      {list.status === "ready" && list.data.results.length === 0 && (
        <p className="empty">No payout accounts found.</p>
      )}

      {list.status === "ready" && list.data.results.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Provider</th>
                <th>Method</th>
                <th>Account details</th>
                <th>Status</th>
                <th>Submitted</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {list.data.results.map((item) => (
                <tr key={item.id}>
                  <td>
                    <strong>{item.provider_name || "Provider"}</strong>
                    <small className="muted" style={{ display: "block" }}>
                      Provider #{item.provider_id}
                    </small>
                  </td>
                  <td>
                    {item.method === "bank_transfer"
                      ? "Bank transfer"
                      : "UPI"}
                  </td>
                  <td>
                    {item.method === "bank_transfer" ? (
                      <>
                        <span>{item.account_holder_name || "—"}</span>
                        <small className="muted" style={{ display: "block" }}>
                          A/C {item.masked_account_number || "—"}
                        </small>
                        <small className="muted">
                          {item.bank_name || ""}
                        </small>
                      </>
                    ) : (
                      <span>{item.masked_upi_id || "—"}</span>
                    )}
                  </td>
                  <td>
                    <DestinationStatus value={item.status} />
                  </td>
                  <td>{formatDate(item.submitted_at)}</td>
                  <td>
                    <Link
                      className="btn btn--ghost btn--small"
                      to={`/admin/payout-destinations/${item.id}`}
                    >
                      Review
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {list.status === "ready" &&
        (list.data.previous || list.data.next) && (
          <div className="pager">
            <Button
              variant="ghost"
              size="small"
              disabled={!list.data.previous}
              onClick={() => setPage((current) => current - 1)}
            >
              Previous
            </Button>
            <span>
              Page {page} · {list.data.count} accounts
            </span>
            <Button
              variant="ghost"
              size="small"
              disabled={!list.data.next}
              onClick={() => setPage((current) => current + 1)}
            >
              Next
            </Button>
          </div>
        )}
    </>
  );
}
