# Face Verification Service

Dịch vụ nội bộ xác minh khuôn mặt tài xế: đăng ký ảnh gốc + embedding, so khớp ảnh chụp realtime qua API HTTP. Stack chạy trên Docker Compose (FastAPI, PostgreSQL + pgvector, MinIO).

**Đặc tả chi tiết:** xem các tài liệu trong [`docs/`](docs/).

| Tài liệu | Nội dung |
|----------|----------|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Kiến trúc, pipeline, sơ đồ luồng |
| [`docs/API.md`](docs/API.md) | Contract HTTP, ví dụ request/response |
| [`docs/DATABASE.md`](docs/DATABASE.md) | Schema PostgreSQL, object key MinIO, **Alembic migration** |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | Docker, env, triển khai CPU-only |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | Quyết định kiến trúc (ADR) |
| [`docs/MODELS.md`](docs/MODELS.md) | Model AI, threshold, benchmark |
| [`docs/TESTING.md`](docs/TESTING.md) | Test case, tiêu chí pass/fail, dataset mẫu |
| [`docs/RUN.md`](docs/RUN.md) | **Runbook:** stack Docker, test, registry feature (canonical cho dev) |
| [`docs/DEMO_UI.md`](docs/DEMO_UI.md) | **Demo Web UI:** đăng ký/đăng nhập user demo, BFF face (ADR-5) |

---

## Trạng thái implement

Bảng dưới mô tả **code đã có trong repo** (cập nhật theo [`PLAN.md`](PLAN.md)). Các mục **Mục tiêu**, **Kiến trúc pipeline**, **API** bên dưới là **đặc tả MVP đích** — chi tiết contract: [`docs/API.md`](docs/API.md), [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

| Thành phần | Trạng thái | Ghi chú |
|------------|------------|---------|
| `GET /health` | ✅ Phase 1 | `device`: `cpu` (triển khai CPU-only) |
| `POST /verify` | ✅ Full pipeline (7.3) | Detect → anti-spoof → align → embed → match; `verified` / `not_match` / `SPOOF_DETECTED`; audit async (Phase 2.7–2.8, 4.4) |
| `POST /drivers/register` | ✅ Pipeline + persist + audit (6.1–6.5) | AI pipeline → sync `drivers` + reference MinIO; async `register_requests` + audit MinIO (không `INVALID_IMAGE`) |
| Docker Compose (`app`, `postgres`, `minio`) | ✅ Phase 1 | Image **CPU** mặc định — [`docs/RUN.md`](docs/RUN.md) §3 |
| Bảng `drivers` + Alembic | ✅ Phase 2 | `DriverRepository` |
| Bảng audit + repository | ✅ Phase 2 | `VerifyRequestRepository`, test integration |
| InsightFace load + `FaceDetector` (largest face) | ✅ Phase 3.1–3.3 | `detect_largest`, `NoFaceDetectedError`; wire `/verify` ✅ 3.4 |
| Anti-spoof (MiniFASNetV2, SFAS crop 2.7) | ✅ Phase 4 | Gate trước embed/match; `live_score` audit |
| `FaceAlignment` + `FaceEmbedding` + `FaceMatchingService` | ✅ Phase 5–7 | Wire vào `/verify` (7.3) và register |
| Embedding stability (CFBD V-01/V-02) | ✅ Phase 5.4 | Integration `-m dataset` |
| Demo Web UI (`/demo/*`) | ⏳ Chưa có | [`docs/DEMO_UI.md`](docs/DEMO_UI.md), Phase 11 |

Chạy stack và test: **[`docs/RUN.md`](docs/RUN.md)** (§3 stack, §5.3 integration, §5.5 full suite).

---

## Mục tiêu

- **Đăng ký** (`POST /drivers/register`) — lưu embedding gốc `vector(512)` và ảnh tham chiếu trên MinIO
- **Xác thực** (`POST /verify`) — so khớp cosine với embedding gốc, trả `verified` hoặc `not_match`
- **Audit** — PostgreSQL: ghi `verify_requests` / `register_requests` cho **mọi request** (bất đồng bộ sau response); MinIO: upload ảnh input chỉ khi **không bị** `INVALID_IMAGE` (kể cả `DRIVER_NOT_FOUND` / `DRIVER_ALREADY_EXISTS`)

---

## Kiến trúc pipeline

Monolith một container `app`: FastAPI gọi orchestrator, orchestrator điều phối các bước AI và repository.

| Endpoint | Orchestrator | Pipeline |
|----------|--------------|----------|
| `POST /verify` | `FaceVerificationService` | Detect → Anti-spoof → Align → Embed → load `reference_embedding` → **FaceMatching** |
| `POST /drivers/register` | `DriverRegistrationService` | Detect → Anti-spoof → Align → Embed (không load reference, không FaceMatching) |

- Orchestrator biết thứ tự bước và early exit; sub-service (`FaceDetector`, `AntiSpoofing`, `FaceAlignment`, `FaceEmbedding`) chỉ xử lý một bước.
- Sau detect: chọn **mặt có bounding box lớn nhất** (không reject multi-face).
- Register thành công: ghi `drivers` + upload ảnh reference **đồng bộ** trước response; audit PostgreSQL + ảnh input MinIO **bất đồng bộ** sau response (MinIO chỉ khi không `INVALID_IMAGE`).

Sơ đồ và data flow: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) §3–§8.

