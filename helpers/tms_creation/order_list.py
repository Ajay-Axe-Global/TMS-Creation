"""
Steps 8 to 10: File No., back to the Orders list, filtering the list.

Part of helpers/tms_creation (see __init__.py for the whole flow).
"""
import logging
import re

from helpers import tms_nav

from helpers.tms_creation.settings import READ_MS
from helpers.tms_creation.page_js import _JS_NORM, _JS_VIS, _LIST_JS
from helpers.tms_creation.fields import _CARD_NO_SELECTORS
from helpers.tms_creation.values import norm
from helpers.tms_creation.base import _Stop
from helpers.best_effort import ignored

logger = logging.getLogger("tms_creation")


class OrderListMixin:
    """8) File No., 9) back to the Orders list, 10) filter / search the list."""

    # ── 8) file no  9) back  10) filter ─────────────────────────────────────

    def file_no_now(self):
        c = self.container("Go4CTR File No")
        if c is None:
            return ""
        try:
            return c.evaluate(r"""e => (((e.querySelector('a.stringcontrol-read, .stringcontrol-read') || {}).textContent
                    || (e.querySelector('input') || {}).value || '').replace(/\u00a0/g, ' ')).trim()""")
        except Exception:
            return ""

    def read_file_no(self):
        fn = self.until(self.file_no_now, 15.0, 0.1)
        if not fn:
            raise _Stop("File No. is empty on the card")
        self.L("File No.", Field="File No.", Value=fn, Status="OK")
        self.emit("flow", "📁 File No.: " + fn)
        self.emit("file_no", fn)                         # saved before the list is filtered
        return fn

    def card_no(self):
        """The TMS order number in the card header (leading digits of its title), in one page round-trip."""
        try:
            return self.f.evaluate("([sels]) => {" + _JS_VIS + r"""
              for (const sel of sels) for (const el of document.querySelectorAll(sel)) {
                if (!vis(el)) continue;
                const m = (el.textContent || '').trim().match(/^\d+/); if (m) return m[0];
              }
              for (const el of document.querySelectorAll('[role="heading"][aria-level="2"]')) {
                const t = (el.innerText || '').trim();
                if (vis(el) && /^\d{6,}\b/.test(t)) return t.match(/^\d+/)[0];
              }
              return ''; }""", [list(_CARD_NO_SELECTORS)]) or ""
        except Exception:
            return ""

    def card_ready(self):
        return bool(self.card_no() and self.container("Go4CTR codContainerNo"))

    def filter_btn(self):
        return self.shown('button[aria-label="Add a new filter on a field"]')

    def back_to_list(self):
        self.head("9) BACK TO LIST")
        self.blur_active()
        self.wait(0.6)
        back = self.until(lambda: self.shown('button[title="Back"]'), 10.0, 0.2)
        if not back:
            raise _Stop('"Back" button not found')
        back.click()

        def on_list():
            return bool(self.filter_btn() or (self.list_rows() and not self.card_no()))
        if not self.until(on_list, 15.0, 0.1):
            raise _Stop("Orders list did not appear after Back")
        self.wait(0.4)

    def list_rows(self):
        """The order rows of the list the user is looking at (one page round-trip to find it)."""
        try:
            if not self.f.evaluate(_LIST_JS):
                return []
        except Exception:
            return []
        return self.f.locator('table[data-pwlist="1"] tbody tr[role=row]:has(a[title^="Open record"])').all()

    def list_texts(self):
        """Text of every order row of that list, in ONE round-trip."""
        try:
            if not self.f.evaluate(_LIST_JS):
                return []
            return self.f.evaluate("""() => [...document.querySelectorAll('table[data-pwlist="1"] tbody tr[role=row]')]
                .filter(r => r.querySelector('a[title^="Open record"]')).map(r => r.innerText || '')""")
        except Exception:
            return []

    def file_no_filter_input(self):
        return self.shown('.filter-lines-container .advanced-list-filter-line [controlname="File No."] input')

    def field_options(self):
        return [o for o in self.f.locator('[role="option"]').all()[:60] if o.is_visible()]

    def file_no_option(self):
        """The visible "File No." option (exact — not "Original File No.") of the filter-field list, one round-trip."""
        try:
            ok = self.f.evaluate("() => {" + _JS_VIS + _JS_NORM + r"""
              document.querySelectorAll('[data-pw="fnopt"]').forEach(e => e.removeAttribute('data-pw'));
              for (const o of document.querySelectorAll('[role="option"]')) {
                if (!vis(o)) continue;
                const t = o.querySelector('.ms-ComboBox-optionText');
                if (norm(t ? t.textContent : o.innerText) === 'file no.') { o.setAttribute('data-pw', 'fnopt'); return true; }
              }
              return false; }""")
        except Exception:
            return None
        return self.f.locator('[data-pw="fnopt"]').first if ok else None

    def show_filter_button(self):
        if self.filter_btn():
            return self.filter_btn()
        for _ in range(2):
            cap = self.shown("[class*='caption-panel'] button")
            if cap and re.match(r"^filter list by", (cap.inner_text(timeout=READ_MS) or "").strip(), re.I):
                cap.click()
                if self.until(self.filter_btn, 3.0):
                    return self.filter_btn()
        pane = self.shown('button[aria-label*="filter pane" i], button[title*="filter pane" i], '
                          'button[aria-label="Toggle filter" i], button[title="Toggle filter" i]')
        if pane:
            pane.click()
            self.until(lambda: self.filter_btn() or self.shown("[class*='caption-panel'] button"), 4.0)
            cap = self.shown("[class*='caption-panel'] button")
            if not self.filter_btn() and cap:
                cap.click()
                self.until(self.filter_btn, 3.0)
        return self.filter_btn()

    # The fallback that opens the filter pane through the view menu (what works by hand): open the "All" view
    # dropdown, choose All, then press "Show filter pane". Three small scripts, one click each.
    _VIEWS_OPEN_JS = "() => {" + _JS_VIS + r"""
      const c = [...document.querySelectorAll('[id^="page-views"]')].filter(vis);
      const b = c.find(e => e.tagName === 'BUTTON') || c[c.length - 1];
      if (!b) return false;
      b.click(); return true; }"""
    _VIEWS_ALL_JS = "() => {" + _JS_VIS + _JS_NORM + r"""
      const view = [...document.querySelectorAll('[id^="page-views"]')].find(e => e.tagName === 'BUTTON');
      const o = [...document.querySelectorAll('[role="menuitem"], [role="option"], button')]
        .find(e => vis(e) && e !== view && norm(e.innerText) === 'all');
      if (!o) return false;
      o.click(); return true; }"""
    _VIEWS_PANE_JS = "() => {" + _JS_VIS + _JS_NORM + r"""
      const b = [...document.querySelectorAll('button')].find(e => vis(e) &&
        norm([e.innerText, e.title, e.getAttribute('aria-label'), e.getAttribute('data-automationid')].join(' '))
          .includes('show filter pane'));
      if (!b) return false;
      b.click(); return true; }"""

    def open_filter_via_views(self):
        """Secondary way to get the filter pane: the "All" view dropdown -> All -> Show filter pane."""
        try:
            if not self.f.evaluate(self._VIEWS_OPEN_JS):
                self.L("Filter", Field="View menu", Status="CHECK — the view dropdown was not found")
                return False
            self.wait(0.5)
            self.f.evaluate(self._VIEWS_ALL_JS)             # "All" may already be selected: the menu then just closes
            self.wait(1.0)
            self.f.evaluate(self._VIEWS_PANE_JS)
            self.until(lambda: self.file_no_filter_input() or self.filter_btn(), 4.0)
            return True
        except Exception as e:
            self.L("Filter", Field="View menu", Status="CHECK — " + str(e).splitlines()[0])
            return False

    def close_popup_on_list(self):
        """Close an open drop-down / field list WITHOUT leaving the list. Escape is pressed only while a drop-down is
        really open: on a BC list page with nothing open, Escape CLOSES THE PAGE and lands on the Home page."""
        try:
            if self.dropdown_open() or self.f.locator('[role="listbox"]:visible, [role="option"]:visible').count():
                self.pg.keyboard.press("Escape")
                self.until(lambda: not self.dropdown_open(), 1.5)
        except Exception as exc:
            ignored(logger, "closing an open drop-down", exc)

    def ensure_on_orders_list(self):
        """Back on the Orders list if BC dropped to the Home page (Orders link showing on top): click Orders again."""
        if self.list_rows() and (self.filter_btn() or self.shown('[id^="page-views"]')):
            return True
        orders = tms_nav._first_visible(self.f, ("menuitem", "link"), tms_nav._ORDERS_MENU)
        if orders is None:
            return False
        self.L("Filter", Field="Orders list", Status="CHECK — TMS showed the Home page; opening Orders again")
        self.emit("flow", "↩ on the Home page — opening the Orders list again")
        try:
            orders.click(timeout=5000)
        except Exception:
            return False
        ok = self.wait_list_ready(20.0)
        self.wait(1.0)
        return ok

    def wait_list_ready(self, timeout=20.0):
        """After Back, BC draws the order rows first and the toolbar / filter pane a moment later. Wait until any of
        the things the filter step works with is on screen: the File No. box, "+ Filter...", the "All" view dropdown or
        the "Filter list by" caption. True when one is."""
        def ready():
            return (self.file_no_filter_input() or self.filter_btn() or self.shown('[id^="page-views"]')
                    or self.shown("[class*='caption-panel'] button"))
        return bool(self.until(ready, timeout, 0.2))

    def pick_file_no_field(self):
        # Primary: "+ Filter..." and the File No. field. Right after Back the list can still be loading and that click
        # then opens nothing: the secondary way (the view menu) opens the filter pane, then the primary is tried once more.
        opt = combo = None
        for attempt in range(2):
            if attempt:
                self.L("Filter", Field="File No.", Status="CHECK — the field list did not open; opening the filter pane "
                                                          "through the view menu")
                self.wait_list_ready(10.0)
                self.open_filter_via_views()
                if self.file_no_filter_input():              # the pane already shows the File No. field
                    break
            fb = self.show_filter_button()
            if not fb:
                if attempt == 0:
                    continue                                 # the pane is closed: the view menu opens it
                raise _Stop('"+ Filter..." button not found (filter pane closed?)')
            fb.click()
            self.wait(1.0)                                   # let BC draw the field list before looking for File No.
            opt = self.until(self.file_no_option, 2.5, 0.1)
            # only look for the combobox when the option is not already there (it used to be waited for regardless)
            combo = None if opt else self.until(lambda: self.shown(
                '.filter-pane-container input[role="combobox"], [class*="filter-pane"] '
                'input[role="combobox"], input[role="combobox"][aria-expanded="true"]'), 2.5, 0.1)
            if opt or combo or self.file_no_filter_input():
                break
            self.close_popup_on_list()
            self.wait(0.5)
        if not opt and combo:
            chev = combo.locator("xpath=ancestor::*[contains(@class,'ms-ComboBox')][1]//button").first
            if chev.count() and chev.is_visible():
                chev.click()
            else:
                combo.press("ArrowDown")
            opt = self.until(self.file_no_option, 2.0)
        if not opt and combo:
            self.type_text(combo, "File No.")
            opt = self.until(self.file_no_option, 2.5)
        if opt:
            # The option is found by tag and clicked at once: BC redraws this list while it is open, and a tag that
            # was removed in between made the old scroll-into-view wait the whole 15 s. Look it up again per try.
            for _ in range(3):
                o = self.file_no_option()
                if o is None:
                    break
                try:
                    o.click(timeout=3000)
                    break
                except Exception as e:
                    logger.info("File No. option click failed (%s) — looking it up again", str(e).splitlines()[0])
                    self.wait(0.3)
            self.wait(1.0)                                   # BC adds the File No. filter line
            self.until(self.file_no_filter_input, 3.0)
            if not self.file_no_filter_input() and combo:
                self.type_text(combo, "File No.")
                o = self.until(self.file_no_option, 2.5)
                if o is not None:
                    o.click(timeout=3000)
                    self.until(self.file_no_filter_input, 3.0)
        elif combo and norm(combo.input_value(timeout=READ_MS)) == "file no.":
            combo.press("Enter")
            self.until(self.file_no_filter_input, 3.0)
        inp = self.file_no_filter_input()
        if not inp:
            seen = [norm(o.inner_text(timeout=READ_MS)) for o in self.field_options()]
            raise _Stop(f'"File No." not found in the filter field list (saw: {seen})')
        return inp

    def filter_by_file_no(self, file_no):
        self.head("10) FILTER LIST BY FILE NO.")
        self.wait_list_ready()                       # the toolbar and filter pane can lag the rows right after Back
        self.wait(1.0)
        self.filter_value = file_no
        inp, last = self.file_no_filter_input(), None
        for round_ in range(3):                      # BC busy right after Back: the field list may not open at first
            if inp:
                break
            self.ensure_on_orders_list()
            try:
                inp = self.pick_file_no_field()
            except Exception as e:
                last = str(e).splitlines()[0] if str(e) else type(e).__name__
                self.L("Filter", Field="File No.", Status=f"CHECK — try {round_ + 1}: {last}")
                self.close_popup_on_list()
                self.wait(1.5 * (round_ + 1))
                self.wait_list_ready(10.0)
                inp = self.file_no_filter_input()
        if inp:
            inp.click()
            inp.fill(file_no)
            self.wait(1.0)                           # the typed File No. settles before Enter
            inp.press("Enter")
        elif self.search_list(file_no):              # last way: the list's own Search box (no filter pane needed)
            self.L("Filter", Field="File No.", Value=file_no, Status="OK — filter pane would not open; used the list Search")
        else:
            raise _Stop(f'Could not filter the list by File No. {file_no}: the filter pane and the Search box both '
                        f'failed ({last})')

        def settled():
            texts = self.list_texts()
            return len(texts) if texts and all(file_no in t for t in texts) else 0
        ok = self.until(settled, 20.0, 0.15)
        if not ok:
            texts = self.list_texts()
            if not texts:
                raise _Stop(f"No orders found for File No. {file_no}")
            mine = [t for t in texts if file_no in t]
            if mine:
                # Other orders are listed besides this File No. Carry on with the rows that match: each order is checked
                # against the overview's order numbers before it is edited, so no other order can be changed by mistake.
                self.L("Filter", Field="File No.", Value=file_no, Actual=f"{len(mine)} of {len(texts)} rows",
                       Status="CHECK — list also shows other orders; using the rows of this File No.")
                return len(mine)
            self.L("Filter", Field="File No.", Value=file_no,
                   Status="CHECK — File No. column not on list, could not confirm filter")
            return len(texts)
        self.L("Filter", Field="File No.", Value=file_no, Actual=f"{ok} order(s)", Status="OK")
        self.emit("flow", f"✅ {ok} order(s) for {file_no}")
        return ok

    _SEARCH_OPEN_JS = "() => {" + _JS_VIS + _JS_NORM + r"""
      const box = [...document.querySelectorAll('input')].find(i => vis(i) &&
        /^search/.test(norm(i.getAttribute('aria-label') || i.placeholder || '')));
      if (box) { box.setAttribute('data-pw', 'listsearch'); return true; }
      const b = [...document.querySelectorAll('button')].find(e => vis(e) &&
        /^search/.test(norm(e.getAttribute('aria-label') || e.title || '')));
      if (b) b.click();
      return false; }"""

    def search_list(self, text):
        """Type `text` into the order list's Search box (magnifier). True when it was typed."""
        try:
            self.ensure_on_orders_list()
            self.close_popup_on_list()
            for _ in range(4):
                if self.f.evaluate(self._SEARCH_OPEN_JS):
                    box = self.f.locator('[data-pw="listsearch"]').first
                    box.fill(text, timeout=5000)
                    box.press("Enter")
                    return True
                self.wait(0.8)
        except Exception as e:
            self.L("Filter", Field="Search", Status="CHECK — " + str(e).splitlines()[0])
        return False
