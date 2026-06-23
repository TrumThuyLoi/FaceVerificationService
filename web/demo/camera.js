/**
 * Demo camera capture — getUserMedia → JPEG File on input (PLAN 12.8).
 */

const DEMO_CAMERA_MAX_BYTES = 3 * 1024 * 1024;
const DEMO_CAMERA_MAX_EDGE = 1280;

const _demoCameraPickers = [];
let _demoCameraActivePicker = null;

function demoCameraStopAll() {
  _demoCameraPickers.forEach(function (picker) {
    demoCameraStopPicker(picker);
  });
  _demoCameraActivePicker = null;
}

function demoCameraStopPicker(picker) {
  if (!picker) return;
  if (picker.stream) {
    picker.stream.getTracks().forEach(function (track) {
      track.stop();
    });
    picker.stream = null;
  }
  if (picker.video) {
    picker.video.srcObject = null;
  }
  if (_demoCameraActivePicker === picker) {
    _demoCameraActivePicker = null;
  }
}

function demoCameraSetStatus(picker, message, isError) {
  if (!picker.statusEl) return;
  picker.statusEl.textContent = message || "";
  picker.statusEl.classList.toggle("camera-status-error", Boolean(isError));
  picker.statusEl.classList.toggle("hidden", !message);
}

function demoCameraShowPreview(picker, file) {
  if (!picker.previewEl) return;
  picker.previewEl.innerHTML = "";
  if (!file) {
    picker.previewEl.innerHTML =
      '<span class="preview-empty">Chọn ảnh hoặc chụp camera để xem trước</span>';
    return;
  }
  if (picker.previewUrl) {
    URL.revokeObjectURL(picker.previewUrl);
    picker.previewUrl = null;
  }
  const img = document.createElement("img");
  img.alt = "Preview";
  picker.previewUrl = URL.createObjectURL(file);
  img.src = picker.previewUrl;
  picker.previewEl.appendChild(img);
}

function demoCameraAssignFile(input, file) {
  const transfer = new DataTransfer();
  transfer.items.add(file);
  input.files = transfer.files;
  input.dispatchEvent(new Event("change", { bubbles: true }));
}

function demoCameraCanvasToJpegFile(canvas, filename, maxBytes) {
  return new Promise(function (resolve, reject) {
    function attempt(quality) {
      canvas.toBlob(
        function (blob) {
          if (!blob) {
            reject(new Error("Không tạo được ảnh JPEG"));
            return;
          }
          if (blob.size > maxBytes && quality > 0.45) {
            attempt(quality - 0.1);
            return;
          }
          resolve(new File([blob], filename, { type: "image/jpeg" }));
        },
        "image/jpeg",
        quality,
      );
    }
    attempt(0.92);
  });
}

function demoCameraCaptureVideoFrame(video) {
  const width = video.videoWidth;
  const height = video.videoHeight;
  if (!width || !height) {
    throw new Error("Camera chưa sẵn sàng");
  }

  let targetW = width;
  let targetH = height;
  const maxEdge = Math.max(width, height);
  if (maxEdge > DEMO_CAMERA_MAX_EDGE) {
    const scale = DEMO_CAMERA_MAX_EDGE / maxEdge;
    targetW = Math.round(width * scale);
    targetH = Math.round(height * scale);
  }

  const canvas = document.createElement("canvas");
  canvas.width = targetW;
  canvas.height = targetH;
  const ctx = canvas.getContext("2d");
  if (!ctx) {
    throw new Error("Canvas không khả dụng");
  }
  ctx.drawImage(video, 0, 0, targetW, targetH);
  return canvas;
}

function demoCameraSetMode(picker, mode) {
  picker.mode = mode;
  picker.root.dataset.cameraMode = mode;

  picker.fileBtn.classList.toggle("is-active", mode === "file");
  picker.cameraBtn.classList.toggle("is-active", mode === "camera");
  picker.fileInput.classList.toggle("hidden", mode === "camera");
  picker.livePanel.classList.toggle("hidden", mode !== "camera");
  picker.captureBtn.classList.toggle("hidden", mode !== "camera");

  if (mode === "file") {
    demoCameraStopPicker(picker);
    demoCameraSetStatus(picker, "", false);
    return;
  }

  demoCameraStartStream(picker);
}

