import { api } from "./client";
import { clean } from "./params";

// Admin portal: /providers/admin/...
const data = (promise) => promise.then((r) => r.data);

/** Paginated { count, next, previous, results }. status: pending | under_review | approved | rejected | suspended */
export const listProviders = ({ status, search, page, pageSize } = {}) =>
  data(api.get("/providers/admin/providers/", { params: clean({ status, search, page, page_size: pageSize }) }));
export const getProvider = (id) => data(api.get(`/providers/admin/providers/${id}/`));

// Every action answers with the provider's fresh detail.
export const approveProvider = (id, note = "") => data(api.post(`/providers/admin/providers/${id}/approve/`, { note }));
export const rejectProvider = (id, reason) => data(api.post(`/providers/admin/providers/${id}/reject/`, { reason }));
export const suspendProvider = (id, reason) => data(api.post(`/providers/admin/providers/${id}/suspend/`, { reason }));
export const reinstateProvider = (id, note = "") => data(api.post(`/providers/admin/providers/${id}/reinstate/`, { note }));

/** decision: "approved" | "rejected" (a reason is required to reject). */
export const reviewDocument = (id, { decision, reason = "", remark = "" }) =>
  data(api.post(`/providers/admin/documents/${id}/review/`, { decision, reason, remark }));


// ------------------------- Category management -------------------------

/** Paginated category list. isActive: true | false | undefined */
export const listAdminCategories = ({
  search,
  isActive,
  page,
  pageSize,
} = {}) =>
  data(
    api.get("/services/admin/categories/", {
      params: clean({
        search,
        is_active: isActive,
        page,
        page_size: pageSize,
      }),
    }),
  );

export const createCategory = (payload) =>
  data(api.post("/services/admin/categories/", payload));

export const updateCategory = (id, payload) =>
  data(api.patch(`/services/admin/categories/${id}/`, payload));

export const archiveCategory = (id) =>
  data(api.delete(`/services/admin/categories/${id}/`));


// ------------------------- Service management -------------------------

/** Paginated admin service list. */
export const listAdminServices = ({
  search,
  category,
  isActive,
  page,
  pageSize,
} = {}) =>
  data(
    api.get("/services/admin/services/", {
      params: clean({
        search,
        category,
        is_active: isActive,
        page,
        page_size: pageSize,
      }),
    }),
  );

/** Create a service. */
export const createAdminService = (payload) =>
  data(api.post("/services/admin/services/", payload));

/** Update a service. */
export const updateAdminService = (id, payload) =>
  data(api.patch(`/services/admin/services/${id}/`, payload));

/** Archive a service (the backend preserves the database record). */
export const archiveAdminService = (id) =>
  data(api.delete(`/services/admin/services/${id}/`));


// ------------------------- Booking management -------------------------

/** Paginated admin booking list. */
export const listAdminBookings = ({ status, search, page, pageSize } = {}) =>
  data(
    api.get("/bookings/admin/bookings/", {
      params: clean({
        status,
        search,
        page,
        page_size: pageSize,
      }),
    }),
  );

/** Get complete booking details. */
export const getAdminBooking = (id) =>
  data(api.get(`/bookings/admin/bookings/${id}/`));

/** Cancel a booking from the admin portal. */
export const cancelAdminBooking = (id, { reason_code, note }) =>
  data(
    api.post(`/bookings/admin/bookings/${id}/cancel/`, {
      reason_code,
      note,
    }),
  );

// ------------------------- Provider payouts -------------------------

/** List admin payouts. */
export const listAdminPayouts = ({
  status,
  providerId,
  currency,
  page,
  pageSize,
} = {}) =>
  data(
    api.get("/commissions/admin/payouts/", {
      params: clean({
        status,
        provider_id: providerId,
        currency,
        page,
        page_size: pageSize,
      }),
    }),
  );

/** Get one payout with its earning and recovery allocations. */
export const getAdminPayout = (id) =>
  data(api.get(`/commissions/admin/payouts/${id}/`));

/** Get unreserved earnings and outstanding recovery debits. */
export const getAdminPayoutEligibility = (providerId, currency = "INR") =>
  data(
    api.get("/commissions/admin/payouts/eligible/", {
      params: {
        provider_id: providerId,
        currency,
      },
    }),
  );

