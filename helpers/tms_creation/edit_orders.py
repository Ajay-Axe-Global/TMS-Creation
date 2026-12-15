"""
Step 11: editing every order after the copy.

Part of helpers/tms_creation (see __init__.py for the whole flow).
"""
import logging
import re

from helpers.flow_errors import FlowFailed

from helpers.tms_creation.settings import READ_MS
from helpers.tms_creation.page_js import _CARGO_FILL_JS, _CARGO_INPUT_JS, _JS_NORM, _JS_VIS
from helpers.tms_creation.fields import CARGO_TEXT, PER_ORDER_GENERAL, REQUIRED, _CARGO_CONTROLS, _NUMBER_COLUMNS
from helpers.tms_creation.values import _parse_num, norm
from helpers.tms_creation.base import _Stop
from helpers.best_effort import ignored

logger = logging.getLogger("tms_creation")


class EditOrdersMixin:
    """11) Edit every order: container, seal, per-order changes, checks."""

    # ── 11) edit every order ────────────────────────────────────────────────

    def edit_item(self):
        """The visible "Edit" entry of the ⋮ menu, tagged and returned (or None) — one page round-trip."""
        try:
            ok = self.f.evaluate("() => {" + _JS_VIS + _JS_NORM + r"""
              document.querySelectorAll('[data-pw="edititem"]').forEach(e => e.removeAttribute('data-pw'));
              for (const li of document.querySelectorAll('li[role="menuitem"]')) {
                const t = li.querySelector('.ms-nav-ctxmenu-title');
                if (t && vis(li) && norm(t.textContent) === 'edit') { li.setAttribute('data-pw', 'edititem'); return true; }
              }
              return false; }""")
        except Exception:
            return None
        return self.f.locator('[data-pw="edititem"]').first if ok else None

    def open_first_row(self):
        rows = self.until(self.list_rows, 8.0, 0.2)
        if not rows:
            raise _Stop("No order rows on the list")
        want = getattr(self, "filter_value", "")
        texts = self.list_texts()
        idx = next((i for i, t in enumerate(texts) if want and want in t), 0)       # first row of THIS file
        row = rows[min(idx, len(rows) - 1)]
        no = (row.locator('a[title^="Open record"]').first.text_content(timeout=READ_MS) or "").strip()
        self.emit("flow", f"→ opening {no} via ⋮ → Edit")
        row.scroll_into_view_if_needed()
        for i in range(3):
            if self.card_ready():
                break
            menu = row.locator('a[title="Show more options"]').first
            if not menu.count() or not menu.is_visible():
                row.locator("td").nth(2 if row.locator("td").count() > 2 else 0).click()
                self.wait(0.4)
                menu = row.locator('a[title="Show more options"]').first
            if not self.until(menu.count, 3.0, 0.2):
                raise _Stop('"Show more options" (⋮) not found on the first row')
            menu.click(force=(i > 0))
            item = self.until(self.edit_item, 3.0, 0.1)
            if not item:
                continue
            item.click()
            if self.until(self.card_ready, 10.0, 0.2):
                break
        if not self.card_ready():
            raise _Stop(f"Order card {no} did not open")
        self.wait(0.8)

    def next_btn(self):
        hits = []
        for b in self.f.locator('[id$="_next_record_button"]').all()[:10]:
            try:
                if b.is_visible() and b.is_enabled() and b.get_attribute("aria-disabled", timeout=READ_MS) != "true":
                    hits.append(b)
            except Exception:
                continue
        return hits[-1] if hits else None

    def go_next(self, prev_no):
        self.blur_active()
        self.wait(0.8)
        self.close_date_picker()
        moved = lambda: self.card_no() and self.card_no() != prev_no and self.container("Go4CTR codContainerNo")
        for attempt in range(3):
            b = self.until(self.next_btn, 5.0)
            if not b:
                raise _Stop("Next record button not found / disabled (last record?)")
            # A plain click waits up to 15 s for the button to be "stable / not covered"; BC keeps a busy overlay
            # or a callout over it while it saves the card, so that click timed out. Click it in the page instead
            # (as a user's click lands), and only fall back to the mouse once.
            try:
                b.evaluate("e => e.click()") if attempt < 2 else b.click(timeout=5000, force=True)
            except Exception as e:
                self.emit("flow", f"next record click {attempt + 1} failed: {str(e).splitlines()[0]}")
            if self.until(moved, 12.0):
                break
            self.blur_active()
        else:
            raise _Stop("Next record did not load (the ▶ next button was clicked 3 times)")
        self.wait(0.8)

    def edit_btn(self):
        return self.shown('button[aria-label="Edit"], button[title="Edit"], button[title^="Make changes"], '
                          'button[aria-label^="Make changes"], button[title^="Edit the"]')

    def ensure_edit(self):
        if self.input_of("Go4CTR codContainerNo"):
            return
        b = self.until(self.edit_btn, 4.0)
        if not b:
            raise _Stop("Card is read-only and the Edit (pencil) button was not found")
        b.click()
        if not self.until(lambda: self.input_of("Go4CTR codContainerNo"), 8.0):
            b.click(force=True)
            if not self.until(lambda: self.input_of("Go4CTR codContainerNo"), 8.0):
                raise _Stop("Card did not switch to edit mode")
        self.wait(0.8)

    def set_field(self, label, cn, value):
        """Type `value`, then READ IT BACK from the card (Section 'Verify'). Returns True when it stuck."""
        if not value:
            return True
        notes = []
        for attempt in range(2):
            el = self.until(lambda: self.input_of(cn), 6.0)
            if not el:
                self.L("Edit", Field=label, Value=value, Status="NOT FOUND / READ-ONLY")
                return False
            self.type_text(el, value)
            # A card that has just opened can swallow the keystrokes (the customer no. did: "K0014043" -> "043"). Tab on
            # an empty / half-typed LOOKUP field (Container No.) then takes the first entry of BC's list instead — that
            # is how a copy got "CSQU3054383". So the field must show exactly the value before Tab is pressed.
            try:
                typed = el.input_value(timeout=READ_MS)
            except Exception:
                typed = ""
            if norm(typed) != norm(value):
                el.fill(str(value))                      # set in one go
                notes.append(f"keys lost ('{typed}') — set in one go")
            self.tab()
            self.wait(1.2)
            # BC refused it ("… is not a valid Container No."): read the box, close it, and try once more
            d = self.message_dialog()
            if d is not None:
                try:
                    msg = re.sub(r"\s+", " ", d.inner_text(timeout=READ_MS) or "").strip()[:160]
                except Exception:
                    msg = "a message"
                notes.append(f"TMS said: {msg}")
                self.handle_messages("Edit", 2.0)
            now = self.field_value(cn)
            if norm(now) == norm(value):
                break
        ok = norm(now) == norm(value)
        self.L("Edit", Field=label, Value=value, Actual=now, Extra="; ".join(notes), Status="OK" if ok else "CHECK")
        return ok

    def verify_order(self, expected_container, expected_seal):
        """Final read-back of the order we just edited: number, container, seal, then the Lines."""
        no = self.card_no()
        got_c, got_s = self.field_value("Go4CTR codContainerNo"), self.field_value("Go4CTR Seal No")
        bad = []
        if no != self.cur_no:
            bad.append(f"card shows No. {no}, expected {self.cur_no}")
        if norm(got_c) != norm(expected_container):
            bad.append(f"Container No. is '{got_c}', expected '{expected_container}'")
        if expected_seal and norm(got_s) != norm(expected_seal):
            bad.append(f"Seal No. is '{got_s}', expected '{expected_seal}'")
        self.L("Verify", Field="Container / Seal", Value=f"{expected_container} / {expected_seal}",
               Actual=f"{got_c} / {got_s}", Status="OK" if not bad else "MISMATCH: " + "; ".join(bad))
        return not bad

    def check_lines(self):
        cap = "Lines"
        g = self.grid(cap)
        if not g:
            self.L("Check", Status="Lines grid not found")
            return
        heads = [norm(th.get_attribute("abbr", timeout=READ_MS)) for th in g.locator("thead tr:first-child th").all()]

        def cell(r, abbr):
            i = heads.index(norm(abbr)) if norm(abbr) in heads else -1
            tds = r.locator("td")
            if i < 0 or i >= tds.count():
                return None
            return self.cell_text(tds.nth(i)).replace(" ", " ").strip()
        count = 0
        for r in g.locator("tbody tr[role=row]").all():
            action = cell(r, "Action Code")
            if not action:
                continue
            count += 1
            need = REQUIRED.get(action.upper(), REQUIRED["*"])
            missing, hidden = [], []
            for abbr in need:
                v = cell(r, abbr)
                if v is None:
                    hidden.append(abbr)
                elif not v:
                    missing.append(abbr)
            self.L("Check", Line=action,
                   Field=f"{cell(r, 'Address No.') or '-'} {cell(r, 'Address Name') or ''}".strip(),
                   Actual=(f"Ref1: {cell(r, 'Order Line Ref 1') or '-'} | Booked: {cell(r, 'Booked DateTime From') or '-'} | "
                           f"Closing: {cell(r, 'Closing Date Time') or '-'}"),
                   Status=("MISSING: " + ", ".join(missing)) if missing else
                          (f"OK (column hidden: {', '.join(hidden)})" if hidden else "OK"))
        if not count:
            self.L("Check", Status="NO LINES")

    # What this order must carry versus what the template (first) order was filled with. Only the differences are
    # touched: usually just the Depot Out address, sometimes goods / quantity / weight.
    def wanted_changes(self, c):
        lines = {ln["action"].upper(): ln for ln in (self.data.get("lines") or [])}
        tmpl_out = (lines.get("DEPOT OUT") or {}).get("addressNo") or ""
        cargo = (self.data.get("cargo") or [{}])[0]
        changes = {}
        if c.get("depotOutNo") and c["depotOutNo"] != tmpl_out:
            changes["depot_out"] = c["depotOutNo"]
        tmpl_in = (lines.get("DEPOT IN") or {}).get("addressNo") or ""
        if c.get("depotInNo") and c["depotInNo"] != tmpl_in:
            changes["depot_in"] = c["depotInNo"]
        tmpl_in_ref = (lines.get("DEPOT IN") or {}).get("ref1") or ""
        if c.get("depotInRef") and c["depotInRef"] != tmpl_in_ref:
            changes["depot_in_ref"] = c["depotInRef"]
        out_line, in_line = lines.get("DEPOT OUT") or {}, lines.get("DEPOT IN") or {}
        if c.get("depotOutRef") and c["depotOutRef"] != (out_line.get("ref1") or ""):
            changes["depot_out_ref"] = c["depotOutRef"]
        if c.get("depotOutDate") and c["depotOutDate"] != (out_line.get("bookedFrom") or ""):
            changes["depot_out_date"] = c["depotOutDate"]
            if out_line.get("bookedUntil"):                  # Out Booked is both From and Until
                changes["depot_out_until"] = c["depotOutDate"]
        if c.get("depotInDate") and c["depotInDate"] != (in_line.get("bookedFrom") or ""):
            changes["depot_in_date"] = c["depotInDate"]
        if "UNLOAD" in lines and "depot_out_date" in changes:        # UNLOAD takes the Depot Out date
            changes["unload_date"] = changes["unload_until"] = changes["depot_out_date"]
        tmpl_other = self.data.get("otherLines") or {}               # the generated rows between Depot Out and Depot In
        if c.get("otherFrom") and c["otherFrom"] != (tmpl_other.get("bookedFrom") or ""):
            changes["other_date"] = c["otherFrom"]
            if c.get("otherUntil"):
                changes["other_until"] = c["otherUntil"]
        if c.get("remarks") and c["remarks"] != str(self.data.get("remarks") or ""):
            changes["remarks"] = c["remarks"]
        for key, value in (c.get("general") or {}).items():
            if value and value != str(self.data.get(key) or ""):
                changes["general:" + key] = value
        for key, dkey in (("goodNo", "goodNo"), ("quantity", "quantity"), ("grossWeight", "grossWeight"),
                          ("netWeight", "netWeight")):
            if str(c.get(key) or "") != str(cargo.get(dkey) or "") and c.get(key):
                changes[key] = str(c[key])
        # ADR Description / Description 2: also emptied when this container's goods are the other kind ("" = clear)
        for key, _col, _cn in CARGO_TEXT:
            if str(c.get(key) or "") != str(cargo.get(key) or ""):
                changes[key] = str(c.get(key) or "")
        return changes

    def clear_cell(self, caption, key, abbr):
        """Empty a grid cell and press Tab, so BC drops what hangs on it (an address no. clears its name and city)."""
        inp = self.cell_input(caption, key, abbr)
        inp.click()
        inp.fill("")
        self.pg.keyboard.press("Tab")
        self.wait(0.8)

    def replace_cell(self, section, line, caption, key, abbr, value, *, lookup=False, extra=None, check=None):
        try:
            self.clear_cell(caption, key, abbr)
        except Exception as e:
            self.L(section, Line=line, Field=abbr, Value=value, Status="ERROR clearing: " + str(e).splitlines()[0])
            return
        self.step(section, line, caption, key, abbr, value, lookup=lookup, settle=0.6, extra=extra, check=check)

    def cargo_fill(self, key, abbr, value):
        """Put `value` in an Order Cargo cell from inside the page (find the input by controlname, set it, Tab, blur).
        Raises _Stop when the cell cannot be reached."""
        cap = "Order Cargo"
        cn, idx = _CARGO_CONTROLS.get(abbr, ""), self.col_idx(cap, abbr)
        g = self.grid(cap)
        if g is None:
            raise _Stop("Order Cargo grid not found")
        ready = lambda click: self.grid(cap).evaluate(_CARGO_INPUT_JS, [key, cn, idx, click])     # noqa: E731
        if not ready(False):
            for _ in range(3):                               # click the cell in the page, wait for its input
                ready(True)
                if self.until(lambda: ready(False), 2.0, 0.1):
                    break
            else:
                raise _Stop(f'"{abbr}" cell not editable on row {key}')
        self.grid(cap).evaluate(_CARGO_FILL_JS, [key, cn, idx, value])
        self.wait(0.9)                                       # BC's round trip to the server

    def cargo_step(self, line, key, abbr, value, *, extra=None, check=None, clear=False):
        """One Order Cargo cell, filled in the page and read back for the log. `clear`: "" empties the cell."""
        if not value and not clear:
            return
        cap = "Order Cargo"
        number = None
        if value and abbr in _NUMBER_COLUMNS:
            sep = self.decimal_sep(cap)
            try:
                number = float(str(value).replace(",", "."))
                value = str(value).replace(",", ".").replace(".", sep)
            except ValueError:
                number = None
        now = lambda: self.cell_text(self.cell(cap, key, abbr))                                     # noqa: E731
        right = lambda: (self.until(check, 2.0) if check and value                                  # noqa: E731
                         else abs((_parse_num(now(), self.decimal_sep(cap)) or 0) - number) < 0.0005 if number is not None
                         else norm(now()) == norm(value))
        try:
            self.cargo_fill(key, abbr, value)
            ok = right()
            if not ok:                                       # once more
                logger.info("Cargo / %s: shows %r, filling again", abbr, now())
                self.cargo_fill(key, abbr, value)
                ok = right()
            self.L("Cargo", Line=line, Field=abbr, Value=value, Actual=now(), Extra=extra() if extra else "",
                   Status=("OK — emptied" if not value else "OK") if ok else "CHECK")
        except Exception as e:
            self.L("Cargo", Line=line, Field=abbr, Value=value, Status="ERROR: " + str(e).splitlines()[0])

    def apply_general(self, changes):
        """Correct this order's General fields (customer ref, vessel, dates ...) to its own container's values."""
        for key, (label, cn, opts) in PER_ORDER_GENERAL.items():
            if "general:" + key in changes:
                self.fill(label, cn, changes["general:" + key], **opts)

    def apply_changes(self, changes):
        """Correct this order's Lines / Order Cargo to its own container's values. Returns True if anything changed."""
        # (change, Lines action, the column corrected, is it a lookup): the address first, then the reference
        for change, action, abbr, lookup in (("depot_out", "DEPOT OUT", "Address No.", True),
                                             ("depot_in", "DEPOT IN", "Address No.", True),
                                             ("depot_out_ref", "DEPOT OUT", "Order Line Ref 1", False),
                                             ("depot_in_ref", "DEPOT IN", "Order Line Ref 1", False),
                                             ("depot_out_date", "DEPOT OUT", "Booked DateTime From", False),
                                             ("depot_out_until", "DEPOT OUT", "Booked DateTime Until", False),
                                             ("unload_date", "UNLOAD", "Booked DateTime From", False),
                                             ("unload_until", "UNLOAD", "Booked DateTime Until", False),
                                             ("depot_in_date", "DEPOT IN", "Booked DateTime From", False)):
            if change not in changes:
                continue
            cap = "Lines"
            self.ensure_pane("Lines", lambda: self.grid(cap))
            def find(action=action):
                i = self.col_idx(cap, "Action Code")
                return next((r for r in self.rows(cap) if norm(self.cell_text(r.locator("td").nth(i))) == norm(action)), None)
            row = self.until(find, 5.0)
            if not row:
                self.L("Lines", Line=action, Status="ROW NOT FOUND")
            else:
                key = row.get_attribute("rowkey", timeout=READ_MS)
                val = lambda abbr, k=key: self.cell_text(self.cell(cap, k, abbr))
                if lookup:
                    self.replace_cell("Lines", action, cap, key, abbr, changes[change], lookup=True,
                                      extra=lambda v=val: f"{v('Address Name')} / {v('Address City')}",
                                      check=lambda v=val, n=changes[change]: norm(v("Address No.")) == norm(n) and norm(v("Address Name")))
                else:
                    # a reference is read back from the grid; a date shows in the grid's own format, so it is not compared
                    check = (lambda v=val, n=changes[change]: norm(v(abbr)) == norm(n)) if abbr == "Order Line Ref 1" else None
                    self.replace_cell("Lines", action, cap, key, abbr, changes[change], check=check)
        if "other_date" in changes or "other_until" in changes:
            self.ensure_pane("Lines", lambda: self.grid("Lines"))
            self.fill_other_lines(changes.get("other_date"), changes.get("other_until"))
        if any(k in changes for k in ("goodNo", "quantity", "grossWeight", "netWeight", *(k_ for k_, _c, _n in CARGO_TEXT))):
            cap = "Order Cargo"
            self.ensure_pane(cap, lambda: self.grid(cap))
            def first():
                rs = self.rows(cap)
                return rs[0] if rs else None
            row = self.until(first, 5.0)
            if not row:
                self.L("Cargo", Status="NO CARGO ROW")
            else:
                key = row.get_attribute("rowkey", timeout=READ_MS)
                val = lambda abbr, k=key: self.cell_text(self.cell(cap, k, abbr))
                if "goodNo" in changes:
                    self.cargo_step(1, key, "Good No.", changes["goodNo"],
                                    extra=lambda v=val: f"{v('Description')} / {v('Unit of Measure Code')}",
                                    check=lambda v=val, g=changes["goodNo"]: norm(v("Good No.")) == norm(g))
                for abbr, k in (("Quantity", "quantity"), ("Gross Weight", "grossWeight"), ("Net Weight", "netWeight")):
                    if k in changes:
                        self.cargo_step(1, key, abbr, changes[k])
                for k, col, _cn in CARGO_TEXT:       # "" = the first order's value does not belong on this one: emptied
                    if k in changes:
                        self.cargo_step(1, key, col, changes[k], clear=True)
        if "remarks" in changes:
            self.set_remarks(changes["remarks"])
        self.close_date_picker()
        self.blur_active()
        self.wait(1.0)
        return True

    def edit_one(self, i, container):
        self.cur = i + 1
        self.ensure_edit()
        self.wait(1.0)                                   # a card that just opened swallows the first keystrokes
        self.set_field("Container No.", "Go4CTR codContainerNo", container.get("containerNoText") or container["containerNo"])
        self.set_field("Seal No.", "Go4CTR Seal No", container.get("sealNo"))
        self.ensure_container_type()
        changes = self.wanted_changes(container) if len(self.containers) > 1 else {}
        if changes:
            self.L("Edit", Field="Differs from the first order", Value=", ".join(sorted(changes)), Status="OK")
            self.apply_general(changes)
            self.apply_changes(changes)
        if len(self.containers) > 1:                     # each order's UNLOAD WH row carries its own container
            try:
                self.unload_wh_container(container.get("containerNoText") or container["containerNo"],
                                         container.get("unloadWhRef"))
            except FlowFailed:
                raise
            except Exception as e:
                self.L("Lines", Line="UNLOAD WH", Field="Container No.", Status="ERROR: " + str(e).splitlines()[0])
            self.fill_row_refs(container.get("rowRefs"))     # UNCOUPLE / COUPLE: this container's own ref
        # Revenues are NOT calculated again on a copy: it carries the original's (calculated before copying). Only a
        # copy whose depot address differs may need it — flagged in the log for a person to check.
        moved = [k for k in ("depot_out", "depot_in") if k in changes]
        if moved:
            self.L("Revenues", Field="Not recalculated", Value=", ".join(m.replace("_", " ") for m in moved),
                   Status="CHECK — this order's depot differs from the first order; recalculate its revenues in TMS")
        self.blur_active()
        self.wait(1.0)
        self.verify_order(container.get("containerNoText") or container["containerNo"], container.get("sealNo"))
        for F in container.get("files") or []:          # documents of THIS container only ("Separate" on the page)
            try:
                self.attach_file(F)
            except FlowFailed:
                raise
            except Exception as e:                       # one document failing does not stop the order
                self.L("File", Field=F.get("docType"), Value=F.get("path"), Status="ERROR: " + str(e).splitlines()[0])
        self.remove_truck_equipment(final=True)          # final check: this order has no Truck row either
        self.wait(2.0)                                   # TMS saves this order before the next one is opened

    def edit_orders(self, expected):
        self.head("11) EDIT ORDERS")
        self.open_first_row()
        seen = set()
        pending = list(range(1, len(self.containers)))   # containers still without an order (the first is the original's)
        for k in range(len(self.containers)):
            if k > 0:
                self.go_next(self.cur_no)
            self.cur_no = self.card_no()
            if self.cur_no in seen:
                raise _Stop(f"No. {self.cur_no} already edited — navigation did not move")
            seen.add(self.cur_no)
            if expected and self.cur_no not in expected:
                raise _Stop(f"No. {self.cur_no} is not one of this shipment's orders ({', '.join(expected)}) — not editing")
            # The ORIGINAL order was filled from the first container, so that container goes to it whatever row the
            # list shows it in (newest first); the copies take the remaining containers in the order they come.
            if not self.first_no:                        # original's number unknown: plain row order, as before
                i = k
            elif self.cur_no == self.first_no:
                i = 0
            else:
                i = pending.pop(0) if pending else 0
            c = self.containers[i]
            self.cur = i + 1
            self.emit("flow", f"--- order {k + 1}/{len(self.containers)} — No. {self.cur_no} → {c['containerNo']} ---")
            self.orders[c["containerNo"]] = self.cur_no
            try:
                self.edit_one(i, c)
            except FlowFailed:
                raise
            except Exception as e:                       # this order is logged as failed; go on with the next one
                msg = str(e).splitlines()[0] if str(e) else type(e).__name__
                self.L("Edit", Field="Order " + self.cur_no, Status="STOPPED: " + msg)
                self.emit("flow", f"⚠ order {self.cur_no} ({c['containerNo']}) not finished: {msg} — going on")
                self.order_errors.append(f"{self.cur_no} ({c['containerNo']}): {msg}")
                try:
                    self.close_date_picker()
                    self.blur_active()
                except Exception as exc:
                    ignored(logger, "closing the date picker after a stopped order", exc)
        self.blur_active()
        self.wait(1.5)

    def single_order(self):
        self.head("11) SINGLE ORDER (no copy)")
        self.cur = 1
        self.cur_no = self.until(self.card_no, 15.0) or ""
        if not self.cur_no:
            raise _Stop("Could not read the TMS order number from the card header")
        self.emit("flow", "📌 TMS No.: " + self.cur_no)
        self.orders[self.containers[0]["containerNo"]] = self.cur_no
        # Container No. + Seal No. were typed in the General step (one container: nothing to find or edit
        # afterwards). Read them back so a value BC dropped or changed is reported, not assumed.
        self.blur_active()
        self.wait(1.0)
        self.verify_order(self.containers[0].get("containerNoText") or self.containers[0]["containerNo"],
                          self.containers[0].get("sealNo"))
        self.check_lines()
        self.remove_truck_equipment(final=True)          # final check: a Truck row BC added later is removed too
        fn = self.file_no_now()
        if fn:
            self.file_no = fn
            self.L("File No.", Field="File No.", Value=fn, Status="OK")
