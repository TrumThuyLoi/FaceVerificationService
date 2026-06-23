/**
 * Demo signup — unified account + face enroll (PLAN 12.4b).
 */

const TOKEN_KEY =
  typeof DEMO_TOKEN_KEY !== "undefined" ? DEMO_TOKEN_KEY : "demo_access_token";

function showSignupError(message) {
  let flash = document.querySelector(".flash");
  if (!flash) {
    flash = document.createElement("div");
    flash.className = "flash flash-error";
    flash.setAttribute("role", "alert");
    const form = document.getElementById("form-signup");
    form.parentNode.insertBefore(flash, form);
  }
  flash.textContent = message;
}

document.addEventListener("DOMContentLoaded", () => {
  demoRedirectIfAuthenticated("/demo");

  const form = document.getElementById("form-signup");
  const button = document.getElementById("btn-signup");
  if (!form || !button) return;

  if (typeof demoInitCameraPickers === "function") {
    demoInitCameraPickers();
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();

    const formData = new FormData(form);
    button.disabled = true;
    const originalLabel = button.textContent;
    button.textContent = "Đang đăng ký…";

    try {
      const response = await fetch("/demo/api/signup", {
        method: "POST",
        body: formData,
        headers: { Accept: "application/json" },
      });

      if (response.status === 409) {
        let detail = "Username đã tồn tại";
        try {
          const body = await response.json();
          if (body.detail) detail = String(body.detail);
        } catch (_err) {
          /* ignore */
        }
        showSignupError(detail);
        return;
      }

      if (response.status === 400) {
        let detail = "Dữ liệu không hợp lệ";
        try {
          const body = await response.json();
          if (body.detail) detail = String(body.detail);
        } catch (_err) {
          /* ignore */
        }
        showSignupError(detail);
        return;
      }

      const payload = await response.json();

      if (payload.access_token) {
        sessionStorage.setItem(TOKEN_KEY, payload.access_token);
        window.location.href = "/demo";
        return;
      }

      if (payload.success === false && payload.error) {
        const code = payload.error.code || "SIGNUP_FAILED";
        const message = payload.error.message || "Đăng ký thất bại";
        showSignupError(code + ": " + message);
        return;
      }

      showSignupError("Phản hồi signup không hợp lệ");
    } catch (err) {
      showSignupError("Lỗi kết nối: " + String(err));
    } finally {
      button.disabled = false;
      button.textContent = originalLabel;
    }
  });
});
