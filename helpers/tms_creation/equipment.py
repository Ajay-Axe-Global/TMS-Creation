"""
Order Equipments: removing Truck rows and checking the container type.

Part of helpers/tms_creation (see __init__.py for the whole flow).
"""
import logging
from helpers.tms_creation.values import norm
from helpers.best_effort import ignored

logger = logging.getLogger("tms_creation")


class EquipmentMixin:
    """Order Equipments: no Truck row may stay on an order; the container type."""

    # ── Order Equipments: no "Truck" row may stay on an order ───────────────────────────────────────────────────────
    # Opens the Order Equipments section when collapsed, then for every row whose Material Type is Truck: select the
    # row, ⋮ > Delete Line, Yes in BC's "Go ahead and delete?" dialog, and wait until the row is gone.
    # Returns {open, deleted, left, error}. Only rows of the Order Equipments grid are looked at.
    _TRUCK_JS = r"""async () => {
      const sleep = ms => new Promise(r => setTimeout(r, ms));
      const norm = s => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
      const vis = el => !!el && el.getClientRects().length > 0;
      const fire = el => ['mousedown', 'mouseup', 'click'].forEach(type =>
        el.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, view: window })));
      const waitFor = async (fn, timeout = 3000) => {
        const end = Date.now() + timeout;
        while (Date.now() < end) { const r = fn(); if (r) return r; await sleep(50); }
        return null;
      };
      const grid = () => [...document.querySelectorAll('table.ms-nav-grid-data-table')]
        .filter(t => norm((t.querySelector('caption') || {}).textContent) === 'order equipments' && vis(t)).pop()
        || [...document.querySelectorAll('table.ms-nav-grid-data-table')]
        .filter(t => vis(t) && t.querySelector('td[controlname="MaterialType"]')).pop();
      // The section starts folded. Its aria-expanded is not reliable (it says "false" also when open), and a second
      // click folds it again — so: the grid is looked for first, and only when it is not showing is the header
      // clicked, ONCE, then the grid waited for.
      let g0 = await waitFor(grid, 800);
      if (!g0) {
        const head = [...document.querySelectorAll('span[title="Order Equipments"]')]
          .map(s => s.closest('[role="button"]')).filter(Boolean).pop();
        if (!head) return { open: false, deleted: 0, left: 0, error: 'Order Equipments section not found' };
        head.scrollIntoView({ block: 'center' }); head.focus(); fire(head);
        g0 = await waitFor(grid, 5000);
        await sleep(300);
      }
      if (!g0) return { open: false, deleted: 0, left: 0, error: 'Order Equipments grid did not open' };
      // the Material Type cell: found by its column header ("Material Type"), else by its control name, else the
      // row's first option-list cell (what the console script used)
      const typeCol = () => { const g = grid(); return g ? [...g.querySelectorAll('thead tr:first-child th')]
        .findIndex(th => norm(th.getAttribute('abbr') || th.textContent) === 'material type') : -1; };
      const type = row => {
        const i = typeCol();
        const cell = (i >= 0 ? row.querySelectorAll('td')[i] : null)
          || row.querySelector('td[controlname="MaterialType"]') || row.querySelector('td.ms-nav-enumeration');
        if (!cell) return '';
        const sel = cell.querySelector('select');
        if (sel) return ((sel.selectedOptions[0] || {}).textContent || sel.title || '').trim();
        const inp = cell.querySelector('input:not([type=checkbox])');
        return ((inp ? inp.value : cell.textContent) || '').trim();
      };
      const rows = () => { const g = grid(); return g ? [...g.querySelectorAll('tbody tr[role="row"]')] : []; };
      const truck = () => rows().find(r => norm(type(r)) === 'truck');
      const dialog = () => [...document.querySelectorAll('form[controlname="Dialog"]')]
        .find(f => vis(f) && /go ahead and delete/i.test(f.textContent || ''));
      let deleted = 0, error = '';
      for (let n = 0; n < 6; n++) {
        const row = truck();
        if (!row) break;
        const before = rows().length;
        row.scrollIntoView({ block: 'center' });
        const cell = row.querySelector('td[role="gridcell"]');
        if (cell) fire(cell);
        await sleep(150);
        const dots = row.querySelector('a[title="Show more options"]');
        if (!dots) { error = 'no ⋮ button on the Truck row'; break; }
        fire(dots);
        const del = await waitFor(() => [...document.querySelectorAll('li.ms-nav-ctxmenu-item[title="Delete the selected row"]')].find(vis));
        if (!del) { error = 'Delete Line not in the ⋮ menu'; break; }
        fire(del);
        const d = await waitFor(dialog, 4000);
        const yes = d && [...d.querySelectorAll('button')].find(b => norm(b.textContent) === 'yes');
        if (!yes) { error = '"Go ahead and delete?" did not show a Yes button'; break; }
        fire(yes);
        await waitFor(() => !dialog(), 4000);
        await waitFor(() => rows().length < before || !truck(), 4000);
        deleted++;
      }
      const g = grid();
      const heads = g ? [...g.querySelectorAll('thead tr:first-child th')].map(th => norm(th.getAttribute('abbr') || th.textContent)) : [];
      const ti = heads.findIndex(h => h === 'equipment type no.' || h === 'equipment type no');
      const cellText = (r, i) => { const td = i >= 0 ? r.querySelectorAll('td')[i] : null; if (!td) return '';
        const inp = td.querySelector('input:not([type=checkbox])'); return ((inp ? inp.value : td.textContent) || '').trim(); };
      const containers = rows().filter(r => norm(type(r)) === 'container').map(r => cellText(r, ti));
      return { open: true, deleted, left: rows().filter(r => norm(type(r)) === 'truck').length, error, containers,
               seen: rows().map(r => type(r) || '?').join(', ') }; }"""

    def remove_truck_equipment(self, final=False, where=None):
        """No Truck row may stay in Order Equipments (before the copy, and as each order's final check). Removed when
        there; one that cannot be removed is logged CHECK (the run goes on)."""
        try:
            self.close_date_picker()
            self.blur_active()
            r = self.f.evaluate(self._TRUCK_JS) or {}
        except Exception as e:
            r = {"open": False, "deleted": 0, "left": 0, "error": str(e).splitlines()[0] if str(e) else type(e).__name__}
        if r.get("deleted"):                             # BC saves the deletion; the dialog may leave focus somewhere
            self.wait(0.8)
            try:                                         # read once more after the save
                again = self.f.evaluate(self._TRUCK_JS) or {}
                if again.get("open"):                    # a re-check that could not see the grid changes nothing
                    r["left"], r["deleted"] = again.get("left", r.get("left")), r["deleted"] + again.get("deleted", 0)
                    r["error"] = r.get("error") or again.get("error", "")
            except Exception as exc:
                ignored(logger, "re-reading the truck grid after the save", exc)
        where = where or ("Final check" if final else "Before copy")
        if r.get("error") or not r.get("open"):
            self.L("Equipment", Field="Truck rows", Value=where, Actual=f"removed {r.get('deleted', 0)}",
                   Status="CHECK — " + (r.get("error") or "could not check") + "; remove any Truck row in TMS")
        elif r.get("left"):
            self.L("Equipment", Field="Truck rows", Value=where, Actual=f"{r['left']} still there",
                   Status="CHECK — a Truck row could not be removed; remove it in TMS")
        else:
            self.L("Equipment", Field="Truck rows", Value=where,
                   Actual=f"removed {r['deleted']}" if r.get("deleted") else "none", Status="OK")
        self.blur_active()
        if r.get("open"):
            self.ensure_container_equipment(r.get("containers") or [], where, r.get("seen") or "")

    def expected_container_type(self) -> str:
        """The Container Type this order must have: its container's own (a BL can mix types), else the first order's."""
        c = self.containers[self.cur - 1] if 1 <= self.cur <= len(self.containers) else {}
        return str((c.get("general") or {}).get("containerType") or self.data.get("containerType") or "")

    def ensure_container_type(self):
        """The General tab's Container Type is read back; empty or another type is typed again (the proven way).
        BC makes the order's CONTAINER equipment row from it. Returns the type now shown."""
        want = self.expected_container_type()
        cn = "Go4CTR codContainerType"
        if not want:
            return self.field_value(cn)
        shown = self.field_value(cn)
        if norm(shown) == norm(want):
            return shown
        self.L("General", Field="Container Type", Value=want, Actual=shown,
               Status=("EMPTY" if not shown else "DIFFERENT") + " — typing it again")
        self.fill("Container Type", cn, want, lookup=True)
        self.close_date_picker()
        self.blur_active()
        self.wait(1.5)
        return self.field_value(cn)

    def ensure_container_equipment(self, rows: list, where: str, seen: str = ""):
        """Order Equipments must have a CONTAINER row of the order's container type (BC adds it from the Container
        Type). None: the Container Type is put right and the grid read again; still none / another type = CHECK."""
        want = self.expected_container_type()
        ok = lambda found: any(norm(t) == norm(want) for t in found) if want else bool(found)          # noqa: E731
        if not ok(rows):
            self.ensure_container_type()
            self.wait(1.0)
            try:
                again = self.f.evaluate(self._TRUCK_JS) or {}
                if again.get("open"):
                    rows, seen = again.get("containers") or [], again.get("seen") or seen
            except Exception as exc:
                ignored(logger, "re-reading the containers after the save", exc)
        if ok(rows):
            self.L("Equipment", Field="Container row", Value=f"{where}: {want or 'any type'}",
                   Actual=", ".join(rows), Status="OK")
        else:
            self.L("Equipment", Field="Container row", Value=f"{where}: {want or 'any type'}",
                   Actual=(", ".join(t or "(no type)" for t in rows) or "none") + f" — rows seen: {seen or 'none'}",
                   Status="CHECK — Order Equipments has no CONTAINER row of this type; add it in TMS")
