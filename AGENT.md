# Project: Face Verification Service

## Tổng Quan (Overview)

Face Verification Service là hệ thống xác thực tài xế bằng khuôn mặt chạy hoàn toàn trên hạ tầng nội bộ.

Mục tiêu của hệ thống là xác minh ảnh chụp hiện tại của tài xế có thực sự thuộc về tài xế đã đăng ký hay không.

Pipeline xác thực:

1. Face Detection
2. Face Anti-Spoofing
3. Face Alignment
4. Face Embedding Extraction
5. Face Similarity Matching
6. Logging & Auditing

Hệ thống chạy inference **chỉ trên CPU** (ADR-1) — ONNX `CPUExecutionProvider`.

Không có SLA latency — đo benchmark trên CPU khi cần ([`docs/TESTING.md`](TESTING.md) §4.3).

Hệ thống được đóng gói hoàn toàn bằng Docker và sử dụng PostgreSQL để lưu trữ dữ liệu nghiệp vụ, lịch sử xác thực và metadata.

---

## Kiến Trúc (Architecture)

### Cấu Trúc Thư Mục (Directory Structure)

- `/app/api` - FastAPI endpoints
- `/app/services` - Các service xử lý AI và nghiệp vụ
- `/app/db` - Database models, repositories và session management
- `/app/schemas` - Request/Response schemas
- `/app/core` - Configuration, logging và startup lifecycle
- `/app/utils` - Các utility dùng chung
- `/models` - Toàn bộ model AI đã export
- Ảnh lưu trên MinIO/S3 (qua `ImageStorageService`), không lưu file ảnh trên local disk
- `/migrations` - Database migrations
- `/tests` - Unit tests và integration tests

### Key Patterns

#### 1. Single Responsibility Services

Mỗi bước trong pipeline phải được tách thành một service độc lập:

- FaceDetector
- AntiSpoofingService
- FaceAlignmentService
- FaceEmbeddingService
- FaceMatchingService
- ImageStorageService — upload/download ảnh trên MinIO/S3

Pipeline được điều phối bởi orchestrator:

- **FaceVerificationService** — điều phối **AI verify pipeline**: gọi các service theo thứ tự, early exit, đo `processing_time_ms` (ghi audit), trả kết quả client
- **DriverRegistrationService** — điều phối **AI register pipeline** (detect → anti-spoof → align → embed); lưu embedding + ảnh gốc + metadata **đồng bộ** qua `DriverRepository` và `ImageStorageService` khi thành công

**FaceMatching** (trong `docs/ARCHITECTURE.md`) là **tên bước** trong AI verify pipeline (cosine + threshold). Trong code, bước này do class **`FaceMatchingService`** implement — orchestrator gọi service con, không nhét logic match vào orchestrator.

Phân vai:

- **Service con** — mỗi class làm đúng một bước, không biết pipeline tổng thể
- **Orchestrator** — biết thứ tự AI verify / AI register pipeline, quyết định dừng sớm, không chứa logic inference AI

API endpoint chỉ gọi orchestrator tương ứng, không gọi trực tiếp từng service con và không viết logic pipeline trong endpoint.

---

#### 2. Model Loading Only Once

Model AI chỉ được load một lần khi ứng dụng khởi động.

Không được load model trong mỗi request.

Ví dụ:

- Load InsightFace pack **`buffalo_l`** tại startup (detect + align + embed — một path `/app/models/insightface/buffalo_l/`)
- Load anti-spoofing model tại startup (`/app/models/anti_spoofing/2.7_80x80_MiniFASNetV2.pth`)
- Chọn device tại startup: **`cpu`** (CPU-only — không CUDA)
- Warmup inference một lần sau khi load (dummy input) để tránh latency spike ở request đầu tiên
- Log device đang dùng (`cpu`) khi startup

Service chỉ sử dụng model đã được khởi tạo sẵn trên device đã chọn.

---

#### 3. Database Access Through Repository Layer

Mọi truy cập database phải đi qua Repository.

Không được thao tác SQL trực tiếp trong API hoặc Service.

Ví dụ:

- DriverRepository
- VerifyRequestRepository
- RegisterRequestRepository

