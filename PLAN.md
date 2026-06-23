# KẾ HOẠCH XÂY DỰNG FACE VERIFY SERVICE

## 1. Chốt kiến trúc tổng thể

Luồng chính:

Client/App
→ POST /verify
→ API gọi FaceVerificationService (orchestrator)
→ Detect faces → chọn mặt lớn nhất
→ Anti-spoofing
→ Face alignment
→ Face embedding
→ So sánh với embedding gốc trong database
→ Trả kết quả verify trên **CPU** (không SLA latency)
→ Audit bất đồng bộ sau response: PostgreSQL (mọi request); MinIO ảnh input (không `INVALID_IMAGE`)

Luồng đăng ký:

Client/App
→ POST /drivers/register
→ API gọi DriverRegistrationService (orchestrator)
→ Detect faces → chọn mặt lớn nhất → Anti-spoofing → Align → Embed
→ Lưu embedding + ảnh gốc + metadata đồng bộ (khi thành công)
→ Trả kết quả
→ Audit bất đồng bộ sau response: PostgreSQL (mọi request); MinIO ảnh input audit (không `INVALID_IMAGE`)

---

## 2. Công nghệ đề xuất

Backend:
- Python + FastAPI

AI Models (chi tiết: `docs/MODELS.md`):
- Detect + align + embed: InsightFace **`buffalo_l`** (SCRFD-10GF + ResNet50, 512-D)
- Anti-spoofing: **MiniFASNetV2** (`2.7_80x80_MiniFASNetV2.pth`)
- Face matching: cosine + `FACE_MATCH_THRESHOLD` (không dùng model file)

Database:
- PostgreSQL

Storage ảnh:
- MinIO/S3-compatible (self-hosted MinIO trong Docker Compose)
- `ImageStorageService` upload ảnh lên bucket, database chỉ lưu object path/URL

Deploy:
- Docker
- Docker Compose
- Inference **chỉ CPU** (ADR-1) — image `python:3.11-slim`

---

## 3. Cấu trúc thư mục đề xuất
```
face-verify-service/
├── app/
│   ├── main.py
│   ├── api/
│   │   ├── health.py
│   │   ├── verify.py
│   │   └── drivers.py
│   ├── core/
│   │   ├── config.py
│   │   └── logging.py
│   ├── services/
│   │   ├── face_detector.py
│   │   ├── anti_spoofing.py
│   │   ├── face_alignment.py
│   │   ├── face_embedding.py
│   │   ├── face_matching.py
│   │   ├── image_storage.py
│   │   ├── face_verification_service.py
│   │   └── driver_registration_service.py
│   ├── db/
│   │   ├── session.py
│   │   ├── models.py
│   │   └── repository.py
│   ├── schemas/
│   │   ├── verify.py
│   │   └── driver.py
│   └── utils/
│       ├── image.py
│       └── response.py
├── models/                    # mount → /app/models trong container
│   ├── insightface/
│   │   └── buffalo_l/         # ONNX pack (detect, landmark, embed)
│   └── anti_spoofing/
│       └── 2.7_80x80_MiniFASNetV2.pth
├── migrations/
├── tests/
├── Dockerfile
├── docker-compose.yml       # app + postgres + minio (CPU)
├── requirements.txt
├── .env
└── README.md
```
---

## 4. Thiết kế database cơ bản

### drivers

Lưu thông tin tài xế và embedding gốc.

Fields:
- id
- driver_id
- full_name
- reference_image_path (MinIO object key, không gồm bucket name)
- reference_embedding (vector(512), pgvector)
- created_at
- updated_at

### verify_requests

Log mỗi lần verify (PostgreSQL bất đồng bộ — **mọi request**; MinIO chỉ khi không `INVALID_IMAGE` — kể cả `DRIVER_NOT_FOUND`).

Fields:
- id
- request_id
- driver_id
- input_image_path (MinIO object key, không gồm bucket name)
- live_score
- similarity_score
- final_result
- error_code (null khi thành công)
- processing_time_ms (chỉ audit — không trả về client)
- created_at

### register_requests

Log mỗi lần register (ghi bất đồng bộ sau khi trả response, kể cả thất bại).

Fields:
- id
- request_id
- driver_id
- full_name
- input_image_path (MinIO object key ảnh audit; không `INVALID_IMAGE` — `{yyyy}/{mm}/{dd}/{request_id}.jpg`; null nếu `INVALID_IMAGE`)
- final_result (`registered` hoặc null)
- error_code (null khi thành công)
- processing_time_ms (chỉ audit — không trả về client)
- created_at

---

## 5. Thiết kế API chính

Tham chiếu chi tiết: `AGENT.md` (API Standards).

### GET /health

Health check.

**Response `data`:**

| Field | Type | Mô tả |
|-------|------|-------|
| `status` | string | `"ok"` |
| `device` | string | `"cpu"` |

**Ví dụ:**

```json
{
  "success": true,
  "request_id": "550e8400-e29b-41d4-a716-446655440000",
  "data": {
    "status": "ok",
    "device": "cpu"
  },
  "error": null
}
```

### POST /verify

Orchestrator: `FaceVerificationService`

