import { api } from "../api.js";
import { lookups } from "../lookups.js";
import { clear, drawer, errorState, field, fmtTime, formModal, h, load, loading, pill, table, toast, todayStr, SHIFTS } from "../ui.js";
import { LOCATION_LABEL, openHistory } from "./devices.js";

export default async function allocations(main) {
  const date = h("input", { type: "date", value: todayStr(), max: todayStr() });
  const count = h("span", { class: "muted", "aria-live": "polite" });
  const body = h("div", { class: "table-wrap" });

  main.append(
    h("div", { class: "toolbar" },
      field("Date", date),
      h("button", { class: "btn btn-ghost", type: "button", onclick: () => refresh() }, "Refresh"),
      h("div", { class: "spacer" }),
      h("button", { class: "btn btn-primary", type: "button", onclick: () => newAllocation(() => { date.value = todayStr(); refresh(); }) },
        "+ Allocate HHTs to TL")),
    h("section", { class: "card card-flush" },
      h("div", { class: "card-head" }, h("h2", { class: "card-title" }, "Allocations (Infra \u2192 Team Lead)"), count),
      body));

  async function refresh() {
    clear(body, loading());
    try {
      const rows = await api.get("/api/allocations", { date: date.value || todayStr() });
      const qty = rows.reduce((a, r) => a + (r.qty || 0), 0);
      count.textContent = `${rows.length} allocations \u00B7 ${qty} HHTs`;
      clear(body, table([
        { label: "Doc no", render: (r) => h("span", { class: "mono", style: { fontSize: "11px" } }, r.doc_no) },
        { label: "Time", render: (r) => fmtTime(r.allocated_at, { date: false }), class: "mono" },
        { label: "Shift", render: (r) => SHIFTS[r.shift] || r.shift },
        { label: "Section", key: "section_name" },
        { label: "Team lead", key: "tl_name" },
        { label: "Qty", key: "qty", class: "right mono" },
        { label: "Back", render: (r) => r.returned_count === undefined ? null : `${r.returned_count}/${r.qty}`, class: "right mono" },
        { label: "Status", render: (r) => pill(r.status) },
        { label: "", class: "actions", render: (r) => h("button", { class: "btn btn-ghost btn-sm", type: "button",
          onclick: () => showDevices(r) }, "Devices") },
      ], rows, { onRow: showDevices, emptyMsg: "No allocations on this date.", caption: "Allocations" }));
    } catch (e) {
      if (e.status !== 401) clear(body, errorState(e, refresh));
    }
  }

  date.addEventListener("change", refresh);
  refresh();
}

function showDevices(alloc) {
  const d = drawer(`Allocation ${alloc.doc_no}`, loading());
  load(d.body, () => api.get(`/api/allocations/${encodeURIComponent(alloc.id)}/devices`), (devs) => h("div", null,
    h("dl", { class: "kv", style: { marginBottom: "14px" } },
      h("dt", null, "Team lead"), h("dd", null, alloc.tl_name),
      h("dt", null, "Section"), h("dd", null, alloc.section_name),
      h("dt", null, "Shift"), h("dd", null, SHIFTS[alloc.shift] || alloc.shift),
      h("dt", null, "Allocated"), h("dd", null, fmtTime(alloc.allocated_at)),
      h("dt", null, "Quantity"), h("dd", null, String(alloc.qty))),
    table([
      { label: "Device", render: (r) => h("button", { class: "btn-link mono", type: "button", onclick: () => openHistory(r.id) }, r.device_no) },
      { label: "Barcode", key: "barcode", class: "mono muted" },
      { label: "Current status", render: (r) => pill(r.status) },
      { label: "Where", render: (r) => r.location ? pill(LOCATION_LABEL[r.location] || r.location,
        { STORE: "p-grey", TL_POOL: "p-purple", WITH_EMPLOYEE: "p-blue" }[r.location]) : null },
      { label: "Back to store", render: (r) => r.returned_at ? fmtTime(r.returned_at) : null, class: "mono nowrap" },
    ], devs, { emptyMsg: "No devices linked to this allocation." })));
}

