# Deployment Specification

Tài liệu triển khai hạ tầng cho **Face Verification Service**.

**Tham chiếu:** `AGENT.md` (Docker Standards, Configuration), `docs/DATABASE.md`, `docs/DECISIONS.md`, `docs/MODELS.md`, `.env.example`.

---

## 1. Tổng Quan

Hệ thống chạy hoàn toàn trên Docker Compose với các thành phần:

| Service | Vai trò |
|---------|---------|
| `app` | FastAPI — face verification API, inference **CPU** |
| `postgres` | PostgreSQL — metadata, embedding, audit log |
| `minio` | Object storage — ảnh verify và ảnh gốc driver |

```
                    ┌─────────────┐
  Client ──────────►│     app     │──────► CPU (ONNX Runtime)
                    │  (FastAPI)  │
                    └──────┬──────┘
                           │
              ┌────────────┼────────────┐
              ▼            ▼            ▼
        ┌──────────┐ ┌──────────┐ ┌──────────┐
        │ postgres │ │  minio   │ │  models  │
        │          │ │ (images) │ │ (volume) │
        └──────────┘ └──────────┘ └──────────┘
```

---

## 2. Yêu Cầu Phần Cứng

### Bắt buộc (mọi môi trường)

| Thành phần | Yêu cầu tối thiểu | Khuyến nghị |
|------------|------------------|-------------|
| RAM | 8 GB | 16 GB+ |
| CPU | 4 cores | 8 cores |
| Disk | 20 GB free | 50 GB+ (models + MinIO + Postgres) |

### Inference device

Hệ thống chạy **chỉ CPU** (ADR-1) — image `python:3.11-slim`, ONNX `CPUExecutionProvider`.

- Không cần NVIDIA driver / CUDA / Container Toolkit
- Không có SLA latency — đo trên CPU khi cần ([`docs/TESTING.md`](TESTING.md) §4.3)
- Model warmup tại startup trước khi nhận request

Runbook: [`docs/RUN.md`](RUN.md).

---

## 3. Yêu Cầu Phần Mềm

Trên host (máy chạy Docker):

- Docker Engine 24+
- Docker Compose v2.3+
- Python 3.11+ venv (pytest trên host): xem [`docs/RUN.md`](RUN.md) §2

---

## 4. Docker Compose

### 4.1 Services

| Service | Image gợi ý | Port (host) |
|---------|-------------|-------------|
| `app` | Build từ `Dockerfile` | `8000` |
| `postgres` | `pgvector/pgvector:pg16` | `5432` (chỉ internal) |
| `minio` | `minio/minio:latest` | `9000` (API), `9001` (Console) |
| `adminer` | `adminer:4` (overlay `docker-compose.admin.yml`, profile `admin`) | `8080` (dev — Postgres UI) |

### 4.2 Volumes

| Volume | Mount vào | Mục đích |
|--------|-----------|----------|
| `postgres_data` | `/var/lib/postgresql/data` | Dữ liệu PostgreSQL |
| `minio_data` | `/data` | Object storage MinIO |
| `model_storage` | `/app/models` (trong `app`) | Model AI đã export |

Không lưu dữ liệu quan trọng trong container filesystem — dùng volume.

### 4.3 Network

Tất cả service trong network `face_verify_network` (bridge).

### 4.4 `docker-compose.yml`

File chính tại root repo: `docker-compose.yml` (image **CPU**). Overlay dev: `docker-compose.admin.yml` (Adminer, profile `admin`) — [`docs/RUN.md`](RUN.md) §4.2.

- Postgres: `pgvector/pgvector:pg16`
- App env: MinIO, thresholds (không có cấu hình GPU)
- MinIO healthcheck: `mc ready local`
- Chạy: `docker compose up -d --build` — xem [`docs/RUN.md`](RUN.md) §3

**Bắt buộc:** copy `.env.example` → `.env` trước lần chạy đầu. Compose đọc `.env` cho `API_KEY`, `POSTGRES_*`, `MINIO_*`, … — thiếu file hoặc biến rỗng (vd. `API_KEY`, `MINIO_ENDPOINT` trên host pytest) gây lỗi auth / integration skip.

---

## 5. Model storage (volume)

Model AI nằm trên volume Docker `model_storage` → mount `/app/models` trong container `app` (chi tiết mount: §4.2).

