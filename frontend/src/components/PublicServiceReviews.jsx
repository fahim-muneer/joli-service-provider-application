
import { useEffect, useState } from "react";

import { listPublicServiceReviews } from "../api/reviews";
import { getErrorMessage } from "../utils/errors";

import "../styles/reviews.css";

const PAGE_SIZE = 5;

const formatDate = (value) => {
  if (!value) return "";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) return "";

  return date.toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
};

function RatingStars({ rating }) {
  const value = Math.max(
    0,
    Math.min(5, Math.round(Number(rating) || 0))
  );

  return (
    <span
      className="public-review__stars"
      aria-label={`${value} out of 5 stars`}
    >
      {"★".repeat(value)}
      <span className="public-review__stars-empty">
        {"★".repeat(5 - value)}
      </span>
    </span>
  );
}

export default function PublicServiceReviews({ serviceId }) {
  const [page, setPage] = useState(1);
  const [retry, setRetry] = useState(0);

  const [state, setState] = useState({
    status: "loading",
    data: null,
    error: "",
  });

  useEffect(() => {
    let cancelled = false;

    listPublicServiceReviews(serviceId, {
      page,
      page_size: PAGE_SIZE,
    })
      .then((data) => {
        if (!cancelled) {
          setState({
            status: "ready",
            data,
            error: "",
          });
        }
      })
      .catch((error) => {
        if (!cancelled) {
          setState({
            status: "error",
            data: null,
            error: getErrorMessage(error),
          });
        }
      });

    return () => {
      cancelled = true;
    };
  }, [serviceId, page, retry]);

  const changePage = (nextPage) => {
    setState({
      status: "loading",
      data: null,
      error: "",
    });

    setPage(nextPage);
  };

  const retryRequest = () => {
    setState({
      status: "loading",
      data: null,
      error: "",
    });

    setRetry((current) => current + 1);
  };

  return (
    <section
      className="public-reviews"
      aria-labelledby="public-reviews-title"
    >
      <div className="public-reviews__heading">
        <div>
          <h2 id="public-reviews-title">Customer reviews</h2>
          <p className="muted">
            Ratings and feedback from customers who used this service.
          </p>
        </div>
      </div>

      {state.status === "loading" && (
        <p className="public-reviews__message" role="status">
          Loading customer reviews…
        </p>
      )}

      {state.status === "error" && (
        <div className="public-reviews__message public-reviews__message--error">
          <p>{state.error}</p>
          <button
            type="button"
            className="btn btn--ghost btn--small"
            onClick={retryRequest}
          >
            Try again
          </button>
        </div>
      )}

      {state.status === "ready" && (
        <>
          <div className="public-reviews__summary">
            <div className="public-reviews__average">
              <strong>
                {Number(state.data.average_rating).toFixed(1)}
              </strong>

              <RatingStars
                rating={state.data.average_rating}
              />

              <span>
                {state.data.total_reviews}{" "}
                {state.data.total_reviews === 1 ? "review" : "reviews"}
              </span>
            </div>

            <div
              className="public-reviews__distribution"
              aria-label="Rating distribution"
            >
              {[5, 4, 3, 2, 1].map((rating) => {
                const count =
                  state.data.rating_distribution?.[String(rating)] ?? 0;

                const total = state.data.total_reviews ?? 0;

                const percentage = total
                  ? (count / total) * 100
                  : 0;

                return (
                  <div
                    className="public-reviews__distribution-row"
                    key={rating}
                  >
                    <span>{rating} ★</span>

                    <div className="public-reviews__bar">
                      <span
                        style={{ width: `${percentage}%` }}
                      />
                    </div>

                    <span className="public-reviews__distribution-count">
                      {count}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>

          {state.data.results.length === 0 ? (
            <div className="reviews-empty">
              <h3>No reviews yet</h3>
              <p>
                Be the first customer to share feedback about this service.
              </p>
            </div>
          ) : (
            <div className="public-reviews__list">
              {state.data.results.map((review) => (
                <article
                  className="public-review"
                  key={review.id}
                >
                  <div className="public-review__top">
                    <div>
                      <h3>{review.customer_name || "Customer"}</h3>

                      {review.created_at && (
                        <time
                          className="review-card__date"
                          dateTime={review.created_at}
                        >
                          {formatDate(review.created_at)}
                        </time>
                      )}
                    </div>

                    <div className="public-review__rating">
                      <RatingStars rating={review.rating} />
                      <span>{review.rating}/5</span>
                    </div>
                  </div>

                  {review.comment && (
                    <p className="review-card__comment">
                      {review.comment}
                    </p>
                  )}
                </article>
              ))}
            </div>
          )}

          {state.data.count > PAGE_SIZE && (
            <nav
              className="reviews-pagination"
              aria-label="Review pages"
            >
              <button
                type="button"
                className="btn btn--ghost btn--small"
                disabled={!state.data.previous}
                onClick={() => changePage(page - 1)}
              >
                Previous
              </button>

              <span>
                Page {page} of{" "}
                {Math.ceil(state.data.count / PAGE_SIZE)}
              </span>

              <button
                type="button"
                className="btn btn--ghost btn--small"
                disabled={!state.data.next}
                onClick={() => changePage(page + 1)}
              >
                Next
              </button>
            </nav>
          )}
        </>
      )}
    </section>
  );
}
