/* Dashboard tab: who created which TMS orders, charts, the user x client summary and its drill-down.

Part of the Admin page: admin/templates/dashboard.html loads admin/js/ files in order (core.js first, main.js
   last). They are plain scripts sharing one top-level scope, so a name declared in one file is used by the others. */
// ═══════════════════════════════════════════════════════════════════
// Dashboard tab — who created which TMS orders, for which client (same layout as the Vanmoer dashboard).
// An "order" is a TMS order number (one per container); see admin/dashboard.py.
// ═══════════════════════════════════════════════════════════════════
const VIEWER_TZ = Intl.DateTimeFormat().resolvedOptions().timeZone;
const chartColor = () => ui.color("--accent");
const PALETTE = ["#2563eb", "#d97706", "#16a34a", "#dc2626", "#7c3aed", "#0891b2", "#ea580c", "#c026d3", "#ca8a04", "#0284c7"];
// Same client = same colour in the bar and the pie (position in the client list, which is stable).
const clientColor = id => PALETTE[Math.max(0, clientsCache.findIndex(c => c.id === id)) % PALETTE.length];
const truncate = (s, n = 40) => !s ? "—" : (s.length > n ? s.slice(0, n - 1) + "…" : s);
const debounce = (fn, wait) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), wait); }; };
const mono = "DM Mono, monospace";
function rectPath(x, y, w, h, topRadius, fill) {
  const r = Math.min(topRadius, h, w / 2);
  if (r <= 0) return `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${fill}" />`;
  return `<path d="M${x},${y + h} L${x},${y + r} Q${x},${y} ${x + r},${y} L${x + w - r},${y} Q${x + w},${y} ${x + w},${y + r} L${x + w},${y + h} Z" fill="${fill}" />`;
}
function gridLines(W, padL, padT, plotH, niceMax) {
  let g = "";
  for (let i = 0; i <= 4; i++) {
    const y = padT + plotH - (plotH * i) / 4;
    g += `<line x1="${padL}" y1="${y}" x2="${W - 10}" y2="${y}" stroke="${ui.color("--border")}" stroke-width="1" />`;
    g += `<text x="${padL - 8}" y="${y + 3}" text-anchor="end" font-size="10" fill="${ui.color("--muted")}" font-family="${mono}">${Math.round((niceMax * i) / 4)}</text>`;
  }
  return g;
}
function drawDayChart(days) {
  const svg = $("chart-svg"), tooltip = $("chart-tooltip");
  const W = Math.max(480, Math.round($("chart-wrap").clientWidth));
  const H = 240, padL = 30, padB = 26, padT = 22;   // taller on wider screens
  svg.setAttribute("height", H);
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);       // drawn at the real width, so text is never stretched
  svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
  const plotW = W - padL - 10, plotH = H - padT - padB;
  const niceMax = Math.ceil(Math.max(1, ...days.map(d => d.count)) / 4) * 4 || 4;
  const n = days.length, bandW = plotW / n, barW = Math.min(72, bandW * 0.62), baseY = padT + plotH;
  let bars = "", labels = "", axis = "", hits = "";
  days.forEach((d, i) => {
    const cx = padL + bandW * i + bandW / 2;
    const h = Math.max((d.count / niceMax) * plotH, d.count > 0 ? 1 : 0);
    if (h > 0) bars += rectPath(cx - barW / 2, baseY - h, barW, h, 4, chartColor());
    if (d.count > 0) labels += `<text x="${cx}" y="${Math.max(baseY - h - 6, padT - 8)}" text-anchor="middle" font-size="10" fill="${ui.color("--muted")}" font-family="${mono}">${d.count}</text>`;
    hits += `<rect class="hit" data-idx="${i}" x="${padL + bandW * i}" y="${padT}" width="${bandW}" height="${plotH}" fill="transparent" style="cursor:pointer" />`;
    if (i % 2 === 0 || n <= 10) {
      const label = new Date(d.date + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" });
      axis += `<text x="${cx}" y="${H - 6}" text-anchor="middle" font-size="10" fill="${ui.color("--muted")}" font-family="${mono}">${label}</text>`;
    }
  });
  svg.innerHTML = gridLines(W, padL, padT, plotH, niceMax) + bars + labels + axis + hits;
  svg.querySelectorAll(".hit").forEach(hit => {
    const d = days[parseInt(hit.dataset.idx, 10)];
    hit.addEventListener("mousemove", e => {
      const r = $("chart-wrap").getBoundingClientRect();
      tooltip.style.left = `${e.clientX - r.left}px`;
      tooltip.style.top = `${e.clientY - r.top - 10}px`;
      tooltip.style.opacity = "1";
      const label = new Date(d.date + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
      tooltip.innerHTML = `<div class="t-date">${label}</div><div class="t-row"><span class="t-dot" style="background:${chartColor()}"></span>Orders: ${d.count}</div>`;
    });
    hit.addEventListener("mouseleave", () => { tooltip.style.opacity = "0"; });
  });
}
function drawClientBars(svg, data) {
  const W = Math.max(320, Math.round(svg.parentElement.clientWidth));
  const padL = 34, padT = 22, CHAR_W = 6.2;            // CHAR_W: one DM Mono character at font-size 10
  const plotW = W - padL - 10;
  const n = Math.max(data.length, 1), bandW = plotW / n, barW = Math.min(110, bandW * 0.55);
  // names flat under their bar when they fit, otherwise tilted so neighbours never overlap (full name on hover)
  const flatChars = Math.min(16, Math.floor((bandW - 6) / CHAR_W));
  const tilted = data.some(d => (d.client_name || "").length > flatChars) && flatChars < 10;
  const TILT_CHARS = 14, padB = tilted ? 12 + Math.ceil(TILT_CHARS * CHAR_W * Math.sin(Math.PI / 5)) : 30;
  const H = 240 + (tilted ? padB - 30 : 0);            // the plot keeps its height; the names get their own room
  svg.setAttribute("height", H);
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
  const plotH = H - padT - padB, baseY = padT + plotH;
  const niceMax = Math.ceil(Math.max(1, ...data.map(d => d.count)) / 4) * 4 || 4;
  const text = `font-size="10" fill="${ui.color("--muted")}" font-family="${mono}"`;
  let bars = "", labels = "", axis = "", hits = "";
  data.forEach((d, i) => {
    const cx = padL + bandW * i + bandW / 2;
    const h = Math.max((d.count / niceMax) * plotH, d.count > 0 ? 1 : 0);
    if (h > 0) bars += rectPath(cx - barW / 2, baseY - h, barW, h, 4, d.color);
    if (d.count > 0) labels += `<text x="${cx}" y="${Math.max(baseY - h - 6, padT - 8)}" text-anchor="middle" ${text}>${d.count}</text>`;
    axis += tilted
      ? `<text transform="translate(${cx + 3},${baseY + 12}) rotate(-36)" text-anchor="end" ${text}>${esc(truncate(d.client_name, TILT_CHARS))}</text>`
      : `<text x="${cx}" y="${H - 10}" text-anchor="middle" ${text}>${esc(truncate(d.client_name, Math.max(3, flatChars)))}</text>`;
    hits += `<rect x="${padL + bandW * i}" y="${padT}" width="${bandW}" height="${H - padT}" fill="transparent"><title>${esc(d.client_name || "—")}: ${d.count}</title></rect>`;
  });
  svg.innerHTML = gridLines(W, padL, padT, plotH, niceMax) + bars + labels + axis + hits;
}
function arcPath(cx, cy, r, a0, a1) {
  const x0 = cx + r * Math.cos(a0), y0 = cy + r * Math.sin(a0), x1 = cx + r * Math.cos(a1), y1 = cy + r * Math.sin(a1);
  return `M${cx},${cy} L${x0},${y0} A${r},${r} 0 ${a1 - a0 > Math.PI ? 1 : 0} 1 ${x1},${y1} Z`;
}

// data: [{ label, value, color }]
function drawPie(svg, legend, data) {
  const rows = data.filter(d => d.value > 0), total = rows.reduce((a, d) => a + d.value, 0);
  if (total <= 0) { svg.innerHTML = ""; legend.innerHTML = `<div class="pie-empty">No orders in this period.</div>`; return; }
  if (rows.length === 1) svg.innerHTML = `<circle cx="90" cy="90" r="80" fill="${rows[0].color}" />`;
  else {
    let a = -Math.PI / 2;
    svg.innerHTML = rows.map(d => { const sweep = (d.value / total) * Math.PI * 2; const p = `<path d="${arcPath(90, 90, 80, a, a + sweep)}" fill="${d.color}" />`; a += sweep; return p; }).join("");
  }
  legend.innerHTML = rows.map(d => `
      <div class="pie-legend-row"><span class="pie-legend-swatch" style="background:${d.color}"></span>
        <span class="pie-legend-name">${esc(d.label)}</span>
        <span class="pie-legend-value">${d.value.toLocaleString()} · ${Math.round(d.value / total * 100)}%</span></div>`).join("");
}
const periodParams = state => {
  const p = new URLSearchParams({ period: state.period, tz: VIEWER_TZ });
  if (state.period === "custom") { if (!state.since || !state.until) return null; p.set("since", state.since); p.set("until", state.until); }
  return p;
};
function wireDropdownPeriod(selectId, rangeId, sinceId, untilId, applyId, state, onChange) {
  $(selectId).addEventListener("change", () => {
    state.period = $(selectId).value;
    $(rangeId).style.display = state.period === "custom" ? "flex" : "none";
    if (state.period !== "custom" || (state.since && state.until)) onChange();
  });
  $(applyId).addEventListener("click", () => {
    if (!$(sinceId).value || !$(untilId).value) return;
    state.since = $(sinceId).value; state.until = $(untilId).value; onChange();
  });
}
async function loadStats() {
  const p = new URLSearchParams({ tz: VIEWER_TZ });
  if ($("chart-filter-client").value) p.set("client_id", $("chart-filter-client").value);
  const s = await api(`/api/admin/stats?${p}`);
  $("stat-total").textContent = s.total_orders.toLocaleString();
  $("stat-rate").textContent = `${s.success_rate}%`;
  $("stat-today").textContent = s.orders_today.toLocaleString();
  $("stat-week").textContent = s.orders_this_week.toLocaleString();
  drawDayChart(s.series);
}
const barState = { period: "today", since: null, until: null };
const pieState = { period: "today", since: null, until: null };
async function loadClientBars() {
  const p = periodParams(barState); if (!p) return;
  const rows = await api(`/api/admin/stats/by-client?${p}`);
  drawClientBars($("client-bar-svg"), rows.map(r => ({ ...r, color: clientColor(r.client_id) })));
}
async function loadClientPie() {
  const p = periodParams(pieState); if (!p) return;
  const rows = await api(`/api/admin/stats/by-client?${p}`);
  drawPie($("client-pie-svg"), $("client-pie-legend"), rows.map(r => ({ label: r.client_name, value: r.count, color: clientColor(r.client_id) })));
}
wireDropdownPeriod("client-bar-period", "client-bar-custom-range", "client-bar-since", "client-bar-until", "client-bar-apply-btn", barState, loadClientBars);
wireDropdownPeriod("client-pie-period", "client-pie-custom-range", "client-pie-since", "client-pie-until", "client-pie-apply-btn", pieState, loadClientPie);
$("chart-filter-client").addEventListener("change", loadStats);

// ── user x client summary + drill-down ──
const periodState = { period: "today", since: null, until: null };
let productivityVisible = false, summaryCache = [];
function summaryParams() {
  const p = periodParams(periodState); if (!p) return null;
  if ($("filter-user").value) p.set("user_id", $("filter-user").value);
  if ($("filter-client").value) p.set("client_id", $("filter-client").value);
  const q = $("summary-search").value.trim(); if (q) p.set("search", q);
  return p;
}
async function loadSummary() {
  const p = summaryParams(); if (!p) return;
  summaryCache = await api(`/api/admin/jobs/summary?${p}`);
  renderSummary();
}
async function loadProductivity() {
  const p = summaryParams(); if (!p) return;
  const rows = await api(`/api/admin/jobs/productivity?${p}`);
  drawPie($("productivity-pie-svg"), $("productivity-pie-legend"),
    rows.map((r, i) => ({ label: `${r.user_name} (${r.username})`, value: r.count, color: PALETTE[i % PALETTE.length] })));
}
async function refreshSummary() { await loadSummary(); if (productivityVisible) await loadProductivity(); }
const countPill = (n, failed) => `<span class="count-pill">${n}${failed > 0 ? ` <span class="fail">· ${failed} failed</span>` : ""}</span>`;
function renderSummary() {
  const tbody = document.querySelector("#summary-table tbody"), tfoot = document.querySelector("#summary-table tfoot");
  if (!summaryCache.length) { tbody.innerHTML = emptyRow(5, "No shipments match these filters."); tfoot.innerHTML = ""; return; }
  tbody.innerHTML = summaryCache.map((r, i) => `
      <tr class="clickable" data-i="${i}">
        <td>${esc(r.user_name)} <span class="mono">(${esc(r.username)})</span></td>
        <td>${esc(r.client_name)}</td>
        <td class="num">${countPill(r.count, 0)}</td>
        <td class="num">${countPill(r.jobs, r.failed_count)}</td>
        <td class="mono">${r.last_run ? esc(fmtTimestamp(r.last_run)) : "—"}</td>
      </tr>`).join("");
  tbody.querySelectorAll("tr.clickable").forEach(tr => tr.addEventListener("click", () => openDrillDown(summaryCache[+tr.dataset.i])));
  const sum = k => summaryCache.reduce((a, r) => a + r[k], 0);
  tfoot.innerHTML = `<tr class="total-row"><td colspan="2">Total</td><td class="num">${countPill(sum("count"), 0)}</td>
      <td class="num">${countPill(sum("jobs"), sum("failed_count"))}</td><td></td></tr>`;
}
let modalJobs = [];
async function openDrillDown(r) {
  $("modal-title").textContent = `${r.user_name} — ${r.client_name}`;
  $("modal-sub").textContent = "Loading…";
  $("modal-overlay").classList.add("open");
  document.querySelector("#modal-table tbody").innerHTML = "";
  const p = periodParams(periodState) || new URLSearchParams();
  p.set("user_id", r.user_id); p.set("client_id", r.client_id);
  modalJobs = await api(`/api/admin/jobs?${p}`);
  $("modal-sub").textContent = `${modalJobs.length} shipment${modalJobs.length === 1 ? "" : "s"} · ${r.count} order${r.count === 1 ? "" : "s"}`;
  document.querySelector("#modal-table tbody").innerHTML = modalJobs.length ? modalJobs.map(j => `
      <tr>
        <td class="mono">${esc(fmtTimestamp(j.timestamp))}</td>
        <td class="mono">${esc(j.itos_no)}${j.client_ref ? `<div class="panel-sub" style="margin:0">${esc(j.client_ref)}</div>` : ""}</td>
        <td class="mono">${esc(j.file_no || "—")}</td>
        <td><div class="ref-cell">${j.orders.map(o => `<span class="ref-chip" title="${esc(o.container_no)}">${esc(o.tms_order_no || "—")} <span class="mono">${esc(o.container_no)}</span></span>`).join("")}</div></td>
        <td><span class="badge status-${j.status === "done" ? "done" : "failed"}">${esc(j.status.replace("_", " "))}</span></td>
        <td title="${esc(j.message || "")}">${esc(truncate(j.message, 60))}</td>
      </tr>`).join("") : emptyRow(6, "No shipments found.");
}
const closeModal = () => $("modal-overlay").classList.remove("open");
$("modal-close").addEventListener("click", closeModal);
$("modal-overlay").addEventListener("click", e => { if (e.target.id === "modal-overlay") closeModal(); });
document.addEventListener("keydown", e => { if (e.key === "Escape") closeModal(); });

// period buttons (scoped to #period-group so the Productivity toggle is not wired as a period)
document.querySelectorAll("#period-group .period-seg").forEach(btn => btn.addEventListener("click", () => {
  document.querySelectorAll("#period-group .period-seg").forEach(b => b.classList.remove("active"));
  btn.classList.add("active");
  periodState.period = btn.dataset.period;
  $("custom-range").style.display = periodState.period === "custom" ? "flex" : "none";
  if (periodState.period !== "custom" || (periodState.since && periodState.until)) refreshSummary();
}));
$("custom-apply-btn").addEventListener("click", () => {
  if (!$("custom-since").value || !$("custom-until").value) return;
  periodState.since = $("custom-since").value; periodState.until = $("custom-until").value; refreshSummary();
});
["filter-user", "filter-client"].forEach(id => $(id).addEventListener("change", refreshSummary));
$("summary-search").addEventListener("input", debounce(refreshSummary, 300));
$("productivity-toggle").addEventListener("click", () => {
  productivityVisible = !productivityVisible;
  $("productivity-toggle").classList.toggle("active", productivityVisible);
  $("productivity-section").style.display = productivityVisible ? "block" : "none";
  if (productivityVisible) loadProductivity();
});
function fillDashboardFilters() {
  const ids = ["chart-filter-client", "filter-client", "filter-user"];
  const keep = ids.map(id => $(id).value);
  const clientOpts = clientsCache.map(c => `<option value="${c.id}">${esc(c.name)}</option>`).join("");
  $("chart-filter-client").innerHTML = `<option value="">All clients</option>` + clientOpts;
  $("filter-client").innerHTML = `<option value="">All clients</option>` + clientOpts;
  $("filter-user").innerHTML = `<option value="">All users</option>` +
    usersCache.map(u => `<option value="${u.id}">${esc(u.name)}</option>`).join("");
  ids.forEach((id, i) => { $(id).value = keep[i]; });
}
async function loadDashboardTab() {
  await loadCatalog();                         // fresh clients/users: filters and the per-client colours
  fillDashboardFilters();
  await Promise.all([loadStats(), loadClientBars(), loadClientPie(), refreshSummary()]);
}
// the charts are drawn at the width of their card: draw them again when the window changes size
window.addEventListener("resize", debounce(() => {
  if ($("tab-dashboard").classList.contains("active")) loadDashboardTab().catch(() => {});
}, 400));
document.addEventListener("themechange", () => {
  if ($("tab-dashboard").classList.contains("active")) loadDashboardTab().catch(() => {});
});
// keep the numbers fresh while the Dashboard is on screen (jobs finish in the background)
setInterval(() => {
  if (document.hidden || !$("tab-dashboard").classList.contains("active")) return;
  Promise.all([loadStats(), loadClientBars(), loadClientPie(), refreshSummary()]).catch(() => {});
}, 30000);
