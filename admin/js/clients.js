/* Clients tab: customer + warehouse, trade lanes, delete, source sync, clients new in the source.

Part of the Admin page: admin/templates/dashboard.html loads admin/js/ files in order (core.js first, main.js
   last). They are plain scripts sharing one top-level scope, so a name declared in one file is used by the others. */
// ═══════════════════════════════════════════════════════════════════
// Clients tab
// ═══════════════════════════════════════════════════════════════════
function resetClientForm() {
  editingClientId = null;
  $("client-form-title").textContent = "Add client";
  $("add-client-btn").textContent = "Add client";
  $("cancel-client-btn").style.display = "none";
  $("client-name").disabled = false;
  ["client-name", "client-warehouse"].forEach(id => $(id).value = "");
  setLaneRows([{ carrier: "ALL", container_type: "", tradelane_no: "", customer_no: "" }]);
}

// Trade lane rows: each matches on a carrier (ALL = any) and optionally a container type (empty = any type); the most
// specific matching row wins. The BASE row — ALL with no type, else the first ALL row — holds the client's own
// customer no.; every other row needs one only when it differs.
let laneCarriers = ["ALL"];
const isBase = (r, all) => r === (all.find(x => x.carrier === "ALL" && !x.container_type) || all.find(x => x.carrier === "ALL"));
function laneHints() {
  const rows = laneRows();
  document.querySelectorAll("#tradelane-rows .lane-row").forEach((el, i) => {
    el.querySelector(".lane-customer").placeholder = isBase(rows[i], rows) ? "K0014043" : "Same as ALL";
  });
}
function addLaneRow(carrier = "ALL", no = "", customerNo = "", ctype = "") {
  const row = document.createElement("div");
  row.className = "lane-row";
  row.innerHTML = `<div><select class="lane-carrier">${laneCarriers.map(k =>
    `<option value="${esc(k)}"${k === carrier ? " selected" : ""}>${esc(k)}</option>`).join("")}</select></div>
      <div><input class="lane-type" list="lookup-container-types" autocomplete="off" placeholder="Any — or type one"
        title="Type any container type (e.g. 40HC), or pick one the shipments already have. Empty = every type." value="${esc(ctype || "")}" /></div>
      <div><input class="lane-customer" value="${esc(customerNo || "")}" /></div>
      <div><input class="lane-no" placeholder="TLVMT25-100245" value="${esc(no)}" /></div>
      <div><button type="button" class="danger lane-del" title="Remove this row" aria-label="Remove this row">Remove</button></div>`;
  row.querySelector(".lane-del").addEventListener("click", () => { row.remove(); laneHints(); });
  row.querySelector(".lane-carrier").addEventListener("change", laneHints);
  row.querySelector(".lane-type").addEventListener("input", laneHints);
  $("tradelane-rows").appendChild(row);
  laneHints();
}
function setLaneRows(rows) {
  $("tradelane-rows").innerHTML = "";
  rows.forEach(r => addLaneRow(r.carrier, r.tradelane_no, r.customer_no, r.container_type));
}
function laneRows() {
  return [...document.querySelectorAll("#tradelane-rows .lane-row")].map(r => ({
    carrier: r.querySelector(".lane-carrier").value,
    container_type: r.querySelector(".lane-type").value.trim().toUpperCase(),
    tradelane_no: r.querySelector(".lane-no").value.trim(),
    customer_no: r.querySelector(".lane-customer").value.trim() }));
}
$("add-lane-btn").addEventListener("click", () => addLaneRow("ALL"));
$("cancel-client-btn").addEventListener("click", resetClientForm);
function startEditClient(id) {
  const c = clientsCache.find(x => x.id === id);
  if (!c) return;
  editingClientId = id;
  $("client-form-title").textContent = `Edit client: ${c.name}`;
  $("add-client-btn").textContent = "Update client";
  $("cancel-client-btn").style.display = "block";
  $("client-name").value = c.client_name;
  $("client-name").disabled = true;             // the client name names the flow code folder; the warehouse can be corrected
  $("client-warehouse").value = c.warehouse || "";
  // the client's own customer no. is shown on its base row (ALL / any type)
  const rows = c.tradelanes.map(t => isBase(t, c.tradelanes) ? { ...t, customer_no: t.customer_no || c.tms_customer_no || "" } : t);
  setLaneRows(rows.length ? rows : [{ carrier: "ALL", container_type: "", tradelane_no: "", customer_no: c.tms_customer_no || "" }]);
  window.scrollTo({ top: 0, behavior: "smooth" });
}
$("add-client-btn").addEventListener("click", async () => {
  const msg = $("client-msg");
  const isEdit = editingClientId !== null;
  const lanes = laneRows();
  const all = lanes.find(r => isBase(r, lanes));
  const body = {
    client_name: $("client-name").value.trim(),
    warehouse: $("client-warehouse").value.trim(),
    // the base row's customer no. is the client's own; any other row keeps one only when it differs
    tradelanes: lanes.map(r => r === all ? { ...r, customer_no: "" } : r),
  };
  if (all) body.tms_customer_no = all.customer_no;
  else if (!isEdit) body.tms_customer_no = "";
  try {
    const data = await api(isEdit ? `/api/admin/clients/${editingClientId}` : "/api/admin/clients",
      { method: isEdit ? "PUT" : "POST", body });
    showMsg(msg, isEdit ? `Updated client "${data.name}".` : `Added client "${data.name}".` +
      " Now map its TMS fields below — or copy the template of another client.", true);
    resetClientForm();
    await loadClientsTab();
    if (!isEdit) MappingEditor.open(data.id);       // onboarding: straight on to the client's field mapping
  } catch (e) { showMsg(msg, e.message, false); }
});
document.addEventListener("mapping-changed", () => loadClientsTab().catch(() => {}));   // publish / unpublish: refresh the table

