import { useEffect, useState } from "react";
import {
  listAdminReviews,
  moderateAdminReview,
} from "../../api/reviews";
import Spinner from "../../components/Spinner";
import "../../styles/reviews.css";
import ErrorMessage from "../../components/ErrorMessage";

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

function dateTime(value) {
  if (!value) return "Date unavailable";

  const date = new Date(value);

  return Number.isNaN(date.getTime())
    ? "Date unavailable"
    : date.toLocaleString("en-IN", {
        day: "numeric",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
}

export default function AdminReviews() {
  const [visibility, setVisibility] = useState("");
  const [rating, setRating] = useState("");
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);

  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState("");
  const [actionError, setActionError] = useState("");
  const [actionMessage, setActionMessage] = useState("");
  const [notes, setNotes] = useState({});
  const [submittingId, setSubmittingId] = useState(null);

  useEffect(() => {
    let active = true;

    async function loadReviews() {
      setLoading(true);
      setPageError("");

      try {
        const result = await listAdminReviews({
          ...(visibility !== "" ? { is_visible: visibility } : {}),
          ...(rating ? { rating } : {}),
          ...(search ? { search } : {}),
          page,
          page_size: 20,
        });

        if (active) setData(result);
      } catch (error) {
        if (active) setPageError(errorText(error));
      } finally {
        if (active) setLoading(false);
      }
    }

    loadReviews();

    return () => {
      active = false;
    };
  }, [visibility, rating, search, page]);

  const reviews = Array.isArray(data) ? data : data?.results || [];
  const count = data?.count ?? reviews.length;
  const hasNext = Boolean(data?.next);
  const hasPrevious = Boolean(data?.previous);

  function applySearch(event) {
    event.preventDefault();
    setPage(1);
    setSearch(searchInput.trim());
  }

  async function changeVisibility(review) {
    const nextVisibility = !review.is_visible;
    const note = (notes[review.id] || "").trim();

    setActionError("");
    setActionMessage("");
    setSubmittingId(review.id);

    try {
      await moderateAdminReview(review.id, {
        is_visible: nextVisibility,
        moderation_note: note,
      });

      setData((current) => {
        if (!current) return current;

        const currentRows = Array.isArray(current)
          ? current
          : current.results || [];

        const updatedRows = currentRows.map((item) =>
          item.id === review.id
            ? { ...item, is_visible: nextVisibility, moderation_note: note }
            : item
        );

        return Array.isArray(current)
          ? updatedRows
          : { ...current, results: updatedRows };
      });

      setActionMessage(
        nextVisibility
          ? "Review restored and visible to customers and providers."
          : "Review hidden successfully."
      );

      setNotes((current) => ({ ...current, [review.id]: "" }));
    } catch (error) {
      setActionError(errorText(error));
    } finally {
      setSubmittingId(null);
    }
  }

  function changeFilter(setter, value) {
    setter(value);
    setPage(1);
  }

  return (
    <section className="page reviews-page admin-reviews-page">
      <div className="reviews-page__heading">
        <div>
          <h1>Reviews &amp; Ratings</h1>
          <p className="muted">
            Review customer feedback and manage visibility.
          </p>
        </div>

        <div className="reviews-count">
          <strong>{count}</strong>
          <span className="muted">matching review{count === 1 ? "" : "s"}</span>
        </div>
      </div>

      <form className="reviews-toolbar" onSubmit={applySearch}>
        <label className="reviews-search">
          Search reviews
          <input
            type="search"
            value={searchInput}
            onChange={(event) => setSearchInput(event.target.value)}
            placeholder="Booking, customer, provider or comment"
          />
        </label>

        <label>
          Visibility
          <select
            value={visibility}
            onChange={(event) =>
              changeFilter(setVisibility, event.target.value)
            }
          >
            <option value="">All reviews</option>
            <option value="true">Visible</option>
            <option value="false">Hidden</option>
          </select>
        </label>

        <label>
          Rating
          <select
            value={rating}
            onChange={(event) => changeFilter(setRating, event.target.value)}
          >
            <option value="">All ratings</option>
            {[5, 4, 3, 2, 1].map((value) => (
              <option key={value} value={value}>
                {value} star{value === 1 ? "" : "s"}
              </option>
            ))}
          </select>
        </label>

        <button type="submit" className="btn btn--primary">
          Search
        </button>
      </form>

      {actionMessage && (
        <p className="bookings-message" role="status">
          {actionMessage}
        </p>
      )}

      {actionError && (
        <p className="bookings-message bookings-message--error" role="alert">
          {actionError}
        </p>
      )}

      {loading ? (
        <Spinner />
      ) : pageError ? (
        <ErrorMessage message={pageError} />
      ) : reviews.length === 0 ? (
        <div className="reviews-empty">
          <h2>No reviews found</h2>
          <p className="muted">Try changing the filters or search phrase.</p>
        </div>
      ) : (
        <>
          <div className="reviews-list">
            {reviews.map((review) => (
              <article className="review-card admin-review-card" key={review.id}>
                <div className="review-card__top">
                  <div>
                    <h2>
                      {review.service_name || "Service"} · Booking{" "}
                      {review.booking_reference || `#${review.booking}`}
                    </h2>
                    <p className="muted">
                      Customer: {review.customer_name || "Unknown"}
                    </p>
                    <p className="muted">
                      Provider: {review.provider_name || "Unknown"}
                    </p>
                  </div>

                  <div className="review-card__rating">
                    <strong>{review.rating}/5</strong>
                    <span aria-label={`${review.rating} out of 5 stars`}>
                      {"★".repeat(review.rating)}
                    </span>
                  </div>
                </div>

                {review.comment ? (
                  <p className="review-card__comment">{review.comment}</p>
                ) : (
                  <p className="muted">No written comment.</p>
                )}

                <div className="admin-review-card__meta">
                  <span className="muted">
                    Submitted {dateTime(review.created_at)}
                  </span>
                  <span
                    className={
                      review.is_visible
                        ? "review-visibility is-visible"
                        : "review-visibility is-hidden"
                    }
                  >
                    {review.is_visible ? "Visible" : "Hidden"}
                  </span>
                </div>

                {review.moderation_note && (
                  <p className="admin-review-card__note">
                    <strong>Moderation note:</strong> {review.moderation_note}
                  </p>
                )}

                <label className="admin-review-card__note-input">
                  Moderation note (optional)
                  <input
                    type="text"
                    maxLength={500}
                    value={notes[review.id] || ""}
                    onChange={(event) =>
                      setNotes((current) => ({
                        ...current,
                        [review.id]: event.target.value,
                      }))
                    }
                    placeholder="Reason for hiding or restoring this review"
                    disabled={submittingId === review.id}
                  />
                </label>

                <div className="admin-review-card__actions">
                  <button
                    type="button"
                    className={
                      review.is_visible
                        ? "btn btn--ghost"
                        : "btn btn--primary"
                    }
                    disabled={submittingId === review.id}
                    onClick={() => changeVisibility(review)}
                  >
                    {submittingId === review.id
                      ? "Saving..."
                      : review.is_visible
                        ? "Hide review"
                        : "Restore review"}
                  </button>
                </div>
              </article>
            ))}
          </div>

          <div className="reviews-pagination">
            <button
              type="button"
              className="btn btn--ghost"
              disabled={!hasPrevious || loading}
              onClick={() => setPage((current) => Math.max(1, current - 1))}
            >
              Previous
            </button>
            <span className="muted">Page {page}</span>
            <button
              type="button"
              className="btn btn--ghost"
              disabled={!hasNext || loading}
              onClick={() => setPage((current) => current + 1)}
            >
              Next
            </button>
          </div>
        </>
      )}
    </section>
  );
}
