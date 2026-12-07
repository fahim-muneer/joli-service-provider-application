import { api } from "./client";

const data = (promise) => promise.then((response) => response.data);

// Customer: check whether a booking can be reviewed.
export const getBookingReviewEligibility = (bookingId) =>
  data(api.get(`/reviews/bookings/${bookingId}/`));

// Customer: submit one review for a completed booking.
export const createReview = (payload) =>
  data(api.post("/reviews/", payload));

// Provider: list the authenticated provider's visible reviews.
export const listProviderReviews = (params = {}) =>
  data(api.get("/reviews/provider/", { params }));

// Admin: list and filter reviews.
export const listAdminReviews = (params = {}) =>
  data(api.get("/reviews/admin/", { params }));

// Admin: hide or restore a review.
export const moderateAdminReview = (id, payload) =>
  data(api.post(`/reviews/admin/${id}/moderate/`, payload));

// Public: list visible reviews and rating summary for a service.
export const listPublicServiceReviews = (serviceId, params = {}) =>
  data(api.get(`/reviews/services/${serviceId}/`, { params }));