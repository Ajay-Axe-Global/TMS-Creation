"""
JavaScript run inside the TMS page (page.evaluate) that more than one step uses.

Part of helpers/tms_creation (see __init__.py for the whole flow).
"""


# One Lines-grid cell set from inside the page: the cell is clicked so its row becomes current and it gets an input,
# the value is set (native setter + input / change), Tab is sent, and the call returns once the page has been still for
# 400 ms (at least `min` ms, at most 3 s). Refuses ("wrong row") when the input is not on the row / Action Code meant.
_CELL_PUT_JS = r"""async ([cap, key, abbr, value, action, min]) => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const norm = s => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const grid = () => [...document.querySelectorAll('table.ms-nav-grid-data-table')].filter(t => {
      const r = t.getBoundingClientRect();
      return norm((t.querySelector('caption') || {}).textContent) === norm(cap) && r.width > 2 && r.height > 2; }).pop();
  const col = n => { const g = grid(); return g ? [...g.querySelectorAll('thead tr:first-child th')]
      .findIndex(th => norm(th.getAttribute('abbr')) === norm(n)) : -1; };
  const row = () => { const g = grid(); return g && g.querySelector('tbody tr[rowkey="' + key + '"]'); };
  const cell = n => { const r = row(), i = col(n); return r && i >= 0 ? r.querySelectorAll('td')[i] : null; };
  const text = td => { if (!td) return ''; const i = td.querySelector('input:not([type=checkbox])');
      return ((i ? i.value : td.textContent) || '').trim(); };
  const find = () => { const c = cell(abbr), i = c && c.querySelector('input:not([type=checkbox])');
      return i && !i.readOnly && !i.disabled && row().classList.contains('real-current') ? i : null; };
  let input = find();
  for (let a = 0; a < 3 && !input; a++) {
    const td = cell(abbr);
    if (!td) return 'no cell';
    const t = td.querySelector('span, a') || td;
    t.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
    td.focus();
    t.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
    t.click();
    for (let i = 0; i < 20 && !(input = find()); i++) await sleep(100);
  }
  if (!input) return 'not editable';
  const tr = input.closest('tr');
  if (!tr || tr.getAttribute('rowkey') !== key || tr.classList.contains('draft-line')) return 'wrong row';
  if (action && col('Action Code') >= 0 && norm(text(tr.querySelectorAll('td')[col('Action Code')])) !== norm(action))
    return 'wrong row';
  input.focus();
  input.select();
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, value);
  input.dispatchEvent(new Event('input', { bubbles: true }));
  input.dispatchEvent(new Event('change', { bubbles: true }));
  const tab = { key: 'Tab', code: 'Tab', keyCode: 9, which: 9, bubbles: true };
  input.dispatchEvent(new KeyboardEvent('keydown', tab));
  input.dispatchEvent(new KeyboardEvent('keyup', tab));
  input.blur();
  const t0 = Date.now();
  let changed = t0;
  const w = new MutationObserver(() => { changed = Date.now(); });
  w.observe(document.body, { subtree: true, childList: true, characterData: true });
  while (Date.now() - t0 < 3000 && (Date.now() - t0 < min || Date.now() - changed < 400)) await sleep(100);
  w.disconnect();
  return 'ok'; }"""

_JS_VIS = "const vis = e => { const r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2 && getComputedStyle(e).visibility !== 'hidden'; };"
_JS_NORM = "const norm = s => (s || '').replace(/\\s+/g, ' ').trim().toLowerCase();"

# tag the (last / first) visible match of `sel`, optionally only those whose text matches `rx`
_TAG_JS = "([sel, tag, rx, last]) => {" + _JS_VIS + r"""
  document.querySelectorAll('[data-pw="' + tag + '"]').forEach(e => e.removeAttribute('data-pw'));
  let hits = [...document.querySelectorAll(sel)].filter(vis);
  if (rx) { const re = new RegExp(rx, 'i'); hits = hits.filter(e => re.test((e.innerText || e.textContent || '').replace(/\s+/g, ' ').trim())); }
  if (!hits.length) return false;
  (last ? hits[hits.length - 1] : hits[0]).setAttribute('data-pw', tag);
  return true; }"""

