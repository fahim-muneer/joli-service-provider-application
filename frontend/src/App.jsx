import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import AdminShell from "./components/portal/AdminShell";
import AuthFrame from "./components/portal/AuthFrame";
import ProviderShell from "./components/portal/ProviderShell";
import ProtectedRoute from "./components/ProtectedRoute";
import Home from "./pages/Home";
import Login from "./pages/Login";
import NotFound from "./pages/NotFound";
import PortalSoon from "./pages/PortalSoon";
import Register from "./pages/Register";
import ServiceDetails from "./pages/ServiceDetails";
import Services from "./pages/Services";
const VerifyPhone = lazy(() => import("./pages/VerifyPhone"));
const Bookings = lazy(() => import("./pages/Bookings"));
const AiAssistant = lazy(() => import("./pages/AiAssistant"));
const BookingDetail = lazy(() => import("./pages/BookingDetail"));
const AdminCategories = lazy(() => import("./pages/admin/Categories"));
const AdminDashboard = lazy(() => import("./pages/admin/Dashboard"));
const AdminProviderDetail = lazy(() => import("./pages/admin/ProviderDetail"));
const AdminProviders = lazy(() => import("./pages/admin/Providers"));
const AdminBookings = lazy(() => import("./pages/admin/Bookings"));
const ProviderAreas = lazy(() => import("./pages/provider/Areas"));
const ProviderDocuments = lazy(() => import("./pages/provider/Documents"));
const ProviderOverview = lazy(() => import("./pages/provider/Overview"));
const ProviderProfile = lazy(() => import("./pages/provider/Profile"));
const ProviderSchedule = lazy(() => import("./pages/provider/Schedule"));
const ProviderServices = lazy(() => import("./pages/provider/Services"));
const ProviderRequests = lazy(() => import("./pages/provider/Requests"));
const ProviderPayment = lazy(() => import("./pages/provider/Payment"));
const ProviderBookings = lazy(() => import("./pages/provider/Bookings"));
const ProviderNotifications = lazy(() => import("./pages/provider/Notifications"));
const AdminPayments = lazy(() => import("./pages/admin/Payments"));
const AdminPayoutDestinations = lazy(
  () => import("./pages/admin/PayoutDestinations"),
);
const AdminPayoutDestinationDetail = lazy(
  () => import("./pages/admin/PayoutDestinationDetail"),
);
const AdminCustomerPayments = lazy(() => import("./pages/admin/CustomerPayments"));
const AdminCompletionReports = lazy(() => import("./pages/admin/CompletionReports"));
const AdminCustomerPaymentDetail = lazy(() => import("./pages/admin/CustomerPaymentDetail"));
const AdminServices = lazy(() => import("./pages/admin/Services"));
const AdminCustomers = lazy(() => import("./pages/admin/Customers"));
const AdminCustomerDetail = lazy(() => import("./pages/admin/CustomerDetail"));
const AdminAreas = lazy(() => import("./pages/admin/Areas"));
const AdminCities = lazy(() => import("./pages/admin/Cities"));
const ProviderReviews = lazy(() => import("./pages/provider/Reviews"));
const AdminReviews = lazy(() => import("./pages/admin/Reviews"));
const AdminNotifications = lazy(() => import("./pages/admin/Notifications"));
const AdminSettings = lazy(() => import("./pages/admin/Settings"));
const Account = lazy(() => import("./pages/Account"));

const ProviderBankDetails = lazy(
  () => import("./pages/provider/BankDetails")
);


export default function App() {
  return (
    <Suspense fallback={<div role="status">Loading page...</div>}>
      <Routes>
      {/* Customer portal */}
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="services" element={<Services />} />
        <Route path="services/:id" element={<ServiceDetails />} />
        <Route path="login" element={<Login portal="customer" />} />
        <Route path="register" element={<Register role="customer" />} />
        <Route
          path="become-a-provider"
          element={<Navigate to="/provider/register" replace />}
        />

        <Route element={<ProtectedRoute role="customer" />}>
          <Route
            path="verify-phone"
            element={<VerifyPhone role="customer" />}
          />
          <Route path="bookings" element={<Bookings />} />
          <Route path="assistant" element={<AiAssistant />} />
          <Route path="bookings/:id" element={<BookingDetail />} />
          <Route path="account" element={<Account />} />
        </Route>

        <Route path="*" element={<NotFound />} />
      </Route>

      {/* Provider portal */}
      <Route path="provider">
        <Route element={<AuthFrame portal="provider" />}>
          <Route path="login" element={<Login portal="provider" />} />
          <Route path="register" element={<Register role="provider" />} />

          <Route element={<ProtectedRoute role="provider" />}>
            <Route
              path="verify-phone"
              element={<VerifyPhone role="provider" />}
            />
          </Route>
        </Route>

        <Route element={<ProtectedRoute role="provider" />}>
          <Route element={<ProviderShell />}>
            <Route index element={<ProviderOverview />} />
            <Route path="profile" element={<ProviderProfile />} />
            <Route path="services" element={<ProviderServices />} />
            <Route path="areas" element={<ProviderAreas />} />
            <Route path="documents" element={<ProviderDocuments />} />
            <Route path="bank-details" element={<ProviderBankDetails />} />
            <Route path="schedule" element={<ProviderSchedule />} />
            <Route path="requests" element={<ProviderRequests />} />
            <Route path="bookings" element={<ProviderBookings />} />
            <Route path="reviews" element={<ProviderReviews />} />
            <Route
              path="earnings"
              element={
                <PortalSoon note="Your earnings will appear here once bookings are added." />
              }
            />
            <Route
              path="notifications"
              element={<ProviderNotifications />}
            />
<Route path="payment" element={<ProviderPayment />} />
          </Route>
        </Route>
      </Route>

      {/* Admin portal */}
      <Route path="admin">
        <Route element={<AuthFrame portal="admin" />}>
          <Route path="login" element={<Login portal="admin" />} />
        </Route>

        <Route element={<ProtectedRoute role="admin" />}>
          <Route element={<AdminShell />}>
            <Route index element={<AdminDashboard />} />
            <Route path="providers" element={<AdminProviders />} />
            <Route
              path="providers/:id"
              element={<AdminProviderDetail />}
            />


          <Route path="customers" element={<AdminCustomers />} />
          <Route path="customers/:id" element={<AdminCustomerDetail />} />


<Route path="categories" element={<AdminCategories />} />
<Route path="services" element={<AdminServices />} />
<Route path="cities" element={<AdminCities />} />
<Route path="areas" element={<AdminAreas />} />
            <Route path="bookings" element={<AdminBookings />} />
              <Route
                path="completion-reports"
                element={<AdminCompletionReports />}
              />
            <Route path="reviews" element={<AdminReviews />} />

            <Route
                path="customer-payments/:id"
                element={<AdminCustomerPaymentDetail />}
              />
              <Route
                path="customer-payments"
                element={<AdminCustomerPayments />}
              />

            <Route path="payments" element={<AdminPayments />} />
            <Route
              path="payout-destinations"
              element={<AdminPayoutDestinations />}
            />
            <Route
              path="payout-destinations/:id"
              element={<AdminPayoutDestinationDetail />}
            />
            <Route
              path="notifications"
              element={<AdminNotifications />}
            />
            <Route
              path="settings"
              element={<AdminSettings />}
            />
          </Route>
        </Route>
      </Route>
      </Routes>
    </Suspense>
  );
}