"""
Timeouts and switches of the order flow, read once from the environment.

Part of helpers/tms_creation (see __init__.py for the whole flow).
"""
import os


# A read of an element (text, value, attribute) that has just vanished must fail fast: Playwright's own default is 30 s
# per call, which turned a pop-up that redrew into a 30 s stall and a stopped run. Reads use READ_MS; every other
# automatic wait of the order flow is capped at ACTION_TIMEOUT seconds (TMS_ACTION_TIMEOUT, default 15). Waiting for
# something to APPEAR is done by Creation.until(), which has its own, longer limits.
READ_MS = 2000
try:
    ACTION_TIMEOUT = max(5.0, float(os.environ.get("TMS_ACTION_TIMEOUT", "15")))
except ValueError:
    ACTION_TIMEOUT = 15.0

# The quick way of filling (set from inside the page, then read back; what did not take is typed the old way).
# TMS_FAST_GENERAL=0 / TMS_FAST_LINES=0 go back to typing every field / cell one key at a time.
FAST_GENERAL = os.environ.get("TMS_FAST_GENERAL", "1") != "0"
FAST_LINES = os.environ.get("TMS_FAST_LINES", "1") != "0"

# The Address No. typed on a Lines row named "UNLOAD" when TMS left it empty (some trade lanes have DEPOT OUT, UNLOAD,
# DEPOT IN, and TMS does not always fill the UNLOAD address; a copy made with an empty address fails).
# TMS_UNLOAD_ADDRESS_NO="" turns the default off: the run then stops before the copy instead.
UNLOAD_ADDRESS_NO = os.environ.get("TMS_UNLOAD_ADDRESS_NO", "1759").strip()

# Seconds to wait for BC to finish making the copies after OK in the Copy Order dialog.
try:
    COPY_WAIT = max(20.0, float(os.environ.get("TMS_COPY_WAIT", "180")))
except ValueError:
    COPY_WAIT = 180.0
