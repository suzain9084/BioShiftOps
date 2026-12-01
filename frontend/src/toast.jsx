import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { CircleAlert, CircleCheck, X } from "lucide-react";
import { toast, toastConfirm, toastError, toastNo, toastYes, toaster } from "./ui";

const ToastContext = createContext(null);
const LIMIT = 4;
const HEAVY_PROMPT = "This takes time to perform. Do you really want to do this?";

function toastId() {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function trim(items) {
  const confirms = items.filter((item) => item.kind === "confirm");
  const notes = items.filter((item) => item.kind !== "confirm");
  const room = Math.max(0, LIMIT - confirms.length);
  return [...notes.slice(-room), ...confirms];
}

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const resolvers = useRef(new Map());

  const finish = useCallback((id, accepted) => {
    const resolve = resolvers.current.get(id);
    resolvers.current.delete(id);
    setToasts((current) => current.filter((item) => item.id !== id));
    if (resolve) resolve(accepted);
  }, []);

  const dismiss = useCallback((id) => {
    finish(id, false);
  }, [finish]);

  const push = useCallback((toast) => {
    const id = toastId();
    setToasts((current) => trim([...current, { id, ...toast }]));
    if (toast.kind !== "confirm") {
      window.setTimeout(() => dismiss(id), toast.duration || 5000);
    }
  }, [dismiss]);

  const confirm = useCallback((message) => {
    const id = toastId();
    return new Promise((resolve) => {
      resolvers.current.set(id, resolve);
      setToasts((current) => trim([...current, { id, kind: "confirm", message }]));
    });
  }, []);

  const confirmHeavy = useCallback(() => confirm(HEAVY_PROMPT), [confirm]);

  const value = useMemo(() => ({ push, confirm, confirmHeavy }), [push, confirm, confirmHeavy]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className={toaster} aria-live="polite">
        {toasts.map((item) => {
          if (item.kind === "confirm") {
            return (
              <article key={item.id} className={toastConfirm} role="alert">
                <CircleAlert className="mt-0.5 shrink-0 text-warn-ink" size={18} aria-hidden="true" />
                <div className="min-w-0 flex-1">
                  <p className="m-0">{item.message}</p>
                  <div className="mt-2.5 flex flex-wrap gap-2">
                    <button type="button" className={toastYes} onClick={() => finish(item.id, true)}>Yes</button>
                    <button type="button" className={toastNo} onClick={() => finish(item.id, false)}>No</button>
                  </div>
                </div>
              </article>
            );
          }
          const error = item.kind === "error";
          const Icon = error ? CircleAlert : CircleCheck;
          return (
            <article key={item.id} className={error ? toastError : toast} role={error ? "alert" : "status"}>
              <Icon size={18} aria-hidden="true" />
              <p>{item.message}</p>
              <button type="button" aria-label="Dismiss notification" onClick={() => dismiss(item.id)}>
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
