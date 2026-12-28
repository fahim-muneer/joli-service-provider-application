import { useCallback, useEffect, useState } from "react";

import {

  createInvoiceBalancePayment,

  createRazorpayOrder,

  downloadInvoicePdf,

  listInvoices,

  listPayments,

  verifyRazorpayPayment,

} from "../api/payments";

import "../styles/customer-payments.css";



let razorpayScriptPromise;



function loadRazorpay() {

  if (window.Razorpay) return Promise.resolve(true);



  if (!razorpayScriptPromise) {

    razorpayScriptPromise = new Promise((resolve) => {

      const script = document.createElement("script");

      script.src = "https://checkout.razorpay.com/v1/checkout.js";

      script.async = true;

      script.onload = () => resolve(true);

      script.onerror = () => {

        razorpayScriptPromise = null;

        resolve(false);

      };

      document.body.appendChild(script);

    });

  }



  return razorpayScriptPromise;

}



function rows(data) {

  if (Array.isArray(data)) return data;

  if (Array.isArray(data?.results)) return data.results;

  return [];

}



function money(value, currency = "INR") {

  return new Intl.NumberFormat("en-IN", {

    style: "currency",

    currency,

    maximumFractionDigits: 2,

  }).format(Number(value || 0));

}



function errorMessage(error) {

  const data = error?.response?.data;



  if (typeof data?.detail === "string") return data.detail;

  if (typeof data?.message === "string") return data.message;



  if (data && typeof data === "object") {

    const first = Object.values(data)[0];

    if (Array.isArray(first)) return first[0];

    if (typeof first === "string") return first;

  }



  return "Unable to process the payment. Please try again.";

}



function delay(ms) {

  return new Promise((resolve) => setTimeout(resolve, ms));

}



