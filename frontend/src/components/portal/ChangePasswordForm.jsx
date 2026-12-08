import { useState } from "react";
import {
  changePassword,
  requestChangePasswordOTP,
} from "../../api/auth";
import { tokenStore } from "../../api/tokenStore";
import Button from "../Button";
import ErrorMessage from "../ErrorMessage";
import { getErrorMessage } from "../../utils/errors";

export default function ChangePasswordForm() {
  const [otpRequested, setOtpRequested] = useState(false);
  const [otp, setOtp] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function requestCode() {
    setBusy(true);
    setError("");
    setMessage("");

    try {
      const response = await requestChangePasswordOTP();
      setOtpRequested(true);
      setMessage(
        response.detail || "If your account has a verified email, a code has been sent."
      );
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setMessage("");

    if (!/^\d{6}$/.test(otp)) {
      setError("Enter the six-digit verification code.");
      return;
    }

    if (newPassword !== confirmPassword) {
      setError("The new password and confirmation do not match.");
      return;
    }

    setBusy(true);

    try {
      const response = await changePassword({
        otp,
        new_password: newPassword,
        new_password_confirm: confirmPassword,
      });

      // The backend revokes existing sessions and returns a fresh JWT pair.
      // Save both tokens immediately so the current session remains valid.
      if (!response.access || !response.refresh) {
        throw new Error("The server did not return a new login session.");
      }

      tokenStore.set({
        access: response.access,
        refresh: response.refresh,
      });

      setOtp("");
      setNewPassword("");
      setConfirmPassword("");
      setOtpRequested(false);
      setMessage("Your password has been changed successfully.");
    } catch (err) {
      setError(
        err.response
          ? getErrorMessage(err)
          : err.message || "Unable to change your password."
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="change-password-section">
      <div className="change-password-section__heading">
        <h2>Change password</h2>
        <p>
          Verify your email with a one-time code before choosing a new password.
        </p>
      </div>

      {!otpRequested ? (
        <div className="change-password-actions">
          <Button type="button" disabled={busy} onClick={requestCode}>
            {busy ? "Sending code…" : "Send email verification code"}
          </Button>
        </div>
      ) : (
        <form className="form change-password-form" onSubmit={handleSubmit}>
          <p className="profile-field-help">
            Enter the six-digit code sent to your verified email address.
          </p>

          <label>
            Email verification code
            <input
              type="text"
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="[0-9]{6}"
              maxLength={6}
              value={otp}
              onChange={(event) =>
                setOtp(event.target.value.replace(/\D/g, "").slice(0, 6))
              }
              required
            />
          </label>

          <label>
            New password
            <input
              type="password"
              autoComplete="new-password"
              value={newPassword}
              onChange={(event) => setNewPassword(event.target.value)}
              required
            />
          </label>

          <label>
            Confirm new password
            <input
              type="password"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(event) => setConfirmPassword(event.target.value)}
              required
            />
          </label>

          <div className="change-password-actions">
            <Button type="submit" disabled={busy}>
              {busy ? "Changing password…" : "Change password"}
            </Button>

            <Button
              type="button"
              variant="ghost"
              disabled={busy}
              onClick={requestCode}
            >
              Resend code
            </Button>
          </div>
        </form>
      )}

      {message && (
        <p className="profile-success" role="status">
          {message}
        </p>
      )}

      <ErrorMessage message={error} />
    </section>
  );
}
