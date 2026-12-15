"""
The TMS worker: turns queued jobs (helpers/jobs.py) into real browser runs.

For each claimed job, in a slot of the browser pool and a fresh context loaded with
THE REQUESTING USER'S saved TMS session:
    1. log in (helpers/tms_login.py) — answers the Microsoft phone call flow, then saves
       the session so the next job for that user starts already signed in
    2. navigate (helpers/tms_nav.py): Home -> Orders -> New, or List -> New
    3. fill the order (clients/<customer>.py)  <- not built yet, see there

Safety switch: TMS_CREATE_ENABLED defaults to OFF. The live TMS may create a blank order
the moment +New is clicked, so with the switch off a job is a DRY RUN — it logs in, saves
the session and reaches the Orders list, but never clicks New. Turn it on in .env only
when creation is meant to happen.

Settings (.env):
    TMS_BROWSERS         Chromium browsers in the pool (default 3; 0 = no pool in this process)
    TMS_SLOTS            job slots per browser (default 3)  -> 3 x 3 = 9 jobs at once. One user never has two.
    (recycling, health, shutdown, queue-alert settings: see helpers/browser_pool.py)
    TMS_HEADLESS         1 = invisible browser (servers). Default 0: the browser window is
                         shown, so the login and the phone-call step can be watched.
    TMS_CREATE_ENABLED   see above (default false)
    TMS_POLL_SECONDS     how often an idle worker looks for work (default 2)
"""
import logging
import os
from pathlib import Path

from database.db import SessionLocal
from database.models import JobArtifact, JobLog, TmsJob
from helpers import flows, job_video, jobs, order_builder, shipment_files, tms_login, tms_nav
from helpers.flow_errors import FlowFailed, FlowNotReady
from helpers.best_effort import ignored

logger = logging.getLogger("tms_worker")

EVIDENCE_DIR = shipment_files.UPLOADS_ROOT / "jobs"
TRANSIENT_RETRY_SECONDS = 30


def _flag(name: str, default: str) -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes")


def create_enabled() -> bool:
    return _flag("TMS_CREATE_ENABLED", "false")


def headless() -> bool:
    return _flag("TMS_HEADLESS", "0")


# ── one job ──────────────────────────────────────────────────────────────────

# A red banner laid over the top of the page just before the failure screenshot: why the run stopped, with the text of
# the TMS message that caused it. The flow's message watcher closes BC's message boxes the moment they appear, so the
# box itself is never on the screenshot.
_NOTE_JS = r"""(text) => {
  let d = document.getElementById('__pwFailNote');
  if (!d) { d = document.createElement('div'); d.id = '__pwFailNote'; document.body.appendChild(d); }
  d.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:2147483647;background:#b42318;color:#fff;' +
    'font:14px/1.4 Segoe UI,Arial,sans-serif;padding:10px 14px;white-space:pre-wrap;box-shadow:0 2px 6px rgba(0,0,0,.3)';
  d.textContent = 'Run stopped: ' + text;
  return true; }"""


def _evidence(db, job: TmsJob, page, note: str | None = None) -> None:
    """Failure screenshot, saved under uploads/jobs/<id>/ and recorded as an artifact. `note` (why the run stopped)
    is shown on it as a banner."""
    try:
        folder = EVIDENCE_DIR / str(job.id)
        folder.mkdir(parents=True, exist_ok=True)
        if note:
            try:
                page.evaluate(_NOTE_JS, str(note)[:1500])
            except Exception as exc:
                ignored(logger, "showing the stop reason on the failure screenshot", exc)
        page.screenshot(path=str(folder / "failure.png"))
        db.add(JobArtifact(job_id=job.id, kind="screenshot", path=f"jobs/{job.id}/failure.png"))
        db.commit()
    except Exception:
        logger.warning("Could not save a failure screenshot for job %s", job.id)


def _checkpoint(db, job_id: int, kind: str, value: str) -> None:
    """Save what TMS has just shown us, while the flow is still running: the first order's number (right after
    the customer and trade lane are chosen) and the File No. (right after the copies, before the list filter).
    If the run dies later, these are what tells a person — and the duplicate guard — that something exists."""
    value = (value or "").strip()[:60]
    if not value:
        return
    job = db.get(TmsJob, job_id)
    shipment = job.shipment
    if kind == "tms_no":
        shipment.tms_first_order_no = value
        batch = _batch(job)
        if len(batch) == 1:                              # a batch of one container: that order IS the container's
            batch[0].tms_order_no = value
            batch[0].tms_status = "created"
        job.stage = "created"
    else:
        shipment.tms_file_no = value
        for c in _batch(job):                            # an order already saved (a batch of one) gets it at once
            if c.tms_order_no and not c.tms_file_no:
                c.tms_file_no = value
        job.stage = "copied"
    db.commit()
    label = "TMS order no." if kind == "tms_no" else "File No."
    jobs.log_event(db, job_id, kind, f"{label} {value} saved.")


