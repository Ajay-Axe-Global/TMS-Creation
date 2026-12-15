/* Carriers, Goods and Addresses: the three lookup tables every client shares.

Part of the Admin page: admin/templates/dashboard.html loads admin/js/ files in order (core.js first, main.js
   last). They are plain scripts sharing one top-level scope, so a name declared in one file is used by the others. */
// ═══════════════════════════════════════════════════════════════════
// Carriers tab (shipping lines: TMS shortcut + the source's spellings)
// ═══════════════════════════════════════════════════════════════════
let carriersCache = [];
let editingCarrierId = null;
function resetCarrierForm() {
  editingCarrierId = null;
  $("carrier-form-title").textContent = "Add carrier";
  $("add-carrier-btn").textContent = "Add carrier";
  $("cancel-carrier-btn").style.display = "none";
  $("carrier-code").disabled = false;
  $("carrier-code").value = $("carrier-names").value = "";
}
$("cancel-carrier-btn").addEventListener("click", resetCarrierForm);
function startEditCarrier(id) {
  const c = carriersCache.find(x => x.id === id);
  if (!c) return;
  editingCarrierId = id;
  $("carrier-form-title").textContent = `Edit carrier: ${c.code}`;
  $("add-carrier-btn").textContent = "Update carrier";
  $("cancel-carrier-btn").style.display = "block";
  $("carrier-code").value = c.code;
  $("carrier-code").disabled = true;            // trade lanes refer to the shortcut
  $("carrier-names").value = c.names;
  window.scrollTo({ top: 0, behavior: "smooth" });
}
$("add-carrier-btn").addEventListener("click", async () => {
  const msg = $("carrier-msg");
  const isEdit = editingCarrierId !== null;
  try {
    const data = await api(isEdit ? `/api/admin/carriers/${editingCarrierId}` : "/api/admin/carriers",
      { method: isEdit ? "PUT" : "POST",
        body: { code: $("carrier-code").value.trim(), names: $("carrier-names").value.trim() } });
    showMsg(msg, isEdit ? `Updated ${data.code}.` : `Added ${data.code}.`, true);
    resetCarrierForm();
    await loadCarriersTab();
  } catch (e) { showMsg(msg, e.message, false); }
});
async function loadCarriersTab() {
  carriersCache = await api("/api/admin/carriers");
  $("carrier-stat-total").textContent = carriersCache.length.toLocaleString();
  document.querySelector("#carriers-table tbody").innerHTML = carriersCache.length
    ? carriersCache.map(c => `
        <tr>
          <td class="mono">${esc(c.code)}</td>
          <td>${esc(c.names) || "—"}</td>
          <td><div class="row-actions">
            <button class="icon" title="Edit" aria-label="Edit" data-edit-carrier="${c.id}">${ICON_EDIT}</button>
            <button class="icon danger" title="Delete" aria-label="Delete" data-delete-carrier="${c.id}">${ICON_DELETE}</button>
          </div></td>
        </tr>`).join("")
    : emptyRow(3, "No carriers yet.");
  document.querySelectorAll("[data-edit-carrier]").forEach(b =>
    b.addEventListener("click", () => startEditCarrier(+b.dataset.editCarrier)));
  document.querySelectorAll("[data-delete-carrier]").forEach(b => b.addEventListener("click", async () => {
    const c = carriersCache.find(x => x.id === +b.dataset.deleteCarrier);
    if (!await ui.confirm({ title: `Delete carrier ${c.code}?`, danger: true, confirmText: "Delete",
      text: "Shipments on it will be sent to TMS with no carrier." })) return;
    try { await api(`/api/admin/carriers/${c.id}`, { method: "DELETE" }); await loadCarriersTab(); }
    catch (e) { ui.toast(e.message, "error"); }
  }));
}

// ═══════════════════════════════════════════════════════════════════
// Goods (source goods name -> TMS goods code) — shares the addresses/carriers tab
// ═══════════════════════════════════════════════════════════════════
let goodsCache = [];
let editingGoodsId = null;
function resetGoodsForm() {
  editingGoodsId = null;
  $("goods-form-title").textContent = "Add goods";
  $("add-goods-btn").textContent = "Add goods";
  $("cancel-goods-btn").style.display = "none";
  $("goods-code").disabled = false;
  $("goods-code").value = $("goods-names").value = "";
}
$("cancel-goods-btn").addEventListener("click", resetGoodsForm);
function startEditGoods(id) {
  const g = goodsCache.find(x => x.id === id);
  if (!g) return;
  editingGoodsId = id;
  $("goods-form-title").textContent = `Edit goods: ${g.code}`;
  $("add-goods-btn").textContent = "Update goods";
  $("cancel-goods-btn").style.display = "block";
  $("goods-code").value = g.code;
  $("goods-code").disabled = true;              // jobs look up by the code
  $("goods-names").value = g.names;
  window.scrollTo({ top: 0, behavior: "smooth" });
}
$("add-goods-btn").addEventListener("click", async () => {
  const msg = $("goods-msg");
  const isEdit = editingGoodsId !== null;
  try {
    const data = await api(isEdit ? `/api/admin/goods/${editingGoodsId}` : "/api/admin/goods",
      { method: isEdit ? "PUT" : "POST",
        body: { code: $("goods-code").value.trim(), names: $("goods-names").value.trim() } });
    showMsg(msg, isEdit ? `Updated ${data.code}.` : `Added ${data.code}.`, true);
    resetGoodsForm();
    await loadGoodsTab();
  } catch (e) { showMsg(msg, e.message, false); }
});
async function loadGoodsTab() {
  goodsCache = await api("/api/admin/goods");
  document.querySelector("#goods-table tbody").innerHTML = goodsCache.length
    ? goodsCache.map(g => `
        <tr>
          <td class="mono">${esc(g.code)}</td>
          <td>${esc(g.names) || "—"}</td>
          <td><div class="row-actions">
            <button class="icon" title="Edit" aria-label="Edit" data-edit-goods="${g.id}">${ICON_EDIT}</button>
            <button class="icon danger" title="Delete" aria-label="Delete" data-delete-goods="${g.id}">${ICON_DELETE}</button>
          </div></td>
        </tr>`).join("")
    : emptyRow(3, "No goods yet.");
  document.querySelectorAll("[data-edit-goods]").forEach(b =>
    b.addEventListener("click", () => startEditGoods(+b.dataset.editGoods)));
  document.querySelectorAll("[data-delete-goods]").forEach(b => b.addEventListener("click", async () => {
    const g = goodsCache.find(x => x.id === +b.dataset.deleteGoods);
    if (!await ui.confirm({ title: `Delete goods ${g.code}?`, danger: true, confirmText: "Delete",
      text: "Shipments using this goods name will no longer have a TMS goods code." })) return;
    try { await api(`/api/admin/goods/${g.id}`, { method: "DELETE" }); await loadGoodsTab(); }
    catch (e) { ui.toast(e.message, "error"); }
  }));
}

