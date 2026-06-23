/**
 * Demo dashboard — profile, verify history, admin drivers (PLAN 12.6).
 */

function dashEscapeHtml(value) {
  if (typeof demoEscapeHtml === "function") {
    return demoEscapeHtml(value);
  }
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function dashFormatDateTime(iso) {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return String(iso);
  return date.toLocaleString("vi-VN");
}

function dashFormatScore(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return "—";
  return num.toFixed(4);
}

async function dashAuthFetch(path, options) {
  const token =
    typeof getToken === "function"
      ? getToken()
      : sessionStorage.getItem("demo_access_token");
  if (!token) return null;

  const init = Object.assign(
    {
      headers: { Authorization: "Bearer " + token },
    },
    options || {},
  );
  if (init.headers && !init.headers.Authorization) {
    init.headers.Authorization = "Bearer " + token;
  }

  const response = await fetch(path, init);

  if (response.status === 401) {
    if (typeof clearToken === "function") clearToken();
    if (typeof redirectToLogin === "function") redirectToLogin();
    return null;
  }

  return response;
}

const dashImageBlobCache = new Map();

async function dashFetchImageBlobUrl(path) {
  if (!path) return null;
  if (dashImageBlobCache.has(path)) {
    return dashImageBlobCache.get(path);
  }

  const response = await dashAuthFetch(path);
  if (!response || !response.ok) return null;

  const blob = await response.blob();
  if (!blob || blob.size === 0) return null;

  const url = URL.createObjectURL(blob);
  dashImageBlobCache.set(path, url);
  return url;
}

async function dashHydrateAuthImages(root) {
  const scope = root || document;
  const imgs = scope.querySelectorAll("img[data-auth-src]");
  await Promise.all(
    Array.from(imgs).map(async function (img) {
      const path = img.getAttribute("data-auth-src");
      if (!path) return;
      img.classList.add("dash-auth-pending");
      const url = await dashFetchImageBlobUrl(path);
      if (url) {
        img.src = url;
        img.classList.remove("dash-auth-pending");
        img.classList.add("dash-auth-loaded");
      }
      img.removeAttribute("data-auth-src");
    }),
  );
}

function dashResultBadge(finalResult, errorCode) {
  if (finalResult === "verified") {
    return '<span class="badge badge-success">verified</span>';
  }
  if (errorCode) {
    return (
      '<span class="badge badge-error">' + dashEscapeHtml(errorCode) + "</span>"
    );
  }
  if (finalResult) {
    return (
      '<span class="badge badge-neutral">' +
      dashEscapeHtml(finalResult) +
      "</span>"
    );
  }
  return '<span class="badge badge-neutral">—</span>';
}

function dashThumbCell(imagePath, altText) {
  if (!imagePath) {
    return '<td class="thumb-cell"><span class="thumb-empty">—</span></td>';
  }
  return (
    '<td class="thumb-cell"><img data-auth-src="' +
    dashEscapeHtml(imagePath) +
    '" alt="' +
    dashEscapeHtml(altText) +
    '" class="dash-auth-pending" loading="lazy"></td>'
  );
}

function dashAvatarHtml(imagePath, altText) {
  if (!imagePath) {
    return '<div class="profile-avatar profile-avatar-empty">👤</div>';
  }
  return (
    '<img class="profile-avatar dash-auth-pending" data-auth-src="' +
    dashEscapeHtml(imagePath) +
    '" alt="' +
    dashEscapeHtml(altText) +
    '" loading="lazy">'
  );
}

function dashRenderVerifyHistoryTable(items) {
  if (!items || items.length === 0) {
    return '<p class="dashboard-empty">Chưa có lịch sử xác thực.</p>';
  }

  const rows = items
    .map(function (item) {
      return (
        "<tr>" +
        "<td>" +
        dashEscapeHtml(dashFormatDateTime(item.created_at)) +
        "</td>" +
        "<td>" +
        dashResultBadge(item.final_result, item.error_code) +
        "</td>" +
        "<td>" +
        dashEscapeHtml(dashFormatScore(item.live_score)) +
        "</td>" +
        "<td>" +
        dashEscapeHtml(dashFormatScore(item.similarity_score)) +
        "</td>" +
        dashThumbCell(item.input_image_url, "Ảnh verify") +
        "</tr>"
      );
    })
    .join("");

  return (
    '<div class="table-wrap"><table class="data-table">' +
    "<thead><tr>" +
    "<th>Thời gian</th><th>Kết quả</th><th>Live</th><th>Similarity</th><th>Ảnh</th>" +
    "</tr></thead><tbody>" +
    rows +
    "</tbody></table></div>"
  );
}

function dashRenderUserProfile(session) {
  const enrolled = session.enrolled === true;
  const avatarHtml = dashAvatarHtml(
    session.reference_image_url,
    "Ảnh tham chiếu",
  );

  const statusBadge = enrolled
    ? '<span class="badge badge-success">Đã enroll</span>'
    : '<span class="badge badge-neutral">Chưa enroll</span>';

  return (
    '<div class="profile-grid">' +
    avatarHtml +
    '<div class="profile-meta">' +
    "<p><strong>Username:</strong> " +
    dashEscapeHtml(session.username) +
    "</p>" +
    "<p><strong>Họ tên:</strong> " +
    dashEscapeHtml(session.full_name || "—") +
    "</p>" +
    "<p><strong>Role:</strong> " +
    dashEscapeHtml(session.role) +
    " " +
    statusBadge +
    "</p>" +
    "</div></div>"
  );
}

function dashShowAdminList() {
  const list = document.getElementById("admin-drivers-list");
  const detail = document.getElementById("admin-driver-detail");
  if (list) list.classList.remove("hidden");
  if (detail) detail.classList.add("hidden");
  dashCurrentDriverId = null;
}

let dashCurrentDriverId = null;

function dashRenderAdminUsersTable(items) {
  if (!items || items.length === 0) {
    return '<p class="dashboard-empty">Chưa có tài khoản demo.</p>';
  }

  const rows = items
    .map(function (user) {
      const enrolledBadge = user.enrolled
        ? '<span class="badge badge-success">có driver</span>'
        : '<span class="badge badge-neutral">chưa enroll</span>';
      const deleteBtn = user.deletable
        ? '<button type="button" class="btn btn-danger btn-sm btn-delete-user" data-username="' +
          dashEscapeHtml(user.username) +
          '">Xóa</button>'
        : '<span class="muted-text">—</span>';

      return (
        "<tr>" +
        "<td><strong>" +
        dashEscapeHtml(user.username) +
        "</strong></td>" +
        "<td>" +
        dashEscapeHtml(user.role) +
        "</td>" +
        "<td>" +
        dashEscapeHtml(dashFormatDateTime(user.created_at)) +
        "</td>" +
        "<td>" +
        enrolledBadge +
        "</td>" +
        '<td class="actions-cell">' +
        deleteBtn +
        "</td>" +
        "</tr>"
      );
    })
    .join("");

  return (
    '<div class="table-wrap"><table class="data-table">' +
    "<thead><tr>" +
    "<th>Username</th><th>Role</th><th>Tạo lúc</th><th>Enroll</th><th></th>" +
    "</tr></thead><tbody>" +
    rows +
    "</tbody></table></div>"
  );
}

function dashBindAdminUserDeleteButtons() {
  document.querySelectorAll(".btn-delete-user").forEach(function (button) {
    button.addEventListener("click", function (event) {
      event.preventDefault();
      const username = button.getAttribute("data-username");
      if (username) dashAdminDeleteUser(username);
    });
  });
}

function dashRenderAdminDriversTable(items) {
  if (!items || items.length === 0) {
    return '<p class="dashboard-empty">Chưa có tài xế nào.</p>';
  }

  const rows = items
    .map(function (driver) {
      const thumb = driver.reference_image_url
        ? '<img data-auth-src="' +
          dashEscapeHtml(driver.reference_image_url) +
          '" alt="" class="dash-auth-pending" loading="lazy">'
        : '<span class="thumb-empty">—</span>';

      return (
        '<tr class="driver-row" data-driver-id="' +
        dashEscapeHtml(driver.driver_id) +
        '" tabindex="0" role="button">' +
        '<td class="thumb-cell">' +
        thumb +
        "</td>" +
        "<td><strong>" +
        dashEscapeHtml(driver.driver_id) +
        "</strong></td>" +
        "<td>" +
        dashEscapeHtml(driver.full_name) +
        "</td>" +
        "<td>" +
        dashEscapeHtml(dashFormatDateTime(driver.created_at)) +
        "</td>" +
        '<td class="actions-cell">' +
        '<button type="button" class="btn btn-danger btn-sm btn-delete-driver" data-driver-id="' +
        dashEscapeHtml(driver.driver_id) +
        '">Xóa</button>' +
        "</td>" +
        '<td><span class="linkish">Chi tiết →</span></td>' +
        "</tr>"
      );
    })
    .join("");

  return (
    '<div class="table-wrap"><table class="data-table data-table-clickable">' +
    "<thead><tr>" +
    "<th>Ảnh</th><th>Mã tài xế</th><th>Họ tên</th><th>Đăng ký</th><th></th><th></th>" +
    "</tr></thead><tbody>" +
    rows +
    "</tbody></table></div>"
  );
}

function dashRenderAdminDriverDetail(detail) {
  const avatarHtml = dashAvatarHtml(
    detail.reference_image_url,
    "Ảnh tham chiếu",
  );

  return (
    '<div class="profile-grid">' +
    avatarHtml +
    '<div class="profile-meta">' +
    "<p><strong>Mã tài xế:</strong> " +
    dashEscapeHtml(detail.driver_id) +
    "</p>" +
    "<p><strong>Họ tên:</strong> " +
    dashEscapeHtml(detail.full_name) +
    "</p>" +
    "<p><strong>Đăng ký:</strong> " +
    dashEscapeHtml(dashFormatDateTime(detail.created_at)) +
    "</p>" +
    "</div></div>"
  );
}

function dashBindAdminDriverRows(onSelect) {
  document.querySelectorAll(".driver-row").forEach(function (row) {
    function activate() {
      const driverId = row.getAttribute("data-driver-id");
      if (driverId) onSelect(driverId);
    }
    row.addEventListener("click", function (event) {
      if (event.target.closest(".btn-delete-driver")) return;
      activate();
    });
    row.addEventListener("keydown", function (event) {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        activate();
      }
    });
  });

  document.querySelectorAll(".btn-delete-driver").forEach(function (button) {
    button.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      const driverId = button.getAttribute("data-driver-id");
      if (driverId) dashAdminDeleteDriver(driverId);
    });
  });
}