export default function CustomerPaymentPanel({ bookingId }) {

  const [payments, setPayments] = useState([]);

  const [invoices, setInvoices] = useState([]);

  const [loading, setLoading] = useState(true);

  const [paying, setPaying] = useState(false);

  const [downloadingInvoice, setDownloadingInvoice] = useState(false);

  const [message, setMessage] = useState("");

  const [error, setError] = useState("");

  const [selectedMethod, setSelectedMethod] = useState("razorpay");





  const refreshData = useCallback(async () => {

    const [paymentData, invoiceData] = await Promise.all([

      listPayments(),

      listInvoices(),

    ]);



    const bookingPayments = rows(paymentData).filter(

      (payment) => Number(payment.booking) === Number(bookingId),

    );



    const bookingInvoices = rows(invoiceData).filter(

      (invoice) => Number(invoice.booking) === Number(bookingId),

    );



    setPayments(bookingPayments);

    setInvoices(bookingInvoices);



    return {

      payments: bookingPayments,

      invoices: bookingInvoices,

    };

  }, [bookingId]);



  useEffect(() => {

    let active = true;



    async function load() {

      setLoading(true);

      setError("");



      try {

        await refreshData();

      } catch (err) {

        if (active) setError(errorMessage(err));

      } finally {

        if (active) setLoading(false);

      }

    }



    load();



    return () => {

      active = false;

    };

  }, [refreshData]);



  const invoice = invoices[0] || null;



  const initialPayment = payments.find(

    (payment) =>

      ["advance", "full"].includes(payment.purpose) &&

      ["pending", "processing", "authorized"].includes(payment.status),

  );



  const capturedInitialPayment = payments.find(

    (payment) =>

      ["advance", "full"].includes(payment.purpose) &&

      payment.status === "captured",

  );



  const pendingBalancePayment = payments.find(

  (payment) =>

    payment.purpose === "balance" &&

    ["pending", "processing", "authorized"].includes(payment.status),

  );



  const outstanding = Number(invoice?.outstanding_balance || 0);



  async function handleDownloadInvoice() {

  if (!invoice || downloadingInvoice) return;



  setDownloadingInvoice(true);

  setError("");

  setMessage("");



  let objectUrl;



  try {

    const response = await downloadInvoicePdf(invoice.id);



    const blob = new Blob([response.data], {

      type: "application/pdf",

    });



    objectUrl = window.URL.createObjectURL(blob);



    const disposition = response.headers["content-disposition"] || "";

    const filenameMatch = disposition.match(/filename="?([^";]+)"?/i);



    const fallbackName = `invoice-${invoice.id}.pdf`;

    const filename = filenameMatch?.[1] || fallbackName;



    const link = document.createElement("a");

    link.href = objectUrl;

    link.download = filename;



    document.body.appendChild(link);

    link.click();

    link.remove();



    setMessage("Invoice PDF download started.");

  } catch {

    setError("Unable to download the invoice PDF. Please try again.");

  } finally {

    if (objectUrl) {

      window.setTimeout(() => {

        window.URL.revokeObjectURL(objectUrl);

      }, 1000);

    }



    setDownloadingInvoice(false);

  }

}





  async function waitForCapture(paymentId) {

    for (let attempt = 0; attempt < 10; attempt += 1) {

      await delay(2000);



      const data = await refreshData();

      const payment = data.payments.find(

        (item) => Number(item.id) === Number(paymentId),

      );



      if (payment?.status === "captured") {

        setMessage("Payment received successfully.");

        return true;

      }



      if (payment?.status === "failed") {

        setError("The payment failed. You can try again.");

        return false;

      }

    }



    setMessage(

      "Your payment verification was received. We are waiting for Razorpay to confirm the capture. Please refresh this page shortly.",

    );



    return false;

  }



  async function startCheckout(payment) {

    const available = await loadRazorpay();



    if (!available) {

      throw new Error(

        "Unable to load Razorpay Checkout. Check your internet connection and try again.",

      );

    }



    const order = await createRazorpayOrder(payment.id);



    if (!order.key_id || !order.order_id) {

      throw new Error("The server did not return a valid Razorpay order.");

    }



    const checkout = new window.Razorpay({

      key: order.key_id,

      amount: order.amount,

      currency: order.currency,

      name: "Joli",

      description: "Service booking payment",

      order_id: order.order_id,



      handler: async (response) => {

        setError("");

        setMessage("Verifying your payment...");



        try {

          await verifyRazorpayPayment(payment.id, {

            razorpay_order_id: response.razorpay_order_id,

            razorpay_payment_id: response.razorpay_payment_id,

            razorpay_signature: response.razorpay_signature,

          });



          await waitForCapture(payment.id);

        } catch (err) {

          setMessage("");

          setError(errorMessage(err));

          await refreshData();

        }

      },



      modal: {

        ondismiss: () => {

          setMessage("Checkout was closed. You can try again.");

        },

      },



      theme: {

        color: "#d9a900",

      },

    });



    checkout.on("payment.failed", (response) => {

      setMessage("");

      setError(

        response?.error?.description ||

          "Razorpay could not complete the payment. Please try again.",

      );

    });



    checkout.open();

  }



  async function handlePay() {

  setPaying(true);

  setError("");

  setMessage("");



  try {

    let payment = initialPayment || pendingBalancePayment;



    if (!payment && invoice && outstanding > 0) {

      const result = await createInvoiceBalancePayment(

        invoice.id,

        selectedMethod,

      );



      payment = result.payment;



      await refreshData();

    }



    if (!payment) {

      throw new Error(

        "There is no pending payment available for this booking.",

      );

    }



    if (payment.method === "cash") {

      setMessage(

        payment.status === "captured"

          ? "Cash payment has already been confirmed."

          : "Cash payment submitted. It is waiting for Joli admin confirmation.",

      );

      await refreshData();

      return;

    }



    if (payment.status !== "pending") {

      setMessage(

        `Your Razorpay payment is currently ${payment.status}. Please refresh shortly.`,

      );

      await refreshData();

      return;

    }



    await startCheckout(payment);

  } catch (err) {

    setError(errorMessage(err));

  } finally {

    setPaying(false);

  }

}



  if (loading) {

    return (

      <section className="booking-detail-card customer-payment">

        <h2>Payment</h2>

        <p className="muted">Loading payment details...</p>

      </section>

    );

  }



  return (

    <section className="booking-detail-card customer-payment">

      <div className="customer-payment__heading">

        <h2>Payment</h2>

        {invoice?.invoice_number && (

          <span className="customer-payment__invoice">

            {invoice.invoice_number}

          </span>

        )}

      </div>

      {invoice && (

        <button

          type="button"

          className="btn btn--ghost"

          onClick={handleDownloadInvoice}

          disabled={downloadingInvoice}

        >

          {downloadingInvoice ? "Preparing invoice PDF..." : "Download invoice PDF"}

        </button>

      )}



      {error && (

        <div className="bookings-message bookings-message--error" role="alert">

          {error}

        </div>

      )}



      {message && (

        <div className="bookings-message" role="status">

          {message}

        </div>

      )}



      {initialPayment ? (

        <>

          <p className="muted">

            Your booking requires an initial{" "}

            {initialPayment.purpose === "advance" ? "advance" : "full"} payment.

          </p>



          <div className="customer-payment__amount">

            {money(initialPayment.amount, initialPayment.currency)}

          </div>



          <p className="customer-payment__status">

            Status: <strong>{initialPayment.status}</strong>

          </p>



          <button

            type="button"

            className="btn btn--primary"

            onClick={handlePay}

            disabled={paying || initialPayment.status !== "pending"}

          >

            {paying ? "Opening checkout..." : "Pay with Razorpay"}

          </button>

        </>

      ) : invoice ? (

        <>

          <dl className="booking-detail-list customer-payment__summary">

            <div>

              <dt>Invoice total</dt>

              <dd>{money(invoice.total_amount, invoice.currency)}</dd>

            </div>

            <div>

              <dt>Amount paid</dt>

              <dd>{money(invoice.amount_paid, invoice.currency)}</dd>

            </div>

            <div className="booking-total">

              <dt>Outstanding balance</dt>

              <dd>{money(invoice.outstanding_balance, invoice.currency)}</dd>

            </div>

          </dl>



{pendingBalancePayment ? (

  <>

    <p className="customer-payment__status">

      Payment method:{" "}

      <strong>{pendingBalancePayment.method}</strong>

    </p>



    <p className="customer-payment__status">

      Payment status:{" "}

      <strong>{pendingBalancePayment.status}</strong>

    </p>



    {pendingBalancePayment.method === "cash" ? (

      <p className="customer-payment__notice">

        Cash payment is waiting for admin confirmation.

      </p>

    ) : (

      <button

        type="button"

        className="btn btn--primary"

        onClick={handlePay}

        disabled={paying || pendingBalancePayment.status !== "pending"}

      >

        {paying ? "Opening checkout..." : "Continue with Razorpay"}

      </button>

    )}

  </>

) : outstanding > 0 ? (

  <>

    <p className="customer-payment__status">

      Payment status: <strong>{invoice.payment_status}</strong>

    </p>



    {invoice.cash_allowed && (

      <label className="customer-payment__method">

        Payment method

        <select

          value={selectedMethod}

          onChange={(event) => setSelectedMethod(event.target.value)}

          disabled={paying}

        >

          <option value="razorpay">Razorpay (Online)</option>

          <option value="cash">Cash</option>

        </select>

      </label>

    )}



    <button

      type="button"

      className="btn btn--primary"

      onClick={handlePay}

      disabled={paying}

    >

      {paying

        ? selectedMethod === "cash"

          ? "Submitting..."

          : "Opening checkout..."

        : selectedMethod === "cash"

          ? "Submit cash payment"

          : "Pay outstanding balance"}

    </button>

  </>

) : (

  <p className="customer-payment__paid">

    <strong>Invoice fully paid.</strong>

  </p>

)}

        </>

      ) : capturedInitialPayment ? (

        <>

          <p className="customer-payment__paid">

            Your initial payment has been received.

          </p>

          <p className="muted">

            Your final invoice and any remaining balance will be available

            after the service is completed and the invoice is issued.

          </p>

        </>

      ) : (

        <p className="muted">

          No payment is currently due. If your service requires payment after

          completion, the invoice will appear here once it has been issued.

        </p>

      )}



      <button

        type="button"

        className="btn btn--ghost customer-payment__refresh"

        onClick={() => {

          setError("");

          setMessage("");

          refreshData().catch((err) => setError(errorMessage(err)));

        }}

      >

        Refresh payment status

      </button>

    </section>

  );

}