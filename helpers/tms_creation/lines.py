"""
Step 3: the Lines tab.

Part of helpers/tms_creation (see __init__.py for the whole flow).
"""
from helpers.flow_errors import FlowFailed

from helpers.tms_creation.settings import READ_MS, UNLOAD_ADDRESS_NO
from helpers.tms_creation.values import norm, same_datetime
from helpers.tms_creation.base import _Stop


class LinesMixin:
    """3) Lines: depot addresses, references, booked dates, the Lines checks."""

    # ── 3) lines  4) cargo ──────────────────────────────────────────────────

    def lines_tab(self, lines):
        self.head("3) LINES")
        self.ensure_pane("Lines", lambda: self.grid("Lines"))
        if not self.until(lambda: self.grid("Lines"), 5.0):
            self.L("Lines", Status="Lines grid not found")
            return
        self.grid("Lines").scroll_into_view_if_needed()
        self.wait(0.5)
        cap = "Lines"
        # the row of every line first (their keys do not change while the cells are filled)
        todo = []                                            # (line, rowkey), top to bottom
        for ln in lines:
            def find_row():
                i = self.col_idx(cap, "Action Code")
                for r in self.rows(cap):
                    if norm(self.cell_text(r.locator("td").nth(i))) == norm(ln["action"]):
                        return r
                return None
            row = self.until(find_row, 5.0)
            if not row:
                self.L("Lines", Line=ln["action"], Status="ROW NOT FOUND")
                continue
            todo.append((ln, row.get_attribute("rowkey", timeout=READ_MS)))
        is_unload = lambda ln: norm(ln["action"]) == "unload"

        # The grid is wide and is NOT scrolled by the bot. It is filled strictly left to right, so the screen only ever
        # has to move one way (TMS follows the cell being typed in):
        #   1. DEPOT OUT  Address No., Ref           (left columns)
        #   2. DEPOT IN   Address No., Ref
        #   3. DEPOT OUT  Booked From / Until, Closing   (right columns)
        #   4. DEPOT IN   Booked From / Until, Closing
        #   5. the remaining rows' dates (UNLOAD, DROP OFF, UNLOAD WH, PICK UP ...)
        depots = [(ln, key) for ln, key in todo if not is_unload(ln)]
        depots.sort(key=lambda d: 0 if norm(d[0]["action"]) == "depot out" else 1)   # DEPOT OUT before DEPOT IN

        # 1-2. the left columns: Address No. and Ref (the UNLOAD row has no address of its own: TMS fills it)
        for ln, key in depots:
            val = lambda abbr, k=key: self.cell_text(self.cell(cap, k, abbr))
            note = ln.get("addressNote") or ""            # the default address no. was used (unknown source depot)
            self.step("Lines", ln["action"], cap, key, "Address No.", ln.get("addressNo"), lookup=True, settle=0.6,
                      extra=lambda v=val, n=note: f"{v('Address Name')} / {v('Address City')}" + (f" — {n}" if n else ""),
                      check=lambda v=val: norm(v("Address Name")))
            self.step("Lines", ln["action"], cap, key, "Order Line Ref 1", ln.get("ref1"))
        self.fill_default_addresses()                      # an UNLOAD row TMS left without an address: same left column
        self.fill_row_refs(self.data.get("rowRefs"))        # UNCOUPLE / COUPLE: same left column, when mapped

        # 3-4. the right columns: Booked From / Until, then the Closing check
        for ln, key in depots:
            val = lambda abbr, k=key: self.cell_text(self.cell(cap, k, abbr))
            self.step("Lines", ln["action"], cap, key, "Booked DateTime From", ln.get("bookedFrom"), settle=0.6,
                      extra=lambda v=val: "Until: " + v("Booked DateTime Until"))
            if ln.get("bookedUntil"):
                # TMS copies "From" into "Until" by itself; retype only when it did not (or the values differ).
                # Compared as dates: TMS shows them in the signed-in account's own format.
                cur = lambda: self.cell_text(self.cell(cap, key, "Booked DateTime Until"))
                if self.until(lambda: same_datetime(ln["bookedUntil"], cur()), 1.0):
                    self.L("Lines", Line=ln["action"], Field="Booked DateTime Until", Value=ln["bookedUntil"],
                           Actual=cur(), Extra="filled by TMS", Status="OK")
                else:
                    self.step("Lines", ln["action"], cap, key, "Booked DateTime Until", ln["bookedUntil"], settle=0.6)
            self.ensure_closing(cap, key, ln["action"])

        # 5. the remaining rows: their dates only
        for ln, key in todo:
            if is_unload(ln):
                self.type_booked("UNLOAD", cap, key, "From", ln.get("bookedFrom"))
                self.type_booked("UNLOAD", cap, key, "Until", ln.get("bookedUntil"))
        other = self.data.get("otherLines") or {}
        if other:
            self.fill_other_lines(other.get("bookedFrom"), other.get("bookedUntil"))
        if self.containers:                                  # 6. UNLOAD WH (or UNLOAD): container no. / Unload Ref
            first = self.containers[0]
            try:
                self.unload_wh_container(first.get("containerNoText") or first["containerNo"], self.data.get("unloadWhRef"))
            except FlowFailed:
                raise
            except Exception as e:
                self.L("Lines", Line="UNLOAD WH / UNLOAD", Field="Container No. / Unload Ref",
                       Status="ERROR: " + str(e).splitlines()[0])
        self.verify_lines(todo)
        self.close_date_picker()
        self.blur_active()
        self.wait(1.0)

    def verify_lines(self, todo):
        """The Lines are read back before the order goes on to Cargo and the copies. Every depot line cell that is empty
        or does not show what was meant is typed once more; one that STILL is not right is logged. A depot line whose
        Address No. cannot be put right stops the run here — the copies would inherit the wrong (or no) address and the
        shipment would end up "Created" with it — so the order stays in TMS for a person to finish, like any other
        stopped run."""
        cap = "Lines"
        closing = self.data.get("closingDatetime")

        def read(key, abbr):
            return self.cell_text(self.cell(cap, key, abbr))     # read from the page: needs no scrolling

        def right(kind, want, got):
            if kind == "date":
                return same_datetime(want, got)
            if kind == "present":
                return bool(norm(got))
            return norm(got) == norm(want)

        unsure = []
        for ln, key in todo:
            if norm(ln["action"]) == "unload":
                continue
            action = ln["action"]
            checks = (("Address No.", ln.get("addressNo"), "text"), ("Order Line Ref 1", ln.get("ref1"), "text"),
                      ("Booked DateTime From", ln.get("bookedFrom"), "date"),
                      ("Booked DateTime Until", ln.get("bookedUntil"), "date"),
                      ("Closing Date Time", closing, "present"))    # Closing is TMS's own copy of General: only "filled"
            for abbr, want, kind in checks:
                if not want:
                    continue
                got = read(key, abbr)
                if right(kind, want, got):
                    continue
                self.L("Verify", Line=action, Field=abbr, Value=want, Actual=got, Status="EMPTY — typing it again"
                       if not norm(got) else "DIFFERENT — typing it again")
                self.step("Lines", action, cap, key, abbr, want, lookup=(abbr == "Address No."), settle=0.6, fast=False)
                got = read(key, abbr)
                fixed = right(kind, want, got)
                self.L("Verify", Line=action, Field=abbr, Value=want, Actual=got,
                       Status="OK — put right" if fixed else "STILL WRONG")
                if not fixed and abbr == "Address No.":
                    unsure.append(f"{action} Address No. is '{got or 'empty'}', expected '{want}'")
        try:
            self.fill_row_refs(self.data.get("rowRefs"), quiet=True)     # retyped only when not right
        except FlowFailed:
            raise
        except Exception as e:
            self.L("Verify", Line="UNCOUPLE / COUPLE", Status="ERROR: " + str(e).splitlines()[0])
        try:
            self.verify_other_rows(todo)
        except FlowFailed:
            raise
        except Exception as e:
            self.L("Verify", Line="OTHERS", Status="ERROR: " + str(e).splitlines()[0])
        if unsure:
            raise _Stop("Lines are not right: " + "; ".join(unsure) + " — check the order in TMS")

    def verify_other_rows(self, todo):
        """The rows between the depots (UNLOAD, DROP OFF, UNLOAD WH, PICK UP ...): Booked From / Until read back and
        typed again (the proven way) when not right; the UNLOAD WH row's Container No. likewise; and a depot's Order
        Line Ref 1 that landed on one of these rows is emptied there."""
        cap = "Lines"
        other = self.data.get("otherLines") or {}
        unload = next((ln for ln, _k in todo if norm(ln["action"]) == "unload"), {})
        depot_refs = {norm(ln.get("ref1")) for ln, _k in todo
                      if norm(ln["action"]) in ("depot out", "depot in") and ln.get("ref1")}
        unload_ref = norm(self.data.get("unloadWhRef") or "")
        row_refs = {norm(a): norm(r) for a, r in (self.data.get("rowRefs") or {}).items() if r}
        read = lambda key, abbr: self.cell_text(self.cell(cap, key, abbr))                  # noqa: E731
        first = self.containers[0] if self.containers else None
        for key, action in self.other_rows():
            a = norm(action)
            # the dates this row should have: the "other rows" dates win (they are typed last), else the UNLOAD line's
            frm = other.get("bookedFrom") or (unload.get("bookedFrom") if a == "unload" else None)
            until = other.get("bookedUntil") or (unload.get("bookedUntil") if a == "unload" else None)
            for which, want in (("From", frm), ("Until", until)):
                abbr = f"Booked DateTime {which}"
                if not want or self.col_idx(cap, abbr) < 0:
                    continue
                got = read(key, abbr)
                if same_datetime(want, got):
                    continue
                self.L("Verify", Line=action, Field=abbr, Value=want, Actual=got,
                       Status=("EMPTY" if not norm(got) else "DIFFERENT") + " — typing it again")
                self.step("Lines", action, cap, key, abbr, want, settle=0.6, fast=False)
                got = read(key, abbr)
                self.L("Verify", Line=action, Field=abbr, Value=want, Actual=got,
                       Status="OK — put right" if same_datetime(want, got) else "STILL WRONG")
            if a == "unload wh" and first and self.col_idx(cap, "Container No.") >= 0:
                want = first.get("containerNoText") or first["containerNo"]
                got = read(key, "Container No.")
                if norm(got) != norm(want):
                    self.L("Verify", Line=action, Field="Container No.", Value=want, Actual=got,
                           Status="DIFFERENT — typing it again")
                    if got:
                        self.clear_cell(cap, key, "Container No.")
                    self.step("Lines", action, cap, key, "Container No.", want, settle=0.6, fast=False)
                    got = read(key, "Container No.")
                    self.L("Verify", Line=action, Field="Container No.", Value=want, Actual=got,
                           Status="OK — put right" if norm(got) == norm(want) else "STILL WRONG")
            if depot_refs and self.col_idx(cap, "Order Line Ref 1") >= 0:
                stray = norm(read(key, "Order Line Ref 1"))
                if (stray and stray in depot_refs and not (a in ("unload wh", "unload") and stray == unload_ref)
                        and row_refs.get(a) != stray):
                    try:
                        self.clear_cell(cap, key, "Order Line Ref 1")
                        left = read(key, "Order Line Ref 1")
                        self.L("Verify", Line=action, Field="Order Line Ref 1", Value="", Actual=left,
                               Status="OK — a depot ref that landed here was removed" if not left
                               else "STILL THERE — remove it in TMS")
                    except Exception as e:
                        self.L("Verify", Line=action, Field="Order Line Ref 1",
                               Status="ERROR removing a stray depot ref: " + str(e).splitlines()[0])

    def ensure_closing(self, cap, key, action):
        """TMS copies the General tab's Closing Datetime into the Closing Date Time column of the depot lines. Check it
        is there; only when it is not (after a short wait) is the General value typed into the cell."""
        value = self.data.get("closingDatetime")
        if not value:
            return
        shown = lambda: self.cell_text(self.cell(cap, key, "Closing Date Time"))
        if self.until(lambda: norm(shown()), 1.5):
            self.L("Lines", Line=action, Field="Closing Date Time", Value=value, Actual=shown(), Extra="filled by TMS", Status="OK")
        else:
            self.step("Lines", action, cap, key, "Closing Date Time", value)

    def other_rows(self):
        """(rowkey, action code) of every Lines row that is not DEPOT OUT / DEPOT IN, top to bottom. TMS generates them
        (UNLOAD WH, PICK UP, DROP OFF ... a code can repeat); the empty last row has no action and is skipped."""
        cap = "Lines"
        i = self.col_idx(cap, "Action Code")
        found = []
        for r in self.rows(cap):
            action = self.cell_text(r.locator("td").nth(i)).strip()
            if action and norm(action) not in ("depot out", "depot in"):
                found.append((r.get_attribute("rowkey", timeout=READ_MS), action))
        return found

    def unload_wh_container(self, container_no, ref=None):
        """The UNLOAD WH row (the warehouse line between Drop Off and Pick Up) takes the order's own container no. in
        its Container No. column. Done only when the trade lane has that row; a copy is corrected to its container.
        `ref` (the Unload Ref, when the client maps it; None = not mapped, left alone) goes in its Order Line Ref 1.
        A trade lane with no UNLOAD WH row but an UNLOAD row (DEPOT OUT, UNLOAD, DEPOT IN) gets the Unload Ref on the
        UNLOAD row instead; its Container No. is left alone there."""
        cap = "Lines"
        if not (container_no or ref is not None) or not self.ensure_pane("Lines", lambda: self.grid(cap)):
            return
        def find():
            i = self.col_idx(cap, "Action Code")
            found = [(r, norm(self.cell_text(r.locator("td").nth(i)))) for r in self.rows(cap)]
            return (next(((r, "UNLOAD WH") for r, a in found if a == "unload wh"), None)
                    or next(((r, "UNLOAD") for r, a in found if a == "unload"), None))
        hit = self.until(find, 2.0)
        if not hit:
            return                                           # this trade lane has neither an UNLOAD WH nor an UNLOAD row
        row, action = hit
        key = row.get_attribute("rowkey", timeout=READ_MS)
        if ref is not None:                                  # Order Line Ref 1 is left of Container No.: first
            self.row_ref(cap, key, action, "Unload Ref", ref)
        if not container_no or action != "UNLOAD WH":
            return
        if self.col_idx(cap, "Container No.") < 0:
            self.L("Lines", Line="UNLOAD WH", Field="Container No.", Value=container_no, Status="COLUMN NOT FOUND")
            return
        shown = self.cell_text(self.cell(cap, key, "Container No."))
        if norm(shown) == norm(container_no):
            self.L("Lines", Line="UNLOAD WH", Field="Container No.", Value=container_no, Actual=shown,
                   Extra="already there", Status="OK")
            return
        if shown:                                            # a copy still shows the first order's container
            self.replace_cell("Lines", "UNLOAD WH", cap, key, "Container No.", container_no)
        else:
            self.step("Lines", "UNLOAD WH", cap, key, "Container No.", container_no, settle=0.6)

    def unload_wh_ref(self, cap, key, ref):
        """The UNLOAD WH row's Order Line Ref 1 = the Unload Ref."""
        self.row_ref(cap, key, "UNLOAD WH", "Unload Ref", ref)

    # Lines rows that get a fixed Address No. when TMS leaves theirs empty (action code, lower case -> address no.)
    @staticmethod
    def default_addresses():
        return {"unload": UNLOAD_ADDRESS_NO} if UNLOAD_ADDRESS_NO else {}

    def line_addresses(self):
        """[(rowkey, action, address no., address name)] of every Lines row that has an action code, top to bottom."""
        cap = "Lines"
        i = self.col_idx(cap, "Action Code")
        if i < 0:
            return []
        out = []
        for r in self.rows(cap):
            action = self.cell_text(r.locator("td").nth(i)).strip()
            if not action:
                continue
            key = r.get_attribute("rowkey", timeout=READ_MS)
            out.append((key, action, self.cell_text(self.cell(cap, key, "Address No.")),
                        self.cell_text(self.cell(cap, key, "Address Name"))))
        return out

    def type_address(self, key, action, address_no, note, fast=True):
        cap = "Lines"
        val = lambda abbr: self.cell_text(self.cell(cap, key, abbr))                     # noqa: E731
        self.step("Lines", action, cap, key, "Address No.", address_no, lookup=True, settle=0.6, fast=fast,
                  extra=lambda: f"{val('Address Name')} / {val('Address City')} — {note}",
                  check=lambda: norm(val("Address Name")))

    def fill_default_addresses(self):
        """A row with a default address (UNLOAD -> TMS_UNLOAD_ADDRESS_NO) that TMS left without an Address No. gets
        it. A row that already has an address is left alone."""
        defaults = self.default_addresses()
        if not defaults:
            return
        for key, action, address_no, _name in self.line_addresses():
            want = defaults.get(norm(action))
            if want and not norm(address_no):
                self.type_address(key, action, want, "default address (TMS left it empty)")

    def lines_ready_for_copy(self):
        """The last check before Calculate Revenues and Copy Order: every Lines row must have an Address No. (and the
        Address Name TMS looks up from it). A copy made from an order with an empty address fails, and so does every
        copy after it. An empty one is typed once more when its address is known (DEPOT OUT / DEPOT IN from the
        shipment, UNLOAD from its default); one that is still empty stops the run here, before anything is copied,
        so a person finishes this one order in TMS. Also catches the Lines step not having run at all (a dialog left
        open after the General tab, an error in the Lines step)."""
        self.head("4d) LINES CHECK (before copy)")
        cap = "Lines"
        if not self.ensure_pane("Lines", lambda: self.grid(cap)) or not self.until(lambda: self.grid(cap), 5.0):
            raise _Stop("Lines grid not found, so the addresses could not be checked")
        rows = self.until(lambda: self.line_addresses() or None, 4.0) or []
        if not rows:
            raise _Stop("the Lines grid has no rows")
        known = dict(self.default_addresses())
        for ln in self.data.get("lines") or []:
            if norm(ln["action"]) in ("depot out", "depot in") and ln.get("addressNo"):
                known[norm(ln["action"])] = ln["addressNo"]
        present = {norm(a) for _k, a, _n, _nm in rows}
        problems = [f"{a.upper()} row is missing" for a in known
                    if a in ("depot out", "depot in") and a not in present]
        retyped = False
        for key, action, address_no, name in rows:
            if norm(address_no) and norm(name):
                continue
            want = known.get(norm(action))
            if want:
                self.L("Check", Line=action, Field="Address No.", Value=want, Actual=address_no,
                       Status="EMPTY — typing it" if not norm(address_no) else "NO ADDRESS NAME — typing it again")
                if norm(address_no):
                    self.clear_cell(cap, key, "Address No.")
                self.type_address(key, action, want, "put in before the copy", fast=False)
                retyped = True
        if retyped:
            self.close_date_picker()
            self.blur_active()
            self.wait(1.0)
            rows = self.line_addresses()
        for _key, action, address_no, name in rows:
            ok = bool(norm(address_no) and norm(name))
            self.L("Check", Line=action, Field="Address No.", Actual=f"{address_no or '-'} {name or ''}".strip(),
                   Status="OK" if ok else "EMPTY")
            if not ok:
                problems.append(f"{action} has no address" + (f" (Address No. '{address_no}' not found)"
                                                              if norm(address_no) else ""))
        if problems:
            raise _Stop("Lines are not complete: " + "; ".join(problems))

    def row_ref(self, cap, key, action, label, ref, quiet=False):
        """One row's Order Line Ref 1 (UNLOAD WH, UNCOUPLE, COUPLE ...). A copy still showing the first order's value is
        overwritten, or emptied when this container has none. `quiet`: nothing logged when it is already right."""
        abbr = "Order Line Ref 1"
        if self.col_idx(cap, abbr) < 0:
            self.L("Lines", Line=action, Field=label, Value=ref, Status="COLUMN NOT FOUND")
            return
        shown = self.cell_text(self.cell(cap, key, abbr))
        if norm(shown) == norm(ref):
            if ref and not quiet:
                self.L("Lines", Line=action, Field=label, Value=ref, Actual=shown, Extra="already there", Status="OK")
            return
        if quiet:
            self.L("Verify", Line=action, Field=label, Value=ref, Actual=shown,
                   Status=("EMPTY" if not norm(shown) else "DIFFERENT") + " — typing it again")
        check = lambda: norm(self.cell_text(self.cell(cap, key, abbr))) == norm(ref)      # noqa: E731
        if not ref:                                          # mapped, but this container has none: the copy's is emptied
            try:
                self.clear_cell(cap, key, abbr)
                self.L("Lines", Line=action, Field=label, Value="", Actual=self.cell_text(self.cell(cap, key, abbr)),
                       Status="OK — emptied")
            except Exception as e:
                self.L("Lines", Line=action, Field=label, Status="ERROR clearing: " + str(e).splitlines()[0])
        elif shown:
            self.replace_cell("Lines", action, cap, key, abbr, ref, check=check)
        else:
            self.step("Lines", action, cap, key, abbr, ref, settle=0.6, check=check)

    def fill_row_refs(self, refs, quiet=False):
        """The Order Line Ref 1 of the UNCOUPLE / COUPLE rows the client maps ({action: ref}; not mapped = not in it,
        the cell is left alone). Every row with that action code gets it (a code can repeat); a trade lane without
        such a row is logged and skipped."""
        if not refs:
            return
        cap = "Lines"
        if not self.ensure_pane("Lines", lambda: self.grid(cap)):
            return
        i = self.col_idx(cap, "Action Code")
        read = lambda: [(r.get_attribute("rowkey", timeout=READ_MS), norm(self.cell_text(r.locator("td").nth(i))))   # noqa: E731
                        for r in self.rows(cap)]
        rows = self.until(lambda: [x for x in read() if x[1]] or None, 2.0) or []
        for action, ref in refs.items():
            keys = [k for k, a in rows if a == norm(action)]
            if not keys:
                if ref and not quiet:
                    self.L("Lines", Line=action, Field="Order Line Ref 1", Value=ref,
                           Status=f"SKIPPED — this trade lane has no {action} row")
                continue
            for key in keys:
                try:
                    self.row_ref(cap, key, action, "Order Line Ref 1", ref, quiet=quiet)
                except FlowFailed:
                    raise
                except Exception as e:
                    self.L("Lines", Line=action, Field="Order Line Ref 1", Value=ref,
                           Status="ERROR: " + str(e).splitlines()[0])

    def fill_other_lines(self, booked_from, booked_until):
        """Booked DateTime From / Until on every generated row between Depot Out and Depot In."""
        cap = "Lines"
        rows = self.until(self.other_rows, 4.0) or []
        if not rows:
            self.L("Lines", Line="OTHERS", Status="No other rows in Lines")
            return
        for key, action in rows:
            self.type_booked(action, cap, key, "From", booked_from)
            self.type_booked(action, cap, key, "Until", booked_until)

    # The UNLOAD row's dates are typed into the cell found by its control name (BookedDateTimeFrom / ...Until): click the
    # cell, type, Tab. If that does not take, the same value is set by script (native setter + input / change / Enter),
    # and last of all by the column-based typing the other rows use.
    _BOOKED_JS = """([key, control, value]) => {
      const grid = document.querySelector('table[data-pwgrid="Lines"]');
      const row = grid && grid.querySelector('tbody tr[rowkey="' + key + '"]');
      const input = row && row.querySelector('[controlname="' + control + '"] input');
      if (!input) return false;
      input.focus();
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, value);
      input.dispatchEvent(new Event('input', { bubbles: true }));
      input.dispatchEvent(new Event('change', { bubbles: true }));
      input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', bubbles: true }));
      return true; }"""

    def type_booked(self, line, cap, key, which, value):
        if not value:
            return
        abbr, control = f"Booked DateTime {which}", f"BookedDateTime{which}"
        shown = lambda: self.cell_text(self.cell(cap, key, abbr))
        took = lambda: same_datetime(value, shown())          # a date, whatever order / clock TMS shows it in
        how = None
        try:
            # the value is already there: TMS copied "From" into "Until", or the row came with it
            if (which == "Until" and self.until(took, 1.0)) or (which == "From" and took()):
                self.L("Lines", Line=line, Field=abbr, Value=value, Actual=shown(), Extra="filled by TMS", Status="OK")
                return
            if self.fast_cell(cap, key, abbr, value, line) == "ok" and self.until(took, 1.5):
                self.L("Lines", Line=line, Field=abbr, Value=value, Actual=shown(), Extra="quick", Status="OK")
                return
            idx = self.col_idx(cap, abbr)
            if idx >= 0:
                self.activate_row(cap, key, idx)
            cell = self.row_by_key(cap, key).locator(f'[controlname="{control}"]').first
            if cell.count():
                cell.click(timeout=3000)
                inp = self.until(lambda: self.editable_in(cell), 3.0)
                if inp:
                    self.type_text(inp, value)
                    self.pg.keyboard.press("Tab")
                    self.wait(0.4)
                    self.close_date_picker()
                    how = "control" if self.until(took, 2.0) else None
        except Exception:
            how = None
        if how is None:
            try:
                if self.f.evaluate(self._BOOKED_JS, [key, control, value]):
                    self.wait(0.6)
                    self.close_date_picker()
                    how = "script" if self.until(took, 2.0) else None
            except Exception:
                how = None
        if how is None:
            self.step("Lines", line, cap, key, abbr, value, settle=0.6, fast=False)   # column-based typing; logs itself
            return
        self.L("Lines", Line=line, Field=abbr, Value=value, Actual=shown(), Extra=how, Status="OK")
