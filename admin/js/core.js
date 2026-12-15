/* Admin core: the $ helper, messages, badges, the sidebar / tabs, and the client list every tab shares.

Part of the Admin page: admin/templates/dashboard.html loads admin/js/ files in order (core.js first, main.js
   last). They are plain scripts sharing one top-level scope, so a name declared in one file is used by the others. */
const $ = id => document.getElementById(id);
let usersCache = [];
let clientsCache = [];
let currentGrants = [];        // [{client_id, client_name}] being edited in the user form
let editingUserId = null;
let editingClientId = null;
function showMsg(el, text, ok) {
  el.textContent = text;
  el.className = "msg " + (ok ? "ok" : "err");
  el.style.display = "block";
}
const ICON_EDIT = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/></svg>';
const ICON_DELETE = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18"/><path d="M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/></svg>';
const ICON_OFF = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2v10"/><path d="M18.4 6.6a9 9 0 1 1-12.8 0"/></svg>';
const ICON_ON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/></svg>';
const emptyRow = (cols, text) => `<tr class="empty-row"><td colspan="${cols}">${esc(text)}</td></tr>`;
const badge = (text, cls = "") => `<span class="badge ${cls}">${esc(text)}</span>`;
const fmtTimestamp = iso => iso
  ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })
  : "—";

// ═══════════════════════════════════════════════════════════════════
// Tabs
// ═══════════════════════════════════════════════════════════════════
document.querySelectorAll(".tab-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach(p => p.classList.remove("active"));
    btn.classList.add("active");
    $(`tab-${btn.dataset.tab}`).classList.add("active");
    // the page header follows the sidebar (data-title / data-sub on each nav button)
    $("page-title").textContent = $("page-crumb").textContent = btn.dataset.title || btn.textContent.trim();
    setMenu(false);
    window.scrollTo({ top: 0 });
    loaders[btn.dataset.tab]().catch(err => ui.toast(err.message, "error"));
  });
});
// small screens: the sidebar slides in over the page
const isPhone = () => window.matchMedia("(max-width: 860px)").matches;
function setMenu(open) {
  $("sidebar").classList.toggle("open", open);
  $("scrim").classList.toggle("show", open);
}
function setCollapsed(on) {
  document.body.classList.toggle("nav-collapsed", on);
  try { localStorage.setItem("tms_nav_collapsed", on ? "1" : "0"); } catch (e) { /* private mode: not remembered */ }
}
try { if (localStorage.getItem("tms_nav_collapsed") === "1") document.body.classList.add("nav-collapsed"); } catch (e) { /* ignore */ }
$("menu-btn").addEventListener("click", () => {
  if (isPhone()) setMenu(!$("sidebar").classList.contains("open"));
  else setCollapsed(!document.body.classList.contains("nav-collapsed"));
});
$("scrim").addEventListener("click", () => setMenu(false));
ui.themeToggle($("theme-btn"));
// Master data: the lists sit behind two tabs (depots + carriers | goods)
document.querySelectorAll(".seg-btn[data-dtab]").forEach(btn => btn.addEventListener("click", () => {
  document.querySelectorAll(".seg-btn[data-dtab]").forEach(b => b.classList.toggle("active", b === btn));
  document.querySelectorAll("[data-dpane]").forEach(p => { p.hidden = p.dataset.dpane !== btn.dataset.dtab; });
}));
$("logout-btn").addEventListener("click", () => Auth.logout());
$("header-logout-btn").addEventListener("click", () => Auth.logout());
// every password field gets an eye button that shows / hides what was typed
document.querySelectorAll('input[type="password"]').forEach(inp => {
  const wrap = document.createElement("div");
  wrap.className = "pw-wrap";
  inp.parentNode.insertBefore(wrap, inp);
  wrap.appendChild(inp);
  const eye = document.createElement("button");
  eye.type = "button";
  eye.className = "pw-eye";
  eye.title = "Show password";
  eye.setAttribute("aria-label", "Show password");
  eye.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>`;
  eye.addEventListener("click", () => {
    const show = inp.type === "password";
    inp.type = show ? "text" : "password";
    eye.title = show ? "Hide password" : "Show password";
    eye.setAttribute("aria-label", eye.title);
    eye.innerHTML = show ? `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9.9 4.2A10.6 10.6 0 0 1 12 4c6.5 0 10 8 10 8a17.6 17.6 0 0 1-3.2 4.3M6.6 6.6A17.7 17.7 0 0 0 2 12s3.5 8 10 8a9.9 9.9 0 0 0 5.4-1.6"/><path d="M14.1 14.1a3 3 0 0 1-4.2-4.2M2 2l20 20"/></svg>` : `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>`;
  });
  wrap.appendChild(eye);
});

// ═══════════════════════════════════════════════════════════════════
// Shared data
// ═══════════════════════════════════════════════════════════════════
async function loadCatalog() {
  [clientsCache, usersCache] = await Promise.all([
    api("/api/admin/clients"), api("/api/admin/users"),
  ]);
}
