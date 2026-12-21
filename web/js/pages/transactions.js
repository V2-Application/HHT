import { api } from "../api.js";
import { sectionOptions } from "../lookups.js";
import { clear, duration, errorState, field, fmtTime, h, loading, pill, select, table, todayStr, SHIFTS } from "../ui.js";
import { openHistory } from "./devices.js";

export default async function transactions(main) {
  const date = h("input", { type: "date", value: todayStr(), max: todayStr() });
  const sec = select([{ value: "", label: "All sections" }], "");
  const status = select([
    { value: "", label: "All statuses" }, { value: "ISSUED", label: "Issued (open)" },
    { value: "RETURNED", label: "Returned" }, { value: "MISSING", label: "Missing" }], "");
  const shift = select([{ value: "", label: "All shifts" }, ...Object.entries(SHIFTS).map(([v, l]) => ({ value: v, label: l }))], "");
  const count = h("span", { class: "muted", "aria-live": "polite" });
  const body = h("div", { class: "table-wrap" });

  main.append(
    h("div", { class: "toolbar" },
      field("Date", date), field("Section", sec), field("Status", status), field("Shift", shift),
      h("button", { class: "btn btn-ghost", type: "button", onclick: () => refresh() }, "Refresh")),
    h("section", { class: "card card-flush" },
      h("div", { class: "card-head" }, h("h2", { class: "card-title" }, "Employee issue / return transactions"), count),
      body));

  sectionOptions().then((opts) => opts.slice(1).forEach((o) => sec.append(h("option", { value: o.value }, o.label)))).catch(() => {});

  async function refresh() {
    clear(body, loading());
    try {
      let rows = await api.get("/api/transactions", { date: date.value || todayStr(), section_id: sec.value, status: status.value });
      if (shift.value) rows = rows.filter((r) => r.shift === shift.value);   // API has no shift filter
      const open = rows.filter((r) => r.status === "ISSUED").length;
      count.textContent = `${rows.length} transactions \u00B7 ${open} open`;
      clear(body, table([
        { label: "Doc no", render: (r) => h("span", { class: "mono", style: { fontSize: "11px" } }, r.doc_no) },
        { label: "Device", render: (r) => h("button", { class: "btn-link mono", type: "button",
          onclick: () => openHistory(r.device_id, refresh) }, r.device_no) },
        { label: "Employee", render: (r) => `${r.emp_name} (${r.emp_code})` },
        { label: "Section", key: "section_name" },
        { label: "Shift", key: "shift", class: "mono" },
        { label: "Issued", render: (r) => fmtTime(r.issue_time, { date: false }), class: "mono" },
        { label: "Returned", render: (r) => r.return_time ? fmtTime(r.return_time, { date: false }) : null, class: "mono" },
        { label: "Duration", render: (r) => duration(r.issue_time, r.return_time), class: "mono muted" },
        { label: "Status", render: (r) => pill(r.status) },
        { label: "Condition", render: (r) => r.condition ? pill(r.condition) : null },
        { label: "Remarks", render: (r) => r.remarks ? h("span", { class: "muted", title: r.remarks }, r.remarks.slice(0, 40)) : null },
      ], rows, { emptyMsg: "No transactions match these filters.", caption: "Transactions" }));
    } catch (e) {
      if (e.status !== 401) clear(body, errorState(e, refresh));
    }
  }

  for (const el of [date, sec, status, shift]) el.addEventListener("change", refresh);
  refresh();
}
