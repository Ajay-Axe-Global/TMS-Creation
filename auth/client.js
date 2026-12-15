// Shared front-end helpers: sign-out, authenticated fetch, HTML escaping.
//
// The session token lives in an HttpOnly cookie set by the server: no script on the page can read it, and the browser
// sends it by itself with every same-origin request. Pages are guarded on the server (main.py), so a page that loads
// is already signed in. Every request carries X-Requested-With, which the server requires on anything that changes
// data (helpers/decorators.py): another site cannot add that header, so it cannot forge a request.
const CSRF_HEADERS = { "X-Requested-With": "tms" };

// Older versions kept the token in localStorage: remove any copy still sitting there.
try { localStorage.removeItem("tms_token"); } catch {}

const Auth = {
  async logout() {
    try { await fetch("/api/auth/logout", { method: "POST", headers: CSRF_HEADERS }); } catch {}
    location.href = "/login";
  },
  // The session ended (expired, password changed, deactivated): back to the sign-in page.
  expired() { location.href = "/login"; },
};

// Escape anything that came from the server before putting it in innerHTML.
const esc = s => String(s ?? "").replace(/[&<>"']/g, c =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// fetch() with the security header (for uploads / downloads that api() does not fit). Throws on a 401 after sending
// the user to the sign-in page.
async function authFetch(path, options = {}) {
  const res = await fetch(path, { ...options, headers: { ...CSRF_HEADERS, ...(options.headers || {}) } });
  if (res.status === 401) { Auth.expired(); throw new Error("Session expired"); }
  return res;
}

async function api(path, { method = "GET", body } = {}) {
  const res = await fetch(path, {
    method,
    headers: { "Content-Type": "application/json", ...CSRF_HEADERS },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && !path.startsWith("/api/auth/login")) { Auth.expired(); throw new Error("Session expired"); }
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}