Input:
- driver_id (form field)
- image (file upload)

Output mẫu (thành công):

```json
{
  "success": true,
  "request_id": "uuid",
  "data": {
    "driver_id": "D001",
    "final_result": "verified",
    "live_score": 0.95,
    "similarity_score": 0.71
  },
  "error": null
}
```

Response `POST /verify` và `POST /drivers/register` **không** gồm `processing_time_ms` (chỉ ghi audit).

Output mẫu (thất bại):

```json
{
  "success": false,
  "request_id": "uuid",
  "data": {
    "driver_id": null,
    "final_result": null,
    "live_score": null,
    "similarity_score": null
  },
  "error": {
    "code": "SPOOF_DETECTED",
    "message": "Spoof detected"
  }
}
```

### POST /drivers/register

Orchestrator: `DriverRegistrationService`

Input:
- driver_id (form field)
- full_name (form field)
- image (file upload)

Output: tuân thủ Response Format chung (xem `AGENT.md`).

Error codes chuẩn: xem `AGENT.md` (DRIVER_NOT_FOUND, DRIVER_ALREADY_EXISTS, NO_FACE_DETECTED, SPOOF_DETECTED, ...).

---

## 6. Luồng xử lý chi tiết trong /verify

1. Nhận request gồm driver_id và ảnh.
2. Validate input (file type, size ≤ `MAX_IMAGE_SIZE_MB`, image format jpg/jpeg/png, driver_id) — `INVALID_IMAGE` thì trả lỗi (`processing_time_ms = 0`); vẫn ghi audit PostgreSQL, **không** upload MinIO.
3. Tạo request_id.
4. Kiểm tra `driver_id` tồn tại qua `DriverRepository` — không có thì trả `DRIVER_NOT_FOUND` (`processing_time_ms = 0`), dừng pipeline.
5. Gọi `FaceVerificationService.verify()` — **AI verify pipeline**:
   - Decode ảnh
   - Detect faces → chọn bounding box diện tích lớn nhất
   - Nếu không có mặt: trả `NO_FACE_DETECTED`, dừng pipeline
   - Anti-spoofing (trước alignment)
   - Nếu spoof: trả `SPOOF_DETECTED`, dừng pipeline (không align, không embed)
   - Face alignment
   - Extract embedding → normalize
   - Load `reference_embedding` qua `DriverRepository`
   - FaceMatching (cosine + threshold) → `verified` / `not_match`
6. Trả response cho client (không gồm `processing_time_ms`).
7. Background task: `VerifyRequestRepository` ghi audit PostgreSQL (mọi request); `ImageStorageService` upload ảnh MinIO (không `INVALID_IMAGE` — kể cả `DRIVER_NOT_FOUND`, lỗi pipeline); `processing_time_ms = 0` nếu pre-check fail hoặc `INVALID_IMAGE`.

---

## 7. Quy tắc xử lý lỗi

Các error code chuẩn (theo `AGENT.md`):

- UNAUTHORIZED
- DRIVER_NOT_FOUND
- DRIVER_ALREADY_EXISTS
- NO_FACE_DETECTED
- SPOOF_DETECTED
- INVALID_IMAGE
- ALIGNMENT_FAILED
- EMBEDDING_FAILED
- DATABASE_ERROR
- INTERNAL_ERROR

Không sử dụng error message tự phát. Nhiều mặt trong ảnh: chọn mặt lớn nhất, không reject.

---

## 8. Cấu hình .env

Nên đưa vào file .env:

```env
POSTGRES_HOST=
POSTGRES_PORT=
FACE_MATCH_THRESHOLD=0.25
ANTI_SPOOF_THRESHOLD=0.3
MAX_IMAGE_SIZE_MB=3
MINIO_ENDPOINT=
MINIO_ACCESS_KEY=
MINIO_SECRET_KEY=
MINIO_BUCKET_VERIFY=
MINIO_BUCKET_REGISTER=
MINIO_BUCKET_DRIVERS=
API_KEY=
```

Validate đầu vào: ảnh jpg/jpeg/png, không quá `MAX_IMAGE_SIZE_MB` (xem `AGENT.md`).

Không hard-code threshold trong code.

---

## 9. Docker Compose cần có

Services:

- app (CPU — `docker-compose.yml`)
- postgres (`pgvector/pgvector:pg16`)
- minio

Volume:

- postgres_data
- minio_data
- model_storage

Network:

- face_verify_network

Chi tiết inference device: xem `AGENT.md` (Inference Device).

---

## 10. Dockerfile cần đảm bảo

Docker image cần cài:

- Python runtime
- OpenCV dependencies
- PyTorch hoặc ONNXRuntime
- FastAPI
- Uvicorn
- SQLAlchemy
- psycopg2 / asyncpg
- numpy
- insightface hoặc package model tương ứng

Lưu ý:
- Inference CPU: ONNX `CPUExecutionProvider`.
- Warmup inference trước khi nhận request.
- Không SLA latency.

---

## 11. Các bước thực thi theo thứ tự

