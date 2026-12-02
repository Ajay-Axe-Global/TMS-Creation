"""
TMS navigation after login: get from wherever TMS landed to an EMPTY NEW ORDER card
(the card the flow script starts from).

After login TMS lands on one of two screens, so this looks at what is showing instead of
assuming a path:
    HOME page   -> click "Orders" (the menu item "Orders, Executes the Orders"),
                   then "+ New" on the Orders list
    ORDERS list -> click "+ New"
    BLANK PROFILE page ("My Business Central — Blank Profile", Home (1) - TMS Orders)
                -> click "TMS Orders" (opens the Orders list), then "+ New"
    EMPTY BLANK PROFILE (no link at all) -> the role explorer: "Van Moer Transport" -> "All Reports" -> "All" tab
                -> GO4TMS "Order Management" -> "Orders" (Open Orders) -> "+ New"
    (an empty order card already open -> nothing to do)

With create=False (a dry run) it stops on the Orders list and never clicks New — clicking
New in the live TMS may itself create a blank order record, so that step is only taken when
creation is deliberately enabled.

Business Central renders its UI inside an iframe, so every screen is looked for in every
frame of the page; the frame that ends up holding the order card is returned, because
that is the frame the rest of the flow works in.

Business Central STACKS pages: opening the Orders list leaves the Home page mounted underneath,
covered by the new view. Playwright still counts a covered button as "visible", so everything
here also requires the element to be ON TOP (what is actually at its centre point, the same
test the flow script's own `shown()` uses) — otherwise the Home page's Orders button, hidden
behind the list, would be mistaken for the current screen and clicked again and again.

Selectors are the ones from the recorded session: menu item "Orders, Executes the Orders",
menu item "New", and the "Customer Name" combobox that marks the order card.
"""
import logging
import re
import time

logger = logging.getLogger("tms_nav")

POLL_SECONDS = 0.4

_ORDERS_MENU = re.compile(r"^Orders(,|\s*$)", re.I)       # "Orders, Executes the Orders"
_ORDER_MANAGEMENT = re.compile(r"^\s*Order Management\s*$", re.I)   # the Home page's menu that holds Orders
_NEW_BUTTON = re.compile(r"^New\s*$", re.I)               # exactly "New" — not "New Order", "New Quote"
_CUSTOMER_NAME = re.compile(r"^Customer Name", re.I)      # the order card's Customer Name combobox


class TmsNavigationError(Exception):
    """TMS never reached the new-order card (an unrecognised screen, or TMS stuck)."""

    def __init__(self, message: str, url: str | None = None, state: str | None = None):
        super().__init__(message)
        self.url = url
        self.state = state


# True when the element is sized, inside the viewport, and is what the browser would hit at its
# centre — i.e. nothing (such as a newer stacked view) is covering it.
_ON_TOP_JS = """el => {
  const r = el.getBoundingClientRect();
  if (r.width < 2 || r.height < 2) return false;
  const x = r.left + r.width / 2, y = r.top + r.height / 2;
  if (x < 0 || y < 0 || x > window.innerWidth || y > window.innerHeight) return false;
  const hit = el.ownerDocument.elementFromPoint(x, y);
  return !!hit && (hit === el || el.contains(hit) || hit.contains(el));
}"""


MAX_MATCHES = 25


def _on_top_match(locator):
    """The first match that is showing AND on top, or None. EVERY match is checked, not just the
    first: a covered page underneath (Home) can hold a look-alike earlier in the DOM than the one
    on the screen the user is actually looking at (the list's New)."""
    try:
        matches = locator.all()[:MAX_MATCHES]
    except Exception:
        return None
    for el in matches:
        try:
            if el.is_visible() and bool(el.evaluate(_ON_TOP_JS, timeout=2000)):
                return el
        except Exception:
            continue
    return None


def _visible(locator) -> bool:
    """Showing AND on top (not covered by another stacked view)."""
    return _on_top_match(locator) is not None


def _first_visible(frame, roles, name):
    """The first on-top element with one of `roles` and this accessible name, or None."""
    for role in roles:
        el = _on_top_match(frame.get_by_role(role, name=name))
        if el is not None:
            return el
    return None


def _card_open(frame) -> bool:
    return (_visible(frame.get_by_role("combobox", name=_CUSTOMER_NAME))
            or _visible(frame.locator('.ms-nav-edit-control-container[controlname="CustomerNo"]')))