---

#### 4. AI Verify Pipeline & AI Register Pipeline

Tham chiếu stakeholder doc: `docs/ARCHITECTURE.md` §8.

**Trước AI verify pipeline** (`POST /verify`): kiểm tra `driver_id` tồn tại qua `DriverRepository` — không tồn tại thì `DRIVER_NOT_FOUND`, dừng ngay (`processing_time_ms = 0`).

**AI verify pipeline** (`FaceVerificationService`):

Input Image
↓
Detect Faces → Largest Face Bbox
↓
Anti-Spoofing
↓
Face Alignment
↓
Embedding Extraction (normalize L2)
↓
Load `reference_embedding` qua `DriverRepository`
↓
FaceMatching (`FaceMatchingService` — cosine + threshold → `verified` / `not_match`)
↓
Return response (không gồm `processing_time_ms`)
↓
Save Audit Log PostgreSQL (mọi request) + upload ảnh MinIO (không bị `INVALID_IMAGE`) — async, xem Pattern 5

**Trước AI register pipeline** (`POST /drivers/register`): kiểm tra `driver_id` chưa đăng ký — đã có thì `DRIVER_ALREADY_EXISTS`, dừng ngay (`processing_time_ms = 0`).

**AI register pipeline** (`DriverRegistrationService`) — prefix vision giống verify, **không** load reference, **không** FaceMatching:

Input Image
↓
Detect Faces → Largest Face Bbox
↓
Anti-Spoofing
↓
Face Alignment
↓
Embedding Extraction (normalize L2)
↓
Save embedding + ảnh gốc + metadata (đồng bộ, khi thành công)
↓
Return response (không gồm `processing_time_ms`)
↓
Save Audit Log PostgreSQL (mọi request) + upload ảnh MinIO (không bị `INVALID_IMAGE`) — async, xem Pattern 5

Không được thay đổi thứ tự pipeline nếu chưa có lý do kỹ thuật rõ ràng.

Bước ghi audit do API/background task xử lý sau khi orchestrator trả kết quả — orchestrator không ghi audit DB trực tiếp.

---

#### 5. Audit First

**PostgreSQL:** mọi request phải được ghi vào `verify_requests` / `register_requests` — kể cả thất bại và `INVALID_IMAGE`.

**MinIO (ảnh input audit):** chỉ upload khi **không bị** `INVALID_IMAGE` — kể cả `DRIVER_NOT_FOUND`, `DRIVER_ALREADY_EXISTS`, lỗi pipeline.

**`/verify`** — bảng `verify_requests`, ghi **bất đồng bộ** sau response:

- Trả kết quả client ngay (response **không** có `processing_time_ms`)
- Background task: `VerifyRequestRepository` (mọi request) + `ImageStorageService` (không bị `INVALID_IMAGE`)
- `processing_time_ms` do orchestrator đo (detect → match); pre-check fail (`DRIVER_NOT_FOUND`, …) hoặc `INVALID_IMAGE`: **`0`** — chỉ ghi audit, **không** trả về client
- Background task fail → retry và log lỗi

**`/drivers/register`** — bảng `register_requests`, ghi **bất đồng bộ** sau response:

- Trả kết quả client ngay (response **không** có `processing_time_ms`)
- Background task: `RegisterRequestRepository` (mọi request) + `ImageStorageService` upload ảnh input (không bị `INVALID_IMAGE`)
- `processing_time_ms`: pre-check fail (`DRIVER_ALREADY_EXISTS`, …) hoặc `INVALID_IMAGE`: **`0`**
- Thành công: ghi `drivers` + ảnh reference (`{driver_id}/reference.jpg`) **đồng bộ** trước response (tách khỏi audit async)
- Background task fail → retry và log lỗi

---

## Coding Conventions

### Python

- Python 3.11+
- Tuân thủ PEP8
- Type hint bắt buộc
- Không sử dụng wildcard import
- Không sử dụng global mutable state
- Phải có comment bằng tiếng Anh tại các hàm và các logic code quan trọng
- Các sử lý exception và raise error sẽ có message là tiếng Anh

Ví dụ:

```python
from app.services.face_detector import FaceDetector
```

Không sử dụng:

```python
from app.services.face_detector import *
```

---

### Naming

Class:

```python
FaceDetector
FaceVerificationService
DriverRegistrationService
FaceEmbeddingService
DriverRepository
```

Function:

```python
extract_embedding()
verify_driver()
save_request_log()
```

Constant:

```python
FACE_MATCH_THRESHOLD
ANTI_SPOOF_THRESHOLD
```

---

### Dependency Injection

Service phải được inject thay vì khởi tạo lồng nhau.

Orchestrator nhận toàn bộ service con qua constructor:

Đúng:

```python
FaceVerificationService(
    detector=detector,
    anti_spoofing=anti_spoofing,
    face_alignment_service=face_alignment_service,
    face_embedding_service=face_embedding_service,
    face_matching_service=face_matching_service,
    driver_repository=driver_repository,
)

DriverRegistrationService(
    detector=detector,
    anti_spoofing=anti_spoofing,
    face_alignment_service=face_alignment_service,
    face_embedding_service=face_embedding_service,
    image_storage_service=image_storage_service,
    driver_repository=driver_repository,
)
```

Sai:

```python
class FaceVerificationService:
    def __init__(self):
        self.detector = FaceDetector()
        self.face_embedding_service = FaceEmbeddingService()
```

---

### Logging

Mọi exception phải được log.

Không được swallow exception.

Đúng:

```python
logger.exception("Embedding extraction failed")
raise
```

Sai:

```python
try:
    ...
except:
    pass
```

---

### Configuration

Toàn bộ cấu hình phải lấy từ biến môi trường.

Không hard-code giá trị.

Ví dụ:

```env
POSTGRES_HOST=
POSTGRES_PORT=
POSTGRES_USER=
POSTGRES_PASSWORD=
POSTGRES_DB=

FACE_MATCH_THRESHOLD=
ANTI_SPOOF_THRESHOLD=
MAX_IMAGE_SIZE_MB=3

MINIO_ENDPOINT=
MINIO_ACCESS_KEY=
MINIO_SECRET_KEY=
INSIGHTFACE_BUFFALO_L_PATH=/app/models/insightface/buffalo_l
ANTI_SPOOF_MODEL_PATH=/app/models/anti_spoofing/2.7_80x80_MiniFASNetV2.pth

MINIO_BUCKET_VERIFY=
MINIO_BUCKET_REGISTER=
MINIO_BUCKET_DRIVERS=

API_KEY=
```

---

## AI Model Standards

### Face Detection

Output tối thiểu:

- bounding box có diện tích lớn nhất
- confidence
- landmarks

Nếu không phát hiện ra gương mặt nào:
- báo lỗi NO_FACE_DETECTED
- không tiếp tục luồng xử lý

---

### Face Alignment

Mọi ảnh đưa vào embedding model phải được align.

Không đưa ảnh crop thô trực tiếp vào embedding model.

---

### Anti-Spoofing

Anti-spoofing phải được thực hiện trước face alignment và face matching.

Nếu spoof:

- dừng pipeline ngay lập tức
- không thực hiện alignment, không sinh embedding

---

### Face Embedding

Embedding phải được normalize.

Ví dụ:

```python
embedding = embedding / np.linalg.norm(embedding)
```

Không được so sánh embedding chưa normalize.

---

### FaceMatching (bước AI verify pipeline)

Bước cuối AI verify pipeline — implement bởi `FaceMatchingService`:

- Cosine similarity giữa embedding request và `reference_embedding` đã load
- So sánh `FACE_MATCH_THRESHOLD` → `verified` / `not_match`
- Không dùng model file; threshold qua environment variables — không hard-code

---

## API Standards

### Endpoints

| Method | Path | Orchestrator | Mô tả |
|--------|------|--------------|-------|
| `GET` | `/health` | — | Health check, trả trạng thái service |
| `POST` | `/verify` | `FaceVerificationService` | Xác thực khuôn mặt tài xế |
| `POST` | `/drivers/register` | `DriverRegistrationService` | Đăng ký ảnh gốc và embedding cho tài xế mới |