| Môi trường | Cách có model |
|------------|----------------|
| **Host / pytest** | `python scripts/fetch_models.py` → `models/insightface/buffalo_l` — xem [`models/README.md`](../models/README.md) |
| **Docker production** | Copy/fetch vào volume `model_storage` (InsightFace pack + anti-spoof `.pth`) |
| **Docker dev** | Bind-mount repo (overlay dev) — xem [`docs/RUN.md`](RUN.md) §4.6 |

Biến env đường dẫn: §6.4 (`INSIGHTFACE_BUFFALO_L_PATH`, `ANTI_SPOOF_MODEL_PATH`). Warmup startup: [`docs/MODELS.md`](MODELS.md) §6.

---

## 6. Biến Môi Trường

Copy `.env.example` thành `.env` và điền giá trị (bắt buộc trước `docker compose up` — §4.4):

```bash
cp .env.example .env
```

### 6.1 PostgreSQL

| Biến | Mô tả | Ví dụ |
|------|-------|-------|
| `POSTGRES_HOST` | Hostname Postgres (trong compose: `postgres`) | `postgres` |
| `POSTGRES_PORT` | Port Postgres | `5432` |
| `POSTGRES_USER` | Username | `faceverify` |
| `POSTGRES_PASSWORD` | Password | *(secret)* |
| `POSTGRES_DB` | Database name | `faceverify_db` |

### 6.2 Thresholds

| Biến | Mô tả | Ví dụ |
|------|-------|-------|
| `FACE_MATCH_THRESHOLD` | Ngưỡng cosine similarity để xác thực | `0.25` |
| `ANTI_SPOOF_THRESHOLD` | Ngưỡng anti-spoofing (`live_score` ≥ ngưỡng → live) | `0.3` |
| `MAX_IMAGE_SIZE_MB` | Giới hạn kích thước ảnh upload | `3` |

Không hard-code threshold trong code. **Hiện tại:** `Settings` đọc `MAX_IMAGE_SIZE_MB`, `ANTI_SPOOF_THRESHOLD`, `FACE_MATCH_THRESHOLD` (`.env` / compose); orchestrator verify chưa wire `FaceMatchingService` (Phase 7.2+).

### 6.3 API

| Biến | Mô tả | Ví dụ |
|------|-------|-------|
| `API_KEY` | Secret cho header `X-API-Key` (`POST /verify`, `POST /drivers/register`) | *(secret)* |

`GET /health` không yêu cầu `X-API-Key`.

### 6.4 Model paths

| Biến | Mô tả | Ví dụ |
|------|-------|-------|
| `INSIGHTFACE_BUFFALO_L_PATH` | Pack ONNX detect + align + embed | `/app/models/insightface/buffalo_l` |
| `ANTI_SPOOF_MODEL_PATH` | Weight MiniFASNetV2 | `/app/models/anti_spoofing/2.7_80x80_MiniFASNetV2.pth` |

Chi tiết model: `docs/MODELS.md`.

### 6.5 Inference device

Inference **CPU-only** (ADR-1) — không có biến env GPU/CUDA. App log `device=cpu` tại startup. `GET /health` → `data.device: "cpu"`.

### 6.6 Demo Web UI (tùy chọn)

Chỉ khi bật demo browser — [`docs/DEMO_UI.md`](DEMO_UI.md), ADR-5.

| Biến | Mô tả | Ví dụ |
|------|-------|-------|
| `DEMO_UI_ENABLED` | Bật route `/demo/*` và bảng `demo_users` | `false` |

**⏳ Chưa wired:** biến có trong `.env.example`; code Phase 11 mới đọc — hiện không có trong `Settings`.

User demo (username/password) lưu PostgreSQL — không dùng biến env cố định.

### 6.7 MinIO

| Biến | Mô tả | Ví dụ |
|------|-------|-------|
| `MINIO_ENDPOINT` | URL API MinIO (internal) | `http://minio:9000` |
| `MINIO_ACCESS_KEY` | Access key (= `MINIO_ROOT_USER`) | `minioadmin` |
| `MINIO_SECRET_KEY` | Secret key (= `MINIO_ROOT_PASSWORD`) | *(secret)* |
| `MINIO_BUCKET_VERIFY` | Bucket ảnh audit `/verify` | `verify-images` |
| `MINIO_BUCKET_REGISTER` | Bucket ảnh audit `/drivers/register` | `register-images` |
| `MINIO_BUCKET_DRIVERS` | Bucket ảnh reference driver (thành công) | `driver-avatars` |