def _batch(job: TmsJob) -> list:
    """The shipment's containers this job creates (its payload's), in the payload's order. Containers of the BL that
    are not in the job (created in another batch, or to be created later) are never touched by it."""
    by_no = {c.container_no: c for c in job.shipment.containers}
    return [by_no[c["container_no"]] for c in job.payload.get("containers") or [] if c["container_no"] in by_no]


def _store_result(db, job: TmsJob, result: dict) -> None:
    """Each container of THIS batch: its own TMS order no. and the batch's File No. (the shipment keeps the latest
    run's File No. too)."""
    shipment = job.shipment
    file_no = result.get("file_no") or shipment.tms_file_no
    shipment.tms_file_no = file_no
    orders = result.get("orders") or {}
    for c in _batch(job):
        c.tms_order_no = orders.get(c.container_no) or c.tms_order_no
        c.tms_status = "done" if c.tms_order_no else "failed"
        if c.tms_order_no and file_no and not c.tms_file_no:
            c.tms_file_no = file_no
    db.commit()


def _s(value):
    return None if value is None else str(value)[:500]


def _store_flow_log(db, job: TmsJob, rows: list) -> None:
    """The flow script's own log table (one row per field it filled / step it took) into JobLog, so
    what happened to every field is on record per container."""
    if not rows:
        return
    base = db.query(JobLog).filter_by(job_id=job.id).count()
    containers = job.payload["containers"]
    for i, r in enumerate(rows, 1):
        order = r.get("Order") or 0
        field = " · ".join(x for x in (_s(r.get("Line")), _s(r.get("Field"))) if x) or None
        db.add(JobLog(job_id=job.id, seq=base + i,
                      container_no=containers[order - 1]["container_no"] if 1 <= order <= len(containers) else None,
                      section=(_s(r.get("Section")) or "")[:40] or None, field=field and field[:500],
                      value=_s(r.get("Value")), actual=_s(r.get("Actual")), status=_s(r.get("Status"))))
    db.commit()


