"""
Facts about the TMS screens: required Lines columns, per-order General fields, selectors, column names.

Part of helpers/tms_creation (see __init__.py for the whole flow).
"""
from engine import catalog


REQUIRED = {                                   # Lines check: columns that must be filled per Action Code
    "DEPOT OUT": ["Address No.", "Address Name", "Order Line Ref 1", "Booked DateTime From", "Closing Date Time"],
    "DEPOT IN":  ["Address No.", "Address Name", "Order Line Ref 1", "Booked DateTime From", "Closing Date Time"],
    "*":         ["Address No.", "Address Name"],
}
# General fields a copied order may have to differ in (data key -> label, field id, how it is typed): the same fields
# general_tab fills, corrected on the Edit card of an order whose container has its own value
PER_ORDER_GENERAL = {f.key: (f.label, f.control, catalog.fill_options(f)) for f in catalog.general(per_order=True)}
_BC_MARKERS = ('.ms-nav-edit-control-container, button[aria-label="Add a new filter on a field"], '
               'a[title^="Open record"]')
_CARD_NO_SELECTORS = (".secondary-row--OKG79b9vwIblz3DS .title--m8MvvpvUuMfMrmvJ",
                      '[class*="secondary-row--"] [class*="title--"]')
_INPUT = "input:not([type=checkbox]):not([type=hidden]), select"
_DATE_COLUMNS = {"Booked DateTime From", "Booked DateTime Until", "Closing Date Time"}
# typed with TMS's decimal separator: "24500.5" is "24500,5" where TMS writes 0,00 (else it reads 245005)
_NUMBER_COLUMNS = {"Quantity", "Gross Weight", "Net Weight"}
# Order Cargo text columns typed after the weights: (payload key, column caption, the cell's controlname)
CARGO_TEXT = (("adrDescription", "ADR Description", "ADR Description"), ("description2", "Description 2", "Description2"))
_COL_CONTROLS = {cap: cn for _k, cap, cn in CARGO_TEXT}
# Order Cargo cells are filled inside the page (no mouse click: a click makes BC scroll the grid to the cell and the
# click then misses it). caption -> the cell's controlname
_CARGO_CONTROLS = {"Good No.": "GoodNo", "Quantity": "Quantity", "Gross Weight": "GrossWeight",
                   "Net Weight": "NetWeight", **_COL_CONTROLS}
