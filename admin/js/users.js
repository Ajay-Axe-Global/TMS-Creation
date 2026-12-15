/* Users tab: the user list, the user form, client grants and TMS logins.

Part of the Admin page: admin/templates/dashboard.html loads admin/js/ files in order (core.js first, main.js
   last). They are plain scripts sharing one top-level scope, so a name declared in one file is used by the others. */
// ═══════════════════════════════════════════════════════════════════
// Users tab
// ═══════════════════════════════════════════════════════════════════
function fillClientSelects() {
  // Only active clients can be granted; the filter lists every client.
  $("user-client").innerHTML = clientsCache.filter(c => c.is_active)
    .map(c => `<option value="${c.id}">${esc(c.name)}</option>`).join("");
  $("users-filter-client").innerHTML = `<option value="">All clients</option>` +
    clientsCache.map(c => `<option value="${c.id}">${esc(c.name)}</option>`).join("");
}
function renderGrantChips() {
  $("grant-chips").innerHTML = currentGrants.map((g, i) => `
      <span class="chip">${esc(g.client_name)}<button type="button" data-remove-grant="${i}">&times;</button></span>
    `).join("");
  document.querySelectorAll("[data-remove-grant]").forEach(btn => {
    btn.addEventListener("click", () => {
      currentGrants.splice(parseInt(btn.dataset.removeGrant, 10), 1);
      renderGrantChips();
    });
  });
}
$("add-grant-btn").addEventListener("click", () => {
  const client = clientsCache.find(c => c.id === parseInt($("user-client").value, 10));
  if (!client || currentGrants.some(g => g.client_id === client.id)) return;
  currentGrants.push({ client_id: client.id, client_name: client.name });
  renderGrantChips();
});
function showUserTab(name) {
  document.querySelectorAll("#user-tabs [data-utab]").forEach(b => b.classList.toggle("active", b.dataset.utab === name));
  document.querySelectorAll("[data-upane]").forEach(p => { p.hidden = p.dataset.upane !== name; });
}
document.querySelectorAll("#user-tabs [data-utab]").forEach(b => b.addEventListener("click", () => showUserTab(b.dataset.utab)));
const toggleUserOnly = () => {
  const admin = $("user-role").value === "admin";
  $("user-only-block").style.display = admin ? "none" : "block";
  document.querySelectorAll('#user-tabs [data-utab="tms"], #user-tabs [data-utab="access"]').forEach(b => { b.style.display = admin ? "none" : ""; });
  if (admin) showUserTab("account");
};
$("user-role").addEventListener("change", toggleUserOnly);
function resetUserForm() {
  editingUserId = null;
  currentGrants = [];
  $("user-form-title").textContent = "Add user";
  $("add-user-btn").textContent = "Add user";
  $("cancel-edit-btn").style.display = "none";
  $("user-password").placeholder = "";
  $("user-tms-password").placeholder = "";
  $("user-username").disabled = false;
  ["user-name", "user-username", "user-password", "user-tms-username", "user-tms-password"]
    .forEach(id => $(id).value = "");
  $("user-role").value = "user";
  toggleUserOnly();
  showUserTab("account");
  renderGrantChips();
}
function startEditUser(id) {
  const u = usersCache.find(x => x.id === id);
  if (!u) return;
  editingUserId = id;
  currentGrants = (u.grants || []).map(g => ({ client_id: g.client_id, client_name: g.client_name }));
  $("user-form-title").textContent = `Edit user: ${u.username}`;
  $("add-user-btn").textContent = "Update user";
  $("cancel-edit-btn").style.display = "block";
  $("user-name").value = u.name;
  $("user-username").value = u.username;
  $("user-username").disabled = true;           // usernames are permanent (job history references them)
  $("user-password").value = "";
  $("user-password").placeholder = "Leave blank to keep current password";
  $("user-tms-username").value = u.tms ? u.tms.username : "";
  $("user-tms-password").value = "";
  $("user-tms-password").placeholder = u.tms ? "Leave blank to keep current password" : "";
  $("user-role").value = u.role;
  toggleUserOnly();
  showUserTab("account");
  renderGrantChips();
  document.querySelector('[data-tab="addresses"]').click();
  setTimeout(() => $("user-form-panel").scrollIntoView({ behavior: "smooth", block: "start" }), 50);
}
$("cancel-edit-btn").addEventListener("click", resetUserForm);
function tmsLabel(u) {
  if (u.role === "admin") return "—";
  if (!u.tms) return badge("not set", "inactive");
  const cls = { connected: "status-success", needs_reauth: "inactive", invalid: "inactive" }[u.tms.status] || "";
  const text = { needs_reauth: "needs re-login", untested: "not verified yet" }[u.tms.status] || u.tms.status;
  return `${esc(u.tms.username)} ${badge(text, cls)}`;
}
const tmsState = u => u.role === "admin" ? "n/a" : !u.tms ? "not_set" : u.tms.status === "connected" ? "connected" : "attention";
function filteredUsers() {
  const clientId = parseInt($("users-filter-client").value, 10);
  const q = $("users-search").value.trim().toLowerCase();
  const role = $("users-filter-role").value, status = $("users-filter-status").value, tms = $("users-filter-tms").value;
  return usersCache.filter(u =>
    (!clientId || (u.role !== "admin" && (u.grants || []).some(g => g.client_id === clientId))) &&
    (!role || u.role === role) &&
    (!status || (status === "active") === !!u.is_active) &&
    (!tms || tmsState(u) === tms) &&
    (!q || [u.name, u.username, u.tms && u.tms.username].some(v => (v || "").toLowerCase().includes(q))));
}
function renderUsersTable() {
  const rows = filteredUsers();
  $("users-count").textContent = rows.length === usersCache.length ? `${rows.length}` : `${rows.length} of ${usersCache.length}`;
  const tbody = document.querySelector("#users-table tbody");
  if (!rows.length) { tbody.innerHTML = emptyRow(7, "No users match these filters."); return; }
  tbody.innerHTML = rows.map(u => `
      <tr class="${u.is_active ? "" : "inactive"}">
        <td>${esc(u.name)}</td>
        <td>${esc(u.username)}</td>
        <td>${badge(u.role)}</td>
        <td>${u.role === "admin" ? "everything" : (u.grants || []).map(g => esc(g.client_name)).join(", ") || "—"}</td>
        <td>${badge(u.is_active ? "active" : "inactive", u.is_active ? "" : "inactive")}</td>
        <td>${tmsLabel(u)}</td>
        <td>
          <div class="row-actions">
            <button class="icon" title="Edit" aria-label="Edit" data-edit="${u.id}">${ICON_EDIT}</button>
            ${u.is_active
      ? `<button class="icon danger" title="Delete" aria-label="Delete" data-delete="${u.id}">${ICON_DELETE}</button>`
      : `<button class="icon reactivate" title="Reactivate" aria-label="Reactivate" data-reactivate="${u.id}">${ICON_ON}</button>`}
          </div>
        </td>
      </tr>`).join("");

  tbody.querySelectorAll("[data-edit]").forEach(b => b.addEventListener("click", () => startEditUser(+b.dataset.edit)));
  tbody.querySelectorAll("[data-delete]").forEach(b => b.addEventListener("click", async () => {
    const u = usersCache.find(x => x.id === +b.dataset.delete);
    if (!await ui.confirm({ title: `Delete user "${u.username}"?`, danger: true, confirmText: "Delete",
      text: "Their job history is kept, but they will no longer be able to log in." })) return;
    try {
      await api(`/api/admin/users/${u.id}`, { method: "PUT", body: { is_active: false } });
      if (editingUserId === u.id) resetUserForm();
      await refreshUsers();
    } catch (e) { ui.toast(e.message, "error"); }
  }));
  tbody.querySelectorAll("[data-reactivate]").forEach(b => b.addEventListener("click", async () => {
    try {
      await api(`/api/admin/users/${b.dataset.reactivate}`, { method: "PUT", body: { is_active: true } });
      await refreshUsers();
    } catch (e) { ui.toast(e.message, "error"); }
  }));
}
["users-filter-client", "users-filter-role", "users-filter-status", "users-filter-tms"]
  .forEach(id => $(id).addEventListener("change", renderUsersTable));
