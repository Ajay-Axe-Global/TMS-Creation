/* Notices, the month filter, the shipment table (render) and loading / live refresh from /data.

Part of the customer page: views/client_page/index.html loads views/client_page/js/ files in order (state.js
   first, main.js last). They are plain scripts sharing one top-level scope, so a name declared in one file is used by
   the others. */
// ── notices ──
function notice(el, kind, html) {
  clearTimeout(el._hide);
  el.className = `notice ${kind}${html ? " show" : ""}`;
  el.innerHTML = html || "";
}
// A result message (sync, create) that closes by itself after `ms`. It stays while the mouse is on it or its
// notes are opened, and closes a few seconds after the mouse leaves.
function flash(el, kind, html, ms = 8000) {
  notice(el, kind, html);
  const arm = t => { clearTimeout(el._hide); el._hide = setTimeout(() => {
    if (el.matches(":hover") || el.querySelector("details[open]")) return arm(3000);
    notice(el, "", "");
  }, t); };
  arm(ms);
  el.onmouseleave = () => { if (el.classList.contains("show")) arm(3000); };
}

// ── rendering ──
// ── month filter: by ATA. A shipment without an ATA counts as the current month and sorts last. ──
const MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];
const today = new Date();
let monthSel = today.getMonth() + 1;           // 0 = ALL; the page opens on the current month
let yearSel = today.getFullYear();
// oldest ATA first (28/10 after 26/10); no ATA last; ITOS breaks ties
const sortByAta = list => list.slice().sort((a, b) =>
  (!a.ata_date - !b.ata_date) || (a.ata_date || "").localeCompare(b.ata_date || "") ||
  String(a.itos_no || "").localeCompare(String(b.itos_no || ""), undefined, { numeric: true }));

// The server sends only the chosen month (or the search's matches, from every month): a month or a search change
// asks it again. `years` = the years that have shipments, from the server.
let years = [];
const query = () => {
  const q = $("search-input").value.trim();
  if (q) return `?q=${encodeURIComponent(q)}`;
  return `?month=${monthSel ? `${yearSel}-${String(monthSel).padStart(2, "0")}` : "all"}`;
};
$("month-select").innerHTML = ["ALL", ...MONTHS].map((m, i) => `<option value="${i}">${m}</option>`).join("");
$("month-select").addEventListener("change", e => { monthSel = +e.target.value; reload(); });
$("year-select").addEventListener("change", e => { yearSel = +e.target.value; reload(); });
function renderMonthBar() {
  // the years that have shipments (+ this year); rebuilt only when they change, so an open list is not closed
  const yearList = [...new Set([today.getFullYear(), yearSel, ...years])].sort();
  const ysel = $("year-select");
  if (ysel.dataset.years !== yearList.join()) {
    ysel.innerHTML = yearList.map(y => `<option value="${y}">${y}</option>`).join("");
    ysel.dataset.years = yearList.join();
  }
  ysel.value = yearSel;
  ysel.disabled = !monthSel;                    // ALL shows every year
  $("month-select").value = monthSel;
}

// The server already chose the shipments (the month, or a search over every month — a shipment stays whole if any
// of its rows match, so the ITOS group keeps its context); here they are only put in order.
function filtered() {
  return sortByAta(shipments);
}