**Quy ước bước (Phase 2–10):** mỗi bước con có bốn trường — **Deliverable**, **Done when**, **Phụ thuộc**, **Không làm** — và **Trạng thái** (✅ / ⏳). Agent triển khai **một bước một lần** theo [`AGENT.md`](AGENT.md) → § Implement PLAN step. Prompt mẫu: `Task type: implement PLAN step` + `PLAN: Phase N — N.Y`.

**Trạng thái repo:** đánh dấu ✅ trong PLAN khi bước đã xong (cập nhật khi merge).

### Phase 1: Dựng API skeleton

- Tạo FastAPI project.
- Tạo endpoint GET /health.
- Tạo endpoint POST /verify giả lập (Response Format theo `AGENT.md`).
- Dựng Dockerfile (CPU — `python:3.11-slim`).
- Dựng docker-compose với PostgreSQL (CPU).
- Test service chạy được bằng Docker.

Kết quả cần đạt:
- docker compose up chạy thành công (CPU).
- Gọi GET /health trả ok.
- Gọi POST /verify nhận ảnh và trả mock response đúng format.

---

### Phase 2: Thiết kế database và logging

**Kết quả phase (cuối cùng):** mỗi lần gọi `/verify` có log trong PostgreSQL (kể cả thất bại); ảnh input lưu theo `request_id` (MinIO).

#### 2.1 Schema `drivers` (Alembic)

- **Deliverable:** `migrations/versions/0001_create_drivers.py` (+ `CREATE EXTENSION vector` nếu chưa có)
- **Done when:** `alembic upgrade head` tạo bảng `drivers`; `\d drivers` khớp [`docs/DATABASE.md`](docs/DATABASE.md)
- **Phụ thuộc:** Postgres healthy (`docker compose up -d postgres`)
- **Không làm:** ORM, repository, API, sửa `app/db/models.py`
- **Trạng thái:** ✅

#### 2.2 ORM `Driver`

- **Deliverable:** class `Driver` trong `app/db/models.py`
- **Done when:** unit test metadata ORM pass; không tạo migration mới
- **Phụ thuộc:** 2.1 (bảng `drivers` đã migrate)
- **Không làm:** `VerifyRequest`, `RegisterRequest`, repository
- **Trạng thái:** ✅

#### 2.3 Schema `verify_requests` (Alembic)

- **Deliverable:** `migrations/versions/0002_create_verify_requests.py`
- **Done when:** `alembic upgrade head`; `\d verify_requests` khớp spec
- **Phụ thuộc:** 2.1
- **Không làm:** ORM, `register_requests`, repository, API audit
- **Trạng thái:** ✅

#### 2.4 Schema `register_requests` (Alembic)

- **Deliverable:** `migrations/versions/0003_create_register_requests.py`
- **Done when:** `alembic upgrade head`; `\d register_requests` khớp spec
- **Phụ thuộc:** 2.1
- **Không làm:** ORM, repository, API audit
- **Trạng thái:** ✅

#### 2.5 ORM audit (`VerifyRequest`, `RegisterRequest`)

- **Deliverable:** hai class trong `app/db/models.py`; `ORM_MODELS` registry (tuỳ chọn)
- **Done when:** unit test metadata + `Base.metadata` có 3 bảng; không migration mới
- **Phụ thuộc:** 2.3, 2.4
- **Không làm:** repository, wire API
- **Trạng thái:** 

#### 2.6 `DriverRepository` và `VerifyRequestRepository`

- **Deliverable:** `app/db/repository.py` (hoặc package `app/db/repositories/`) — CRUD/insert tối thiểu
- **Done when:** unit test với mock session hoặc integration insert/select; chưa gọi từ API
- **Phụ thuộc:** 2.2, 2.5
- **Không làm:** `RegisterRequestRepository` (bước riêng nếu cần), background task, `/verify`
- **Trạng thái:** ✅

#### 2.7 Audit log `/verify` (background task)

- **Deliverable:** ghi `verify_requests` async sau response — mọi request, kể cả thất bại
- **Done when:** integration test hoặc manual: sau `POST /verify` có row trong `verify_requests`
- **Phụ thuộc:** 2.6, mock/real `/verify` handler
- **Không làm:** MinIO upload, `/drivers/register`
- **Trạng thái:** ✅

#### 2.8 Lưu ảnh verify qua `ImageStorageService` (background)

- **Deliverable:** upload MinIO khi không `INVALID_IMAGE`; object key vào audit
- **Done when:** ảnh input lưu theo `request_id`; bucket `MINIO_BUCKET_VERIFY`
- **Phụ thuộc:** 2.7
- **Không làm:** register flow, reference image drivers
- **Trạng thái:** ✅

---

### Phase 3: Tích hợp face detection

**Kết quả phase (cuối cùng):** API nhận ảnh thật, detect được mặt; không mặt → `NO_FACE_DETECTED`; audit ghi kết quả phù hợp.

#### 3.1 Load model detect tại startup

- **Deliverable:** load InsightFace detect (buffalo_l) trong lifespan; CPU; warmup dummy
- **Done when:** log startup có device; warmup xong trước request đầu
- **Phụ thuộc:** Phase 1 Docker; volume `model_storage`; [`docs/MODELS.md`](docs/MODELS.md)
- **Không làm:** FaceDetector service, wire `/verify`
- **Trạng thái:** ✅