/** Create a draft payout. */
export const createAdminPayout = (payload) =>
  data(api.post("/commissions/admin/payouts/", payload));

/** Move a draft payout into processing. */
export const processAdminPayout = (id) =>
  data(api.post(`/commissions/admin/payouts/${id}/processing/`));

/** Confirm an externally completed bank transfer or UPI payment. */
export const confirmAdminPayout = (id, paymentReference) =>
  data(
    api.post(`/commissions/admin/payouts/${id}/confirm/`, {
      payment_reference: paymentReference,
      confirmed: true,
    }),
  );

/** Mark a payout as failed. */
export const failAdminPayout = (id, failureReason) =>
  data(
    api.post(`/commissions/admin/payouts/${id}/fail/`, {
      failure_reason: failureReason,
    }),
  );

/** Cancel a draft or processing payout. */
export const cancelAdminPayout = (id) =>
  data(api.post(`/commissions/admin/payouts/${id}/cancel/`));

// ------------------------- Completion report review -------------------------

/** Paginated completion reports. status: pending | approved | rejected */
export const listAdminCompletionReports = ({
  status,
  page,
  pageSize,
} = {}) =>
  data(
    api.get("/bookings/admin/completion-reports/", {
      params: clean({
        status,
        page,
        page_size: pageSize,
      }),
    }),
  );

/** Approve a provider's completion report. */
export const approveCompletionReport = (id, reviewNote = "") =>
  data(
    api.post(`/bookings/admin/completion-reports/${id}/approve/`, {
      review_note: reviewNote,
    }),
  );

/** Reject a provider's completion report. A reason is required. */
export const rejectCompletionReport = (id, reason) =>
  data(
    api.post(`/bookings/admin/completion-reports/${id}/reject/`, {
      reason,
    }),
  );

/** Booking and customer-payment metrics for the admin dashboard. */
export const getAdminDashboardSummary = () =>
  data(api.get("/payments/admin/summary/"));

/** Customer payment transactions for the admin portal. */
export const listAdminCustomerPayments = ({
  status,
  method,
  search,
  page,
  pageSize,
} = {}) =>
  data(
    api.get("/payments/admin/", {
      params: clean({
        status,
        method,
        search,
        page,
        page_size: pageSize,
      }),
    }),
  ).then((response) => {
    // Support both DRF paginated responses and plain list responses.
    if (Array.isArray(response)) {
      return {
        count: response.length,
        next: null,
        previous: null,
        results: response,
      };
    }

    if (response && Array.isArray(response.results)) {
      return response;
    }

    throw new Error("Unexpected customer payments API response.");
  });

  /**
 * Retrieve one customer payment with attempts and refunds.
 */
export const getAdminCustomerPayment = (id) =>
  data(api.get(`/payments/admin/${id}/`));


/** Confirm physical cash received for a customer payment. */
export const confirmAdminCashPayment = (id, receiptReference = "") =>
  data(
    api.post(`/payments/${id}/confirm-cash/`, {
      receipt_reference: receiptReference.trim(),
    }),
  );


// ------------------------- Customer management -------------------------

/** Paginated admin customer list. status: active | suspended | all */
export const listAdminCustomers = ({
  status,
  search,
  page,
  pageSize,
} = {}) =>
  data(
    api.get("/users/admin/customers/", {
      params: clean({
        status,
        search,
        page,
        page_size: pageSize,
      }),
    }),
  );

/** Retrieve one customer's details and recent booking history. */
export const getAdminCustomer = (id) =>
  data(api.get(`/users/admin/customers/${id}/`));

/** Suspend a customer. A reason is required. */
export const suspendAdminCustomer = (id, reason) =>
  data(
    api.post(`/users/admin/customers/${id}/suspend/`, {
      reason,
    }),
  );

/** Reinstate a suspended customer. */
export const reinstateAdminCustomer = (id, note = "") =>
  data(
    api.post(`/users/admin/customers/${id}/reinstate/`, {
      note,
    }),
  );


  // ------------------------- Area management -------------------------

