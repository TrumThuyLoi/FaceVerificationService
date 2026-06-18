# Hướng Dẫn Hoàn Thiện Tài Liệu Đặc Tả

Tài liệu này mô tả **bộ tài liệu cần viết** để hoàn thiện đặc tả cho **Face Verification Service**.

---

## Tài Liệu Hiện Có

| File | Vai trò |
|------|---------|
| `AGENT.md` | Chuẩn implement — pattern, convention, API, DB, Docker, performance |
| `docs/ARCHITECTURE.md` | Tổng quan stakeholder — AI verify/register pipeline, diagram, data flow |
| `docs/API.md` | Contract HTTP (`POST /verify`, `POST /drivers/register`, `GET /health`) |
| `docs/DATABASE.md` | Schema PostgreSQL + pgvector, object key MinIO |
| `docs/DEPLOYMENT.md` | Docker Compose, env, MinIO (CPU-only) |
| `docs/DECISIONS.md` | ADR (CPU-only, audit async, MinIO, largest face, demo UI) |
| `docs/MODELS.md` | Model AI (`buffalo_l`, MiniFASNetV2), đường dẫn, threshold, benchmark |
| `docs/RUN.md` | Runbook — stack Docker, pytest, registry feature |
| `docs/DEMO_UI.md` | Demo Web UI — user DB, BFF face (ADR-5) |
| `INTRO.md` | Tổng quan onboarding — mục tiêu, luồng, thành phần |
| `README.md` | Quick start, liên kết toàn bộ spec |
| `.env.example` | Template biến môi trường |
| `PLAN.md` | Kế hoạch triển khai nội bộ (không tham chiếu chéo từ spec docs) |

`AGENT.md` đủ để **bắt đầu code**; spec MVP cốt lõi (bảng trên, trừ `PLAN.md`) **đã có**.

**Quy tắc ưu tiên:** Nếu có mâu thuẫn giữa các tài liệu, ưu tiên `AGENT.md`.

---

## Bắt Buộc Cho MVP

### 1. `README.md`

Hướng dẫn vận hành nhanh cho developer và operator.

**Nội dung cần có:**

- Mục tiêu service
- Kiến trúc pipeline (orchestrator + service con, tham chiếu `AGENT.md`)
- Inference chỉ CPU; không SLA latency
- Cách chạy Docker (image `cpu`)
- Cách cấu hình `.env` (thresholds, MinIO)
- API: `GET /health`, `POST /drivers/register`, `POST /verify`
- Response format và error codes
- Cấu trúc database (tóm tắt)
- Cách xem audit log
- Cách test bằng curl/Postman
- Các lỗi thường gặp
- Threshold hiện tại
- Giới hạn của phiên bản MVP

---

### 2. API Specification

**Đường dẫn đề xuất:** `docs/API.md` hoặc `openapi.yaml`

**Hiện trạng:** `docs/API.md` đã có schema `data`, HTTP status, ví dụ lỗi chính. `openapi.yaml` — TODO (phase sau).

**Nội dung cần có (đã đáp ứng trong `docs/API.md`):**

- Schema `data` cho `POST /verify` và `POST /drivers/register` (kể cả `success: false`)
- `final_result`: `verified`, `not_match` (`success: true`); audit `register_requests`: `registered` khi thành công
- HTTP status: `200`, `401`
- Ví dụ: verified, not_match, SPOOF_DETECTED, DRIVER_NOT_FOUND, INVALID_IMAGE, DRIVER_ALREADY_EXISTS, NO_FACE_DETECTED
- `processing_time_ms` **không** có trong HTTP response — chỉ ghi audit DB

**Tham chiếu:** `AGENT.md` → API Standards, Error Codes. `openapi.yaml` — TODO (phase sau).

---

### 3. Database Schema Spec

**Đường dẫn đề xuất:** `docs/DATABASE.md`

**Nội dung cần có:**

- ER diagram
- DDL đầy đủ cho bảng `drivers`, `verify_requests`, `register_requests`
- Kiểu dữ liệu `reference_embedding` (vector, bytea, jsonb, ...)
- Index, unique constraint (`driver_id`)
- Chiến lược migration: **Alembic** (`migrations/`, workflow trong `docs/DATABASE.md` §Migration)
- Ghi chú: `reference_image_path`, `input_image_path` là object key

**Tham chiếu:** `AGENT.md` → Database Standards; `docs/DATABASE.md`.

---

### 4. Infrastructure / Deployment Spec

**Đường dẫn đề xuất:** `docs/DEPLOYMENT.md`