**POST /verify**

Input:
- `driver_id` (form field)
- `image` (file upload)

**POST /drivers/register**

Input:
- `driver_id` (form field)
- `full_name` (form field)
- `image` (file upload)

Mọi endpoint tuân thủ Response Format bên dưới.

`POST /verify` và `POST /drivers/register` yêu cầu header `X-API-Key` khớp `API_KEY` trong env. `GET /health` không yêu cầu auth.

**Demo Web UI** (tùy chọn): route `/demo/*` — user `demo_users`, BFF gọi face API kèm `X-API-Key`. Không JWT/session (MVP). [`docs/DEMO_UI.md`](docs/DEMO_UI.md).

---

### Response Format

Mọi endpoint phải trả về format thống nhất:

```json
{
  "success": true,
  "request_id": "...",
  "data": {},
  "error": null
}
```

Hoặc (mặc định):

```json
{
  "success": false,
  "request_id": "...",
  "data": {},
  "error": {
    "code": "...",
    "message": "..."
  }
}
```

Khi `success: false`: `data` là object với các field của endpoint — giá trị chưa có thì `null`. Chi tiết: `docs/API.md`.

`POST /verify` và `POST /drivers/register`: response **không** gồm `processing_time_ms` — field này chỉ ghi bảng audit (`verify_requests`, `register_requests`).

---

### Error Codes

Danh sách chuẩn:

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

Không sử dụng error message tự phát.

---

## Database Standards

### Drivers

Lưu:

- driver_id
- full_name
- reference_image_path (MinIO object key, không gồm bucket name)
- reference_embedding (`vector(512)`, pgvector)
- created_at
- updated_at

Không lưu embedding dưới dạng file.

Embedding phải được lưu trong PostgreSQL dạng `vector(512)` (extension pgvector, ArcFace 512-dim).

Bucket: verify audit → `MINIO_BUCKET_VERIFY`; register audit → `MINIO_BUCKET_REGISTER`; reference → `MINIO_BUCKET_DRIVERS`. DB chỉ lưu object key.

---

### Verify Requests

Mỗi request `/verify` phải lưu (async):

- request_id
- driver_id
- input_image_path (MinIO object key, không gồm bucket name)
- live_score
- similarity_score
- final_result
- error_code (null khi thành công)
- processing_time_ms (chỉ audit — không có trong HTTP response)
- created_at

### Register Requests

Mỗi request `/drivers/register` phải lưu (async):

- request_id
- driver_id
- full_name
- input_image_path (MinIO object key ảnh audit; upload khi không bị `INVALID_IMAGE` — pattern `{yyyy}/{mm}/{dd}/{request_id}.jpg`; null nếu `INVALID_IMAGE` hoặc upload fail)
- final_result (`registered` khi thành công, null khi thất bại)
- error_code (null khi thành công)
- processing_time_ms (chỉ audit — không có trong HTTP response)
- created_at

---

## Docker Standards

### Required Services

docker-compose phải bao gồm:

- app
- postgres
- minio

Tương lai có thể mở rộng:

- redis
- monitoring

---

### Persistent Volumes

Bắt buộc mount volume cho:

- PostgreSQL data
- MinIO data
- Model files

Không lưu dữ liệu quan trọng trong container filesystem.

---

### Inference device (CPU only)

- CPU-only (ADR-1) — không biến env GPU/CUDA; image `python:3.11-slim`
- `GET /health` → `data.device: "cpu"`

---

## DO NOT

### Never Load Models Per Request

Sai:

```python
def verify():
    model = load_model()
```

Đúng:

```python
# startup lifecycle — buffalo_l: một pack cho detect + align + embed
buffalo_l_path = settings.insightface_buffalo_l_path  # /app/models/insightface/buffalo_l
detector = FaceDetector(model_path=buffalo_l_path)
anti_spoofing = AntiSpoofingService(model_path=settings.anti_spoof_model_path)
face_alignment_service = FaceAlignmentService(model_path=buffalo_l_path)
face_embedding_service = FaceEmbeddingService(model_path=buffalo_l_path)
face_matching_service = FaceMatchingService(threshold=settings.face_match_threshold)

face_verification_service = FaceVerificationService(
    detector=detector,
    anti_spoofing=anti_spoofing,
    face_alignment_service=face_alignment_service,
    face_embedding_service=face_embedding_service,
    face_matching_service=face_matching_service,
    driver_repository=driver_repository,
)

driver_registration_service = DriverRegistrationService(
    detector=detector,
    anti_spoofing=anti_spoofing,
    face_alignment_service=face_alignment_service,
    face_embedding_service=face_embedding_service,
    image_storage_service=image_storage_service,
    driver_repository=driver_repository,
)

# request handler
def verify(driver_id, image):
    result = face_verification_service.verify(driver_id, image)
    background_tasks.add_task(save_audit_log, result)
    return format_response(result)
```

---

### Never Skip Anti-Spoofing

Không được cho phép bypass anti-spoofing trong cả pipeline xác thực và pipeline đăng ký.

---

### Never Hard-Code Thresholds

Sai:

```python
if similarity > 0.55:
```

Đúng:

```python
if similarity > settings.face_match_threshold:
```

---

### Never Trust Client Input

Luôn validate:

- file type
- file size (≤ `MAX_IMAGE_SIZE_MB`)
- image format: jpg, jpeg, png
- driver_id

---

### Never Store Secrets In Code

Không commit:

- database password
- API key
- model license key

Sử dụng environment variables.

---

## Common Tasks

### Adding A New AI Model

1. Export model sang ONNX hoặc TorchScript
2. Đặt model trong `/models`
3. Tạo service wrapper mới
4. Đăng ký tại startup lifecycle
5. Thêm benchmark test

---

### Adding A New Endpoint

1. Tạo schema request/response
2. Tạo endpoint trong `/app/api`
3. Đăng ký endpoint vào router
4. Endpoint gọi orchestrator hoặc service nghiệp vụ tương ứng (không viết logic pipeline trong endpoint)
5. Thêm logging
6. Viết unit test

---

### Registering A New Driver

1. API nhận `driver_id`, `full_name`, ảnh gốc; validate input
2. Kiểm tra `driver_id` chưa đăng ký — đã có thì `DRIVER_ALREADY_EXISTS` (`processing_time_ms = 0`), dừng pipeline
3. Gọi `DriverRegistrationService.register()` — **AI register pipeline**
4. Lưu đồng bộ khi thành công: embedding + metadata qua `DriverRepository`; ảnh gốc qua `ImageStorageService`
5. Trả kết quả cho client (không gồm `processing_time_ms`)
6. Background task: `RegisterRequestRepository` (mọi request) + `ImageStorageService` upload ảnh audit MinIO (không bị `INVALID_IMAGE`)

---

### Verification Flow

1. API nhận ảnh + `driver_id`; validate input
2. Kiểm tra `driver_id` tồn tại — không có thì `DRIVER_NOT_FOUND` (`processing_time_ms = 0`), dừng pipeline
3. Gọi `FaceVerificationService.verify()` — **AI verify pipeline** (detect → anti-spoof → align → embed → load `reference_embedding` qua `DriverRepository` → `FaceMatchingService`)
4. Trả kết quả cho client (không gồm `processing_time_ms`)
5. Background task: `VerifyRequestRepository` (mọi request) + `ImageStorageService` upload ảnh audit MinIO (không bị `INVALID_IMAGE`; kể cả `DRIVER_NOT_FOUND`)

---

## Performance Targets

### CPU (triển khai duy nhất)

- Không có SLA latency
- Chức năng verify/register phải hoạt động đúng
- Log rõ `device=cpu` tại startup và `/health`
- Benchmark latency trên CPU khi cần ([`docs/TESTING.md`](docs/TESTING.md) §4.3) — không cam kết SLA

### Chung

- Model được warmup tại startup trước khi nhận request
- Benchmark đo trên ảnh đầu vào chuẩn (ví dụ 640x480 hoặc 1280x720)
- Audit (`verify_requests`, `register_requests`) chạy bất đồng bộ sau response (Pattern 5); `processing_time_ms` chỉ ghi audit, không trả client

---

## Definition Of Done

