import { getProfile } from "../api/auth";
import PersonalDetailsForm from "../components/portal/PersonalDetailsForm";
import AddressBook from "../components/portal/AddressBook";
import ChangePasswordForm from "../components/portal/ChangePasswordForm";
import ErrorMessage from "../components/ErrorMessage";
import Spinner from "../components/Spinner";
import { useLoad } from "../hooks";
import "../styles/my-profile.css";

export default function Account() {
  const profile = useLoad(getProfile);

  if (profile.status === "loading") {
    return <Spinner />;
  }

  if (profile.status === "error") {
    return (
      <main className="profile-page">
        <div className="profile-page__card">
          <ErrorMessage
            message={profile.error}
            onRetry={profile.reload}
          />
        </div>
      </main>
    );
  }

  return (
    <main className="profile-page">
      <header className="profile-page__header">
        <p className="profile-page__eyebrow">MY ACCOUNT</p>
        <h1>My Profile</h1>
        <p>View and manage your personal account information.</p>
      </header>

      <div className="profile-page__card">
        <PersonalDetailsForm profile={profile.data} />
        <AddressBook />
        <ChangePasswordForm />
      </div>
    </main>
  );
}
