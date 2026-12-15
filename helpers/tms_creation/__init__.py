"""
Native Playwright TMS order-creation flow (a port of the hand-tested script).

Starts on the EMPTY NEW-ORDER CARD (helpers/tms_nav.open_new_order has already got there) and does:

    1) General   customer -> trade lane pop-up, fields, VAT prompts          5) Calculate Revenues
    2) Attach    arrival notice dropped on the Document Types zone           6) Copy Order x (N-1)       } only
    3) Lines     depot addresses, refs, booked dates                         7) Copy Orders overview     } with
    4) Cargo     goods, qty, gross / net weight                          8) File No. from the card   } more
                                                                             9) Back -> list             } than
    ONE container: the card IS the order; its number is read from the        10) filter by File No.      } one
    header, Container No. + Seal No. are typed on the same card.             11) per order: Container No. + Seal No.
    N containers:  fill the first order, copy it N-1 times, filter the list      (Edit -> Next), read back, check Lines
                   by File No. and set container + seal on each order.

Contract:

    run(page, frame, job, log) -> {"ok", "stopped", "orders": {container_no: tms_order_no}, "fileNo", "log": [rows]}

`job` is the dict clients/emvia.to_job() builds ({"data", "containers", "calcRevenues", "timeoutMs"}),
`log(kind, message)` receives the step headings, `log` rows are {Order, No, Section, Line, Field,
Value, Actual, Extra, Status} (warnings_from() below turns them into warnings).

Differences from the JS: input is Playwright's real (trusted) keyboard/mouse events instead of synthetic ones, the
file is dropped with a real DataTransfer built in the add-in frame, and every value typed into the two order
fields is READ BACK and compared (Section "Verify").

Modules (one per step / screen; the Creation class is assembled from their mixins in flow.py):

    settings.py        Timeouts and switches of the order flow, read once from the environment.
    page_js.py         JavaScript run inside the TMS page (page.evaluate) that more than one step uses.
    fields.py          Facts about the TMS screens: required Lines columns, per-order General fields, selectors, column names.
    values.py          Comparing what we typed with what TMS shows: text normalising, numbers, dates in any regional format.
    base.py            Creation's core (CreationBase) and the internal stop signal.
    general.py         Step 1: the General tab.
    attachments.py     Step 2: attaching the documents.
    grids.py           The grid machinery shared by the Lines and Order Cargo steps.
    lines.py           Step 3: the Lines tab.
    cargo_remarks.py   Order Remarks and step 4: Order Cargo.
    dialogs.py         Action bar buttons, tabs and message dialogs.
    copy_orders.py     Steps 5 to 7: Calculate Revenues, Copy Order and the Copy Orders overview.
    order_list.py      Steps 8 to 10: File No., back to the Orders list, filtering the list.
    equipment.py       Order Equipments: removing Truck rows and checking the container type.
    edit_orders.py     Step 11: editing every order after the copy.
    flow.py            The Creation class (all steps together), its run order, and the entry points run() / create_order().
"""
from helpers.tms_creation.fields import CARGO_TEXT
from helpers.tms_creation.flow import Creation, create_order, run, warnings_from
from helpers.tms_creation.values import norm, same_datetime

__all__ = ["CARGO_TEXT", "Creation", "create_order", "norm", "run", "same_datetime", "warnings_from"]
