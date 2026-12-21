import { api } from "../api.js";
import { clear, errorState, field, h, loading, toast, todayStr } from "../ui.js";

export default async function reports(main) {
  const from = h("input", { type: "date", value: todayStr(), max: todayStr() });
  const to = h("input", { type: "date", value: todayStr(), max: todayStr() });
  const dl = h("button", { class: "btn btn-primary", type: "button" }, "Download Excel (.xlsx)");
  const preview = h("div");
  const preset = (label, days) => h("button", { class: "btn btn-ghost btn-sm", type: "button",
    onclick: () => { from.value = todayStr(-days); to.value = todayStr(); refresh(); } }, label);

  main.append(
    h("section", { class: "card" },
      h("div", { class: "card-head" }, h("h2", { class: "card-title" }, "Daily report export")),
      h("p", { class: "muted", style: { marginBottom: "12px" } },
        "One workbook with a Summary sheet plus Allocations, Transactions, TL Returns and Alerts for the chosen dates (max 366 days)."),
      h("div", { class: "toolbar" },
        field("From", from), field("To", to),
        h("div", { style: { display: "flex", gap: "6px" } }, preset("Today", 0), preset("Last 7 days", 6), preset("Last 30 days", 29)),
        h("div", { class: "spacer" }), dl)),
    h("section", { class: "card" },
      h("div", { class: "card-head" }, h("h2", { class: "card-title" }, "Preview")),
      preview));

  const valid = () => {
    if (!from.value || !to.value) return "Choose both dates.";
    if (to.value < from.value) return "'To' must be on or after 'From'.";
    return null;
  };

  async function refresh() {
    const problem = valid();
    if (problem) { clear(preview, h("div", { class: "form-error", role: "alert" }, problem)); return; }
    clear(preview, loading());
    try {
      const s = await api.get("/api/admin/reports/summary", { from: from.value, to: to.value });
      const kpi = (v, l, cls = "") => h("div", { class: `kpi ${cls}` }, h("div", { class: "kpi-val" }, v), h("div", { class: "kpi-lbl" }, l));
      clear(preview,
        h("div", { class: "kpis" },
          kpi(s.allocations, "Allocations"), kpi(s.devices_allocated, "HHTs allocated", "k-purple"),
          kpi(s.transactions, "Employee issues", "k-accent"), kpi(s.returned, "Returned", "k-green"),
          kpi(s.still_issued, "Still issued"), kpi(s.missing, "Missing", s.missing ? "k-danger" : ""),
          kpi(s.tl_returns, "TL returns"), kpi(s.alerts, "Alerts raised", s.alerts_open ? "k-warn" : "")),
        h("p", { class: "muted", style: { marginTop: "12px", fontSize: "12px" } },
          `Fleet now: ${Object.entries(s.fleet).map(([k, v]) => `${k} ${v}`).join(" \u00B7 ")}`));
    } catch (e) {
      if (e.status !== 401) clear(preview, errorState(e, refresh));
    }
  }

  dl.addEventListener("click", async () => {
    const problem = valid();
    if (problem) { toast(problem, "error"); return; }
    dl.disabled = true;
    const label = dl.textContent;
    dl.textContent = "Preparing...";
    try {
      const name = await api.download("/api/admin/reports/daily.xlsx", { from: from.value, to: to.value },
        `HHT_Report_${from.value}.xlsx`);
      toast(`Downloaded ${name}`);
    } catch (e) {
      toast(e.message, "error");
    } finally {
      dl.disabled = false;
      dl.textContent = label;
    }
  });

  from.addEventListener("change", refresh);
  to.addEventListener("change", refresh);
  refresh();
}
