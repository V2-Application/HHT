// Small DOM + UI helpers. Everything is built with h(), which sets text via textContent,
// so data from the API is never interpreted as HTML.

export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v === undefined || v === null || v === false) continue;
      if (k === "class") el.className = v;
      else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
      else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2).toLowerCase(), v);
      else if (k === "dataset") Object.assign(el.dataset, v);
      else if (k in el && typeof v !== "string") el[k] = v;      // value, checked, disabled, ...
      else el.setAttribute(k, v === true ? "" : v);
    }
  }
  append(el, children);
  return el;
}

function append(el, children) {
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
}

export function clear(el, ...children) {
  el.replaceChildren();
  append(el, children);
  return el;
}

// ── Formatting ─────────────────────────────────────────────────────────────
export function todayStr(offsetDays = 0) {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

/** Server timestamps are naive 'YYYY-MM-DD HH:MM:SS' in the warehouse's business time zone
 *  (APP_TZ), so they are shown as-is - no time-zone conversion. */
export function fmtTime(s, { date = true } = {}) {
  if (!s) return "-";
  const m = /^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})/.exec(String(s));
  if (!m) return String(s);
  return date ? `${m[1]} ${m[2]}` : m[2];
}

const parseLocal = (s) => new Date(String(s).replace(" ", "T"));

/** Elapsed time; open-ended durations assume the browser runs in the business time zone. */
export function duration(from, to) {
  if (!from) return "-";
  const a = parseLocal(from);
  const b = to ? parseLocal(to) : new Date();
  const mins = Math.max(0, Math.round((b - a) / 60000));
  return `${Math.floor(mins / 60)}h ${mins % 60}m`;
}

export const SHIFTS = { MO: "Morning", AF: "Afternoon", NT: "Night" };

const PILL = {
  AVAILABLE: "p-green", ISSUED: "p-blue", REPAIR: "p-warn", FAULTY: "p-danger", LOST: "p-danger",
  RETURNED: "p-green", MISSING: "p-danger", ACTIVE: "p-purple", CLOSED: "p-grey",
  CRITICAL: "p-danger", WARNING: "p-warn", INFO: "p-blue", OK: "p-green",
  DONE: "p-green", ALERT: "p-danger", "1 LEFT": "p-warn",
  INFRA_MANAGER: "p-purple", TEAM_LEAD: "p-blue", Active: "p-green", Inactive: "p-grey",
  STORE: "p-grey", TL_POOL: "p-purple", WITH_EMPLOYEE: "p-blue",
};
export function pill(text, cls) {
  return h("span", { class: `pill ${cls || PILL[text] || "p-grey"}` }, text ?? "-");
}

// ── States ─────────────────────────────────────────────────────────────────
export const loading = (msg = "Loading...") =>
  h("div", { class: "state", role: "status" }, h("span", { class: "spin", "aria-hidden": "true" }), msg);
export const empty = (msg = "Nothing to show.", icon = "\u2205") =>
  h("div", { class: "state" }, h("span", { class: "state-ic", "aria-hidden": "true" }, icon), msg);
export function errorState(e, retry) {
  return h("div", { class: "state error", role: "alert" },
    h("span", { class: "state-ic", "aria-hidden": "true" }, "!"),
    e?.message || String(e),
    retry && h("button", { class: "btn btn-ghost btn-sm", type: "button", onclick: retry }, "Retry"));
}

/** Load async content into a container with loading / error / retry handling. */
export async function load(container, fn, render) {
  clear(container, loading());
  try {
    const data = await fn();
    clear(container, render(data));
  } catch (e) {
    if (e?.status === 401 || e?.status === 422) return;
    clear(container, errorState(e, () => load(container, fn, render)));
  }
}