# The Blank Profile page's "TMS Orders" link: its aria-label first, else the Home tree item that says TMS Orders.
# Only a link that is showing is clicked. Returns which one was clicked, or "" when this frame has neither.
_TMS_ORDERS_JS = r"""() => {
  // showing AND on top: BC keeps this page mounted under the list it opens — a covered link is not clicked again
  const shown = el => {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    const hit = document.elementFromPoint(r.left + Math.min(r.width / 2, 20), r.top + r.height / 2);
    return !!hit && (hit === el || el.contains(hit) || hit.contains(el));
  };
  const a = [...document.querySelectorAll('[aria-label="Open TMS Orders"]')].find(shown);
  if (a) { a.click(); return 'Open TMS Orders link'; }
  const t = [...document.querySelectorAll('[role="treeitem"]')]
    .find(el => /TMS Orders/.test(el.innerText || '') && shown(el));
  if (t) { t.click(); return 'TMS Orders tree item'; }
  return '';
}"""


def _click_tms_orders(frame) -> str:
    try:
        return frame.evaluate(_TMS_ORDERS_JS) or ""
    except Exception:
        return ""


EXPLORER_AFTER = 6                 # seconds on an unknown screen before the role-explorer way (step 5) starts
EXPLORER_EXTRA = 45                # the explorer way gets this long from its first click (five pages to load)
_COMPANY_HOME = re.compile(r"^\s*Van Moer Transport\s*$", re.I)       # the company name button: back to Home
_ALL_REPORTS = re.compile(r"^\s*All Reports\s*$", re.I)
_ALL_TAB = re.compile(r"^Show features for all", re.I)               # the explorer's "All" tab
_ORDER_MGMT_NODE = re.compile(r"^\s*Order Management\s*$", re.I)
_OPEN_ORDERS = re.compile(r"^\s*Open Orders\s*$", re.I)               # the "- Orders" item under Order Management
_EXPLORER_MAX = {"open_orders": 3, "order_mgmt": 3, "all_tab": 2, "all_reports": 2, "home": 2}


def _explorer_step(frame, done: dict):
    """The furthest role-explorer step showing in this frame: (kind, element, message), or None. The furthest first,
    so a page further along is never sent back; Home / All Reports are not clicked again once Orders was opened."""
    def ok(kind):
        return done.get(kind, 0) < _EXPLORER_MAX[kind]
    el = _first_visible(frame, ("treeitem",), _OPEN_ORDERS)
    if el is not None:
        return ("open_orders", el, "Role explorer — opening Orders.") if ok("open_orders") else None
    el = _first_visible(frame, ("treeitem",), _ORDER_MGMT_NODE)
    if el is not None:                                   # the first one is GO4TMS's (the second, CS WH's, is the same)
        return ("order_mgmt", el, "Role explorer — expanding Order Management.") if ok("order_mgmt") else None
    if done.get("open_orders"):
        return None                                      # Orders was opened: the list is loading, never go back
    el = _first_visible(frame, ("tab",), _ALL_TAB)
    if el is not None:
        return ("all_tab", el, "Role explorer — showing All.") if ok("all_tab") else None
    el = _first_visible(frame, ("menuitem", "link", "button"), _ALL_REPORTS)
    if el is not None:
        return ("all_reports", el, "Opening All Reports (the role explorer).") if ok("all_reports") else None
    el = _first_visible(frame, ("button", "link", "menuitem"), _COMPANY_HOME)
    if el is not None and ok("home"):
        return ("home", el, "Empty start page — clicking Van Moer Transport (Home).")
    return None


