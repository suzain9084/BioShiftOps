import { createContext, useContext, useEffect, useState } from "react";
import { api, authTokens, clearSession } from "./api";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let cancel = false;

    async function load() {
      const { access, refresh } = authTokens();
      if (!access && !refresh) {
        if (!cancel) setReady(true);
        return;
      }
      try {
        const profile = await api("/api/auth/me");
        if (!cancel) setUser(profile);
      } catch {
        if (!cancel) setUser(null);
      } finally {
        if (!cancel) setReady(true);
      }
    }

    function signedOut() {
      setUser(null);
    }

    load();
    window.addEventListener("bioshift-unauthorized", signedOut);
    return () => {
      cancel = true;
      window.removeEventListener("bioshift-unauthorized", signedOut);
    };
  }, []);

  async function signOut() {
    const { access, refresh } = authTokens();
    clearSession();
    setUser(null);
    if (!access || !refresh) return;
    try {
      await fetch("/api/auth/logout", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${access}`,
        },
        body: JSON.stringify({ refresh_token: refresh }),
      });
    } catch {
      /* The local session is already gone. */
    }
  }

  return (
    <AuthContext.Provider value={{ user, ready, setUser, signOut }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}
