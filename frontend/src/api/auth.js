import { api } from "./client";
import { tokenStore } from "./tokenStore";

/** portal: "customer" | "provider" | "admin": each app sends its own, so an account
 *  can only sign in where it belongs. Returns the user. */
export async function login({ phone, password, portal }) {
  const { data } = await api.post("/auth/login/", { phone, password, portal }, { skipAuth: true });
  tokenStore.set({ access: data.access, refresh: data.refresh });
  return data.user;
}

export async function logout() {
  const refresh = tokenStore.getRefresh();
  try {
    if (refresh) await api.post("/auth/logout/", { refresh }, { skipAuth: true });
  } finally {
    tokenStore.clear(); // sign out locally even if the server call failed
  }
}

export const getProfile = () => api.get("/auth/profile/").then((r) => r.data);
export const updateProfile = (body) => api.patch("/auth/profile/", body).then((r) => r.data);

// Logged-in password change uses an email OTP.
export const requestChangePasswordOTP = () =>
  api.post("/auth/change-password/request-otp/").then((r) => r.data);

export const changePassword = (body) =>
  api.post("/auth/change-password/", body).then((r) => r.data);

export const requestRegistrationEmailOTP = (body) =>
  api.post("/auth/register/email-otp/", body, { skipAuth: true }).then((r) => r.data);

export const registerCustomer = (body) =>
  api.post("/auth/register/customer/", body, { skipAuth: true }).then((r) => r.data);
export const registerProvider = (body) =>
  api.post("/auth/register/provider/", body, { skipAuth: true }).then((r) => r.data);

 // Existing-account email verification (authenticated endpoints).
export const requestEmailVerificationOTP = () =>
  api.post("/auth/verify-email/request-otp/").then((r) => r.data);

export const confirmEmailVerification = (body) =>
  api.post("/auth/verify-email/confirm/", body).then((r) => r.data);

// Forgot password using email OTP.
export const requestPasswordResetOTP = (body) =>
  api.post("/auth/password-reset/", body, { skipAuth: true }).then((r) => r.data);

export const confirmPasswordReset = (body) =>
  api.post("/auth/password-reset/confirm/", body, { skipAuth: true }).then((r) => r.data);