#### 3.2 `FaceDetector` service

- **Deliverable:** `app/services/face_detector.py` — input numpy array; output bbox, landmarks, confidence
- **Done when:** unit test với ảnh fixture (mock model hoặc integration `@pytest.mark.dataset`)
- **Phụ thuộc:** 3.1
- **Không làm:** anti-spoof, alignment, API handler
- **Trạng thái:** ✅

#### 3.3 Chọn mặt lớn nhất + `NO_FACE_DETECTED`

- **Deliverable:** logic largest bbox; không reject multi-face ([`docs/DECISIONS.md`](docs/DECISIONS.md) ADR-4)
- **Done when:** test no-face → early exit code; multi-face → bbox lớn nhất được chọn
- **Phụ thuộc:** 3.2
- **Không làm:** anti-spoof, embedding
- **Trạng thái:** ✅

#### 3.4 Wire detect vào luồng `/verify` (stub orchestrator)

- **Deliverable:** gọi detect từ orchestrator stub; map `NO_FACE_DETECTED` response + audit field
- **Done when:** `POST /verify` ảnh không mặt trả đúng envelope; không còn mock-only path cho case no-face
- **Phụ thuộc:** 3.3; Phase 2.7 (audit) nếu ghi DB
- **Không làm:** anti-spoof, verify thật
- **Trạng thái:** ✅

---

### Phase 4: Tích hợp anti-spoofing

**Kết quả phase (cuối cùng):** ảnh live vs spoof cho `live_score` khác nhau; spoof → `SPOOF_DETECTED`, dừng pipeline.

#### 4.1 Load model anti-spoof tại startup

- **Deliverable:** load MiniFASNetV2; warmup; cùng pattern device như 3.1
- **Done when:** startup log; model sẵn sàng trên device đã chọn
- **Phụ thuộc:** 3.1 (pattern startup); `ANTI_SPOOF_MODEL_PATH`
- **Không làm:** AntiSpoofing service, wire pipeline
- **Trạng thái:** ✅

#### 4.2 `AntiSpoofing` service

- **Deliverable:** `app/services/anti_spoofing.py` — input face crop; output `live_score`
- **Done when:** unit/integration test với fixture live/spoof ([`docs/TESTING.md`](docs/TESTING.md))
- **Phụ thuộc:** 4.1
- **Không làm:** alignment, embedding
- **Trạng thái:** ✅

#### 4.3 Thứ tự pipeline + early exit spoof

- **Deliverable:** chạy sau detect, **trước** alignment; so `ANTI_SPOOF_THRESHOLD`
- **Done when:** spoof fixture → `SPOOF_DETECTED`; không align/embed sau spoof
- **Phụ thuộc:** 4.2, 3.3
- **Không làm:** FaceAlignment, embedding
- **Trạng thái:** ✅

#### 4.4 Wire anti-spoof + audit `live_score`

- **Deliverable:** orchestrator gọi anti-spoof; ghi `live_score` audit
- **Done when:** verify request thất bại spoof có score trong `verify_requests`
- **Phụ thuộc:** 4.3; Phase 2.7
- **Không làm:** embedding, FaceMatching
- **Trạng thái:** ✅

---

### Phase 5: Tích hợp face alignment và embedding

**Kết quả phase (cuối cùng):** một ảnh tài xế sinh embedding ổn định; có thể so cosine similarity.

#### 5.1 `FaceAlignmentService`

- **Deliverable:** `app/services/face_alignment.py` — aligned face từ bbox/landmarks
- **Done when:** unit test output shape/format cố định
- **Phụ thuộc:** 3.2 (landmarks)
- **Không làm:** embedding model load
- **Trạng thái:** ✅

#### 5.2 Load model embedding tại startup

- **Deliverable:** embedder buffalo_l; warmup
- **Done when:** startup sẵn sàng extract embedding
- **Phụ thuộc:** 3.1 (pattern)
- **Không làm:** FaceEmbedding service logic
- **Trạng thái:** ✅

#### 5.3 `FaceEmbedding` service + L2 normalize

- **Deliverable:** `app/services/face_embedding.py` — input aligned face; output `vector(512)` normalized
- **Done when:** vector L2 norm ≈ 1; dimension 512
- **Phụ thuộc:** 5.1, 5.2
- **Không làm:** FaceMatching, register API
- **Trạng thái:** ✅

#### 5.4 Kiểm tra embedding ổn định (fixture)

- **Deliverable:** test cùng identity hai ảnh → similarity cao; khác identity → thấp hơn
- **Done when:** pass case V-01/V-02 cơ bản trên fixture ([`docs/TESTING.md`](docs/TESTING.md))
- **Phụ thuộc:** 5.3
- **Không làm:** `/drivers/register`, `/verify` end-to-end
- **Trạng thái:** ✅

---

### Phase 6: Xây chức năng đăng ký ảnh gốc

**Kết quả phase (cuối cùng):** `POST /drivers/register` lưu embedding + reference; `DRIVER_ALREADY_EXISTS` khi trùng; mọi request có `register_requests`.