// ═══════════════════════════════════════════════════════════════════
// Addresses tab (one list for all clients)
// ═══════════════════════════════════════════════════════════════════
let addressesCache = [];
let editingAddressId = null;
function resetAddressForm() {
  editingAddressId = null;
  $("address-form-title").textContent = "Add depot address";
  $("add-address-btn").textContent = "Add address";
  $("cancel-address-btn").style.display = "none";
  $("address-name").value = $("address-no").value = "";
}
$("cancel-address-btn").addEventListener("click", resetAddressForm);
function startEditAddress(id) {
  const a = addressesCache.find(x => x.id === id);
  if (!a) return;
  editingAddressId = id;
  $("address-form-title").textContent = `Edit depot: ${a.name}`;
  $("add-address-btn").textContent = "Update address";
  $("cancel-address-btn").style.display = "block";
  $("address-name").value = a.name;
  $("address-no").value = a.tms_address_no;
  window.scrollTo({ top: 0, behavior: "smooth" });
}
$("add-address-btn").addEventListener("click", async () => {
  const msg = $("address-msg");
  const isEdit = editingAddressId !== null;
  try {
    const data = await api(isEdit ? `/api/admin/addresses/${editingAddressId}` : "/api/admin/addresses",
      { method: isEdit ? "PUT" : "POST",
        body: { name: $("address-name").value.trim(), tms_address_no: $("address-no").value.trim() } });
    showMsg(msg, isEdit ? `Updated "${data.name}".` : `Added "${data.name}" → ${data.tms_address_no}.`, true);
    resetAddressForm();
    await loadAddressesTab();
  } catch (e) { showMsg(msg, e.message, false); }
});
async function loadAddressesTab() {
  loadCarriersTab();                       // the carriers and goods share this tab
  loadGoodsTab();
  loadCatalog().then(() => {               // ...and so does the user form (its client list)
    const keep = $("user-client").value;
    fillClientSelects();
    if (keep) $("user-client").value = keep;
  }).catch(() => {});
  const data = await api("/api/admin/addresses");
  addressesCache = data.addresses;
  $("addr-stat-mapped").textContent = data.addresses.length.toLocaleString();

  $("unmapped-panel").style.display = data.unmapped.length ? "block" : "none";
  $("unmapped-list").innerHTML = data.unmapped.map((u, i) =>
    `<span class="chip" style="cursor:pointer" data-unmapped="${i}">${esc(u.name)}</span>`).join("");
  document.querySelectorAll("[data-unmapped]").forEach(chip => chip.addEventListener("click", () => {
    const u = data.unmapped[+chip.dataset.unmapped];
    resetAddressForm();
    $("address-name").value = u.name;
    $("address-no").focus();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }));

  document.querySelector("#addresses-table tbody").innerHTML = data.addresses.length
    ? data.addresses.map(a => `
        <tr>
          <td>${esc(a.name)}</td>
          <td class="mono">${esc(a.tms_address_no)}</td>
          <td><div class="row-actions">
            <button class="icon" title="Edit" aria-label="Edit" data-edit-address="${a.id}">${ICON_EDIT}</button>
            <button class="icon danger" title="Delete" aria-label="Delete" data-delete-address="${a.id}">${ICON_DELETE}</button>
          </div></td>
        </tr>`).join("")
    : emptyRow(3, "No depot addresses yet.");

  document.querySelectorAll("[data-edit-address]").forEach(b =>
    b.addEventListener("click", () => startEditAddress(+b.dataset.editAddress)));
  document.querySelectorAll("[data-delete-address]").forEach(b => b.addEventListener("click", async () => {
    const a = addressesCache.find(x => x.id === +b.dataset.deleteAddress);
    if (!await ui.confirm({ title: `Delete "${a.name}" → ${a.tms_address_no}?`, danger: true, confirmText: "Delete",
      text: "Shipments using this depot will show as not mapped." })) return;
    try { await api(`/api/admin/addresses/${a.id}`, { method: "DELETE" }); await loadAddressesTab(); }
    catch (e) { ui.toast(e.message, "error"); }
  }));
}
