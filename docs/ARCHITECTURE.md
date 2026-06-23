# Architecture Overview

Tổng quan kiến trúc **Face Verification Service** — tài liệu dành cho stakeholder và onboarding, không đi sâu chi tiết implement.

**Tham chiếu:** `AGENT.md` (chuẩn implement), `docs/API.md`, `docs/DATABASE.md`, `docs/DEPLOYMENT.md`, `docs/DECISIONS.md`, `docs/MODELS.md`.

---

## 1. Mục tiêu hệ thống

Xác minh ảnh chụp hiện tại của tài xế có khớp với ảnh gốc đã đăng ký hay không. Hệ thống chạy nội bộ, đóng gói Docker, gồm:

- **Đăng ký** (`POST /drivers/register`) — lưu embedding gốc + ảnh tham chiếu
- **Xác thực** (`POST /verify`) — so khớp embedding, trả `verified` / `not_match`
- **Audit** — PostgreSQL: **mọi request** (`verify_requests`, `register_requests`); MinIO (ảnh input): chỉ khi **không** `INVALID_IMAGE` (kể cả pre-check / pipeline thất bại)

---

## 2. High-Level Overview

Hệ thống là **monolith** chạy trong một App Container (FastAPI), gọi PostgreSQL và MinIO qua mạng nội bộ Docker Compose. Model AI đọc từ volume `model_storage` mount tại `/app/models`. Không có service tách riêng hay message queue — mọi luồng xử lý đồng bộ trong process, trừ ghi audit sau response.

![High-Level Overview](diagrams/high-level-overview.svg)

**Tóm tắt:** Client gửi ảnh + `driver_id` → app xác thực API key → validate ảnh → pre-check DB → AI verify/register pipeline (**CPU**) → response JSON ngay → audit PostgreSQL **bất đồng bộ** (mọi request); upload ảnh audit MinIO bất đồng bộ (không `INVALID_IMAGE`); register thành công thêm ghi `drivers` + ảnh reference **đồng bộ**.

---

## 3. Service Boundaries

Một container triển khai, nhưng ranh giới logic tách theo trách nhiệm (Handles / Owns / Dependencies).

### API Layer (FastAPI)

- **Handles:** `X-API-Key`, validate input, routing (`/verify`, `/drivers/register`, `/health`), tạo `request_id`, gọi orchestrator, trả HTTP response, đăng ký background task audit
- **Owns:** không sở hữu dữ liệu persistent
- **Dependencies:** `FaceVerificationService`, `DriverRegistrationService`, repositories

### Verification Orchestrator (`FaceVerificationService`)

- **Handles:** điều phối AI verify pipeline, early exit, đo `processing_time_ms`
- **Owns:** không
- **Dependencies:** các bước AI verify pipeline, `DriverRepository`

### Registration Orchestrator (`DriverRegistrationService`)

- **Handles:** điều phối AI register pipeline, early exit, đo `processing_time_ms`; khi thành công — gọi ghi `drivers` + upload ảnh gốc **đồng bộ** trước response
- **Owns:** không trực tiếp — ghi qua repository/service
- **Dependencies:** các bước AI register pipeline, `DriverRepository`, `ImageStorageService`

### AI verify pipeline (`POST /verify`)

Các bước do `FaceVerificationService` điều phối:

- `FaceDetector` → `AntiSpoofing` → `FaceAlignment` → `FaceEmbedding` (chọn mặt lớn nhất; normalize L2)
- `DriverRepository` — load `reference_embedding` (gọi ra PostgreSQL)
- `FaceMatching` — cosine + threshold → `verified` / `not_match`

- **Owns:** không — model vision load tại startup từ `/app/models` (`FaceMatching` không dùng model)
- **Dependencies:** CPU-only, volume `model_storage`, `DriverRepository`

### AI register pipeline (`POST /drivers/register`)

Các bước do `DriverRegistrationService` điều phối:

- `FaceDetector` → `AntiSpoofing` → `FaceAlignment` → `FaceEmbedding` (chọn mặt lớn nhất; normalize L2)

**Không** có load reference, **không** có `FaceMatching`. Ghi `drivers` + ảnh reference (`{driver_id}/reference.jpg`) chỉ khi pipeline thành công — **đồng bộ**, trước response (orchestrator, ngoài subgraph pipeline).

- **Owns:** không — model vision load tại startup từ `/app/models`
- **Dependencies:** CPU-only, volume `model_storage`

### Driver Data (`DriverRepository`)

- **Handles:** pre-check `driver_id`, đọc/ghi embedding + metadata tài xế
- **Owns:** bảng `drivers` (PostgreSQL)
- **Dependencies:** PostgreSQL (pgvector)

### Audit & Image Storage

- **Handles:**
  - `VerifyRequestRepository` — audit mọi request `/verify`
  - `RegisterRequestRepository` — audit mọi request `/drivers/register`
  - `ImageStorageService` — upload ảnh audit verify/register lên MinIO (async, không `INVALID_IMAGE`); upload ảnh reference driver (sync khi register thành công)
