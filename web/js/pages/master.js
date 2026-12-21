import { api } from "../api.js";
import { lookups } from "../lookups.js";
import { clear, confirmModal, debounce, errorState, field, fmtTime, formModal, h, loading, pill, select, table, toast } from "../ui.js";
import { deviceForm, openHistory, statusForm } from "./devices.js";

const TABS = [
  { id: "employees", label: "Employees" },
  { id: "sections", label: "Sections" },
  { id: "users", label: "Team leads & users" },
  { id: "devices", label: "Devices" },
];

export default async function master(main, { params }) {
  let current = TABS.some((t) => t.id === params.tab) ? params.tab : "employees";
  const tabBar = h("div", { class: "tabs", role: "tablist", "aria-label": "Master data" });
  const panel = h("div", { role: "tabpanel", style: { display: "flex", flexDirection: "column", gap: "14px", paddingTop: "14px" } });
  main.append(h("div", null, tabBar, panel));

  const showTab = (id) => {
    current = id;
    history.replaceState(null, "", `#/master?tab=${id}`);
    clear(tabBar, TABS.map((t) => h("button", {
      class: "tab", role: "tab", type: "button", "aria-selected": String(t.id === id), id: `tab-${t.id}`,
      tabindex: t.id === id ? "0" : "-1", onclick: () => showTab(t.id),
      onkeydown: (e) => {
        const i = TABS.findIndex((x) => x.id === id);
        if (e.key === "ArrowRight") { showTab(TABS[(i + 1) % TABS.length].id); tabBar.querySelector("[aria-selected=true]").focus(); }
        if (e.key === "ArrowLeft") { showTab(TABS[(i + TABS.length - 1) % TABS.length].id); tabBar.querySelector("[aria-selected=true]").focus(); }
      },
    }, t.label)));
    panel.setAttribute("aria-labelledby", `tab-${id}`);
    clear(panel);
    ({ employees, sections, users, devices })[id](panel);
  };
  showTab(current);
}

// Generic list shell: toolbar (search + include inactive + add) + table.
function listShell(panel, { addLabel, onAdd, extraFilters = [], searchable = true }) {
  const search = h("input", { type: "search", placeholder: "Search..." });
  const inactive = h("input", { type: "checkbox" });
  const body = h("div", { class: "table-wrap" });
  const count = h("span", { class: "muted", "aria-live": "polite" });
  panel.append(
    h("div", { class: "toolbar" },
      searchable && field("Search", search, "grow"),
      ...extraFilters,
      h("label", { class: "check", style: { minHeight: "36px" } }, inactive, "Show deactivated"),
      h("div", { class: "spacer" }),
      onAdd && h("button", { class: "btn btn-primary", type: "button", onclick: onAdd }, addLabel)),
    h("section", { class: "card card-flush" }, h("div", { class: "card-head" }, h("span"), count), body));
  return { search, inactive, body, count };
}

async function run(body, count, fn, render) {
  clear(body, loading());
  try {
    const rows = await fn();
    count.textContent = `${rows.length} records`;
    clear(body, render(rows));
  } catch (e) {
    if (e.status !== 401) clear(body, errorState(e, () => run(body, count, fn, render)));
  }
}

const activePill = (r) => pill(r.active ? "Active" : "Inactive");

async function confirmDeactivate(what, url, done) {
  if (!(await confirmModal(`Deactivate ${what}?`,
    `${what} will be hidden from the app and dashboard lists. History is kept and you can reactivate later.`, "Deactivate"))) return;
  try {
    await api.del(url);
    toast(`${what} deactivated`);
    lookups.invalidate();
    done();
  } catch (e) { toast(e.message, "error"); }
}

async function reactivate(url, what, done) {
  try {
    await api.put(url, { active: 1 });
    toast(`${what} reactivated`);
    lookups.invalidate();
    done();
  } catch (e) { toast(e.message, "error"); }
}

async function sectionOpts(blank) {
  const s = await lookups.sections();
  return [{ value: "", label: blank }, ...s.map((x) => ({ value: x.id, label: x.name }))];
}

