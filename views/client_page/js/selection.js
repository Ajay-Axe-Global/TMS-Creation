/* Selecting shipments (and their containers) in the table.

Part of the customer page: views/client_page/index.html loads views/client_page/js/ files in order (state.js
   first, main.js last). They are plain scripts sharing one top-level scope, so a name declared in one file is used by
   the others. */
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
