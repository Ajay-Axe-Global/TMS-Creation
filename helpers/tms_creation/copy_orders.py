"""
Steps 5 to 7: Calculate Revenues, Copy Order and the Copy Orders overview.

Part of helpers/tms_creation (see __init__.py for the whole flow).
"""
import logging
import re
import time

from helpers.tms_creation.settings import COPY_WAIT, READ_MS
from helpers.tms_creation.page_js import _JS_NORM, _JS_VIS
from helpers.tms_creation.values import norm
from helpers.tms_creation.base import _Stop
from helpers.best_effort import ignored

logger = logging.getLogger("tms_creation")


class CopyOrdersMixin:
    """5) Calculate Revenues, 6) Copy Order, 7) the Copy Orders overview."""

    # ── 5) revenues  6) copy  7) overview ───────────────────────────────────

    def calculate_revenues(self):
        self.head("5) CALCULATE REVENUES")
        self.blur_active()
        self.wait(1.5)
        self.open_tab("Tariffs", "Calculate Revenues")
        self.click_action("Calculate Revenues")
        self.L("Revenues", Field="Calculate Revenues", Status="Clicked")
        self.handle_messages("Revenues", 10.0)
        self.open_tab("Home", "Copy Order")

    def copy_form(self):
        return self.tag('form[controlname="Go4TMS Copy Order"]', "copyform")

    def toggle_states(self, form):
        """Every toggle of the Copy dialog (name, on, disabled) in ONE page round-trip."""
        return form.evaluate("""f => [...f.querySelectorAll('.booleancontrol-toggle-switch-container')].map(c => {
            const sw = c.querySelector('.input-wrapper[role="checkbox"]'), cap = c.querySelector('.ms-nav-edit-control-caption');
            return { name: ((cap && cap.innerText) || '').trim(), on: !!sw && sw.getAttribute('aria-checked') === 'true',
                     disabled: !sw || sw.getAttribute('aria-disabled') === 'true' }; })""")

    def copy_order(self, copies):
        self.head(f"6) COPY ORDER × {copies}")
        self.blur_active()
        self.wait(0.6)
        self.handle_messages("Copy", 2.0)               # a late message (e.g. from Calculate Revenues) blocks the click
        form = None
        for attempt in range(4):
            # BC ignores a click while it is still busy (revenues just calculated, the card saving): the dialog then
            # never opens. Try again, closing any message first and waiting a little longer each time.
            if attempt:
                self.L("Copy", Field="Copy Order", Status=f"CHECK — dialog did not open, trying again ({attempt + 1}/4)")
                self.emit("flow", f"Copy Order dialog did not open — trying again ({attempt + 1}/4)")
                self.handle_messages("Copy", 2.0)
                self.blur_active()
                self.wait(1.5 * attempt)
            try:
                self.open_tab("Home", "Copy Order")
                b = self.until(lambda: self.action_btn("Copy Order"), 8.0)
                if not b:
                    continue
                if attempt % 2 == 0:
                    b.click(timeout=5000)
                else:
                    b.evaluate("e => e.click()")             # the click as the page gets it, if the mouse was blocked
            except Exception as e:
                self.L("Copy", Field="Copy Order", Status="CHECK — click: " + str(e).splitlines()[0])
                continue
            form = self.until(self.copy_form, 12.0, 0.1)
            if form:
                break
        if not form:
            d = self.message_dialog()
            why = re.sub(r"\s+", " ", d.inner_text(timeout=READ_MS) or "").strip()[:200] if d else ""
            raise _Stop("Copy Order dialog did not open after 4 tries" + (f" — TMS shows: {why}" if why else ""))
        qty = form.locator('[controlname="No Of Copies"] input').first
        if not self.until(lambda: qty.count() and qty.is_visible(), 6.0, 0.2):
            raise _Stop("No Of Copies field not found")
        self.type_text(qty, str(copies))
        self.tab()
        self.wait(0.3)
        if norm(qty.input_value(timeout=READ_MS)) != str(copies):
            qty.fill(str(copies))
            qty.press("Tab")
            self.wait(0.3)
        self.L("Copy", Field="No Of Copies", Value=str(copies), Actual=qty.input_value(timeout=READ_MS),
               Status="OK" if norm(qty.input_value(timeout=READ_MS)) == str(copies) else "CHECK")
        # Switch every toggle on. One round-trip tells which are still off; some enable only after another is on,
        # so go round again (max 3 rounds) — but only for the ones still off, with no fixed waiting per toggle.
        toggles = form.locator(".booleancontrol-toggle-switch-container")
        for _ in range(3):
            todo = [i for i, st in enumerate(self.toggle_states(form)) if not st["on"] and not st["disabled"]]
            if not todo:
                break
            for i in todo:
                c = toggles.nth(i)
                lab = c.locator("label.booleancontrol-toggle-switch").first
                tgt = lab if lab.count() else c.locator('.input-wrapper[role="checkbox"]').first
                try:
                    tgt.click(timeout=1000)
                except Exception:                       # switch label drawn with no size: click it programmatically
                    tgt.evaluate("e => e.click()")
                self.wait(0.1)
            self.wait(0.25)
        for st in self.toggle_states(form):
            self.L("Copy", Field=st["name"], Value="ON", Actual="ON" if st["on"] else "OFF",
                   Status="OK" if st["on"] else ("DISABLED" if st["disabled"] else "CHECK"))
        ok = form.locator(".ms-nav-actionbar-container button", has_text=re.compile(r"^\s*ok\s*$", re.I)).first
        if not self.until(lambda: ok.count() and ok.is_visible(), 6.0, 0.2):
            raise _Stop("OK button not found in Copy Order dialog")
        ok.click()
        # OK is done once the Copy dialog is gone OR the "TMS Copy Orders Overviews" panel is showing: BC opens that
        # panel on top and can leave the Copy form in the page underneath it, so "form gone" alone is not reliable.
        # Making the copies is server work in Business Central and can take minutes on a busy server, so wait for it
        # (TMS_COPY_WAIT seconds, default 180) instead of giving up and closing the browser mid-copy. It returns the
        # moment the dialog is gone or the overview shows, so this is a ceiling, never a fixed wait. (Do NOT click
        # "message" dialogs here: the Copy Orders Overview itself looks like one and would be closed by the bot.)
        t0 = time.monotonic()
        closed = self.until(lambda: not self.copy_form() or self.overview_dlg(), COPY_WAIT + 10.0 * copies, 0.1)
        self.L("Copy", Field="OK", Value=f"{time.monotonic() - t0:.0f}s",
               Status="Copies made" if closed else f"CHECK — dialog still open after {COPY_WAIT:.0f}s")
        if not closed:
            raise _Stop(f"Copy Order dialog did not close {COPY_WAIT:.0f}s after OK — the copies may still be "
                        "being made in TMS; check the order list before running this shipment again")

    _OVERVIEW_JS = "() => {" + _JS_VIS + _JS_NORM + r"""
      document.querySelectorAll('[data-pw="ovclose"]').forEach(e => e.removeAttribute('data-pw'));
      for (const d of document.querySelectorAll('[role="dialog"], main.task-dialog')) {
        if (!vis(d) || !/tms copy orders overview/i.test((d.innerText || '').slice(0, 300))) continue;
        const nos = [];
        const g = d.querySelector('table.ms-nav-grid-data-table');
        for (const r of (g ? g.querySelectorAll('tbody tr[role=row]') : [])) {
          for (const td of r.cells) {
            const i = td.querySelector('input'), t = ((i ? i.value : '') || td.innerText || '').trim();
            if (/^\d{6,}$/.test(t)) { nos.push(t); break; }
          }
        }
        // the dialog can hold a disabled "Close" besides the usable one: tag the first that is showing AND enabled
        const btn = [...d.querySelectorAll('button')].find(b => vis(b) && !b.disabled && norm(b.innerText) === 'close');
        if (btn) btn.setAttribute('data-pw', 'ovclose');
        return { nos, close: !!btn };
      }
      return null; }"""

    def overview_state(self):
        """None while no overview panel is showing; else {nos: [order numbers], close: Close is clickable} — one round-trip."""
        try:
            return self.f.evaluate(self._OVERVIEW_JS)
        except Exception:
            return None

    def overview_dlg(self):
        return self.overview_state() is not None

    def close_overview(self):
        """The copies are made and BC shows "TMS Copy Orders Overview". Read the order numbers and click Close the moment
        the panel is ready (Close enabled and the numbers listed) — polled every 0.1 s, no fixed wait."""
        self.head("7) COPY ORDERS OVERVIEW")
        if not self.until(self.overview_dlg, COPY_WAIT + 10.0 * len(self.containers), 0.1):
            self.L("Overview", Status="CHECK — overview pane did not appear")
            return []
        t0 = time.monotonic()
        expected = len(self.containers)                  # the original + every copy is listed
        seen = {"n": -1, "since": t0}

        def ready():
            st = self.overview_state()
            if st is None:
                return {"gone": True}
            n, now = len(st["nos"]), time.monotonic()
            if n != seen["n"]:
                seen["n"], seen["since"] = n, now
            if not st["close"]:
                return None
            # Wait until EVERY order is listed: with many copies BC is still adding them while the panel already
            # shows the first few, and closing it then stopped the copying (20 containers -> only 4 orders).
            if n >= expected:
                return st
            # The list stopped growing for a while (a long list BC does not draw completely): go on with what it shows
            if n and now - seen["since"] > 20.0:
                return st
            if not n and now - t0 > 20.0:
                return st
            return None
        st = self.until(ready, COPY_WAIT + 15.0 * expected, 0.2)
        if not st or st.get("gone"):
            if st and st.get("gone"):
                return []
            raise _Stop('No enabled "Close" button in Copy Orders Overviews (only a disabled one, or none)')
        nos = st["nos"]
        self.L("Overview", Field="Orders", Value=", ".join(nos), Actual=f"{len(nos)} of {expected}",
               Status="OK" if len(nos) >= expected else ("CHECK — no Nos read" if not nos else
                                                         f"CHECK — only {len(nos)} of {expected} orders listed"))
        btn = self.f.locator('[data-pw="ovclose"]').first
        try:
            btn.click(timeout=2000)
        except Exception:
            btn.evaluate("e => e.click()")
        if not self.until(lambda: not self.overview_dlg(), 5.0, 0.1):
            self.overview_state()                        # re-tags a usable Close
            try:
                self.f.locator('[data-pw="ovclose"]').first.evaluate("e => e.click()")
            except Exception as exc:
                ignored(logger, "clicking Close on the copy overview", exc)
            self.until(lambda: not self.overview_dlg(), 8.0, 0.1)
        self.wait(0.2)
        return nos