// the All clients table's filters (like the Users tab): all in the browser, over clientsCache
const CLIENT_FILTERS = ["clients-search", "clients-filter-status", "clients-filter-mapping", "clients-filter-ready"];
function filteredClients() {
  const q = $("clients-search").value.trim().toLowerCase();
  const status = $("clients-filter-status").value, mapping = $("clients-filter-mapping").value, ready = $("clients-filter-ready").value;
  return clientsCache.filter(c =>
    (!status || (status === "active") === !!c.is_active) &&
    (!mapping || (mapping === "none" ? !c.flow_source : c.flow_source === mapping)) &&
    (!ready || (ready === "ready") === !!(c.ready && c.is_active)) &&
    (!q || [c.client_name, c.warehouse, c.name, c.flow_slug, c.tms_customer_no,
            ...c.tradelanes.flatMap(t => [t.carrier, t.container_type, t.customer_no, t.tradelane_no])]
      .some(v => (v || "").toLowerCase().includes(q))));
}
CLIENT_FILTERS.forEach(id => $(id).addEventListener(id === "clients-search" ? "input" : "change", renderClientsTables));
$("clients-clear-btn").addEventListener("click", () => { CLIENT_FILTERS.forEach(id => $(id).value = ""); renderClientsTables(); });
function renderClientsTables() {
  $("client-stat-total").textContent = clientsCache.length.toLocaleString();
  $("client-stat-ready").textContent = clientsCache.filter(c => c.ready && c.is_active).length.toLocaleString();
  const rows = filteredClients();
  $("clients-count").textContent = rows.length === clientsCache.length ? `${rows.length}` : `${rows.length} of ${clientsCache.length}`;
  const ctb = document.querySelector("#clients-table tbody");
  ctb.innerHTML = rows.length ? rows.map(c => `
      <tr class="${c.is_active ? "" : "inactive"}">
        <td>${esc(c.client_name)} <span class="mono" style="color:var(--text-muted)">flow: ${esc(c.flow_slug)}</span></td>
        <td>${c.warehouse ? esc(c.warehouse) : badge("not set", "inactive")}</td>
        <td class="mono">${esc(c.tms_customer_no || "—")}</td>
        <td class="mono">${c.tradelanes.length ? c.tradelanes.map(t => `${esc(t.carrier)}${t.container_type ? " · " + esc(t.container_type) : ""}: ${t.customer_no ? esc(t.customer_no) + " / " : ""}${esc(t.tradelane_no)}`).join("<br>") : "—"}</td>
        <td>${c.flow_source === "mapping" ? badge(`template v${c.mapping_version}`, "status-success")
      : c.flow_source === "file" ? badge("client file")
      : badge("not mapped", "inactive")}</td>
        <td class="num">${c.user_count}</td>
        <td>${c.ready ? badge(c.is_active ? "ready" : "inactive", c.is_active ? "status-success" : "inactive")
      : badge(!c.warehouse ? "needs warehouse" : !c.flow_source ? "needs a field mapping" : "needs customer no. + trade lane", "inactive")}</td>
        <td><div class="row-actions">
          <button title="Map the TMS fields of this client" data-map-client="${c.id}">Mapping</button>
          <button class="icon" title="Edit" aria-label="Edit" data-edit-client="${c.id}">${ICON_EDIT}</button>
          ${c.is_active ? `<button class="icon danger" title="Deactivate" aria-label="Deactivate" data-toggle-client="${c.id}">${ICON_OFF}</button>`
      : `<button class="icon reactivate" title="Reactivate" aria-label="Reactivate" data-toggle-client="${c.id}">${ICON_ON}</button>`}
          <button class="icon danger" title="Delete client (its mapping and setup; shipments are kept)" aria-label="Delete" data-delete-client="${c.id}">${ICON_DELETE}</button>
        </div></td>
      </tr>`).join("") : emptyRow(8, clientsCache.length ? "No clients match these filters." : "No clients yet.");

  document.querySelectorAll("[data-edit-client]").forEach(b =>
    b.addEventListener("click", () => startEditClient(+b.dataset.editClient)));
  document.querySelectorAll("[data-map-client]").forEach(b =>
    b.addEventListener("click", () => MappingEditor.open(+b.dataset.mapClient)));
  document.querySelectorAll("[data-delete-client]").forEach(b =>
    b.addEventListener("click", () => deleteClient(+b.dataset.deleteClient)));
  document.querySelectorAll("[data-toggle-client]").forEach(b => b.addEventListener("click", async () => {
    const c = clientsCache.find(x => x.id === +b.dataset.toggleClient);
    try { await api(`/api/admin/clients/${c.id}`, { method: "PUT", body: { is_active: !c.is_active } }); await loadClientsTab(); }
    catch (e) { ui.toast(e.message, "error"); }
  }));
}