// ── Employees ──────────────────────────────────────────────────────────────
async function employees(panel) {
  const secFilter = select([{ value: "", label: "All sections" }], "");
  const ui = listShell(panel, { addLabel: "+ Add employee", onAdd: () => form(null), extraFilters: [field("Section", secFilter)] });
  sectionOpts("All sections").then((o) => o.slice(1).forEach((x) => secFilter.append(h("option", { value: x.value }, x.label)))).catch(() => {});

  const refresh = () => run(ui.body, ui.count,
    () => api.get("/api/admin/employees", { q: ui.search.value.trim(), section_id: secFilter.value, include_inactive: ui.inactive.checked ? 1 : "" }),
    (rows) => table([
      { label: "Emp code", key: "emp_code", class: "mono" },
      { label: "Name", key: "name" },
      { label: "Section", key: "section_name" },
      { label: "Holding HHT", render: (r) => r.holding_device ? h("span", { class: "mono" }, r.holding_device) : null },
      { label: "Status", render: activePill },
      { label: "", class: "actions", render: (r) => h("span", null,
        h("button", { class: "btn btn-ghost btn-sm", type: "button", onclick: () => form(r) }, "Edit"),
        r.active
          ? h("button", { class: "btn btn-danger btn-sm", type: "button",
            onclick: () => confirmDeactivate(`Employee ${r.name}`, `/api/admin/employees/${encodeURIComponent(r.id)}`, refresh) }, "Deactivate")
          : h("button", { class: "btn btn-accent btn-sm", type: "button",
            onclick: () => reactivate(`/api/admin/employees/${encodeURIComponent(r.id)}`, `Employee ${r.name}`, refresh) }, "Reactivate")) },
    ], rows, { rowClass: (r) => (r.active ? "" : "inactive"), emptyMsg: "No employees found.", caption: "Employees" }));

  async function form(emp) {
    let options;
    try { options = await sectionOpts("Select section"); } catch (e) { toast(e.message, "error"); return; }
    formModal({
      title: emp ? `Edit ${emp.name}` : "Add employee",
      fields: [
        { name: "emp_code", label: "Employee code", required: true, value: emp?.emp_code, placeholder: "EMP1080" },
        { name: "name", label: "Full name", required: true, value: emp?.name },
        { name: "section_id", label: "Section", type: "select", required: true, value: emp?.section_id, options, span2: true },
      ],
      onSubmit: async (v) => {
        if (emp) await api.put(`/api/admin/employees/${encodeURIComponent(emp.id)}`, v);
        else await api.post("/api/admin/employees", v);
        toast(emp ? "Employee updated" : `Employee ${v.name} added`);
        refresh();
      },
    });
  }

  ui.search.addEventListener("input", debounce(refresh));
  ui.inactive.addEventListener("change", refresh);
  secFilter.addEventListener("change", refresh);
  refresh();
}