---

## Inference và latency

Hệ thống chạy **chỉ CPU** (ADR-1) — xem [`docs/RUN.md`](docs/RUN.md).

- Image Docker `python:3.11-slim`, ONNX `CPUExecutionProvider`
- Model load + warmup một lần tại startup (detect SCRFD, embedder ArcFace `w600k_r50`, MiniFASNetV2 anti-spoof)
- `GET /health` → `data.device: "cpu"`
- **Không có SLA latency** — đo trên CPU khi cần ([`docs/TESTING.md`](docs/TESTING.md) §4.3)

---

## Chạy nhanh (Docker)

Runbook đầy đủ (pytest, từng thành phần): **[`docs/RUN.md`](docs/RUN.md)**.

### Yêu cầu

- Docker Engine 24+, Docker Compose v2.3+
- Python 3.11+ venv (pytest trên host): `pip install -r requirements.txt -r requirements-dev.txt`

### Lần đầu

```bash
cd FaceVerificationService

cp .env.example .env

python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
python scripts/fetch_models.py          # InsightFace buffalo_l → models/insightface/buffalo_l

export DOCKER_BUILDKIT=1
COMPOSE_DEV="-f docker-compose.yml -f docker-compose.dev.yml"
docker compose $COMPOSE_DEV build app   # chi tiết docs/RUN.md §3.1
docker compose $COMPOSE_DEV up -d       # bind-mount models/ — không chỉ docker compose up -d
./scripts/init-minio.sh                 # bucket MinIO — docs/RUN.md §4.3
alembic upgrade head                    # hoặc: docker compose $COMPOSE_DEV exec app alembic upgrade head

curl http://localhost:8000/health       # kỳ vọng data.device: "cpu"
pytest tests/ -q -rs                    # 225 passed, 0 skipped khi stack đủ — docs/RUN.md §5.5
```

Model trong container: dev overlay mount `models/` từ repo (sau `fetch_models.py`). MinIO: `./scripts/init-minio.sh` trước register/verify HTTP. Production dùng volume `model_storage` — [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md). Smoke: `./scripts/docker-smoke.sh`.

### Cập nhật

```bash
COMPOSE_DEV="-f docker-compose.yml -f docker-compose.dev.yml"
docker compose down
docker compose $COMPOSE_DEV build app   # chỉ khi đổi Dockerfile / requirements.txt
docker compose $COMPOSE_DEV up -d
docker compose $COMPOSE_DEV exec app alembic upgrade head   # sau pull có revision migration mới
```

Dữ liệu Postgres và MinIO giữ trong volume — không mất khi recreate container. Chi tiết Alembic: [`docs/DATABASE.md`](docs/DATABASE.md) §Migration.

---

## Cấu hình `.env`

Copy từ `.env.example`. Không commit file `.env`. Inference **CPU-only** — không có biến GPU/CUDA.

`FACE_MATCH_THRESHOLD` / `ANTI_SPOOF_THRESHOLD` có trong `.env` (compose truyền vào container) — `/verify` và register đọc qua `Settings`.

### Thresholds (không hard-code trong code)

| Biến | Mô tả | Gợi ý |
|------|-------|-------|
| `FACE_MATCH_THRESHOLD` | Ngưỡng cosine similarity → `verified` | `0.25` |
| `ANTI_SPOOF_THRESHOLD` | Ngưỡng anti-spoofing | `0.3` |
| `MAX_IMAGE_SIZE_MB` | Giới hạn kích thước ảnh upload | `3` |

### API & storage

