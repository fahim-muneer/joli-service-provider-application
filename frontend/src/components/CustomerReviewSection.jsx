import { useCallback, useEffect, useState } from "react";
import {
  createReview,
  getBookingReviewEligibility,
} from "../api/reviews";

function errorText(error) {
  const response = error?.response?.data;

  if (typeof response?.detail === "string") return response.detail;
  if (typeof response?.message === "string") return response.message;

  if (response && typeof response === "object") {
    const firstValue = Object.values(response)[0];

    if (Array.isArray(firstValue)) return firstValue[0];
    if (typeof firstValue === "string") return firstValue;
  }

  return "Something went wrong. Please try again.";
}

function formatDate(value) {
  if (!value) return "Date unavailable";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) return "Date unavailable";

  return date.toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function Stars({ rating }) {
  return (
    <span
      className="review-stars"
      aria-label={`${rating} out of 5 stars`}
    >
      {"★".repeat(rating)}
      <span className="review-stars__empty">
        {"★".repeat(5 - rating)}
      </span>
    </span>
  );
}

export default function CustomerReviewSection({ bookingId }) {
  const [eligibility, setEligibility] = useState(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [rating, setRating] = useState(5);
  const [comment, setComment] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const loadEligibility = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const result = await getBookingReviewEligibility(bookingId);
      setEligibility(result);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setLoading(false);
    }
  }, [bookingId]);

  useEffect(() => {
    let active = true;

    getBookingReviewEligibility(bookingId)
      .then((result) => {
        if (active) setEligibility(result);
      })
      .catch((err) => {
        if (active) setError(errorText(err));
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [bookingId]);

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setMessage("");

    if (!Number.isInteger(rating) || rating < 1 || rating > 5) {
      setError("Please select a rating from 1 to 5.");
      return;
    }

    setSubmitting(true);

    try {
      const review = await createReview({
        booking_id: Number(bookingId),
        rating,
        comment: comment.trim(),
      });

      setEligibility({
        review,
        can_review: false,
        reason: "already_reviewed",
      });
      setMessage("Thank you. Your review has been submitted.");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSubmitting(false);
    }
  }

  if (loading) {
    return (
      <section className="booking-detail-card customer-review">
        <h2>Review your experience</h2>
        <p className="muted">Checking review availability...</p>
      </section>
    );
  }

  if (error && !eligibility) {
    return (
      <section className="booking-detail-card customer-review">
        <h2>Review your experience</h2>
        <p className="bookings-message bookings-message--error" role="alert">
          {error}
        </p>
        <button
          type="button"
          className="btn btn--ghost"
          onClick={loadEligibility}
        >
          Try again
        </button>
      </section>
    );
  }

  if (eligibility?.review) {
    const review = eligibility.review;

    return (
      <section className="booking-detail-card customer-review">
        <h2>Your review</h2>

        <div className="customer-review__submitted">
          <Stars rating={review.rating} />
          <span className="muted">
            Submitted {formatDate(review.created_at)}
          </span>
        </div>

        {review.comment ? (
          <p className="customer-review__comment">{review.comment}</p>
        ) : (
          <p className="muted">You submitted a rating without a comment.</p>
        )}

        <p className="customer-review__thanks">
          Thank you for sharing your experience.
        </p>
      </section>
    );
  }

  if (!eligibility?.can_review) {
    return null;
  }

  return (
    <section className="booking-detail-card customer-review">
      <h2>Review your experience</h2>
      <p className="muted">
        How was your service? Your feedback helps other customers.
      </p>

      {message && (
        <p className="bookings-message" role="status">
          {message}
        </p>
      )}

      {error && (
        <p className="bookings-message bookings-message--error" role="alert">
          {error}
        </p>
      )}

      <form className="customer-review__form" onSubmit={handleSubmit}>
        <fieldset className="customer-review__rating">
          <legend>Your rating</legend>

          <div className="customer-review__stars">
            {[1, 2, 3, 4, 5].map((value) => (
              <button
                key={value}
                type="button"
                className={
                  value <= rating
                    ? "customer-review__star is-selected"
                    : "customer-review__star"
                }
                aria-label={`${value} star${value === 1 ? "" : "s"}`}
                aria-pressed={rating === value}
                onClick={() => setRating(value)}
                disabled={submitting}
              >
                ★
              </button>
            ))}
          </div>
        </fieldset>

        <label className="customer-review__comment-label">
          Your feedback (optional)
          <textarea
            rows="4"
            maxLength={2000}
            value={comment}
            onChange={(event) => setComment(event.target.value)}
            placeholder="Tell us about your experience..."
            disabled={submitting}
          />
          <span className="muted customer-review__counter">
            {comment.length}/2000
          </span>
        </label>

        <button
          type="submit"
          className="btn btn--primary"
          disabled={submitting}
        >
          {submitting ? "Submitting..." : "Submit review"}
        </button>
      </form>
    </section>
  );
}