// One button opens the attach panel; a chip per document type shows what is already attached.
const chipsOf = files => {
  const byType = {};
  files.forEach(f => { (byType[f.doc_type] = byType[f.doc_type] || []).push(f); });
  return Object.entries(byType).map(([t, fs]) =>
    `<span class="ftype${fs.some(f => f.missing) ? " missing" : ""}">${esc(t)} <b>${fs.length}</b></span>`).join("");
};
const ownFiles = (s, c) => c ? s.files.filter(f => (f.containers || []).includes(c.container_no)) : [];
// The shipment's row: the files for every container (closed: every file of the BL). An open container row: the
// files of that container only — a click opens the panel on that container.
function filesCell(s, c, first, openRows) {
  if (!first) {
    const own = ownFiles(s, c);
    if (!own.length && !(s.selectable && c && !c.tms_order_no)) return blank("Files");
    return `<td data-label="Files"><button type="button" class="attach-btn own${own.length ? " has-files" : ""}" data-attach="${s.id}"
        data-attach-c="${esc(c.container_no)}" title="Documents of ${esc(c.container_no)} only">${own.length ? chipsOf(own) : "📎 Add"}</button></td>`;
  }
  const shown = openRows ? s.files.filter(f => !(f.containers || []).length) : s.files;
  const own = openRows ? ownFiles(s, c) : [];
  if (!s.selectable && !s.files.length) return `<td data-label="Files"><span class="empty-cell">—</span></td>`;
  return `<td data-label="Files"><div class="files-wrap"><button type="button" class="attach-btn${shown.length ? " has-files" : ""}" data-attach="${s.id}"
      title="${s.selectable ? (openRows ? "Documents for all containers" : "Attach documents") : "View the attached documents"}">${
    shown.length ? chipsOf(shown) : "📎 Attach"}</button>${own.length ? `<button type="button" class="attach-btn own has-files"
      data-attach="${s.id}" data-attach-c="${esc(c.container_no)}" title="Documents of ${esc(c.container_no)} only">${chipsOf(own)}</button>` : ""}</div></td>`;
}

// The container's TMS order number. While a run is still going, the number of the order it created FIRST is
// already known (saved the moment TMS showed it) — it belongs to the first container, so it is shown there at
// once, dimmed, instead of only appearing when the whole shipment is finished.
function tmsCell(s, c, i) {
  if (c && c.tms_order_no) return cell("TMS", c.tms_order_no, "mono");
  const early = c && i === 0 && s.tms_first_order_no && !s.containers.some(x => x.tms_order_no);
  if (early) return `<td class="mono pending-no" data-label="TMS" title="Created in TMS — the run is still filling it in">${esc(s.tms_first_order_no)}</td>`;
  return cell("TMS", null, "mono");
}

// Number of containers; a shipment with several gets an arrow that opens / closes its container rows.
function countCell(s, multi, open) {
  const n = s.containers.length;
  if (!multi) return `<td class="count-cell" data-label="Count">${n}</td>`;
  return `<td class="count-cell" data-label="Count"><button type="button" class="expander${open ? " open" : ""}" data-toggle="${s.id}"
      aria-expanded="${open}" title="${open ? "Hide" : "Show"} the ${n} containers" aria-label="${open ? "Hide" : "Show"} the ${n} containers of ${esc(s.itos_no)}">
      <span class="count-n">${n}</span><svg viewBox="0 0 10 6" width="10" height="6" aria-hidden="true"><path d="M1 1l4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></button></td>`;
}

// A created shipment with something to double-check gets a small amber marker on its badge instead of red text;
// clicking the marker shows the note. Real failures keep their message under the badge.
let noteOpen = null;                         // the shipment whose note is open (kept across the 2.5 s refresh)
const notePop = document.createElement("div");
notePop.className = "status-pop";
notePop.hidden = true;
notePop.setAttribute("role", "dialog");
document.body.appendChild(notePop);
function placeNote() {
  const dot = noteOpen !== null && document.querySelector(`[data-note="${noteOpen}"]`);
  const ship = dot && shipments.find(x => x.id === noteOpen);
  if (!dot || !ship || !ship.tms_error) { notePop.hidden = true; return; }
  notePop.textContent = ship.tms_error;
  notePop.hidden = false;
  const r = dot.getBoundingClientRect(), w = notePop.offsetWidth, h = notePop.offsetHeight;
  let left = Math.min(Math.max(8, r.right - w), window.innerWidth - w - 8);
  let top = r.bottom + 8;
  if (top + h > window.innerHeight - 8) top = Math.max(8, r.top - h - 8);   // no room below: open upwards
  notePop.style.left = left + "px";
  notePop.style.top = top + "px";
}
function statusCell(s) {
  if (s.tms_status === "not_started") return `<td class="status-col" data-label="Status"><span class="empty-cell">—</span></td>`;
  const label = s.tms_status === "partial" ? `Partly created ${s.created_count} / ${s.containers.length}`
    : (STATUS_LABEL[s.tms_status] || s.tms_status);
  if ((s.tms_status === "done" || s.tms_status === "partial") && s.tms_error) {
    const open = noteOpen === s.id;
    return `<td class="status-col" data-label="Status"><span class="status-wrap">
        <span class="status-badge ${s.tms_status}">${esc(label)}</span>
        <button type="button" class="status-dot" data-note="${s.id}" aria-expanded="${open}" title="Show the note" aria-label="Show the note"></button></span></td>`;
  }
  let note = "";
  if (s.activity && s.activity.message && (s.tms_status === "queued" || s.tms_status === "running"))
    note = `<div class="status-note">${esc(s.activity.message)}</div>`;
  else if (s.tms_error)
    note = `<div class="status-note ${s.tms_status === "dry_run" ? "" : "err"}">${esc(s.tms_error)}</div>`;
  const part = s.created_count && s.tms_status !== "done" && s.tms_status !== "partial"
    ? `<div class="status-note">${s.created_count} of ${s.containers.length} containers created earlier</div>` : "";
  return `<td class="status-col" data-label="Status"><span class="status-badge ${s.tms_status}">${esc(label)}</span>${note}${part}</td>`;
}

