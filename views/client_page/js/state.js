/* Customer page state: which client, the shipments, selection, open rows, and the table cell helpers.

Part of the customer page: views/client_page/index.html loads views/client_page/js/ files in order (state.js
   first, main.js last). They are plain scripts sharing one top-level scope, so a name declared in one file is used by
   the others. */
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
