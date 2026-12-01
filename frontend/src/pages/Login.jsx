import { useState } from "react";
import { LogIn } from "lucide-react";
import { Navigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Banner, Loading } from "../components";
import { authCard, authLead, authScreen, btnPrimary, kicker, mark } from "../ui";

export default function Login() {
  const { user, ready } = useAuth();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (!ready) return <AuthWait label="Checking session…" />;
  if (user) return <Navigate to="/" replace />;

  async function continueWithGoogle() {
    setBusy(true);
    setError("");
    const returnTo = `${window.location.origin}/auth/callback`;
    try {
      const data = await api(`/api/auth/oauth/google?return_to=${encodeURIComponent(returnTo)}`);
      window.location.assign(data.authorization_url);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <div className={authScreen}>
      <section className={authCard}>
        <span className={`${mark} mb-4`}>Bs</span>
        <p className={kicker}>BioShiftOps</p>
        <h1 className="mb-2 text-4xl">Sign in</h1>
        <p className={authLead}>
          Sign in with Google to register datasets from Drive, train models, and see whether a new recording has shifted.
        </p>
        <Banner error={error} />
        <button className={`${btnPrimary} mt-2`} type="button" disabled={busy} onClick={continueWithGoogle}>
          <LogIn size={16} aria-hidden="true" />
          {busy ? "Redirecting to Google…" : "Continue with Google"}
        </button>
      </section>
    </div>
  );
}

export function AuthWait({ label }) {
  return (
    <div className={authScreen}>
      <Loading label={label} />
    </div>
  );
}