async function newAllocation(done) {
  let sections, tls, available;
  try {
    [sections, tls, available] = await Promise.all([
      lookups.sections(), lookups.teamLeads(), api.get("/api/devices", { status: "AVAILABLE", location: "STORE" })]);
  } catch (e) {
    toast(e.message, "error");
    return;
  }
  if (!available.length) {
    toast("No AVAILABLE devices to allocate.", "error");
    return;
  }

  const counter = h("span", { class: "muted" }, "0 selected");
  const filter = h("input", { type: "search", placeholder: "Filter devices...", "aria-label": "Filter available devices" });
  const qtyInput = h("input", { type: "number", min: "1", max: String(available.length), value: "", "aria-label": "Quick pick quantity",
    placeholder: "Qty", style: { width: "90px" } });
  const picker = h("div", { class: "picker", role: "group", "aria-label": "Available devices" },
    available.map((d) => h("label", { class: "pick", dataset: { no: d.device_no.toLowerCase() } },
      h("input", { type: "checkbox", value: d.id }), d.device_no)));
  const boxes = () => [...picker.querySelectorAll("input")];
  const selected = () => boxes().filter((b) => b.checked).map((b) => b.value);
  const update = () => { counter.textContent = `${selected().length} selected`; };
  picker.addEventListener("change", update);
  filter.addEventListener("input", () => {
    const q = filter.value.trim().toLowerCase();
    for (const l of picker.children) l.hidden = q && !l.dataset.no.includes(q);
  });
  const quickPick = () => {
    const n = Math.max(0, Math.min(parseInt(qtyInput.value, 10) || 0, available.length));
    boxes().forEach((b, i) => { b.checked = i < n; });
    update();
  };
  const pickerWrap = h("div", { style: { display: "flex", flexDirection: "column", gap: "8px" } },
    h("div", { class: "toolbar", style: { alignItems: "center" } }, filter, qtyInput,
      h("button", { class: "btn btn-ghost btn-sm", type: "button", onclick: quickPick }, "Pick first N"),
      h("button", { class: "btn btn-ghost btn-sm", type: "button", onclick: () => { boxes().forEach((b) => (b.checked = false)); update(); } }, "Clear"),
      h("span", { class: "spacer" }), counter),
    picker);

  const tlOptions = (secId) => {
    const list = tls.filter((t) => !secId || t.section_id === secId || !t.section_id);
    const pool = list.length ? list : tls;
    return [{ value: "", label: "Select team lead" }, ...pool.map((t) => ({ value: t.id, label: `${t.name} (${t.username})` }))];
  };

  const m = formModal({
    title: "Allocate HHTs to section team lead",
    wide: true,
    intro: h("p", { class: "muted" }, `${available.length} devices are in the store and AVAILABLE. ` +
      "The allocation is dated to the current business day for the chosen shift."),
    fields: [
      { name: "section_id", label: "Section", type: "select", required: true,
        options: [{ value: "", label: "Select section" }, ...sections.map((s) => ({ value: s.id, label: s.name }))] },
      { name: "team_lead_id", label: "Team lead", type: "select", required: true, options: tlOptions("") },
      { name: "shift", label: "Shift", type: "select", required: true, value: defaultShift(),
        options: Object.entries(SHIFTS).map(([v, l]) => ({ value: v, label: `${v} - ${l}` })) },
      { name: "device_ids", label: "Devices", type: "custom", element: pickerWrap, span2: true, getValue: selected,
        hint: "Quantity is the number of devices you tick." },
    ],
    submitLabel: "Confirm allocation",
    onSubmit: async (v) => {
      if (!v.device_ids.length) throw new Error("Select at least one device.");
      const r = await api.post("/api/allocations", {
        section_id: v.section_id, team_lead_id: v.team_lead_id, shift: v.shift,
        qty: v.device_ids.length, device_ids: v.device_ids,
      });
      toast(`Allocated ${r.qty} HHTs to ${r.tl_name} (${r.section}) - ${r.doc_no}`);
      done?.();
    },
  });

  // Section change -> narrow the TL list and preselect the section's lead.
  const secSel = m.inputs.section_id;
  const tlSel = m.inputs.team_lead_id;
  secSel.addEventListener("change", () => {
    const opts = tlOptions(secSel.value);
    tlSel.replaceChildren(...opts.map((o) => h("option", { value: o.value }, o.label)));
    const sec = sections.find((s) => s.id === secSel.value);
    if (sec?.team_lead_id && opts.some((o) => o.value === sec.team_lead_id)) tlSel.value = sec.team_lead_id;
  });
}

function defaultShift() {
  const hr = new Date().getHours();
  return hr >= 6 && hr < 14 ? "MO" : hr >= 14 && hr < 22 ? "AF" : "NT";
}

