/* Documents: the attach panel, one drop box per document type.

Part of the customer page: views/client_page/index.html loads views/client_page/js/ files in order (state.js
   first, main.js last). They are plain scripts sharing one top-level scope, so a name declared in one file is used by
   the others. */
// ── documents: the attach panel (one drop box per type; the box a file lands in IS its classification) ──
const hasFiles = e => e.dataTransfer && [...(e.dataTransfer.types || [])].includes("Files");
// A file dropped outside a box must not make the browser open it.
window.addEventListener("dragover", e => e.preventDefault());
window.addEventListener("drop", e => e.preventDefault());
const attachShipment = () => shipments.find(x => x.id === attachSid);
const scopeTag = f => `<span class="ascope${f.containers && f.containers.length ? " own" : ""}" title="${
  f.containers && f.containers.length ? "Only for these containers' orders" : "For every order of the shipment"}">${
  esc(f.containers && f.containers.length ? f.containers.join(", ") : "All")}</span>`;
function renderAttach() {
  const s = attachShipment();
  if (!s) { closeAttach(); return; }
  $("attach-title").textContent = `Attach documents — ${s.itos_no}`;
  const open = openContainers(s);
  if (s.selectable && attachScope === undefined) {
    // 1. All or Separate?
    $("attach-sub").textContent = "Who are the documents for?";
    $("attach-bar").innerHTML = "";
    $("attach-grid").innerHTML = `<div class="scope-step">
        <button type="button" class="scope-opt" data-scope="all"><b>All</b>
          <small>The whole shipment — attached to every order, also of containers created later.</small></button>
        <button type="button" class="scope-opt" data-scope="sep"><b>Separate</b>
          <small>Only the containers you choose (for example their customs) — attached to those orders only.</small></button>
        ${s.files.length ? `<div class="scope-files"><h4>Attached now</h4>${s.files.map(f => `<div class="afile${f.missing ? " missing" : ""}">
            <span class="aname-static" title="${esc(f.name)}">${esc(f.doc_type)} · ${esc(f.name)}</span>${scopeTag(f)}
            <button type="button" class="ax" data-remove="${f.id}" title="Remove" aria-label="Remove ${esc(f.name)}">✕</button></div>`).join("")}</div>` : ""}
      </div>`;
    return;
  }
  if (s.selectable && attachScope === "choose") {
    // 2. Separate: which containers (only the ones not created yet)
    $("attach-sub").textContent = "Tick the containers these documents belong to, then Next.";
    $("attach-bar").innerHTML = "";
    $("attach-grid").innerHTML = `<div class="scope-step">
        <div class="scope-list">${open.map(c => `<label class="scope-c">
            <input type="checkbox" data-scope-c="${esc(c.container_no)}" ${attachPick.has(c.container_no) ? "checked" : ""} />
            <span class="mono">${esc(c.container_no)}</span><small>${esc(c.container_type || "")}</small></label>`).join("")}</div>
        ${s.containers.length > open.length ? `<div class="scope-hint">${s.containers.length - open.length} container(s) already created in TMS are not listed.</div>` : ""}
        <div class="scope-actions">
          <button type="button" class="btn btn-ghost" data-scope-back>Back</button>
          <button type="button" class="btn btn-primary" data-scope-next ${attachPick.size ? "" : "disabled"}>Next (${attachPick.size})</button>
        </div></div>`;
    return;
  }
  // 3. the drop boxes, for the chosen scope
  const scope = Array.isArray(attachScope) ? attachScope : null;
  $("attach-sub").textContent = s.selectable
    ? "Drop each document in the box of its type, or click a box to choose files. A box can hold several files."
    : "This shipment is already queued or created — its documents can no longer be changed.";
  const bar = s.selectable && open.length > 1 ? `<div class="scope-bar">Adding for: <b>${
    scope ? esc(scope.join(", ")) : "All containers"}</b> <button type="button" class="scope-change" data-scope-change>Change</button></div>` : "";
  $("attach-bar").innerHTML = bar;
  // the files of THIS scope only: All -> the shipment's All files; Separate -> the files of those containers
  const inScope = f => !s.selectable ? true : scope ? (f.containers || []).some(n => scope.includes(n))
    : !(f.containers || []).length;
  $("attach-grid").innerHTML = docTypes.map(t => {
    const fs = s.files.filter(f => f.doc_type === t.id && inScope(f));
    return `<section class="attach-type" data-type="${esc(t.id)}">
        <h3>${esc(t.label)} <span>${fs.length || ""}</span></h3>
        <div class="attach-zone${s.selectable ? " editable" : ""}" data-zone="${esc(t.id)}">
          ${fs.map(f => `<div class="afile${f.missing ? " missing" : ""}">
              <button type="button" class="aname" data-download="${f.id}" title="${esc(f.name)}${f.missing ? " — missing on the server, upload it again" : ""}">${esc(f.name)}</button>
              <span class="asize">${fmtSize(f.size)}</span>
              ${s.selectable ? `<button type="button" class="ax" data-remove="${f.id}" title="Remove" aria-label="Remove ${esc(f.name)}">✕</button>` : ""}
            </div>`).join("")}
          ${s.selectable ? `<div class="attach-hint">📎 Drop ${esc(t.label)} files here<br>or click to choose</div>` : (fs.length ? "" : '<div class="attach-hint">—</div>')}
        </div>
      </section>`;
  }).join("");
}
function openAttach(sid, containerNo) {
  attachSid = sid;
  const s = shipments.find(x => x.id === sid);
  attachPick.clear();
  if (containerNo && s && s.selectable && openContainers(s).some(c => c.container_no === containerNo)) {
    attachScope = [containerNo];                     // a container row's files: straight to that container
    attachPick.add(containerNo);
  } else {
    // only a shipment with more than one container still to create is asked All / Separate
    attachScope = s && s.selectable && openContainers(s).length > 1 ? undefined : null;
  }
  notice($("attach-error"), "", ""); renderAttach(); $("attach-overlay").classList.add("open");
}
function closeAttach() { attachSid = null; $("attach-overlay").classList.remove("open"); }
async function uploadFiles(sid, docType, files) {
  const zone = document.querySelector(`.attach-zone[data-zone="${docType}"]`);
  if (zone) zone.classList.add("uploading");
  notice($("attach-error"), "", "");
  const errors = [];
  for (const file of files) {
    const form = new FormData();
    form.append("file", file);
    form.append("doc_type", docType);
    form.append("containers", Array.isArray(attachScope) ? attachScope.join(",") : "");     // empty = All
    try {
      const res = await authFetch(`${base}/shipments/${sid}/files`, { method: "POST", body: form });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || `Upload failed (${res.status})`);
    } catch (e) { errors.push(`<strong>${esc(file.name)}</strong> — ${esc(e.message)}`); }
  }
  await refresh();                                   // re-draws the table and the panel
  if (errors.length) notice($("attach-error"), "err", errors.map(x => `<div>${x}</div>`).join(""));
}
$("attach-grid").addEventListener("dragover", e => {
  const zone = e.target.closest(".attach-zone.editable");
  if (!zone || !hasFiles(e)) return;
  e.preventDefault();
  e.dataTransfer.dropEffect = "copy";
  document.querySelectorAll(".attach-zone.drag-over").forEach(z => z !== zone && z.classList.remove("drag-over"));
  zone.classList.add("drag-over");
});
$("attach-grid").addEventListener("dragleave", e => {
  const zone = e.target.closest(".attach-zone");
  if (zone && !zone.contains(e.relatedTarget)) zone.classList.remove("drag-over");
});
$("attach-grid").addEventListener("drop", e => {
  const zone = e.target.closest(".attach-zone.editable");
  document.querySelectorAll(".attach-zone.drag-over").forEach(z => z.classList.remove("drag-over"));
  if (!zone || !hasFiles(e)) return;
  e.preventDefault();
  e.stopPropagation();
  const files = [...e.dataTransfer.files];
  if (files.length) uploadFiles(attachSid, zone.dataset.zone, files);
});
let browseType = null;
$("attach-bar").addEventListener("click", e => {
  if (e.target.closest("[data-scope-change]")) { attachScope = undefined; renderAttach(); }
});
$("attach-grid").addEventListener("change", e => {
  const c = e.target.closest("[data-scope-c]");
  if (!c) return;
  if (c.checked) attachPick.add(c.dataset.scopeC); else attachPick.delete(c.dataset.scopeC);
  const next = $("attach-grid").querySelector("[data-scope-next]");
  if (next) { next.disabled = !attachPick.size; next.textContent = `Next (${attachPick.size})`; }
});
$("attach-grid").addEventListener("click", e => {
  const pick = e.target.closest("[data-scope]");
  if (pick) { attachScope = pick.dataset.scope === "all" ? null : "choose"; renderAttach(); return; }
  if (e.target.closest("[data-scope-back]")) { attachScope = undefined; renderAttach(); return; }
  if (e.target.closest("[data-scope-next]")) {
    const s = attachShipment();
    attachScope = s ? s.containers.map(c => c.container_no).filter(n => attachPick.has(n)) : [...attachPick];
    renderAttach(); return;
  }
  if (e.target.closest("[data-scope-change]")) { attachScope = undefined; renderAttach(); }
});
$("attach-grid").addEventListener("click", async e => {
  const dl = e.target.closest("[data-download]");
  const rm = e.target.closest("[data-remove]");
  const zone = e.target.closest(".attach-zone.editable");
  const s = attachShipment();
  if (dl) {
    try {
      const res = await authFetch(`${base}/shipments/${s.id}/files/${dl.dataset.download}`);
      if (!res.ok) throw new Error("The file is not available.");
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement("a");
      a.href = url; a.download = (s.files.find(f => f.id === +dl.dataset.download) || {}).name || "file";
      document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
    } catch (err) { notice($("attach-error"), "err", esc(err.message)); }
  } else if (rm) {
    const f = s.files.find(x => x.id === +rm.dataset.remove);
    if (!f) return;      // removed straight away: the ✕ is the confirmation
    try { await api(`${base}/shipments/${s.id}/files/${f.id}`, { method: "DELETE" }); }
    catch (err) { notice($("attach-error"), "err", esc(err.message)); }
    await refresh();
  } else if (zone) {
    browseType = zone.dataset.zone;
    $("attach-input").value = "";
    $("attach-input").click();
  }
});
$("attach-input").addEventListener("change", e => {
  if (e.target.files.length && attachSid && browseType) uploadFiles(attachSid, browseType, [...e.target.files]);
});
$("attach-close").addEventListener("click", closeAttach);
$("attach-overlay").addEventListener("click", e => { if (e.target.id === "attach-overlay") closeAttach(); });
document.addEventListener("keydown", e => { if (e.key === "Escape" && attachSid) closeAttach(); });
