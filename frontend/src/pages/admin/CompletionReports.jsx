
import { useEffect, useState } from "react";
import {
  approveCompletionReport,
  listAdminCompletionReports,
  rejectCompletionReport,
} from "../../api/admin";
import Button from "../../components/Button";
import ErrorMessage from "../../components/ErrorMessage";
import Spinner from "../../components/Spinner";

const TABS = [
  ["", "All"],
  ["pending", "Pending"],
  ["approved", "Approved"],
  ["rejected", "Rejected"],
];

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

function ReportStatus({ status }) {
  const styles = {
    pending: {
      label: "Pending Review",
      color: "#b7791f",
      background: "#fff4d6",
    },
    approved: {
      label: "Approved",
      color: "#16804a",
      background: "#e5f7ed",
    },
    rejected: {
      label: "Rejected",
      color: "#c0392b",
      background: "#fdebea",
    },
  };

  const item = styles[status] || {
    label: status || "Unknown",
    color: "#555",
    background: "#eee",
  };

  return (
    <span
      style={{
        display: "inline-block",
        padding: "5px 10px",
        borderRadius: "0",
        color: item.color,
        background: item.background,
        fontSize: "12px",
        fontWeight: 600,
      }}
    >
      {item.label}
    </span>
  );
}

export default function AdminCompletionReports() {
  const [status, setStatus] = useState("pending");
  const [page, setPage] = useState(1);
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);

  const [selectedReport, setSelectedReport] = useState(null);
  const [reviewNote, setReviewNote] = useState("");
  const [rejectionReason, setRejectionReason] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [actionError, setActionError] = useState("");
  const [actionMessage, setActionMessage] = useState("");

  useEffect(() => {
    let active = true;

    const fetchReports = async () => {
      try {
        const response = await listAdminCompletionReports({
          status,
          page,
          pageSize: 20,
        });

        if (active) {
          setResult(response);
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

    fetchReports();

    return () => {
      active = false;
    };
  }, [status, page, refreshKey]);

  const reports = result?.results || [];
  const count = result?.count || 0;
  const totalPages = Math.max(1, Math.ceil(count / 20));

  const selectTab = (nextStatus) => {
    setStatus(nextStatus);
    setPage(1);
    setLoading(true);
    setSelectedReport(null);
    setActionError("");
    setActionMessage("");
  };

  const openReport = (report) => {
    setSelectedReport(report);
    setReviewNote("");
    setRejectionReason("");
    setActionError("");
    setActionMessage("");
  };

  const handleApprove = async () => {
    if (!selectedReport) return;

    const confirmed = window.confirm(
      "Approve this completion report? This will create the invoice and complete the booking.",
    );

    if (!confirmed) return;

    setSubmitting(true);
    setActionError("");
    setActionMessage("");

    try {
      const response = await approveCompletionReport(
        selectedReport.id,
        reviewNote,
      );

      const invoiceNumber = response.invoice?.invoice_number;

      setActionMessage(
        invoiceNumber
          ? `Report approved. Invoice ${invoiceNumber} created.`
          : response.message || "Completion report approved successfully.",
      );

      setSelectedReport(null);
      setLoading(true);
      setRefreshKey((current) => current + 1);
    } catch (error) {
      setActionError(errorText(error));
    } finally {
      setSubmitting(false);
    }
  };

  const handleReject = async () => {
    if (!selectedReport) return;

    if (!rejectionReason.trim()) {
      setActionError("Please enter a reason for rejecting this report.");
      return;
    }

    const confirmed = window.confirm(
      "Reject this completion report? The provider will need to correct and resubmit it.",
    );

    if (!confirmed) return;

    setSubmitting(true);
    setActionError("");
    setActionMessage("");

    try {
      const response = await rejectCompletionReport(
        selectedReport.id,
        rejectionReason.trim(),
      );

      setActionMessage(
        response.message || "Completion report rejected.",
      );

      setSelectedReport(null);
      setLoading(true);
      setRefreshKey((current) => current + 1);
    } catch (error) {
      setActionError(errorText(error));
    } finally {
      setSubmitting(false);
    }
  };

  const changePage = (nextPage) => {
    setPage(nextPage);
    setLoading(true);
  };

  return (
    <div className="completion-reports-page">
      <div className="page-head">
        <div>
          <h1>Completion Reports</h1>
          <p className="muted">
            Review provider-submitted work reports before completing bookings.
          </p>
        </div>
      </div>

      {actionMessage && (
        <div className="notice" role="status">
          {actionMessage}
        </div>
      )}

      <div className="tabs" role="tablist" aria-label="Report status">
        {TABS.map(([value, label]) => (
          <button
            key={value}
            type="button"
            className={status === value ? "is-active" : ""}
            onClick={() => selectTab(value)}
          >
            {label}
          </button>
        ))}
      </div>

      {pageError && <ErrorMessage>{pageError}</ErrorMessage>}

      {loading ? (
        <Spinner />
      ) : reports.length === 0 ? (
        <div className="empty">
          No completion reports found for this filter.
        </div>
      ) : (
        <div className="completion-report-list">
          {reports.map((report) => (
            <article className="panel completion-report-card" key={report.id}>
              <div className="panel__head">
                <div>
                  <h3>Report #{report.id}</h3>
                  <p className="muted">
                    Booking #{report.booking} · Provider #{report.provider}
                  </p>
                </div>
                <ReportStatus status={report.status} />
              </div>

              <div className="completion-report-meta">
                <div>
                  <span className="muted">Submitted</span>
                  <strong>{dateTime(report.submitted_at)}</strong>
                </div>
                <div>
                  <span className="muted">Final amount</span>
                  <strong>{money(report.total_amount)}</strong>
                </div>
              </div>

              <p className="completion-report-description">
                {report.work_description}
              </p>

              <div className="row completion-report-actions">
                <Button
                  type="button"
                  onClick={() => openReport(report)}
                >
                  Review report
                </Button>
              </div>
            </article>
          ))}
        </div>
      )}

      {!loading && totalPages > 1 && (
        <div className="pager">
          <Button
            type="button"
            variant="secondary"
            disabled={page <= 1}
            onClick={() => changePage(page - 1)}
          >
            Previous
          </Button>

          <span>
            Page {page} of {totalPages}
          </span>

          <Button
            type="button"
            variant="secondary"
            disabled={page >= totalPages}
            onClick={() => changePage(page + 1)}
          >
            Next
          </Button>
        </div>
      )}

      {selectedReport && (
        <div className="completion-report-overlay">
          <section
            className="panel completion-report-detail"
            role="dialog"
            aria-modal="true"
            aria-labelledby="completion-report-title"
          >
            <div className="panel__head">
              <div>
                <h2 id="completion-report-title">
                  Review report #{selectedReport.id}
                </h2>
                <p className="muted">
                  Booking #{selectedReport.booking} · Provider #
                  {selectedReport.provider}
                </p>
              </div>

              <button
                type="button"
                className="completion-report-close"
                onClick={() => setSelectedReport(null)}
                aria-label="Close report"
              >
                ×
              </button>
            </div>

            <div className="completion-report-amounts">
              <div>
                <span>Service subtotal</span>
                <strong>{money(selectedReport.service_subtotal)}</strong>
              </div>
              <div>
                <span>Discount</span>
                <strong>{money(selectedReport.discount_amount)}</strong>
              </div>
              <div>
                <span>Approved service amount</span>
                <strong>
                  {money(selectedReport.approved_service_amount)}
                </strong>
              </div>
              <div>
                <span>Tax</span>
                <strong>{money(selectedReport.tax_amount)}</strong>
              </div>
              <div className="completion-report-total">
                <span>Final total</span>
                <strong>{money(selectedReport.total_amount)}</strong>
              </div>
            </div>

            <div className="completion-report-section">
              <h3>Work description</h3>
              <p>{selectedReport.work_description || "—"}</p>
            </div>

            <div className="completion-report-section">
              <h3>Provider note</h3>
              <p>{selectedReport.provider_note || "No additional note."}</p>
            </div>

            <div className="completion-report-section">
              <h3>Submitted</h3>
              <p>{dateTime(selectedReport.submitted_at)}</p>
            </div>

            {selectedReport.status !== "pending" && (
              <div className="completion-report-section">
                <h3>Admin review note</h3>
                <p>{selectedReport.review_note || "No review note."}</p>
              </div>
            )}

            {selectedReport.status === "pending" && (
              <>
                <div className="completion-report-section">
                  <label htmlFor="completion-review-note">
                    Approval note (optional)
                  </label>
                  <textarea
                    id="completion-review-note"
                    rows={3}
                    value={reviewNote}
                    onChange={(event) => setReviewNote(event.target.value)}
                    placeholder="Optional note for this approval"
                  />
                </div>

                <div className="completion-report-section">
                  <label htmlFor="completion-rejection-reason">
                    Rejection reason
                  </label>
                  <textarea
                    id="completion-rejection-reason"
                    rows={3}
                    value={rejectionReason}
                    onChange={(event) =>
                      setRejectionReason(event.target.value)
                    }
                    placeholder="Explain what the provider needs to correct"
                  />
                </div>

                {actionError && (
                  <ErrorMessage>{actionError}</ErrorMessage>
                )}

                <div className="row completion-report-review-actions">
                  <Button
                    type="button"
                    disabled={submitting}
                    onClick={handleApprove}
                  >
                    {submitting ? "Processing..." : "Approve report"}
                  </Button>

                  <Button
                    type="button"
                    variant="secondary"
                    disabled={submitting || !rejectionReason.trim()}
                    onClick={handleReject}
                  >
                    Reject report
                  </Button>
                </div>
              </>
            )}

            {selectedReport.status !== "pending" && (
              <div className="completion-report-section">
                <span className="muted">
                  Reviewed {dateTime(selectedReport.reviewed_at)}
                </span>
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
