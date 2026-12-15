"""
The Creation class (all steps together), its run order, and the entry points run() / create_order().

Part of helpers/tms_creation (see __init__.py for the whole flow).
"""
import time

from helpers.flow_errors import FlowFailed

from helpers.tms_creation.base import CreationBase, _Stop
from helpers.tms_creation.general import GeneralMixin
from helpers.tms_creation.attachments import AttachmentsMixin
from helpers.tms_creation.grids import GridsMixin
from helpers.tms_creation.lines import LinesMixin
from helpers.tms_creation.cargo_remarks import CargoRemarksMixin
from helpers.tms_creation.dialogs import DialogsMixin
from helpers.tms_creation.copy_orders import CopyOrdersMixin
from helpers.tms_creation.order_list import OrderListMixin
from helpers.tms_creation.equipment import EquipmentMixin
from helpers.tms_creation.edit_orders import EditOrdersMixin


class Creation(GeneralMixin,
               AttachmentsMixin,
               LinesMixin,
               CargoRemarksMixin,
               GridsMixin,
               DialogsMixin,
               CopyOrdersMixin,
               OrderListMixin,
               EquipmentMixin,
               EditOrdersMixin,
               CreationBase):
    """One order-creation run: every step comes from a mixin (one module per TMS screen / step);
    this class only puts them together and holds the run order (run / finish)."""

    # ── run ─────────────────────────────────────────────────────────────────

    def tms_said(self, last=2):
        """The last few TMS message texts of this run (errors BC showed; the VAT question left out). The message
        watcher closes a box the moment it appears, so a failure screenshot no longer shows it: its text is
        carried in the stop reason instead."""
        texts = []
        for r in self.log_rows:
            if r.get("Field") in ("TMS message", "Message") and r.get("Value"):
                t = str(r["Value"]).strip()
                if t in texts:
                    texts.remove(t)
                texts.append(t)
        return texts[-last:]

    def finish(self, stopped):
        self._close_step()
        answered = max(self.msg_watch(False), getattr(self, "_msg_seen", 0))
        if answered:
            self.L("Message", Field="TMS messages answered", Value=f"{answered}x", Status="OK — see the rows above")
        said = self.tms_said() if stopped else []
        if said:
            stopped = f"{stopped} — TMS said: " + " | ".join(s[:200] for s in said)
        total = f"{time.monotonic() - self.started:.0f}s"
        self.L("Timing", Field="TOTAL", Value=total, Status="OK")
        self.emit("flow", f"⏱ Total {total}")
        return {"ok": not stopped and all(c["containerNo"] in self.orders for c in self.containers),
                "stopped": stopped or None, "orders": self.orders, "fileNo": self.file_no, "log": self.log_rows}

    def run(self):
        self.cur = 1
        if not self.until(lambda: self.container("CustomerNo") or self.container("CustomerName"), 10.0):
            return self.finish("BC form not found. Open the TMS Order Card first.")
        try:
            self.general_tab(self.data)
        except (_Stop, FlowFailed) as e:
            self.L("General", Field="-", Status="STOPPED: " + str(e))
            return self.finish("General tab failed: " + str(e))

        for name, section, fn in (("attach", "File", lambda: self.attach_files(self.data.get("files") or [])),
                                  ("lines", "Lines", lambda: self.lines_tab(self.data.get("lines") or [])),
                                  ("cargo", "Cargo", lambda: self.cargo_tab(self.data.get("cargo") or [])),
                                  ("remarks", "Remarks", lambda: self.remarks_tab(self.data.get("remarks")))):
            try:
                fn()
            except FlowFailed:
                raise
            except Exception as e:                       # one section failing does not stop the order
                self.L(section, Status="ERROR: " + str(e).splitlines()[0])
        # No Truck row may stay in Order Equipments: removed before the revenues are calculated (they must not include
        # it) and before the copy (no copy inherits one)
        self.head("4c) ORDER EQUIPMENTS")
        self.ensure_container_type()                     # the copies inherit it, and BC's CONTAINER row comes from it
        self.remove_truck_equipment()

        # Every Lines row must have an address before the revenues and the copy: a copy of an order with an empty
        # address fails (and so does every copy after it). Stops here when one cannot be put right.
        try:
            self.lines_ready_for_copy()
        except _Stop as e:
            self.L("Lines", Field="Before copy", Status="STOPPED: " + str(e))
            return self.finish(("Not copied: " if self.copies else "Not finished: ") + str(e)
                               + " — the order is left in TMS for a person to finish")

        if self.calc:
            try:
                self.calculate_revenues()
            except FlowFailed:
                raise
            except Exception as e:
                self.L("Revenues", Status="ERROR: " + str(e).splitlines()[0])
            # BC can add a Truck row while it calculates the revenues (the check above saw none, TMS showed one after):
            # looked for again here, before the copy, so no copy inherits it
            self.remove_truck_equipment(where="After revenues")

        stopped = None
        if self.copies == 0:
            try:
                self.single_order()
            except FlowFailed:
                raise
            except Exception as e:
                self.L("Flow", Status="STOPPED: " + str(e))
                stopped = str(e)
            return self.finish(stopped)

        copied = False
        try:
            self.copy_order(self.copies)
            copied = True
        except FlowFailed:
            raise
        except Exception as e:
            self.L("Copy", Status="STOPPED: " + str(e))
            stopped = "Copy Order failed: " + str(e)
        if copied:
            try:
                nos = self.close_overview()
                if nos and len(nos) != len(self.containers):
                    self.L("Overview", Status=f"CHECK — {len(nos)} order(s) in overview but {len(self.containers)} container(s) given")
                self.file_no = self.read_file_no()
                self.back_to_list()
                count = self.filter_by_file_no(self.file_no)
                if count != len(self.containers):
                    self.L("Filter", Status=f"CHECK — {count} order(s) on the list but {len(self.containers)} container(s) given")
                self.edit_orders(nos)
                if self.order_errors:
                    stopped = "Not finished: " + "; ".join(self.order_errors)
            except FlowFailed:
                raise
            except Exception as e:
                self.L("Flow", Status="STOPPED: " + str(e))
                stopped = str(e)
        return self.finish(stopped)


