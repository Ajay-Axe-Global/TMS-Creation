/* Preview: opening it, ticking containers (the batch), building it again, closing it.

Part of the customer page: views/client_page/index.html loads views/client_page/js/ files in order (state.js
   first, main.js last). They are plain scripts sharing one top-level scope, so a name declared in one file is used by
   the others. */
function closePreview() { $("preview-overlay").classList.remove("open"); }
const pvPick = new Map();             // shipment id -> the container numbers ticked in Preview (the batch)
const pvSection = sid => $("preview-body").querySelector(`section.pv-ship[data-sid="${sid}"]`);
function takePicks(previews) {
  previews.forEach(p => { if (p.shipment_id && p.containers)
    pvPick.set(p.shipment_id, p.containers.filter(c => c.chosen).map(c => c.container_no)); });
}
$("preview-btn").addEventListener("click", async () => {
  const ids = shipments.filter(s => selected.has(s.id)).map(s => s.id);
  if (!ids.length) return;
  pvPick.clear();
  $("preview-body").innerHTML = '<div class="pv-loading">Building the preview…</div>';
  $("preview-title").textContent = `Preview — ${ids.length} shipment${ids.length === 1 ? "" : "s"}`;
  $("preview-overlay").classList.add("open");
  try {
    const r = await api(`${base}/preview`, { method: "POST", body: { shipment_ids: ids } });
    takePicks(r.previews);
    $("preview-body").innerHTML = r.previews.map(previewHtml).join("") +
      (r.more ? `<div class="pv-note">… and ${r.more} more — preview at most 20 at a time.</div>` : "");
    // one shipment: its container drawer starts open
    if (r.previews.length === 1) $("preview-body").querySelectorAll("details.pv-drawer").forEach(d => d.open = true);
  } catch (e) {
    $("preview-body").innerHTML = `<div class="notice err show">${esc(e.message)}</div>`;
  }
});
// A tick changed: the preview of that shipment is built again for exactly the ticked containers
let pvSeq = 0;
async function repreview(sid) {
  const nos = pvPick.get(sid) || [];
  const sec = pvSection(sid);
  if (!sec) return;
  const btn = sec.querySelector("[data-pv-create]");
  if (!nos.length) {
    if (btn) { btn.disabled = true; btn.textContent = "Tick at least one container"; }
    return;
  }
  if (btn) btn.disabled = true;
  const seq = ++pvSeq;
  sec.classList.add("pv-busy");
  try {
    const r = await api(`${base}/preview`, { method: "POST", body: { shipment_ids: [sid], containers: { [sid]: nos } } });
    if (seq !== pvSeq || !r.previews.length) return;          // a newer tick is on its way
    const drawer = sec.querySelector("details.pv-drawer");
    const wasOpen = !!(drawer && drawer.open);
    sec.outerHTML = previewHtml(r.previews[0]);
    const now = pvSection(sid);
    const d2 = now && now.querySelector("details.pv-drawer");
    if (wasOpen && d2) d2.open = true;
  } catch (e) {
    sec.classList.remove("pv-busy");
    const note = sec.querySelector("[data-pv-note]");
    if (note) note.textContent = e.message;
  }
}
$("preview-body").addEventListener("change", e => {
  const box = e.target.closest("[data-pick]");
  if (!box) return;
  const wrap = box.closest("[data-pick-sid]");
  const sid = +wrap.dataset.pickSid;
  pvPick.set(sid, [...wrap.querySelectorAll("[data-pick]:checked")].map(b => b.dataset.pick));
  repreview(sid);
});
$("preview-body").addEventListener("click", async e => {
  const all = e.target.closest("[data-pick-all]");
  if (all) {
    const sid = +all.dataset.pickAll;
    const wrap = all.closest("[data-pick-sid]");
    wrap.querySelectorAll("[data-pick]").forEach(b => { b.checked = true; });
    pvPick.set(sid, [...wrap.querySelectorAll("[data-pick]")].map(b => b.dataset.pick));
    repreview(sid);
    return;
  }
  const go = e.target.closest("[data-pv-create]");
  if (!go || go.disabled) return;
  const sid = +go.dataset.pvCreate;
  const s = shipments.find(x => x.id === sid);
  const nos = pvPick.get(sid) || [];
  if (!nos.length) return;
  const ok = await confirmDialog(
    "Create in TMS?",
    `Create <strong>${nos.length}</strong> container${nos.length === 1 ? "" : "s"} of <strong>${esc(s ? s.itos_no : "")}</strong> in TMS` +
    ` (${esc(nos.join(", "))}). They get one File No. together; the other containers stay to be created later.` +
    (createEnabled ? "" : " <strong>Dry-run mode</strong>: nothing is created."),
    createEnabled ? "Create" : "Run dry run");
  if (!ok) return;
  go.disabled = true;
  const showNote = html => { const sec = pvSection(sid); const n = sec && sec.querySelector("[data-pv-note]"); if (n) n.innerHTML = html; };
  try {
    const r = await api(`${base}/create`, { method: "POST", body: { shipment_ids: [sid], containers: { [sid]: nos } } });
    if (r.queued.length) {
      closePreview();
      flash($("notice"), "ok", `Queued <strong>${nos.length}</strong> container${nos.length === 1 ? "" : "s"} of ${esc(s ? s.itos_no : "")}. A browser will open shortly.`);
      selected.delete(sid);
    } else {
      showNote("Not queued: " + (r.skipped.map(x => esc(x.reason)).join("; ") || "it could not be queued"));
      go.disabled = false;
    }
  } catch (err) {
    showNote(esc(err.message));
    go.disabled = false;
  }
  await refresh();
});
$("preview-close").addEventListener("click", closePreview);
$("preview-overlay").addEventListener("click", e => { if (e.target.id === "preview-overlay") closePreview(); });
document.addEventListener("keydown", e => { if (e.key === "Escape") closePreview(); });