# the visible grid (Lines / Order Cargo ...) with this <caption>
_GRID_JS = "([cap]) => {" + _JS_NORM + r"""
  document.querySelectorAll('table[data-pwgrid]').forEach(t => { if (t.getAttribute('data-pwgrid') === cap) t.removeAttribute('data-pwgrid'); });
  for (const t of document.querySelectorAll('table.ms-nav-grid-data-table')) {
    if (norm(t.querySelector('caption') && t.querySelector('caption').textContent) !== norm(cap)) continue;
    const r = t.getBoundingClientRect(); if (r.width < 2 || r.height < 2) continue;
    t.setAttribute('data-pwgrid', cap); return true;
  }
  return false; }"""

# the order list the user is looking at: of all list tables, the one whose first row is ON TOP (BC stacks pages)
_LIST_JS = r"""() => {
  document.querySelectorAll('table[data-pwlist]').forEach(t => t.removeAttribute('data-pwlist'));
  const cands = [];
  for (const t of document.querySelectorAll('table.ms-nav-grid-data-table')) {
    const cap = t.querySelector('caption');
    const rt = t.getBoundingClientRect();
    if (/^lookupform/i.test(cap ? cap.textContent : '') || rt.width < 2 || rt.height < 2) continue;
    const link = t.querySelector('tbody tr[role=row] a[title^="Open record"]');
    if (!link) continue;
    const r = link.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    const hit = (r.width > 2 && x >= 0 && y >= 0 && x <= innerWidth && y <= innerHeight) ? document.elementFromPoint(x, y) : null;
    cands.push({ t, top: !!hit && (hit === link || link.contains(hit) || hit.contains(link)) });
  }
  if (!cands.length) return false;
  const pick = [...cands].reverse().find(c => c.top) || cands[cands.length - 1];
  pick.t.setAttribute('data-pwlist', '1');
  return true; }"""

# the row (by rowkey, else the current one) -> the input of the cell with this controlname (or column index); when the
# row has no input there yet, the cell is clicked in the page (makes the row current) and null is returned
_CARGO_INPUT_JS = r"""(t, [key, cn, idx, click]) => {
    const row = t.querySelector(`tbody tr[rowkey="${key}"]`) || t.querySelector('tbody tr.real-current');
    if (!row) return null;
    const tds = [...row.querySelectorAll('td')];
    const td = tds.find(d => d.getAttribute('controlname') === cn) || (idx >= 0 ? tds[idx] : null);
    if (!td) return null;
    const inp = row.classList.contains('real-current') ? td.querySelector('input:not([type=checkbox])') : null;
    if (inp && !inp.disabled && !inp.readOnly) return true;
    if (click) (td.querySelector('span, a') || td).click();
    return false; }"""

# set the value like a person typing it, then Tab out so BC validates it (the worked browser-console snippet)
_CARGO_FILL_JS = r"""(t, [key, cn, idx, value]) => {
    const row = t.querySelector(`tbody tr[rowkey="${key}"]`) || t.querySelector('tbody tr.real-current');
    const tds = [...row.querySelectorAll('td')];
    const td = tds.find(d => d.getAttribute('controlname') === cn) || tds[idx];
    const input = td.querySelector('input:not([type=checkbox])');
    const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    input.focus(); if (input.select) input.select();
    set.call(input, value);
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
    const tab = { key: 'Tab', code: 'Tab', keyCode: 9, which: 9, bubbles: true };
    input.dispatchEvent(new KeyboardEvent('keydown', tab));
    input.dispatchEvent(new KeyboardEvent('keyup', tab));
    input.blur(); return true; }"""

# the decimal separator the grid shows (a cell like "0,00" or "12.50"); None when no such cell is visible
_DEC_SEP_JS = r"""t => { for (const td of t.querySelectorAll('tbody td')) {
    const i = td.querySelector('input:not([type=checkbox])'); const v = ((i ? i.value : td.innerText) || '').trim();
    const m = /^-?\d+([.,])\d{2}$/.exec(v); if (m) return m[1]; } return null; }"""