**Nội dung cần có:**

- `docker-compose.yml` đầy đủ: `app`, `postgres`, `minio` (CPU)
- Danh sách biến môi trường + mô tả từng biến (thresholds, MinIO — không GPU)
- MinIO: bucket name, policy, cấu trúc object path
- Volume mapping, network
- Yêu cầu phần cứng (CPU — xem docs/DEPLOYMENT.md §2)

**Tham chiếu:** `AGENT.md` → Docker Standards, Configuration; `docs/DEPLOYMENT.md`.

---

### 5. `.env.example`

File mẫu copy-paste, liệt kê tất cả biến môi trường.

**Nội dung tối thiểu:**

```env
# PostgreSQL
POSTGRES_HOST=
POSTGRES_PORT=
POSTGRES_USER=
POSTGRES_PASSWORD=
POSTGRES_DB=

# Thresholds
FACE_MATCH_THRESHOLD=
ANTI_SPOOF_THRESHOLD=
MAX_IMAGE_SIZE_MB=3

# MinIO
MINIO_ENDPOINT=
MINIO_ACCESS_KEY=
MINIO_SECRET_KEY=
INSIGHTFACE_BUFFALO_L_PATH=/app/models/insightface/buffalo_l
ANTI_SPOOF_MODEL_PATH=/app/models/anti_spoofing/2.7_80x80_MiniFASNetV2.pth

MINIO_BUCKET_VERIFY=
MINIO_BUCKET_REGISTER=
MINIO_BUCKET_DRIVERS=

# API authentication (POST /verify, POST /drivers/register)
API_KEY=
```

---

### 6. AI Model Specification

**Đường dẫn đề xuất:** `docs/MODELS.md`

**Nội dung cần có:**

- Model detection / anti-spoof / embedding đã chọn (tên, version, file path trong `/models`)
- Input size, preprocessing, output shape
- Threshold và lý do chọn
- Kết quả benchmark (latency từng bước, accuracy cơ bản)
- Quy trình export ONNX/TorchScript
- Yêu cầu warmup tại startup

**Tham chiếu:** `AGENT.md` → AI Model Standards, Performance Targets.

---


## Nên Có (Trước Go-Live)

### 7. Sequence / Flow Diagrams

**Đường dẫn đề xuất:** `docs/FLOWS.md` *(tùy chọn — phần lớn đã có trong `docs/ARCHITECTURE.md` §4–§7)*

**Hiện trạng:** Component diagram, sequence verify/register, data flow — đã có trong `docs/ARCHITECTURE.md`.

**Còn thiếu nếu tách file riêng:**

- Startup lifecycle (CPU, warmup, DI) — chi tiết trong `AGENT.md` Pattern 2

**Tham chiếu:** `AGENT.md` → Pattern 4, Pattern 5; `docs/ARCHITECTURE.md`.

---

### 8. Testing Specification

**Đường dẫn đề xuất:** `docs/TESTING.md`

**Nội dung cần có:**

- Test case tối thiểu (ảnh đúng/sai tài xế, không mặt, nhiều mặt, spoof, driver không tồn tại, file không phải ảnh)
- Tiêu chí pass/fail (false accept, false reject, spoof detection rate)
- Latency trên CPU khi benchmark (không SLA)
- Phạm vi unit test vs integration test
- Dataset mẫu cần chuẩn bị

**Tham chiếu:** `AGENT.md` → Definition Of Done (DoD chung + DoD theo loại task).

---

### 9. Security Spec

**Đường dẫn đề xuất:** `docs/SECURITY.md`

**Nội dung cần có:**

- Authentication/authorization (API có cần API key không?)
- Validate input (file type, size ≤ 3MB, image format, driver_id)
- Secrets management (không commit password, dùng env vars)
- PII: ảnh khuôn mặt lưu MinIO — retention policy, quyền truy cập bucket
- Không bypass anti-spoofing trong pipeline

**Tham chiếu:** `AGENT.md` → DO NOT section.

---

## Tùy Chọn (Production Nội Bộ)

### 10. Operations Runbook

**Đường dẫn đề xuất:** `docs/OPERATIONS.md`

**Nội dung cần có:**

- Backup PostgreSQL + MinIO
- Monitoring (health check, verify latency trên CPU, audit failure)
- Xử lý khi audit background task fail (retry, alert)
- Rollback model version
- Script seed driver mẫu, backup database

**Tham chiếu:** `docs/DEPLOYMENT.md`, `AGENT.md` → Docker Standards.

---

### 11. Architecture Overview

**Đường dẫn:** `docs/ARCHITECTURE.md`

