/* Audit tab.

Part of the Admin page: admin/templates/dashboard.html loads admin/js/ files in order (core.js first, main.js
   last). They are plain scripts sharing one top-level scope, so a name declared in one file is used by the others. */
// ═══════════════════════════════════════════════════════════════════
// Audit tab
// ═══════════════════════════════════════════════════════════════════
async function loadAuditTab() {
  const rows = await api("/api/admin/audit");
  document.querySelector("#audit-table tbody").innerHTML = rows.length ? rows.map(r => `
      <tr>
        <td class="mono">${esc(fmtTimestamp(r.created_at))}</td>
        <td>${esc(r.actor || "—")}</td>
        <td>${badge(r.action)}</td>
        <td>${esc(r.target || "")}</td>
        <td>${esc(r.detail || "")}</td>
      </tr>`).join("") : emptyRow(5, "Nothing logged yet.");
}