async function demoCameraStartStream(picker) {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    demoCameraSetMode(picker, "file");
    demoCameraSetStatus(
      picker,
      "Trình duyệt không hỗ trợ camera. Dùng Chọn file.",
      true,
    );
    return;
  }

  if (_demoCameraActivePicker && _demoCameraActivePicker !== picker) {
    demoCameraStopPicker(_demoCameraActivePicker);
  }

  demoCameraSetStatus(picker, "Đang mở camera…", false);

  try {
    demoCameraStopPicker(picker);
    const stream = await navigator.mediaDevices.getUserMedia({
      video: {
        facingMode: { ideal: "user" },
        width: { ideal: 1280 },
        height: { ideal: 720 },
      },
      audio: false,
    });
    picker.stream = stream;
    picker.video.srcObject = stream;
    await picker.video.play();
    _demoCameraActivePicker = picker;
    demoCameraSetStatus(picker, "Căn mặt trong khung và bấm Chụp ảnh.", false);
  } catch (err) {
    demoCameraStopPicker(picker);
    demoCameraSetMode(picker, "file");
    demoCameraSetStatus(
      picker,
      "Không mở được camera: " + (err.message || String(err)),
      true,
    );
  }
}

async function demoCameraCaptureShot(picker) {
  try {
    const canvas = demoCameraCaptureVideoFrame(picker.video);
    const prefix = picker.input.id.replace(/-image$/, "") || "capture";
    const file = await demoCameraCanvasToJpegFile(
      canvas,
      prefix + ".jpg",
      DEMO_CAMERA_MAX_BYTES,
    );
    demoCameraAssignFile(picker.input, file);
    demoCameraShowPreview(picker, file);
    demoCameraSetMode(picker, "file");
    demoCameraSetStatus(picker, "Đã chụp — có thể gửi request.", false);
  } catch (err) {
    demoCameraSetStatus(
      picker,
      "Chụp ảnh thất bại: " + (err.message || String(err)),
      true,
    );
  }
}

function demoInitCameraPicker(root) {
  if (!root || root.dataset.cameraBound === "1") return null;

  const inputId = root.dataset.inputId;
  const previewId = root.dataset.previewId;
  const input = inputId ? document.getElementById(inputId) : null;
  const previewEl = previewId ? document.getElementById(previewId) : null;
  const fileBtn = root.querySelector('[data-source="file"]');
  const cameraBtn = root.querySelector('[data-source="camera"]');
  const livePanel = root.querySelector(".camera-live");
  const video = root.querySelector(".camera-video");
  const captureBtn = root.querySelector(".btn-capture-shot");
  const statusEl = root.querySelector(".camera-status");

  if (!input || !previewEl || !fileBtn || !cameraBtn || !livePanel || !video || !captureBtn) {
    return null;
  }

  const picker = {
    root: root,
    input: input,
    previewEl: previewEl,
    fileBtn: fileBtn,
    cameraBtn: cameraBtn,
    fileInput: input,
    livePanel: livePanel,
    video: video,
    captureBtn: captureBtn,
    statusEl: statusEl,
    stream: null,
    previewUrl: null,
    mode: "file",
  };

  root.dataset.cameraBound = "1";

  fileBtn.addEventListener("click", function () {
    demoCameraSetMode(picker, "file");
  });

  cameraBtn.addEventListener("click", function () {
    demoCameraSetMode(picker, "camera");
  });

  captureBtn.addEventListener("click", function () {
    demoCameraCaptureShot(picker);
  });

  input.addEventListener("change", function () {
    const file = input.files && input.files[0];
    demoCameraShowPreview(picker, file || null);
    if (file) {
      demoCameraSetStatus(picker, "", false);
    }
  });

  _demoCameraPickers.push(picker);
  demoCameraSetMode(picker, "file");
  return picker;
}

function demoInitCameraPickers() {
  document.querySelectorAll("[data-demo-camera]").forEach(function (root) {
    demoInitCameraPicker(root);
  });
}

window.addEventListener("beforeunload", function () {
  demoCameraStopAll();
});
