/**
 * Face demo UI — JWT Bearer + role-based forms (PLAN 12.4).
 */

const TOKEN_KEY = "demo_access_token";
const ROLE_ADMIN = "admin";

const UPSTREAM_BY_BFF = {
  "/demo/api/register": "/drivers/register",
  "/demo/api/verify": "/verify",
};

let currentSession = null;
let demoPipelineConfig = {
  anti_spoof_threshold: 0.3,
  face_match_threshold: 0.25,
  live_score_min: 0,
  live_score_max: 1,
  similarity_score_min: -1,
  similarity_score_max: 1,
};

function getToken() {
  return typeof demoGetToken === "function" ? demoGetToken() : sessionStorage.getItem(TOKEN_KEY);
}

function clearToken() {
  if (typeof demoClearToken === "function") {
    demoClearToken();
    return;
  }
  sessionStorage.removeItem(TOKEN_KEY);
}

function redirectToLogin() {
  if (typeof demoRedirectToLogin === "function") {
    demoRedirectToLogin();
    return;
  }
  window.location.href = "/demo/login?next=" + encodeURIComponent("/demo");
}

function requireAuth() {
  if (!getToken()) {
    redirectToLogin();
    return false;
  }
  return true;
}

async function fetchSession() {
  const token = getToken();
  if (!token) return null;

  const response = await fetch("/demo/api/me", {
    headers: { Authorization: "Bearer " + token },
  });

  if (response.status === 401) {
    clearToken();
    redirectToLogin();
    return null;
  }

  if (!response.ok) {
    throw new Error("GET /demo/api/me failed: HTTP " + response.status);
  }

  return response.json();
}

function applyRoleUI(session) {
  const isAdmin = session.role === ROLE_ADMIN;
  const adminFields = document.querySelectorAll(".field-admin-only");
  const regDriverInput = document.getElementById("reg-driver-id");
  const verDriverInput = document.getElementById("ver-driver-id");
  const brandActions = document.getElementById("brand-actions");
  const registerTab = document.querySelector('.tabs-inner .tab[data-tab="register"]');
  const verifyTab = document.querySelector('.tabs-inner .tab[data-tab="verify"]');
  const panelRegister = document.getElementById("panel-register");
  const panelVerify = document.getElementById("panel-verify");
  const adminPageTab = document.querySelector('.page-tab[data-page="admin"]');

  adminFields.forEach((el) => {
    el.classList.toggle("hidden", !isAdmin);
  });

  if (adminPageTab) {
    adminPageTab.classList.toggle("hidden", !isAdmin);
  }

  if (regDriverInput) regDriverInput.required = isAdmin;
  if (verDriverInput) verDriverInput.required = isAdmin;

  if (!isAdmin && registerTab && verifyTab && panelRegister && panelVerify) {
    registerTab.classList.add("hidden");
    registerTab.classList.remove("active");
    panelRegister.classList.remove("active");
    verifyTab.classList.add("active");
    panelVerify.classList.add("active");
  } else if (registerTab) {
    registerTab.classList.remove("hidden");
  }

  if (typeof demoRenderBrandSession === "function") {
    demoRenderBrandSession(brandActions, session);
  }
}

function buildSubmitFormData(form) {
  const raw = new FormData(form);
  const isAdmin = currentSession && currentSession.role === ROLE_ADMIN;
  const formData = new FormData();

  for (const [key, value] of raw.entries()) {
    if (!isAdmin && key === "driver_id") continue;
    formData.append(key, value);
  }

  return formData;
}

function initTabs() {
  const tablists = document.querySelectorAll(".tabs-inner");
  const panels = {
    register: document.getElementById("panel-register"),
    verify: document.getElementById("panel-verify"),
  };

  tablists.forEach((tablist) => {
    const tabs = tablist.querySelectorAll(".tab");
    tabs.forEach((tab) => {
      tab.addEventListener("click", () => {
        if (typeof demoCameraStopAll === "function") {
          demoCameraStopAll();
        }
        tabs.forEach((t) => t.classList.remove("active"));
        tab.classList.add("active");
        Object.values(panels).forEach((p) => p.classList.remove("active"));
        const key = tab.dataset.tab;
        if (panels[key]) panels[key].classList.add("active");
      });
    });
  });
}