async function dashLoadUserVerifyHistory() {
  const container = document.getElementById("user-verify-history");
  if (!container) return;

  container.innerHTML = '<p class="dashboard-loading">Đang tải…</p>';
  const response = await dashAuthFetch("/demo/api/me/verify-history?limit=50");
  if (!response) return;

  if (!response.ok) {
    container.innerHTML =
      '<p class="dashboard-error">Không tải được lịch sử (HTTP ' +
      response.status +
      ").</p>";
    return;
  }

  const payload = await response.json();
  container.innerHTML = dashRenderVerifyHistoryTable(payload.items || []);
  await dashHydrateAuthImages(container);
}

async function dashLoadUserDashboard(session) {
  const profileEl = document.getElementById("user-profile");
  if (profileEl && session) {
    profileEl.innerHTML = dashRenderUserProfile(session);
    await dashHydrateAuthImages(profileEl);
  }
  await dashLoadUserVerifyHistory();
}

async function dashLoadAdminUsers() {
  const listEl = document.getElementById("admin-users-list");
  if (!listEl) return;

  listEl.innerHTML = '<p class="dashboard-loading">Đang tải…</p>';
  const response = await dashAuthFetch("/demo/api/admin/users");
  if (!response) return;

  if (!response.ok) {
    listEl.innerHTML =
      '<p class="dashboard-error">Không tải được tài khoản (HTTP ' +
      response.status +
      ").</p>";
    return;
  }

  const payload = await response.json();
  listEl.innerHTML = dashRenderAdminUsersTable(payload.items || []);
  dashBindAdminUserDeleteButtons();
}