def open_new_order(page, *, timeout: int = 60, on_event=None, create: bool = True):
    """Navigate to an empty new-order card and return the Frame it is in.

    create=False stops on the Orders list instead (returning the Frame holding it) and does
    not click New. Raises TmsNavigationError if the target is not reached within `timeout`."""
    def emit(kind, message):
        logger.info("%s — %s", kind, message)
        if on_event:
            try:
                on_event(kind, message)
            except Exception:
                logger.exception("on_event callback failed")

    last: dict[str, float] = {}

    def due(key, seconds):
        now = time.monotonic()
        if now - last.get(key, -1e9) >= seconds:
            last[key] = now
            return True
        return False

    state = "unknown"
    orders_clicked = False          # Orders has been clicked once: from here on we are heading for the list's New
    menu_clicks = 0                 # times the Order Management menu was opened (the hidden-Orders exception)
    tms_orders_clicks = 0           # times "TMS Orders" was clicked on the Blank Profile page
    started = time.monotonic()      # the role-explorer way (step 5) only starts once nothing else has worked a while
    explorer: dict[str, int] = {}   # step 5: clicks per kind (home, all_reports, all_tab, order_mgmt, open_orders)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            frames = list(page.frames)
        except Exception:
            frames = []
        for frame in frames:
            # 1. The empty order card is open: done.
            if _card_open(frame):
                emit("order_card", "New order card is open.")
                return frame

            # 2. HOME page (role centre): open the Orders list first.
            orders = _first_visible(frame, ("menuitem", "link"), _ORDERS_MENU)
            if orders is not None:
                state = "home"
                if due("orders", 4):
                    emit("home", "On the home page — opening Orders.")
                    orders_clicked = True
                    try:
                        orders.click(timeout=5000)
                    except Exception as e:
                        logger.warning("Clicking Orders failed: %s", e)
                break

            # 2b. THE EXCEPTION: on the home page the Orders button is sometimes hidden (it only shows once the
            # "Order Management" menu is open). Open that menu once; Orders then appears and step 2 clicks it.
            # Only before Orders has been clicked: on the Orders list the Order Management caption is still on the
            # screen, and clicking it there would loop back to Home. At most twice (a retry if Orders stays hidden).
            if not orders_clicked and menu_clicks < 2:
                menu = _on_top_match(frame.locator(".ms-navbar-node-caption").filter(has_text=_ORDER_MANAGEMENT))
                if menu is not None:
                    state = "home_menu"
                    if due("menu", 5):
                        menu_clicks += 1
                        emit("home", "Orders is hidden — opening the Order Management menu.")
                        try:
                            menu.click(timeout=5000)
                        except Exception as e:
                            logger.warning("Clicking Order Management failed: %s", e)
                    break

            # 3. ORDERS list: "+ New".
            new = _first_visible(frame, ("menuitem", "button"), _NEW_BUTTON)
            if new is not None:
                state = "list"
                if not create:
                    emit("list", "On the Orders list (dry run — not clicking New).")
                    return frame
                if due("new", 8):
                    emit("list", "On the Orders list — clicking New.")
                    try:
                        new.click(timeout=5000)
                    except Exception as e:
                        logger.warning("Clicking New failed: %s", e)
                break

            # 4. THE "BLANK PROFILE" PAGE ("My Business Central — Blank Profile", Home (1) - TMS Orders): no Orders
            # menu and no New button — the "TMS Orders" link opens the list, whose New step 3 then clicks. Only
            # reached when this frame shows no New (the list itself never gets here). Every 5 s, at most 4 times.
            if tms_orders_clicks < 4 and due("tms_orders", 5):
                how = _click_tms_orders(frame)
                if how:
                    tms_orders_clicks += 1
                    state = "blank_profile"
                    emit("home", f"On the Blank Profile page — opening TMS Orders ({how}).")
                    break

            # 5. THE EMPTY "BLANK PROFILE" PAGE (some users): no Orders menu, no New, no TMS Orders link. The way in
            # is the role explorer: "Van Moer Transport" (home) -> "All Reports" -> the "All" tab -> GO4TMS
            # "Order Management" (expand) -> "Open Orders" -> the Orders list, whose New step 3 clicks.
            # Only after EXPLORER_AFTER s with no known screen (a list still loading is never sent home), then the
            # furthest step that is showing is taken; each kind a few times at most.
            if time.monotonic() - started >= EXPLORER_AFTER or explorer:
                step = _explorer_step(frame, explorer)
                if step:
                    kind, el, message = step
                    if due("explorer_" + kind, 3):
                        if not explorer:                 # first explorer click: give the way in its own time
                            deadline = max(deadline, time.monotonic() + EXPLORER_EXTRA)
                        explorer[kind] = explorer.get(kind, 0) + 1
                        state = "explorer"
                        emit("home", message)
                        try:
                            el.click(timeout=5000)
                        except Exception as e:
                            logger.warning("Explorer click (%s) failed: %s", kind, e)
                    break
        time.sleep(POLL_SECONDS)

    try:
        url = page.url
    except Exception:
        url = None
    raise TmsNavigationError(
        f"Did not reach the new-order card within {timeout}s (last screen seen: {state}).",
        url=url, state=state)