// Delete a client's setup (mapping, trade lanes, user access) and hide it; its shipments and jobs are kept.
// The dialog shows what goes; the client name must be typed to confirm (the server checks it again).
async function deleteClient(id) {
  let info;
  try { info = await api(`/api/admin/clients/${id}/delete-info`); }
  catch (e) { ui.toast(e.message, "error"); return; }
  if (info.active_jobs) {
    ui.toast(`${info.name} has ${info.active_jobs} job(s) queued or running — wait for them to finish first.`, "error");
    return;
  }
  const n = (v, one, many) => `<b>${v}</b> ${v === 1 ? one : many}`;
  const shown = ui.confirm({
    title: `Delete client "${info.name}"?`, danger: true, confirmText: "Delete", html: true,
    text: `<b>Removed:</b> the field mapping (${n(info.mapping_versions, "version", "versions")}),
        ${n(info.tradelanes, "trade lane", "trade lanes")} and ${n(info.users, "user's access", "users' access")}.
        The client disappears from Admin, the users' pages and the sync.<br><br>
        <b>Kept safely:</b> ${n(info.shipments, "shipment", "shipments")}${info.created_in_tms ? ` (${info.created_in_tms} created in TMS)` : ""}
        and ${n(info.jobs, "job", "jobs")} with their files, logs and videos. Adding <b>${esc(info.name)}</b> again later
        brings them all back, with their TMS status.
        <label style="display:block;margin-top:12px">Type <b>${esc(info.name)}</b> to confirm
          <input id="del-client-name" type="text" autocomplete="off" style="display:block;width:100%;margin-top:6px" /></label>`,
  });
  let typed = "";
  const input = document.getElementById("del-client-name");
  if (input) { input.addEventListener("input", () => { typed = input.value; }); setTimeout(() => input.focus(), 50); }
  if (!await shown) return;
  if (typed.trim() !== info.name) { ui.toast(`Not deleted — the name typed was not "${info.name}".`, "error"); return; }
  try {
    await api(`/api/admin/clients/${id}`, { method: "DELETE", body: { confirm_name: typed.trim() } });
    if (editingClientId === id) resetClientForm();
    ui.toast(`${info.name} deleted.`, "success");
    await loadClientsTab();
  } catch (e) { ui.toast(e.message, "error"); }
}

