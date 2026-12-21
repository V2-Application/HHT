import { api } from "../api.js";
import { lookups, sectionOptions } from "../lookups.js";
import {
  clear, debounce, drawer, duration, empty, errorState, field, fmtTime, formModal, h, load, loading, pill, select, table, toast,
} from "../ui.js";

const STATUSES = ["AVAILABLE", "ISSUED", "REPAIR", "FAULTY", "LOST"];
const SETTABLE = ["AVAILABLE", "REPAIR", "FAULTY", "LOST"];
export const LOCATION_LABEL = { STORE: "In store", TL_POOL: "With team lead", WITH_EMPLOYEE: "With employee" };
const locPill = (loc) => (loc ? pill(LOCATION_LABEL[loc] || loc, { STORE: "p-grey", TL_POOL: "p-purple", WITH_EMPLOYEE: "p-blue" }[loc]) : null);

export default async function devices(main, { params }) {
  const state = { q: params.q || "", status: params.status || "", section_id: "", location: params.location || "" };
  const search = h("input", { type: "search", placeholder: "Device no, barcode or ID", value: state.q, "aria-describedby": "dev-count" });
  const secSel = select([{ value: "", label: "All sections" }, { value: "NONE", label: "No section" }], "");
  const locSel = select([{ value: "", label: "Anywhere" }, ...Object.entries(LOCATION_LABEL).map(([v, l]) => ({ value: v, label: l }))],
    state.location);
  const chips = h("div", { class: "chips", role: "group", "aria-label": "Filter by status" });
  const count = h("span", { id: "dev-count", class: "muted", "aria-live": "polite" });
  const body = h("div", { class: "table-wrap" });

  main.append(
    h("div", { class: "toolbar" },
      field("Search", search, "grow"),
      field("Section", secSel),
      field("Location", locSel),
      h("div", { class: "spacer" }),
      h("button", { class: "btn btn-primary", type: "button", onclick: () => deviceForm(null, refresh) }, "+ Register device")),
    chips,
    h("section", { class: "card card-flush" },
      h("div", { class: "card-head" }, h("h2", { class: "card-title" }, "Device register"), count),
      body));

  sectionOptions("All sections").then((opts) => {
    for (const o of opts.slice(1)) secSel.append(h("option", { value: o.value }, o.label));
  }).catch(() => {});

  function renderChips(counts) {
    const total = Object.values(counts).reduce((a, b) => a + b, 0);
    const chip = (value, label, n) => h("button", {
      type: "button", class: "chip", "aria-pressed": String(state.status === value),
      onclick: () => { state.status = value; refresh(); },
    }, label, h("b", null, n));
    clear(chips, chip("", "All", total), STATUSES.map((s) => chip(s, s[0] + s.slice(1).toLowerCase(), counts[s] ?? 0)));
  }

  async function refresh() {
    clear(body, loading());
    try {
      const d = await api.get("/api/admin/devices",
        { q: state.q, status: state.status, section_id: state.section_id, location: state.location });
      renderChips(d.status_counts);
      count.textContent = `${d.items.length} of ${d.total} shown`;
      clear(body, table([
        { label: "Device", render: (r) => h("strong", { class: "mono" }, r.device_no) },
        { label: "Barcode", render: (r) => h("span", { class: "mono muted" }, r.barcode) },
        { label: "Status", render: (r) => pill(r.status) },
        { label: "Location", render: (r) => locPill(r.location) },
        { label: "Section", key: "section_name" },
        { label: "Held by", render: (r) => r.holder_name ? h("span", null, `${r.holder_name} (${r.holder_emp_code})`,
          r.open_tx_status === "MISSING" ? h("span", null, " ", pill("MISSING")) : null)
          : (r.pool_tl_name ? `TL ${r.pool_tl_name}` : null) },
        { label: "Since", render: (r) => r.holder_since ? `${fmtTime(r.holder_since)} \u00B7 ${duration(r.holder_since)}` : null, class: "nowrap" },
        { label: "Last activity", render: (r) => fmtTime(r.last_activity), class: "nowrap muted" },
        { label: "", class: "actions", render: (r) => h("span", null,
          h("button", { class: "btn btn-ghost btn-sm", type: "button", onclick: () => statusForm(r, refresh) }, "Status"),
          h("button", { class: "btn btn-ghost btn-sm", type: "button", onclick: () => openHistory(r.id, refresh) }, "History")) },
      ], d.items, {
        onRow: (r) => openHistory(r.id, refresh),
        emptyMsg: "No devices match these filters.",
        caption: "Device register",
      }));
    } catch (e) {
      if (e.status !== 401) clear(body, errorState(e, refresh));
    }
  }

  search.addEventListener("input", debounce(() => { state.q = search.value.trim(); refresh(); }, 250));
  secSel.addEventListener("change", () => { state.section_id = secSel.value; refresh(); });
  locSel.addEventListener("change", () => { state.location = locSel.value; refresh(); });
  refresh();
}

