import { useEffect, useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";

import Button from "../components/Button";
import ErrorMessage from "../components/ErrorMessage";
import { homeFor } from "../auth/roles";
import {
  confirmEmailVerification,
  requestEmailVerificationOTP,
} from "../api/auth";
import { useAuth } from "../context/useAuth";
import { getErrorMessage } from "../utils/errors";

const RESEND_SECONDS = 60;

export default function VerifyPhone() {
  const { user, updateUser } = useAuth();
  const navigate = useNavigate();

  const [otp, setOtp] = useState("");
  const [otpSent, setOtpSent] = useState(false);
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [busy, setBusy] = useState(false);
  const [cooldown, setCooldown] = useState(0);

  useEffect(() => {
    if (cooldown <= 0) return undefined;

    const timer = setTimeout(() => {
      setCooldown((seconds) => seconds - 1);
    }, 1000);

    return () => clearTimeout(timer);
  }, [cooldown]);

  async function handleSendCode() {
    setError("");
    setInfo("");
    setBusy(true);

    try {
      await requestEmailVerificationOTP();
      setOtp("");
      setOtpSent(true);
      setCooldown(RESEND_SECONDS);
      setInfo(`A verification code was sent to ${user.email}.`);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirm(event) {
    event.preventDefault();
    setError("");
    setInfo("");

    if (!/^\d{6}$/.test(otp)) {
      setError("Enter the 6-digit verification code.");
      return;
    }

    setBusy(true);

    try {
      const response = await confirmEmailVerification({ otp });
      const verifiedUser = response.user;

      if (!verifiedUser?.is_email_verified) {
        throw new Error(
          "Email verification was not confirmed by Joli. Please try again."
        );
      }

      updateUser(verifiedUser);
      setOtp("");
      navigate(homeFor(verifiedUser.role), { replace: true });
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleResend() {
    if (cooldown > 0 || busy) return;

    setError("");
    setInfo("");
    setOtp("");
    setBusy(true);

    try {
      await requestEmailVerificationOTP();
      setCooldown(RESEND_SECONDS);
      setInfo(`A new verification code was sent to ${user.email}.`);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  if (!user) return null;

  if (user.is_email_verified) {
    return <Navigate to={homeFor(user.role)} replace />;
  }

  return (
    <section className="narrow">
      <h1>Verify your email</h1>

      <p className="form-links">
        Email address: <strong>{user.email || "Not provided"}</strong>
      </p>

      {user.role === "provider" && (
        <p className="form-links">
          Verify your email address to continue with your provider account.
        </p>
      )}

      {!user.email ? (
        <div className="form">
          <ErrorMessage message="There is no email address associated with your account. Please update your email address before requesting verification." />
        </div>
      ) : !otpSent ? (
        <div className="form">
          <p>
            We will send a six-digit verification code to your registered email
            address.
          </p>

          <ErrorMessage message={error} />

          <Button type="button" disabled={busy} onClick={handleSendCode}>
            {busy ? "Sending code…" : "Send verification code"}
          </Button>
        </div>
      ) : (
        <form className="form" onSubmit={handleConfirm}>
          <p>Enter the six-digit code sent to your email address.</p>

          <label>
            Verification code
            <input
              type="text"
              value={otp}
              onChange={(event) =>
                setOtp(event.target.value.replace(/\D/g, "").slice(0, 6))
              }
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={6}
              required
            />
          </label>

          {info && (
            <p className="notice" role="status">
              {info}
            </p>
          )}

          <ErrorMessage message={error} />

          <Button type="submit" disabled={busy || otp.length !== 6}>
            {busy ? "Verifying…" : "Verify email"}
          </Button>

          <Button
            type="button"
            variant="ghost"
            disabled={busy || cooldown > 0}
            onClick={handleResend}
          >
            {cooldown > 0 ? `Resend code in ${cooldown}s` : "Resend code"}
          </Button>
        </form>
      )}
    </section>
  );
}
