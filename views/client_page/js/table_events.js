/* Clicks in the table (open rows, status notes, videos) and showing errors.

Part of the customer page: views/client_page/index.html loads views/client_page/js/ files in order (state.js
   first, main.js last). They are plain scripts sharing one top-level scope, so a name declared in one file is used by
   the others. */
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