export function statusForm(dev, done) {
  const out = dev.location && dev.location !== "STORE";
  const where = dev.location === "WITH_EMPLOYEE" ? `with ${dev.holder_name} (${dev.holder_emp_code})`
    : `in ${dev.pool_tl_name || "a team lead"}'s pool`;
  formModal({
    title: `Change status - ${dev.device_no}`,
    intro: h("p", { class: "muted" },
      "Current status: ", pill(dev.status), " ", locPill(dev.location),
      out ? ` The device is ${where}. Only LOST can be set until it is returned through the normal flow` +
        (dev.location === "WITH_EMPLOYEE" ? " (the open transaction will be flagged MISSING)." : " (it is removed from the TL's pending returns).")
        : ""),
    fields: [
      { name: "status", label: "New status", type: "select", required: true,
        value: out ? "LOST" : (dev.status === "AVAILABLE" ? "REPAIR" : "AVAILABLE"),
        options: (out ? ["LOST"] : SETTABLE).map((s) => ({ value: s, label: s })) },
      { name: "remarks", label: "Remarks", placeholder: "Optional - e.g. sent to vendor, screen cracked", span2: true },
    ],
    submitLabel: "Update status",
    onSubmit: async (v) => {
      const r = await api.patch(`/api/admin/devices/${encodeURIComponent(dev.id)}/status`, v);
      toast(`${r.device_no}: ${r.previous_status} \u2192 ${r.status}`);
      done?.();
    },
  });
}

export function deviceForm(dev, done) {
  formModal({
    title: dev ? `Edit ${dev.device_no}` : "Register device",
    fields: [
      { name: "device_no", label: "Device number", required: true, value: dev?.device_no, placeholder: "HHT-0049" },
      { name: "barcode", label: "Barcode", required: true, value: dev?.barcode, placeholder: "BAR00000049" },
      ...(dev ? [] : [{ name: "status", label: "Initial status", type: "select", value: "AVAILABLE",
        options: SETTABLE.map((s) => ({ value: s, label: s })) }]),
    ],
    onSubmit: async (v) => {
      if (dev) await api.put(`/api/admin/devices/${encodeURIComponent(dev.id)}`, v);
      else await api.post("/api/admin/devices", v);
      toast(dev ? "Device updated" : `Device ${v.device_no} registered`);
      lookups.invalidate();
      done?.();
    },
  });
}

const KIND_LABEL = { ALLOCATED: "Allocated to TL", ISSUED: "Issued", RETURNED: "Returned by employee",
  TL_RETURN: "Received from TL", MISSING: "Missing" };