/** Paginated admin area list. */
export const listAdminAreas = ({
  city,
  search,
  isActive,
  page,
  pageSize,
} = {}) =>
  data(
    api.get("/locations/admin/areas/", {
      params: clean({
        city,
        search,
        is_active: isActive,
        page,
        page_size: pageSize,
      }),
    }),
  );

/** Paginated admin city list, used by the area management filters/forms. */
export const listAdminCities = ({
  search,
  isActive,
  page,
  pageSize,
} = {}) =>
  data(
    api.get("/locations/admin/cities/", {
      params: clean({
        search,
        is_active: isActive,
        page,
        page_size: pageSize,
      }),
    }),
  );

/** Create an area. */
export const createAdminArea = (payload) =>
  data(api.post("/locations/admin/areas/", payload));

/** Update an area. */
export const updateAdminArea = (id, payload) =>
  data(api.patch(`/locations/admin/areas/${id}/`, payload));

/** Archive an area. The backend sets is_active=false; it does not delete it. */
export const archiveAdminArea = (id) =>
  data(api.delete(`/locations/admin/areas/${id}/`));


// ------------------------- City management -------------------------

/** Create a city. */
export const createAdminCity = (payload) =>
  data(api.post("/locations/admin/cities/", payload));

/** Update a city. */
export const updateAdminCity = (id, payload) =>
  data(api.patch(`/locations/admin/cities/${id}/`, payload));

/** Archive a city without deleting its database record. */
export const archiveAdminCity = (id) =>
  data(api.delete(`/locations/admin/cities/${id}/`));


// ------------------------- Financial settings -------------------------

/** List global and service-specific payment policies. */
export const listAdminPaymentPolicies = () =>
  data(api.get("/payments/admin/policies/"));

/** Create a payment policy. */
export const createAdminPaymentPolicy = (payload) =>
  data(api.post("/payments/admin/policies/", payload));

/** Update an existing payment policy. */
export const updateAdminPaymentPolicy = (id, payload) =>
  data(api.patch(`/payments/admin/policies/${id}/`, payload));

/** List historical commission rules. */
export const listAdminCommissionRules = () =>
  data(api.get("/commissions/admin/rules/"));

/** Create a new dated commission rule. */
export const createAdminCommissionRule = (payload) =>
  data(api.post("/commissions/admin/rules/", payload));



/** Create an idempotent admin refund request. */
export const createAdminRefundRequest = (
  paymentId,
  payload,
  idempotencyKey,
) =>
  data(
    api.post(
      `/payments/admin/${paymentId}/refunds/`,
      payload,
      {
        headers: {
          "Idempotency-Key": idempotencyKey,
        },
      },
    ),
  );

/** Process or safely retry a Razorpay refund. */
export const processAdminRazorpayRefund = (refundId) =>
  data(
    api.post(`/payments/admin/refunds/${refundId}/process/`),
  );

/** Confirm that a cash refund was physically returned. */
export const confirmAdminCashRefund = (refundId) =>
  data(
    api.post(`/payments/admin/refunds/${refundId}/cash-confirm/`),
  );

/** Cancel a refund before it enters processing. */
export const cancelAdminRefund = (refundId) =>
  data(
    api.post(`/payments/admin/refunds/${refundId}/cancel/`),
  );
// ------------------------- Provider payout destinations -------------------------

/** Paginated provider bank and UPI destinations. List values are always masked. */
export const listAdminPayoutDestinations = ({
  status,
  method,
  page,
  pageSize,
} = {}) =>
  data(
    api.get("/providers/admin/payout-destinations/", {
      params: clean({
        status,
        method,
        page,
        page_size: pageSize,
      }),
    }),
  );

/** Retrieve full payout destination details. Admin-only endpoint. */
export const getAdminPayoutDestination = (id) =>
  data(api.get(`/providers/admin/payout-destinations/${id}/`));

/** Approve or reject a pending payout destination. */
export const reviewAdminPayoutDestination = (
  id,
  { decision, reason = "" },
) =>
  data(
    api.post(`/providers/admin/payout-destinations/${id}/review/`, {
      decision,
      reason,
    }),
  );