async function dashAdminDeleteUser(username) {
  if (
    !window.confirm(
      "Xóa tài khoản \"" +
        username +
        "\" và driver enroll liên kết (nếu có)?",
    )
  ) {
    return;
  }

  const response = await dashAuthFetch(
    "/demo/api/admin/users/" + encodeURIComponent(username),
    { method: "DELETE" },
  );
  if (!response) return;

  if (!response.ok) {
    let message = "HTTP " + response.status;
    try {
      const body = await response.json();
      if (body.detail) message = String(body.detail);
    } catch (_err) {
      /* ignore */
    }
    window.alert("Không xóa được user: " + message);
    return;
  }

  await dashLoadAdminUsers();
  await dashLoadAdminDrivers();
}

async function dashAdminDeleteDriver(driverId) {
  if (
    !window.confirm(
      "Xóa tài xế \"" +
        driverId +
        "\", tài khoản demo liên kết (username = mã tài xế) và toàn bộ lịch sử audit?",
    )
  ) {
    return;
  }

  const response = await dashAuthFetch(
    "/demo/api/admin/drivers/" + encodeURIComponent(driverId),
    { method: "DELETE" },
  );
  if (!response) return;

  if (!response.ok) {
    let message = "HTTP " + response.status;
    try {
      const body = await response.json();
      if (body.detail) message = String(body.detail);
    } catch (_err) {
      /* ignore */
    }
    window.alert("Không xóa được driver: " + message);
    return;
  }

  dashShowAdminList();
  await dashLoadAdminDrivers();
  await dashLoadAdminUsers();
}

