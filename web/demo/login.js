/**
 * Demo login — JSON JWT → sessionStorage (PLAN 12.4).
 */

const TOKEN_KEY = typeof DEMO_TOKEN_KEY !== "undefined" ? DEMO_TOKEN_KEY : "demo_access_token";

function redirectAfterLogin() {
  const params = new URLSearchParams(window.location.search);
  const next = params.get("next") || "/demo";
  if (next.startsWith("/demo")) {
    window.location.href = next;
    return;
  }
  window.location.href = "/demo";
}

function showLoginError(message) {
  let flash = document.querySelector(".flash");
  if (!flash) {
    flash = document.createElement("div");
    flash.className = "flash flash-error";
    flash.setAttribute("role", "alert");
    const form = document.getElementById("form-login");
    form.parentNode.insertBefore(flash, form);
  }
  flash.textContent = message;
}

document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("form-login");
  const button = document.getElementById("btn-login");
  if (!form || !button) return;

  if (typeof demoGetToken === "function" ? demoGetToken() : sessionStorage.getItem(TOKEN_KEY)) {
    redirectAfterLogin();
    return;
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const username = String(form.username.value || "").trim();
    const password = String(form.password.value || "");

    button.disabled = true;
    const originalLabel = button.textContent;
    button.textContent = "Đang đăng nhập…";

    try {
      const response = await fetch("/demo/login", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify({ username, password }),
      });

      if (!response.ok) {
        let detail = "Sai username hoặc password";
        try {
          const body = await response.json();
          if (body.detail) detail = String(body.detail);
        } catch (_err) {
          /* ignore */
        }
        showLoginError(detail);
        return;
      }

      const payload = await response.json();
      if (!payload.access_token) {
        showLoginError("Phản hồi login thiếu access_token");
        return;
      }

      sessionStorage.setItem(
        typeof DEMO_TOKEN_KEY !== "undefined" ? DEMO_TOKEN_KEY : TOKEN_KEY,
        payload.access_token,
      );
      redirectAfterLogin();
    } catch (err) {
      showLoginError("Lỗi kết nối: " + String(err));
    } finally {
      button.disabled = false;
      button.textContent = originalLabel;
    }
  });
});