def run_job(db, browser, job_id: int, *, bc_url: str | None = None) -> None:
    """Run one claimed job to an outcome. Never raises: every failure becomes a status."""
    job = db.get(TmsJob, job_id)
    def emit(kind, message):
        if kind in ("tms_no", "file_no"):
            try:
                _checkpoint(db, job_id, kind, message)
            except Exception:                            # never let a bookkeeping error stop the flow itself
                logger.exception("Job %s: could not save %s %r", job_id, kind, message)
                db.rollback()
            return
        jobs.log_event(db, job_id, kind, message)
    cred = job.user.tms_credential
    if cred is None:
        jobs.set_outcome(db, job, "failed", code="no_credential", message="This user has no TMS login set.")
        return

    # Fail before opening a browser if the document to attach has gone missing.
    for attached in job.payload.get("files") or []:
        if not Path(attached["path"]).is_file():
            jobs.set_outcome(db, job, "failed", code="file_missing",
                             message=f'The attached file "{attached["name"]}" is no longer on the server — upload it again.')
            return

    # Screen recording of this run (helpers/job_video.py). Not for a dry run: nothing is created, nothing to review.
    recording = job_video.start(db, job) if create_enabled() else None
    context = page = None
    try:
        # A failed login gets a screenshot: what Microsoft showed (stuck screen, unanswered call, or the
        # "password is incorrect" message with the account it was typed for).
        context, page, login = tms_login.get_logged_in_context(
            browser, db, cred, bc_url=bc_url, on_event=emit,
            video_dir=recording.folder if recording else None, video_size=recording.size if recording else None,
            on_failure=lambda pg, err: _evidence(db, job, pg) if err.code in ("mfa_failed", "timeout", "invalid_credentials") else None)
        frame = tms_nav.open_new_order(page, create=create_enabled(), on_event=emit)

        if not create_enabled():
            tms_login.persist_session(db, cred, context)
            jobs.set_outcome(db, job, "dry_run",
                             message="Dry run: signed in to TMS and reached the Orders list. Nothing was created "
                                     "(TMS_CREATE_ENABLED is off).")
            return

        job.stage = "card"
        db.commit()
        flow = flows.require(db, job.client, job.payload.get("flow"))   # the mapping / client file the job was queued with
        result = order_builder.create_order(db, page, frame, job.payload, emit, flow)
        _store_flow_log(db, job, result.pop("log", []))
        warnings = result.pop("warnings", [])
        _store_result(db, job, result)
        tms_login.persist_session(db, cred, context)
        if all(c.tms_status == "done" for c in _batch(job)):
            if warnings:
                # The order(s) exist, but something was not entered or could not be confirmed (for example a
                # collapsed pane) — say so on the row instead of reporting a clean success.
                more = f" (+{len(warnings) - 4} more)" if len(warnings) > 4 else ""
                jobs.set_outcome(db, job, "done", code="warnings",
                                 message="Created, but check in TMS — " + "; ".join(warnings[:4]) + more)
            else:
                jobs.set_outcome(db, job, "done")
        else:
            jobs.set_outcome(db, job, "failed", code="partial",
                             message="Some containers did not get a TMS order no. — check TMS before retrying.")

    except tms_login.InvalidCredentialsError as e:
        jobs.set_outcome(db, job, "failed", code=e.code, message=str(e))
    except (tms_login.MfaFailedError, tms_login.LoginTimeoutError) as e:
        jobs.set_outcome(db, job, "needs_relogin", code=e.code, message=str(e))
    except tms_login.TmsUnreachableError as e:
        # Transient: try again shortly, a few times, before giving up.
        if job.attempts < job.max_attempts:
            jobs.log_event(db, job_id, "retry", f"TMS unreachable — retrying in {TRANSIENT_RETRY_SECONDS}s.")
            jobs.set_outcome(db, job, "queued", code=e.code, message=str(e), requeue_in=TRANSIENT_RETRY_SECONDS)
        else:
            jobs.set_outcome(db, job, "failed", code=e.code, message=str(e))
    except tms_nav.TmsNavigationError as e:
        if page:
            _evidence(db, job, page, note=str(e))
        jobs.set_outcome(db, job, "failed", code="navigation", message=str(e))
    except FlowFailed as e:
        res = e.result or {}
        if res.get("orders") or res.get("file_no"):
            _store_result(db, job, {"orders": res.get("orders") or {}, "file_no": res.get("file_no")})
        _store_flow_log(db, job, res.get("log") or [])
        if page:
            _evidence(db, job, page, note=str(e))
        db.refresh(job.shipment)
        saved = job.shipment.tms_first_order_no
        advice = (" Orders already created in TMS were recorded — check TMS; this shipment will not be created again."
                  if res.get("orders") else
                  f" TMS order {saved} was created and saved (File No. {job.shipment.tms_file_no or '—'}) but not finished — "
                  "check it in TMS; this shipment will not be created again." if saved else
                  " An unfinished order may have been left in TMS — check before retrying.")
        jobs.set_outcome(db, job, "failed", code="flow_failed", message=str(e) + advice)
    except FlowNotReady as e:
        if page:
            _evidence(db, job, page, note=str(e))
        jobs.set_outcome(db, job, "failed", code="flow_not_implemented", message=str(e))
    except Exception as e:                                   # noqa: BLE001 — a job must always end
        logger.exception("Job %s crashed", job_id)
        if page:
            _evidence(db, job, page, note=f"Unexpected error: {e}")
        jobs.set_outcome(db, job, "failed", code="unexpected", message=f"Unexpected error: {e}")
    finally:
        if context is not None:
            try:
                context.close()               # this is what completes the video file (also after a browser crash)
            except Exception as exc:
                ignored(logger, "closing the browser context", exc)
        job_video.finish(db, recording, job)  # keeps whatever was recorded, success or not; sets how long it is kept


# ── the pool ─────────────────────────────────────────────────────────────────

_pool = None


def start_workers(count: int | None = None):
    """Recover jobs a previous run left half-done, then start the browser pool (helpers/browser_pool.py)."""
    global _pool
    from helpers.browser_pool import BrowserPool
    if os.getenv("TMS_WORKERS", "").strip() == "0" or os.getenv("TMS_BROWSERS", "").strip() == "0" or count == 0:
        logger.info("TMS browser pool disabled.")
        return None
    try:
        db = SessionLocal()
        recovered = jobs.recover_interrupted(db)
        if recovered:
            logger.warning("Recovered %d interrupted job(s) after restart.", recovered)
        cut = job_video.recover(db)          # recordings of runs the last server never finished: keep what exists
        if cut:
            logger.warning("Kept %d recording(s) of interrupted job(s).", cut)
    finally:
        SessionLocal.remove()
    _pool = BrowserPool(headless=headless())
    _pool.start()
    logger.info("TMS browser pool: up to %d browsers x %d slots; creation %s; browser %s.",
                _pool.max_browsers, _pool.slots, "ENABLED" if create_enabled() else "off (dry run)",
                "hidden" if headless() else "visible")
    import atexit
    import signal
    atexit.register(stop_workers)
    try:
        signal.signal(signal.SIGTERM, lambda *_: (stop_workers(), os._exit(0)))
    except ValueError:                                       # not the main thread
        pass
    return _pool


def stop_workers() -> None:
    """Graceful stop: no new claims, running jobs get TMS_SHUTDOWN_GRACE seconds, then the browsers close."""
    global _pool
    pool, _pool = _pool, None
    if pool is not None:
        pool.stop()
