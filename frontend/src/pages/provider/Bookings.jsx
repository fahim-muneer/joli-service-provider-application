
import { useEffect, useState } from "react";
import {
  cancelProviderBooking,
  completeProviderBooking,
  getCancelReasons,
  listProviderBookings,
  startProviderBooking,
} from "../../api/bookings";
import Button from "../../components/Button";
import ErrorMessage from "../../components/ErrorMessage";
import Spinner from "../../components/Spinner";
import { getErrorMessage } from "../../utils/errors";
import "../../styles/provider-bookings.css";

function formatDate(value) {
  if (!value) return "Not available";

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Not available";

  return new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function formatMoney(value, currency = "INR") {
  if (value === null || value === undefined) return "Not available";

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

function statusLabel(status) {
  return (
    {
      requested: "Requested",
      accepted: "Accepted",
      in_progress: "In progress",
      completed: "Completed",
      cancelled: "Cancelled",
      expired: "Expired",
    }[status] || status || "Unknown"
  );
}

function getServiceName(service) {
  if (typeof service === "string") return service;
  return service?.name || service?.title || "Service booking";
}

function getCustomerName(customer) {
  if (typeof customer === "string") return customer;

  return (
    customer?.display_name ||
    customer?.full_name ||
    customer?.name ||
    "Customer"
  );
}

function getCustomerPhone(customer) {
  if (typeof customer === "object" && customer) {
    return customer.phone || customer.mobile_number || "";
  }

  return "";
}

function addressLines(value) {
  if (!value) return [];

  if (typeof value !== "object") {
    return [String(value)];
  }

  if (Array.isArray(value)) {
    return value.flatMap(addressLines);
  }

  return Object.entries(value)
    .filter(([, item]) => item !== null && item !== undefined && item !== "")
    .filter(([key]) =>
      !["id", "latitude", "longitude", "lat", "lng"].includes(key)
    )
    .flatMap(([, item]) =>
      typeof item === "object" ? addressLines(item) : [String(item)]
    )
    .filter(Boolean);
}

const emptyCompletionForm = {
  service_subtotal: "",
  discount_amount: "0.00",
  tax_amount: "0.00",
  work_description: "",
  note: "",
};

function BookingCard({
  booking,
  busy,
  startCode,
  completionForm,
  submittedReport,
  onStartCodeChange,
  onCompletionFormChange,
  onStart,
  onComplete,
}) {
  const customer = booking.customer;
  const address = addressLines(booking.address);
const latitude = booking.address?.latitude;
const longitude = booking.address?.longitude;

const hasCoordinates =
  latitude !== null &&
  latitude !== undefined &&
  latitude !== "" &&
  longitude !== null &&
  longitude !== undefined &&
  longitude !== "" &&
  Number.isFinite(Number(latitude)) &&
  Number.isFinite(Number(longitude)) &&
  Number(latitude) >= -90 &&
  Number(latitude) <= 90 &&
  Number(longitude) >= -180 &&
  Number(longitude) <= 180;

const directionsUrl = hasCoordinates
  ? `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(
      `${latitude},${longitude}`
    )}`
  : null;

  return (
    <article className="provider-booking">
      <div className="provider-booking__header">
        <div>
          <p className="provider-booking__reference">
            Reference: {booking.reference || booking.id}
          </p>

          <h2>{getServiceName(booking.service)}</h2>

          <p className="provider-booking__customer">
            Customer: <strong>{getCustomerName(customer)}</strong>
            {getCustomerPhone(customer) && (
              <> · {getCustomerPhone(customer)}</>
            )}
          </p>
        </div>

        <span
          className={`booking-status booking-status--${booking.status}`}
        >
          {statusLabel(booking.status)}
        </span>
      </div>

      <div className="provider-booking__facts">
        <div>
          <span>Scheduled date</span>
          <strong>{formatDate(booking.scheduled_at)}</strong>
        </div>

        <div>
          <span>Expected end</span>
          <strong>{formatDate(booking.ends_at)}</strong>
        </div>

        <div>
          <span>Duration</span>
          <strong>
            {booking.duration_minutes
              ? `${booking.duration_minutes} minutes`
              : "Not available"}
          </strong>
        </div>

        <div>
          <span>Items</span>
          <strong>{booking.item_count ?? "Not available"}</strong>
        </div>

        <div>
          <span>Estimated amount</span>
          <strong>
            {formatMoney(booking.estimated_total, booking.currency)}
          </strong>
        </div>

        <div>
          <span>Payment method</span>
          <strong>
            {booking.payment_mode === "cash"
              ? "Cash"
              : booking.payment_mode === "online"
                ? "Online"
                : booking.payment_mode || "Not available"}
          </strong>
        </div>
      </div>

      <div className="provider-booking__section">
  <h3>Service address</h3>

  {address.length ? (
    <p>{address.join(", ")}</p>
  ) : (
    <p className="provider-booking__muted">
      Address information is not available.
    </p>
  )}

  {directionsUrl && (
    <p>
      <a
        href={directionsUrl}
        target="_blank"
        rel="noopener noreferrer"
      >
        Get Directions
      </a>
    </p>
  )}

  {!directionsUrl && (
    <p className="provider-booking__muted">
      Map coordinates are not available for this address.
    </p>
  )}
</div>

      {booking.customer_notes && (
        <div className="provider-booking__section">
          <h3>Customer notes</h3>
          <p>{booking.customer_notes}</p>
        </div>
      )}

      {booking.status === "accepted" && (
        <div className="provider-booking__action">
          <h3>Start this service</h3>

          {booking.can_start ? (
            <>
              <p>
                Ask the customer for their six-digit service start code.
              </p>

              <form
                className="provider-booking__action-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  onStart(booking.id);
                }}
              >
                <label>
                  Customer's six-digit code

                  <input
                    type="text"
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    maxLength={6}
                    pattern="[0-9]{6}"
                    value={startCode}
                    onChange={(event) =>
                      onStartCodeChange(
                        booking.id,
                        event.target.value.replace(/\D/g, "").slice(0, 6)
                      )
                    }
                    placeholder="Enter 6-digit code"
                    required
                    disabled={busy}
                  />
                </label>

                <Button
                  type="submit"
                  disabled={busy || startCode.length !== 6}
                >
                  {busy ? "Starting…" : "Start service"}
                </Button>
              </form>
            </>
          ) : (
            <p className="provider-booking__muted">
              The service cannot be started yet.

              {booking.start_opens_at
                ? ` Start is available from ${formatDate(booking.start_opens_at)}.`
                : " Please check the scheduled time."}
            </p>
          )}
        </div>
      )}

      {booking.status === "in_progress" && (
        <div className="provider-booking__action">
          {submittedReport &&
          ["pending", "approved"].includes(submittedReport.status) ? (
            <>
              <h3>Completion report submitted</h3>

              <p>
                Your report has been submitted and is awaiting admin review.
              </p>

              <p>
                Report amount:{" "}
                <strong>
                  {formatMoney(
                    submittedReport.total_amount,
                    booking.currency
                  )}
                </strong>
              </p>

              <p className="provider-booking__muted">
                The booking will be marked completed after admin approval.
              </p>
            </>
          ) : (
            <>
              {submittedReport?.status === "rejected" && (
                <p className="provider-booking__muted">
                  Your previous report was rejected.
                  {submittedReport.review_note
                    ? ` Admin feedback: ${submittedReport.review_note}`
                    : " Please review the details and submit a corrected report."}
                </p>
              )}

              <h3>Submit completion report</h3>

              <p>
                Enter the final service amount and describe the work
                completed. Your report will be reviewed by the Joli admin
                team before the booking is marked completed.
              </p>

              <form
                className="provider-booking__completion-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  onComplete(booking.id);
                }}
              >
                <div className="provider-booking__completion-grid">
                  <label>
                    Service subtotal (₹)

                    <input
                      type="number"
                      min="0"
                      step="0.01"
                      value={completionForm.service_subtotal}
                      onChange={(event) =>
                        onCompletionFormChange(booking.id, {
                          ...completionForm,
                          service_subtotal: event.target.value,
                        })
                      }
                      placeholder="1500.00"
                      required
                      disabled={busy}
                    />
                  </label>

                  <label>
                    Discount (₹)

                    <input
                      type="number"
                      min="0"
                      step="0.01"
                      value={completionForm.discount_amount}
                      onChange={(event) =>
                        onCompletionFormChange(booking.id, {
                          ...completionForm,
                          discount_amount: event.target.value,
                        })
                      }
                      required
                      disabled={busy}
                    />
                  </label>

                  <label>
                    Tax (₹)

                    <input
                      type="number"
                      min="0"
                      step="0.01"
                      value={completionForm.tax_amount}
                      onChange={(event) =>
                        onCompletionFormChange(booking.id, {
                          ...completionForm,
                          tax_amount: event.target.value,
                        })
                      }
                      required
                      disabled={busy}
                    />
                  </label>
                </div>

                <label>
                  Work description

                  <textarea
                    rows={4}
                    maxLength={5000}
                    value={completionForm.work_description}
                    onChange={(event) =>
                      onCompletionFormChange(booking.id, {
                        ...completionForm,
                        work_description: event.target.value,
                      })
                    }
                    placeholder="Describe the work completed, materials used, and any relevant details."
                    required
                    disabled={busy}
                  />
                </label>

                <label>
                  Additional note for admin (optional)

                  <textarea
                    rows={2}
                    maxLength={500}
                    value={completionForm.note}
                    onChange={(event) =>
                      onCompletionFormChange(booking.id, {
                        ...completionForm,
                        note: event.target.value,
                      })
                    }
                    placeholder="Any additional information for the admin"
                    disabled={busy}
                  />
                </label>

                <Button type="submit" disabled={busy}>
                  {busy ? "Submitting report…" : "Submit completion report"}
                </Button>
              </form>
            </>
          )}
        </div>
      )}
    </article>
  );
}

