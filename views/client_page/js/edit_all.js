/* Edit all: a shipment's and its containers' values typed by a user (kept over later syncs).

Part of the customer page: views/client_page/index.html loads views/client_page/js/ files in order (state.js
   first, main.js last). They are plain scripts sharing one top-level scope, so a name declared in one file is used by
   the others. */
// ── Edit all: the shipment's and its containers' values, typed by a user (kept over later syncs) ──
let editSid = null;
function closeEditAll() { editSid = null; $("editall-overlay").classList.remove("open"); }
const edNote = e => e && e.source ? `<span class="ed-note" title="${esc(`Typed by ${e.by || "a user"}`)}">Source: ${esc(e.source)}</span>` : "";
async function openEditAll(sid) {
  editSid = sid;
  notice($("editall-error"), "", "");
  $("editall-body").innerHTML = '<div class="pv-loading">Loading…</div>';
  $("editall-overlay").classList.add("open");
  let f;
  try { f = await api(`${base}/shipments/${sid}/edit`); }
  catch (e) { $("editall-body").innerHTML = ""; notice($("editall-error"), "err", esc(e.message)); return; }
  if (editSid !== sid) return;
  $("editall-title").textContent = `Edit all values — ${f.shipment}`;
  const ro = !f.editable;
  // the depot (Lines) columns stay folded unless a container already has a depot value of its own
  const isMore = x => x.column.startsWith("depot_");
  const moreOpen = f.containers.some(c => f.container_fields.some(x => isMore(x) && (c.values[x.column] || c.edited[x.column])));
  if (ro) notice($("editall-error"), "warn", "This shipment is queued, running or fully created — it can no longer be edited.");
  const input = (col, kind, val, extra = "") => `<input type="text" data-col="${esc(col)}" data-kind="${esc(kind)}" data-orig="${esc(val)}" value="${esc(val)}"
      ${kind === "date" ? 'inputmode="numeric" maxlength="10"' : ""}
      class="${kind === "date" || kind === "number" || kind === "upper" ? "mono" : ""}" ${kind === "date" && !/placeholder=/.test(extra) ? 'placeholder="dd/mm/yyyy"' : ""}
      ${ro ? "disabled" : ""} ${extra} />`;
  $("editall-body").innerHTML = `
      <div class="ea-sec">Shipment <small>used by every container still to create</small></div>
      <div class="ea-grid">${f.shipment_fields.map(x => `<label class="ea-field${x.edited ? " edited" : ""}">
          <span>${esc(x.label)}</span>${input(x.column, x.kind, x.value)}${edNote(x.edited)}</label>`).join("")}</div>
      <div class="ea-sec">Containers <small>a value typed here is for that container only; an empty field uses the shipment's
        value above (shown greyed) · container numbers cannot be changed · created containers are locked</small></div>
      <button type="button" class="ea-more-btn" id="ea-more">${moreOpen ? "Hide the depot columns ◂" : "More: depot (Lines) columns ▸"}</button>
      <div class="pv-scroll"><table class="pv-grid-table ea-table${moreOpen ? " show-more" : ""}" id="ea-table">
        <thead><tr><th>Container No.</th>${f.container_fields.map(x => `<th class="${isMore(x) ? "ea-more" : ""}">${esc(x.label)}</th>`).join("")}</tr></thead>
        <tbody>${f.containers.map(c => `<tr data-cno="${esc(c.container_no)}" class="${c.created ? "ea-done" : ""}">
          <td class="mono">${esc(c.container_no)}${c.created ? `<div class="ea-tms">TMS ${esc(c.tms_order_no)}</div>` : ""}</td>
          ${f.container_fields.map(x => `<td class="${c.edited[x.column] ? "edited" : ""}${isMore(x) ? " ea-more" : ""}">${
          c.created ? `<span class="mono">${esc(c.values[x.column] || "—")}</span>`
                    : input(x.column, x.kind, c.values[x.column] || "", [
                        c.edited[x.column] && c.edited[x.column].source ? `title="${esc("Source: " + c.edited[x.column].source)}"` : "",
                        x.inherits ? `data-inherits="${esc(x.inherits)}" placeholder="${esc(x.inherits)}"` : ""].join(" "))}</td>`).join("")}
        </tr>`).join("")}</tbody></table></div>`;
  $("editall-save").disabled = ro;
  $("editall-reset").disabled = ro || !f.has_edits;
  $("ea-more").addEventListener("click", () => {
    const open = $("ea-table").classList.toggle("show-more");
    $("ea-more").textContent = open ? "Hide the depot columns ◂" : "More: depot (Lines) columns ▸";
  });
  // In Booked follows Out Booked (they are the same date) until someone types In Booked itself
  const link = scope => {
    const outB = scope.querySelector('input[data-col="depot_out_date"]');
    const inB = scope.querySelector('input[data-col="depot_in_date"]');
    if (!outB || !inB) return;
    let follows = !inB.value || inB.value === outB.value;
    inB.addEventListener("datefmt", () => { follows = inB.value === outB.value; });
    outB.addEventListener("datefmt", () => { if (follows) inB.value = outB.value; });
  };
  link($("editall-body").querySelector(".ea-grid"));
  $("editall-body").querySelectorAll("tr[data-cno]").forEach(link);
}
async function saveEditAll(reset) {
  const sid = editSid;
  if (!sid) return;
  let body = { reset: true };
  if (!reset) {
    body = { shipment: {}, containers: {} };
    $("editall-body").querySelectorAll(".ea-grid input[data-col]").forEach(i => {
      if (i.value.trim() !== i.dataset.orig.trim()) body.shipment[i.dataset.col] = i.value.trim();
    });
    $("editall-body").querySelectorAll("tr[data-cno]").forEach(tr => {
      const ch = {};
      tr.querySelectorAll("input[data-col]").forEach(i => { if (i.value.trim() !== i.dataset.orig.trim()) ch[i.dataset.col] = i.value.trim(); });
      if (Object.keys(ch).length) body.containers[tr.dataset.cno] = ch;
    });
    if (!Object.keys(body.shipment).length && !Object.keys(body.containers).length) { closeEditAll(); return; }
  } else {
    const ok = await confirmDialog("Reset to source?", "Every value typed for this shipment is forgotten and the source's values are used again.", "Reset");
    if (!ok) return;
  }
  $("editall-save").disabled = $("editall-reset").disabled = true;
  try {
    const r = await api(`${base}/shipments/${sid}/edit`, { method: "POST", body });
    closeEditAll();
    const left = r.problems && r.problems.length
      ? ` <div>Still needed before Create: ${esc(r.problems.join("; "))}</div>` : " Check with Preview, then Create.";
    flash($("notice"), r.problems && r.problems.length ? "warn" : "ok",
      (reset ? `Back to the source's values (${r.changed}).` : `Saved ${r.changed} value${r.changed === 1 ? "" : "s"}.`) + left,
      r.problems && r.problems.length ? 15000 : 8000);
    await refresh();
  } catch (e) {
    notice($("editall-error"), "err", esc(e.message));
    $("editall-save").disabled = false;
    $("editall-reset").disabled = false;
  }
}
// a date field: digits only, the slashes come by themselves (22 -> 22/, 2212 -> 22/12/, 22122026 -> 22/12/2026)
$("editall-body").addEventListener("input", e => {
  const i = e.target.closest('input[data-kind="date"]');
  if (!i) return;
  const deleting = (e.inputType || "").startsWith("delete");
  const d = i.value.replace(/\D/g, "").slice(0, 8);
  let v = d;
  if (d.length >= 2) v = d.slice(0, 2) + "/" + d.slice(2);
  if (d.length >= 4) v = d.slice(0, 2) + "/" + d.slice(2, 4) + "/" + d.slice(4);
  if (deleting && v.endsWith("/")) v = v.slice(0, -1);     // Backspace removes the slash, it does not come back
  i.value = v;
  i.dispatchEvent(new Event("datefmt"));                    // the formatted value is ready (In Booked follows it)
});
$("editall-close").addEventListener("click", closeEditAll);
$("editall-cancel").addEventListener("click", closeEditAll);
$("editall-save").addEventListener("click", () => saveEditAll(false));
$("editall-reset").addEventListener("click", () => saveEditAll(true));
$("editall-overlay").addEventListener("click", e => { if (e.target.id === "editall-overlay") closeEditAll(); });
document.addEventListener("keydown", e => { if (e.key === "Escape" && editSid) closeEditAll(); });
