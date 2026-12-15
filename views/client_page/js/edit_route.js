/* Edit: the customer no. / trade lane of the selected shipments.

Part of the customer page: views/client_page/index.html loads views/client_page/js/ files in order (state.js
   first, main.js last). They are plain scripts sharing one top-level scope, so a name declared in one file is used by
   the others. */
// ── Edit: customer no. / trade lane of the selected shipments ──
const OTHER = "__other", KEEP = "__keep";
let intrisStart = "";                // the Intris no. the Edit dialog opened with (sent only when changed)
function closeRoute() { $("route-overlay").classList.remove("open"); }
const routeTargets = () => shipments.filter(s => selected.has(s.id));
function openRoute() {
  const picked = routeTargets();
  if (!picked.length) return;
  const editable = picked.filter(s => s.selectable);
  const first = editable[0] || picked[0];
  const same = k => editable.every(s => s[k] === first[k]);
  const curC = same("customer_no") ? first.customer_no || "" : "";
  const curL = same("tradelane_no") ? first.tradelane_no || "" : "";
  const known = laneChoices.findIndex(p => p.customer_no === curC && p.tradelane_no === curL);
  const sameIntris = same("intris_no");
  intrisStart = sameIntris ? first.intris_no || "" : "";
  $("route-sub").textContent = `${picked.length} shipment${picked.length === 1 ? "" : "s"} selected` +
    (editable.length < picked.length ? ` — ${picked.length - editable.length} already queued or created, left as they are` : "") +
    ". Saved on the shipment, never overwritten by a sync.";
  notice($("route-error"), "", "");
  $("route-body").innerHTML = `
      <div class="route-typed route-intris">
        <label>Intris no.<input type="text" id="route-intris" maxlength="120" class="mono" autocomplete="off"
          value="${esc(intrisStart)}" placeholder="${sameIntris ? "" : "different values: leave empty to keep them"}" /></label>
      </div>
      <div class="route-sec">Customer no. / trade lane <small>Preview and Create use it instead of the Admin rule</small></div>
      <div class="route-list">
        <label class="route-opt route-keep">
          <input type="radio" name="route-pick" value="${KEEP}" checked />
          <span>Keep as it is</span><small>${esc(same("customer_no") && same("tradelane_no") ? `${curC || "—"} / ${curL || "—"}` : "different values")}</small></label>
        ${laneChoices.map((p, i) => `<label class="route-opt">
          <input type="radio" name="route-pick" value="${i}" />
          <span class="mono">${esc(p.customer_no || "—")}</span><span class="mono">${esc(p.tradelane_no)}</span>
          <small>${esc(p.rule)}</small></label>`).join("") ||
        '<div class="pv-none">No customer no. / trade lane is set up for this client in Admin yet — type one below.</div>'}
        <label class="route-opt route-other">
          <input type="radio" name="route-pick" value="${OTHER}" />
          <span>Type another</span><small>a pair that is not in the list</small></label>
      </div>
      <div class="route-typed" id="route-typed">
        <label>Customer no.<input type="text" id="route-customer" maxlength="60" class="mono" placeholder="K0014043" value="${esc(known < 0 ? curC : "")}" /></label>
        <label>Trade lane<input type="text" id="route-lane" maxlength="60" class="mono" placeholder="TLVMT25-100245" value="${esc(known < 0 ? curL : "")}" /></label>
      </div>
      ${picked.length === 1 && editable.length === 1 ? `<button type="button" class="route-editall" id="route-editall">
        <b>✎ Edit all values</b><small>dates, depots, goods, quantities … when the source is not up to date yet</small></button>` : ""}`;
  const ea = $("route-editall");
  if (ea) ea.addEventListener("click", () => { closeRoute(); openEditAll(editable[0].id); });
  const sync = () => {
    const other = ($("route-body").querySelector('input[name="route-pick"]:checked') || {}).value === OTHER;
    $("route-typed").classList.toggle("off", !other);
    $("route-customer").disabled = $("route-lane").disabled = !other;
  };
  $("route-body").querySelectorAll('input[name="route-pick"]').forEach(r => r.addEventListener("change", () => {
    sync();
    if (r.value === OTHER) $("route-customer").focus();
  }));
  sync();
  $("route-reset").disabled = !editable.some(s => s.route_edited);
  $("route-save").disabled = !editable.length;
  $("route-overlay").classList.add("open");
}
async function saveRoute(reset) {
  const ids = routeTargets().filter(s => s.selectable).map(s => s.id);
  let body = { shipment_ids: ids, reset: true };
  if (!reset) {
    body = { shipment_ids: ids };
    const intris = $("route-intris").value.trim();
    if (intris !== intrisStart) body.intris_no = intris;
    const pick = ($("route-body").querySelector('input[name="route-pick"]:checked') || {}).value;
    if (pick !== undefined && pick !== KEEP) {
      const p = pick === OTHER
        ? { customer_no: $("route-customer").value.trim(), tradelane_no: $("route-lane").value.trim() }
        : laneChoices[+pick];
      if (!p.tradelane_no) { notice($("route-error"), "err", "The trade lane is needed."); return; }
      body.customer_no = p.customer_no;
      body.tradelane_no = p.tradelane_no;
    }
    if (!("intris_no" in body) && !("tradelane_no" in body)) { closeRoute(); return; }      // nothing changed
  }
  $("route-save").disabled = $("route-reset").disabled = true;
  try {
    const r = await api(`${base}/route`, { method: "POST", body });
    closeRoute();
    notice($("notice"), "ok", reset ? `${r.changed} shipment(s) back to the Admin rule.`
      : `Saved on ${r.changed} shipment(s).` + ("tradelane_no" in body ? " Check with Preview, then Create." : ""));
    await refresh();
  } catch (e) {
    notice($("route-error"), "err", esc(e.message));
    $("route-save").disabled = false;
    $("route-reset").disabled = false;
  }
}

// the Edit dialog's buttons
$("edit-btn").addEventListener("click", openRoute);
$("route-close").addEventListener("click", closeRoute);
$("route-cancel").addEventListener("click", closeRoute);
$("route-save").addEventListener("click", () => saveRoute(false));
$("route-reset").addEventListener("click", () => saveRoute(true));
$("route-overlay").addEventListener("click", e => { if (e.target.id === "route-overlay") closeRoute(); });
document.addEventListener("keydown", e => { if (e.key === "Escape") closeRoute(); });
