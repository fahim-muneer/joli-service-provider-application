from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from .views import (
    ChangeEmailConfirmCurrentView,
    ChangeEmailConfirmNewView,
    ChangeEmailRequestView,
    ChangeEmailResendNewOTPView,
    ChangePhoneConfirmView,
    ChangePhoneRequestView,
    ChangePasswordOTPRequestView,
    EmailVerificationConfirmView,
    EmailVerificationRequestView,
    ChangePasswordView,
    CustomerRegistrationView,
    LoginView,
    LogoutAllView,
    LogoutView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    ProfileView,
    ProviderRegistrationView,
    RegistrationEmailOTPRequestView
)

urlpatterns = [
    path("register/customer/", CustomerRegistrationView.as_view(), name="register-customer"),
    path("register/provider/", ProviderRegistrationView.as_view(), name="register-provider"),
    path("login/", LoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("logout-all/", LogoutAllView.as_view(), name="logout-all"),
    path("password-reset/", PasswordResetRequestView.as_view(), name="password-reset-request"),
    path("password-reset/confirm/", PasswordResetConfirmView.as_view(), name="password-reset-confirm"),
    path("verify-email/request-otp/", EmailVerificationRequestView.as_view(), name="verify-email-request-otp"),
    path("verify-email/confirm/", EmailVerificationConfirmView.as_view(), name="verify-email-confirm"),
    path("change-password/request-otp/", ChangePasswordOTPRequestView.as_view(), name="change-password-request-otp"),
    path("change-password/", ChangePasswordView.as_view(), name="change-password"),
    path("change-phone/request-otp/", ChangePhoneRequestView.as_view(), name="change-phone-request-otp"),
    path("change-phone/confirm/", ChangePhoneConfirmView.as_view(), name="change-phone-confirm"),
    path("change-email/request-otp/", ChangeEmailRequestView.as_view(), name="change-email-request-otp"),
    path("change-email/confirm-current/", ChangeEmailConfirmCurrentView.as_view(), name="change-email-confirm-current"),
    path("change-email/confirm-new/", ChangeEmailConfirmNewView.as_view(), name="change-email-confirm-new"),
    path("change-email/resend-new-otp/", ChangeEmailResendNewOTPView.as_view(), name="change-email-resend-new-otp"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("profile/", ProfileView.as_view(), name="profile"),
    path(
    "register/email-otp/",
    RegistrationEmailOTPRequestView.as_view(),
    name="register-email-otp",
),
]