#### 6.1 Endpoint `POST /drivers/register` (skeleton)

- **Deliverable:** route + multipart validation (`driver_id`, `full_name`, `image`); auth `X-API-Key`
- **Done when:** contract [`docs/API.md`](docs/API.md); test 401/invalid image
- **Phụ thuộc:** Phase 1 app skeleton
- **Không làm:** AI pipeline, DB write
- **Trạng thái:** ✅

#### 6.2 Pre-check `DRIVER_ALREADY_EXISTS`

- **Deliverable:** `DriverRepository.exists(driver_id)` trước AI pipeline
- **Done when:** driver đã có → `DRIVER_ALREADY_EXISTS`, `processing_time_ms = 0`
- **Phụ thuộc:** Phase 2.6; 6.1
- **Không làm:** detect, embed
- **Trạng thái:** ✅

#### 6.3 `DriverRegistrationService` (AI pipeline)

- **Deliverable:** orchestrator detect → anti-spoof → align → embed ([`AGENT.md`](AGENT.md))
- **Done when:** ảnh live hợp lệ sinh embedding; early exit các mã lỗi AI
- **Phụ thuộc:** Phase 3–5; 6.2
- **Không làm:** sync DB persist, async audit
- **Trạng thái:** ✅

#### 6.4 Lưu đồng bộ: `drivers` + ảnh reference MinIO

- **Deliverable:** `DriverRepository.create` + `ImageStorageService` `{driver_id}/reference.jpg`
- **Done when:** register thành công có row `drivers` + object MinIO trước response
- **Phụ thuộc:** 6.3, Phase 2.6
- **Không làm:** async audit
- **Trạng thái:** ✅

#### 6.5 Audit async cho register

- **Deliverable:** `RegisterRequestRepository` + upload ảnh audit MinIO (không `INVALID_IMAGE`)
- **Done when:** mọi register có row `register_requests`; ảnh audit khi hợp lệ
- **Phụ thuộc:** 6.4; Phase 2 (`register_requests` schema)
- **Không làm:** `/verify`
- **Trạng thái:** ✅

---

### Phase 7: Hoàn thiện verify thật

**Kết quả phase (cuối cùng):** cùng tài xế → `verified`; khác người → `not_match`; spoof → `SPOOF_DETECTED`; audit đầy đủ.

#### 7.1 `FaceMatchingService`

- **Deliverable:** cosine similarity vs `FACE_MATCH_THRESHOLD` → `verified` / `not_match`
- **Done when:** unit test vector known pairs
- **Phụ thuộc:** Phase 5.3
- **Không làm:** orchestrator, API
- **Trạng thái:** ✅

#### 7.2 `FaceVerificationService` orchestrator

- **Deliverable:** full AI verify pipeline + load `reference_embedding` qua `DriverRepository`
- **Done when:** integration test genuine/impostor/spoof/driver-not-found
- **Phụ thuộc:** Phase 3–5, 7.1, Phase 2.6
- **Không làm:** thay mock route (bước 7.3)
- **Trạng thái:** ✅

#### 7.3 Wire `POST /verify` thật (thay mock)

- **Deliverable:** `app/api/verify.py` gọi orchestrator; bỏ mock D001/D999
- **Done when:** response theo pipeline thật; [`docs/API.md`](docs/API.md) contract giữ nguyên
- **Phụ thuộc:** 7.2
- **Không làm:** tối ưu latency Phase 9
- **Trạng thái:** ✅

#### 7.4 Audit verify hoàn chỉnh + `processing_time_ms`

- **Deliverable:** async `verify_requests` + MinIO; đo `processing_time_ms` orchestrator (không trả client)
- **Done when:** mọi verify có audit; pre-check fail → `processing_time_ms = 0`
- **Phụ thuộc:** 7.3; Phase 2.7, 2.8
- **Không làm:** benchmark Phase 8
- **Trạng thái:** ✅

---

### Phase 8: Test thực nghiệm

**Kết quả phase (cuối cùng):** bộ test tối thiểu pass; metric benchmark ghi nhận trên dataset nội bộ.

#### 8.1 Dataset / fixture ([`docs/TESTING.md`](docs/TESTING.md) §5)

- **Deliverable:** CFBD giải nén nguyên bản (`Stimuli/` + metadata); registry `data/manifest.csv` (model + path + role); smoke fixture `tests/fixtures/images/`; `.gitignore` PII
- **Done when:** ≥2 **model** CFBD trong manifest; genuine/impostor/spoof/no-face tối thiểu; docs khớp [`data/README.md`](data/README.md)
- **Phụ thuộc:** none
- **Không làm:** viết toàn bộ integration test (8.2)
- **Trạng thái:** ✅

#### 8.2 Integration / API test case bắt buộc

- **Deliverable:** test V-01–V-10, R-01–R-07, H-*, A-* theo [`docs/TESTING.md`](docs/TESTING.md)
- **Done when:** CI job `integration-api` pass (mock AI hoặc real tùy job)
- **Phụ thuộc:** Phase 7; 8.1
- **Không làm:** nightly benchmark bắt buộc trên mọi PR
- **Trạng thái:** ✅

