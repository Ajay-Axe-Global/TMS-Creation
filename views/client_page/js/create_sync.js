/* Create (queue the selected shipments for TMS) and Sync (load this client's shipments from the source).

Part of the customer page: views/client_page/index.html loads views/client_page/js/ files in order (state.js
   first, main.js last). They are plain scripts sharing one top-level scope, so a name declared in one file is used by
   the others. */
// ── Create ──
const confirmDialog = (title, message, okLabel) =>
  ui.confirm({ title, text: message, html: true, confirmText: okLabel });
$("create-btn").addEventListener("click", async () => {
  const picked = shipments.filter(s => selected.has(s.id));
  if (!picked.length) return;
  const containers = picked.reduce((a, s) => a + openContainers(s).length, 0);
  const what = `<strong>${picked.length}</strong> shipment${picked.length === 1 ? "" : "s"} (${containers} container${containers === 1 ? "" : "s"})`;
  const ok = await confirmDialog(
    "Create in TMS?",
    createEnabled
      ? `Create ${what} in TMS under your own TMS login. A browser will open, sign in (you may get a phone call to answer), and create the orders.`
      : `${what} will be sent through TMS in <strong>dry-run mode</strong>: a browser signs in under your TMS login and reaches the Orders list, but <strong>nothing is created</strong>.`,
    createEnabled ? "Create" : "Run dry run");
  if (!ok) return;

  $("create-btn").disabled = true;
  try {
    const r = await api(`${base}/create`, { method: "POST", body: { shipment_ids: picked.map(s => s.id) } });
    const q = r.queued.length;
    const parts = [];
    if (q) parts.push(`Queued <strong>${q}</strong> shipment${q === 1 ? "" : "s"}. A browser will open shortly.`);
    if (r.skipped.length) parts.push(`Not queued:<ul>${r.skipped.map(x => `<li><strong>${esc(x.itos_no || "#" + x.shipment_id)}</strong> — ${esc(x.reason)}</li>`).join("")}</ul>`);
    flash($("notice"), q ? (r.skipped.length ? "warn" : "ok") : "err", parts.map(x => `<div>${x}</div>`).join(""), q ? 8000 : 15000);
    selected.clear();
  } catch (e) {
    notice($("notice"), "err", esc(e.message));
  }
  await refresh();
});

// ── Sync: load this client's shipments from the source, then show them ──
$("sync-btn").addEventListener("click", async () => {
  const btn = $("sync-btn");
  btn.disabled = true; btn.textContent = "Syncing…";
  notice($("notice"), "info", "Loading the latest shipments from the source…");
  try {
    const r = await api(`${base}/sync`, { method: "POST" });
    const sh = r.shipments;
    const parts = [`Synced: <strong>${sh.created}</strong> new, <strong>${sh.updated}</strong> updated, ${sh.unchanged} unchanged` +
                   (sh.locked ? `, ${sh.locked} not edited (already queued or created in TMS)` : "") + "."];
    if (!r.fetched) parts.push("The source has no rows for this client — ask an administrator to check its name and warehouse.");
    if (r.skipped.length) parts.push(`${r.skipped.length} row(s) could not be loaded.`);
    if (r.warnings.length) parts.push(`<details><summary>${r.warnings.length} note(s) about the source data</summary><ul>${r.warnings.slice(0, 30).map(w => `<li>${esc(w)}</li>`).join("")}</ul></details>`);
    flash($("notice"), !r.fetched || r.skipped.length ? "warn" : "ok", parts.map(x => `<div>${x}</div>`).join(""));
  } catch (e) {
    notice($("notice"), "err", esc(e.message));
  }
  btn.disabled = false; btn.textContent = "Sync";
  await refresh();
});
