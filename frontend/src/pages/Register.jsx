import { useRef, useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";

import Button from "../components/Button";
import ErrorMessage from "../components/ErrorMessage";
import { ROLES, homeFor } from "../auth/roles";
import * as authApi from "../api/auth";
import { useAuth } from "../context/useAuth";
import { getErrorMessage } from "../utils/errors";
import { normalizeIndianPhone } from "../utils/phone";
const SUBMIT = {
  customer: authApi.registerCustomer,
  provider: authApi.registerProvider,
};

export default function Register({ role = "customer" }) {
  const { user } = useAuth();
  const navigate = useNavigate();
  const config = ROLES[role];

  const [form, setForm] = useState({
    full_name: "",
    phone: "",
    password: "",
    confirm: "",
    business_name: "",
    email: "",
  });

  const [otp, setOtp] = useState("");
  const [otpSent, setOtpSent] = useState(false);
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [busy, setBusy] = useState(false);

  const formRef = useRef(null);

  if (user) {
    return <Navigate to={homeFor(user.role)} replace />;
  }

  const update = (field) => (event) => {
    setForm((current) => ({
      ...current,
      [field]: event.target.value,
    }));
  };

  async function sendOtp() {
    setError("");
    setInfo("");

    if (!formRef.current?.reportValidity()) return;

    if (form.password !== form.confirm) {
      setError("The two passwords do not match.");
      return;
    }

    let phone;

    try {
      phone = normalizeIndianPhone(form.phone);
    } catch (err) {
      setError(err.message);
      return;
    }

    setBusy(true);

    try {
      await authApi.requestRegistrationEmailOTP({
        email: form.email.trim().toLowerCase(),
      });

      setForm((current) => ({ ...current, phone }));
      setOtp("");
      setOtpSent(true);
      setInfo("A verification code was sent to your email address.");
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function createAccount() {
    setError("");
    setBusy(true);

    try {
      const {
        confirm,
        business_name,
        email,
        phone,
        ...body
      } = form;

      body.phone = normalizeIndianPhone(phone);
      body.email = email.trim().toLowerCase();
      body.password_confirm = confirm;
      body.otp = otp;

      if (role === "provider") {
        body.business_name = business_name;
      }

      await SUBMIT[role](body);

      navigate(config.loginPath, {
        replace: true,
        state: {
          notice:
            "Your account has been created and your email is verified. Please log in using your phone number and password.",
        },
      });
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function verifyOtp(event) {
    event.preventDefault();
    setError("");
    setInfo("");

    if (!/^\d{6}$/.test(otp)) {
      setError("Enter the 6-digit verification code.");
      return;
    }

    await createAccount();
  }

  function changeEmailAddress() {
    setOtp("");
    setOtpSent(false);
    setInfo("");
    setError("");
  }

  return (
    <section className="narrow">
      <h1>{role === "provider" ? "Become a provider" : "Sign up"}</h1>

      {!otpSent ? (
        <form
          ref={formRef}
          className="form"
          onSubmit={(event) => {
            event.preventDefault();
            sendOtp();
          }}
        >
          <label>
            Full name
            <input
              value={form.full_name}
              onChange={update("full_name")}
              autoComplete="name"
              required
            />
          </label>

          {role === "provider" && (
            <label>
              Business name
              <input
                value={form.business_name}
                onChange={update("business_name")}
                autoComplete="organization"
              />
            </label>
          )}

          <label>
            Email address
            <input
              type="email"
              value={form.email}
              onChange={update("email")}
              autoComplete="email"
              required
            />
          </label>

          <label>
            Phone number
            <input
              type="tel"
              value={form.phone}
              onChange={update("phone")}
              autoComplete="tel"
              placeholder="9876543210"
              required
            />
          </label>

          <label>
            Password
            <input
              type="password"
              value={form.password}
              onChange={update("password")}
              autoComplete="new-password"
              minLength={8}
              required
            />
          </label>

          <label>
            Confirm password
            <input
              type="password"
              value={form.confirm}
              onChange={update("confirm")}
              autoComplete="new-password"
              required
            />
          </label>

          <ErrorMessage message={error} />

          <Button type="submit" disabled={busy}>
            {busy ? "Sending code…" : "Send email verification code"}
          </Button>
        </form>
      ) : (
        <form className="form" onSubmit={verifyOtp}>
          <p>{info || "Enter the verification code sent to your email address."}</p>

          <label>
            Email verification code
            <input
              type="text"
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={6}
              value={otp}
              onChange={(event) =>
                setOtp(event.target.value.replace(/\D/g, "").slice(0, 6))
              }
              required
            />
          </label>

          <ErrorMessage message={error} />

          <Button type="submit" disabled={busy}>
            {busy ? "Creating account…" : "Verify email and create account"}
          </Button>

          <Button
            type="button"
            variant="ghost"
            disabled={busy}
            onClick={changeEmailAddress}
          >
            Change email address
          </Button>
        </form>
      )}

      <p className="form-links">
        Already have an account? <Link to={config.loginPath}>Log in</Link>
      </p>
    </section>
  );
}