### 6.8 Dataset benchmark (tuỳ chọn)

| Biến | Mô tả | Ví dụ |
|------|-------|-------|
| `DATASET_CFBD_PATH` | Root bản giải nén CFBD (ảnh trong `Stimuli/`) cho pytest `-m dataset` | `data/CFBD` |

Chỉ cần trên host dev khi chạy integration AI — xem [`data/README.md`](../data/README.md). **Không** đọc qua `Settings`; test đọc trực tiếp từ env.

---

## 7. MinIO

### 7.1 Bucket

Tạo ba bucket khi khởi động lần đầu (qua MinIO Console hoặc `mc`):

| Bucket | Mục đích |
|--------|----------|
| `verify-images` | Ảnh audit `/verify` |
| `register-images` | Ảnh audit `/drivers/register` |
| `driver-avatars` | Ảnh reference driver (register thành công) |

Giá trị bucket phải khớp `MINIO_BUCKET_VERIFY`, `MINIO_BUCKET_REGISTER`, `MINIO_BUCKET_DRIVERS` trong `.env`.

### 7.2 Object path convention

`ImageStorageService` lưu object path vào database — không lưu file local.

**Bucket `verify-images`** — object key lưu DB (không gồm bucket name):

```
{yyyy}/{mm}/{dd}/{request_id}.jpg
```

Ví dụ: `2026/06/08/a1b2c3d4-....jpg`

**Bucket `register-images`** — object key lưu DB (không gồm bucket name):

Ảnh audit register (async, không `INVALID_IMAGE`) — field `register_requests.input_image_path`:

```
{yyyy}/{mm}/{dd}/{request_id}.jpg
```

Ví dụ: `2026/06/08/a1b2c3d4-....jpg`

**Bucket `driver-avatars`** — object key lưu DB (không gồm bucket name):

Ảnh reference (chỉ khi register thành công, sync) — field `drivers.reference_image_path`:

```
{driver_id}/reference.jpg
```

Ví dụ: `D001/reference.jpg`

`ImageStorageService` upload vào bucket từ env; DB chỉ lưu object key.

### 7.3 Truy cập MinIO Console

- URL: `http://localhost:9001`
- Đăng nhập: `MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY`

Production nội bộ: không expose port MinIO ra public network nếu không cần thiết.

---

## 8. Dockerfile

Image `app` cần cài:

- Python 3.11+
- OpenCV dependencies
- ONNXRuntime (`CPUExecutionProvider`)
- FastAPI, Uvicorn
- SQLAlchemy + driver Postgres (`psycopg2` hoặc `asyncpg`)
- MinIO client SDK
- numpy, insightface hoặc package model tương ứng
- **PyTorch CPU** — `torch==2.5.1+cpu` từ `https://download.pytorch.org/whl/cpu` (trong `requirements.txt`; không kéo CUDA)

Image **`python:3.11-slim`** — không dùng CUDA.

**Build:** bật BuildKit (`DOCKER_BUILDKIT=1`). Layer `pip install` dùng cache mount (`/root/.cache/pip`) — rebuild sau khi đổi code app **không** tải lại wheel nếu `requirements.txt` không đổi. Image runtime **không** cài `requirements-dev.txt` (pytest chỉ trên host hoặc `pip install` trong container dev). Apt gói **`build-essential`** (gcc/g++) để build `insightface` Cython extensions trong slim image.

Yêu cầu khi container start:

1. Device: **`cpu`**
2. Load model AI trên CPU — ba loader tại lifespan (`insightface_loader`, `anti_spoof_loader`, `insightface_embedder_loader`); chi tiết [`docs/MODELS.md`](MODELS.md) §6
3. Warmup inference (dummy input cho từng model đã load)
4. Inject qua `app.state` (startup lifecycle)
5. Chờ `postgres` và `minio` healthy trước khi nhận request

Model files mount từ volume `model_storage` → `/app/models`.

---

## 9. Triển Khai

### 9.1 Lần đầu