$("users-search").addEventListener("input", renderUsersTable);
$("users-clear-btn").addEventListener("click", () => {
  ["users-search", "users-filter-client", "users-filter-role", "users-filter-status", "users-filter-tms"].forEach(id => $(id).value = "");
  renderUsersTable();
});
$("users-add-btn").addEventListener("click", () => {
  resetUserForm();
  document.querySelector('[data-tab="addresses"]').click();
  setTimeout(() => { $("user-form-panel").scrollIntoView({ behavior: "smooth", block: "start" }); $("user-name").focus(); }, 50);
});
async function refreshUsers() {
  usersCache = await api("/api/admin/users");
  updateUserStatCards();
  renderUsersTable();
}
function updateUserStatCards() {
  $("stat-total-users").textContent = usersCache.length.toLocaleString();
  $("stat-total-clients").textContent = clientsCache.length.toLocaleString();
  $("stat-active-users").textContent = usersCache.filter(u => u.is_active).length.toLocaleString();
  $("stat-tms-issues").textContent = usersCache.filter(u => u.is_active && ["not_set", "attention"].includes(tmsState(u))).length.toLocaleString();
}
$("add-user-btn").addEventListener("click", async () => {
  const msg = $("user-msg");
  const role = $("user-role").value;
  const isEdit = editingUserId !== null;
  const payload = {
    name: $("user-name").value.trim(),
    username: $("user-username").value.trim(),
    password: $("user-password").value || undefined,
    role,
    client_ids: role === "user" ? currentGrants.map(g => g.client_id) : [],
    tms_username: role === "user" ? $("user-tms-username").value.trim() : "",
    tms_password: role === "user" ? $("user-tms-password").value || undefined : undefined,
  };
  if (!isEdit && !payload.password) return showMsg(msg, "Password is required for a new user", false);
  if (role === "user" && !payload.client_ids.length) { showUserTab("access"); return showMsg(msg, "Give the user access to at least one client", false); }
  if (role === "user" && payload.tms_password && !payload.tms_username)
    return showMsg(msg, "Enter the TMS username that goes with that password", false);

  try {
    const data = await api(isEdit ? `/api/admin/users/${editingUserId}` : "/api/admin/users",
      { method: isEdit ? "PUT" : "POST", body: payload });
    showMsg(msg, isEdit ? `Updated user "${data.username}".` : `Added user "${data.username}".`, true);
    resetUserForm();
    await refreshUsers();
  } catch (e) { showMsg(msg, e.message, false); }
});
async function loadUsersTab() {
  await loadCatalog();
  fillClientSelects();
  updateUserStatCards();
  renderUsersTable();
}
