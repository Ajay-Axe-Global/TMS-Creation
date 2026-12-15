/* Start-up: the first load of the page. Loaded last.

Part of the customer page: views/client_page/index.html loads views/client_page/js/ files in order (state.js
   first, main.js last). They are plain scripts sharing one top-level scope, so a name declared in one file is used by
   the others. */
(async function init() {
  try {
    const info = await api("/api/auth/me");
    $("user-name").textContent = info.name;
        $("user-avatar").textContent = (info.name || "?").trim().charAt(0).toUpperCase();
    $("back-link").href = info.role === "admin" ? "/admin" : "/dashboard";
    const data = await load();                 // the current month only
    $("client-title").textContent = data.client.name;
    document.title = `TMS Platform — ${data.client.name}`;
  } catch (e) {
    showError(e.message === "Forbidden — you do not have access to this client"
      ? "You do not have access to this client. Ask an administrator."
      : e.message);
  }
})();
