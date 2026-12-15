"""
Order Remarks and step 4: Order Cargo.

Part of helpers/tms_creation (see __init__.py for the whole flow).
"""
from helpers.tms_creation.settings import READ_MS
from helpers.tms_creation.fields import CARGO_TEXT
from helpers.tms_creation.values import norm


class CargoRemarksMixin:
    """Order Remarks and 4) Order Cargo."""

    # ── Order Remarks ───────────────────────────────────────────────────────

    _REMARKS_JS = """(text) => {
      const grid = document.querySelector('table[data-pwgrid="Order Remarks"]') || document.querySelector('#BusinessGrid_bd2b');
      const row = grid && grid.querySelector('tbody tr[rowkey]');
      const input = row && row.querySelector('[controlname="Remarks"] input');
      if (!input) return false;
      input.focus();
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, text);
      input.dispatchEvent(new Event('input', { bubbles: true }));
      input.dispatchEvent(new Event('change', { bubbles: true }));
      input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', bubbles: true }));
      return true; }"""

    def open_remarks(self):
        """Open the Order Remarks section when it is collapsed (after the Cargo step it often is); True when its grid shows."""
        cap = "Order Remarks"
        if self.grid(cap):
            return True
        head = self.f.locator(".ms-nav-band-caption [role=button]").filter(has=self.f.locator('[title="Order Remarks"]')).first
        if head.count():
            if (head.get_attribute("aria-expanded", timeout=READ_MS) or "") == "false":
                head.click()
                self.L("Pane", Field=cap, Status="OK — opened (it was collapsed)")
            return bool(self.until(lambda: self.grid(cap), 10.0))
        return self.ensure_pane(cap, lambda: self.grid(cap))

    def set_remarks(self, text):
        """Type `text` into the Remarks cell of the Order Remarks grid's first row (replacing what is there)."""
        cap = "Order Remarks"
        if not self.open_remarks():
            self.L("Remarks", Status="Order Remarks section not found")
            return
        self.grid(cap).scroll_into_view_if_needed()
        self.wait(0.4)
        rows = self.rows(cap)
        shown = lambda: self.cell_text(self.cell(cap, rows[0].get_attribute("rowkey", timeout=READ_MS), "Remarks")) if rows else ""
        how = None
        try:
            if rows:
                key = rows[0].get_attribute("rowkey", timeout=READ_MS)
                idx = self.col_idx(cap, "Remarks")
                if idx >= 0:
                    self.activate_row(cap, key, idx)
                cell = rows[0].locator('[controlname="Remarks"]').first
                cell.click(timeout=3000)
                inp = self.until(lambda: self.editable_in(cell), 3.0)
                if inp:
                    self.type_text(inp, text)
                    self.pg.keyboard.press("Tab")
                    self.wait(0.5)
                    how = "control" if self.until(lambda: norm(shown()) == norm(text), 2.0) else None
        except Exception:
            how = None
        if how is None:
            try:
                if self.f.evaluate(self._REMARKS_JS, text):
                    self.wait(0.6)
                    how = "script" if self.until(lambda: norm(shown()) == norm(text), 2.0) else None
            except Exception:
                how = None
        self.L("Remarks", Field="Remarks", Value=text, Actual=shown(), Extra=how or "",
               Status="OK" if how else "CHECK — the remark was not confirmed in the grid")

    def remarks_tab(self, text):
        if not text:
            return
        self.head("4b) ORDER REMARKS")
        self.set_remarks(text)
        self.blur_active()
        self.wait(0.8)

    def cargo_tab(self, cargo):
        self.head("4) ORDER CARGO")
        cap = "Order Cargo"
        self.ensure_pane(cap, lambda: self.grid(cap))
        if not self.until(lambda: self.grid(cap), 5.0):
            self.L("Cargo", Status="Order Cargo grid not found")
            return
        self.grid(cap).scroll_into_view_if_needed()
        self.wait(0.5)
        good_i = self.col_idx(cap, "Good No.")

        def filled_keys():
            """Row keys of the lines the new order already has (a Good No. filled, e.g. G0001 from the trade lane)."""
            keys = []
            for r in self.rows(cap):
                try:
                    if "draft-line" in (r.get_attribute("class", timeout=READ_MS) or ""):
                        continue
                    if good_i >= 0 and norm(self.cell_text(r.locator("td").nth(good_i))):
                        keys.append(r.get_attribute("rowkey", timeout=READ_MS))
                except Exception:
                    continue
            return keys

        existing = filled_keys()
        if existing:
            self.L("Cargo", Line="existing", Value=f"{len(existing)} line(s)",
                   Status="OK — the order already has cargo line(s): ours overwrite them")
        for n, C in enumerate(cargo):
            if n < len(existing):
                # an existing line: each cell is emptied (+ Tab), then our value typed (+ Tab) — like the copies
                key = existing[n]
                val = lambda abbr, k=key: self.cell_text(self.cell(cap, k, abbr))
                # each cell's value is replaced in the page (no mouse clicks: those made BC scroll the grid)
                self.cargo_step(n + 1, key, "Good No.", C.get("goodNo"),
                                extra=lambda v=val: f"{v('Description')} / {v('Unit of Measure Code')}",
                                check=lambda v=val, g=C.get("goodNo"): norm(v("Good No.")) == norm(g))
                for abbr, k in (("Quantity", "quantity"), ("Gross Weight", "grossWeight"), ("Net Weight", "netWeight"),
                                *((cap_, k_) for k_, cap_, _cn in CARGO_TEXT)):
                    if C.get(k):                     # net weight only when mapped: otherwise the cell is left alone
                        self.cargo_step(n + 1, key, abbr, str(C.get(k)))
                continue
            def empty_row():
                i = self.col_idx(cap, "Good No.")
                for r in self.rows(cap):
                    if not norm(self.cell_text(r.locator("td").nth(i))):
                        return r
                return None
            row = self.until(empty_row, 5.0)
            if not row:
                self.L("Cargo", Line=n + 1, Status="NO EMPTY CARGO ROW")
                continue
            key = row.get_attribute("rowkey", timeout=READ_MS)
            val = lambda abbr, k=key: self.cell_text(self.cell(cap, k, abbr))
            self.cargo_step(n + 1, key, "Good No.", C.get("goodNo"),
                            extra=lambda v=val: f"{v('Description')} / {v('Unit of Measure Code')}",
                            check=lambda v=val, g=C.get("goodNo"): norm(v("Good No.")) == norm(g))
            self.cargo_step(n + 1, key, "Quantity", str(C.get("quantity") or ""))
            self.cargo_step(n + 1, key, "Gross Weight", str(C.get("grossWeight") or ""))
            # only for clients whose mapping fills it; an empty value is skipped and the cell left alone
            self.cargo_step(n + 1, key, "Net Weight", str(C.get("netWeight") or ""))
            for k, col, _cn in CARGO_TEXT:           # ADR Description (ADR goods) / Description 2 (NADR goods)
                self.cargo_step(n + 1, key, col, str(C.get(k) or ""))
        if len(existing) > len(cargo):
            self.L("Cargo", Line="existing", Value=f"{len(existing) - len(cargo)} line(s)",
                   Status="CHECK — the order has more cargo lines than this shipment: the extra ones are left as they are")
        self.blur_active()
        self.wait(1.0)
