(function () {
  const form = document.getElementById("login-form");
  const errorBox = document.getElementById("error");
  const submitBtn = document.getElementById("submit-btn");

  ui.themeToggle(document.getElementById("theme-toggle"));

  // Password visibility
  const pwInput = document.getElementById("password");
  const pwToggle = document.getElementById("pw-toggle");
  const eyeOpen = document.getElementById("eye-open");
  const eyeClosed = document.getElementById("eye-closed");
  pwToggle.addEventListener("click", () => {
    const show = pwInput.type === "password";
    pwInput.type = show ? "text" : "password";
    eyeOpen.style.display = show ? "none" : "";
    eyeClosed.style.display = show ? "" : "none";
    pwToggle.setAttribute("aria-label", show ? "Hide password" : "Show password");
  });

  const home = role => (role === "admin" ? "/admin" : "/dashboard");

  // Bfcache restores (e.g. navigating back to /login after logout) can resurrect
  // the DOM mid-submit with the button stuck on the spinner. Reset on every show.
  window.addEventListener("pageshow", () => {
    submitBtn.disabled = false;
    submitBtn.classList.remove("loading");
    errorBox.style.display = "none";
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    errorBox.style.display = "none";
    submitBtn.disabled = true;
    submitBtn.classList.add("loading");

    const username = document.getElementById("username").value.trim();
    const password = document.getElementById("password").value;

    try {
      // The server sets the session cookie (HttpOnly) and refuses an account with no client assigned.
      const data = await api("/api/auth/login", { method: "POST", body: { username, password } });
      window.location.href = home(data.role);
    } catch (err) {
      errorBox.textContent = err.message;
      errorBox.style.display = "block";
      submitBtn.disabled = false;
      submitBtn.classList.remove("loading");
    }
  });

  // Already signed in? The server sends a signed-in visitor of /login to their home page itself.
})();
