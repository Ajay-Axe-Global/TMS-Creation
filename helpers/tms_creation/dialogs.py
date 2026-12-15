"""
Action bar buttons, tabs and message dialogs.

Part of helpers/tms_creation (see __init__.py for the whole flow).
"""
import re
import time

from helpers import tms_nav

from helpers.tms_creation.settings import READ_MS
from helpers.tms_creation.values import norm
from helpers.tms_creation.base import _Stop


class DialogsMixin:
    """The action bar, tabs and BC message dialogs."""

    # ── action bar, dialogs ─────────────────────────────────────────────────

    def action_btn(self, label):
        loc = self.f.locator(f'button[aria-label="{label}"]')
        hits = []
        for b in loc.all()[:25]:
            try:
                if b.is_visible() and bool(b.evaluate(tms_nav._ON_TOP_JS)):
                    hits.append(b)
            except Exception:
                continue
        for b in hits:
            if b.get_attribute("data-top-level-action", timeout=READ_MS) == "true":
                return b
        return hits[0] if hits else None

    def click_action(self, label, timeout=8.0):
        b = self.until(lambda: self.action_btn(label), timeout)
        if not b:
            raise _Stop(f'Button "{label}" not found')
        b.scroll_into_view_if_needed()
        b.click()
        self.wait(0.4)

    def open_tab(self, tab, expect):
        for i in range(3):
            t = self.until(lambda: self.action_btn(tab), 5.0)
            if not t:
                raise _Stop(f'Tab "{tab}" not found')
            t.click(force=(i > 0))
            if self.until(lambda: self.action_btn(expect), 3.0):
                return
        raise _Stop(f'"{expect}" not visible after opening tab "{tab}"')

    def message_dialog(self, exclude=None):
        for d in self.f.locator('[role="alertdialog"], [role="dialog"], main.task-dialog, .ms-nav-dialog').all()[:20]:
            try:
                if not d.is_visible():
                    continue
                if d.evaluate("e => !!(e.closest('form[controlname=\"Go4TMS Copy Order\"]') || e.matches('form[controlname=\"Go4TMS Copy Order\"]'))"):
                    continue
                if re.search(r"go to today|selected date", d.inner_text(timeout=300) or "", re.I):
                    continue
                for b in d.locator("button").all():
                    if b.is_visible() and re.match(r"^(ok|yes|close)$", norm(b.inner_text(timeout=300))):
                        return d
            except Exception:
                continue
        return None

    def handle_messages(self, section, timeout=8.0):
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            d = self.message_dialog()
            if not d:
                self.wait(0.3)
                continue
            text = re.sub(r"\s+", " ", d.inner_text(timeout=READ_MS) or "").strip()[:200]
            btns = [b for b in d.locator("button").all() if b.is_visible()]
            pick = next((b for w in ("yes", "ok", "close") for b in btns if norm(b.inner_text(timeout=READ_MS)) == w), None)
            self.L(section, Field="Message", Value=text, Status="Clicked " + (pick.inner_text(timeout=READ_MS).strip() if pick else "?"))
            if pick:
                pick.click()
            self.until(lambda: not d.is_visible(), 4.0)
            self.wait(0.8)
