import { api } from "../api.js";
import { lookups } from "../lookups.js";
import { clear, confirmModal, empty, errorState, field, fmtTime, h, loading, pill, select, toast } from "../ui.js";

export default async function alerts(main, { refreshAlertBadge }) {
  const type = select([{ value: "", label: "All types" }, { value: "CRITICAL", label: "Critical" },
    { value: "WARNING", label: "Warning" }, { value: "INFO", label: "Info" }], "");
  const resolved = select([{ value: "0", label: "Open" }, { value: "1", label: "Resolved" }], "0");
  const genBtn = h("button", { class: "btn btn-accent", type: "button" }, "Generate overdue alerts now");
  const tiles = h("div", { class: "summary-tiles" });
  const list = h("div");
  const count = h("span", { class: "muted", "aria-live": "polite" });
  let sectionNames = {};

  main.append(
    h("div", { class: "toolbar" },
      field("Type", type), field("Show", resolved),
      h("button", { class: "btn btn-ghost", type: "button", onclick: () => refresh() }, "Refresh"),
      h("div", { class: "spacer" }), genBtn),
    tiles,
    h("section", { class: "card card-flush" },
      h("div", { class: "card-head" }, h("h2", { class: "card-title" }, "Alerts"), count),
      h("div", { class: "table-wrap" }, list)));

  lookups.sections().then((s) => { sectionNames = Object.fromEntries(s.map((x) => [x.id, x.name])); }).catch(() => {});

  async function refresh() {
    clear(list, loading());
    try {
      const [summary, rows] = await Promise.all([
        api.get("/api/alerts/summary"),
        api.get("/api/alerts", { type: type.value, resolved: resolved.value })]);
      const tile = (v, lbl, cls) => h("div", { class: `kpi ${v ? cls : ""}` }, h("div", { class: "kpi-val" }, v), h("div", { class: "kpi-lbl" }, lbl));
      clear(tiles, tile(summary.critical, "Critical open", "k-danger"), tile(summary.warning, "Warning open", "k-warn"),
        tile(summary.info, "Info open", "k-accent"), tile(summary.resolved, "Resolved", "k-green"));
      count.textContent = `${rows.length} ${resolved.value === "1" ? "resolved" : "open"}`;
      if (!rows.length) {
        clear(list, empty(resolved.value === "1" ? "No resolved alerts." : "No open alerts. All clear.", "\u2713"));
        return;
      }
      clear(list, h("ul", { style: { listStyle: "none" } }, rows.map((a) =>
        h("li", { class: "alert-item" },
          pill(a.type),
          h("div", null,
            h("div", { class: "alert-title" }, a.title),
            h("div", { class: "alert-msg" }, a.message),
            h("div", { class: "alert-meta" }, [
              `Raised ${fmtTime(a.created_at)}`,
              a.section_id && (sectionNames[a.section_id] || a.section_id),
              a.resolved ? `Resolved ${fmtTime(a.resolved_at)}` : null].filter(Boolean).join(" \u00B7 "))),
          a.resolved ? h("span") : h("button", { class: "btn btn-ghost btn-sm", type: "button",
            onclick: (ev) => resolve(a, ev.currentTarget) }, "Resolve")))));
    } catch (e) {
      if (e.status !== 401) clear(list, errorState(e, refresh));
    }
  }

  async function resolve(a, btn) {
    btn.disabled = true;
    try {
      await api.patch(`/api/alerts/${encodeURIComponent(a.id)}/resolve`);
      toast(`Resolved: ${a.title}`);
      refreshAlertBadge();
      refresh();
    } catch (e) {
      btn.disabled = false;
      toast(e.message, "error");
    }
  }

  genBtn.addEventListener("click", async () => {
    const ok = await confirmModal("Generate overdue alerts",
      "This raises a CRITICAL alert for every HHT issued today that has not been returned, and marks those transactions MISSING. " +
      "It normally runs automatically at 20:00. Continue?", "Generate alerts");
    if (!ok) return;
    genBtn.disabled = true;
    try {
      const r = await api.post("/api/alerts/generate");
      toast(`${r.alerts_created} alert(s) generated`);
      refreshAlertBadge();
      refresh();
    } catch (e) {
      toast(e.message, "error");
    } finally {
      genBtn.disabled = false;
    }
  });

  for (const el of [type, resolved]) el.addEventListener("change", refresh);
  refresh();
}