def run(page, frame, job, log=None) -> dict:
    """Run the whole flow on the empty new-order card; same result shape as the JS engine."""
    try:
        return Creation(page, frame, job, log).run()
    except FlowFailed:
        raise
    except Exception as e:                               # page closed / crashed mid-run
        raise FlowFailed(f"The native flow stopped unexpectedly (the TMS page may have reloaded): {e}")


# Log statuses that are fine; anything else is something that did not go in as intended.
_BENIGN_STATUS = ("OK", "Clicked", "Dialog closed", "Copies made", "SKIPPED (no file)", "DISABLED")   # DISABLED: BC greys a Copy toggle out itself


def warnings_from(rows) -> list[str]:
    """What could not be done or confirmed, as short "where: what" lines — e.g. "Cargo · Good No.: Order Cargo grid
    not found". The order exists in TMS even then, so the job still succeeds, but the row is flagged."""
    out = []
    for r in rows or []:
        status = str(r.get("Status") or "")
        if not status or status.startswith(_BENIGN_STATUS):
            continue
        where = " · ".join(str(x) for x in (r.get("Section"), r.get("Line"), r.get("Field")) if x)
        out.append(f"{where}: {status}" if where else status)
    return out


def create_order(page, frame, job, log) -> dict:
    """What every customer file calls: run the flow for `job` and return
    {"orders": {container_no: tms_order_no}, "file_no", "log", "warnings"}. Raises FlowFailed (carrying the orders it
    did create) when the run did not finish."""
    result = run(page, frame, job, log)
    rows = result.get("log") or []
    if not result.get("ok"):
        raise FlowFailed(result.get("stopped") or "Some containers did not get a TMS order number.",
                         {"orders": result.get("orders") or {}, "file_no": result.get("fileNo"), "log": rows})
    return {"orders": result["orders"], "file_no": result.get("fileNo") or None, "log": rows,
            "warnings": warnings_from(rows)}
