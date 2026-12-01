const ACCESS_KEY = "bioshift.access";
const REFRESH_KEY = "bioshift.refresh";

export function authTokens() {
  return {
    access: localStorage.getItem(ACCESS_KEY) || "",
    refresh: localStorage.getItem(REFRESH_KEY) || "",
  };
}

export function saveSession(accessToken, refreshToken) {
  localStorage.setItem(ACCESS_KEY, accessToken);
  localStorage.setItem(REFRESH_KEY, refreshToken);
}

export function clearSession() {
  localStorage.removeItem(ACCESS_KEY);
  localStorage.removeItem(REFRESH_KEY);
}

let refreshPromise = null;
let pendingRequests = 0;
const pendingListeners = new Set();

function setPending(count) {
  pendingRequests = count;
  pendingListeners.forEach((listener) => listener(pendingRequests));
}

export function subscribePending(listener) {
  pendingListeners.add(listener);
  listener(pendingRequests);
  return () => pendingListeners.delete(listener);
}

async function refreshAccess() {
  const refreshToken = localStorage.getItem(REFRESH_KEY);
  if (!refreshToken) {
    clearSession();
    window.dispatchEvent(new Event("bioshift-unauthorized"));
    throw new Error("Authentication required");
  }
  if (!refreshPromise) {
    refreshPromise = fetch("/api/auth/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: refreshToken }),
    })
      .then(async (response) => {
        const data = await response.json().catch(() => ({}));
        if (!response.ok || !data.access_token || !data.refresh_token) {
          clearSession();
          window.dispatchEvent(new Event("bioshift-unauthorized"));
          throw new Error(data.detail || "Authentication required");
        }
        saveSession(data.access_token, data.refresh_token);
        return data.access_token;
      })
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
}

export async function api(path, options = {}, allowRefresh = true) {
  setPending(pendingRequests + 1);
  try {
  const headers = { ...(options.headers || {}) };
  if (options.body !== undefined && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  const accessToken = localStorage.getItem(ACCESS_KEY);
  if (accessToken && !headers.Authorization) {
    headers.Authorization = `Bearer ${accessToken}`;
  }
  const response = await fetch(path, {
    headers,
    method: options.method || "GET",
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
  });
  if (
    response.status === 401 &&
    allowRefresh &&
    localStorage.getItem(REFRESH_KEY) &&
    !path.startsWith("/api/auth/refresh") &&
    !path.startsWith("/api/auth/logout")
  ) {
    await refreshAccess();
    return api(path, options, false);
  }
  const text = await response.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { detail: text };
    }
  }
  if (!response.ok) {
    let detail = data?.detail || response.statusText;
    if (Array.isArray(data?.errors) && data.errors.length) {
      const extra = data.errors.map((item) => item.message).filter(Boolean).join("; ");
      if (extra) detail = `${detail} ${extra}`;
    }
    if (Array.isArray(detail)) {
      detail = detail.map((item) => item.msg || JSON.stringify(item)).join("; ");
    } else if (detail && typeof detail === "object") {
      detail = JSON.stringify(detail);
    }
    throw new Error(detail || "Request failed");
  }
  return data;
  } finally {
    setPending(pendingRequests - 1);
  }
}

export function bytes(value) {
  if (value === null || value === undefined) return "—";
  const size = Number(value);
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  if (size < 1024 * 1024 * 1024) return `${(size / (1024 * 1024)).toFixed(1)} MB`;
  return `${(size / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

export function num(value, digits = 3) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  return Number(value).toFixed(digits);
}
