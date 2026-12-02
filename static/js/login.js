(function () {
  "use strict";

  const form = document.getElementById("login-form");
  const alertBox = document.getElementById("login-alert");
  const submitBtn = document.getElementById("login-submit");
  const passwordInput = document.getElementById("password");
  const togglePwdBtn = document.getElementById("toggle-password");
  const eyeOpen = document.getElementById("eye-open-icon");
  const eyeClosed = document.getElementById("eye-closed-icon");

  if (togglePwdBtn && passwordInput) {
    togglePwdBtn.addEventListener("click", () => {
      const reveal = passwordInput.type === "password";
      passwordInput.type = reveal ? "text" : "password";
      togglePwdBtn.setAttribute("aria-pressed", String(reveal));
      togglePwdBtn.setAttribute("aria-label", reveal ? "Hide password" : "Show password");
      if (eyeOpen && eyeClosed) {
        eyeOpen.classList.toggle("hidden", reveal);
        eyeClosed.classList.toggle("hidden", !reveal);
      }
    });
  }

  function showAlert(message) {
    alertBox.textContent = message;
    alertBox.classList.remove("hidden");
  }

  function hideAlert() {
    alertBox.textContent = "";
    alertBox.classList.add("hidden");
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    JECRC.clearFieldErrors(form);
    hideAlert();

    const username = document.getElementById("username").value.trim();
    const password = document.getElementById("password").value;

    const fieldErrors = {};
    if (!username) fieldErrors.username = "Username is required.";
    if (!password) fieldErrors.password = "Password is required.";
    if (Object.keys(fieldErrors).length > 0) {
      JECRC.applyFieldErrors(fieldErrors, form);
      return;
    }

    submitBtn.disabled = true;
    submitBtn.textContent = "Signing in...";
    try {
      const data = await JECRC.request("/api/v1/auth/login", {
        method: "POST",
        body: { username, password },
      });
      window.location.href = data.redirect_url || "/";
    } catch (err) {
      showAlert(err.message || "Unable to sign in.");
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "Sign In";
    }
  });
})();
