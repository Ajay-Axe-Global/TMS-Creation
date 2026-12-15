"""
Comparing what we typed with what TMS shows: text normalising, numbers, dates in any regional format.

Part of helpers/tms_creation (see __init__.py for the whole flow).
"""
import re

from helpers.convert import date_order


def norm(s) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


# ── dates as TMS shows them ─────────────────────────────────────────────────────────────────────────────────────────
# What we type ("11/19/2026" or "11/19/2026 10:00") and what a cell then shows depends on the signed-in TMS account's
# regional settings: "11/18/2026 10:00 AM" for one account, "19/11/2026 0:00" for another. Whether a cell "has our value"
# is therefore decided on the DATE (and the time, when we typed one), never on the text.
_DT_RE = re.compile(r"(\d{1,4})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{1,4})(?:[\sT,]+(\d{1,2}):(\d{2})(?::\d{2})?\s*([ap]m)?)?", re.I)


def _parse_num(text, sep):
    """A number as TMS shows it ("245.005", "24.500,5", "24500,5") -> float, with `sep` the decimal separator."""
    t = re.sub(r"[^\d,.\-]", "", text or "")
    t = t.replace("." if sep == "," else ",", "").replace(sep, ".")
    try:
        return float(t)
    except ValueError:
        return None


def _dt_parts(text):
    """(year, (first number, second number) as written, minutes since midnight or None) — None when there is no date."""
    m = _DT_RE.search(text or "")
    if not m:
        return None
    a, b, c = int(m[1]), int(m[2]), int(m[3])
    if len(m[1]) == 4:
        year, pair = a, (b, c)
    elif len(m[3]) == 4:
        year, pair = c, (a, b)
    else:
        return None
    minutes = None
    if m[4] is not None:
        h, mi, ap = int(m[4]), int(m[5]), (m[6] or "").lower()
        h = h + 12 if ap == "pm" and h < 12 else 0 if ap == "am" and h == 12 else h
        minutes = h * 60 + mi
    return year, pair, minutes


def same_datetime(typed, shown) -> bool:
    """True when the cell text `shown` is the date (and time) we typed, whichever clock TMS displays it in. Both are
    read in the TMS date order (date_order); day and month are NOT matched either way round any more — that let a
    swapped date (10 Nov stored as 11 Oct) pass as OK."""
    t, s = _dt_parts(typed), _dt_parts(shown)
    if t is None or s is None:
        return False
    (ty, tp, tm), (sy, sp, sm) = t, s
    month, day = tp if date_order() == "mdy" else (tp[1], tp[0])
    smonth, sday = sp if date_order() == "mdy" else (sp[1], sp[0])
    if ty != sy or (month, day) != (smonth, sday):
        return False
    return tm is None or sm is None or tm == sm
