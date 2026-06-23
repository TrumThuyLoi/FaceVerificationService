# Architecture Decisions

Ghi lại các quyết định kiến trúc cho **Face Verification Service**. Mỗi mục theo cùng một khung: Context → Options → Decision → Consequences.

**Tham chiếu:** `docs/ARCHITECTURE.md` (tổng quan), `AGENT.md` (implement), `docs/MODELS.md` (model, threshold).

| ID | Quyết định | Status |
|----|------------|--------|
| [ADR-1](#decision-cpu-only-inference) | Inference chỉ CPU | Accepted |
| [ADR-2](#decision-async-audit-for-verify-and-register) | Audit bất đồng bộ (verify + register) | Accepted |
| [ADR-3](#decision-minio-for-image-storage) | MinIO thay lưu ảnh local | Accepted |
| [ADR-4](#decision-largest-face-instead-of-multi-face-reject) | Chọn mặt lớn nhất thay vì reject multi-face | Accepted |
| [ADR-5](#decision-demo-web-ui) | Demo Web UI — user DB + BFF; amend Phase 12 (JWT, signup gộp) | Accepted |

---

# Decision: CPU-only inference

**Date**: 2026-06-12  
**Status**: Accepted (supersedes GPU-primary ADR)  
**Deciders**: Engineering team (Face Verification Service)

## Context

Inference face (detect, anti-spoof, embed, match) chạy trên hạ tầng **không có GPU**. Dev, test và triển khai dùng cùng profile CPU.

## Options Considered

### Option 1: CPU only

- ✅ Không phụ thuộc NVIDIA / CUDA / Container Toolkit
- ✅ Một đường inference, test đơn giản
- ✅ Image Docker nhẹ (`python:3.11-slim`)
- ❌ Latency cao hơn accelerator — **không cam kết SLA**

### Option 2: GPU ưu tiên, fallback CPU

- ✅ Latency thấp khi có GPU
- ❌ Phức tạp deploy, hai profile test, image CUDA nặng — **không áp dụng** cho triển khai này

## Decision

Dùng **Option 1**:

- Image Docker `python:3.11-slim`; ONNX `CPUExecutionProvider`
- Model load + warmup **một lần** tại startup; `GET /health` → `data.device: "cpu"`

## Consequences

- **Không có** target latency end-to-end
- Benchmark latency trên CPU chỉ mang tính tham chiếu ([`docs/TESTING.md`](TESTING.md) §4.3)
- Runbook: [`docs/RUN.md`](RUN.md), env: [`docs/DEPLOYMENT.md`](DEPLOYMENT.md) §6.5

---

# Decision: Async Audit for Verify and Register

**Date**: 2026-06-08  
**Status**: Accepted  
**Deciders**: Engineering team (Face Verification Service)

## Context

Mọi request phải được ghi vào bảng audit (`verify_requests`, `register_requests`).

Cả `/verify` và `/drivers/register` cần pattern thống nhất: trả response client trước, ghi audit PostgreSQL **bất đồng bộ** sau response (mọi request); upload ảnh audit MinIO bất đồng bộ (không bị `INVALID_IMAGE`) — để không ảnh hưởng `processing_time_ms` (chỉ audit) và giữ response nhanh.

Register thành công vẫn ghi `drivers` + ảnh reference (`{driver_id}/reference.jpg`) **đồng bộ** trước response; đó là dữ liệu nghiệp vụ, tách khỏi audit async.

## Options Considered

### Option 1: Audit đồng bộ (trước response)

- ✅ Audit luôn có trước khi client nhận response
- ❌ Tăng latency response (DB + MinIO)
- ❌ Lỗi audit làm fail request dù pipeline đã xong

### Option 2: Audit bất đồng bộ (sau response)

- ✅ Response nhanh, tách khỏi I/O audit
- ✅ Pattern thống nhất verify + register
- ❌ Cần background task + retry; client có thể thấy success trước khi audit ghi xong

## Decision

Dùng **Option 2** — audit PostgreSQL + MinIO (ảnh input, trừ `INVALID_IMAGE`) **sau** response. Register thành công: `drivers` + reference image **đồng bộ** trước response.

## Consequences

- `processing_time_ms` chỉ ghi audit, không trả client
- Background task fail → log + retry
- Pattern 5 trong `AGENT.md`

---

# Decision: MinIO for Image Storage

**Date**: 2026-06-08  
**Status**: Accepted  
**Deciders**: Engineering team (Face Verification Service)

## Context

Ảnh verify/register và avatar driver cần lưu object storage, không ghi file local trong container.

## Options Considered

### Option 1: Local filesystem

- ✅ Đơn giản dev
- ❌ Không scale, mất khi recreate container

### Option 2: MinIO (S3-compatible)

- ✅ Tách storage khỏi app, volume riêng, path convention rõ
- ✅ Khớp Docker Compose stack
- ❌ Thêm service phụ thuộc

## Decision

Dùng **MinIO** — bucket `verify-images`, `register-images`, `driver-avatars`; `ImageStorageService` upload, DB lưu object key.

## Consequences

- `MINIO_*` env bắt buộc
- Integration test cần MinIO reachable
- Chi tiết path: [`docs/DATABASE.md`](DATABASE.md), [`docs/DEPLOYMENT.md`](DEPLOYMENT.md) §7

---

# Decision: Largest Face Instead of Multi-Face Reject

**Date**: 2026-06-08  
**Status**: Accepted  
**Deciders**: Engineering team (Face Verification Service)

## Context

Ảnh check-in có thể có nhiều mặt (passenger, poster). Cần quy tắc chọn mặt để verify.

## Options Considered

### Option 1: Reject multi-face

- ✅ Tránh nhầm mặt
- ❌ Tỷ lệ fail cao trên ảnh thực tế

### Option 2: Chọn mặt bbox lớn nhất

- ✅ Phù hợp ảnh tài xế selfie / gần camera
- ✅ Khớp benchmark nội bộ
- ❌ Có thể chọn nhầm nếu người khác gần và lớn hơn

## Decision

Dùng **Option 2** — sau detect, chọn **một mặt có bounding box diện tích lớn nhất**; không trả `MULTIPLE_FACES`.

## Consequences

- `FaceDetector` / orchestrator implement largest-face selection
- Test case multi-face: chọn đúng mặt lớn nhất ([`docs/TESTING.md`](TESTING.md))
- Anti-spoof crop theo SFAS `CropImage`, scale **2.7** từ tên weight (`2.7_80x80_*`) — không phải 1.5× bbox detect ([`docs/MODELS.md`](MODELS.md) §3.3)

---

# Decision: Demo Web UI

**Date**: 2026-06-11  
**Status**: Accepted  
**Deciders**: Engineering team (Face Verification Service)

## Context

Cần web UI demo: tài khoản operator (đăng ký / đăng nhập) + form face register/verify tài xế. Face API dùng `X-API-Key` — không expose trong browser.

## Options Considered

### Option 1: UI gọi trực tiếp face API + X-API-Key trong JS

- ✅ Implement nhanh
- ❌ Lộ `API_KEY` trong DevTools

### Option 2: Static UI + BFF, không login user

- ✅ Key giữ server-side
- ❌ Không có đăng ký / đăng nhập demo

### Option 3: JWT cookie + session + BFF

- ✅ Bảo vệ trang demo tốt hơn
- ❌ Phức tạp hơn cần thiết cho MVP demo nội bộ

### Option 4: User demo trong PostgreSQL + BFF (không JWT/session)

- ✅ Trang register/login; bảng `demo_users` (username, password_hash)
- ✅ BFF gắn `X-API-Key`; face API không đổi
- ✅ Đơn giản — không JWT, không quản lý phiên
- ❌ Login không duy trì phiên — `/demo` không chặn truy cập trực tiếp (chấp nhận cho demo nội bộ)

## Decision

Dùng **Option 4** — đặc tả: [`docs/DEMO_UI.md`](DEMO_UI.md).

- `demo_users`: username + password_hash (bcrypt)
- Route `/demo/register`, `/demo/login`, `/demo`, BFF `/demo/api/*`
- **Không** JWT, **không** session store
- Face API vẫn chỉ `X-API-Key`

## Consequences

- Phase 11 ([`PLAN.md`](../PLAN.md)): migration `demo_users`, auth pages, BFF
- Env: `DEMO_UI_ENABLED` (bật/tắt module)
- Session/JWT có thể bổ sung sau nếu cần bảo vệ `/demo` mạnh hơn

### Amendment — Phase 12 (2026-06-19)

**Giữ Option 4** (PostgreSQL `demo_users` + BFF, face API không đổi) và **bổ sung:**

| Chủ đề | Quyết định |
|--------|------------|
| **JWT** | Bearer HS256 bảo vệ BFF + `GET /demo/api/me` (thay “không JWT” MVP) |
| **2 bảng** | **Không** gộp `demo_users` vào `drivers`; liên kết `driver_id` = `username` |
| **Signup tài xế** | Một request (`POST /demo/api/signup`): tạo user + enroll face; user `/demo` chỉ verify |
| **Rollback** | Face fail lúc signup → xóa `demo_users` vừa tạo |

Chi tiết: [`docs/DEMO_UI.md`](DEMO_UI.md), [`PLAN.md`](../PLAN.md) Phase 12.

---

## Tài liệu liên quan

| File | Nội dung |
|------|----------|
| [`docs/DEMO_UI.md`](DEMO_UI.md) | Đặc tả demo UI, routes, env |
| [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) | Pipeline, audit pattern |
| [`docs/RUN.md`](RUN.md) | Runbook CPU-only |
| [`AGENT.md`](../AGENT.md) | Implement patterns |
