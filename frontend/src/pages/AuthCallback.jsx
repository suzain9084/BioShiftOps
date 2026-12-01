import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, saveSession } from "../api";
import { useAuth } from "../auth";
import { Banner } from "../components";
import { AuthWait } from "./Login";
import { authCard, authScreen, kicker, textLink } from "../ui";

let capturedCallback = null;

function takeCallbackParams() {
  if (capturedCallback) return capturedCallback;
  const hash = window.location.hash.startsWith("#") ? window.location.hash.slice(1) : "";
  capturedCallback = new URLSearchParams(hash);
  if (hash) {
    window.history.replaceState(null, "", `${window.location.pathname}${window.location.search}`);
  }
  return capturedCallback;
}

export default function AuthCallback() {
  const { setUser } = useAuth();
  const navigate = useNavigate();
  const [params] = useState(takeCallbackParams);
  const [error, setError] = useState(params.get("error") || "");

  useEffect(() => {
    if (error) return undefined;
    const accessToken = params.get("access_token");
    const refreshToken = params.get("refresh_token");
    if (!accessToken || !refreshToken) {
      setError("Google sign-in did not return a session.");
      return undefined;
    }
    let cancel = false;
    saveSession(accessToken, refreshToken);
    api("/api/auth/me")
      .then((profile) => {
        if (cancel) return;
        setUser(profile);
        navigate("/", { replace: true });
      })
      .catch((err) => {
        if (!cancel) setError(err.message);
      });
    return () => {
      cancel = true;
    };
  }, [error, navigate, params, setUser]);

  if (!error) return <AuthWait label="Signing in…" />;

  return (
    <div className={authScreen}>
      <section className={authCard}>
        <p className={kicker}>BioShiftOps</p>
        <h1 className="mb-2 text-4xl">Sign-in failed</h1>
        <Banner error={error} />
        <a className={textLink} href="/login">Back to sign in</a>
      </section>
    </div>
  );
}
