import { api } from "../api.js";
import { clear, empty, errorState, field, h, load, loading, pill, table, todayStr, SHIFTS } from "../ui.js";

export default async function overview(main) {
  const dateInput = h("input", { type: "date", value: todayStr(), max: todayStr() });
  const refreshBtn = h("button", { class: "btn btn-ghost", type: "button" }, "Refresh");
  const kpis = h("div", { class: "kpis", "aria-live": "polite" });
  const sections = h("div");
  const alertsBox = h("div");
  const returnsBox = h("div");

  main.append(
    h("div", { class: "toolbar" },
      field("Date", dateInput),
      refreshBtn,
      h("div", { class: "spacer" }),
      h("a", { class: "btn btn-primary", href: "#/allocations" }, "+ New allocation")),
    kpis,
    h("div", { class: "grid-2" },
      h("section", { class: "card", "aria-labelledby": "ov-sec" },
        h("div", { class: "card-head" },
          h("h2", { class: "card-title", id: "ov-sec" }, "Issued vs returned by section"),
          h("div", { class: "legend", "aria-hidden": "true" },
            h("span", null, h("i", { style: { background: "var(--series-issued)" } }), "Still issued"),
            h("span", null, h("i", { style: { background: "var(--series-returned)" } }), "Returned"))),
        sections),
      h("section", { class: "card", "aria-labelledby": "ov-al" },
        h("div", { class: "card-head" },
          h("h2", { class: "card-title", id: "ov-al" }, "Open alerts"),
          h("a", { href: "#/alerts", class: "btn btn-ghost btn-sm" }, "View all")),
        alertsBox)),
    h("section", { class: "card card-flush", "aria-labelledby": "ov-ret" },
      h("div", { class: "card-head" },
        h("h2", { class: "card-title", id: "ov-ret" }, "TL return overview")),
      returnsBox));

  const refresh = () => {
    const date = dateInput.value || todayStr();
    loadKpis(kpis, sections, date);
    load(returnsBox, () => api.get("/api/tl-returns/overview", { date }), renderReturns);
    load(alertsBox, () => Promise.all([api.get("/api/alerts/summary"), api.get("/api/alerts", { type: "CRITICAL" })]),
      renderAlerts);
  };
  dateInput.addEventListener("change", refresh);
  refreshBtn.addEventListener("click", refresh);
  refresh();
}

async function loadKpis(kpis, sections, date) {
  clear(kpis, Array.from({ length: 8 }, () => h("div", { class: "kpi" }, h("div", { class: "skeleton", style: { height: "26px", width: "60%" } }),
    h("div", { class: "skeleton", style: { marginTop: "8px", width: "80%" } }))));
  clear(sections, loading());
  let d;
  try {
    d = await api.get("/api/dashboard/infra", { date });
  } catch (e) {
    if (e.status === 401 || e.status === 422) return;
    clear(kpis);
    clear(sections, errorState(e, () => loadKpis(kpis, sections, date)));
    return;
  }
  const isToday = date === todayStr();
  const kpi = (val, lbl, cls, sub) =>
    h("div", { class: `kpi ${cls || ""}` }, h("div", { class: "kpi-val" }, val), h("div", { class: "kpi-lbl" }, lbl),
      sub && h("div", { class: "kpi-sub" }, sub));
  clear(kpis,
    kpi(d.total_devices, "Total HHTs", "", "fleet size"),
    kpi(d.available, "Available", "k-green", "in store, ready"),
    d.with_team_leads !== undefined && kpi(d.with_team_leads, "With team leads", "k-purple", "in TL pools now"),
    kpi(d.issued_today, "Still issued", "k-accent", isToday ? "with employees now" : `on ${date}`),
    kpi(d.returned_today, "Returned", "k-green", `return rate ${d.return_rate_pct}%`),
    kpi(d.missing_today, "Missing", d.missing_today ? "k-danger" : "", "not returned"),
    kpi(d.in_repair, "In repair", d.in_repair ? "k-warn" : ""),
    kpi(d.faulty, "Faulty", d.faulty ? "k-danger" : ""),
    h("div", { class: "kpi" },
      h("div", { class: "kpi-val k-purple", style: { color: "var(--purple)" } }, `${d.utilisation_pct}%`),
      h("div", { class: "kpi-lbl" }, "Utilisation"),
      h("div", { class: "meter", role: "meter", "aria-valuemin": "0", "aria-valuemax": "100",
        "aria-valuenow": String(d.utilisation_pct), "aria-label": "Utilisation" },
        h("span", { style: { width: `${Math.min(100, d.utilisation_pct)}%` } }))));
  clear(sections, renderBars(d.by_section || []));
}

