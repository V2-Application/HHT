import { api, session, setHandlers } from "./api.js";
import { clear, h, toast } from "./ui.js";
import overview from "./pages/overview.js";
import devices from "./pages/devices.js";
import transactions from "./pages/transactions.js";
import allocations from "./pages/allocations.js";
import alerts from "./pages/alerts.js";
import master from "./pages/master.js";
import reports from "./pages/reports.js";

const ROUTES = {
  overview: { title: "Overview", page: overview },
  devices: { title: "Device register", page: devices },
  transactions: { title: "Transactions", page: transactions },
  allocations: { title: "Allocations", page: allocations },
  alerts: { title: "Alerts", page: alerts },
  master: { title: "Master data", page: master },
  reports: { title: "Reports", page: reports },
};

const $ = (id) => document.getElementById(id);
let renderToken = 0;

// ── Session handling ───────────────────────────────────────────────────────
function showLogin(message) {
  session.clear();
  document.getElementById("drawer-host").replaceChildren();
  document.getElementById("modal-host").replaceChildren();
  $("app-view").hidden = true;
  $("login-view").hidden = false;
  const errBox = $("login-error");
  errBox.hidden = !message;
  errBox.textContent = message || "";
  $("login-pass").value = "";
  $("login-user").focus();
}

function showApp() {
  const u = session.user;
  $("user-name").textContent = u?.name || u?.username || "-";
  $("login-view").hidden = true;
  $("app-view").hidden = false;
  if (!location.hash || !ROUTES[routeName()]) location.hash = "#/overview";
  else render();
  refreshAlertBadge();
}

setHandlers({
  unauthorized: () => { if (!$("app-view").hidden || session.token) showLogin("Your session has ended. Please sign in again."); },
  connection: (online) => {
    const c = $("conn-status");
    c.classList.toggle("off", !online);
    c.textContent = online ? "\u25CF Online" : "\u25CF Offline";
  },
});

$("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const user = $("login-user").value.trim();
  const pass = $("login-pass").value;
  const errBox = $("login-error");
  const btn = $("login-btn");
  if (!user || !pass) {
    errBox.textContent = "Enter your username and password.";
    errBox.hidden = false;
    return;
  }
  btn.disabled = true;
  btn.textContent = "Signing in...";
  errBox.hidden = true;
  try {
    const data = await api.login(user, pass);
    if (data.user.role !== "INFRA_MANAGER") {
      errBox.textContent = `${data.user.name || user} is a Team Lead account. This dashboard is for the DC IT Infra Manager only - please use the HHT Android app.`;
      errBox.hidden = false;
      return;
    }
    const { password, ...safeUser } = data.user;   // never keep the hash client-side
    session.set(data.token, safeUser);
    showApp();
  } catch (err) {
    errBox.textContent = err.status === 401 ? "Invalid username or password." : err.message;
    errBox.hidden = false;
  } finally {
    btn.disabled = false;
    btn.textContent = "Sign in";
  }
});

$("logout-btn").addEventListener("click", () => {
  showLogin();
  history.replaceState(null, "", "#/overview");
});

// ── Router ─────────────────────────────────────────────────────────────────
function routeName() {
  return (location.hash.replace(/^#\/?/, "").split(/[/?]/)[0]) || "overview";
}

export function routeParams() {
  const q = location.hash.split("?")[1] || "";
  return Object.fromEntries(new URLSearchParams(q));
}

async function render() {
  if (!session.token) return showLogin();
  const name = ROUTES[routeName()] ? routeName() : "overview";
  const { title, page } = ROUTES[name];
  $("page-title").textContent = title;
  document.title = `${title} - HHT Control Centre`;
  for (const a of document.querySelectorAll("#nav a")) {
    if (a.dataset.route === name) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  const main = $("main");
  const token = ++renderToken;
  clear(main);
  try {
    await page(main, { params: routeParams(), isCurrent: () => token === renderToken, refreshAlertBadge });
  } catch (e) {
    if (token === renderToken) clear(main, h("div", { class: "state error", role: "alert" }, e.message || String(e)));
  }
}

window.addEventListener("hashchange", () => {
  if (!$("app-view").hidden) {
    render();
    $("main").focus({ preventScroll: true });
  }
});

export async function refreshAlertBadge() {
  try {
    const s = await api.get("/api/alerts/summary");
    const b = $("nav-alert-count");
    b.textContent = s.total_unread;
    b.hidden = !s.total_unread;
    b.setAttribute("aria-label", `${s.total_unread} open alerts`);
  } catch { /* badge is best-effort */ }
}

// ── Boot ───────────────────────────────────────────────────────────────────
if (session.token && session.user?.role === "INFRA_MANAGER") {
  showApp();
  api.get("/api/auth/me").catch(() => {});   // validates the stored token; 401 -> login
} else {
  showLogin();
}

window.addEventListener("unhandledrejection", (e) => {
  if (e.reason?.status === 401 || e.reason?.status === 422) return;
  if (e.reason?.message) toast(e.reason.message, "error");
});
