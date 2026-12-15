"""
Step 1: the General tab.

Part of helpers/tms_creation (see __init__.py for the whole flow).
"""
import logging
import re

from engine import catalog

from helpers.tms_creation.settings import FAST_GENERAL, READ_MS
from helpers.tms_creation.values import norm
from helpers.tms_creation.base import _Stop
from helpers.best_effort import ignored

logger = logging.getLogger("tms_creation")


class GeneralMixin:
    """1) General: customer and trade lane, the General fields, VAT prompts, the quick fill."""

    # ── 1) general ──────────────────────────────────────────────────────────

    def tradelane_dialog(self):
        for m in self.f.locator("main.task-dialog").all()[:10]:
            try:
                if m.is_visible() and m.locator('[title="TMS Tradelanes"]').count():
                    return m
            except Exception:
                continue
        return None

    def customer_and_tradelane(self, R):
        cust = self.until(lambda: self.input_of("CustomerNo") or self.input_of("CustomerName"), 5.0)
        if not cust:
            self.show_more()
            cust = self.until(lambda: self.input_of("CustomerNo") or self.input_of("CustomerName"), 3.0)
        if not cust:
            raise _Stop("Customer No. input not found (is the card in edit mode?)")
        self.type_customer(cust, R["customer"])
        shown = cust.input_value(timeout=READ_MS)
        if norm(R["customer"]) not in norm(shown):       # never press Enter on a customer that is not the one asked for
            raise _Stop(f"Customer No. field shows '{shown}' instead of '{R['customer']}' — BC did not take the typed value")
        cust.press("Enter")
        dlg = self.until(self.tradelane_dialog, 5.0)
        if not dlg:
            cust.focus(); cust.press("Tab")
            dlg = self.until(self.tradelane_dialog, 5.0)
        if not dlg:
            nxt = self.input_of("OrderDescription")
            if nxt:
                nxt.click()
            dlg = self.until(self.tradelane_dialog, 5.0)
        if not dlg:
            raise _Stop("TMS Tradelanes dialog did not open.")
        self.emit("flow", "✅ Tradelane popup open")

        lane = R["tradelane"]

        # The pop-up is redrawn (or closes itself) while it is read: a row or link found a moment ago can be gone, and
        # Locator.text_content then waits its default 30 s and raises. Read with a short timeout and treat "gone" as
        # "not there (yet)" — the callers poll again, or find the pop-up closed.
        def text_of(a):
            try:
                return (a.text_content(timeout=1000) or "").strip()
            except Exception:
                return None

        def row():
            try:
                d = self.tradelane_dialog()
                if not d:
                    return None
                for r in d.locator("table.ms-nav-grid-data-table tbody tr[role=row]").all():
                    for a in r.locator("td a.stringcontrol-read").all():
                        if text_of(a) == lane:
                            return r
            except Exception as exc:
                ignored(logger, "finding the trade lane row", exc)
            return None

        def link():
            try:
                r = row()
                if not r:
                    return None
                for a in r.locator("td a.stringcontrol-read").all():
                    if text_of(a) == lane:
                        return a
            except Exception as exc:
                ignored(logger, "finding the trade lane link", exc)
            return None

        def selected(r):
            return bool(r) and (r.get_attribute("aria-selected", timeout=READ_MS) == "true"
                                or "real-current" in (r.get_attribute("class", timeout=READ_MS) or ""))

        if not self.until(row, 8.0):
            d = self.tradelane_dialog()
            seen = []
            if d:
                try:
                    for a in d.locator("table.ms-nav-grid-data-table tbody tr[role=row] td a.stringcontrol-read").all()[:20]:
                        seen.append(text_of(a) or "")
                except Exception as exc:
                    ignored(logger, "listing the trade lanes shown", exc)
            cust_now = self.field_value("CustomerNo")
            raise _Stop(f"Trade lane row not found: {lane} (Customer No. shows '{cust_now}'; the pop-up lists: {', '.join(seen) or 'nothing'})")
        self.wait(0.5)
        def lane_in_field():
            """The order card already shows the chosen trade lane: the choice went through, whatever the pop-up does."""
            c = self.container("TradeLaneNo")
            try:
                return bool(c) and norm(lane) in norm((c.inner_text(timeout=READ_MS) or "") + " " + (
                    c.locator("input").first.input_value(timeout=READ_MS) if c.locator("input").count() else ""))
            except Exception:
                return False

        def popup_gone():
            return not self.tradelane_dialog() or lane_in_field()

        closed = False
        for _ in range(3):
            a = link()
            if not a:
                closed = bool(self.until(popup_gone, 0.5))
                break
            # The click that picks the lane can succeed and the pop-up still take several seconds to close (a slow
            # machine): a second click on a link that is already going away must never be waited for or fail the run.
            try:
                a.evaluate("e => e.click()")             # in the page: no scrolling, never lands on another row
            except Exception as exc:
                ignored(logger, "clicking the trade lane", exc)
            closed = bool(self.until(popup_gone, 10.0))
            if closed:
                break
        if not closed:
            r = row()
            if r and not selected(r):
                cell = r.locator("td[role=gridcell] span.stringcontrol-read").first
                try:
                    if cell.count():
                        cell.evaluate("e => e.click()")
                except Exception as exc:
                    ignored(logger, "selecting the trade lane row", exc)
                self.until(lambda: selected(row()), 3.0)
                self.wait(0.8)
            d = self.tradelane_dialog()
            ok = None
            if d and not selected(row()):
                raise _Stop(f"Trade lane {lane} could not be selected in the pop-up — not confirming another lane")
            if d:
                ok = d.locator(".ms-nav-actionbar-container button.highlight-btn").first
                if not ok.count():
                    ok = d.locator(".ms-nav-actionbar-container button", has_text=re.compile(r"^\s*ok\s*$", re.I)).first
                try:
                    if ok.count():
                        ok.click(timeout=3000)
                except Exception as exc:
                    ignored(logger, "clicking OK on the trade lane list", exc)
            closed = bool(self.until(popup_gone, 5.0))
        if not closed:
            r = row()
            try:
                if r and selected(r):
                    r.locator("td[role=gridcell] span.stringcontrol-read").first.dblclick(timeout=3000)
            except Exception as exc:
                ignored(logger, "double-clicking the trade lane row", exc)
            closed = bool(self.until(popup_gone, 6.0))
        if not closed:
            raise _Stop("Tradelane popup could not be closed automatically.")
        self.emit("flow", "✅ Tradelane selected")

        def shown_lane():
            c = self.container("TradeLaneNo")
            if not c:
                return False
            txt = c.inner_text(timeout=READ_MS) or ""
            try:
                inp = c.locator("input").first
                txt += " " + (inp.input_value(timeout=READ_MS) if inp.count() else "")
            except Exception as exc:
                ignored(logger, "reading the trade lane field", exc)
            return norm(lane) in norm(txt)

        if self.until(shown_lane, 8.0):
            self.L("General", Field="Trade Lane No.", Value=lane, Status="OK")
            self.wait(1.2)
            self.announce_first_order()
            return
        c = self.container("TradeLaneNo")
        try:
            got = (c.locator("input").first.input_value(timeout=READ_MS) if c and c.locator("input").count()
                   else (c.inner_text(timeout=READ_MS) if c else "")).strip()
        except Exception:
            got = ""
        self.L("General", Field="Trade Lane No.", Value=lane, Actual=got, Status="WRONG")
        self.announce_first_order()                          # the number is kept, so the order can be found in TMS
        raise _Stop(f"Trade lane is '{got or 'empty'}' instead of {lane} — stopped before filling the order; "
                    "correct or delete it in TMS")

    def announce_first_order(self):
        """The customer + trade lane are chosen, so BC has created the order and shows its number in the header.
        Hand it to the platform now (log kind 'tms_no' is saved to the database) — a later failure then still
        leaves the number behind."""
        no = self.until(self.card_no, 15.0)
        if not no:
            self.L("General", Field="TMS No. (new order)",
                   Status="CHECK — number not shown after the trade lane was selected")
            return
        self.cur_no = self.first_no = no
        self.L("General", Field="TMS No. (new order)", Value=no, Status="OK")
        self.emit("tms_no", no)

    def answer_vat_prompt(self, timeout=3.0):
        """BC asks "…update the VAT Posting Groups…?" after the country fields change. Yes, inside that dialog only."""
        def dlg():
            for d in self.f.locator(".message-dialog").all()[:10]:
                try:
                    if d.is_visible() and re.search(r"VAT Posting Groups", d.inner_text(timeout=500) or "", re.I):
                        return d
                except Exception:
                    continue
            return None
        d = self.until(dlg, timeout, 0.1)
        if not d:
            return False
        yes = d.locator("button", has_text=re.compile(r"^\s*yes\s*$", re.I)).first
        if not yes.count():
            self.L("General", Field="VAT Posting Groups prompt", Status="CHECK — dialog has no Yes button")
            return False
        yes.click()
        gone = self.until(lambda: not dlg(), 4.0)
        self.L("General", Field="VAT Posting Groups prompt", Value="Yes",
               Status="OK — answered Yes" if gone else "CHECK — dialog still open after Yes")
        self.wait(0.5)
        return True

    def general_tab(self, R):
        self.head("1) GENERAL")
        self.customer_and_tradelane(R)
        if FAST_GENERAL:
            self.general_fast(R)
        else:
            for f in catalog.GENERAL:                   # every General field, in the catalogue's order (engine/catalog.py)
                self.fill(f.label, f.control, R.get(f.key), **catalog.fill_options(f))
        self.close_date_picker()
        self.blur_active()
        self.wait(1.5)

    # ── quick General fill: every field set from inside the page, one after the other ───────────────────────────────
    # Sets each field the way the browser's own setter does and tells BC (input + change + blur); a fixed list (SELECT)
    # gets the option whose text matches. One field after the other: the next is set only once the page has been still
    # for 400 ms (BC has taken the previous one), at most 3 s each.
    # Returns {controlname: "set" | "missing" | "readonly" | "options: ..."}.
    _GENERAL_PUT_JS = r"""async (items) => {
      const norm = s => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
      const vis = e => { const r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2; };
      const sleep = ms => new Promise(r => setTimeout(r, ms));
      const settle = async () => {
        const t0 = Date.now(); let changed = t0;
        const w = new MutationObserver(() => { changed = Date.now(); });
        w.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true });
        while (Date.now() - t0 < 3000 && (Date.now() - t0 < 250 || Date.now() - changed < 400)) await sleep(80);
        w.disconnect();
      };
      const out = {};
      for (const [cn, value] of items) {
        if (Object.keys(out).length) await settle();
        const box = [...document.querySelectorAll('.ms-nav-edit-control-container')]
          .filter(c => c.getAttribute('controlname') === cn && vis(c)).pop();
        const input = box && box.querySelector('input:not([type=checkbox]):not([type=hidden]), select');
        if (!input) { out[cn] = 'missing'; continue; }
        if (input.disabled || input.readOnly) { out[cn] = 'readonly'; continue; }
        try {
          input.focus();
          if (input.tagName === 'SELECT') {
            const o = [...input.options].find(o => norm(o.textContent) === norm(value));
            if (!o) { out[cn] = 'options: ' + [...input.options].map(o => o.textContent.trim()).filter(Boolean).join(', '); continue; }
            input.value = o.value;
          } else {
            Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, value);
          }
          input.dispatchEvent(new Event('input', { bubbles: true }));
          input.dispatchEvent(new Event('change', { bubbles: true }));
          input.blur();
          out[cn] = 'set';
        } catch (e) { out[cn] = 'error: ' + e.message; }
      }
      return out; }"""

    # What every General field shows now, in one page round-trip: {controlname: text, or null when not on the card}.
    _GENERAL_READ_JS = r"""(cns) => {
      const vis = e => { const r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2; };
      const out = {};
      for (const cn of cns) {
        const box = [...document.querySelectorAll('.ms-nav-edit-control-container')]
          .filter(c => c.getAttribute('controlname') === cn && vis(c)).pop();
        if (!box) { out[cn] = null; continue; }
        const el = box.querySelector('input:not([type=checkbox]):not([type=hidden]), select');
        if (!el) { out[cn] = ((box.querySelector('.stringcontrol-read') || {}).innerText || '').trim(); continue; }
        out[cn] = ((el.tagName === 'SELECT' ? (el.options[el.selectedIndex] || {}).textContent : el.value) || '').trim();
      }
      return out; }"""

    # BC shows message boxes at moments nobody can predict: "...update the VAT Posting Groups...?" after a country is
    # set (seen a minute later, in the Lines step), "Booking Reference ... is already used in order ..." after the
    # booking ref, and others. While one is open BC takes no input, so everything typed after it is lost. For the
    # whole run a watcher in the page answers them the moment they appear: OK (or Close) on a message, Yes on a
    # question. Only a real message box is touched: BC's .message-dialog with no field, list or grid in it (never the
    # Trade Lanes / Copy Order / date picker dialogs). A question about deleting, cancelling or discarding is never
    # answered (the Truck-row removal answers its own "Go ahead and delete?"). Every answered text is kept in the page
    # and taken into the job log by msg_watch() at each step.
    # _MSG_WATCH_JS(true) starts it (again, when BC rebuilt the page; a running one is kept), (false) stops it; both
    # return {clicks, log: [[button, text] ...]} and empty the log.
    _MSG_WATCH_JS = r"""(on) => {
      const drain = () => { const log = window.__pwMsgLog || []; window.__pwMsgLog = [];
        return { clicks: window.__pwMsgClicks || 0, log }; };
      if (on && window.__pwMsgObs) return drain();
      if (window.__pwMsgObs) { window.__pwMsgObs.disconnect(); clearInterval(window.__pwMsgTimer); window.__pwMsgObs = null; }
      if (!on) return drain();
      window.__pwMsgClicks = window.__pwMsgClicks || 0;
      window.__pwMsgLog = window.__pwMsgLog || [];
      const NEVER = /\b(delete|deleting|remove|cancel|discard|undo|revert|without saving)\b/i;
      const label = b => (b.innerText || b.textContent || '').trim().toLowerCase();
      const check = () => {
        for (const d of document.querySelectorAll('.message-dialog')) {
          const r = d.getBoundingClientRect();
          if (r.width < 3 || r.height < 3) continue;
          if (d.querySelector('input:not([type=hidden]), select, textarea, table, [role="grid"]')) continue;
          const text = ((d.querySelector('.dialog-content') || d).innerText || '').replace(/\s+/g, ' ').trim();
          const btns = [...d.querySelectorAll('.dialog-action-bar button, button')]
            .filter(b => b.getClientRects().length && !b.disabled);
          const names = btns.map(label);
          let pick = null;
          if (names.includes('yes')) { if (NEVER.test(text)) continue; pick = btns[names.indexOf('yes')]; }
          else if (names.includes('ok')) pick = btns[names.indexOf('ok')];
          else if (names.includes('close') && btns.length === 1) pick = btns[0];
          if (!pick || pick.dataset.pwMsg) continue;
          pick.dataset.pwMsg = '1';
          pick.click();
          window.__pwMsgClicks++;
          window.__pwMsgLog.push([pick.innerText.trim(), text.slice(0, 300)]);
        }
      };
      // a short delay after a change: BC builds the box first, a click before its button is live is lost
      let t = null;
      window.__pwMsgObs = new MutationObserver(() => { clearTimeout(t); t = setTimeout(check, 200); });
      window.__pwMsgObs.observe(document.body, { subtree: true, childList: true });
      window.__pwMsgTimer = setInterval(check, 800);   // also a box BC only un-hides (no new nodes)
      check();
      return drain(); }"""

    def msg_watch(self, on):
        """Start (or keep) / stop the message watcher, and log what it answered since the last call."""
        try:
            r = self.f.evaluate(self._MSG_WATCH_JS, bool(on)) or {}
        except Exception:
            return 0
        for button, text in r.get("log") or []:
            vat = bool(re.search(r"VAT Posting Groups", text or "", re.I))
            self.L("General" if vat else "Message", Field="VAT Posting Groups prompt" if vat else "TMS message",
                   Value=text, Status=f"OK — clicked {button}, flow went on")
            if not vat:
                self.emit("flow", f"TMS message answered ({button}): {text[:160]}")
        self._msg_seen = max(getattr(self, "_msg_seen", 0), r.get("clicks") or 0)
        return r.get("clicks") or 0

    def general_now(self, fields):
        try:
            return self.f.evaluate(self._GENERAL_READ_JS, [f.control for f in fields]) or {}
        except Exception:
            return {}

    @staticmethod
    def _general_same(f, want, shown):
        if shown is None:
            return False
        if f.kind == "date":                             # day / month / year as numbers; any time TMS adds is ignored
            if shown.strip() == want.strip():
                # exactly what was set: BC has not taken it yet (it rewrites a date it takes: "16/12/2026 0:00") —
                # a date left like this was lost when the card was saved (seen: Closing / VGM empty on the copy)
                return False
            return [int(x) for x in re.findall(r"\d+", shown)[:3]] == [int(x) for x in re.findall(r"\d+", want)[:3]]
        return norm(shown) == norm(want)

    def general_fast(self, R):
        """All General fields after the trade lane set from inside the page (about a second each instead of ~3 s; the
        countries last), then read back:
        a field BC dropped is set again on its own, and one that still is not right is typed the old way (fill)."""
        fields = [f for f in catalog.GENERAL if R.get(f.key)]
        if not fields:
            return
        fields.sort(key=lambda f: f.vat)                 # the countries last: BC's VAT question comes after them
        values = {f.control: str(R[f.key]) for f in fields}
        try:                                             # VGM Closing ... can sit behind "Show more"
            if self.f.evaluate("""() => { let n = 0; document.querySelectorAll('button[title="Show more fields"]').forEach(b => {
                  const r = b.getBoundingClientRect(); if (r.width > 2 && r.height > 2) { b.click(); n++; } }); return n; }"""):
                self.wait(1.2)
        except Exception as exc:
            ignored(logger, "opening Show more fields", exc)
        how: dict[str, str] = {}
        self.msg_watch(True)
        try:
            try:
                put = self.f.evaluate(self._GENERAL_PUT_JS, [[f.control, values[f.control]] for f in fields]) or {}
            except Exception as e:
                logger.info("quick General fill failed: %s", e)
                put = {}
            self.wait(2.0)                               # BC saves the last changes (the VAT question is answered)
            self._general_messages()
            now = self.general_now(fields)
            for f in fields:
                if self._general_same(f, values[f.control], now.get(f.control)):
                    how[f.control] = "quick"
            # 2nd round: only the dropped ones, one at a time
            for f in fields:
                if f.control in how or put.get(f.control) in ("missing", "readonly") or \
                        str(put.get(f.control, "")).startswith("options"):
                    continue
                try:
                    self.f.evaluate(self._GENERAL_PUT_JS, [[f.control, values[f.control]]])
                except Exception:
                    continue
                self.wait(1.5)
                self._general_messages()
                if self._general_same(f, values[f.control], self.general_now([f]).get(f.control)):
                    how[f.control] = "quick, 2nd try"
            # 3rd: what still is not right is typed the proven (slow) way; fill() logs it itself
            for f in fields:
                if f.control in how:
                    continue
                opts = catalog.fill_options(f)
                opts.pop("vat", None)                    # the watcher answers the VAT question
                self.L("General", Field=f.label, Value=values[f.control],
                       Actual=str(put.get(f.control) or ""), Extra="quick fill did not take — typing it")
                self.fill(f.label, f.control, values[f.control], **opts)
            self.wait(1.0)
        finally:
            self.msg_watch(True)                         # stays on: finish() reports how often it answered
        now = self.general_now(fields)
        for f in fields:
            if f.control not in how:
                continue
            ok = self._general_same(f, values[f.control], now.get(f.control))
            self.L("General", Field=f.label, Value=values[f.control], Actual=now.get(f.control) or "",
                   Extra=how[f.control], Status="OK" if ok else "CHECK")

    def _general_messages(self):
        """Close an error box BC showed for a value (the VAT question is the watcher's) and log its text."""
        try:
            d = self.message_dialog()
            if d and not re.search(r"VAT Posting Groups", d.inner_text(timeout=500) or "", re.I):
                self.handle_messages("General", 1.0)
        except Exception as exc:
            ignored(logger, "closing a message box", exc)