// ── Table ──────────────────────────────────────────────────────────────────
/** cols: [{ label, render(row) | key, class }] */
export function table(cols, rows, { onRow, rowClass, emptyMsg, caption } = {}) {
  if (!rows || rows.length === 0) return empty(emptyMsg);
  return h("table", null,
    caption && h("caption", { class: "sr-only" }, caption),
    h("thead", null, h("tr", null, cols.map((c) => h("th", { scope: "col", class: c.class }, c.label)))),
    h("tbody", null, rows.map((r) => {
      const tr = h("tr", { class: [onRow ? "clickable" : "", rowClass ? rowClass(r) : ""].join(" ").trim() || null },
        cols.map((c) => {
          const v = c.render ? c.render(r) : r[c.key];
          return h("td", { class: c.class }, v === null || v === undefined || v === "" ? "-" : v);
        }));
      if (onRow) {
        tr.tabIndex = 0;
        tr.addEventListener("click", (ev) => { if (!ev.target.closest("button,a,input,select")) onRow(r); });
        tr.addEventListener("keydown", (ev) => { if (ev.key === "Enter" && ev.target === tr) onRow(r); });
      }
      return tr;
    })));
}

// ── Toasts ─────────────────────────────────────────────────────────────────
export function toast(msg, type = "ok") {
  const t = h("div", { class: `toast ${type === "error" ? "error" : ""}` }, msg);
  document.getElementById("toast-host").append(t);
  setTimeout(() => t.remove(), type === "error" ? 6000 : 3500);
}

// ── Overlays (drawer + modal) with focus handling ──────────────────────────
function overlay(hostId, panel, onClose) {
  const host = document.getElementById(hostId);
  const prevFocus = document.activeElement;
  const ov = h("div", { class: "overlay" });
  const close = () => {
    host.replaceChildren();
    document.removeEventListener("keydown", onKey);
    onClose?.();
    prevFocus?.focus?.();
  };
  const onKey = (e) => {
    if (e.key === "Escape") close();
    if (e.key === "Tab") {           // simple focus trap
      const f = [...panel.querySelectorAll("button,input,select,textarea,a[href],[tabindex='0']")].filter((x) => !x.disabled);
      if (!f.length) return;
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f.at(-1).focus(); }
      else if (!e.shiftKey && document.activeElement === f.at(-1)) { e.preventDefault(); f[0].focus(); }
    }
  };
  ov.addEventListener("click", close);
  document.addEventListener("keydown", onKey);
  host.replaceChildren(ov, panel);
  setTimeout(() => (panel.querySelector("[autofocus],input,select,textarea,button:not(.close-x)") || panel).focus(), 30);
  return close;
}

export function drawer(title, body) {
  const panel = h("aside", { class: "drawer", role: "dialog", "aria-modal": "true", "aria-label": title, tabindex: "-1" });
  const close = overlay("drawer-host", panel);
  panel.append(
    h("div", { class: "drawer-head" }, h("h2", null, title),
      h("button", { class: "close-x", type: "button", "aria-label": "Close", onclick: () => close() }, "\u00D7")),
    h("div", { class: "drawer-body" }, body));
  return { close, body: panel.querySelector(".drawer-body") };
}

/**
 * Modal form. fields: [{ name, label, type, options:[{value,label}], value, required, hint, span2, placeholder }]
 * onSubmit(values) -> Promise; throwing shows the message in the modal.
 */
