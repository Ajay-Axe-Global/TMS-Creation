/* Start-up: checks the admin, fills the header, opens the Dashboard. Loaded last.

Part of the Admin page: admin/templates/dashboard.html loads admin/js/ files in order (core.js first, main.js
   last). They are plain scripts sharing one top-level scope, so a name declared in one file is used by the others. */
// Tab name -> its loader (the tab buttons in core.js call it). Declared here, after every tab file, because those
// functions only exist once their files have loaded.
const loaders = { dashboard: loadDashboardTab, users: loadUsersTab, clients: loadClientsTab, addresses: loadAddressesTab, videos: loadVideosTab, audit: loadAuditTab };

// ═══════════════════════════════════════════════════════════════════
// Init — the full-page loader covers the first fetch; `finally` guarantees
// it is dismissed even if a request fails.
// ═══════════════════════════════════════════════════════════════════
(async function init() {
  try {
    const me = await api("/api/auth/me");
    if (me.role !== "admin") { location.href = "/dashboard"; return; }
    const who = me.name || me.username || "Administrator";
    $("me-name").textContent = who;
    $("me-avatar").textContent = who.trim().split(/\s+/).map(w => w[0]).slice(0, 2).join("").toUpperCase();
    resetUserForm();
    await loadDashboardTab();
  } catch (e) {
    ui.toast(e.message, "error");
  } finally {
    $("page-loader").classList.add("hidden");
  }
})();