async function dashLoadAdminDrivers() {
  const listEl = document.getElementById("admin-drivers-list");
  if (!listEl) return;

  dashShowAdminList();
  listEl.innerHTML = '<p class="dashboard-loading">Đang tải…</p>';

  const response = await dashAuthFetch("/demo/api/admin/drivers");
  if (!response) return;

  if (!response.ok) {
    listEl.innerHTML =
      '<p class="dashboard-error">Không tải được danh sách (HTTP ' +
      response.status +
      ").</p>";
    return;
  }

  const payload = await response.json();
  listEl.innerHTML = dashRenderAdminDriversTable(payload.items || []);
  dashBindAdminDriverRows(dashLoadAdminDriverDetail);
  await dashHydrateAuthImages(listEl);
}

async function dashLoadAdminDriverDetail(driverId) {
  const listEl = document.getElementById("admin-drivers-list");
  const detailPanel = document.getElementById("admin-driver-detail");
  const detailBody = document.getElementById("admin-driver-detail-body");
  const historyEl = document.getElementById("admin-driver-history");
  if (!detailPanel || !detailBody || !historyEl) return;

  if (listEl) listEl.classList.add("hidden");
  detailPanel.classList.remove("hidden");
  detailBody.innerHTML = '<p class="dashboard-loading">Đang tải…</p>';
  historyEl.innerHTML = '<p class="dashboard-loading">Đang tải…</p>';

  const response = await dashAuthFetch(
    "/demo/api/admin/drivers/" + encodeURIComponent(driverId) + "?limit=50",
  );
  if (!response) return;

  if (response.status === 404) {
    detailBody.innerHTML =
      '<p class="dashboard-error">Không tìm thấy tài xế.</p>';
    historyEl.innerHTML = "";
    return;
  }

  if (!response.ok) {
    detailBody.innerHTML =
      '<p class="dashboard-error">Lỗi tải chi tiết (HTTP ' +
      response.status +
      ").</p>";
    historyEl.innerHTML = "";
    return;
  }

  const detail = await response.json();
  dashCurrentDriverId = driverId;
  detailBody.innerHTML = dashRenderAdminDriverDetail(detail);
  historyEl.innerHTML = dashRenderVerifyHistoryTable(
    detail.verify_history || [],
  );
  await dashHydrateAuthImages(detailPanel);
}

async function initDashboard(session) {
  const isAdmin = session && session.role === "admin";

  await dashLoadUserDashboard(session);

  if (isAdmin) {
    await dashLoadAdminUsers();
    await dashLoadAdminDrivers();
  }

  const refreshUser = document.getElementById("btn-refresh-user-dashboard");
  if (refreshUser) {
    refreshUser.addEventListener("click", async function () {
      let profile = session;
      if (typeof fetchSession === "function") {
        const latest = await fetchSession();
          if (latest) {
          profile = latest;
          const profileEl = document.getElementById("user-profile");
          if (profileEl) {
            profileEl.innerHTML = dashRenderUserProfile(latest);
            await dashHydrateAuthImages(profileEl);
          }
        }
      }
      await dashLoadUserVerifyHistory();
    });
  }

  const refreshAdmin = document.getElementById("btn-refresh-admin-dashboard");
  if (refreshAdmin) {
    refreshAdmin.addEventListener("click", function () {
      dashLoadAdminUsers();
      dashLoadAdminDrivers();
    });
  }

  const deleteDriverBtn = document.getElementById("btn-admin-delete-driver");
  if (deleteDriverBtn) {
    deleteDriverBtn.addEventListener("click", function () {
      if (dashCurrentDriverId) dashAdminDeleteDriver(dashCurrentDriverId);
    });
  }

  const backBtn = document.getElementById("btn-admin-detail-back");
  if (backBtn) {
    backBtn.addEventListener("click", function () {
      dashShowAdminList();
    });
  }
}

async function refreshDashboardAfterVerify() {
  if (typeof fetchSession === "function") {
    const session = await fetchSession();
    if (session) {
      const profileEl = document.getElementById("user-profile");
      if (profileEl) {
        profileEl.innerHTML = dashRenderUserProfile(session);
        await dashHydrateAuthImages(profileEl);
      }
    }
  }
  await dashLoadUserVerifyHistory();
}