export function openHistory(deviceId, onChange) {
  const d = drawer("Device history", loading());
  const render = () => load(d.body, () => api.get(`/api/admin/devices/${encodeURIComponent(deviceId)}/history`), (data) => {
    const dev = data.device;
    return h("div", { style: { display: "flex", flexDirection: "column", gap: "16px" } },
      h("div", { style: { display: "flex", alignItems: "center", gap: "10px", flexWrap: "wrap" } },
        h("span", { class: "mono", style: { fontSize: "20px", fontWeight: 700 } }, dev.device_no), pill(dev.status)),
      h("dl", { class: "kv" },
        h("dt", null, "Barcode"), h("dd", { class: "mono" }, dev.barcode),
        h("dt", null, "Internal ID"), h("dd", { class: "mono" }, dev.id),
        h("dt", null, "Location"), h("dd", null, locPill(dev.location)),
        h("dt", null, "Section"), h("dd", null, dev.section_name || "-"),
        h("dt", null, "Team lead"), h("dd", null, dev.pool_tl_name ? `${dev.pool_tl_name} (allocation ${dev.pool_doc_no})` : "-"),
        h("dt", null, "Held by"), h("dd", null, dev.holder_name ? `${dev.holder_name} (${dev.holder_emp_code}) since ${fmtTime(dev.holder_since)}` : "-"),
        h("dt", null, "Registered"), h("dd", null, fmtTime(dev.created_at)),
        h("dt", null, "Totals"), h("dd", null,
          `${data.allocations.length} allocations \u00B7 ${data.transactions.length} issues \u00B7 ${data.tl_returns.length} TL returns`)),
      h("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap" } },
        h("button", { class: "btn btn-accent btn-sm", type: "button",
          onclick: () => statusForm(dev, () => { render(); onChange?.(); }) }, "Change status"),
        dev.location === "TL_POOL" && h("button", { class: "btn btn-primary btn-sm", type: "button",
          onclick: () => receiveFromTl(dev, () => { render(); onChange?.(); }) }, "Receive from TL"),
        h("button", { class: "btn btn-ghost btn-sm", type: "button",
          onclick: () => deviceForm(dev, () => { render(); onChange?.(); }) }, "Edit identifiers")),
      h("h3", { class: "card-title" }, "Timeline (newest first)"),
      data.events.length
        ? h("ol", { class: "timeline" }, data.events.map((e) =>
          h("li", { class: "tl-item" },
            h("span", { class: `tl-dot ${e.kind}`, "aria-hidden": "true" }),
            h("div", null,
              h("div", { class: "tl-head" }, h("strong", null, KIND_LABEL[e.kind] || e.kind),
                e.condition && e.condition !== "OK" ? pill(e.condition) : null,
                e.kind === "ISSUED" && e.status === "ISSUED" ? pill("ISSUED") : null),
              h("div", { class: "tl-detail" }, e.detail),
              h("div", { class: "tl-meta" },
                [fmtTime(e.at), e.shift, e.doc_no, e.by && `by ${e.by}`].filter(Boolean).join(" \u00B7 "))))))
        : empty("No movements recorded for this device yet."));
  });
  render();
}

/** Infra receives a device back from a team lead (same as the app's "Return HHT from TL"). */
export function receiveFromTl(dev, done) {
  formModal({
    title: `Receive ${dev.device_no} from ${dev.pool_tl_name || "team lead"}`,
    intro: h("p", { class: "muted" }, "Records a TL return (POST /api/tl-returns). OK puts it back in the store as AVAILABLE."),
    fields: [
      { name: "condition", label: "Condition", type: "select", required: true, value: "OK",
        options: ["OK", "FAULTY", "REPAIR"].map((c) => ({ value: c, label: c })) },
    ],
    submitLabel: "Record return",
    onSubmit: async (v) => {
      const r = await api.post("/api/tl-returns", { device_no: dev.device_no, condition: v.condition });
      toast(`${r.device_no} received from ${r.tl_name} (${r.condition})${r.allocation_closed ? " - allocation closed" : ""}`);
      done?.();
    },
  });
}