Agent xác định **loại task** từ prompt, áp **DoD chung** + **DoD theo loại** tương ứng. Prompt có `Task type:` hoặc `Done when:` thì ưu tiên override checklist loại task.

**Triển khai theo `PLAN.md`:** dòng PLAN được cite (vd. `@PLAN.md:370`, `PLAN §Phase 2 — 2.3`) = **phạm vi tối đa**. Dùng `Task type: implement PLAN step` (hoặc `implement` + `PLAN:` trong prompt). Không implement bullet PLAN kế tiếp trừ khi user yêu cầu rõ.

### DoD chung (mọi task)

- Scope đúng yêu cầu — không over-engineer, không sửa code/tài liệu không liên quan
- Tuân thủ convention trong `AGENT.md` (naming, DI, repository, pipeline, error codes)
- Không làm ảnh hưởng pipeline xác thực / đăng ký hiện tại (trừ khi task yêu cầu thay đổi có chủ đích)
- Verify được kết quả (chạy test, lệnh, hoặc mô tả bước reproduce — tùy loại task)
- Cập nhật tài liệu **khi** task đụng contract API, schema DB, env, model, hoặc hành vi pipeline
- **Hướng dẫn chạy:** khi task implement/fix/setup chạm code có thể chạy thử — kèm **Run instructions** trong response (theo template § Hướng dẫn chạy) và **cập nhật bảng cumulative** trong [`docs/RUN.md`](docs/RUN.md) *(xem ngoại lệ § Implement PLAN step)*

### DoD theo loại task

| Loại task | Done khi |
|-----------|----------|
| **Implement PLAN step** | DoD chung + **đúng Deliverable / Done when của bullet PLAN được cite** + test **tối thiểu** cho deliverable đó (unit hoặc lệnh verify — không full stack trừ khi bullet yêu cầu) + **không** implement bullet PLAN kế tiếp + Run instructions **ngắn** (lệnh verify bước này); [`docs/RUN.md`](docs/RUN.md): **tối đa một dòng registry** hoặc sửa dòng có sẵn — **không** thêm section Run dài nếu bullet không user-facing |
| **Implement feature** | DoD chung + type hints + logging + xử lý exception + unit test + chạy được trong Docker + Run instructions + cập nhật [`docs/RUN.md`](docs/RUN.md) + test liên quan pass *(dùng khi **không** cite một bullet PLAN cụ thể — feature end-to-end)* |
| **Viết / sửa tài liệu** | DoD chung + khớp spec hiện có (`docs/`, `AGENT.md`) + cross-link đúng + không mâu thuẫn tài liệu khác *(không bắt Run instructions trừ khi thêm ví dụ curl/API)* |
| **Fix bug** | DoD chung + reproduce được lỗi + fix diff tối thiểu + test regression pass + Run instructions (lệnh reproduce + verify fix) + cập nhật [`docs/RUN.md`](docs/RUN.md) nếu đổi cách chạy |
| **Refactor** | DoD chung + hành vi không đổi + test hiện có pass + diff tập trung + cập nhật [`docs/RUN.md`](docs/RUN.md) nếu đổi lệnh chạy/test |
| **Setup / DevOps** | DoD chung + chạy được theo `README.md` / `docs/DEPLOYMENT.md` + không hard-code secret + Run instructions (deploy/smoke) + cập nhật [`docs/RUN.md`](docs/RUN.md) |
| **Thêm / đổi model AI** | DoD implement feature + benchmark accuracy/latency + cập nhật `docs/MODELS.md` + Run instructions (warmup/benchmark) + cập nhật [`docs/RUN.md`](docs/RUN.md) |
| **Review / trả lời / giải thích** | Trả lời đủ câu hỏi; **không** sửa code trừ khi user yêu cầu; **không** bắt Run instructions |

### Implement PLAN step — quy tắc phạm vi

Áp dụng khi prompt cite **`PLAN.md`** (một bullet hoặc số bước, vd. `Phase 2 — 2.1`).