#### 8.3 Benchmark accuracy & latency

- **Deliverable:** script/`tests/benchmark` trên `CFBD`; log FAR/FRR/BPCER
- **Done when:** kết quả khớp ngưỡng [`docs/MODELS.md`](docs/MODELS.md) §5 (hoặc ghi deviation)
- **Phụ thuộc:** Phase 7
- **Không làm:** tối ưu code Phase 9
- **Trạng thái:** ✅

---

### Phase 9: Tối ưu performance

**Kết quả phase (cuối cùng):** model load once; audit không block response; inference CPU.

#### 9.1 Xác nhận load-once + warmup (không load per request)

- **Deliverable:** review/fix singleton model lifecycle; test không reload giữa requests
- **Done when:** vi phạm [`AGENT.md`](AGENT.md) DO NOT "Never Load Models Per Request" = 0
- **Phụ thuộc:** Phase 3–5 startup
- **Không làm:** đổi threshold
- **Trạng thái:** ✅

#### 9.2 Profiling latency verify (CPU)

- **Deliverable:** đo từng bước + tổng trên CPU; báo cáo ngắn (không SLA)
- **Done when:** số liệu ghi nhận trên fixture chuẩn + stack Docker
- **Phụ thuộc:** Phase 7, 8.3
- **Không làm:** đổi kiến trúc orchestrator
- **Trạng thái:** ✅

#### 9.3 Giới hạn ảnh đầu vào + audit async

- **Deliverable:** enforce `MAX_IMAGE_SIZE_MB`; xác nhận audit async không trong budget latency
- **Done when:** oversize → `INVALID_IMAGE`; `processing_time_ms` không gồm audit I/O
- **Phụ thuộc:** Phase 2.7, 2.8
- **Không làm:** feature mới
- **Trạng thái:** ✅

---

### Phase 10: Chuẩn hóa production nội bộ

**Kết quả phase (cuối cùng):** vận hành nội bộ ổn định — config, log, migration, test, README, script vận hành.

#### 10.1 Config & logging

- **Deliverable:** `.env.example` đầy đủ; structured logging; `request_id` mọi response
- **Done when:** không secret hard-code; log trace được theo `request_id`
- **Phụ thuộc:** Phase 1+
- **Không làm:** `docs/OPERATIONS.md` đầy đủ
- **Trạng thái:** ✅

#### 10.2 Migration & test CI

- **Deliverable:** Alembic workflow documented; CI unit + integration-api
- **Done when:** `alembic upgrade head` trên compose; CI pass trên PR
- **Phụ thuộc:** Phase 2; 8.2
- **Không làm:** benchmark nightly bắt buộc trên mọi PR
- **Trạng thái:** ✅

#### 10.3 README & Run guide

- **Deliverable:** [`README.md`](README.md) §14; [`docs/RUN.md`](docs/RUN.md) registry đầy đủ MVP
- **Done when:** dev mới chạy stack từ README không cần hỏi thêm
- **Phụ thuộc:** Phase 1–7
- **Không làm:** `openapi.yaml`
- **Trạng thái:** ⏳ (một phần ✅)

#### 10.4 Script vận hành

- **Deliverable:** seed driver mẫu; backup Postgres; `docker compose` build sạch documented
- **Done when:** script chạy được trên staging nội bộ
- **Phụ thuộc:** Phase 6, 2
- **Không làm:** multi-region deploy
- **Trạng thái:** ✅

#### 10.5 Tài liệu go-live

- **Deliverable:** [`docs/SECURITY.md`](docs/SECURITY.md) draft; checklist MVP [`PLAN.md`](PLAN.md) §13
- **Done when:** security review nội bộ có thể sign-off
- **Phụ thuộc:** 10.1–10.4
- **Không làm:** `docs/OPERATIONS.md` production đầy đủ
- **Trạng thái:** ⏳

---

### Phase 11: Demo Web UI

**Kết quả phase:** trang đăng ký/đăng nhập user demo (`demo_users`) + form face tài xế; BFF giữ `X-API-Key`.

**Đặc tả:** [`docs/DEMO_UI.md`](docs/DEMO_UI.md) — ADR-5.

#### 11.1 Bảng `demo_users` + auth

- **Deliverable:** Alembic migration; `DemoUser` model; `POST/GET /demo/register`, `/demo/login` (form)
- **Done when:** đăng ký username mới; login đúng/sai password; password lưu bcrypt
- **Phụ thuộc:** Phase 2 (Postgres pattern)
- **Không làm:** JWT, session, OAuth
- **Trạng thái:** ✅

#### 11.2 UI demo face (`web/demo/`)

- **Deliverable:** trang `/demo` — form đăng ký / xác thực tài xế
- **Done when:** upload ảnh, hiển thị envelope JSON
- **Phụ thuộc:** 11.1
- **Không làm:** SPA, i18n
- **Trạng thái:** ✅

#### 11.3 BFF `/demo/api/*`

- **Deliverable:** proxy multipart → face API + `X-API-Key`
- **Done when:** gọi được `/verify`, `/drivers/register`; `DEMO_UI_ENABLED=false` → 404
- **Phụ thuộc:** Phase 6–7; 11.2
- **Trạng thái:** ✅