export function formModal({ title, fields, submitLabel = "Save", onSubmit, wide = false, intro, danger = false }) {
  const errorBox = h("div", { class: "form-error", role: "alert", hidden: true });
  const inputs = {};
  const grid = h("div", { class: "form-grid" }, fields.map((f) => {
    let input;
    const id = `f_${f.name}_${Math.random().toString(36).slice(2, 7)}`;
    if (f.type === "select") {
      input = h("select", { id, name: f.name, required: f.required },
        (f.options || []).map((o) => h("option", { value: o.value, selected: String(o.value) === String(f.value ?? "") }, o.label)));
    } else if (f.type === "checkbox") {
      input = h("input", { id, type: "checkbox", name: f.name, checked: !!f.value });
      inputs[f.name] = input;
      return h("label", { class: `check ${f.span2 ? "span2" : ""}`, for: id }, input, f.label);
    } else if (f.type === "custom") {
      inputs[f.name] = f.element;
      return h("div", { class: `fld ${f.span2 ? "span2" : ""}` }, h("span", { class: "fld-lbl" }, f.label), f.element,
        f.hint && h("span", { class: "fld-hint" }, f.hint));
    } else {
      input = h("input", { id, name: f.name, type: f.type || "text", value: f.value ?? "", required: f.required,
        placeholder: f.placeholder, autocomplete: f.autocomplete || "off", minlength: f.minlength });
    }
    inputs[f.name] = input;
    return h("div", { class: `fld ${f.span2 ? "span2" : ""}` },
      h("label", { class: "fld-lbl", for: id }, f.label + (f.required ? " *" : "")), input,
      f.hint && h("span", { class: "fld-hint" }, f.hint));
  }));
  const submit = h("button", { class: `btn ${danger ? "btn-danger" : "btn-primary"}`, type: "submit" }, submitLabel);
  const form = h("form", { class: `modal ${wide ? "wide" : ""}`, role: "dialog", "aria-modal": "true", "aria-label": title, novalidate: true });
  const close = overlay("modal-host", form);
  form.append(
    h("div", { class: "modal-head" }, h("h2", null, title),
      h("button", { class: "close-x", type: "button", "aria-label": "Close", onclick: () => close() }, "\u00D7")),
    h("div", { class: "modal-body" }, intro, grid, errorBox),
    h("div", { class: "modal-foot" },
      h("button", { class: "btn btn-ghost", type: "button", onclick: () => close() }, "Cancel"), submit));

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    errorBox.hidden = true;
    const values = {};
    let missing = null;
    for (const f of fields) {
      const el = inputs[f.name];
      if (f.type === "custom") { values[f.name] = f.getValue ? f.getValue() : undefined; continue; }
      values[f.name] = f.type === "checkbox" ? el.checked : (el.value ?? "").trim();
      el.removeAttribute?.("aria-invalid");
      if (f.required && !values[f.name]) { el.setAttribute("aria-invalid", "true"); missing ??= f; }
    }
    if (missing) {
      errorBox.textContent = `${missing.label} is required.`;
      errorBox.hidden = false;
      inputs[missing.name].focus();
      return;
    }
    submit.disabled = true;
    const label = submit.textContent;
    submit.replaceChildren(h("span", { class: "spin", "aria-hidden": "true" }), "Saving...");
    try {
      await onSubmit(values, { inputs });
      close();
    } catch (err) {
      errorBox.textContent = err.message || String(err);
      errorBox.hidden = false;
    } finally {
      submit.disabled = false;
      submit.textContent = label;
    }
  });
  return { close, inputs, form };
}

export function confirmModal(title, message, confirmLabel = "Confirm", danger = true) {
  return new Promise((resolve) => {
    let done = false;
    const m = formModal({
      title, fields: [], submitLabel: confirmLabel, danger,
      intro: h("p", null, message),
      onSubmit: async () => { done = true; resolve(true); },
    });
    // resolve(false) when closed any other way
    const obs = new MutationObserver(() => {
      if (!m.form.isConnected) { obs.disconnect(); if (!done) resolve(false); }
    });
    obs.observe(document.getElementById("modal-host"), { childList: true });
  });
}

export function debounce(fn, ms = 250) {
  let t;
  return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}

/** Labelled form control for toolbars. */
export function field(label, control, cls = "") {
  const id = control.id || `t_${Math.random().toString(36).slice(2, 8)}`;
  control.id = id;
  return h("div", { class: `fld ${cls}` }, h("label", { class: "fld-lbl", for: id }, label), control);
}

export function select(options, value, attrs = {}) {
  return h("select", attrs, options.map((o) =>
    h("option", { value: o.value, selected: String(o.value) === String(value ?? "") }, o.label)));
}
