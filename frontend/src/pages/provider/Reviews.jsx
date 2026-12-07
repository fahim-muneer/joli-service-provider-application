import { useEffect, useState } from "react";
import { listProviderReviews } from "../../api/reviews";
import Spinner from "../../components/Spinner";
import "../../styles/reviews.css";
import ErrorMessage from "../../components/ErrorMessage";

const errorText = (error) =>
  error.response?.data?.detail ||
  error.response?.data?.message ||
  "Unable to load reviews. Please try again.";

function dateLabel(value) {
  if (!value) return "Date unavailable";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Date unavailable"
    : date.toLocaleDateString("en-IN", {
        day: "numeric",
        month: "short",
        year: "numeric",
      });
}

function ReviewCard({ review }) {
  return (
    <article className="review-card">
      <div className="review-card__top">
        <div>
          <h2>{review.service_name || "Service review"}</h2>
          <p className="muted">
            {review.customer_name || "Customer"} · Booking{" "}
            {review.booking_reference || `#${review.booking}`}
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

      <p className="review-card__date">Received {dateLabel(review.created_at)}</p>
    </article>
  );
}

export default function ProviderReviews() {
  const [rating, setRating] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;

    async function loadReviews() {
      setLoading(true);
      setError("");

      try {
        const result = await listProviderReviews({
          ...(rating ? { rating } : {}),
          page,
          page_size: 10,
        });

        if (active) setData(result);
      } catch (err) {
        if (active) setError(errorText(err));
      } finally {
        if (active) setLoading(false);
      }
    }

    loadReviews();

    return () => {
      active = false;
    };
  }, [rating, page]);

  const reviews = Array.isArray(data) ? data : data?.results || [];
  const count = data?.count ?? reviews.length;
  const hasNext = Boolean(data?.next);
  const hasPrevious = Boolean(data?.previous);

  function changeRating(value) {
    setRating(value);
    setPage(1);
  }

  return (
    <section className="page reviews-page">
      <div className="reviews-page__heading">
        <div>
          <h1>Customer reviews</h1>
          <p className="muted">
            Feedback customers have shared about your completed services.
          </p>
        </div>

        <div className="reviews-count">
          <strong>{count}</strong>
          <span className="muted">review{count === 1 ? "" : "s"}</span>
        </div>
      </div>

      <div className="reviews-toolbar">
        <label>
          Filter by rating
          <select
            value={rating}
            onChange={(event) => changeRating(event.target.value)}
          >
            <option value="">All ratings</option>
            {[5, 4, 3, 2, 1].map((value) => (
              <option key={value} value={value}>
                {value} star{value === 1 ? "" : "s"}
              </option>
            ))}
          </select>
        </label>
      </div>

      {loading ? (
        <Spinner />
      ) : error ? (
        <ErrorMessage message={error} />
      ) : reviews.length === 0 ? (
        <div className="reviews-empty">
          <h2>No reviews yet</h2>
          <p className="muted">
            Customer reviews will appear here after completed bookings are
            reviewed.
          </p>
        </div>
      ) : (
        <>
          <div className="reviews-list">
            {reviews.map((review) => (
              <ReviewCard key={review.id} review={review} />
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
