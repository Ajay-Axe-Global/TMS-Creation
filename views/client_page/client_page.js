(function () {
  const $ = id => document.getElementById(id);
  // /app/<customer>/<client_slug>/  ->  the customer flow and the client this page is for
  const [, flowSlug, clientSlug] = location.pathname.split("/").filter(Boolean);
  const base = `/app/${flowSlug}/${encodeURIComponent(clientSlug)}`;

  let shipments = [];
  let me = { tms_login: true };
  let createEnabled = false;
  let flowReady = true;       // false = no clients/<customer>/ file yet: view and sync only
  const selected = new Set();
  // Shipments whose container rows are open. A shipment you opened stays open and one you closed stays closed
  // through every refresh and reload (kept in this browser, per client); the default is closed.
  const EXPANDED_KEY = `${flowSlug}-expanded:${clientSlug}`;
  const expanded = new Set((() => { try { return JSON.parse(localStorage.getItem(EXPANDED_KEY) || "[]"); } catch { return []; } })());
  const saveExpanded = () => { try { localStorage.setItem(EXPANDED_KEY, JSON.stringify([...expanded])); } catch { /* private mode */ } };
  let pollTimer = null;
  let docTypes = [{ id: "ANDER", label: "ANDER" }];
  let laneChoices = [];                // the client's customer no. / trade lane pairs (Admin > Clients), for Edit
  let attachSid = null;                // the shipment whose attach panel is open
  // Who the documents being added belong to: undefined = not chosen yet (All / Separate is asked first), null = All
  // (the whole shipment), "choose" = picking containers, [container no. ...] = Separate (only those containers)
  let attachScope;
  const attachPick = new Set();        // the containers ticked while choosing "Separate"

  $("logout-btn").addEventListener("click", () => Auth.logout());
      ui.themeToggle($("theme-btn"));

  const STATUS_LABEL = { queued: "Queued", running: "Running", done: "Created", partial: "Partly created", failed: "Failed",
    needs_relogin: "Needs re-login", dry_run: "Dry run OK" };
  // containers of a shipment that have no TMS order yet (the only ones a new batch can take)
  const openContainers = s => s.containers.filter(c => !c.tms_order_no);
  const fmtSize = n => n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1048576).toFixed(1)} MB`;

  // One table cell. `label` feeds the narrow-screen card layout; empty values show a dash.
  const cell = (label, v, cls = "", mark = null) => {
    const empty = v === null || v === undefined || v === "";
    const tip = mark ? ` title="${esc(`Typed by ${mark.by || "a user"} — the source says: ${mark.source || "nothing"}`)}"` : "";
    return `<td class="${cls}" data-label="${label}"${tip}>${empty ? '<span class="empty-cell">—</span>' : esc(v)}</td>`;
  };
  // Customer No / Trade Lane: a value a user set with Edit is marked, with who set it and what the rule would give
  const routeCell = (label, v, own, s) => {
    if (!own) return cell(label, v, "mono ship nowrap");
    const rule = label === "Customer No" ? s.rule_customer_no : s.rule_tradelane_no;
    const tip = `Set with Edit${s.route_set_by ? " by " + s.route_set_by : ""} — the rule gives ${rule || "nothing"}`;
    return `<td class="mono nowrap route-own" data-label="${label}" title="${esc(tip)}">${esc(v)} <span class="route-mark">✎</span></td>`;
  };
  // S.No: a blue dot when a value of this row was typed by a user ("Edit all"); hover lists which
  const ED_LABEL = { client_ref: "Client ref", tms_customer_ref: "TMS customer ref", forwarder: "Forwarder", adr_nadr: "ADR/NADR",
    carrier: "Carrier", vessel_name: "Vessel", country_of_origin: "Country of origin", country_of_destination: "Country of destination",
    depot_out_from: "ATA", vgm_closing_date: "VGM closing", closing_date: "Closing", depot_out_address: "Depot Out address",
    depot_out_reference: "Depot Out ref", depot_out_date: "Depot Out booked", depot_in_address: "Depot In address",
    depot_in_reference: "Depot In ref", depot_in_date: "Depot In booked", remarks: "Remarks", container_type: "Type",
    seal_no: "Seal", goods: "Goods", qty: "Qty", gross_weight: "Gross weight", net_weight: "Net weight" };
  function edDot(s, c, first, closed) {
    const keys = new Set([...(first ? Object.keys(s.edited || {}) : []),
      ...((closed ? s.containers : c ? [c] : []).flatMap(x => Object.keys(x.edited || {})))]);
    if (!keys.size) return "";
    const tip = "Typed by a user (kept over the sync): " + [...keys].map(k => ED_LABEL[k] || k).join(", ");
    return `<span class="ed-dot" title="${esc(tip)}" aria-label="${esc(tip)}"></span>`;
  }
  const blank = (label) => `<td class="blank" data-label="${label}"></td>`;
  const fmtDate = iso => iso ? iso.split("-").reverse().join("/") : "";          // 2026-11-02 -> 02/11/2026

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

    // Keep status fresh while anything is in flight (in any month — the server counts them).
    clearTimeout(pollTimer);
    if (activeJobs > 0 || shipments.some(s => s.tms_status === "queued" || s.tms_status === "running"))
      pollTimer = setTimeout(refresh, 2500);
  }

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

  // ── selection ──
  $("rows").addEventListener("change", e => {
    if (!e.target.classList.contains("row-checkbox")) return;
    const id = +e.target.dataset.id;
    e.target.checked ? selected.add(id) : selected.delete(id);
    render();
  });
  $("select-all").addEventListener("change", e => {
    const targets = filtered().filter(s => s.selectable);
    targets.forEach(s => e.target.checked ? selected.add(s.id) : selected.delete(s.id));
    render();
  });
  // Shortcuts: double-click a row = select / unselect its shipment; Space = Preview of what is selected.
  $("rows").addEventListener("dblclick", e => {
    if (e.target.closest("button, a, input, select, textarea, label, [data-note], [data-attach], [data-toggle], [data-video]")) return;
    const tr = e.target.closest("tr[data-sid]");
    if (!tr) return;
    const id = +tr.dataset.sid;
    const s = shipments.find(x => x.id === id);
    if (!s || !s.selectable) return;
    selected.has(id) ? selected.delete(id) : selected.add(id);
    const sel = window.getSelection && window.getSelection();
    if (sel) sel.removeAllRanges();                       // a double-click also highlights the word under it
    render();
  });
  // Keys (only when nothing is being typed and no dialog is open): Space = Preview, E = Edit, A = Attach (one
  // selected shipment)
  document.addEventListener("keydown", e => {
    if (e.ctrlKey || e.altKey || e.metaKey || e.repeat) return;
    const key = e.key === " " ? "space" : (e.key || "").toLowerCase();
    if (!["space", "e", "a"].includes(key)) return;
    if (e.target.closest("input, textarea, select, button, [contenteditable]")) return;   // typing / a focused button
    if (document.querySelector('[id$="-overlay"].open')) return;                         // a dialog is already open
    if (!selected.size) return;
    if (key === "space" && !$("preview-btn").disabled) { e.preventDefault(); $("preview-btn").click(); }
    else if (key === "e" && !$("edit-btn").disabled) { e.preventDefault(); $("edit-btn").click(); }
    else if (key === "a" && selected.size === 1) { e.preventDefault(); openAttach([...selected][0]); }
  });

  // a search asks the server (every month), a moment after the user stops typing
  let searchTimer = null;
  $("search-input").addEventListener("input", () => { clearTimeout(searchTimer); searchTimer = setTimeout(reload, 300); });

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
        const res = await fetch(`${base}/shipments/${sid}/files`, {
          method: "POST", headers: { Authorization: "Bearer " + Auth.token }, body: form });
        if (res.status === 401) { Auth.logout(); return; }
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
        const res = await fetch(`${base}/shipments/${s.id}/files/${dl.dataset.download}`, { headers: { Authorization: "Bearer " + Auth.token } });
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

  // ── Preview: what Create would type, per selected shipment (server: /preview, read-only) ──
  const pvVal = v => (v === null || v === undefined || v === "") ? '<span class="pv-empty">empty</span>' : esc(v);
  const pvTable = (title, rows) => rows.length
    ? `<div class="pv-block"><h4>${title}</h4><table class="pv-table">${rows.join("")}</table></div>` : "";
  const pvRow = (label, value) => `<tr><th>${esc(label)}</th><td>${value}</td></tr>`;
  // a TMS grid: a header row of field names, one row per line (cells are already-escaped HTML)
  const pvGrid = (title, heads, rows, emptyText = "") => (rows.length || emptyText) ? `<div class="pv-block"><h4>${title}</h4>${
    rows.length ? `<div class="pv-scroll pv-box"><table class="pv-grid-table pv-fields">
      <thead><tr>${heads.map(h => `<th>${esc(h)}</th>`).join("")}</tr></thead>
      <tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`
    : `<div class="pv-none">${esc(emptyText)}</div>`}</div>` : "";
  function previewHtml(p) {
    if (p.error) return `<section class="pv-ship"><h3>${esc(p.shipment || "")}</h3><div class="notice err show">${esc(p.error)}</div></section>`;
    // Lines and Goods: one column per TMS field, like the grids in TMS
    // nothing to fill still shows the fields, each value "empty"
    const srcLines = p.lines.length ? p.lines : [{ row: "DEPOT OUT" }, { row: "DEPOT IN" }];
    const lines = srcLines.map(l => l.ref_only          // UNLOAD WH: only its Order Line Ref 1 (Unload Ref) is typed
      ? [`<span class="pv-rowname">${esc(l.row)}</span>`, "", pvVal(l.ref), "", ""]
      : [`<span class="pv-rowname">${esc(l.row)}</span>`,
         `<b>${pvVal(l.address_no)}</b>${l.note ? `<div class="pv-note">${esc(l.note)}</div>` : ""}`,
         pvVal(l.ref), pvVal(l.booked_from), pvVal(l.booked_until)]);
    if (p.other_rows) lines.push(['<span class="pv-rowname">ALL OTHER ROWS</span>', "", "",
      pvVal(p.other_rows.from), pvVal(p.other_rows.until)]);
    const netCol = p.cargo.some(c => c.net_weight);              // Net Weight only when the mapping fills it
    const adrCol = p.cargo.some(c => c.adr_description), d2Col = p.cargo.some(c => c.description2);   // ADR / NADR goods
    const cargo = (p.cargo.length ? p.cargo : [{}]).map(c => [pvVal(c.good_no), pvVal(c.quantity), pvVal(c.gross_weight),
      ...(netCol ? [pvVal(c.net_weight)] : []), ...(adrCol ? [pvVal(c.adr_description)] : []), ...(d2Col ? [pvVal(c.description2)] : [])]);
    // several containers: a drawer after Goods with every container's own no. / seal and whatever differs
    const pc = p.per_container;
    const drawer = pc ? `<details class="pv-drawer" ${pc.depots_differ ? "open" : ""}>
        <summary>Per container (${pc.rows.length})${pc.columns.length > 2
          ? ` — ${pc.columns.length - 2} value${pc.columns.length === 3 ? "" : "s"} differ: ${esc(pc.columns.slice(2).join(", "))}`
          : " — only the container no. and seal differ"}</summary>
        <div class="pv-scroll"><table class="pv-grid-table">
          <thead><tr><th>#</th>${pc.columns.map(c => `<th>${esc(c)}</th>`).join("")}</tr></thead>
          <tbody>${pc.rows.map((r, i) => `<tr><td class="num">${i + 1}${i === 0 ? '<span class="pv-first">first</span>' : ""}</td>${
            r.cells.map(c => `<td class="${c.differs ? "pv-differs" : ""}${c.warn ? " pv-warn" : ""}" ${c.note ? `title="${esc(c.note)}"` : ""}>${
              pvVal(c.value)}${c.warn ? ' <span class="pv-warn-mark" aria-label="default address">⚠</span>' : ""}</td>`).join("")}</tr>`).join("")}</tbody>
        </table></div>
        <div class="pv-legend"><span class="pv-differs-chip">highlighted</span> = corrected on that container's order after the copy</div>
      </details>` : "";
    const n = p.containers_count;
    const firstTag = p.first_container ? ` <small class="pv-first-of">first order · ${esc(p.first_container)}</small>` : "";
    return `<section class="pv-ship" data-sid="${p.shipment_id}">
      <h3>${esc(p.shipment)} <span class="pv-count">${n} container${n === 1 ? "" : "s"} in this batch</span></h3>
      ${pvPicker(p)}
      ${p.problems && p.problems.length ? `<div class="notice warn show">Cannot be created yet: ${esc(p.problems.join("; "))}</div>` : ""}
      <div class="pv-cols">
        ${pvTable("General" + firstTag, p.general.map(g => pvRow(g.label, g.value && g.value.startsWith("per container")
          ? `<span class="pv-per">${esc(g.value)}</span>` : pvVal(g.value))))}
        <div>${pvGrid("Lines" + firstTag, ["Action", "Address No.", "Order Line Ref 1", "Booked From", "Booked Until"], lines)}
          ${pc && pc.depots_differ ? '<div class="pv-depot-hint">Some containers have another depot — see their Depot Out / Depot In in the container table below.</div>' : ""}
          ${pvGrid("Goods", ["Good No.", "Quantity", "Gross Weight", ...(netCol ? ["Net Weight"] : []),
            ...(adrCol ? ["ADR Description"] : []), ...(d2Col ? ["Description 2"] : [])], cargo)}
          ${pvTable("Remarks", [pvRow("Remarks", pvVal(p.remarks))])}</div>
      </div>
      ${drawer}
      ${pvFiles(p)}
      <div class="pv-actions">
        <span class="pv-actions-note" data-pv-note="${p.shipment_id}"></span>
        <button type="button" class="btn btn-primary" data-pv-create="${p.shipment_id}"
          ${n && !(p.problems || []).length && me.tms_login && flowReady ? "" : "disabled"}>${
          createEnabled ? "Create" : "Dry run"} ${n} container${n === 1 ? "" : "s"}</button>
      </div>
    </section>`;
  }

  // The BL's containers: tick the ones to create now (a batch). Created ones show their TMS No. / File No.
  function pvPicker(p) {
    const cs = p.containers || [];
    if (cs.length < 2) return "";
    const open = cs.filter(c => !c.created).length;
    return `<div class="pv-pick" data-pick-sid="${p.shipment_id}">
      <div class="pv-pick-head"><b>Containers to create</b>
        <small>${open} of ${cs.length} not created yet — tick the ones to create now; they share one File No.</small>
        ${open > 1 ? `<button type="button" class="pv-pick-all" data-pick-all="${p.shipment_id}">All open</button>` : ""}</div>
      <div class="pv-pick-list">${cs.map(c => c.created
        ? `<div class="pv-pick-opt done" title="Already created in TMS"><span class="pv-tick">✓</span>
             <span class="mono">${esc(c.container_no)}</span>
             <small>TMS ${esc(c.tms_order_no)}${c.tms_file_no ? ` · File ${esc(c.tms_file_no)}` : ""}</small></div>`
        : `<label class="pv-pick-opt"><input type="checkbox" data-pick="${esc(c.container_no)}" ${c.chosen ? "checked" : ""} />
             <span class="mono">${esc(c.container_no)}</span>
             <small>${esc(c.container_type)}${c.own_files ? ` · 📎 ${c.own_files} own file${c.own_files === 1 ? "" : "s"}` : ""}</small></label>`).join("")}
      </div></div>`;
  }
  // The documents this batch attaches: "All" ones on every order, a container's own only on its order
  function pvFiles(p) {
    const fs = p.files || [];
    if (!fs.length) return "";
    return pvTable("Documents", fs.map(f => pvRow(f.doc_type, `${esc(f.name)} <span class="pv-scope">${
      f.containers.length ? "only " + esc(f.containers.join(", ")) : "all orders"}</span>`)));
  }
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

  // ── Columns: a user hides the columns this client doesn't use (kept in this browser, per client) ──
  const COLS_KEY = `${flowSlug}-hidden-cols:${clientSlug}`;
  const hiddenCols = new Set((() => { try { return JSON.parse(localStorage.getItem(COLS_KEY) || "[]"); } catch { return []; } })());
  const colStyle = document.head.appendChild(document.createElement("style"));
  const colHeads = [...document.querySelectorAll(".tracking-table thead th")].slice(1);     // not the select box
  colHeads.forEach(th => { th.dataset.col = th.textContent.trim(); });
  function applyCols() {
    const q = v => JSON.stringify(v);
    colStyle.textContent = [...hiddenCols].map(c =>
      `.tracking-table th[data-col=${q(c)}], .tracking-table td[data-label=${q(c)}] { display: none; }`).join("\n");
    try { localStorage.setItem(COLS_KEY, JSON.stringify([...hiddenCols])); } catch { /* private mode */ }
    $("cols-btn").textContent = hiddenCols.size ? `Columns (${hiddenCols.size} hidden)` : "Columns";
  }
  function renderCols() {
    $("cols-list").innerHTML = colHeads.map(th => `<label class="cols-opt">
      <input type="checkbox" data-col="${esc(th.dataset.col)}" ${hiddenCols.has(th.dataset.col) ? "" : "checked"} />
      <span>${esc(th.dataset.col)}</span></label>`).join("");
    $("cols-list").querySelectorAll("input").forEach(i => i.addEventListener("change", () => {
      if (i.checked) hiddenCols.delete(i.dataset.col); else hiddenCols.add(i.dataset.col);
      applyCols();
    }));
  }
  function toggleCols(open) {
    $("cols-pop").hidden = !open;
    $("cols-btn").setAttribute("aria-expanded", String(open));
    if (open) renderCols();
  }
  $("cols-btn").addEventListener("click", e => { e.stopPropagation(); toggleCols($("cols-pop").hidden); });
  $("cols-all").addEventListener("click", () => { hiddenCols.clear(); applyCols(); renderCols(); });
  document.addEventListener("click", e => { if (!$("cols-pop").hidden && !e.target.closest(".cols-wrap")) toggleCols(false); });
  document.addEventListener("keydown", e => { if (e.key === "Escape") toggleCols(false); });
  for (const c of [...hiddenCols]) if (!colHeads.some(th => th.dataset.col === c)) hiddenCols.delete(c);   // a renamed column
  applyCols();

  $("edit-btn").addEventListener("click", openRoute);
  $("route-close").addEventListener("click", closeRoute);
  $("route-cancel").addEventListener("click", closeRoute);
  $("route-save").addEventListener("click", () => saveRoute(false));
  $("route-reset").addEventListener("click", () => saveRoute(true));
  $("route-overlay").addEventListener("click", e => { if (e.target.id === "route-overlay") closeRoute(); });
  document.addEventListener("keydown", e => { if (e.key === "Escape") closeRoute(); });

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
  // a click anywhere else, or Escape, closes an open status note
  const closeNote = () => {
    if (noteOpen === null) return;
    noteOpen = null;
    notePop.hidden = true;
    document.querySelectorAll("[data-note]").forEach(b => b.setAttribute("aria-expanded", "false"));
  };
  document.addEventListener("click", e => { if (!e.target.closest(".status-wrap") && !e.target.closest(".status-pop")) closeNote(); });
  window.addEventListener("resize", closeNote);
  document.addEventListener("scroll", closeNote, true);       // the table or the page scrolled: the bubble would float away
  document.addEventListener("keydown", e => { if (e.key === "Escape") closeNote(); });

  $("rows").addEventListener("click", e => {
    const nt = e.target.closest("[data-note]");
    if (nt) {
      const id = +nt.dataset.note;
      noteOpen = noteOpen === id ? null : id;
      document.querySelectorAll("[data-note]").forEach(b => b.setAttribute("aria-expanded", String(+b.dataset.note === noteOpen)));
      placeNote();
      e.stopPropagation();
      return;
    }
    const at = e.target.closest("[data-attach]");
    const tg = e.target.closest("[data-toggle]");
    const vd = e.target.closest("[data-video]");
    if (vd) openVideo(+vd.dataset.video);
    else if (at) openAttach(+at.dataset.attach, at.dataset.attachC || null);
    else if (tg) {
      const id = +tg.dataset.toggle;
      if (expanded.has(id)) expanded.delete(id); else expanded.add(id);
      saveExpanded();
      render();
    }
  });

  function showError(message) {
    $("table-wrap").style.display = "none";
    $("toolbar").style.display = "none";
    $("error").style.display = "block";
    $("error").textContent = message;
  }

  (async function init() {
    try {
      const info = await api("/api/auth/me");
      $("user-name").textContent = info.name;
          $("user-avatar").textContent = (info.name || "?").trim().charAt(0).toUpperCase();
      $("back-link").href = info.role === "admin" ? "/admin" : "/dashboard";
      const data = await load();                 // the current month only
      $("client-title").textContent = data.client.name;
      document.title = `TMS Platform — ${data.client.name}`;
    } catch (e) {
      showError(e.message === "Forbidden — you do not have access to this client"
        ? "You do not have access to this client. Ask an administrator."
        : e.message);
    }
  })();
})();