// Shipment source sync (database/source_sync.py)
function renderSync(r) {
  const s = r.shipments, c = r.containers;
  showMsg($("sync-msg"), `${r.dry_run ? "Preview — nothing written. " : ""}${r.fetched} source rows → shipments: ` +
    `${s.created} new, ${s.updated} updated, ${s.unchanged} unchanged, ${s.locked} locked; ` +
    `containers: ${c.created} new, ${c.updated} updated.`, true);
  const list = (title, items, fmt) => items.length
    ? `<strong>${title} (${items.length})</strong><ul>${items.map(i => `<li>${esc(fmt(i))}</li>`).join("")}</ul>` : "";
  $("sync-detail").innerHTML =
    list("Rows read per client (0 = the name / warehouse is spelled differently in the source)", r.per_client,
      i => `${i.client}: ${i.rows}`) +
    list("Rows skipped", r.skipped, i => `${i.bl_number || "row " + i.row} — ${i.reason}`) +
    list("Locked, not edited", r.locked, i => `${i.bl_number} (${i.client}) — ${i.reason}`) +
    list("Warnings", r.warnings, i => i) +
    list("No longer in the source (kept)", r.missing_containers, i => `${i.bl_number}: ${i.container_no}`);
}
async function runSync(dry) {
  const btns = [$("sync-preview-btn"), $("sync-run-btn")];
  btns.forEach(b => b.disabled = true);
  showMsg($("sync-msg"), "Reading the source database…", true);
  $("sync-detail").innerHTML = "";
  try { renderSync(await api(`/api/admin/sync${dry ? "?dry_run=1" : ""}`, { method: "POST" })); }
  catch (e) { showMsg($("sync-msg"), e.message, false); }
  finally { btns.forEach(b => b.disabled = false); }
}
$("sync-preview-btn").addEventListener("click", () => runSync(true));
$("sync-run-btn").addEventListener("click", () => runSync(false));
async function loadClientsTab() {
  api("/api/admin/lookups").then(l => {          // suggestions for the client name / warehouse inputs
    const opts = a => a.map(n => `<option value="${esc(n)}"></option>`).join("");
    $("lookup-clients").innerHTML = opts(l.clients);
    $("lookup-warehouses").innerHTML = opts(l.warehouses);
    laneCarriers = l.carriers;
    $("lookup-container-types").innerHTML = opts(l.container_types || []);
    if (!document.querySelector("#tradelane-rows .lane-row")) resetClientForm();
  }).catch(() => {});
  loadSourceNew();                               // not awaited: a slow source never holds up the tab
  await loadCatalog();
  fillClientSelects();
  updateUserStatCards();
  renderClientsTables();
}