// ── Sections ───────────────────────────────────────────────────────────────
async function sections(panel) {
  const ui = listShell(panel, { addLabel: "+ Add section", onAdd: () => form(null), searchable: false });
  const refresh = () => run(ui.body, ui.count,
    () => api.get("/api/admin/sections", { include_inactive: ui.inactive.checked ? 1 : "" }),
    (rows) => table([
      { label: "ID", key: "id", class: "mono muted" },
      { label: "Name", key: "name" },
      { label: "Floor", key: "floor" },
      { label: "Team lead", render: (r) => r.tl_name ? `${r.tl_name} (${r.tl_username})` : null },
      { label: "Employees", key: "employee_count", class: "right mono" },
      { label: "HHTs in section", key: "device_count", class: "right mono" },
      { label: "Status", render: activePill },
      { label: "", class: "actions", render: (r) => h("span", null,
        h("button", { class: "btn btn-ghost btn-sm", type: "button", onclick: () => form(r) }, "Edit"),
        r.active
          ? h("button", { class: "btn btn-danger btn-sm", type: "button",
            onclick: () => confirmDeactivate(`Section ${r.name}`, `/api/admin/sections/${encodeURIComponent(r.id)}`, refresh) }, "Deactivate")
          : h("button", { class: "btn btn-accent btn-sm", type: "button",
            onclick: () => reactivate(`/api/admin/sections/${encodeURIComponent(r.id)}`, `Section ${r.name}`, refresh) }, "Reactivate")) },
    ], rows, { rowClass: (r) => (r.active ? "" : "inactive"), emptyMsg: "No sections.", caption: "Sections" }));

  async function form(sec) {
    let tls;
    try { tls = await lookups.teamLeads(); } catch (e) { toast(e.message, "error"); return; }
    formModal({
      title: sec ? `Edit ${sec.name}` : "Add section",
      fields: [
        { name: "name", label: "Section name", required: true, value: sec?.name },
        { name: "floor", label: "Floor / area", value: sec?.floor, placeholder: "Ground Floor" },
        { name: "team_lead_id", label: "Team lead", type: "select", value: sec?.team_lead_id, span2: true,
          options: [{ value: "", label: "None" }, ...tls.map((t) => ({ value: t.id, label: `${t.name} (${t.username})` }))] },
      ],
      onSubmit: async (v) => {
        if (sec) await api.put(`/api/admin/sections/${encodeURIComponent(sec.id)}`, v);
        else await api.post("/api/admin/sections", v);
        toast(sec ? "Section updated" : `Section ${v.name} added`);
        lookups.invalidate();
        refresh();
      },
    });
  }
  ui.inactive.addEventListener("change", refresh);
  refresh();
}

// ── Users / team leads ─────────────────────────────────────────────────────
async function users(panel) {
  const roleFilter = select([{ value: "TEAM_LEAD", label: "Team leads" }, { value: "INFRA_MANAGER", label: "Infra managers" },
    { value: "", label: "All roles" }], "TEAM_LEAD");
  const ui = listShell(panel, { addLabel: "+ Add team lead", onAdd: () => form(null), searchable: false,
    extraFilters: [field("Role", roleFilter)] });
  const refresh = () => run(ui.body, ui.count,
    () => api.get("/api/admin/users", { role: roleFilter.value, include_inactive: ui.inactive.checked ? 1 : "" }),
    (rows) => table([
      { label: "Username", key: "username", class: "mono" },
      { label: "Name", key: "name" },
      { label: "Role", render: (r) => pill(r.role) },
      { label: "Home section", key: "section_name" },
      { label: "Leads", key: "leads_sections" },
      { label: "Created", render: (r) => fmtTime(r.created_at), class: "muted nowrap" },
      { label: "Status", render: activePill },
      { label: "", class: "actions", render: (r) => h("span", null,
        h("button", { class: "btn btn-ghost btn-sm", type: "button", onclick: () => form(r) }, "Edit"),
        h("button", { class: "btn btn-ghost btn-sm", type: "button", onclick: () => resetPw(r) }, "Reset password"),
        r.active
          ? h("button", { class: "btn btn-danger btn-sm", type: "button",
            onclick: () => confirmDeactivate(`User ${r.username}`, `/api/admin/users/${encodeURIComponent(r.id)}`, refresh) }, "Deactivate")
          : h("button", { class: "btn btn-accent btn-sm", type: "button",
            onclick: () => reactivate(`/api/admin/users/${encodeURIComponent(r.id)}`, `User ${r.username}`, refresh) }, "Reactivate")) },
    ], rows, { rowClass: (r) => (r.active ? "" : "inactive"), emptyMsg: "No users found.", caption: "Users" }));

  async function form(u) {
    let options;
    try { options = await sectionOpts("No section"); } catch (e) { toast(e.message, "error"); return; }
    formModal({
      title: u ? `Edit ${u.username}` : "Add team lead",
      fields: [
        ...(u ? [] : [
          { name: "username", label: "Username", required: true, placeholder: "TL_SECTION_002" },
          { name: "password", label: "Initial password", type: "password", required: true, minlength: 6,
            hint: "At least 6 characters. Share it securely.", autocomplete: "new-password" }]),
        { name: "name", label: "Full name", required: true, value: u?.name, span2: !!u },
        { name: "section_id", label: "Home section", type: "select", value: u?.section_id, options },
        ...((!u || u.role === "TEAM_LEAD") ? [{ name: "set_section_lead", label: "Make this user the section's team lead", type: "checkbox",
          value: !u, span2: true }] : []),
      ],
      onSubmit: async (v) => {
        if (u) await api.put(`/api/admin/users/${encodeURIComponent(u.id)}`, v);
        else await api.post("/api/admin/users", { ...v, role: "TEAM_LEAD" });
        toast(u ? "User updated" : `Team lead ${v.username} created`);
        lookups.invalidate();
        refresh();
      },
    });
  }

  function resetPw(u) {
    formModal({
      title: `Reset password - ${u.username}`,
      fields: [
        { name: "password", label: "New password", type: "password", required: true, minlength: 6, autocomplete: "new-password" },
        { name: "confirm", label: "Confirm password", type: "password", required: true, autocomplete: "new-password" },
      ],
      submitLabel: "Reset password",
      onSubmit: async (v) => {
        if (v.password.length < 6) throw new Error("Password must be at least 6 characters.");
        if (v.password !== v.confirm) throw new Error("Passwords do not match.");
        await api.post(`/api/admin/users/${encodeURIComponent(u.id)}/reset-password`, { password: v.password });
        toast(`Password reset for ${u.username}`);
      },
    });
  }

  roleFilter.addEventListener("change", refresh);
  ui.inactive.addEventListener("change", refresh);
  refresh();
}

