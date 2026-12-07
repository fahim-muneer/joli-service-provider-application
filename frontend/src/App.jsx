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
import VerifyPhone from "./pages/VerifyPhone";
import Bookings from "./pages/Bookings";
import BookingDetail from "./pages/BookingDetail";
import AdminCategories from "./pages/admin/Categories";
import AdminDashboard from "./pages/admin/Dashboard";
import AdminProviderDetail from "./pages/admin/ProviderDetail";
import AdminProviders from "./pages/admin/Providers";
import AdminBookings from "./pages/admin/Bookings";
import ProviderAreas from "./pages/provider/Areas";
import ProviderDocuments from "./pages/provider/Documents";
import ProviderOverview from "./pages/provider/Overview";
import ProviderProfile from "./pages/provider/Profile";
import ProviderSchedule from "./pages/provider/Schedule";
import ProviderServices from "./pages/provider/Services";
import ProviderRequests from "./pages/provider/Requests";
import ProviderPayment from "./pages/provider/Payment";
import ProviderBookings from "./pages/provider/Bookings";
import ProviderNotifications from "./pages/provider/Notifications";
import AdminPayments from "./pages/admin/Payments";
import AdminCustomerPayments from "./pages/admin/CustomerPayments";
import AdminCompletionReports from "./pages/admin/CompletionReports";
import AdminCustomerPaymentDetail from "./pages/admin/CustomerPaymentDetail";
import AdminServices from "./pages/admin/Services";
import AdminCustomers from "./pages/admin/Customers";
import AdminCustomerDetail from "./pages/admin/CustomerDetail";
import AdminAreas from "./pages/admin/Areas";
import AdminCities from "./pages/admin/Cities";
import ProviderReviews from "./pages/provider/Reviews";
import AdminReviews from "./pages/admin/Reviews";
import AdminNotifications from "./pages/admin/Notifications";
import AdminSettings from "./pages/admin/Settings";
import Account from "./pages/Account";


export default function App() {
  return (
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
  );
}