// The screen recording(s) of this shipment's runs: a play icon (a retried shipment has one per run, picked in the player).
function videoCell(s) {
  const n = (s.videos || []).length;
  if (!n) return `<td class="video-col" data-label="Video"><span class="empty-cell">—</span></td>`;
  return `<td class="video-col" data-label="Video"><button type="button" class="video-btn" data-video="${s.id}"
      title="Watch what the browser did for ${esc(s.itos_no)}" aria-label="Watch the recording of ${esc(s.itos_no)}">
      <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor" aria-hidden="true"><path d="M8 5v14l11-7z"/></svg>${n > 1 ? `<span class="video-n">${n}</span>` : ""}</button></td>`;
}
function openVideo(sid) {
  const s = shipments.find(x => x.id === sid);
  if (!s || !(s.videos || []).length) return;
  const when = iso => iso ? new Date(iso + "Z").toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
  const last = s.videos[s.videos.length - 1];
  VideoPlayer.open({
    title: `Recording — ${s.itos_no}`,
    sub: last.expires_at ? `Deleted automatically on ${when(last.expires_at)}` : "Kept until an administrator deletes it",
    items: s.videos.map((v, i) => ({
      label: `Run ${i + 1} · ${when(v.created_at)} · ${fmtSize(v.size)}${v.cut_short ? " · cut short" : ""}${v.part > 1 ? ` · page ${v.part}` : ""}`,
      url: `${base}/shipments/${s.id}/videos/${v.id}`,
    })),
  });
}
function render() {
  renderMonthBar();
  const shown = filtered();
  // Only selectable shipments can stay selected (one that just queued is no longer).
  for (const id of [...selected]) {
    const s = shipments.find(x => x.id === id);
    if (!s || !s.selectable) selected.delete(id);
  }

  let n = 0, containers = 0;
  // Values the source gives each container of a BL separately: the container's own, else the shipment's. A value
  // that is the container's own is bright; one it shares with the shipment is dimmed on the continuation rows.
  const per = (c, s, k) => c ? c[k] : s[k];
  // ITOS: each container of a BL can have its own. A folded BL shows the first and "+n" for the others (all of them
  // on hover); an open BL shows each container's own — bright when it is not the shipment's (first) one.
  const itosCell = (s, c, folded) => {
    const all = [...new Set(s.containers.map(x => x.itos_no).filter(Boolean))];
    if (folded && all.length > 1)
      return `<td class="mono nowrap" data-label="ITOS" title="${esc(all.join(", "))}">${esc(all[0])} <span class="itos-more">+${all.length - 1}</span></td>`;
    const v = (c && c.itos_no) || s.itos_no;
    return cell("ITOS", v, v && v !== s.itos_no ? "mono nowrap" : "mono ship nowrap");
  };
  const cls = (c, k, base) => c && c.own && c.own.includes(k) ? base : (base + " ship").trim();
  $("rows").innerHTML = shown.map(s => {
    const all = s.containers.length ? s.containers : [null];    // a shipment with no containers still shows
    containers += s.containers.length;
    const multi = all.length > 1, open = multi && expanded.has(s.id);
    const rows = open || !multi ? all : all.slice(0, 1);        // closed: just the shipment's first row
    return rows.map((c, i) => {
      n++;
      const first = i === 0;
      // the ✎ of a value a user typed: the container's own edit, else the shipment's
      const m = f => (c && c.edited && c.edited[f]) || (s.edited && s.edited[f]) || null;
      return `<tr class="${first ? "group-start" : "cont"}${selected.has(s.id) ? " selected" : ""}" data-sid="${s.id}">
          ${first
          ? `<td class="checkbox-cell" data-label="Select"><input type="checkbox" class="row-checkbox" data-id="${s.id}" ${selected.has(s.id) ? "checked" : ""} ${s.selectable ? "" : "disabled"} aria-label="Select ${esc(s.itos_no)}" /></td>`
          : blank("Select")}
          <td class="num-cell" data-label="S.No">${edDot(s, c, first, multi && !open)}${n}</td>
          ${routeCell("Customer No", s.customer_no, s.route_customer_own, s)}
          ${routeCell("Trade Lane", s.tradelane_no, s.route_lane_own, s)}
          ${itosCell(s, c, multi && !open)}
          ${cell("Intris No", s.intris_no, "mono ship nowrap")}
          ${cell("Product", per(c, s, "product"), cls(c, "product", "nowrap"))}
          ${cell("Client Ref", per(c, s, "client_ref"), cls(c, "client_ref", ""), m("client_ref"))}
          ${cell("TMS Customer Ref", per(c, s, "tms_customer_ref"), cls(c, "tms_customer_ref", "nowrap"), m("tms_customer_ref"))}
          ${cell("Forwarder", per(c, s, "forwarder"), cls(c, "forwarder", "nowrap"), m("forwarder"))}
          ${cell("ATA", fmtDate(per(c, s, "ata_date")), cls(c, "depot_out_from", "mono nowrap"), m("depot_out_from"))}
          ${cell("Carrier", per(c, s, "carrier"), cls(c, "carrier", ""), m("carrier"))}
          ${first ? countCell(s, multi, open) : blank("Count")}
          ${cell("Container No", c && c.container_no, "mono")}
          ${cell("Type", c && c.container_type, m("container_type"))}
          ${cell("Seal", c && c.seal_no, "mono", m("seal_no"))}
          ${cell("Vessel", per(c, s, "vessel_name"), cls(c, "vessel_name", "nowrap"), m("vessel_name"))}
          ${cell("BL", s.bl_number, "mono ship")}
          ${cell("File No", c && (open || !multi) ? c.tms_file_no : s.tms_file_no, "mono")}
          ${tmsCell(s, c, i)}
          ${filesCell(s, c, first, multi && open)}
          ${cell("Depot Out From", fmtDate(per(c, s, "depot_out_from")), cls(c, "depot_out_from", "mono nowrap"), m("depot_out_from"))}
          ${cell("VGM Closing", fmtDate(per(c, s, "vgm_closing_date")), cls(c, "vgm_closing_date", "mono nowrap"), m("vgm_closing_date"))}
          ${cell("Depot Out", c ? c.depot_out : s.depot_out, c && c.depot_out_own ? "mono nowrap" : "mono ship nowrap", m("depot_out_address"))}
          ${cell("Out Ref", per(c, s, "depot_out_reference"), cls(c, "depot_out_reference", "nowrap"), m("depot_out_reference"))}
          ${cell("Out Booked", fmtDate(per(c, s, "depot_out_date")), cls(c, "depot_out_date", "mono nowrap"), m("depot_out_date"))}
          ${cell("Depot In", c ? c.depot_in : s.depot_in, c && c.depot_in_own ? "mono nowrap" : "mono ship nowrap", m("depot_in_address"))}
          ${cell("In Ref", c ? c.depot_in_reference : s.depot_in_reference, c && c.depot_in_reference_own ? "nowrap" : "ship nowrap", m("depot_in_reference"))}
          ${cell("In Booked", fmtDate(per(c, s, "depot_in_date")), cls(c, "depot_in_date", "mono nowrap"), m("depot_in_date"))}
          ${cell("Goods", c && c.goods, "mono nowrap", m("goods"))}
          ${cell("Qty", c && c.qty, "num", m("qty"))}
          ${cell("Weight", c && c.gross_weight, "num", m("gross_weight"))}
          ${cell("Remarks", per(c, s, "remarks"), cls(c, "remarks", "nowrap"), m("remarks"))}
          ${first ? statusCell(s) : '<td class="status-col blank" data-label="Status"></td>'}
          ${first ? videoCell(s) : '<td class="video-col blank" data-label="Video"></td>'}
        </tr>`;
    }).join("");
  }).join("");
  placeNote();

  $("counts").textContent = `${shown.length} shipment${shown.length === 1 ? "" : "s"} · ${containers} container${containers === 1 ? "" : "s"}`;
  const empty = $("empty");
  empty.style.display = shown.length ? "none" : "block";
  empty.textContent = $("search-input").value.trim() ? "No shipments match your search."
    : monthSel ? "No shipments in this month — pick another month, or ALL."
    : "No shipments for this client yet.";

  const selectable = shown.filter(s => s.selectable);
  const picked = selectable.filter(s => selected.has(s.id)).length;
  const all = $("select-all");
  all.checked = selectable.length > 0 && picked === selectable.length;
  all.indeterminate = picked > 0 && picked < selectable.length;
  all.disabled = selectable.length === 0;
  $("create-btn").disabled = selected.size === 0 || !me.tms_login || !flowReady;
  $("create-btn").title = flowReady ? "" : "No TMS order flow for this customer yet";
  $("create-btn").textContent = selected.size ? `Create (${selected.size})` : "Create";
  $("edit-btn").disabled = selected.size === 0;
  $("edit-btn").textContent = selected.size ? `Edit (${selected.size})` : "Edit";
  $("preview-btn").disabled = selected.size === 0 || !flowReady;
  $("preview-btn").textContent = selected.size ? `Preview (${selected.size})` : "Preview";

  // The phone call: the one moment the user must act, so it is never buried in a row.
  // (from the server, over every month: the call shows even while another month is on screen)
  const calling = myCalls.includes("calling");
  const failedCall = myCalls.includes("call_failed");
  notice($("call-banner"), calling ? "warn" : failedCall ? "warn" : "",
    calling ? "📞 <strong>TMS is calling your phone</strong> — answer it and press <strong>#</strong>."
    : failedCall ? "📞 The call was not answered — trying again. Please answer and press <strong>#</strong>." : "");

  if (!flowReady) notice($("notice"), "warn", "There is no TMS order flow for this customer yet, so you can view and sync its shipments but not create them. Ask an administrator.");
  else if (!me.tms_login) notice($("notice"), "err", "No TMS login is set for your account — ask an administrator to add it before creating.");

  // Keep the table live. While anything is in flight (in any month: the server counts them) every 2.5 s; otherwise
  // every IDLE_POLL_MS, so what other users, an admin or a source sync changed shows up without a page refresh.
  // A hidden tab does not ask; it catches up the moment it is shown again (visibilitychange below).
  clearTimeout(pollTimer);
  const busy = activeJobs > 0 || shipments.some(s => s.tms_status === "queued" || s.tms_status === "running");
  if (!document.hidden) pollTimer = setTimeout(refresh, busy ? 2500 : IDLE_POLL_MS);
}
const IDLE_POLL_MS = 15000;
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });

// Ask the server for what is shown now. Only the answer to the LATEST request is used, so a slow answer for a
// month the user already left never overwrites the one they are looking at.
let activeJobs = 0, myCalls = [], reqSeq = 0;
function take(data) {
  shipments = data.shipments;
  years = data.years || [];
  activeJobs = data.active_jobs || 0;
  myCalls = data.my_calls || [];
  me = data.me;
  createEnabled = data.create_enabled;
  flowReady = data.flow_ready !== false;
  docTypes = data.doc_types || docTypes;
  laneChoices = data.lane_choices || [];
}
async function load() {
  const seq = ++reqSeq;
  const data = await api(`${base}/data${query()}`);
  if (seq !== reqSeq) return null;            // a newer request was made meanwhile
  take(data);
  render();
  if (attachSid) renderAttach();
  return data;
}
async function refresh() {
  try { await load(); }
  catch (e) {
    clearTimeout(pollTimer);
    pollTimer = setTimeout(refresh, 5000);   // transient (restart, network): keep trying
  }
}
// a month / year / search change: show at once that the list is being fetched
function reload() {
  renderMonthBar();
  $("table-wrap").classList.add("loading");
  refresh().finally(() => $("table-wrap").classList.remove("loading"));
}