```bash
# 1. Clone repo và vào thư mục project
cd FaceVerificationService

# 2. Tạo file env
cp .env.example .env
# Chỉnh sửa .env — đặt password, bucket name, thresholds

# 3. Đặt model AI vào volume model_storage (xem docs/MODELS.md):
#    /app/models/insightface/buffalo_l/
#    /app/models/anti_spoofing/2.7_80x80_MiniFASNetV2.pth

# 4. Build và chạy
docker compose up -d --build

# 5. Kiểm tra logs
docker compose logs -f app

# 6. Health check
curl http://localhost:8000/health
```

### 9.2 Migration database

Chạy sau khi `postgres` healthy và image `app` đã build (chứa `migrations/`):

```bash
docker compose exec app alembic upgrade head
```

Workflow đầy đủ (Alembic là gì, local venv, bảng revisions, tạo revision mới): [`docs/DATABASE.md`](DATABASE.md) §Migration.

### 9.3 Tạo bucket MinIO

**Dev local (khuyến nghị):** [`scripts/init-minio.sh`](../scripts/init-minio.sh) — idempotent, đọc tên bucket từ `.env` ([`docs/RUN.md`](RUN.md) §4.3).

```bash
./scripts/init-minio.sh
```

Hoặc qua MinIO Console (`http://localhost:9001`) / `mc` thủ công:

```bash
docker compose exec minio mc alias set local http://localhost:9000 "$MINIO_ACCESS_KEY" "$MINIO_SECRET_KEY"
docker compose exec minio mc mb local/verify-images --ignore-existing
docker compose exec minio mc mb local/register-images --ignore-existing
docker compose exec minio mc mb local/driver-avatars --ignore-existing
```

### 9.4 Cập nhật

```bash
docker compose down
docker compose up -d --build
```

Dữ liệu Postgres và MinIO được giữ trong volume — không mất khi recreate container.

---

## 10. Health Check & Monitoring

| Endpoint / Check | Mục đích |
|------------------|----------|
| `GET /health` | App alive; không cần `X-API-Key`; trả `device: "cpu"`, có thể check DB/MinIO |
| `postgres` healthcheck | `pg_isready` |
| `minio` healthcheck | `mc ready local` |

Metrics cần theo dõi (giai đoạn sau):

- Verify latency (CPU — không SLA)
- Audit background task failure rate
- MinIO upload error rate

---

## 11. Backup

| Thành phần | Cách backup |
|------------|-------------|
| PostgreSQL | `./scripts/backup_postgres.sh` → `backups/postgres/*.sql.gz`; hoặc `pg_dump` thủ công từ volume `postgres_data` |
| MinIO | Backup volume `minio_data` hoặc replicate bucket |
| Models | Volume `model_storage` (ít thay đổi) |

Không lưu embedding dưới dạng file — embedding nằm trong PostgreSQL, backup cùng `pg_dump`.

---

## 12. Xử Lý Sự Cố

### App start chậm / timeout request đầu tiên

- Xác nhận model warmup chạy tại startup (xem `AGENT.md` Pattern 2)
- Kiểm tra model đã mount đúng vào `/app/models`

### MinIO connection refused

- `MINIO_ENDPOINT` phải là hostname internal: `http://minio:9000` (không dùng `localhost` từ trong container `app`)
- Đợi minio healthy trước khi app start (`depends_on`)

### Verify latency cao

Latency trên CPU phụ thuộc tải và kích thước ảnh — **không có SLA**. Kiểm tra model warmup, mount `/app/models`, kích thước ảnh ≤ `MAX_IMAGE_SIZE_MB`. Audit phải async — không block response.

---

## 13. Bảo Mật Triển Khai

- Không commit `.env` — chỉ commit `.env.example`
- Đổi `POSTGRES_PASSWORD`, `MINIO_SECRET_KEY` mặc định trước production
- Không expose Postgres port ra host nếu không cần debug
- Hạn chế expose MinIO Console (`9001`) ra mạng ngoài

Chi tiết bảo mật: `docs/SECURITY.md` *(sẽ bổ sung)*.

---

## 14. Tài Liệu Liên Quan

| File | Nội dung |
|------|----------|
| `AGENT.md` | Chuẩn implement, Docker Standards |
| `docs/ARCHITECTURE.md` | Tổng quan kiến trúc |
| `docs/DECISIONS.md` | ADR — quyết định kiến trúc |
| `docs/API.md` | Đặc tả HTTP API |
| `docs/DATABASE.md` | Schema PostgreSQL, Alembic §Migration |
| `.env.example` | Template biến môi trường |
