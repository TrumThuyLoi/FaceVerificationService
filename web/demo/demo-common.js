/**
 * Shared demo UI auth helpers (PLAN 12.4).
 */

const DEMO_TOKEN_KEY = "demo_access_token";

function demoGetToken() {
  return sessionStorage.getItem(DEMO_TOKEN_KEY);
}

function demoClearToken() {
  sessionStorage.removeItem(DEMO_TOKEN_KEY);
}

function demoEscapeHtml(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function demoRedirectToLogin() {
  const next = window.location.pathname + window.location.search;
  window.location.href =
    "/demo/login?next=" + encodeURIComponent(next || "/demo");
}

function demoRedirectIfAuthenticated(homePath) {
  if (demoGetToken()) {
    window.location.href = homePath || "/demo";
  }
}

function demoRenderBrandSession(container, session) {
  if (!container || !session) return;

  container.innerHTML =
    '<div class="brand-session">' +
    '<div class="sidebar-user-meta">' +
    '<span class="sidebar-username">' +
    demoEscapeHtml(session.username) +
    "</span>" +
    '<div class="sidebar-role-line">' +
    '<span class="sidebar-role">' +
    demoEscapeHtml(session.role) +
    "</span>" +
    "</div>" +
    "</div>" +
    '<button type="button" class="btn btn-secondary btn-sm btn-block btn-logout" id="btn-logout" title="Đăng xuất">Đăng xuất</button>' +
    "</div>";

  const logoutBtn = document.getElementById("btn-logout");
  if (logoutBtn) {
    logoutBtn.addEventListener("click", () => {
      demoClearToken();
      demoRedirectToLogin();
    });
  }
}
