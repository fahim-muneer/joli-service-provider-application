
import { useState } from "react";
import { Link, Navigate, useLocation as useRouterLocation } from "react-router-dom";
import Button from "../components/Button";
import ErrorMessage from "../components/ErrorMessage";
import { ROLES, homeFor } from "../auth/roles";
import { useAuth } from "../context/useAuth";
import {
  requestPasswordResetOTP,
  confirmPasswordReset,
} from "../api/auth";
import { getErrorMessage } from "../utils/errors";

export default function Login({ portal = "customer" }) {
  const { user, login } = useAuth();
  const here = useRouterLocation();
  const role = ROLES[portal];

  const [form, setForm] = useState({ phone: "", password: "" });
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const [resetMode, setResetMode] = useState(false);
  const [resetStep, setResetStep] = useState("request");
  const [resetForm, setResetForm] = useState({
    email: "",
    otp: "",
    new_password: "",
    new_password_confirm: "",
  });

  if (user) {
    return (
      <Navigate
        to={here.state?.from ?? homeFor(user.role)}
        replace
      />
    );
  }

  const update = (field) => (e) =>
    setForm((f) => ({ ...f, [field]: e.target.value }));

  const updateReset = (field) => (e) =>
    setResetForm((f) => ({ ...f, [field]: e.target.value }));

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setNotice("");
    setSubmitting(true);

    try {
      await login({ ...form, portal });
    } catch (err) {
      setError(getErrorMessage(err));
      setSubmitting(false);
    }
  }

  function openForgotPassword() {
    setResetMode(true);
    setResetStep("request");
    setError("");
    setNotice("");
    setResetForm({
      email: "",
      otp: "",
      new_password: "",
      new_password_confirm: "",
    });
  }

  async function handleRequestOTP(e) {
    e.preventDefault();
    setError("");
    setNotice("");
    setSubmitting(true);

    try {
      const response = await requestPasswordResetOTP({
        email: resetForm.email,
      });

      setResetStep("confirm");
      setNotice(
        response.detail ||
          "If an eligible account exists, a verification code has been sent."
      );
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  async function handleConfirmReset(e) {
    e.preventDefault();
    setError("");
    setNotice("");
    setSubmitting(true);

    try {
      const response = await confirmPasswordReset({
        email: resetForm.email,
        otp: resetForm.otp,
        new_password: resetForm.new_password,
        new_password_confirm: resetForm.new_password_confirm,
      });

      setResetMode(false);
      setResetStep("request");
      setForm((f) => ({ ...f, password: "" }));
      setNotice(response.detail || "Password reset successful. Please log in.");
      setResetForm({
        email: "",
        otp: "",
        new_password: "",
        new_password_confirm: "",
      });
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="narrow">
      {resetMode ? (
        <>
          <h1>Forgot Password</h1>

          {notice && <p className="notice" role="status">{notice}</p>}
          <ErrorMessage message={error} />

          {resetStep === "request" ? (
            <form className="form" onSubmit={handleRequestOTP}>
              <p>Enter your registered email address to receive a verification code.</p>

              <label>
                Email address
                <input
                  type="email"
                  value={resetForm.email}
                  onChange={updateReset("email")}
                  autoComplete="email"
                  required
                />
              </label>

              <Button type="submit" disabled={submitting}>
                {submitting ? "Sending..." : "Send verification code"}
              </Button>
            </form>
          ) : (
            <form className="form" onSubmit={handleConfirmReset}>
              <label>
                Verification code
                <input
                  type="text"
                  inputMode="numeric"
                  pattern="[0-9]{6}"
                  maxLength={6}
                  value={resetForm.otp}
                  onChange={updateReset("otp")}
                  autoComplete="one-time-code"
                  required
                />
              </label>

              <label>
                New password
                <input
                  type="password"
                  value={resetForm.new_password}
                  onChange={updateReset("new_password")}
                  autoComplete="new-password"
                  required
                />
              </label>

              <label>
                Confirm new password
                <input
                  type="password"
                  value={resetForm.new_password_confirm}
                  onChange={updateReset("new_password_confirm")}
                  autoComplete="new-password"
                  required
                />
              </label>

              <Button type="submit" disabled={submitting}>
                {submitting ? "Resetting..." : "Reset password"}
              </Button>
            </form>
          )}

          <p className="form-links">
            <button
              type="button"
              onClick={() => {
                setResetMode(false);
                setError("");
                setNotice("");
              }}
            >
              Back to login
            </button>
          </p>
        </>
      ) : (
        <>
          <h1>
            {portal === "customer"
              ? "Log in"
              : portal === "admin"
                ? "Login"
                : `${role.label} log in`}
          </h1>

          {(here.state?.notice || notice) && (
            <p className="notice" role="status">
              {notice || here.state.notice}
            </p>
          )}

          <form className="form" onSubmit={handleSubmit}>
            <label>
              Phone number
              <input
                type="tel"
                value={form.phone}
                onChange={update("phone")}
                autoComplete="tel"
                required
              />
            </label>

            <label>
              Password
              <input
                type="password"
                value={form.password}
                onChange={update("password")}
                autoComplete="current-password"
                required
              />
            </label>

            {portal !== "admin" && (
              <p className="form-links">
                <button type="button" onClick={openForgotPassword}>
                  Forgot Password?
                </button>
              </p>
            )}

            <ErrorMessage message={error} />

            <Button type="submit" disabled={submitting}>
              {submitting
                ? "Signing in…"
                : portal === "admin"
                  ? "Sign in"
                  : "Log in"}
            </Button>
          </form>

          <p className="form-links">
            {role.registerPath && (
              <>New here? <Link to={role.registerPath}>Create an account</Link></>
            )}
            {portal === "customer" && (
              <> · <Link to={ROLES.provider.loginPath}>Provider login</Link></>
            )}
            {portal === "provider" && (
              <> · <Link to={ROLES.customer.loginPath}>Customer login</Link></>
            )}
          </p>
        </>
      )}
    </section>
  );
}
