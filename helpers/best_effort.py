"""
Best-effort steps: a failure is expected now and then and changes nothing (closing a date picker that has already
closed, clicking OK on a pop-up that went away, closing a browser that crashed), so the run goes on. But a failure is
never silent:

    try:
        neutral.click(timeout=2000)
    except Exception as exc:
        ignored(logger, "clicking a neutral field", exc)

A Playwright error (timeout, element gone, page closed) is the expected kind: logged at DEBUG. Anything else
(AttributeError, TypeError, KeyError ...) is most likely a bug in our code: logged as a WARNING with its traceback,
so it shows in logs/app.log.
"""
from __future__ import annotations

import logging

try:
    from playwright.sync_api import Error as PlaywrightError
except ImportError:                                  # Playwright not installed (tools that never drive a browser)
    PlaywrightError = ()

EXPECTED = (PlaywrightError, OSError) if PlaywrightError else (OSError,)


def ignored(logger: logging.Logger, what: str, exc: BaseException) -> None:
    """Log a failure of a best-effort step that the run goes on without."""
    if isinstance(exc, EXPECTED):
        first = (str(exc).strip().splitlines() or [type(exc).__name__])[0]
        logger.debug("%s skipped: %s", what, first[:300])
    else:
        logger.warning("%s failed unexpectedly (the run goes on): %r", what, exc, exc_info=exc)