| Biến | Mô tả |
|------|-------|
| `API_KEY` | Secret cho header `X-API-Key` (`POST` endpoints) |
| `POSTGRES_*` | Kết nối PostgreSQL (`POSTGRES_HOST=postgres` trong compose) |
| `MINIO_ENDPOINT` | Host pytest: `http://localhost:9000`; trong container app: `http://minio:9000` |
| `MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY` | Credential MinIO |
| `INSIGHTFACE_BUFFALO_L_PATH` | Host/dev: `models/insightface/buffalo_l`; container: `/app/models/insightface/buffalo_l` |
| `ANTI_SPOOF_MODEL_PATH` | Weight MiniFASNetV2 (container/volume) `/app/models/anti_spoofing/2.7_80x80_MiniFASNetV2.pth` |
| `MINIO_BUCKET_VERIFY` | Bucket ảnh audit verify, ví dụ `verify-images` |
| `MINIO_BUCKET_REGISTER` | Bucket ảnh audit register, ví dụ `register-images` |
| `MINIO_BUCKET_DRIVERS` | Bucket ảnh reference driver, ví dụ `driver-avatars` |

Bảng đầy đủ: [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) §6.

---

## API

**Base URL (local):** `http://localhost:8000`

| Method | Path | Auth | Mô tả |
|--------|------|------|-------|
| `GET` | `/health` | Không | Liveness + `device` |
| `POST` | `/drivers/register` | `X-API-Key` | Đăng ký tài xế + ảnh gốc |
| `POST` | `/verify` | `X-API-Key` | Xác thực ảnh chụp |

- Content-Type: `multipart/form-data` cho hai endpoint `POST`.
- Ảnh cho phép: jpg, jpeg, png; ≤ `MAX_IMAGE_SIZE_MB`.

### Response format (chung)

```json
{
  "success": true,
  "request_id": "uuid",
  "data": {},
  "error": null
}
```

Lỗi nghiệp vụ (HTTP `200`, `success: false`):

```json
{
  "success": false,
  "request_id": "uuid",
  "data": {},
  "error": { "code": "ERROR_CODE", "message": "Human-readable message in English" }
}
```

- `processing_time_ms` do orchestrator đo — **chỉ ghi audit**, không có trong response body. Pre-check fail hoặc `INVALID_IMAGE`: **`0`**
- `not_match` là kết quả hợp lệ (`success: true`) — pipeline chạy xong nhưng không khớp embedding.

### Error codes

| Code | HTTP | Khi nào |
|------|------|---------|
| `UNAUTHORIZED` | 401 | Thiếu hoặc sai `X-API-Key` |
| `DRIVER_NOT_FOUND` | 200 | `driver_id` không tồn tại (`/verify`) |
| `DRIVER_ALREADY_EXISTS` | 200 | `driver_id` đã đăng ký (`/drivers/register`) |
| `NO_FACE_DETECTED` | 200 | Không detect được mặt |
| `SPOOF_DETECTED` | 200 | Anti-spoofing phát hiện giả mạo |
| `INVALID_IMAGE` | 200 | File không hợp lệ hoặc vượt `MAX_IMAGE_SIZE_MB` |
| `ALIGNMENT_FAILED` | 200 | Face alignment thất bại |
| `EMBEDDING_FAILED` | 200 | Sinh embedding thất bại |
| `DATABASE_ERROR` | 200 | Lỗi database |
| `INTERNAL_ERROR` | 200 | Lỗi không mong đợi |

Ví dụ curl và response: [`docs/API.md`](docs/API.md).

---

## Database (tóm tắt)

PostgreSQL 16 + pgvector. Ba bảng chính:

| Bảng | Mục đích |
|------|----------|
| `drivers` | Metadata tài xế + `reference_embedding vector(512)` + object key ảnh reference |
| `verify_requests` | Audit mọi `POST /verify` (async sau response) |
| `register_requests` | Audit mọi `POST /drivers/register` (async sau response) |

Audit **không** dùng foreign key tới `drivers` — cần ghi log khi `DRIVER_NOT_FOUND` hoặc register thất bại.

DDL, ER diagram, migration Alembic: [`docs/DATABASE.md`](docs/DATABASE.md) (§DDL = spec; §Migration = lệnh chạy).

---

## Xem audit log

### PostgreSQL

```bash
docker compose exec postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"
```

**Verify gần đây:**

```sql
SELECT request_id, driver_id, final_result, error_code,
       similarity_score, live_score, processing_time_ms, created_at
FROM verify_requests
ORDER BY created_at DESC
LIMIT 20;
```

**Register gần đây:**

```sql
SELECT request_id, driver_id, full_name, final_result, error_code,
       processing_time_ms, input_image_path, created_at
FROM register_requests
ORDER BY created_at DESC
LIMIT 20;
```

**Theo `driver_id`:**

```sql
SELECT * FROM verify_requests WHERE driver_id = 'D001' ORDER BY created_at DESC;
```

Audit ghi **bất đồng bộ** sau response — có thể trễ vài giây so với API response. Pattern: [`docs/DECISIONS.md`](docs/DECISIONS.md) ADR-2.