function initPageTabs() {
  const panels = {
    demo: document.getElementById("page-demo"),
    history: document.getElementById("page-history"),
    admin: document.getElementById("page-admin"),
  };

  function activatePage(pageKey) {
    if (typeof demoCameraStopAll === "function") {
      demoCameraStopAll();
    }
    document.querySelectorAll(".page-tab").forEach((tab) => {
      const isActive = tab.dataset.page === pageKey && !tab.classList.contains("hidden");
      tab.classList.toggle("active", isActive);
      tab.setAttribute("aria-selected", isActive ? "true" : "false");
    });
    Object.entries(panels).forEach(([key, panel]) => {
      if (panel) panel.classList.toggle("active", key === pageKey);
    });
    if (
      pageKey === "admin" &&
      typeof dashLoadAdminUsers === "function" &&
      currentSession &&
      currentSession.role === ROLE_ADMIN
    ) {
      dashLoadAdminUsers();
      dashLoadAdminDrivers();
    }
  }

  document.querySelectorAll(".page-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      if (tab.classList.contains("hidden")) return;
      const pageKey = tab.dataset.page;
      if (!pageKey || !panels[pageKey]) return;
      activatePage(pageKey);
    });
  });

  activatePage("demo");
}

function bindPreview(inputId, previewId) {
  const input = document.getElementById(inputId);
  const preview = document.getElementById(previewId);
  if (!input || !preview) return;

  input.addEventListener("change", () => {
    const file = input.files && input.files[0];
    preview.innerHTML = "";
    if (!file) {
      preview.innerHTML =
        '<span class="preview-empty">Chọn ảnh để xem trước</span>';
      return;
    }
    const img = document.createElement("img");
    img.alt = "Preview";
    img.src = URL.createObjectURL(file);
    preview.appendChild(img);
  });
}

function setLoading(button, loading) {
  if (loading) {
    button.disabled = true;
    button.dataset.label = button.textContent;
    button.innerHTML = '<span class="spinner"></span> Đang xử lý…';
  } else {
    button.disabled = false;
    button.textContent = button.dataset.label || button.textContent;
  }
}

function describeFormData(formData) {
  const input = {};
  for (const [key, value] of formData.entries()) {
    if (value instanceof File) {
      input[key] = {
        filename: value.name,
        content_type: value.type || "application/octet-stream",
        size_bytes: value.size,
      };
    } else {
      input[key] = value;
    }
  }
  return input;
}

