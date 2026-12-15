"""
Step 2: attaching the documents.

Part of helpers/tms_creation (see __init__.py for the whole flow).
"""
import base64
import logging
import mimetypes
from pathlib import Path

from helpers.flow_errors import FlowFailed

from helpers.tms_creation.base import _Stop

logger = logging.getLogger("tms_creation")


class AttachmentsMixin:
    """2) Attach: drop each document on its Document Type zone."""

    # ── 2) attach file ──────────────────────────────────────────────────────

    def attach_files(self, files):
        """Every document, each dropped on the zone of the type the user put it under (ANDER / CUSTOMS / DN / ORDER)."""
        self.head("2) ATTACH FILE")
        if not files:
            self.L("File", Status="SKIPPED (no file)")
            return
        for F in files:
            try:
                self.attach_file(F)
            except FlowFailed:
                raise
            except Exception as e:                       # one document failing does not stop the others
                self.L("File", Field=F.get("docType"), Value=F.get("path"), Status="ERROR: " + str(e).splitlines()[0])

    def attach_file(self, F):
        p = Path(F["path"])
        sel = f"div.docTypedCol#{F['docType']}"
        mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        payload = {"b64": base64.b64encode(p.read_bytes()).decode("ascii"), "name": p.name, "mime": mime}

        def zone_frame():
            for fr in self.pg.frames:                    # the add-in lives in a nested iframe
                try:
                    z = fr.locator(sel)
                    for i in range(min(z.count(), 5)):
                        if z.nth(i).is_visible():
                            return fr, z.nth(i)
                except Exception:
                    continue
            return None

        found = self.until(zone_frame, 20.0, 0.3)
        if not found:
            raise _Stop("Not found in any frame: " + sel)
        fr, zone = found
        zone.scroll_into_view_if_needed()
        rows_before = zone.locator("tbody tr").count()

        def rows_now():
            f2 = zone_frame()
            return f2[1].locator("tbody tr").count() if f2 else 0

        dt = fr.evaluate_handle("""({b64, name, mime}) => {
            const bytes = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
            const dt = new DataTransfer();
            dt.items.add(new File([bytes], name, { type: mime }));
            return dt; }""", payload)
        targets = [zone, zone.locator("table.table-library").first, fr.locator("body")]
        for t in targets:
            try:
                if not t.count():
                    continue
                for ev in ("dragenter", "dragover", "drop"):
                    t.dispatch_event(ev, {"dataTransfer": dt})
                if self.until(lambda: rows_now() > rows_before, 15.0, 0.5):
                    self.L("File", Field=F["docType"], Value=p.name, Status="OK")
                    self.wait(1.0)
                    return
            except Exception as e:
                logger.info("drop failed on a target: %s", e)
        self.L("File", Field=F["docType"], Value=str(p), Status="CHECK — no new row in " + F["docType"])
