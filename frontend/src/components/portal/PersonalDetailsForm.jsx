
import { useState } from "react";
import { updateProfile } from "../../api/auth";
import { useAuth } from "../../context/useAuth";
import Button from "../Button";
import ErrorMessage from "../ErrorMessage";
import { getErrorMessage } from "../../utils/errors";

export default function PersonalDetailsForm({ profile }) {
  const { updateUser } = useAuth();

  const [fullName, setFullName] = useState(profile.full_name ?? "");
  const [email, setEmail] = useState(profile.email ?? "");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setSaved(false);

    const cleanName = fullName.trim();
    const cleanEmail = email.trim();

    if (!cleanName) {
      setError("Please enter your full name.");
      return;
    }

    if (profile.role === "provider" && !cleanEmail) {
      setError("A provider must keep an email address.");
      return;
    }

    setBusy(true);

    try {
      const updatedProfile = await updateProfile({
        full_name: cleanName,
        email: cleanEmail || null,
      });

      // Keep the header and other authenticated UI in sync.
      updateUser(updatedProfile);

      setFullName(updatedProfile.full_name ?? "");
      setEmail(updatedProfile.email ?? "");
      setSaved(true);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="personal-profile-section">
      <div className="personal-profile-section__heading">
        <h2>Personal details</h2>
        <p>Your name and email address are used for your Joli account.</p>
      </div>

      <form className="form" onSubmit={handleSubmit}>
        <label>
          Full name
          <input
            type="text"
            value={fullName}
            onChange={(event) => {
              setFullName(event.target.value);
              setSaved(false);
            }}
            maxLength={150}
            autoComplete="name"
            required
          />
        </label>

        <label>
          Email address
          <input
            type="email"
            value={email}
            onChange={(event) => {
              setEmail(event.target.value);
              setSaved(false);
            }}
            maxLength={254}
            autoComplete="email"
            required={profile.role === "provider"}
          />
          {profile.role === "customer" && (
            <small className="profile-field-help">
              Email address is optional for customers.
            </small>
          )}
        </label>

        <label>
          Phone number
          <input
            type="tel"
            value={profile.phone ?? ""}
            readOnly
            disabled
          />
          <small className="profile-field-help">
            {profile.is_phone_verified
              ? "Your phone number is verified."
              : "Your phone number is not verified yet."}
            {" "}
            Phone number changes require a separate verification process.
          </small>
        </label>

        {saved && (
          <p className="profile-success" role="status">
            Personal details saved successfully.
          </p>
        )}

        <ErrorMessage message={error} />

        <Button type="submit" disabled={busy}>
          {busy ? "Saving…" : "Save personal details"}
        </Button>
      </form>
    </section>
  );
}
