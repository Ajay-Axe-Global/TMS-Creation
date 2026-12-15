/* Preview: the HTML of what Create would type, per selected shipment.

Part of the customer page: views/client_page/index.html loads views/client_page/js/ files in order (state.js
   first, main.js last). They are plain scripts sharing one top-level scope, so a name declared in one file is used by
   the others. */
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
