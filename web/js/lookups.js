// Cached master data used by filters and forms. Call invalidate() after master-data edits.
import { api } from "./api.js";

let cache = {};

function cached(key, fn) {
  if (!cache[key]) cache[key] = fn().catch((e) => { delete cache[key]; throw e; });
  return cache[key];
}

export const lookups = {
  sections: () => cached("sections", () => api.get("/api/admin/sections")),
  teamLeads: () => cached("tls", () => api.get("/api/admin/users", { role: "TEAM_LEAD" })),
  invalidate() { cache = {}; },
};

export async function sectionOptions(allLabel = "All sections") {
  const secs = await lookups.sections();
  return [{ value: "", label: allLabel }, ...secs.map((s) => ({ value: s.id, label: s.name }))];
}