- **Owns:**
  - `verify_requests`, `register_requests` (PostgreSQL)
  - object trong `MINIO_BUCKET_VERIFY`, `MINIO_BUCKET_REGISTER`, `MINIO_BUCKET_DRIVERS` (chỉ lưu object key trong DB)
- **Dependencies:** PostgreSQL, MinIO

---

## 4. Component Diagram

Hai sơ đồ chi tiết theo từng endpoint. Ký hiệu: mũi tên liền (`-->`) = đồng bộ trong request; mũi tên đứt (`-.->`) = background task (sau response).

---

### 4.1 Luồng xác thực — `POST /verify`

![Luồng xác thực — POST /verify](diagrams/verify-component-flow.svg)

---

### 4.2 Luồng đăng ký — `POST /drivers/register`

![Luồng đăng ký — POST /drivers/register](diagrams/register-component-flow.svg)

*Bước 5–6 (ghi `drivers` + upload ảnh reference) **đồng bộ** trên nhánh thành công, trước response. Bước 8–9 **bất đồng bộ** sau response: insert audit PostgreSQL (mọi request); upload ảnh input MinIO (không `INVALID_IMAGE`; kể cả `DRIVER_ALREADY_EXISTS` / lỗi pipeline).*

---

## 5. Data Flow

### Driver Verify — `POST /verify`

1. Client gửi `POST /verify` kèm `driver_id`, ảnh (`multipart/form-data`) và header `X-API-Key`
2. FastAPI xác thực API key, validate input, tạo `request_id`
3. `DriverRepository` kiểm tra `driver_id` đã tồn tại trong `drivers` — không có thì trả `DRIVER_NOT_FOUND` và dừng (`processing_time_ms = 0`)
4. `FaceVerificationService` chạy AI verify pipeline — detect (mặt lớn nhất) → anti-spoof → align → embed → load reference embedding → match
5. FastAPI trả response JSON ngay cho Client (không gồm `processing_time_ms`)
6. Background task (sau response): `VerifyRequestRepository` insert `verify_requests` — **mọi request**; `ImageStorageService` upload ảnh audit lên MinIO — không `INVALID_IMAGE` (kể cả `DRIVER_NOT_FOUND`, lỗi pipeline); `processing_time_ms = 0` nếu dừng ở pre-check hoặc `INVALID_IMAGE`

### Driver Register — `POST /drivers/register`

1. Client gửi `POST /drivers/register` kèm `driver_id`, `full_name`, ảnh và header `X-API-Key`
2. FastAPI xác thực API key, validate input, tạo `request_id`
3. `DriverRepository` kiểm tra `driver_id` đã đăng ký chưa — đã có thì trả `DRIVER_ALREADY_EXISTS` và dừng (`processing_time_ms = 0`)
4. `DriverRegistrationService` chạy AI register pipeline: detect → anti-spoof → align → embed
5. Nếu pipeline thành công: `DriverRepository` ghi `drivers` (`vector(512)` + metadata); `ImageStorageService` upload ảnh reference lên MinIO — **đồng bộ**, trước response
6. FastAPI trả response JSON ngay cho Client (thành công hoặc lỗi pipeline)
7. Background task (sau response): `RegisterRequestRepository` insert `register_requests` — **mọi request**; `ImageStorageService` upload ảnh input lên MinIO — không `INVALID_IMAGE` (kể cả `DRIVER_ALREADY_EXISTS`, lỗi pipeline); `processing_time_ms = 0` nếu dừng ở pre-check hoặc `INVALID_IMAGE`

---

## 6. Integration Points

| Thành phần | Hệ thống / API ngoài | Mục đích |
|------------|----------------------|----------|
| API Layer | Client (HTTP) | Nhận request verify/register; trả JSON response |
| App | PostgreSQL 16 + pgvector | Lưu `drivers`, embedding `vector(512)`; audit `verify_requests`, `register_requests` |
| App | MinIO (S3-compatible) | Audit verify (`MINIO_BUCKET_VERIFY`); audit register (`MINIO_BUCKET_REGISTER`); reference driver (`MINIO_BUCKET_DRIVERS`) |
| AI verify pipeline / AI register pipeline | `model_storage` volume | InsightFace `buffalo_l` + MiniFASNetV2 tại `/app/models/insightface/buffalo_l/` và `/app/models/anti_spoofing/` (xem `docs/MODELS.md`) |
| AI verify pipeline / AI register pipeline | CPU (ONNX Runtime) | Không SLA latency |
| Client | Face Verification API | Gọi `POST /verify`, `POST /drivers/register` với `X-API-Key`; `GET /health` không cần auth |

Chi tiết env, endpoint, object key: `docs/DEPLOYMENT.md`, `docs/API.md`, `docs/DATABASE.md`.

---

## 7. Phân tách trách nhiệm

### Orchestrator vs sub-service

