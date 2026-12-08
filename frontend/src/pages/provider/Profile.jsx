
import { useState } from "react";
import { getMe, updateMe } from "../../api/provider";
import { getProfile } from "../../api/auth";
import Button from "../../components/Button";
import AccountCard from "../../components/portal/AccountCard";
import PersonalDetailsForm from "../../components/portal/PersonalDetailsForm";
import ChangePasswordForm from "../../components/portal/ChangePasswordForm";
import ErrorMessage from "../../components/ErrorMessage";
import Spinner from "../../components/Spinner";
import { useLoad } from "../../hooks";
import { getErrorMessage } from "../../utils/errors";
import "../../styles/my-profile.css";

function getProfileForm(profile) {
  return {
    business_name: profile?.business_name ?? "",
    bio: profile?.bio ?? "",
    experience_years: profile?.experience_years ?? "",
    languages: (profile?.languages ?? []).join(", "),
  };
}

export default function Profile() {
  const me = useLoad(getMe);
  const personal = useLoad(getProfile);

  const [formOverride, setFormOverride] = useState(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);

  if (me.status === "loading" || personal.status === "loading") {
    return <Spinner />;
  }

  if (me.status === "error" || personal.status === "error") {
    return (
      <section className="panel">
        {me.status === "error" ? (
          <ErrorMessage message={me.error} onRetry={me.reload} />
        ) : (
          <ErrorMessage
            message={personal.error}
            onRetry={personal.reload}
          />
        )}
      </section>
    );
  }

  const form = formOverride ?? getProfileForm(me.data);

  const update = (field) => (event) => {
    setSaved(false);

    setFormOverride((current) => ({
      ...(current ?? getProfileForm(me.data)),
      [field]: event.target.value,
    }));
  };

  async function handleSubmit(event) {
    event.preventDefault();

    setError("");
    setSaved(false);
    setBusy(true);

    try {
      const body = {
        business_name: form.business_name.trim(),
        bio: form.bio,
        languages: form.languages
          .split(",")
          .map((language) => language.trim())
          .filter(Boolean),
      };

      if (form.experience_years !== "") {
        const years = Number(form.experience_years);

        if (!Number.isInteger(years) || years < 0 || years > 80) {
          setError("Experience must be a whole number between 0 and 80.");
          return;
        }

        body.experience_years = years;
      }

      const updatedProfile = await updateMe(body);

      me.setData(updatedProfile);
      setFormOverride(getProfileForm(updatedProfile));
      setSaved(true);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AccountCard>
      <PersonalDetailsForm profile={personal.data} />

      <ChangePasswordForm />

      <section className="provider-profile-section">
        <div className="provider-profile-section__heading">
          <h2>Professional details</h2>
          <p>
            These details help customers understand your services
            and professional experience.
          </p>
        </div>

        <form className="form" onSubmit={handleSubmit}>
          <label>
            Business name
            <input
              value={form.business_name}
              onChange={update("business_name")}
              maxLength={150}
            />
          </label>

          <label>
            About you
            <textarea
              rows={4}
              value={form.bio}
              onChange={update("bio")}
            />
          </label>

          <label>
            Years of experience
            <input
              type="number"
              min="0"
              max="80"
              step="1"
              value={form.experience_years}
              onChange={update("experience_years")}
            />
          </label>

          <label>
            Languages
            <input
              value={form.languages}
              onChange={update("languages")}
              placeholder="English, Hindi, Kannada"
            />
            <small className="profile-field-help">
              Separate languages with commas.
            </small>
          </label>

          {saved && (
            <p className="profile-success" role="status">
              Professional details saved successfully.
            </p>
          )}

          <ErrorMessage message={error} />

          <Button type="submit" disabled={busy}>
            {busy ? "Saving…" : "Save professional details"}
          </Button>
        </form>
      </section>
    </AccountCard>
  );
}