### Ảnh trên MinIO

- Console: `http://localhost:9001` (credential từ `.env`)
- Object key verify audit: `{yyyy}/{mm}/{dd}/{request_id}.jpg` (bucket `MINIO_BUCKET_VERIFY`)
- Object key register audit: `{yyyy}/{mm}/{dd}/{request_id}.jpg` (bucket `MINIO_BUCKET_REGISTER`)
- Ảnh reference driver: `{driver_id}/reference.jpg` (bucket `MINIO_BUCKET_DRIVERS`)

Chi tiết convention: [`docs/DATABASE.md`](docs/DATABASE.md) §Object key, [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) §7.

---

## Test bằng curl / Postman

### Health (không cần API key)

```bash
curl http://localhost:8000/health
```

### Đăng ký tài xế

```bash
curl -X POST http://localhost:8000/drivers/register \
  -H "X-API-Key: your-api-key" \
  -F "driver_id=D001" \
  -F "full_name=Nguyen Van A" \
  -F "image=@/path/to/reference.jpg"
```

### Xác thực

```bash
curl -X POST http://localhost:8000/verify \
  -H "X-API-Key: your-api-key" \
  -F "driver_id=D001" \
  -F "image=@/path/to/photo.jpg"
```

**Postman:** method `POST`, tab Body → `form-data`, thêm field `driver_id`, `full_name` (register), `image` (type File), header `X-API-Key`.

Luồng test gợi ý: `GET /health` → register thành công → verify cùng `driver_id` → kiểm tra `verify_requests` và bucket MinIO.

---

## Lỗi thường gặp

| Triệu chứng | Nguyên nhân / xử lý |
|-------------|---------------------|
| HTTP 401 `UNAUTHORIZED` | Sai hoặc thiếu `X-API-Key` — kiểm tra `API_KEY` trong `.env` |
| `/health` `device` ≠ `cpu` | Không mong đợi — service CPU-only (ADR-1); kiểm tra image/build cũ hoặc fork tùy chỉnh |
| App start chậm / request đầu chậm | Model warmup — `fetch_models.py` (host) hoặc mount `/app/models` (container) |
| MinIO connection refused | `MINIO_ENDPOINT=http://minio:9000` (trong container); host pytest: `http://localhost:9000` |
| Verify latency cao | Bình thường trên CPU — không có SLA latency |
| Audit chưa có ngay sau response | Bình thường — audit async; kiểm tra log app nếu thiếu lâu |
| `INVALID_IMAGE` | Định dạng không phải jpg/jpeg/png hoặc file &gt; `MAX_IMAGE_SIZE_MB` |
| Bucket not found | `./scripts/init-minio.sh` hoặc tạo bucket khớp `MINIO_BUCKET_*` — docs/RUN.md §4.3 |

Chi tiết troubleshooting: [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) §12.

---

## Threshold hiện tại

Giá trị mặc định gợi ý (điều chỉnh qua `.env`, không sửa code):

| Tham số | Biến env | Gợi ý |
|---------|----------|-------|
| Cosine similarity (verified) | `FACE_MATCH_THRESHOLD` | `0.25` |
| Anti-spoofing | `ANTI_SPOOF_THRESHOLD` | `0.3` |
| Kích thước ảnh tối đa | `MAX_IMAGE_SIZE_MB` | `3` MB |

Chi tiết benchmark và hiệu chỉnh: [`docs/MODELS.md`](docs/MODELS.md).

---

## Giới hạn phiên bản MVP

- **Monolith** — một container `app`, không message queue, không service tách riêng cho inference
- **Ảnh đầu vào** — chỉ jpg/jpeg/png; một ảnh mỗi request; chọn mặt lớn nhất (không có mã `MULTIPLE_FACES`)
- **Auth (face API)** — API key tĩnh (`X-API-Key`) cho `/verify`, `/drivers/register`
- **Auth (demo UI, tùy chọn)** — user `demo_users` (username/password); BFF face API — [`docs/DEMO_UI.md`](docs/DEMO_UI.md)
- **Latency** — CPU-only; không cam kết SLA
- **Audit** — ghi async; có thể trễ so với response; cần monitor/retry khi background task fail
- **OpenAPI** — `openapi.yaml` chưa có (contract trong [`docs/API.md`](docs/API.md))
- **Nội bộ** — triển khai Docker Compose; không mô tả HA/multi-node trong MVP
- **Metrics/dashboard** — chưa có (gợi ý theo dõi: verify latency, audit failure, MinIO upload error — xem [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) §10)

Quyết định kiến trúc đầy đủ: [`docs/DECISIONS.md`](docs/DECISIONS.md).