| Mục | PLAN step | Implement feature (full) |
|-----|-----------|---------------------------|
| Phạm vi | Chỉ **Deliverable** trong bullet đó | Toàn bộ feature / slice dọc |
| ORM vs migration | Làm **một** nếu bullet chỉ nói bảng **hoặc** model — không gộp trừ bullet ghi cả hai | Có thể gộp |
| Test | Test file/module **vừa thêm/sửa**; integration DB chỉ khi bullet là schema | Test end-to-end theo feature |
| Docker / compose | Chỉ khi bullet đụng Dockerfile / compose | Thường bắt buộc |
| `docs/RUN.md` | Một dòng registry hoặc bỏ qua nếu chỉ migration nội bộ | Section Run + registry |
| `README.md` trạng thái implement | Chỉ khi user-facing hoặc bullet yêu cầu | Cập nhật khi feature lộ ra ngoài |

**Phụ thuộc kỹ thuật:** nếu bullet cần Postgres/migration trước đó đã có — **dùng** phụ thuộc, **không** re-implement bullet cũ (vd. bước 2.4 ORM không tạo lại migration 2.1).

### Hướng dẫn chạy

Setup môi trường toàn cục (venv, Docker, env): [`README.md`](README.md), [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

**Registry cumulative** (feature / endpoint đã implement): [`docs/RUN.md`](docs/RUN.md) — Agent **thêm hoặc sửa một dòng** mỗi khi hoàn thành task implement/fix/setup liên quan.

**Run instructions** — Agent điền trong response (hoặc PR) khi hoàn thành task; **không** chép từng task vào `AGENT.md`:

```markdown
## Run — <tên feature / task>

### Yêu cầu
- Python 3.11+ hoặc Docker (tùy task)
- `.env` (copy từ `.env.example`) nếu cần Postgres/MinIO/API key

### Cài đặt (lần đầu, local)
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-dev.txt   # nếu có test

### Chạy thành phần
| Thành phần | Lệnh | Kỳ vọng |
|------------|------|---------|
| App (local) | `uvicorn app.main:app --reload --host 0.0.0.0 --port 8000` | startup log device |
| App (Docker) | `docker compose up -d --build` | services healthy |
| `<endpoint/feature>` | `curl ...` | mô tả response ngắn |

### Chạy test liên quan
| Phạm vi | Lệnh |
|---------|------|
| Unit | `pytest tests/unit/test_<x>.py -q` |
| Integration | `pytest tests/integration/... -q` |
| Toàn bộ | `pytest tests/ -q` |
```

Bảng registry trong [`docs/RUN.md`](docs/RUN.md) giữ **một dòng tóm tắt** mỗi feature; chi tiết lệnh có thể link tới section Run trong file đó hoặc PR.

### Cách yêu cầu Agent trong từng message

Thêm một hoặc hai dòng vào prompt để siết phạm vi:

```
Task type: implement PLAN step
PLAN: Phase 2 — 2.1 (schema drivers)
Done when: alembic upgrade head tạo bảng drivers
Không sửa: app/db/models.py, repository, API
```

```
Task type: docs
```

```
Task type: bugfix
Done when: curl POST /verify trả verified với fixture driver D001
```

| Gợi ý trong prompt | Tác dụng |
|--------------------|----------|
| `Task type: implement PLAN step` | Khóa phạm vi theo bullet [`PLAN.md`](PLAN.md) — xem § Implement PLAN step |
| `PLAN: Phase X — Y.Y` hoặc `@PLAN.md:line` | Bullet cụ thể; Agent không làm bước kế tiếp |
| `Task type: feature` \| `docs` \| `bugfix` \| `refactor` \| `devops` \| `review` | Agent chọn checklist § DoD theo loại task |
| `Done when: ...` | Tiêu chí hoàn thành cụ thể cho task này; override mục không áp dụng trong bảng loại task |
| `Không sửa: ...` | Giới hạn file/phạm vi — Agent không diff ngoài phạm vi |
| `Done when: ...; kèm Run instructions` | Bắt Agent trả lệnh chạy + cập nhật [`docs/RUN.md`](docs/RUN.md) |

Không ghi Run instructions từng task lẻ vào `AGENT.md`; task cụ thể nằm trong response, PR, hoặc [`docs/RUN.md`](docs/RUN.md).