function shellEscape(value) {
  return String(value).replace(/'/g, "'\\''");
}

function buildCurlExample(origin, upstreamPath, input) {
  const lines = [
    `curl -sS -X POST '${origin}${upstreamPath}' \\`,
    "  -H 'X-API-Key: YOUR_API_KEY' \\",
  ];

  Object.entries(input).forEach(([key, value]) => {
    if (value && typeof value === "object" && "filename" in value) {
      const type = value.content_type || "image/jpeg";
      lines.push(
        `  -F '${key}=@/path/to/${shellEscape(value.filename)};type=${shellEscape(type)}' \\`,
      );
      return;
    }
    lines.push(`  -F '${key}=${shellEscape(value)}' \\`);
  });

  lines[lines.length - 1] = lines[lines.length - 1].replace(/ \\$/, "");
  return lines.join("\n");
}

function buildAgentLog({
  action,
  bffEndpoint,
  upstreamPath,
  formData,
  httpStatus,
  responseHeaders,
  payload,
  durationMs,
}) {
  const origin = window.location.origin;
  const input = describeFormData(formData);
  const upstream = upstreamPath || UPSTREAM_BY_BFF[bffEndpoint] || "(unknown)";
  const requestId = payload && payload.request_id ? payload.request_id : null;

  const sections = [
    "# Face Verification Demo — Agent Log",
    `generated_at: ${new Date().toISOString()}`,
    `action: ${action}`,
    `duration_ms: ${durationMs}`,
    "",
    "## 1. Browser → BFF (input gửi từ trang /demo)",
    `POST ${origin}${bffEndpoint}`,
    "Content-Type: multipart/form-data",
    "Authorization: Bearer <sessionStorage demo_access_token>",
    "Note: browser không gửi X-API-Key",
    "",
    "input:",
    JSON.stringify(input, null, 2),
    "",
    "## 2. BFF → Face API (server forward nội bộ)",
    `POST ${origin}${upstream}`,
    "Headers:",
    "  X-API-Key: <server-side — lấy từ env API_KEY, không lộ ra browser>",
    "",
    "input (cùng multipart fields):",
    JSON.stringify(input, null, 2),
    "",
    "## 3. Face API → Browser (output)",
    `HTTP ${httpStatus}`,
  ];

  if (requestId) {
    sections.push(`request_id: ${requestId}`);
  }

  const interestingHeaders = [
    "x-bff-upstream-path",
    "x-bff-upstream-method",
    "x-request-id",
    "content-type",
  ];
  const headerLog = {};
  interestingHeaders.forEach((name) => {
    const value = responseHeaders[name];
    if (value) headerLog[name] = value;
  });
  if (Object.keys(headerLog).length > 0) {
    sections.push("", "response_headers:", JSON.stringify(headerLog, null, 2));
  }

  sections.push("", "response_body:", JSON.stringify(payload, null, 2));

  if (payload && payload.data && payload.data.processing_time_ms != null) {
    sections.push(
      "",
      `processing_time_ms (pipeline): ${payload.data.processing_time_ms}`,
    );
  }

  sections.push(
    "",
    "## 4. curl — gọi Face API trực tiếp (thay YOUR_API_KEY và đường dẫn ảnh)",
    buildCurlExample(origin, upstream, input),
  );

  return sections.join("\n");
}

function renderAgentLog(text) {
  const logOut = document.getElementById("agent-log");
  const copyBtn = document.getElementById("btn-copy-agent-log");
  if (!logOut) return;

  logOut.classList.remove("empty");
  logOut.textContent = text;
  if (copyBtn) copyBtn.disabled = false;
}

function initCopyAgentLog() {
  const copyBtn = document.getElementById("btn-copy-agent-log");
  const logOut = document.getElementById("agent-log");
  if (!copyBtn || !logOut) return;

  copyBtn.addEventListener("click", async () => {
    const text = logOut.textContent || "";
    if (!text || logOut.classList.contains("empty")) return;

    const original = copyBtn.textContent;
    try {
      await navigator.clipboard.writeText(text);
      copyBtn.textContent = "Đã copy!";
    } catch (_err) {
      const range = document.createRange();
      range.selectNodeContents(logOut);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      copyBtn.textContent = "Chọn thủ công (Ctrl+C)";
    }

    window.setTimeout(() => {
      copyBtn.textContent = original;
    }, 2000);
  });
}

const SCORE_METRIC_KEYS = new Set(["live_score", "similarity_score"]);

function formatScore(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return String(value);
  return num.toFixed(4);
}

function formatMetricValue(label, value) {
  if (SCORE_METRIC_KEYS.has(label)) {
    return formatScore(value);
  }
  return String(value);
}

function roundScoresForJson(_key, value) {
  if (
    (_key === "live_score" || _key === "similarity_score") &&
    (typeof value === "number" || typeof value === "string")
  ) {
    const num = Number(value);
    if (Number.isFinite(num)) {
      return Number(num.toFixed(4));
    }
  }
  return value;
}

function roundScoresForJson(_key, value) {
  if (
    (_key === "live_score" || _key === "similarity_score") &&
    (typeof value === "number" || typeof value === "string")
  ) {
    const num = Number(value);
    if (Number.isFinite(num)) {
      return Number(num.toFixed(4));
    }
  }
  return value;
}

async function fetchPipelineConfig() {
  try {
    const response = await fetch("/demo/api/config");
    if (response.ok) {
      const cfg = await response.json();
      demoPipelineConfig = { ...demoPipelineConfig, ...cfg };
    }
  } catch (_err) {
    /* keep defaults */
  }
}

function formatThreshold(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return String(value);
  return num.toFixed(2);
}

function renderVerifyThresholdsHeading() {
  const heading = document.getElementById("result-thresholds");
  if (!heading) return;

  const cfg = demoPipelineConfig;
  heading.innerHTML =
    '<p class="result-thresholds-title">Ngưỡng điểm (verify)</p>' +
    '<ul class="result-thresholds-list">' +
    '<li><span class="threshold-label">live_score</span> ∈ [' +
    formatThreshold(cfg.live_score_min) +
    ", " +
    formatThreshold(cfg.live_score_max) +
    '] — ảnh thật khi ≥ <span class="threshold-value">' +
    formatThreshold(cfg.anti_spoof_threshold) +
    "</span> (ANTI_SPOOF_THRESHOLD)</li>" +
    '<li><span class="threshold-label">similarity_score</span> ∈ [' +
    formatThreshold(cfg.similarity_score_min) +
    ", " +
    formatThreshold(cfg.similarity_score_max) +
    '] (cosine) — khớp khuôn mặt khi ≥ <span class="threshold-value">' +
    formatThreshold(cfg.face_match_threshold) +
    "</span> (FACE_MATCH_THRESHOLD)</li>" +
    "</ul>";
}

function renderScoreLegend(action) {
  const legend = document.getElementById("result-score-legend");
  const heading = document.getElementById("result-thresholds");
  if (!legend) return;

  const cfg = demoPipelineConfig;
  if (action === "verify_driver") {
    legend.classList.add("hidden");
    legend.innerHTML = "";
    if (heading) renderVerifyThresholdsHeading();
    return;
  }

  if (action === "register_driver") {
    if (heading) {
      heading.innerHTML =
        '<p class="result-thresholds-title">Ngưỡng điểm (register)</p>' +
        '<ul class="result-thresholds-list">' +
        '<li><span class="threshold-label">live_score</span> ∈ [0, 1] — anti-spoof khi enroll; ảnh thật khi ≥ <span class="threshold-value">' +
        formatThreshold(cfg.anti_spoof_threshold) +
        "</span></li>" +
        "<li>Register không trả <strong>similarity_score</strong></li>" +
        "</ul>";
    }
    legend.classList.add("hidden");
    legend.innerHTML = "";
    return;
  }

  legend.classList.add("hidden");
  legend.innerHTML = "";
}

function pipelineIcon(status) {
  if (status === "pass") return '<span class="pipe-icon pipe-pass" aria-hidden="true">✓</span>';
  if (status === "fail") return '<span class="pipe-icon pipe-fail" aria-hidden="true">✗</span>';
  return '<span class="pipe-icon pipe-skip" aria-hidden="true">–</span>';
}

function resolveStepStatus(stepIndex, failIndex) {
  if (failIndex < 0) return "pass";
  if (stepIndex < failIndex) return "pass";
  if (stepIndex === failIndex) return "fail";
  return "skip";
}

function deriveVerifyPipelineSteps(payload) {
  const errorCode = payload.error && payload.error.code ? payload.error.code : null;
  const data = payload.data || {};
  const failOrder = [
    "INVALID_IMAGE",
    "DRIVER_NOT_FOUND",
    "NO_FACE_DETECTED",
    "SPOOF_DETECTED",
    "EMBEDDING_FAILED",
  ];
  const steps = [
    { key: "valid_image", label: "Ảnh hợp lệ (valid_image)" },
    { key: "driver_found", label: "Tài xế đã enroll" },
    { key: "face_detected", label: "Phát hiện mặt (face_detected)" },
    { key: "live_detected", label: "Ảnh thật / anti-spoof (live_detected)" },
    { key: "face_match", label: "So khớp embedding (face_match)" },
  ];
  const failIndex = errorCode ? failOrder.indexOf(errorCode) : -1;
  if (errorCode && failIndex < 0) {
    return steps.map((s) => ({ ...s, status: "skip" }));
  }

  if (payload.success && data.final_result === "verified") {
    return steps.map((s) => ({ ...s, status: "pass" }));
  }

  if (payload.success && data.final_result === "not_match") {
    return steps.map((s, idx) => ({
      ...s,
      status: idx < steps.length - 1 ? "pass" : "fail",
    }));
  }

  const statusByKey = {
    valid_image: resolveStepStatus(0, failIndex),
    driver_found: resolveStepStatus(1, failIndex),
    face_detected: resolveStepStatus(2, failIndex),
    live_detected: resolveStepStatus(3, failIndex),
    face_match: resolveStepStatus(4, failIndex),
  };

  return steps.map((s) => ({ ...s, status: statusByKey[s.key] || "skip" }));
}

function deriveRegisterPipelineSteps(payload) {
  const errorCode = payload.error && payload.error.code ? payload.error.code : null;
  const failOrder = [
    "INVALID_IMAGE",
    "NO_FACE_DETECTED",
    "SPOOF_DETECTED",
    "EMBEDDING_FAILED",
    "DRIVER_ALREADY_EXISTS",
  ];
  const steps = [
    { key: "valid_image", label: "Ảnh hợp lệ (valid_image)" },
    { key: "face_detected", label: "Phát hiện mặt (face_detected)" },
    { key: "live_detected", label: "Ảnh thật / anti-spoof (live_detected)" },
    { key: "enroll_saved", label: "Lưu embedding + ảnh ref" },
  ];
  const failIndex = errorCode ? failOrder.indexOf(errorCode) : -1;
  if (errorCode && failIndex < 0) {
    return steps.map((s) => ({ ...s, status: "skip" }));
  }

  if (payload.success) {
    return steps.map((s) => ({ ...s, status: "pass" }));
  }

  const statusByKey = {
    valid_image: resolveStepStatus(0, failIndex),
    face_detected: resolveStepStatus(1, failIndex),
    live_detected: resolveStepStatus(2, failIndex),
    enroll_saved: resolveStepStatus(3, failIndex),
  };

  return steps.map((s) => ({ ...s, status: statusByKey[s.key] || "skip" }));
}

function renderPipelineSteps(steps) {
  const container = document.getElementById("result-pipeline");
  if (!container) return;

  if (!steps || steps.length === 0) {
    container.classList.add("hidden");
    container.innerHTML = "";
    return;
  }

  container.classList.remove("hidden");
  const items = steps
    .map(function (step) {
      return (
        '<li class="pipe-step pipe-' +
        step.status +
        '">' +
        pipelineIcon(step.status) +
        "<span>" +
        step.label +
        "</span></li>"
      );
    })
    .join("");

  container.innerHTML =
    '<p class="pipeline-title">Các bước pipeline</p><ul class="pipeline-list">' +
    items +
    "</ul>";
}

function renderResult(payload, meta) {
  const summary = document.getElementById("result-summary");
  const metrics = document.getElementById("result-metrics");
  const jsonOut = document.getElementById("result-json");
  const action = meta && meta.action ? meta.action : null;
  const error = payload.error || null;
  const data = payload.data || {};
  const showPipeline =
    action === "verify_driver" || action === "register_driver";

  summary.innerHTML = "";
  metrics.innerHTML = "";

  if (showPipeline) {
    summary.classList.add("hidden");
  } else {
    summary.classList.remove("hidden");
    if (error && error.code) {
      const e = document.createElement("span");
      e.className = "badge badge-error";
      e.textContent = "error: " + error.code;
      summary.appendChild(e);
    }
  }

  metrics.classList.remove("hidden");
  renderScoreLegend(action);

  if (action === "verify_driver") {
    renderPipelineSteps(deriveVerifyPipelineSteps(payload));
  } else if (action === "register_driver") {
    renderPipelineSteps(deriveRegisterPipelineSteps(payload));
  } else {
    renderPipelineSteps([]);
  }

  const metricFields = [
    ["live_score", data.live_score],
    ["similarity_score", data.similarity_score],
    ["driver_id", data.driver_id],
    ["processing_time_ms", data.processing_time_ms],
  ];
  metricFields.forEach(([label, value]) => {
    if (value === null || value === undefined) return;
    const box = document.createElement("div");
    box.className = "metric";
    const labelEl = document.createElement("span");
    labelEl.textContent = label;
    const valueEl = document.createElement("strong");
    valueEl.textContent = formatMetricValue(label, value);
    box.appendChild(labelEl);
    box.appendChild(valueEl);
    metrics.appendChild(box);
  });

  jsonOut.classList.remove("empty");
  jsonOut.textContent = JSON.stringify(payload, roundScoresForJson, 2);
}

async function submitForm(form, endpoint, buttonId, meta) {
  const button = document.getElementById(buttonId);
  const formData = buildSubmitFormData(form);
  const token = getToken();
  setLoading(button, true);
  const started = performance.now();

  try {
    const response = await fetch(endpoint, {
      method: "POST",
      headers: { Authorization: "Bearer " + token },
      body: formData,
    });
    const durationMs = Math.round(performance.now() - started);
    const responseHeaders = Object.fromEntries(
      [...response.headers.entries()].map(([k, v]) => [k.toLowerCase(), v]),
    );

    if (response.status === 401) {
      clearToken();
      redirectToLogin();
      return;
    }

    let payload;
    try {
      payload = await response.json();
    } catch (parseErr) {
      payload = {
        success: false,
        request_id: responseHeaders["x-request-id"] || null,
        data: {},
        error: {
          code: "INVALID_JSON",
          message: "Response is not valid JSON: " + String(parseErr),
        },
      };
    }

    renderResult(payload, meta);
    renderAgentLog(
      buildAgentLog({
        action: meta.action,
        bffEndpoint: endpoint,
        upstreamPath: responseHeaders["x-bff-upstream-path"],
        formData,
        httpStatus: response.status,
        responseHeaders,
        payload,
        durationMs,
      }),
    );

    if (
      endpoint === "/demo/api/verify" &&
      payload.success === true &&
      typeof refreshDashboardAfterVerify === "function"
    ) {
      refreshDashboardAfterVerify();
    }
  } catch (err) {
    const durationMs = Math.round(performance.now() - started);
    const payload = {
      success: false,
      request_id: null,
      data: {},
      error: { code: "CLIENT_ERROR", message: String(err) },
    };
    renderResult(payload, meta);
    renderAgentLog(
      buildAgentLog({
        action: meta.action,
        bffEndpoint: endpoint,
        upstreamPath: UPSTREAM_BY_BFF[endpoint],
        formData,
        httpStatus: 0,
        responseHeaders: {},
        payload,
        durationMs,
      }),
    );
  } finally {
    setLoading(button, false);
  }
}

function initForms() {
  const regForm = document.getElementById("form-register");
  const verForm = document.getElementById("form-verify");

  if (regForm) {
    regForm.addEventListener("submit", (e) => {
      e.preventDefault();
      submitForm(regForm, "/demo/api/register", "btn-register", {
        action: "register_driver",
      });
    });
  }
  if (verForm) {
    verForm.addEventListener("submit", (e) => {
      e.preventDefault();
      submitForm(verForm, "/demo/api/verify", "btn-verify", {
        action: "verify_driver",
      });
    });
  }
}

async function initDemoApp() {
  if (!requireAuth()) return;

  try {
    await fetchPipelineConfig();
    renderVerifyThresholdsHeading();
    currentSession = await fetchSession();
    if (!currentSession) return;
    applyRoleUI(currentSession);
  } catch (err) {
    renderResult({
      success: false,
      request_id: null,
      data: {},
      error: { code: "AUTH_ERROR", message: String(err) },
    });
    return;
  }

  initPageTabs();
  initTabs();
  if (typeof demoInitCameraPickers === "function") {
    demoInitCameraPickers();
  }
  initCopyAgentLog();
  initForms();

  if (typeof initDashboard === "function") {
    await initDashboard(currentSession);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  initDemoApp();
});
