/* Columns: a user hides the columns this client does not use (kept in this browser, per client).

Part of the customer page: views/client_page/index.html loads views/client_page/js/ files in order (state.js
   first, main.js last). They are plain scripts sharing one top-level scope, so a name declared in one file is used by
   the others. */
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
