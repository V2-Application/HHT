// Thin fetch wrapper for the HHT Flask API (same origin, relative URLs).
const TOKEN_KEY = "hht_admin_token";
const USER_KEY = "hht_admin_user";

let onUnauthorized = () => {};
let onConnection = () => {};

export const session = {
  get token() { return sessionStorage.getItem(TOKEN_KEY); },
  get user() {
    try { return JSON.parse(sessionStorage.getItem(USER_KEY) || "null"); } catch { return null; }
  },
  set(token, user) {
    sessionStorage.setItem(TOKEN_KEY, token);
    sessionStorage.setItem(USER_KEY, JSON.stringify(user));
  },
  clear() {
    sessionStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem(USER_KEY);
  },
};

export function setHandlers({ unauthorized, connection }) {
  if (unauthorized) onUnauthorized = unauthorized;
  if (connection) onConnection = connection;
}

export class ApiError extends Error {
  constructor(message, status, body) { super(message); this.status = status; this.body = body; }
}

function qs(params) {
  if (!params) return "";
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") p.set(k, v);
  }
  const s = p.toString();
  return s ? `?${s}` : "";
}

async function raw(method, path, { params, body, auth = true } = {}) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (auth && session.token) headers.Authorization = `Bearer ${session.token}`;
  let res;
  try {
    res = await fetch(path + qs(params), { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  } catch (e) {
    onConnection(false);
    throw new ApiError("Cannot reach the HHT server. Check the network connection.", 0);
  }
  onConnection(true);
  // 401 = missing/expired token, 422 = malformed token (flask-jwt-extended). Both mean: log in again.
  if (auth && (res.status === 401 || res.status === 422)) {
    onUnauthorized();
    throw new ApiError("Your session has ended. Please sign in again.", res.status);
  }
  return res;
}

export async function request(method, path, opts = {}) {
  const res = await raw(method, path, opts);
  let json = null;
  try { json = await res.json(); } catch { /* non-JSON */ }
  if (!res.ok || (json && json.success === false)) {
    const msg = (json && (json.message || json.msg)) || `Request failed (${res.status})`;
    throw new ApiError(msg, res.status, json);
  }
  return json ? json.data : null;
}

export const api = {
  get: (path, params) => request("GET", path, { params }),
  post: (path, body) => request("POST", path, { body: body ?? {} }),
  put: (path, body) => request("PUT", path, { body: body ?? {} }),
  patch: (path, body) => request("PATCH", path, { body: body ?? {} }),
  del: (path) => request("DELETE", path),
  login: (username, password) => request("POST", "/api/auth/login", { body: { username, password }, auth: false }),

  /** Download a binary file (needs the Authorization header, so plain <a href> won't do). */
  async download(path, params, fallbackName) {
    const res = await raw("GET", path, { params });
    if (!res.ok) {
      let msg = `Download failed (${res.status})`;
      try { const j = await res.json(); msg = j.message || msg; } catch { /* ignore */ }
      throw new ApiError(msg, res.status);
    }
    const blob = await res.blob();
    const cd = res.headers.get("Content-Disposition") || "";
    const m = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(cd);
    const name = m ? decodeURIComponent(m[1]) : fallbackName;
    const url = URL.createObjectURL(blob);
    const a = Object.assign(document.createElement("a"), { href: url, download: name });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    return name;
  },
};