#### 11.4 Test demo flow

- **Deliverable:** test register/login user + BFF (TestClient)
- **Done when:** flow register user → login → BFF mock face API pass
- **Phụ thuộc:** 11.1–11.3
- **Trạng thái:** ✅

---

### Phase 12: Demo JWT + RBAC + dashboard

**Kết quả phase:** app demo cho **tài xế**: đăng ký **một lần** (tài khoản + ảnh tham chiếu face); sau login chỉ **xác thực** + xem lịch sử; admin seed enroll/verify đa `driver_id`; JWT Bearer; dashboard ảnh + check-in.

**Đặc tả:** [`docs/DEMO_UI.md`](docs/DEMO_UI.md); amend ADR-5 (signup gộp, **giữ** 2 bảng).

**Quyết định kiến trúc (đã chốt — review):**

| Quyết định | Chi tiết |
|------------|----------|
| **Giữ 2 bảng** | `demo_users` (auth web) + `drivers` (face pipeline) — **không** gộp `password` vào `drivers` |
| **Signup gộp (tài xế)** | Một request: `username` + `password` + `full_name` + ảnh → server tạo `demo_users` **và** enroll `drivers` (`driver_id` = `username`) |
| **Sau signup** | Trả JWT (hoặc auto-login); `/demo` user **chỉ** tab xác thực — **không** enroll lần 2 qua UI |
| **Face fail lúc signup** | Rollback `demo_users` nếu pipeline register thất bại (trừ username trùng → 409) |

**Quy tắc `driver_id` (giữ nguyên):**

| Role | `driver_id` | Nguồn |
|------|-------------|--------|
| **user** | **Trùng `demo_users.username`** | Nhập lúc signup; server gán — **không** field `driver_id` trên form user |
| **admin** (seed) | Tùy ý (vd. `D0001` CFBD) | Admin nhập `driver_id` trên form enroll/verify tại `/demo` |

**Giữ nguyên:** 1 user = 1 tài xế; JWT **Bearer**; admin seed; xem ảnh + `verify_requests`.

#### 12.1 Schema `demo_users` + seed admin

- **Deliverable:** migration `role` (`user` \| `admin`); optional `face_enrolled_at` hoặc kiểm tra qua `drivers.driver_id = username`; script/migration seed user `admin`
- **Done when:** `alembic upgrade head`; admin login được; user có `role=user`
- **Phụ thuộc:** Phase 11 (11.1)
- **Không làm:** đổi schema `drivers` / `verify_requests`
- **Trạng thái:** ✅

#### 12.2 JWT Bearer (login → token)

- **Deliverable:** `POST /demo/login` trả JSON `access_token`; verify JWT dependency; env `DEMO_JWT_SECRET`, `DEMO_JWT_EXPIRE_MINUTES`
- **Done when:** claims gồm `sub`, `username`, `role`; client gửi `Authorization: Bearer`; token hết hạn → 401
- **Phụ thuộc:** 12.1
- **Không làm:** refresh token, OAuth
- **Trạng thái:** ✅

#### 12.3 BFF — ràng buộc user / admin

- **Deliverable:** middleware/dependency trên `/demo/api/*`; user: `driver_id` = `username` từ JWT; `POST /demo/api/register` → **403**; verify chỉ khi đã enroll; admin: `driver_id` từ form
- **Done when:** chưa login → 401; user BFF register → 403; user verify `driver_id` khác username → 403; admin register/verify bất kỳ `driver_id`
- **Phụ thuộc:** 12.2; Phase 6–7
- **Trạng thái:** ✅

#### 12.4 UI — JWT, nav, theme (`web/demo/`)

- **Deliverable:** `login.js` / `app.js` lưu Bearer; redirect login nếu thiếu token; session + logout trong `brand`; nav công khai chỉ Đăng ký/Đăng nhập; theme sáng
- **Done when:** login JSON → `/demo`; BFF kèm Bearer; admin thấy field `driver_id` trên form
- **Phụ thuộc:** 12.2, 12.3
- **Trạng thái:** ✅ (signup gộp — xem 12.4b)

#### 12.4b Đăng ký tài xế gộp (signup orchestration)

- **Deliverable:** `POST /demo/api/signup` (multipart: `username`, `password`, `full_name`, `image`); service nội bộ: `demo_users` → `DriverRegistrationService` (`driver_id=username`); `web/demo/register.html` + `register.js` form đầy đủ; user `/demo` **ẩn** tab đăng ký tài xế / `POST /demo/api/register`
- **Done when:** signup thành công → JWT + redirect `/demo`; `drivers` + `demo_users` đồng bộ; `NO_FACE_DETECTED` → không còn row user; admin vẫn enroll qua BFF
- **Phụ thuộc:** 12.1–12.3; Phase 6 (`DriverRegistrationService`)
- **Không làm:** gộp bảng `demo_users` vào `drivers`; đổi schema `drivers` / `verify_requests`
- **Trạng thái:** ✅

#### 12.5 API đọc + presign ảnh (user + admin)