| | **Orchestrator** | **Sub-Service** |
|---|------------------|-----------------|
| **Ví dụ** | `FaceVerificationService`, `DriverRegistrationService` | `FaceDetector`, `AntiSpoofing`, `FaceAlignment`, `FaceEmbedding` |
| **Biết pipeline** | Có — thứ tự bước, điều kiện dừng | Không — chỉ nhận input, trả output một bước |
| **Model inference** | Không — chỉ gọi sub-service | Có — 4 bước vision chạy model đã load tại startup |
| **Database / MinIO** | Không ghi audit; register lưu driver + ảnh reference sync khi thành công | Không |
| **API gọi** | Endpoint chỉ gọi orchestrator | Endpoint không gọi trực tiếp |

*`FaceMatching` (bước AI verify pipeline) và load `reference_embedding` qua `DriverRepository` không phải model inference — xem `docs/ARCHITECTURE.md` §3.*

### Luồng verify vs register

![Sequence — POST /verify](diagrams/sequence-verify.svg)

![Sequence — POST /drivers/register](diagrams/sequence-register.svg)

**Kiểm tra trước AI verify pipeline / AI register pipeline:**

- `/verify` — `driver_id` **phải tồn tại** → không có thì `DRIVER_NOT_FOUND`
- `/drivers/register` — `driver_id` **chưa được đăng ký** → đã có thì `DRIVER_ALREADY_EXISTS`

---

## 8. AI verify pipeline

Thứ tự cố định (không đổi trừ khi có lý do kỹ thuật rõ ràng):

```
Ảnh đầu vào
  → Detect faces → chọn mặt lớn nhất
  → Anti-spoofing (trước alignment)
  → Face alignment
  → Embedding extraction (normalize L2)
  → DriverRepository — load reference_embedding (gọi ra PostgreSQL)
  → FaceMatching — cosine + threshold → verified / not_match
```

**AI register pipeline** dùng chung 4 bước vision đầu, dừng sau embed (không load reference, không FaceMatching).

**Trước pipeline** (pre-check / validate API, không chạy AI verify hoặc AI register pipeline):

- `INVALID_IMAGE` — file không hợp lệ, sai format, hoặc vượt `MAX_IMAGE_SIZE_MB`; ghi audit PostgreSQL; **không** upload ảnh MinIO; `processing_time_ms = 0`
- `DRIVER_NOT_FOUND` — `/verify`, `driver_id` không tồn tại; ghi audit PostgreSQL + ảnh MinIO; `processing_time_ms = 0`
- `DRIVER_ALREADY_EXISTS` — `/drivers/register`, `driver_id` đã đăng ký; ghi audit PostgreSQL + ảnh MinIO; `processing_time_ms = 0`

**Early exit trong pipeline** (vision — áp dụng cả AI verify pipeline và AI register pipeline):

| Mã lỗi | Sau bước | Không chạy tiếp |
|--------|----------|-----------------|
| `NO_FACE_DETECTED` | Detect | anti-spoof, align, embed; verify: không load/match |
| `SPOOF_DETECTED` | Anti-spoofing | align, embed; verify: không load/match |
| `ALIGNMENT_FAILED` | Face alignment | embed; verify: không load/match |
| `EMBEDDING_FAILED` | Embedding extraction | verify: không load/match; register: không ghi `drivers`/ảnh reference (ảnh audit vẫn lưu async) |

---

## 9. Bảo mật & triển khai (tóm tắt)

- `POST /verify`, `POST /drivers/register`: header `X-API-Key`
- `GET /health`: không yêu cầu auth
- **Demo Web UI** (tùy chọn): user `demo_users` + BFF — không thay `X-API-Key` ([`docs/DEMO_UI.md`](DEMO_UI.md), ADR-5)
- Toàn bộ stack trong Docker Compose: `app`, `postgres`, `minio`
- Chi tiết deploy: `docs/DEPLOYMENT.md`; API: `docs/API.md`; schema: `docs/DATABASE.md`

---

## 10. Demo Web UI (tùy chọn)

```
Browser → /demo/register (signup: user + face) → /demo/login (JWT)
       → /demo (user: verify; admin: enroll+verify) → /demo/api/* (BFF) → face API + X-API-Key
```

| Thành phần | Trách nhiệm |
|------------|-------------|
| `demo_users` | Auth web (username, password_hash, role) — **tách** `drivers` |
| `drivers` | Face enrollment; `driver_id` = `username` cho user thường |
| `web/demo/` | Signup, login, verify / admin face forms |
| Demo BFF + JWT | Bearer bảo vệ API; proxy multipart + `X-API-Key` |

Phase 12: signup gộp một request; user không enroll lần 2. [`docs/DEMO_UI.md`](DEMO_UI.md) — ADR-5 amend.

---

## 11. Tài liệu liên quan

| Tài liệu | Nội dung |
|----------|----------|
| `AGENT.md` | Pattern, coding standards, chi tiết implement |
| `docs/API.md` | Contract HTTP, ví dụ response |
| `docs/DEMO_UI.md` | Demo Web UI — `demo_users`, BFF face |
| `docs/DATABASE.md` | DDL, ER diagram schema |
| `docs/DEPLOYMENT.md` | Docker, env, MinIO (CPU) |
| `docs/DECISIONS.md` | ADR — context, options, decision, consequences |
| `docs/MODELS.md` | Model AI, threshold, benchmark |
| `docs/TESTING.md` | Test case, tiêu chí pass/fail, dataset |