function renderBars(rows) {
  const data = rows.map((r) => ({ name: r.name, issued: r.issued || 0, returned: r.returned || 0 }));
  if (!data.some((r) => r.issued || r.returned)) return empty("No employee transactions on this date.");
  const max = Math.max(1, ...data.flatMap((r) => [r.issued, r.returned]));
  const line = (v, cls, label) =>
    h("div", { class: "bar-line" },
      h("span", { class: `bar-fill ${cls} ${v ? "" : "zero"}`, style: { width: `${(v / max) * 85}%` } }),
      h("span", { class: "bar-val" }, `${v}`), h("span", { class: "sr-only" }, label));
  return h("div", null,
    h("div", { class: "bars", role: "list" }, data.map((r) =>
      h("div", { class: "bar-row", role: "listitem", title: `${r.name}: ${r.issued} still issued, ${r.returned} returned` },
        h("div", { class: "bar-name" }, r.name),
        h("div", { class: "bar-track" },
          line(r.issued, "s-issued", "still issued"),
          line(r.returned, "s-returned", "returned"))))),
    h("details", { style: { marginTop: "12px" } },
      h("summary", { class: "muted", style: { cursor: "pointer", fontSize: "12px" } }, "Show as table"),
      h("div", { class: "table-wrap short", style: { marginTop: "8px" } },
        table([{ label: "Section", key: "name" }, { label: "Still issued", key: "issued", class: "right" },
          { label: "Returned", key: "returned", class: "right" }], data))));
}

function renderAlerts([summary, critical]) {
  const tile = (v, lbl, cls) => h("div", { class: `kpi ${v ? cls : ""}` }, h("div", { class: "kpi-val" }, v), h("div", { class: "kpi-lbl" }, lbl));
  return h("div", null,
    h("div", { class: "summary-tiles" },
      tile(summary.critical, "Critical", "k-danger"), tile(summary.warning, "Warning", "k-warn"),
      tile(summary.info, "Info", "k-accent"), tile(summary.resolved, "Resolved", "k-green")),
    critical.length
      ? h("ul", { style: { listStyle: "none", marginTop: "12px" } }, critical.slice(0, 5).map((a) =>
        h("li", { style: { padding: "8px 0", borderBottom: "1px solid rgba(255,255,255,0.04)" } },
          h("div", { style: { display: "flex", gap: "8px", alignItems: "center" } }, pill("CRITICAL"), h("strong", null, a.title)),
          h("div", { class: "muted", style: { fontSize: "12px", marginTop: "2px" } }, a.message))))
      : h("p", { class: "muted", style: { marginTop: "12px" } }, "No open critical alerts."));
}

function renderReturns(rows) {
  if (!rows.length) return empty("No allocations on this date, so nothing to return.");
  const tot = rows.reduce((a, r) => ({ qty: a.qty + r.qty, returned: a.returned + r.returned }), { qty: 0, returned: 0 });
  return h("div", null,
    h("div", { class: "table-wrap short" }, table([
      { label: "Team lead", key: "tl_name" },
      { label: "Section", key: "section_name" },
      { label: "Shift", render: (r) => SHIFTS[r.shift] || r.shift },
      { label: "Allocated", key: "qty", class: "right mono" },
      { label: "Returned", key: "returned", class: "right mono" },
      { label: "Pending", render: (r) => String(r.pending), class: "right mono" },
      { label: "Status", render: (r) => pill(r.status) },
      { label: "Allocation", render: (r) => r.allocation_status ? pill(r.allocation_status) : null },
    ], rows, { caption: "Returns from team leads" })),
    h("div", { class: "table-foot" }, `${tot.returned} of ${tot.qty} allocated HHTs received back.`));
}