- **Deliverable:** mở rộng `GET /demo/api/me` (`enrolled`, `full_name`, presigned ref avatar); `GET /demo/api/me/verify-history` (filter `driver_id=username`); admin: `GET /demo/api/admin/drivers`, `GET /demo/api/admin/drivers/{driver_id}` + presign; TTL ngắn
- **Done when:** user xem ảnh ref + lịch sử verify **của username**; admin xem mọi tài xế + check-in
- **Phụ thuộc:** 12.2, 12.4b; MinIO §4.3 [`docs/RUN.md`](docs/RUN.md)
- **Trạng thái:** ✅

#### 12.6 UI dashboard (ảnh + check-in)

- **Deliverable:** `/demo` user: tab **chỉ xác thực** + panel lịch sử (thumbnail presign); `/demo/admin` (hoặc section admin): bảng tài xế + `verify_requests`
- **Done when:** user không thấy bước enroll tách; admin xem danh sách tài xế và từng lần verify
- **Phụ thuộc:** 12.5
- **Trạng thái:** ✅

#### 12.7 Test demo flow (signup + JWT)

- **Deliverable:** `tests/integration/test_demo_signup_flow.py` (hoặc mở rộng `test_demo_flow.py`)
- **Done when:** signup → JWT → `/demo` verify OK; signup face fail → không còn `demo_users`; user BFF register → 403/404; admin multi-driver pass; `test_demo_jwt_flow` cập nhật
- **Phụ thuộc:** 12.4b, 12.3
- **Trạng thái:** ✅

#### 12.8 Camera capture (demo UI)

- **Deliverable:** `web/demo/camera.js` dùng chung; trên `/demo` (register + verify) và *(tuỳ chọn)* `/demo/register`: nút **Chọn file** / **Chụp camera**; `getUserMedia` → live preview → `canvas` → JPEG `File` gán vào `input[name=image]`; dừng stream khi đổi tab/panel hoặc rời trang
- **Done when:** chụp → preview → submit qua BFF (`POST /demo/api/register` \| `/demo/api/verify` \| `/demo/api/signup`) thành công; từ chối quyền camera → thông báo rõ; đổi tab register↔verify hoặc page demo↔history → camera tắt (`track.stop()`); `tests/unit/test_demo_ui.py` assert markup + asset `camera.js`
- **Phụ thuộc:** 12.4 (form `/demo`); 12.4b nếu bật camera trên `/demo/register`
- **Không làm:** API backend mới; liveness server-side; refresh token; bắt buộc E2E Playwright trong CI
- **Ghi chú:** cần **secure context** (HTTPS hoặc `localhost`); ảnh gửi vẫn JPEG/PNG qua multipart — contract face API không đổi; QA thủ công mobile Safari — xem [`docs/DEMO_UI.md`](docs/DEMO_UI.md) §12
- **Trạng thái:** ✅

---

## 12. Thứ tự ưu tiên thực tế

Làm theo thứ tự này là hợp lý nhất:

1. Docker + FastAPI + PostgreSQL chạy được (CPU).
2. API /health, /verify mock chạy được.
3. Thiết kế database + repository.
4. Audit log async + lưu ảnh request (background task).
5. Tích hợp face detection.
6. Tích hợp anti-spoofing.
7. Tích hợp embedding.
8. Tạo API register driver.
9. Hoàn thiện verify thật.
10. Test với dữ liệu thật.
11. Tối ưu threshold.
12. Viết báo cáo kỹ thuật.
13. (Tùy chọn) Demo Web UI — Phase 11 ✅; Phase 12.1–12.8 ✅ (camera capture).

---

## 13. Definition of Done cho MVP

MVP được xem là hoàn thành khi (chi tiết: `AGENT.md`):

- Chạy được bằng docker compose up (CPU).
- Có PostgreSQL lưu audit log (kể cả request thất bại).
- Có API GET /health, POST /drivers/register, POST /verify.
- Có FaceVerificationService và DriverRegistrationService.
- Có lưu ảnh request (audit async) và ảnh gốc driver (register đồng bộ).
- AI verify pipeline: detect → largest face → anti-spoof → align → embed → load reference embedding → FaceMatching.
- Inference CPU; không SLA latency.
- Response format thống nhất (success, request_id, data, error).
- Có README hướng dẫn chạy.
- Có test case cơ bản và benchmark khi thêm model.

---

## 14. README cần có

README nên gồm:

- Mục tiêu service
- Kiến trúc pipeline (orchestrator + service con, tham chiếu `AGENT.md`)
- Inference chỉ CPU; không SLA latency
- Cách chạy Docker — [`docs/RUN.md`](docs/RUN.md)
- Cách cấu hình .env (thresholds)
- API /health, /drivers/register, /verify
- Response format và error codes
- Cấu trúc database
- Cách xem audit log
- Cách test bằng curl/Postman
- Các lỗi thường gặp
- Threshold hiện tại
- Giới hạn của phiên bản MVP

---

Tài liệu chuẩn implementation: `AGENT.md`. Nếu có mâu thuẫn giữa PLAN và AGENT, ưu tiên `AGENT.md`.