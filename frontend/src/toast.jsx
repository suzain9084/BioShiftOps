import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { CircleAlert, CircleCheck, X } from "lucide-react";

const ToastContext = createContext(null);
const LIMIT = 4;

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);

  const dismiss = useCallback((id) => {
    setToasts((current) => current.filter((item) => item.id !== id));
  }, []);

  const push = useCallback((toast) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    setToasts((current) => [...current, { id, ...toast }].slice(-LIMIT));
    window.setTimeout(() => dismiss(id), toast.duration || 5000);
  }, [dismiss]);

  const value = useMemo(() => ({ push }), [push]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="toaster" aria-live="polite">
        {toasts.map((toast) => {
          const error = toast.kind === "error";
          const Icon = error ? CircleAlert : CircleCheck;
          return (
            <article key={toast.id} className={error ? "toast error" : "toast"} role={error ? "alert" : "status"}>
              <Icon size={18} aria-hidden="true" />
              <p>{toast.message}</p>
              <button type="button" aria-label="Dismiss notification" onClick={() => dismiss(toast.id)}>
                <X size={16} aria-hidden="true" />
              </button>
            </article>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const value = useContext(ToastContext);
  if (!value) throw new Error("useToast must be used inside ToastProvider");
  return value;
}

const recent = { token: "", at: 0 };

export function Banner({ error, note }) {
  const { push } = useToast();
  const message = error || note || "";
  const kind = error ? "error" : "success";

  useEffect(() => {
    if (!message) return undefined;
    const token = `${kind}:${message}`;
    const now = Date.now();
    if (recent.token === token && now - recent.at < 500) return undefined;
    recent.token = token;
    recent.at = now;
    push({ kind, message });
    return undefined;
  }, [kind, message, push]);

  return null;
}