// Source clients (client_name + warehouse) that are not a client here yet: "Add" fills the Add client form.
async function loadSourceNew() {
  const panel = $("source-new-panel"), body = $("source-new-body");
  let r;
  try { r = await api("/api/admin/clients/source-new"); }
  catch (e) { r = { error: e.message, clients: [] }; }
  if (r.error) {
    panel.style.display = "";
    $("source-new-count").textContent = "";
    body.innerHTML = `<p class="panel-sub">Could not read the source: ${esc(r.error)}</p>`;
    return;
  }
  sourceNew = r.clients;
  renderSourceNew();
}
// Sync names: the source's client + warehouse names into the Add client suggestions (source_lookups)
$("source-names-btn").addEventListener("click", async () => {
  const btn = $("source-names-btn");
  btn.disabled = true;
  try {
    const r = await api("/api/admin/lookups/sync", { method: "POST" });
    const c = r.clients_added.length, w = r.warehouses_added.length;
    ui.toast(c || w ? `Added ${c} client name(s) and ${w} warehouse(s) from the source.`
                    : "Names are up to date: nothing new in the source.", "success");
    await loadClientsTab();
  } catch (e) { ui.toast(e.message, "error"); }
  finally { btn.disabled = false; }
});
var sourceNew = [];
// the list opens / closes; closed by default, the choice is remembered in this browser
function setSourceNewOpen(open) {
  $("source-new-body").style.display = open ? "" : "none";
  $("source-new-toggle").textContent = open ? "Hide list" : "Show list";
  $("source-new-toggle").setAttribute("aria-expanded", String(open));
  try { localStorage.setItem("admin.sourceNewOpen", open ? "1" : "0"); } catch (e) { /* storage blocked */ }
}
$("source-new-toggle").addEventListener("click", () => setSourceNewOpen($("source-new-body").style.display === "none"));
try { setSourceNewOpen(localStorage.getItem("admin.sourceNewOpen") === "1"); } catch (e) { setSourceNewOpen(false); }               // hoisted: loadSourceNew may run before this line
$("source-new-search").addEventListener("input", () => {
  if ($("source-new-search").value.trim()) setSourceNewOpen(true);      // searching opens the list
  renderSourceNew();
});
function renderSourceNew() {
  const body = $("source-new-body"), q = $("source-new-search").value.trim().toLowerCase();
  const r = { clients: sourceNew.filter(c => !q || `${c.client_name} ${c.warehouse}`.toLowerCase().includes(q)) };
  $("source-new-count").textContent = r.clients.length === sourceNew.length ? `${sourceNew.length}` : `${r.clients.length} of ${sourceNew.length}`;
  body.innerHTML = `<table><thead><tr><th>Client name</th><th>Warehouse</th><th class="num">Source rows</th><th></th></tr></thead><tbody>
      ${r.clients.map((c, i) => `<tr>
        <td>${esc(c.client_name)}${c.deleted ? ` ${badge("deleted, adding restores it", "inactive")}` : ""}</td>
        <td>${c.warehouse ? esc(c.warehouse) : badge("no warehouse", "inactive")}</td>
        <td class="num">${Number(c.rows).toLocaleString()}</td>
        <td><div class="row-actions"><button data-source-add="${i}">Add</button></div></td></tr>`).join("")}
      </tbody></table>`;
  body.querySelectorAll("[data-source-add]").forEach(b => b.addEventListener("click", () => {
    const c = r.clients[+b.dataset.sourceAdd];
    resetClientForm();
    $("client-name").value = c.client_name;
    $("client-warehouse").value = c.warehouse;
    $("client-form-title").scrollIntoView({ behavior: "smooth", block: "start" });
    ui.toast(`${c.client_name}: fill in the TMS customer no. and trade lanes, then Add client.`, "success");
  }));
}