export default function ProviderBookings() {
  const [scope, setScope] = useState("upcoming");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);

  const [bookings, setBookings] = useState([]);

  const [pagination, setPagination] = useState({
    next: null,
    previous: null,
    count: 0,
  });

  const [reasons, setReasons] = useState([]);

  const [startCodes, setStartCodes] = useState({});
  const [completionForms, setCompletionForms] = useState({});
  const [submittedReports, setSubmittedReports] = useState({});

  const [cancelForms, setCancelForms] = useState({});

  const [busyId, setBusyId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let isActive = true;

    async function fetchBookings() {
      await Promise.resolve();

      if (!isActive) return;

      setLoading(true);
      setError("");

      try {
        const params = { scope, page };

        if (status) {
          params.status = status;
        }

        const [bookingData, reasonData] = await Promise.all([
          listProviderBookings(params),
          getCancelReasons(),
        ]);

        if (!isActive) return;

        const results = Array.isArray(bookingData)
          ? bookingData
          : bookingData?.results || [];

        setBookings(results);

        setPagination({
          next: bookingData?.next || null,
          previous: bookingData?.previous || null,
          count: bookingData?.count ?? results.length,
        });

        setReasons(reasonData?.provider || []);
      } catch (err) {
        if (isActive) {
          setError(getErrorMessage(err));
        }
      } finally {
        if (isActive) {
          setLoading(false);
        }
      }
    }

    fetchBookings();

    return () => {
      isActive = false;
    };
  }, [scope, status, page, reloadKey]);

  function updateById(setter, id, value) {
    setter((current) => ({
      ...current,
      [id]: value,
    }));
  }

  async function runAction(id, action) {
    setBusyId(id);
    setActionError("");

    try {
      const result = await action();

      setStartCodes((current) => ({
        ...current,
        [id]: "",
      }));

      setCancelForms((current) => ({
        ...current,
        [id]: {
          reason_code: "",
          note: "",
        },
      }));

      setReloadKey((current) => current + 1);

      return result;
    } catch (err) {
      setActionError(getErrorMessage(err));
      return null;
    } finally {
      setBusyId(null);
    }
  }

  async function handleStart(id) {
    const code = startCodes[id] || "";

    if (!/^\d{6}$/.test(code)) {
      setActionError(
        "Enter the six-digit code provided by the customer."
      );
      return;
    }

    await runAction(id, () => startProviderBooking(id, code));
  }

  async function handleComplete(id) {
    const form = completionForms[id] || emptyCompletionForm;

    const subtotal = Number(form.service_subtotal);
    const discount = Number(form.discount_amount);
    const tax = Number(form.tax_amount);

    if (
      form.service_subtotal === "" ||
      !Number.isFinite(subtotal) ||
      subtotal < 0
    ) {
      setActionError("Enter a valid service subtotal.");
      return;
    }

    if (
      !Number.isFinite(discount) ||
      discount < 0 ||
      discount > subtotal
    ) {
      setActionError(
        "Discount must be between zero and the service subtotal."
      );
      return;
    }

    if (!Number.isFinite(tax) || tax < 0) {
      setActionError("Enter a valid tax amount.");
      return;
    }

    if (!form.work_description.trim()) {
      setActionError("Please describe the work completed.");
      return;
    }

    const result = await runAction(id, () =>
      completeProviderBooking(id, {
        service_subtotal: subtotal.toFixed(2),
        discount_amount: discount.toFixed(2),
        tax_amount: tax.toFixed(2),
        work_description: form.work_description.trim(),
        note: form.note.trim(),
      })
    );

    if (result) {
      setSubmittedReports((current) => ({
        ...current,
        [id]: result,
      }));
    }
  }

  function handleCancel(id) {
    const form = cancelForms[id] || {
      reason_code: "",
      note: "",
    };

    if (!form.reason_code) {
      setActionError("Please select a cancellation reason.");
      return;
    }

    if (!window.confirm("Are you sure you want to cancel this booking?")) {
      return;
    }

    runAction(id, () =>
      cancelProviderBooking(id, {
        reason_code: form.reason_code,
        note: form.note.trim(),
      })
    );
  }

  function changeScope(nextScope) {
    setScope(nextScope);
    setPage(1);
    setStatus("");
  }

  function changeStatus(nextStatus) {
    setStatus(nextStatus);
    setPage(1);
  }

  if (loading && bookings.length === 0 && !error) {
    return <Spinner label="Loading your bookings…" />;
  }

  return (
    <section className="provider-bookings-page">
      <div className="provider-bookings-page__heading">
        <div>
          <p className="bookings-page__eyebrow">PROVIDER PORTAL</p>
          <h2>My Bookings</h2>
          <p>Manage the service bookings you have accepted.</p>
        </div>

        <Button
          disabled={loading || busyId !== null}
          onClick={() => setReloadKey((current) => current + 1)}
        >
          {loading ? "Refreshing…" : "Refresh"}
        </Button>
      </div>

      <div className="provider-bookings-toolbar">
        <div className="provider-bookings-tabs">
          <button
            type="button"
            className={scope === "upcoming" ? "is-active" : ""}
            onClick={() => changeScope("upcoming")}
          >
            Upcoming
          </button>

          <button
            type="button"
            className={scope === "history" ? "is-active" : ""}
            onClick={() => changeScope("history")}
          >
            History
          </button>
        </div>

        <label className="provider-bookings-filter">
          Status

          <select
            value={status}
            onChange={(event) => changeStatus(event.target.value)}
          >
            <option value="">All statuses</option>
            <option value="accepted">Accepted</option>
            <option value="in_progress">In progress</option>
            <option value="completed">Completed</option>
            <option value="cancelled">Cancelled</option>
          </select>
        </label>
      </div>

      <ErrorMessage message={error || actionError} />

      {loading && bookings.length > 0 && (
        <Spinner label="Refreshing bookings…" />
      )}

      {!loading && bookings.length === 0 && !error && (
        <div className="provider-bookings-empty">
          <h3>No bookings found</h3>

          <p>
            {scope === "upcoming"
              ? "Bookings you accept will appear here."
              : "Your completed and past bookings will appear here."}
          </p>
        </div>
      )}

      <div className="provider-bookings-list">
        {bookings.map((booking) => (
          <BookingCard
            key={booking.id}
            booking={booking}
            reasons={reasons}
            busy={busyId === booking.id}
            startCode={startCodes[booking.id] || ""}
            completionForm={
              completionForms[booking.id] || emptyCompletionForm
            }
            submittedReport={
              booking.completion_report ?? submittedReports[booking.id]
            }
            cancelForm={
              cancelForms[booking.id] || {
                reason_code: "",
                note: "",
              }
            }
            onStartCodeChange={(id, value) =>
              updateById(setStartCodes, id, value)
            }
            onCompletionFormChange={(id, value) =>
              updateById(setCompletionForms, id, value)
            }
            onCancelFormChange={(id, value) =>
              updateById(setCancelForms, id, value)
            }
            onStart={handleStart}
            onComplete={handleComplete}
            onCancel={handleCancel}
          />
        ))}
      </div>

      {(pagination.previous || pagination.next) && (
        <div className="provider-bookings-pagination">
          <Button
            disabled={!pagination.previous || loading}
            onClick={() =>
              setPage((current) => Math.max(1, current - 1))
            }
          >
            Previous
          </Button>

          <span>{pagination.count} booking(s)</span>

          <Button
            disabled={!pagination.next || loading}
            onClick={() => setPage((current) => current + 1)}
          >
            Next
          </Button>
        </div>
      )}
    </section>
  );
}
