"""
The grid machinery shared by the Lines and Order Cargo steps.

Part of helpers/tms_creation (see __init__.py for the whole flow).
"""
import logging
import os
import re

from helpers.tms_creation.settings import FAST_LINES, READ_MS
from helpers.tms_creation.page_js import _CELL_PUT_JS, _DEC_SEP_JS, _GRID_JS
from helpers.tms_creation.fields import _COL_CONTROLS, _DATE_COLUMNS, _NUMBER_COLUMNS
from helpers.tms_creation.values import _parse_num, norm, same_datetime
from helpers.tms_creation.base import _Stop

logger = logging.getLogger("tms_creation")


class GridsMixin:
    """The Lines / Order Cargo grids: panes, rows, cells, committing a cell."""

    # ── grids (Lines / Order Cargo) ─────────────────────────────────────────

    def ensure_pane(self, title, has_grid):
        if has_grid():
            return True
        cap = self.f.locator(f'.ms-nav-group-caption[role="button"] span[title="{title}"]').first
        if not cap.count():
            return False
        cap.click()
        self.L("Pane", Field=title, Status="OK — opened (it was collapsed)")
        self.emit("flow", f"✅ {title} panel opened")
        return bool(self.until(has_grid, 10.0))

    def grid(self, caption):
        try:
            ok = self.f.evaluate(_GRID_JS, [caption])
        except Exception:
            return None
        return self.f.locator(f'table[data-pwgrid="{caption}"]').first if ok else None

    def col_idx(self, caption, abbr):
        g = self.grid(caption)
        if not g:
            return -1
        heads = g.evaluate("t => [...t.querySelectorAll('thead tr:first-child th')].map(th => (th.getAttribute('abbr') || '').replace(/\\s+/g, ' ').trim().toLowerCase())")
        if norm(abbr) in heads:
            return heads.index(norm(abbr))
        cn = _COL_CONTROLS.get(abbr)                 # the caption differs: the column of the cells with this controlname
        if cn:
            try:
                return g.evaluate("""(t, cn) => { for (const r of t.querySelectorAll('tbody tr[role=row]')) {
                    const i = [...r.querySelectorAll('td')].findIndex(td => td.getAttribute('controlname') === cn);
                    if (i >= 0) return i; } return -1; }""", cn)
            except Exception:
                return -1
        return -1

    def rows(self, caption):
        g = self.grid(caption)
        return g.locator("tbody tr[role=row]").all() if g else []

    def row_by_key(self, caption, key):
        g = self.grid(caption)
        if not g:
            return None
        r = g.locator(f'tbody tr[role=row][rowkey="{key}"]').first
        return r if r.count() else None

    @staticmethod
    def cell_text(td):
        if td is None:
            return ""
        try:
            return td.evaluate("e => { const i = e.querySelector('input:not([type=checkbox])'); return ((i ? i.value : e.innerText) || '').trim(); }")
        except Exception:
            return ""

    def cell(self, caption, key, abbr):
        r = self.row_by_key(caption, key)
        i = self.col_idx(caption, abbr)
        return r.locator("td").nth(i) if r is not None and i >= 0 else None

    def is_current(self, caption, key):
        r = self.row_by_key(caption, key)
        return r is not None and "real-current" in (r.get_attribute("class", timeout=READ_MS) or "")

    def activate_row(self, caption, key, idx):
        if self.is_current(caption, key):
            return True
        self.close_date_picker()
        self.blur_active()
        self.wait(0.4)
        for _ in range(3):
            if self.is_current(caption, key):
                break
            r = self.row_by_key(caption, key)
            if r is None:
                break
            td = r.locator("td").nth(idx)
            target = td.locator("span.stringcontrol-read, a, input").first
            try:
                (target if target.count() else td).click(timeout=3000)
            except Exception:
                td.click(force=True)
            if self.until(lambda: self.is_current(caption, key), 2.0):
                return True
        # keyboard fallback: arrow up / down from the current row
        keys = [r.get_attribute("rowkey", timeout=READ_MS) for r in self.rows(caption)]
        for _ in range(len(keys)):
            if self.is_current(caption, key):
                break
            cur = next((r.get_attribute("rowkey", timeout=READ_MS) for r in self.rows(caption) if "real-current" in (r.get_attribute("class", timeout=READ_MS) or "")), None)
            down = key in keys and (cur is None or keys.index(key) > keys.index(cur))
            self.pg.keyboard.press("ArrowDown" if down else "ArrowUp")
            self.wait(0.4)
        return self.is_current(caption, key)

    def editable_in(self, td):
        if td is None:
            return None
        i = td.locator("input:not([type=checkbox])").first
        try:
            return i if i.count() and i.is_enabled() and i.is_editable() and i.is_visible() else None
        except Exception:
            return None

    def cell_input(self, caption, key, abbr):
        idx = -1
        for _ in range(15):                                   # the grid's headers can lag its rows by a moment
            idx = self.col_idx(caption, abbr)
            if idx >= 0:
                break
            self.wait(0.2)
        if idx < 0:
            raise _Stop(f'Column "{abbr}" not found')
        if not self.activate_row(caption, key, idx):
            raise _Stop(f"Could not select row {key}")
        inp = self.until(lambda: self.editable_in(self.cell(caption, key, abbr)), 2.0)
        if not inp:
            td = self.cell(caption, key, abbr)
            if td is not None:
                td.click()
                inp = self.until(lambda: self.editable_in(self.cell(caption, key, abbr)), 2.0)
        if not inp:
            raise _Stop(f'"{abbr}" cell not editable on row {key}')
        return inp

    def commit_cell(self, caption, key, abbr, value, *, lookup=False, settle=0.4):
        inp = self.cell_input(caption, key, abbr)
        self.type_text(inp, value)
        if lookup:
            self.commit_lookup(inp, value, lambda: self.cell_text(self.cell(caption, key, abbr)))
        else:
            self.pg.keyboard.press("Tab")
            self.wait(0.15)
        self.close_date_picker()
        self.wait(settle)

    def decimal_sep(self, caption):
        """"," or "." — read once from the grid (TMS_DECIMAL_SEP when set, else what a cell like 0,00 shows; "," when
        nothing tells)."""
        if getattr(self, "_dec_sep", None):
            return self._dec_sep
        sep = os.getenv("TMS_DECIMAL_SEP", "").strip()
        if sep not in (",", "."):
            g = self.grid(caption)
            try:
                sep = g.evaluate(_DEC_SEP_JS) if g else None
            except Exception:
                sep = None
            if sep is None:
                return ","                                   # not cached: a later grid may tell
        self._dec_sep = sep
        logger.info("TMS decimal separator: %r", sep)
        return sep

    def fast_cell(self, caption, key, abbr, value, action=None, settle=0.6):
        """Set one Lines cell from inside the page (_CELL_PUT_JS). "ok" when it was set; else why not (nothing typed)."""
        if not (FAST_LINES and caption == "Lines"):
            return "off"
        try:
            r = self.f.evaluate(_CELL_PUT_JS, [caption, key, abbr, str(value), action or "", int(settle * 1000)])
        except Exception as e:
            r = "error: " + (str(e).splitlines()[0] if str(e) else type(e).__name__)
        if r == "ok":
            self.close_date_picker()
        else:
            logger.info("quick %s / %s: %s", action, abbr, r)
        return r

    def step(self, section, line, caption, key, abbr, value, *, lookup=False, settle=0.4, extra=None, check=None,
             fast=True):
        """One grid cell: set it (Lines: the quick way first), read it back, and type it the proven way when the read
        back is not right. `fast=False` = the proven way only (used when a value is put right after a check)."""
        if not value:
            return
        if fast and FAST_LINES and caption == "Lines" and abbr not in _NUMBER_COLUMNS:
            how =self.fast_cell(caption, key, abbr, value, line, 1.2 if lookup else settle)
            if how == "ok":
                now = lambda: self.cell_text(self.cell(caption, key, abbr))               # noqa: E731
                right = (self.until(check, 2.0) if check
                         else same_datetime(value, now()) if abbr in _DATE_COLUMNS
                         else re.sub(r"[.,]", "", norm(value)) in re.sub(r"[.,]", "", norm(now())))
                if right:
                    self.L(section, Line=line, Field=abbr, Value=value, Actual=now(),
                           Extra=((extra() if extra else "") + " (quick)").strip(), Status="OK")
                    return
                logger.info("%s / %s: quick value not kept (shows %r) — typing it", line, abbr, now())
        self._step_typed(section, line, caption, key, abbr, value, lookup=lookup, settle=settle, extra=extra,
                         check=check)

    def _step_typed(self, section, line, caption, key, abbr, value, *, lookup=False, settle=0.4, extra=None, check=None):
        if not value:
            return
        number = None
        if abbr in _NUMBER_COLUMNS:
            sep = self.decimal_sep(caption)
            try:
                number = float(str(value).replace(",", "."))
            except ValueError:
                number = None
            if number is not None:
                value = str(value).replace(",", ".").replace(".", sep) if "." in str(value).replace(",", ".") else str(value)
        try:
            try:
                self.commit_cell(caption, key, abbr, value, lookup=lookup, settle=settle)
            except Exception as first:
                # one more try from a clean state (nothing open; the cell is scrolled to again before it is used)
                logger.info("%s / %s: %s — trying once more", line, abbr, str(first).splitlines()[0])
                self.close_date_picker()
                self.blur_active()
                self.wait(0.5)
                self.commit_cell(caption, key, abbr, value, lookup=lookup, settle=settle)
            clean = lambda s: re.sub(r"[.,]", "", norm(s))
            now = lambda: self.cell_text(self.cell(caption, key, abbr))
            # only for the log; never blocks the next field. A date is compared as a date: TMS may show it in another
            # order / clock than we typed it (see same_datetime)
            ok = (self.until(check, 2.0) if check
                  else same_datetime(value, now()) if abbr in _DATE_COLUMNS
                  else abs((_parse_num(now(), self.decimal_sep(caption)) or 0) - number) < 0.0005 if number is not None
                  else clean(value) in clean(now()))
            self.L(section, Line=line, Field=abbr, Value=value, Actual=now(),
                   Extra=extra() if extra else "", Status="OK" if ok else "CHECK")
        except Exception as e:
            self.L(section, Line=line, Field=abbr, Value=value, Status=str(e).splitlines()[0])
