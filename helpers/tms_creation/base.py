"""
Creation's core (CreationBase) and the internal stop signal.

Part of helpers/tms_creation (see __init__.py for the whole flow).
"""
import logging
import re
import time

from helpers import tms_nav

from helpers.tms_creation.settings import ACTION_TIMEOUT, READ_MS
from helpers.tms_creation.page_js import _JS_NORM, _JS_VIS, _TAG_JS
from helpers.tms_creation.fields import _BC_MARKERS, _INPUT
from helpers.tms_creation.values import norm
from helpers.best_effort import ignored

logger = logging.getLogger("tms_creation")


class _Stop(Exception):
    """A step that cannot be skipped failed; the run stops with this message."""


class CreationBase:
    """The core every step builds on: state, logging, waiting, typing, lookups, card fields."""

    def __init__(self, page, frame, job, log=None):
        self.pg = page
        try:
            page.set_default_timeout(int(ACTION_TIMEOUT * 1000))        # no single call may stall for Playwright's 30 s
        except Exception as exc:
            ignored(logger, "setting the default action timeout", exc)
        self._frame = frame
        self.job = job
        self.data = job["data"]
        self.containers = job["containers"]
        self.copies = len(self.containers) - 1
        self.calc = job.get("calcRevenues", True) is not False
        self.started = time.monotonic()
        self._step = None                                # (heading, start time) of the step in progress
        self.emit = log or (lambda kind, msg: None)
        self.log_rows: list[dict] = []
        self.orders: dict[str, str] = {}
        self.order_errors: list[str] = []                # copies whose edit failed (the others were still done)
        self.file_no: str | None = None
        self.cur = 0
        self.cur_no = ""
        self.first_no = ""                               # the number of the order the flow created first (the original)

    # ── plumbing ────────────────────────────────────────────────────────────

    def L(self, section, **kw):
        self.log_rows.append({"Order": self.cur, "No": self.cur_no, "Section": section, **kw})

    def head(self, text):
        """A new step starts: first close the previous one (log how long IT took), then announce this one."""
        now = time.monotonic()
        self._close_step(now)
        self._step = (text, now)
        self.msg_watch(True)
        self.emit("flow", f"{text}  ·  starts at {int(now - self.started)}s")

    def _close_step(self, now=None):
        if not self._step:
            return
        now = now or time.monotonic()
        name, t0 = self._step
        self._step = None
        took = f"{now - t0:.0f}s"
        self.L("Timing", Field=name, Value=took, Status="OK")      # kept in the job's log table too
        self.emit("flow", f"⏱ {name} took {took}")

    def wait(self, seconds):
        """No job time limit: a job runs until it finishes or a step fails (each single action still times out)."""
        self.pg.wait_for_timeout(int(seconds * 1000))

    def until(self, fn, timeout=8.0, step=0.15):
        """Poll fn() until it returns something truthy (returned) or `timeout` seconds pass (None)."""
        t = time.monotonic()
        while time.monotonic() - t < timeout:
            try:
                v = fn()
            except Exception:
                v = None
            if v:
                return v
            self.wait(step)
        return None

    @property
    def f(self):
        """The frame BC is rendered in. BC can rebuild it between views, so re-find it when it has gone."""
        fr = self._frame
        try:
            if not fr.is_detached() and fr.locator(_BC_MARKERS).count():
                return fr
        except Exception as exc:
            ignored(logger, "checking the BC frame", exc)
        for cand in reversed(self.pg.frames):
            try:
                if cand.locator(_BC_MARKERS).count():
                    self._frame = cand
                    return cand
            except Exception:
                continue
        return fr

    def top(self, selector, **kw):
        """First match that is showing AND on top (BC stacks pages; covered ones still count as visible)."""
        return tms_nav._on_top_match(self.f.locator(selector, **kw))

    def tag(self, selector, tag, text=None, last=True):
        """ONE page round-trip: tag the last (or first) visible element matching `selector` (and, if given, whose text
        matches the regex `text`) and return a locator for it, or None. Replaces looping over elements from Python."""
        try:
            ok = self.f.evaluate(_TAG_JS, [selector, tag, text, last])
        except Exception:
            return None
        return self.f.locator(f'[data-pw="{tag}"]').first if ok else None

    def shown(self, selector):
        """Last visible match (dialogs / the newest view are last in the DOM)."""
        return self.tag(selector, "s%d" % (abs(hash(selector)) % 100000))

    # ── typing / committing ─────────────────────────────────────────────────

    def type_text(self, el, value):
        try:
            el.click(timeout=3000)
        except Exception:
            el.focus()
        el.fill("")
        el.press_sequentially(str(value), delay=20)

    def type_customer(self, el, value):
        """Customer No. only: it is the first field on a freshly opened card and BC can swallow the first keystrokes
        ("K0014043" became "043"), so wait 1 second after clicking it before typing. Everything else is typed as before."""
        value = str(value)
        try:
            el.click(timeout=3000)
        except Exception:
            el.focus()
        el.fill("")
        self.wait(1.0)
        el.press_sequentially(value, delay=20)
        if norm(value) not in norm(el.input_value(timeout=READ_MS)):    # still wrong: set it in one go instead (what the JS script does)
            el.fill(value)

    def tab(self):
        self.pg.keyboard.press("Tab")
        self.wait(0.1)

    def dropdown_open(self):
        """Is a lookup dropdown (a table captioned "lookupform ...") showing?"""
        try:
            return bool(self.f.evaluate("() => {" + _JS_VIS + r"""
              return [...document.querySelectorAll('table.ms-nav-grid-data-table')].some(t =>
                /^lookupform/i.test((t.querySelector('caption') || {}).textContent || '') && vis(t)); }"""))
        except Exception:
            return False

    def dropdown_link(self, code):
        """The dropdown row link whose text is exactly `code`, tagged and returned as a locator (or None)."""
        try:
            ok = self.f.evaluate("([code]) => {" + _JS_VIS + _JS_NORM + r"""
              document.querySelectorAll('[data-pw="dd"]').forEach(e => e.removeAttribute('data-pw'));
              for (const t of document.querySelectorAll('table.ms-nav-grid-data-table')) {
                if (!/^lookupform/i.test((t.querySelector('caption') || {}).textContent || '') || !vis(t)) continue;
                for (const a of t.querySelectorAll('tbody tr[role=row] td a.stringcontrol-read'))
                  if (norm(a.textContent) === norm(code)) { a.setAttribute('data-pw', 'dd'); return true; }
              }
              return false; }""", [code])
        except Exception:
            return None
        return self.f.locator('[data-pw="dd"]').first if ok else None

    def commit_lookup(self, el, value, read, after=None):
        """The value is typed: press Tab — BC takes the first match of the dropdown — and move on. No read-back and no
        retry here. `after()` runs straight after the Tab (the Country fields use it to answer BC's VAT question,
        which opens the moment the value is accepted)."""
        self.tab()
        if after:
            after()
        self.wait(0.3)
        return True

    def pick_lookup(self, value):
        """After typing `value` into a lookup: click the matching row of the dropdown. False if none showed."""
        link = self.until(lambda: self.dropdown_link(value), 4.0)
        if not link:
            return False
        link.click()
        if not self.until(lambda: not self.dropdown_open(), 2.5):
            again = self.dropdown_link(value)
            if again:
                again.click()
            self.until(lambda: not self.dropdown_open(), 2.5)
        self.wait(0.2)
        return True

    def calendars(self):
        """[1] while a date-picker callout is open, else [] (one page round-trip)."""
        try:
            open_ = self.f.evaluate("() => {" + _JS_VIS + r"""
              return [...document.querySelectorAll('[role="dialog"], .ms-Callout, .ms-Layer')]
                .some(e => vis(e) && /go to today|selected date/i.test(e.innerText || '')); }""")
        except Exception:
            return []
        return [1] if open_ else []

    def close_date_picker(self):
        for _ in range(3):
            if not self.calendars():
                return
            self.pg.keyboard.press("Escape")
            if self.until(lambda: not self.calendars(), 0.8):
                return
            neutral = self.input_of("OrderDescription2") or self.input_of("OrderDescription")
            if neutral:
                try:
                    neutral.click(timeout=2000)
                except Exception as exc:
                    ignored(logger, "clicking a neutral field to close the date picker", exc)
            self.until(lambda: not self.calendars(), 0.8)

    def blur_active(self):
        try:
            self.f.evaluate("() => { const a = document.activeElement; if (a && a !== document.body) a.blur(); }")
        except Exception as exc:
            ignored(logger, "leaving the active field", exc)

    # ── card fields ─────────────────────────────────────────────────────────

    def container(self, cn, caption=None):
        hit = self.tag(f'.ms-nav-edit-control-container[controlname="{cn}"]', "c_" + re.sub(r"\W", "_", cn))
        if hit is not None:
            return hit
        if not caption:
            return None
        return self.tag(".ms-nav-edit-control-container", "cap_" + re.sub(r"\W", "_", caption),
                        text="^" + re.escape(caption))          # slow path only for a field not found by its controlname

    def input_of(self, cn, caption=None):
        c = self.container(cn, caption)
        if not c:
            return None
        el = c.locator(_INPUT).first
        try:
            if el.count() and el.is_enabled() and el.is_editable():
                return el
        except Exception as exc:
            ignored(logger, "checking a field is editable", exc)
        return None

    def field_value(self, cn, caption=None):
        c = self.container(cn, caption)
        if not c:
            return ""
        inp = c.locator("input:not([type=checkbox]):not([type=hidden]), select").first
        try:
            if inp.count():
                if inp.evaluate("e => e.tagName") == "SELECT":
                    return (inp.evaluate("e => e.options[e.selectedIndex]?.textContent || ''") or "").strip()
                return (inp.input_value(timeout=READ_MS) or "").strip()
            return (c.locator(".stringcontrol-read").first.inner_text(timeout=500) or "").replace(" ", " ").strip()
        except Exception:
            return ""

    def show_more(self):
        """Opens the hidden General fields (VGM Closing ... sit behind "Show more" on some cards)."""
        try:
            clicked = self.f.evaluate("""() => {
              const b = [...document.querySelectorAll('button[title="Show more fields"]')].find(e => e.offsetParent !== null)
                     || document.querySelector('button[title="Show more fields"]');
              if (!b) return false; b.click(); return true; }""")
        except Exception:
            clicked = False
        if clicked:
            self.L("General", Field="Show more", Status="OK — clicked to show the hidden fields")
            self.wait(1.0)
            return
        for el in self.f.locator("a, button, span").all()[:200]:
            try:
                if norm(el.inner_text(timeout=200)) == "show more" and el.is_visible():
                    el.click()
                    self.wait(1.0)
                    return
            except Exception:
                continue

    # Sets a field's value the way the browser's own setter does and tells BC (input + change) — for a combobox whose
    # typed text BC does not take (Transport Type); the same few lines that worked in the console.
    _NATIVE_SET_JS = """(e, v) => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(e, v);
      e.dispatchEvent(new Event('input', { bubbles: true }));
      e.dispatchEvent(new Event('change', { bubbles: true })); }"""

    def fill(self, label, cn, value, *, lookup=False, date=False, caption=None, vat=False, native=False):
        if not value:
            return
        cap = caption or label
        def visible_input():
            e = self.input_of(cn, cap)
            try:
                return e if e is not None and e.is_visible() else None
            except Exception:
                return None
        el = self.until(visible_input, 4.0)
        if not el:                                       # hidden behind "Show more" (VGM Closing on some cards)
            self.show_more()
            el = self.until(visible_input, 4.0)
        if not el:
            self.L("General", Field=label, Value=value, Status="NOT FOUND / READ-ONLY")
            return
        try:
            if el.evaluate("e => e.tagName") == "SELECT":
                # A fixed list (Traction Order ...): pick the option whose text equals the value, ignoring letter case
                # ("import" -> "Import"), and fail at once with the real options instead of waiting 15-30 s for a label
                # that does not exist.
                labels = el.evaluate("e => [...e.options].map(o => (o.textContent || '').trim())")
                pick = next((l for l in labels if norm(l) == norm(value)), None)
                if pick is None:
                    raise ValueError(f"'{value}' is not one of this field's options: {', '.join(l for l in labels if l)}")
                el.select_option(label=pick, timeout=4000)
                self.wait(0.1)
            elif native:
                el.evaluate(self._NATIVE_SET_JS, str(value))
                self.wait(0.3)
            else:
                self.type_text(el, value)
                if lookup:
                    self.commit_lookup(el, value, lambda: self.field_value(cn, cap),
                                       after=self.answer_vat_prompt if vat else None)
                else:
                    self.tab()
            self.wait(0.5)
            if date:
                self.close_date_picker()
            shown = self.field_value(cn, cap)
            ok = norm(value) in norm(shown) if date else norm(shown) == norm(value)
            self.L("General", Field=label, Value=value, Actual=shown, Status="OK" if ok else "CHECK")
            if self.dropdown_open():
                self.pg.keyboard.press("Escape")
                self.until(lambda: not self.dropdown_open(), 1.5)
        except Exception as e:
            self.L("General", Field=label, Value=value, Status=str(e).splitlines()[0])
