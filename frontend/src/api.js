const ROOT = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/$/, "");
export const apiRoot = ROOT;
export async function request(path, { method = "GET", body, signal } = {}) {
  let response;
  try {
    response = await fetch(`${ROOT}${path}`, {
      method,
      headers: { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error(
      "Cannot connect to FastAPI. Check that the backend is running on " + ROOT,
    );
  }
  let payload;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  if (!response.ok) {
    const detail = payload?.detail;
    throw new Error(
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((x) => x.msg).join("; ")
          : `Request failed (${response.status})`,
    );
  }
  if (method.toUpperCase() !== "GET") notifyChange();
  return payload;
}
export function qs(params) {
  const s = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== "" && v !== null && v !== undefined) s.set(k, String(v));
  });
  return s.toString();
}

const listeners = new Set();
let source = null,
  fallback = null,
  debounce = null;
function notifyChange() {
  clearTimeout(debounce);
  debounce = setTimeout(() => {
    for (const listener of [...listeners]) listener();
  }, 150);
}
export function subscribeChanges(listener) {
  listeners.add(listener);
  if (!source && !fallback) {
    if (typeof EventSource !== "undefined") {
      source = new EventSource(ROOT + "/api/v1/events");
      source.addEventListener("change", notifyChange);
      source.onopen = () => {
        clearInterval(fallback);
        fallback = null;
        notifyChange();
      };
      source.onerror = () => {
        if (!fallback) fallback = setInterval(notifyChange, 5000);
      };
    } else fallback = setInterval(notifyChange, 5000);
  }
  return () => {
    listeners.delete(listener);
    if (!listeners.size) {
      source?.close();
      source = null;
      clearInterval(fallback);
      fallback = null;
      clearTimeout(debounce);
    }
  };
}