**Hiện trạng:** Đã hoàn thành — component diagram, AI verify/register pipeline, sequence, data flow, early exit.

**Nội dung (đã đáp ứng):**

- Component diagram (API, orchestrator, AI verify/register pipeline, repository, MinIO, PostgreSQL)
- Phân tách trách nhiệm: orchestrator vs sub-service (model inference)
- ADR: xem `docs/DECISIONS.md` (CPU-only, audit async, MinIO, largest face)

**Tham chiếu:** `AGENT.md` → Kiến Trúc; `docs/DECISIONS.md`.

---

### 12. `CHANGELOG.md`

Theo dõi thay đổi spec và release version.

**Nội dung cần có:**

- Version, ngày release
- Thay đổi API, schema, model, threshold
- Breaking changes

---

## Cấu Trúc Thư Mục Đề Xuất

```
FaceVerificationService/
├── README.md                 # Quick start
├── AGENT.md                  # Có — chuẩn implement
├── CREATE_REQUIREMENTS.md    # File này — checklist tài liệu cần viết
├── .env.example
├── openapi.yaml              # Hoặc docs/API.md
└── docs/
    ├── ARCHITECTURE.md
    ├── API.md                # Nếu không dùng openapi.yaml
    ├── DATABASE.md
    ├── DEPLOYMENT.md
    ├── DECISIONS.md
    ├── MODELS.md
    ├── FLOWS.md
    ├── TESTING.md
    ├── SECURITY.md
    └── OPERATIONS.md
```

---

## Thứ Tự Ưu Tiên Viết

| Ưu tiên | Tài liệu | Lý do |
|---------|----------|-------|
| 1 | `.env.example` + `docs/DEPLOYMENT.md` | Unblock setup môi trường (CPU-only, MinIO, Postgres) |
| 2 | `docs/API.md` / `openapi.yaml` | Unblock tích hợp client |
| 3 | `docs/DATABASE.md` | Unblock migration và repository |
| 4 | `docs/MODELS.md` | Unblock tích hợp AI (model, threshold, benchmark) |
| 5 | `README.md` | Gắn kết tất cả tài liệu, hướng dẫn chạy nhanh |
| 6 | `docs/TESTING.md` | Xác nhận MVP đạt tiêu chí |
| 7 | `docs/SECURITY.md` | Trước go-live nội bộ |
| 8 | `docs/FLOWS.md` *(tùy chọn)* | Startup lifecycle — nếu tách khỏi ARCHITECTURE |
| 9 | `docs/OPERATIONS.md` + `CHANGELOG.md` | Production vận hành lâu dài |

---

## Checklist Hoàn Thành

Đánh dấu khi tài liệu đã viết xong:

### MVP (bắt buộc)

- [x] `README.md`
- [x] `docs/API.md` *(đủ MVP; `openapi.yaml` — TODO phase sau)*
- [x] `docs/DATABASE.md`
- [x] `docs/DEPLOYMENT.md`
- [x] `.env.example`
- [x] `docs/MODELS.md`
- [x] `docs/RUN.md`
- [x] `docs/DEMO_UI.md` *(spec; implement Phase 11)*
- [x] `INTRO.md`

### Trước go-live

- [ ] `docs/FLOWS.md` *(tùy chọn — luồng chính đã có trong `docs/ARCHITECTURE.md`)*
- [x] `docs/TESTING.md`
- [ ] `docs/SECURITY.md`

### Production

- [ ] `docs/OPERATIONS.md`
- [x] `docs/ARCHITECTURE.md`
- [x] `docs/DECISIONS.md`
- [ ] `CHANGELOG.md`

---

## Tóm Tắt

`AGENT.md` là **implementation guide**; các file trong `docs/` là **spec**.

**Spec MVP cốt lõi đã có:** `docs/API.md`, `docs/DATABASE.md`, `docs/DEPLOYMENT.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`, `docs/MODELS.md`, `docs/TESTING.md`, `docs/RUN.md`, `docs/DEMO_UI.md`, `INTRO.md`, `README.md`, `.env.example`.

**Còn thiếu cho MVP hoàn chỉnh (code):** xem [`PLAN.md`](PLAN.md) — Phase 3.4+, `/drivers/register`, pipeline AI đầy đủ, Demo Web UI (Phase 11).

**Trước go-live (tài liệu):** `docs/SECURITY.md`. **Production vận hành:** `docs/OPERATIONS.md`, `CHANGELOG.md` — xem thứ tự ưu tiên § Thứ Tự Ưu Tiên Viết.
