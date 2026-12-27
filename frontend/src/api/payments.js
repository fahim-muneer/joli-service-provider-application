
import { api } from "./client";

export const listPayments = () =>
  api.get("/payments/history/").then((response) => response.data);

export const listInvoices = () =>
  api.get("/invoices/").then((response) => response.data);

export const createInvoiceBalancePayment = (invoiceId, method = "razorpay") =>
  api
    .post(`/payments/invoices/${invoiceId}/balance/`, { method })
    .then((response) => response.data);

export const createRazorpayOrder = (paymentId) =>
  api
    .post(`/payments/${paymentId}/create-order/`)
    .then((response) => response.data);

export const verifyRazorpayPayment = (paymentId, payload) =>
  api
    .post(`/payments/${paymentId}/verify/`, payload)
    .then((response) => response.data);

export const downloadInvoicePdf = (invoiceId) =>
  api.get(`/invoices/${invoiceId}/pdf/`, {
    responseType: "blob",
  });