// ── Devices ────────────────────────────────────────────────────────────────
async function devices(panel) {
  const body = h("div", { class: "table-wrap" });
  const count = h("span", { class: "muted", "aria-live": "polite" });
  const search = h("input", { type: "search", placeholder: "Device no or barcode" });
  panel.append(
    h("div", { class: "toolbar" }, field("Search", search, "grow"), h("div", { class: "spacer" }),
      h("button", { class: "btn btn-primary", type: "button", onclick: () => deviceForm(null, refresh) }, "+ Register device")),
    h("p", { class: "muted", style: { fontSize: "12px" } },
      "Devices have no deactivate flag in the database: retire a device by marking it LOST or FAULTY. ",
      "Only a device with no history (e.g. a mistyped registration) can be deleted."),
    h("section", { class: "card card-flush" }, h("div", { class: "card-head" }, h("span"), count), body));

  const refresh = () => run(body, count,
    async () => (await api.get("/api/admin/devices", { q: search.value.trim() })).items,
    (rows) => table([
      { label: "ID", key: "id", class: "mono muted" },
      { label: "Device", key: "device_no", class: "mono" },
      { label: "Barcode", key: "barcode", class: "mono" },
      { label: "Status", render: (r) => pill(r.status) },
      { label: "Registered", render: (r) => fmtTime(r.created_at), class: "muted nowrap" },
      { label: "", class: "actions", render: (r) => h("span", null,
        h("button", { class: "btn btn-ghost btn-sm", type: "button", onclick: () => deviceForm(r, refresh) }, "Edit"),
        h("button", { class: "btn btn-ghost btn-sm", type: "button", onclick: () => statusForm(r, refresh) }, "Status"),
        h("button", { class: "btn btn-ghost btn-sm", type: "button", onclick: () => openHistory(r.id, refresh) }, "History"),
        h("button", { class: "btn btn-danger btn-sm", type: "button", onclick: () => remove(r) }, "Delete")) },
    ], rows, { emptyMsg: "No devices found.", caption: "Devices" }));

  async function remove(r) {
    if (!(await confirmModal(`Delete ${r.device_no}?`, "Only allowed if the device has never been allocated, issued or returned.", "Delete"))) return;
    try {
      await api.del(`/api/admin/devices/${encodeURIComponent(r.id)}`);
      toast(`${r.device_no} deleted`);
      refresh();
    } catch (e) { toast(e.message, "error"); }
  }

  search.addEventListener("input", debounce(refresh));
  refresh();
}
