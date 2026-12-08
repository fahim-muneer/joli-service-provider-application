from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from django.contrib.auth import get_user_model

from . import services
from .serializers import (
    AccountChangeOTPConfirmSerializer,
    ChangeEmailRequestSerializer,
    ChangePhoneRequestSerializer,
    ChangePasswordSerializer,
    EmailVerificationConfirmSerializer,
    LoginSerializer,
    LogoutSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    ProfileUpdateSerializer,
    ProfileSerializer,
    ProviderRegistrationSerializer,
    RegistrationEmailOTPRequestSerializer,
    RegistrationSerializer,
)

User = get_user_model()

class RegistrationEmailOTPThrottle(AnonRateThrottle):
    rate = "5/hour"


class RegistrationEmailOTPRequestView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [RegistrationEmailOTPThrottle]

    def post(self, request):
        serializer = RegistrationEmailOTPRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        services.request_registration_email_otp(
            email=serializer.validated_data["email"],
        )

        return Response(
            {
                "detail": (
                    "If the address can be used for registration, "
                    "a verification code has been sent."
                )
            },
            status=status.HTTP_200_OK,
        )

class _BaseRegistrationView(generics.CreateAPIView):
    permission_classes = [AllowAny]
    # A stale/expired token in the header must not break sign-up.
    authentication_classes = []
    role = None  # set by subclasses; never read from the request body

    def perform_create(self, serializer):
        serializer.save(role=self.role)


class CustomerRegistrationView(_BaseRegistrationView):
    serializer_class = RegistrationSerializer
    role = User.Role.CUSTOMER


class ProviderRegistrationView(_BaseRegistrationView):
    serializer_class = ProviderRegistrationSerializer
    role = User.Role.PROVIDER


class LoginView(TokenObtainPairView):
    serializer_class = LoginSerializer


class LogoutView(APIView):
    """Blacklist one refresh token (this device). Needs no access token, so a
    user whose access token already expired can still log out."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            RefreshToken(serializer.validated_data["refresh"]).blacklist()
        except TokenError:
            return Response(
                {"detail": "Invalid or expired token."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class LogoutAllView(APIView):
    """Blacklist every refresh token of the current user (all devices)."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        services.revoke_all_sessions(request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PasswordResetRequestThrottle(AnonRateThrottle):
    scope = "password_reset_request"
    rate = "5/hour"  # per IP


class PasswordResetConfirmThrottle(AnonRateThrottle):
    scope = "password_reset_confirm"
    rate = "20/hour"  # per IP; per-code attempts are limited separately


class PasswordResetRequestView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [PasswordResetRequestThrottle]

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.request_password_reset(
            email=serializer.validated_data["email"],
        )
        # Same answer whether or not the email belongs to an account.
        return Response(
            {
                "detail": (
                    "If an eligible account exists for this email address, "
                    "a verification code has been sent."
                )
            }
        )


class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [PasswordResetConfirmThrottle]

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.confirm_password_reset(
            email=serializer.validated_data["email"],
            otp=serializer.validated_data["otp"],
            new_password=serializer.validated_data["new_password"],
        )
        return Response({"detail": "Password reset successful. Please log in."})


class EmailVerificationRequestThrottle(UserRateThrottle):
    rate = "3/hour"


class EmailVerificationConfirmThrottle(UserRateThrottle):
    rate = "10/hour"


class EmailVerificationRequestView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [EmailVerificationRequestThrottle]

    def post(self, request):
        services.request_email_verification_otp(user=request.user)
        return Response({
            "detail": "A verification code has been sent to your email address."
        })


class EmailVerificationConfirmView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [EmailVerificationConfirmThrottle]

    def post(self, request):
        serializer = EmailVerificationConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = services.confirm_email_verification(
            user=request.user,
            otp=serializer.validated_data["otp"],
        )

        return Response({
            "detail": "Email address verified.",
            "user": ProfileSerializer(user).data,
        })



class ChangePasswordOTPThrottle(UserRateThrottle):
    scope = "change_password_otp"
    rate = "3/hour"


class ChangePasswordOTPRequestView(APIView):
    """Request a change-password code at the logged-in user's verified email."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ChangePasswordOTPThrottle]

    def post(self, request):
        services.request_change_password_otp(user=request.user)
        return Response({
            "detail": "If your account has a verified email, a code has been sent."
        })


class ChangePasswordThrottle(UserRateThrottle):
    scope = "change_password"
    rate = "10/hour"


class ChangePasswordView(APIView):
    """Confirm email OTP, change password, and issue a fresh token pair."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ChangePasswordThrottle]

    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.change_password(
            user=request.user,
            otp=serializer.validated_data["otp"],
            new_password=serializer.validated_data["new_password"],
        )
        refresh = LoginSerializer.get_token(request.user)
        return Response(
            {
                "detail": "Password changed.",
                "access": str(refresh.access_token),
                "refresh": str(refresh),
            }
        )


class AccountChangeRequestThrottle(UserRateThrottle):
    scope = "account_change_request"
    rate = "3/hour"


class AccountChangeConfirmThrottle(UserRateThrottle):
    scope = "account_change_confirm"
    rate = "10/hour"


class ChangePhoneRequestView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [AccountChangeRequestThrottle]

    def post(self, request):
        serializer = ChangePhoneRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        services.request_phone_change_otp(
            user=request.user,
            new_phone=serializer.validated_data["new_phone"],
        )
        return Response({
            "detail": "A verification code has been sent to your verified email."
        })


class ChangePhoneConfirmView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [AccountChangeConfirmThrottle]

    def post(self, request):
        serializer = AccountChangeOTPConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = services.confirm_phone_change(
            user=request.user,
            otp=serializer.validated_data["otp"],
        )
        return Response({
            "detail": (
                "Phone number updated."
            ),
            "user": ProfileSerializer(user).data,
        })


class ChangeEmailRequestView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [AccountChangeRequestThrottle]

    def post(self, request):
        serializer = ChangeEmailRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        services.request_email_change_otp(
            user=request.user,
            new_email=serializer.validated_data["new_email"],
        )
        return Response({
            "detail": "A verification code has been sent to your current verified email."
        })


class ChangeEmailConfirmCurrentView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [AccountChangeConfirmThrottle]

    def post(self, request):
        serializer = AccountChangeOTPConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        services.confirm_current_email_change(
            user=request.user,
            otp=serializer.validated_data["otp"],
        )
        return Response({
            "detail": (
                "Current email verified. A verification code has been "
                "sent to the new email address."
            )
        })


class ChangeEmailConfirmNewView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [AccountChangeConfirmThrottle]

    def post(self, request):
        serializer = AccountChangeOTPConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = services.confirm_new_email_change(
            user=request.user,
            otp=serializer.validated_data["otp"],
        )
        return Response({
            "detail": "Email address updated and verified.",
            "user": ProfileSerializer(user).data,
        })


class ChangeEmailResendNewOTPView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [AccountChangeRequestThrottle]

    def post(self, request):
        if request.data:
            return Response(
                {"detail": "This endpoint does not accept a request body."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        services.resend_new_email_change_otp(user=request.user)
        return Response({
            "detail": "A new verification code has been sent to the pending email address."
        })


class ProfileView(generics.RetrieveAPIView):
    """GET: the current user's profile (any role). PATCH: change full_name / email."""

    serializer_class = ProfileSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        return self.request.user

    def patch(self, request):
        serializer = ProfileUpdateSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        user = services.update_profile(user=request.user, **serializer.validated_data)
        return Response(ProfileSerializer(user).data)
