# Run Guide

Runbook: **chuẩn bị host → stack Docker → từng thành phần → test từng phần / tất cả**. Setup toàn cục: [`README.md`](../README.md), [`docs/DEPLOYMENT.md`](DEPLOYMENT.md).

**Triển khai:** inference và Docker image **chỉ CPU** (ADR-1) — ONNX `CPUExecutionProvider`; không có cấu hình GPU.

**Quy ước (Agent):** mỗi task implement/fix/setup — cập nhật bảng §1 và (nếu user-facing) một dòng trong §6; chi tiết stack/test giữ tại §2–§5 ([`AGENT.md`](../AGENT.md) → Definition Of Done).

---

## 1. Registry (cumulative)

| Feature / endpoint | Module chính | Test | Chạy nhanh |
|--------------------|--------------|------|------------|
| **Tất cả test** | `tests/` | §5.5 | `pytest tests/ -q -rs` (0 skip khi stack đủ §3) |
| `GET /health` | `app/api/health.py` | `tests/unit/test_health.py` | §6 |
| `POST /verify` (full pipeline 7.3) | `app/api/verify.py`, `app/services/face_verification_service.py` | `tests/unit/test_verify.py`, `tests/unit/test_face_verification_service.py`, `tests/integration/test_verify_audit.py`, `tests/integration/test_face_verification_service.py -m dataset` | §5.2, §5.3 |
| `POST /drivers/register` (pipeline + persist + audit 6.4–6.5) | `app/api/register.py`, `app/services/driver_registration_service.py`, `app/services/register_audit_service.py`, `app/services/image_storage_service.py` | `tests/unit/test_register.py`, `tests/unit/test_register_audit_service.py`, `tests/unit/test_driver_registration_service.py`, `tests/unit/test_image_storage_service.py` | §5.2, §6 |
| `DriverRegistrationService` (6.3–6.4) | `app/services/driver_registration_service.py` | `tests/unit/test_driver_registration_service.py` | §5.2 |
| SQLAlchemy models | `app/db/models.py` | `tests/unit/test_*_model*.py` | §5.2 |
| Bảng `drivers` | `migrations/versions/0001_*.py` | `tests/integration/test_drivers_table.py` | §4.2, §5.3 |
| Bảng audit | `migrations/versions/0002_*.py`, `0003_*.py` | `tests/integration/test_audit_tables.py` | §4.2, §5.3 |
| Cột `live_score` (rename) | `migrations/versions/0004_rename_live_score.py` | `tests/integration/test_verify_audit.py` | §4.2, §5.3 |
| Repository layer | `app/db/repository.py` | `tests/unit/test_repository.py`, `tests/integration/test_repositories.py` | §5.2, §5.3 |
| Docker stack | `docker-compose.yml`, `docker-compose.dev.yml`, `scripts/init-minio.sh`, `scripts/docker-smoke.sh` | `tests/integration/test_docker_smoke.py` | §4.3, §4.6, §5.5 |
| InsightFace load (3.1) | `app/core/insightface_loader.py` | `tests/unit/test_insightface_loader.py` | §4.5, §5.2 |
| MiniFASNetV2 load (4.1) | `app/core/anti_spoof_loader.py` | `tests/unit/test_anti_spoof_loader.py` | §4.5, §5.2 |
| InsightFace embedder load (5.2) | `app/core/insightface_embedder_loader.py` | `tests/unit/test_insightface_embedder_loader.py` | §4.5, §5.2 |
| `AntiSpoofing` (4.2) | `app/services/anti_spoofing.py` | `tests/unit/test_anti_spoofing.py`, `tests/integration/test_anti_spoofing.py -m dataset` | §5.2, §5.3 |
| Verify API + orchestrator (7.3) | `app/api/verify.py`, `app/services/face_verification_service.py` | `tests/unit/test_verify.py`, `tests/unit/test_face_verification_service.py`, `tests/integration/test_face_verification_service.py -m dataset` | §5.2, §5.3 |
| Verify audit `live_score` (4.4) | `app/services/verify_audit_service.py` | `tests/unit/test_verify_audit_service.py`, `tests/integration/test_verify_audit.py` | §5.3 |
| `FaceAlignment` (5.1) | `app/services/face_alignment.py` | `tests/unit/test_face_alignment.py` | §5.2 |
| `FaceEmbedding` (5.3) | `app/services/face_embedding.py` | `tests/unit/test_face_embedding.py` | §5.2 |
| `FaceMatchingService` (7.1) | `app/services/face_matching_service.py` | `tests/unit/test_face_matching_service.py` | §5.2 |
| Embedding stability V-01/V-02 (5.4) | `tests/integration/test_face_embedding.py` | `-m dataset` | §5.3 |
| `FaceDetector` (3.2–3.3) | `app/services/face_detector.py` | `tests/unit/test_face_detector.py`, `tests/integration/… -m dataset` | §4.5, §5.2, §5.3 |
| CFBD benchmark (8.3) | `scripts/benchmark_cfbd.py`, `tests/benchmark/` | `tests/benchmark/test_metrics.py`, `-m benchmark` | §5.3 |
| Model load-once (9.1) | `app/main.py` lifespan, `app/core/*_loader.py` | `tests/unit/test_model_load_once.py` | §5.2 |
| Verify latency profile (9.2) | `scripts/profile_verify_latency.py`, `tests/benchmark/verify_latency.py` | `tests/benchmark/test_verify_latency.py`, `tests/integration/test_verify_latency_docker.py -m docker` | §5.3 |
| Image size limit + audit budget (9.3) | `app/utils/image_validation.py`, `app/api/verify.py`, `app/api/register.py` | `tests/unit/test_image_validation.py`, `tests/unit/test_audit_latency_budget.py` | §5.2 |
| Config & logging (10.1) | `app/core/logging.py`, `app/core/request_context.py`, `app/middleware/request_id.py`, `.env.example` | `tests/unit/test_logging.py`, `tests/unit/test_request_id.py` | §5.2 |
| Migration & CI (10.2) | `.github/workflows/ci.yml`, `scripts/ci-integration-api.sh`, `migrations/` | job `unit`; job `integration-api` | §5.6 |
| Script vận hành (10.4) | `scripts/seed_sample_driver.sh`, `scripts/backup_postgres.sh`, `scripts/docker-build-clean.sh` | chạy thủ công trên staging | §8 |
| Demo Web UI auth (11.1) | `app/demo/`, `migrations/versions/0005_create_demo_users.py` | `tests/unit/test_demo_auth.py`, `tests/integration/test_demo_auth.py -m db` | [`docs/DEMO_UI.md`](DEMO_UI.md) |
| Demo Web UI face (11.2) | `web/demo/` | `tests/unit/test_demo_ui.py` | [`docs/DEMO_UI.md`](DEMO_UI.md) |
| Demo BFF `/demo/api/*` (11.3) | `app/demo/bff.py` | `tests/unit/test_demo_bff.py` | [`docs/DEMO_UI.md`](DEMO_UI.md) §5.2 |
| Demo flow test (11.4) | `tests/integration/test_demo_flow.py` | `pytest tests/integration/test_demo_flow.py -m db -q` | [`docs/DEMO_UI.md`](DEMO_UI.md) §11 |
| Demo `role` + admin seed (12.1) | `migrations/versions/0006_demo_users_role.py`, `app/demo/roles.py` | `tests/unit/test_demo_roles.py`, `tests/integration/test_demo_admin_seed.py -m db` | [`docs/DEMO_UI.md`](DEMO_UI.md) |
| Demo JWT Bearer (12.2) | `app/demo/jwt_tokens.py`, `app/demo/deps.py` | `tests/unit/test_demo_jwt.py`, `tests/integration/test_demo_jwt.py -m db` | [`docs/DEMO_UI.md`](DEMO_UI.md) |
| Demo BFF RBAC (12.3) | `app/demo/rbac.py`, `app/demo/bff.py` | `tests/unit/test_demo_rbac.py`, `tests/unit/test_demo_bff.py` | [`docs/DEMO_UI.md`](DEMO_UI.md) |
| Demo signup gộp (12.4b) | `app/demo/signup.py`, `web/demo/register.js` | `tests/integration/test_demo_signup_flow.py -m db` | [`docs/DEMO_UI.md`](DEMO_UI.md) §5.3 |
| Demo flow integration (12.7) | `tests/integration/test_demo_signup_flow.py`, `test_demo_jwt.py` | `pytest tests/integration/test_demo_signup_flow.py tests/integration/test_demo_jwt.py -m db -q` | [`docs/DEMO_UI.md`](DEMO_UI.md) §11 |
| Demo read + presign (12.5) | `app/demo/read.py`, `app/demo/bff.py` | `tests/unit/test_demo_read.py`, `tests/unit/test_image_storage_presign.py` | [`docs/DEMO_UI.md`](DEMO_UI.md) §5.2 |
| Demo dashboard UI (12.6) | `web/demo/dashboard.js`, `web/demo/index.html` | `tests/unit/test_demo_ui.py` | [`docs/DEMO_UI.md`](DEMO_UI.md) §6 |

---

## 2. Chuẩn bị lần đầu (host)

**Yêu cầu:** Python 3.11+, Docker Engine 24+ / Compose v2.3+ (cho stack §3).

```bash
cd FaceVerificationService
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt   # torch CPU qua --extra-index-url trong requirements.txt
cp .env.example .env
python scripts/fetch_models.py
```

| Biến `.env` (pytest trên **host**) | Giá trị mặc định | Ghi chú |
|-----------------------------------|------------------|---------|
| `POSTGRES_HOST` | `localhost` | Compose expose `:5432` |
| `MINIO_ENDPOINT` | `http://localhost:9000` | Compose expose `:9000` |
| `INSIGHTFACE_BUFFALO_L_PATH` | `models/insightface/buffalo_l` | Sau `fetch_models.py` — pack chứa `det_10g.onnx` + `w600k_r50.onnx` |
| `API_KEY` | `dev-api-key-change-me` | Khớp smoke / curl §6 |

Container **app** dùng env trong `docker-compose.yml` (`POSTGRES_HOST=postgres`, `MINIO_ENDPOINT=http://minio:9000`, model path `/app/models/...`) — không cần sửa `.env` cho các biến đó khi chỉ chạy stack.

**Dataset (tuỳ chọn, cho `-m dataset`):** tải [CFBD](https://osf.io/nb963/overview) → giải nén **nguyên bản** vào `data/CFBD/` (ảnh trong `Stimuli/`) — [`data/README.md`](../data/README.md), [SciDB](https://www.scidb.cn/en/detail?dataSetId=6a94311dfe3d4a5684085e4c37949b0f).

---

## 3. Chạy toàn bộ hệ thống (Docker)

Stack gồm **app** (`:8000`), **PostgreSQL** (`:5432`), **MinIO** (`:9000`, console `:9001`). **Adminer** (Postgres UI, tuỳ chọn): `:8080` — §4.2.

**Model trong container:** `docker-compose.yml` mount volume `model_storage` → `/app/models` — **volume mới thường trống** → register/verify qua HTTP trả `NO_FACE_DETECTED` dù ảnh có mặt. **Dev local:** dùng **`docker-compose.dev.yml`** (bind-mount `models/` từ repo) — xem §4.6, §5.5. Production copy model vào volume: [`docs/DEPLOYMENT.md`](DEPLOYMENT.md) §9.1.

**Biến tiện (dev local):**

```bash
COMPOSE_DEV="-f docker-compose.yml -f docker-compose.dev.yml"
```

### 3.1 Build image app (lần đầu / khi đổi deps)

Image **chỉ cài `requirements.txt`** (runtime). `torch==2.5.1+cpu` qua PyTorch CPU index — không tải CUDA. `build-essential` (gcc/g++) để compile `insightface` / `stringzilla` khi pip không có wheel. BuildKit cache pip wheel giữa các lần build. Lỗi build: §3.2.

```bash
export DOCKER_BUILDKIT=1
docker compose build app          # lần đầu hoặc sau đổi Dockerfile / requirements.txt
docker compose up -d              # lần sau: không rebuild — dùng image đã có
```

Mạng yếu: chạy lại `docker compose build app` (pip `--retries 10`); layer đã cache sẽ không tải lại package đã cài.

**Lần đầu full stack (dev local — khuyến nghị):**

```bash
source .venv/bin/activate
python scripts/fetch_models.py      # models/ trên host → container thấy qua dev overlay
export DOCKER_BUILDKIT=1
COMPOSE_DEV="-f docker-compose.yml -f docker-compose.dev.yml"
docker compose $COMPOSE_DEV build app
docker compose $COMPOSE_DEV up -d
./scripts/init-minio.sh              # bucket verify/register/driver — §4.3
docker compose $COMPOSE_DEV exec app alembic upgrade head   # bắt buộc — image không tự migrate
docker compose $COMPOSE_DEV exec app alembic current        # kỳ vọng: 0006_demo_users_role (head)
curl -s http://localhost:8000/health
./scripts/docker-smoke.sh           # mặc định dùng dev overlay; gọi init-minio nội bộ
```

Chỉ `docker compose up -d` (không dev overlay) phù hợp khi đã copy model vào volume `model_storage` (production) — không dùng cho pytest `-m docker` / smoke register+verify.

Gộp build + up một lệnh (khi chắc cần rebuild): `docker compose up -d --build`.

Kỳ vọng: `/health` → `success: true`, `data.status: "ok"`, `data.device: "cpu"`; smoke script in `All checks passed`.

**Lưu ý:** `GET /health` **không** truy vấn Postgres — stack có thể “healthy” dù chưa migrate. Register/verify cần bảng `drivers` (§4.2).

**Debug:**

```bash
docker compose ps
docker compose logs app --tail 30
docker compose exec postgres psql -U faceverify -d faceverify_db -c "\dt"
```

**Dừng stack:** `docker compose down` (thêm `-v` nếu xóa volume data). Sau `down -v` phải chạy lại **migrate** (§4.2) trước register/verify.

**Dev local với hot reload:** nếu stack §3 đang chiếm `:8000`, dừng compose rồi chạy uvicorn trên host — chi tiết §4.1.

### 3.2 Troubleshooting build (`docker compose build app`)

**Hai loại cache (khác nhau):**

| Loại | Khi nào có tác dụng | Dấu hiệu trong log |
|------|---------------------|-------------------|
| **Docker layer** | Bước RUN/COPY **đã thành công** trước đó | `CACHED [app stage-0 2/8]`, … |
| **Pip cache mount** | Mọi lần chạy bước `pip install` | `Using cached torch-2.5.1+cpu-...`, … |

Bước `pip install` **chưa từng pass** → layer đó **không được cache** → mỗi lần build chạy lại bước này (~1–3 phút). Pip cache vẫn giúp **không tải lại** wheel lớn (torch, onnxruntime, opencv).

**Sau khi build thành công một lần:** `docker compose up -d` không rebuild; chỉ `docker compose build app` khi đổi `Dockerfile` / `requirements.txt` / code `app/` (layer sau pip).

**Lỗi thường gặp:**

| Triệu chứng | Nguyên nhân | Cách xử lý |
|-------------|-------------|------------|
| `IncompleteRead` / `Connection broken` khi tải wheel | Mạng PyPI không ổn định | `export DOCKER_BUILDKIT=1` rồi chạy lại `docker compose build app` (pip `--retries 10`; wheel đã cache không tải lại) |
| Pip kéo `cuda-toolkit`, `nvidia-*`, download vài GB | Torch bản CUDA | Đã pin `torch==2.5.1+cpu` + `--extra-index-url` trong `requirements.txt` — pull repo mới nhất |
| `g++ failed: No such file or directory` (insightface) | Build extension Cython từ source | Image đã cài `build-essential` trong `Dockerfile` |
| `gcc failed: No such file or directory` (stringzilla) | Dependency albumentations/albucore | Cùng fix `build-essential` ở trên |
| `WARN … buildx isn't installed` | Compose Bake không có buildx | Cảnh báo — build vẫn chạy với driver `default`; có thể cài `docker-buildx-plugin` nếu muốn |

**Build sạch (hiếm khi cần):** `docker compose build --no-cache app` — bỏ mọi layer cache Docker; pip cache mount vẫn giữ wheel local.

**Xem log chi tiết:** `DOCKER_BUILDKIT=1 docker compose build app --progress=plain 2>&1 | tee build.log`

---

## 4. Chạy từng thành phần

### 4.1 App local (uvicorn)

Không cần Postgres/MinIO cho `GET /health`. `POST /verify` cần Postgres (pre-check `drivers`) — unit test mock repository; integration dùng DB thật.

**Port 8000:** container **app** trong §3 cũng bind `:8000`. Chạy uvicorn local khi stack đang up sẽ lỗi `Address already in use` — dừng compose (hoặc chỉ `docker compose stop app`) trước.

**Dev nhanh với `--reload` (khuyến nghị sau khi đã từng chạy stack §3):**

```bash
source .venv/bin/activate
docker compose down
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Chỉ cần mock API / health — không cần Postgres hay MinIO. `.env` host (§2) giữ `POSTGRES_HOST=localhost`, `MINIO_ENDPOINT=http://localhost:9000` khi sau này bật lại dịch vụ phụ.

**Chỉ dừng app, giữ Postgres + MinIO** (integration trên host với uvicorn local):

```bash
docker compose stop app
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Smoke: §6 (`curl /health`, `curl /verify`).

### 4.2 PostgreSQL + migration

Container **app** copy `migrations/` nhưng **không** chạy Alembic lúc start — sau `up -d` (hoặc `down -v`) phải migrate thủ công.

```bash
docker compose up -d postgres
# Host (.env POSTGRES_HOST=localhost) — cùng DB với compose :5432:
alembic upgrade head
alembic current

# Hoặc trong container (POSTGRES_HOST=postgres — khớp compose):
COMPOSE_DEV="-f docker-compose.yml -f docker-compose.dev.yml"
docker compose $COMPOSE_DEV exec app alembic upgrade head
docker compose $COMPOSE_DEV exec app alembic current   # kỳ vọng: 0006_demo_users_role (head)

docker compose exec postgres psql -U faceverify -d faceverify_db -c "\dt"
```

Log app `relation "drivers" does not exist` → chưa migrate — chạy lệnh trên, không phải lỗi stale `D0001`.

**Adminer (UI xem/sửa DB — dev):** overlay `docker-compose.admin.yml`, profile `admin`:

```bash
docker compose -f docker-compose.yml -f docker-compose.admin.yml --profile admin up -d
# http://localhost:8080 — System: PostgreSQL | Server: postgres
# User / Password / Database: khớp POSTGRES_* trong .env (mặc định faceverify / faceverify_pw / faceverify_db)
```

Bảng thường xem: `drivers`, `verify_requests`, `register_requests`. Chỉ dùng nội bộ/dev — không expose `:8080` ra production.

Migration chi tiết: [`docs/DATABASE.md`](DATABASE.md) §Migration.

### 4.3 MinIO

```bash
COMPOSE_DEV="-f docker-compose.yml -f docker-compose.dev.yml"
docker compose $COMPOSE_DEV up -d minio
./scripts/init-minio.sh
# Console: http://localhost:9001 (minioadmin / minioadmin mặc định)
```

**Buckets (mặc định từ `.env`):** `verify-images`, `register-images`, `driver-avatars` — map `MINIO_BUCKET_VERIFY` / `REGISTER` / `DRIVERS`. MinIO **không** tự tạo bucket; thiếu bucket → register persist `INTERNAL_ERROR` (`NoSuchBucket` trên `driver-avatars`), audit upload fail.

Script `scripts/init-minio.sh` idempotent (`mc mb --ignore-existing`); đọc tên bucket từ `.env` nếu có. `docker-smoke.sh` gọi script trước register.

Integration test upload cần MinIO reachable tại `MINIO_ENDPOINT` trong `.env` host (`http://localhost:9000`).

### 4.4 App trong Docker

**Dev local (model từ repo):** dùng §4.6 / `$COMPOSE_DEV` — không cần copy vào volume.

**Production (`docker-compose.yml` only):** model phải có trong volume `model_storage` trước khi register/verify HTTP hoạt động.

```bash
export DOCKER_BUILDKIT=1
COMPOSE_DEV="-f docker-compose.yml -f docker-compose.dev.yml"
docker compose $COMPOSE_DEV build app   # dev; bỏ $COMPOSE_DEV nếu production + volume đã có model
docker compose $COMPOSE_DEV up -d
curl -s http://localhost:8000/health  # data.device: "cpu"
```

Build riêng: `DOCKER_BUILDKIT=1 docker build -t face-verify .`

### 4.5 Models (InsightFace + MiniFASNetV2)

```bash
python scripts/fetch_models.py   # buffalo_l + 2.7_80x80_MiniFASNetV2.pth
```

| Biến env | Path local (sau fetch) | Weight dùng tại startup |
|----------|------------------------|-------------------------|
| `INSIGHTFACE_BUFFALO_L_PATH` | `models/insightface/buffalo_l` | `det_10g.onnx` (detect, 3.1); `w600k_r50.onnx` (embedder, 5.2) |
| `ANTI_SPOOF_MODEL_PATH` | `models/anti_spoofing/2.7_80x80_MiniFASNetV2.pth` | MiniFASNetV2 (4.1) |

Layout flat + symlink SDK: [`models/README.md`](../models/README.md). Docker production mount volume `model_storage` → `/app/models`; dev/test bind-mount repo: §4.6.

### 4.6 Dev overlay (bind-mount repo — khuyến nghị local)

Bind-mount repo (`models/`, `tests/`, `data/`) vào `/app` — container dùng cùng weight với pytest trên host. **Bắt buộc** cho `-m docker` / `docker-smoke.sh` / curl register+verify nếu chưa seed volume production.

```bash
python scripts/fetch_models.py
export DOCKER_BUILDKIT=1
COMPOSE_DEV="-f docker-compose.yml -f docker-compose.dev.yml"
docker compose $COMPOSE_DEV build app
docker compose $COMPOSE_DEV up -d
docker compose $COMPOSE_DEV exec app \
  pip install -r requirements-dev.txt   # pytest/httpx — không có trong image runtime
docker compose $COMPOSE_DEV exec app \
  pytest tests/integration/test_face_detector.py -m dataset -q
```

### 4.7 Demo Web UI (PLAN 11.1–11.2)

Tài khoản demo (`demo_users`) — **không** liên quan bảng `drivers`. Chi tiết: [`docs/DEMO_UI.md`](DEMO_UI.md).

```bash
# .env
DEMO_UI_ENABLED=true

alembic upgrade head   # revision 0006_demo_users_role (admin seed — xem DEMO_ADMIN_PASSWORD)

# Migration 0006 chỉ tạo admin lần đầu upgrade. Nếu đã xóa admin hoặc đổi mật khẩu:
PYTHONPATH=. python scripts/reset_demo_admin.py

# Tài khoản tài xế (role=user) — mật khẩu dev/test mặc định: 12345678 (app/demo/defaults.py).
# Seed cặp demo_users+drivers (signup gộp): scripts/demo_pair.py hoặc ./scripts/seed_sample_driver.sh
# Đăng ký tay qua /demo/register giữ password do user chọn. Reset password user hiện có:
PYTHONPATH=. python scripts/reset_demo_driver_passwords.py

# Purge một cặp (user+driver+audit): PYTHONPATH=. python scripts/demo_pair.py purge --id D0001
# Xóa sạch dev (hướng 1): xóa mọi drivers + user (trừ admin) + audit — D0001/D0002 test, user lệch.
# Sau đó đăng ký lại qua /demo/register (signup gộp: demo_users.username = drivers.driver_id).
PYTHONPATH=. python scripts/reset_demo_dev_data.py --yes

# Bắt buộc rebuild sau khi bật demo lần đầu (bcrypt) hoặc sau Phase 12.2 (PyJWT trong requirements.txt)
export DOCKER_BUILDKIT=1
docker compose build app
docker compose up -d app

# Trình duyệt
# http://localhost:8000/demo/register
# http://localhost:8000/demo/login  → JSON login → JWT trong sessionStorage → /demo
# http://localhost:8000/demo        → form + JSON + Agent log (cần Bearer qua app.js)
```

**Dev overlay** (khuyến nghị khi sửa `web/demo/`):

```bash
export DOCKER_BUILDKIT=1
COMPOSE_DEV="-f docker-compose.yml -f docker-compose.dev.yml"
docker compose $COMPOSE_DEV up -d app    # bind-mount .:/app — KHÔNG chỉ restart
```

Static assets: `/demo/static/*` (mount tại `app/main.py`, không qua `APIRouter`).

```bash
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8000/demo/static/styles.css  # 200
curl -s http://localhost:8000/demo | grep -q 'agent-log' && echo "Agent log HTML OK"
```

**Cập nhật UI `web/demo/`:**

| Cách chạy container | Lệnh sau khi sửa HTML/JS |
|---------------------|--------------------------|
| **Dev overlay** (`.:/app` mount) | `docker compose $COMPOSE_DEV up -d app` lần đầu; sau đó `restart app` đủ |
| **Chỉ** `docker-compose.yml` (image bake) | `docker compose build app && docker compose up -d app` |

`docker compose restart app` **không** thêm bind-mount — nếu container tạo bằng `up` không có `docker-compose.dev.yml`, restart vẫn dùng **file cũ trong image**. Kiểm tra mount: `docker inspect faceverificationservice-app-1 --format '{{range .Mounts}}{{.Source}} -> {{.Destination}}{{"\n"}}{{end}}'` — cần thấy `.../FaceVerificationService -> /app`.

`docker compose restart app` **không** cài package mới — nếu container crash loop (`Restarting`), xem log:

```bash
docker compose logs app --tail=30
# ModuleNotFoundError: bcrypt hoặc jwt (PyJWT) → docker compose build app && docker compose up -d app
```

Dev overlay (`docker-compose.dev.yml`) mount `.:/app` nên app đọc code + `.env` host; **pip trong image** vẫn cần `bcrypt`, `PyJWT`, … đã cài lúc `build app` — `restart`/`start` **không** cài package mới.

Test: `pytest tests/unit/test_demo_auth.py tests/unit/test_demo_ui.py tests/unit/test_demo_bff.py tests/unit/test_demo_roles.py tests/unit/test_demo_jwt.py tests/unit/test_demo_rbac.py tests/integration/test_demo_auth.py tests/integration/test_demo_flow.py tests/integration/test_demo_admin_seed.py tests/integration/test_demo_jwt.py -m db -q`

---

## 5. Test

Chi tiết case / tiêu chí: [`docs/TESTING.md`](TESTING.md).

### 5.1 Tổng quan

| Loại | Thư mục | Hạ tầng | Lệnh nhanh |
|------|---------|---------|------------|
| **Unit** | `tests/unit/` | Chỉ venv §2 | `pytest tests/unit -q` |
| **Integration** | `tests/integration/` | Postgres / MinIO / stack / model — xem §5.3 | `pytest tests/integration -q -rs` |
| **Benchmark** | `tests/benchmark/` | CFBD + model CPU — xem §5.3 (Benchmark) | `python scripts/benchmark_cfbd.py` |
| **Tất cả** | `tests/` | Đủ checklist §5.5 | `pytest tests/ -q -rs` |

Integration **skip** (không fail) khi thiếu hạ tầng — xem lý do: `pytest … -rs`.

### 5.2 Unit test

Không cần Docker, Postgres, MinIO, model hay dataset.

```bash
source .venv/bin/activate
pytest tests/unit -q
# Model load-once (PLAN 9.1 — AGENT.md DO NOT)
pytest tests/unit/test_model_load_once.py -q
# Image size limit + audit latency budget (PLAN 9.3)
pytest tests/unit/test_image_validation.py tests/unit/test_audit_latency_budget.py -q
# Config, structured logging, request_id (PLAN 10.1)
pytest tests/unit/test_logging.py tests/unit/test_request_id.py -q
```

**Kỳ vọng:** **196 passed** (số lượng thay đổi theo repo — `pytest tests/unit --collect-only -q`).

Dùng cho CI nhanh hoặc sau sửa logic cô lập (repository mock, API handler, `FaceDetector` mock, …).

### 5.3 Integration test

Integration chạy trên **host** (venv §2), kết nối dịch vụ thật qua `.env` — không dùng TestClient in-memory cho DB/MinIO.

#### Chuẩn bị (tối thiểu)

```bash
source .venv/bin/activate
cp .env.example .env          # nếu chưa có — §2
python scripts/fetch_models.py      # cho -m dataset + dev overlay
COMPOSE_DEV="-f docker-compose.yml -f docker-compose.dev.yml"
docker compose $COMPOSE_DEV up -d postgres minio   # hoặc full stack §4.6
./scripts/init-minio.sh
alembic upgrade head
```

| Biến `.env` (host) | Bắt buộc cho | Giá trị |
|--------------------|--------------|---------|
| `POSTGRES_HOST=localhost` | Mọi test `-m db` | Compose expose `:5432` |
| `MINIO_ENDPOINT=http://localhost:9000` | `test_verify_success_uploads_image_to_minio` | Compose expose `:9000` |
| `API_KEY` | `test_docker_smoke`, verify audit | Khớp compose / curl §6 |
| `INSIGHTFACE_BUFFALO_L_PATH` | `-m dataset` | Sau `fetch_models.py` |
| `data/CFBD/` (`Stimuli/`) | `-m dataset` | Tuỳ chọn — giải nén nguyên bản [OSF nb963](https://osf.io/nb963/overview); [`data/README.md`](../data/README.md) |

#### Chạy toàn bộ integration

```bash
pytest tests/integration -q -rs
```

Một số test **skip** nếu thiếu Postgres, MinIO, model hoặc dataset — `-rs` in lý do.

#### Chạy theo marker

| Marker | Cần | Lệnh |
|--------|-----|------|
| `db` | Postgres + migrate | `pytest tests/ -m db -q -rs` |
| `docker` | Stack app `:8000` **+ model trong container** | `$COMPOSE_DEV up -d` + `fetch_models`; rồi `pytest tests/integration/test_docker_smoke.py -m docker -q` |
| `dataset` | Model + fixture/dataset | `pytest tests/integration/test_face_detector.py tests/integration/test_anti_spoofing.py -m dataset -q -rs` |

#### Chạy theo file

```bash
# Schema + pgvector (3 + 6 + 3 test)
pytest tests/integration/test_drivers_table.py tests/integration/test_audit_tables.py -q -rs

# Repository (2 test)
pytest tests/integration/test_repositories.py -q -rs

# Verify API + audit PostgreSQL + MinIO (4 test; 1 test cần MinIO)
pytest tests/integration/test_verify_audit.py -q -rs

# HTTP smoke qua stack live (3 test) — cần dev overlay §4.6
pytest tests/integration/test_docker_smoke.py -m docker -q

# FaceDetector + ảnh thật (2 test)
pytest tests/integration/test_face_detector.py -m dataset -q -rs

# AntiSpoofing + SFAS crop (2 test; cần verify_face.jpg)
pytest tests/integration/test_anti_spoofing.py -m dataset -q -rs

# FaceEmbedding V-01/V-02 trên CFBD (2 test; detect → align → embed)
pytest tests/integration/test_face_embedding.py -m dataset -q -rs
```

#### Benchmark CFBD (accuracy + latency — manual / pre-release)

Cần CFBD trong `data/CFBD/Stimuli/`, `data/manifest.csv`, model §4.5. Không bắt buộc mỗi PR — xem [`docs/TESTING.md`](TESTING.md) §2.3, §4.2.

```bash
source .venv/bin/activate
python scripts/fetch_models.py

# Full accuracy (~15–20 min CPU) + latency
python scripts/benchmark_cfbd.py

# Chỉ accuracy hoặc chỉ latency
python scripts/benchmark_cfbd.py --skip-latency
python scripts/benchmark_cfbd.py --skip-accuracy

# Debug nhanh (3 model)
python scripts/benchmark_cfbd.py --max-identities 5 --latency-samples 10

# Pytest (subset mặc định; full: BENCHMARK_FULL=1)
pytest tests/benchmark/ -m benchmark -q
```

Output: log FAR/FRR/EER/BPCER; JSON `data/benchmark_cfbd_latest.json`. So sánh gate: [`docs/MODELS.md`](MODELS.md) §5.2, [`docs/TESTING.md`](TESTING.md) §4.2.

#### Verify latency profile (PLAN 9.2)

Fixture chuẩn: `tests/fixtures/images/verify_face.jpg`. Không SLA — xem [`docs/TESTING.md`](TESTING.md) §4.3.

```bash
source .venv/bin/activate
python scripts/fetch_models.py

# Host — per-stage + orchestrator (100 mẫu, ~2 min)
python scripts/profile_verify_latency.py

# Host only (bỏ Docker)
python scripts/profile_verify_latency.py --skip-docker

# Docker audit processing_time_ms (cần compose up + alembic + Postgres host)
python scripts/profile_verify_latency.py --warmup 10 --samples 100
# hoặc
pytest tests/integration/test_verify_latency_docker.py -m docker -q
```

JSON: `data/profile_verify_latency_latest.json`.

#### Chạy lại AntiSpoofing + Docker smoke (SFAS crop)

Sau thay đổi preprocess anti-spoof (`CropImage`, bbox InsightFace → `[x,y,w,h]`, scale từ tên weight — xem [`docs/MODELS.md`](MODELS.md) §3.3):

```bash
source .venv/bin/activate
python scripts/fetch_models.py   # buffalo_l + 2.7_80x80_MiniFASNetV2.pth

# 1) Unit — parse scale, bbox convert, crop 80×80 BGR, upstream parity
pytest tests/unit/test_anti_spoofing.py tests/unit/test_minifasnet_upstream_parity.py -q

# So sánh pipeline mình vs SFAS upstream (tuỳ chọn debug)
python scripts/compare_anti_spoof.py
# ảnh khác: python scripts/compare_anti_spoof.py --image path/to/photo.jpg

# 2) Integration — MiniFASNetV2 + InsightFace trên verify_face.jpg
pytest tests/integration/test_anti_spoofing.py -m dataset -q -rs
```

Kỳ vọng integration anti-spoof: **2 passed** (`live_score` trong [0,1]; live ≥ **0.3** trên `verify_face.jpg`; live > degraded spoof).

Docker smoke (stack thật tại `:8000` — **dev overlay**, model bind-mount):

```bash
python scripts/fetch_models.py
COMPOSE_DEV="-f docker-compose.yml -f docker-compose.dev.yml"
docker compose $COMPOSE_DEV up -d --build
./scripts/init-minio.sh
docker compose $COMPOSE_DEV exec app alembic upgrade head   # bắt buộc trước register/verify
pytest tests/integration/test_docker_smoke.py -m docker -q -rs
# hoặc (script mặc định dev overlay + init MinIO + signup D0001 demo pair)
./scripts/docker-smoke.sh
```

Kỳ vọng smoke pytest: **3 passed** (`test_docker_health_ok`, `test_docker_verify_pipeline`, `test_docker_verify_driver_not_found`). Sau smoke: login demo **`D0001` / `12345678`** (cần `DEMO_UI_ENABLED=true`).

**Integration API contract** (docs/TESTING.md §3, mock AI + Postgres):

```bash
pytest tests/integration/test_api_contract.py -m integration_api -q -rs
```

Kỳ vọng: **21 passed** (V-02–V-10, R-01–R-07 mocked paths, H-*, A-*). Cần `alembic upgrade head` + MinIO cho một số case audit.

| Test | Pass khi |
|------|----------|
| `test_docker_health_ok` | `GET /health` → `success`, `device: cpu` |
| `test_docker_verify_*` | `purge` + `POST /demo/api/signup` D0001 (demo_users + drivers) → `POST /verify` với `verify_face.jpg` → `verified`, `similarity_score` ≥ `FACE_MATCH_THRESHOLD` (0.25). `SPOOF_DETECTED` chỉ khi anti-spoof fail |
| `test_docker_verify_driver_not_found` | `driver_id=D999` (chưa register) → `DRIVER_NOT_FOUND` |

**Lỗi thường gặp**

| Triệu chứng | Nguyên nhân | Cách xử lý |
|-------------|-------------|------------|
| Register/verify **HTTP 500**; log app `relation "drivers" does not exist` | **Chưa migrate** — Postgres healthy nhưng thiếu schema | `docker compose $COMPOSE_DEV exec app alembic upgrade head` (§4.2); `\dt` trong psql phải thấy `drivers` |
| Register/verify trả **`not_match`** (HTTP 200) | `D0001` đã tồn tại với embedding cũ (đổi `verify_face.jpg` nhưng DB giữ reference cũ) | `PYTHONPATH=. python scripts/demo_pair.py purge --id D0001` rồi seed lại; hoặc `docker compose … down -v` reset Postgres (rồi migrate lại) |
| Register/verify **HTTP 500** (khác) | Lỗi app chưa map envelope (MinIO/model crash, …) | `docker compose $COMPOSE_DEV logs app --tail 50`; kiểm tra `fetch_models`, `./scripts/init-minio.sh` |
| Register trả `NO_FACE_DETECTED` trên `verify_face.jpg` | Container **không có** InsightFace trong `/app/models` | `$COMPOSE_DEV up -d` sau `fetch_models`, hoặc copy model vào volume production |
| Signup smoke fail / login `D0001` fail | Chỉ có `drivers` (seed cũ qua face API) hoặc `DEMO_UI_ENABLED=false` | `DEMO_UI_ENABLED=true`; `demo_pair.py purge --id D0001` + `seed`; hoặc `./scripts/seed_sample_driver.sh` |

Fixture `tests/fixtures/images/verify_face.jpg`: tạo lại bằng `python scripts/generate_test_fixtures.py` (cần `data/CFBD/Stimuli/`). Sau khi regenerate fixture, **purge + seed lại D0001** (`demo_pair.py` hoặc smoke tự purge).

**Ghi chú:** API hiện trả HTTP 500 khi SQLAlchemy lỗi (vd. thiếu bảng) thay vì envelope `DATABASE_ERROR` — xem log container để phân biệt với lỗi nghiệp vụ (HTTP 200 + `error.code`).

#### Integration trong container (dev overlay)

Chạy pytest AI **trong** container — cùng `$COMPOSE_DEV`:

```bash
docker compose $COMPOSE_DEV up -d --build
docker compose $COMPOSE_DEV exec app \
  pytest tests/integration/test_face_detector.py -m dataset -q -rs
```

**Kỳ vọng (stack đủ):** **25 passed, 0 skipped** trong `tests/integration/` (`pytest tests/integration --collect-only -q`).

### 5.4 Chỉ unit (CI nhanh)

```bash
pytest tests/unit -q
```

Tương đương §5.2 — alias cho pipeline chỉ chạy unit.

### 5.6 CI (GitHub Actions — PLAN 10.2)

Workflow: [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) — chạy trên mọi PR và push `main`/`master`.

| Job | Lệnh tương đương | Hạ tầng |
|-----|------------------|---------|
| **unit** | `pytest tests/unit -q` | Không cần Docker |
| **integration-api** | `pytest tests/integration/test_api_contract.py -m integration_api -q -rs` | Service Postgres (pgvector) + MinIO trên runner |

**Alembic trên CI:** job `integration-api` chạy `alembic upgrade head` rồi `alembic current` (kỳ vọng head `0006_demo_users_role`) **trước** pytest — image app **không** tự migrate lúc start (§4.2).

**Chạy local giống CI** (Postgres + MinIO đã up — §4.2, §4.3):

```bash
source .venv/bin/activate
docker compose up -d postgres minio
./scripts/ci-integration-api.sh
```

Hoặc từng bước:

```bash
alembic upgrade head && alembic current
python scripts/ci_init_minio_buckets.py
pytest tests/integration/test_api_contract.py -m integration_api -q -rs
```

**Không chạy trên mọi PR:** `-m benchmark`, `-m integration_ai`, `-m docker` — xem [`docs/TESTING.md`](TESTING.md) §6.3.

Migration chi tiết: [`docs/DATABASE.md`](DATABASE.md) §Migration; compose: §4.2.

### 5.5 Chạy tất cả (0 skip)

**Checklist** trước `pytest tests/ -q`:

| ✓ | Điều kiện |
|---|-----------|
| ☐ | §2: venv, `.env`, `fetch_models` |
| ☐ | §4.6: `docker compose $COMPOSE_DEV build app` rồi `$COMPOSE_DEV up -d` (bind-mount `models/`) |
| ☐ | §4.3: `./scripts/init-minio.sh` (3 bucket — tránh register `INTERNAL_ERROR`) |
| ☐ | §4.2: `docker compose $COMPOSE_DEV exec app alembic upgrade head` (hoặc host `alembic upgrade head` nếu `.env` trỏ `localhost:5432`) |
| ☐ | §4.7: `demo_users` có user `admin` (migration `0006` seed lần đầu; nếu đã xóa → `PYTHONPATH=. python scripts/reset_demo_admin.py`) |
| ☐ | (tuỳ chọn) `data/CFBD/` cho `-m dataset` ([OSF](https://osf.io/nb963/overview)) |

**Một block (lần đầu + mỗi lần verify full):**

```bash
source .venv/bin/activate
export DOCKER_BUILDKIT=1
COMPOSE_DEV="-f docker-compose.yml -f docker-compose.dev.yml"

python scripts/fetch_models.py          # host + container (bind-mount)
docker compose $COMPOSE_DEV build app   # bỏ qua nếu image app chưa đổi
docker compose $COMPOSE_DEV up -d
./scripts/init-minio.sh                 # verify-images, register-images, driver-avatars
docker compose $COMPOSE_DEV exec app alembic upgrade head
pytest tests/ -q -rs                    # mặc định loại -m benchmark (~2–5 phút stack đủ)
./scripts/docker-smoke.sh               # trùng một phần -m docker; init MinIO nội bộ
```

**RAM thấp / OOM (`Memory shortage avoided`):**

`pytest tests/` trên **host** load InsightFace + MiniFASNet (~1–2 GiB) **nhiều lần**, trong khi container `app` (Docker) cũng giữ bản copy model. Máy **≤16 GiB** + browser + stack → dễ hết RAM; kernel có thể kill Chromium hoặc pytest.

| Triệu chứng | Nguyên nhân |
|-------------|-------------|
| Cursor/browser đóng đột ngột | Swap đầy, OOM killer |
| `pytest` chậm / im lặng lâu | Load ONNX + dataset `-m dataset` (21 test) |
| Máy lag khi chạy block §5.5 | postgres + minio + **app** + pytest host cùng lúc |

**Cách chạy an toàn hơn (khuyến nghị khi RAM < 16 GiB):**

Chuẩn bị một lần (postgres + minio giữ chạy; chỉ tắt `app` khi pytest host):

```bash
source .venv/bin/activate
export DOCKER_BUILDKIT=1
COMPOSE_DEV="-f docker-compose.yml -f docker-compose.dev.yml"

python scripts/fetch_models.py
docker compose $COMPOSE_DEV up -d postgres minio
./scripts/init-minio.sh
alembic upgrade head                    # hoặc exec app sau khi app lên
PYTHONPATH=. python scripts/reset_demo_admin.py   # nếu chưa có admin §4.7
```

**Phase host** — tắt `app` để giảm RAM (TestClient không cần `:8000`):

```bash
docker compose $COMPOSE_DEV stop app

pytest tests/unit -q
pytest tests/integration -m "not dataset and not docker" -q -rs   # gồm test_demo_admin_seed
pytest tests/integration -m dataset -q -rs          # nặng; cần data/CFBD nếu không skip
```

**Phase docker** — bật lại `app` **bằng dev overlay** (không dùng `start` — dễ mất bind-mount `models/`):

```bash
# Bắt buộc sau khi requirements.txt đổi (PyJWT 12.2, bcrypt, …)
docker compose $COMPOSE_DEV build app
docker compose $COMPOSE_DEV up -d app               # KHÔNG: compose up -d app (thiếu -f dev)
                                                    # KHÔNG: compose start app (không sửa mount)

# Kiểm tra nhanh trước pytest -m docker
docker inspect faceverificationservice-app-1 --format '{{range .Mounts}}{{.Source}} -> {{.Destination}}{{"\n"}}{{end}}' | grep '/app'
docker compose $COMPOSE_DEV exec app ls /app/models/insightface/buffalo_l/w600k_r50.onnx
curl -sf http://localhost:8000/health >/dev/null && echo "app OK"

pytest tests/integration -m docker -q -rs
./scripts/docker-smoke.sh
```

| Lỗi thường gặp ở phase docker | Nguyên nhân | Fix |
|--------------------------------|-------------|-----|
| `-m docker` toàn **skip** | `/health` không 200 | `build app` + `$COMPOSE_DEV up -d app`; log `jwt` → §4.7 |
| `NO_FACE_DETECTED` trên `verify_face.jpg` | Mount `model_storage` trống, thiếu dev overlay | `$COMPOSE_DEV up -d app` (bind `.:/app`), không chỉ `start` |

**Nhanh (không dataset/docker):** `pytest tests/ -m "not dataset and not docker" -q -rs` → ~282 test, 0 skip khi Postgres + MinIO + migrate đủ.

**Kỳ vọng:** **~264 passed, 0 skipped** khi stack đủ (benchmark **không** chạy — xem ghi chú bên dưới); smoke `-m docker`: **3 passed**.

**Benchmark / profile (chạy riêng, có thể >15 phút):**

```bash
pytest tests/ -m benchmark -q -rs
python scripts/benchmark_cfbd.py --skip-latency
python scripts/profile_verify_latency.py --skip-docker
```

**UI terminal “đóng băng” khi `pytest tests/`?**

| Nguyên nhân | Triệu chứng | Cách xử lý |
|-------------|-------------|------------|
| **Benchmark trong suite** | Im lặng 1–20+ phút (`-q`) | `pytest.ini` mặc định `-m "not benchmark"`; chạy benchmark riêng (block trên) |
| **Không có output** (`-q`) | Cursor/IDE trông như treo | Dùng `pytest tests/ -rs --durations=10` hoặc bỏ `-q` để thấy từng test |
| **Load model InsightFace** | RAM tăng, log ONNX dài | Bình thường ~1 lần/module; tránh `BENCHMARK_FULL=1` / `PROFILE_FULL=1` trừ khi cần |
| **RAM / OOM** | Browser/Cursor crash; swap đầy | §5.5 block “RAM thấp”; `docker compose stop app` trước pytest host; chạy tách phase |
| **Stack chưa sẵn sàng** | Nhiều skip hoặc fail DB | Migrate §4.2, `./scripts/init-minio.sh`, `$COMPOSE_DEV up -d` |
| **Demo admin seed (12.1)** | `test_demo_admin_seed.py`: admin `None` hoặc login **401** | Xem takeaway §5.5 bên dưới |
| **Docker `-m docker` toàn skip / smoke fail `/health`** | App `Restarting`; log `No module named 'jwt'` | `docker compose $COMPOSE_DEV build app && up -d app` — §4.7 (PyJWT 12.2) |

Nếu còn skip: `-rs` in lý do — thường gặp MinIO chưa up (`§4.3`) hoặc Postgres chưa migrate.

**Fail `test_demo_admin_seed.py` (admin không tồn tại / login 401):**

Hai test trong `tests/integration/test_demo_admin_seed.py` dùng Postgres thật và kỳ vọng có user `admin` (`role=admin`) với mật khẩu khớp `DEMO_ADMIN_PASSWORD` trong `.env` (đọc qua `Settings`, không phải default `admin-change-me`).

| Triệu chứng | Nguyên nhân | Cách xử lý |
|-------------|-------------|------------|
| `assert admin is not None` → `None` | Row `admin` bị xóa sau khi migrate | `PYTHONPATH=. python scripts/reset_demo_admin.py` |
| Login `/demo/login` trả **401** | Hash trong DB khác `DEMO_ADMIN_PASSWORD` trong `.env` | Cùng lệnh reset ở trên — script cập nhật hash từ `.env` |
| `alembic upgrade head` không giúp | Migration `0006` chỉ **INSERT admin khi upgrade lần đầu** nếu row chưa có; đã ở head thì không chạy lại seed | Dùng `scripts/reset_demo_admin.py`, không downgrade/upgrade |

```bash
# Từ repo root — đọc DEMO_ADMIN_USERNAME / DEMO_ADMIN_PASSWORD từ .env
PYTHONPATH=. python scripts/reset_demo_admin.py

# Kiểm tra riêng demo admin
pytest tests/integration/test_demo_admin_seed.py -m db -q
```

**Fail docker smoke HTTP 500 + log `relation "drivers" does not exist`:** chưa §4.2 migrate — `/health` vẫn pass.

**Fail `GET /health` / `pytest -m docker` toàn skip sau Phase 12.2:** image app chưa có `PyJWT` — bind-mount chỉ đồng bộ **code**, không đồng bộ venv container. `docker compose ps` có thể vẫn báo app **running** trong khi container **Restarting**. Fix:

```bash
docker compose $COMPOSE_DEV logs app --tail=20   # kỳ vọng: ModuleNotFoundError: No module named 'jwt'
docker compose $COMPOSE_DEV build app && docker compose $COMPOSE_DEV up -d app
curl -sf http://localhost:8000/health
```

**Fail `test_docker_verify_pipeline` (register `NO_FACE_DETECTED`):** stack **không** dev overlay → volume `model_storage` trống. Fix: `$COMPOSE_DEV up -d` sau `fetch_models`.

**Fail register `INTERNAL_ERROR` / log `NoSuchBucket`:** chạy `./scripts/init-minio.sh` (thiếu `driver-avatars` / `register-images`).

---

## 6. Feature quick reference

Smoke curl (app đang chạy §4.1 hoặc **`$COMPOSE_DEV up -d`** §4.6):

```bash
# Health
curl -s http://localhost:8000/health

# Verify (full pipeline — driver phải tồn tại trong `drivers`; API_KEY từ .env)
# Lần đầu: register reference trước (xem register curl bên dưới)
curl -s -X POST http://localhost:8000/verify \
  -H "X-API-Key: dev-api-key-change-me" \
  -F "driver_id=D0001" \
  -F "image=@tests/fixtures/images/verify_face.jpg;type=image/jpeg"

# Register (pipeline + persist + audit)
curl -s -X POST http://localhost:8000/drivers/register \
  -H "X-API-Key: dev-api-key-change-me" \
  -F "driver_id=D0001" \
  -F "full_name=Nguyen Van A" \
  -F "image=@tests/fixtures/images/verify_face.jpg;type=image/jpeg"
```

Pipeline thật trên `/verify`: **detect** → **anti-spoof** → **align** → **embed** → load `reference_embedding` → **FaceMatching** (`verified` / `not_match`). Driver phải đã register. Anti-spoof fail → `SPOOF_DETECTED`; driver không tồn tại → `DRIVER_NOT_FOUND` (`processing_time_ms = 0`).

| `driver_id` | Ảnh | Kết quả kỳ vọng |
|-------------|-----|-----------------|
| đã register (vd. `D0001`) | cùng người / `verify_face.jpg` | `final_result: "verified"`, `similarity_score` ≥ `FACE_MATCH_THRESHOLD` (0.25) |
| đã register | khác người / không mặt / spoof | `not_match`, `NO_FACE_DETECTED`, hoặc `SPOOF_DETECTED` |
| chưa register (vd. `D999`) | bất kỳ | `DRIVER_NOT_FOUND` |

### Unit (§5.2)

| Feature | Lệnh |
|---------|------|
| Health | `pytest tests/unit/test_health.py -q` |
| Device (CPU-only) | `pytest tests/unit/test_device.py -q` |
| Verify API | `pytest tests/unit/test_verify.py tests/unit/test_face_verification_service.py -q` |
| FaceVerificationService (7.2) | `pytest tests/unit/test_face_verification_service.py -q` |
| Register API (pipeline + persist) | `pytest tests/unit/test_register.py -q` |
| DriverRegistrationService (6.3–6.4) | `pytest tests/unit/test_driver_registration_service.py -q` |
| Register audit (6.5) | `pytest tests/unit/test_register_audit_service.py -q` |
| ORM models | `pytest tests/unit/test_models_registry.py tests/unit/test_driver_model.py tests/unit/test_audit_models.py -q` |
| Repository | `pytest tests/unit/test_repository.py -q` |
| InsightFace detect loader (3.1) | `pytest tests/unit/test_insightface_loader.py -q` |
| InsightFace embedder loader (5.2) | `pytest tests/unit/test_insightface_embedder_loader.py -q` |
| MiniFASNetV2 loader | `pytest tests/unit/test_anti_spoof_loader.py tests/unit/test_minifasnet.py -q` |
| MiniFASNetV2 ↔ SFAS upstream parity | `pytest tests/unit/test_minifasnet_upstream_parity.py -q` |
| AntiSpoofing | `pytest tests/unit/test_anti_spoofing.py -q` |
| FaceDetector | `pytest tests/unit/test_face_detector.py -q` |
| FaceAlignment (5.1) | `pytest tests/unit/test_face_alignment.py -q` |
| FaceMatchingService (7.1) | `pytest tests/unit/test_face_matching_service.py -q` |
| FaceEmbedding (5.3) | `pytest tests/unit/test_face_embedding.py -q` |
| Image padding (detect, optional) | `pytest tests/unit/test_image_padding.py -q` |
| CFBD helpers | `pytest tests/unit/test_cfbd_dataset.py -q` |

### Integration (§5.3)

| Feature | Lệnh | Cần |
|---------|------|-----|
| Bảng `drivers` | `pytest tests/integration/test_drivers_table.py -q -rs` | Postgres §4.2 |
| Bảng audit | `pytest tests/integration/test_audit_tables.py -q -rs` | Postgres §4.2 |
| Repository | `pytest tests/integration/test_repositories.py -q -rs` | Postgres §4.2 |
| Verify + audit + MinIO | `pytest tests/integration/test_verify_audit.py -q -rs` | Postgres; MinIO cho 1 test §4.3 |
| Docker smoke | `pytest tests/integration/test_docker_smoke.py -m docker -q` | Dev overlay §4.6 + `fetch_models` + `./scripts/init-minio.sh` |
| FaceDetector (AI) | `pytest tests/integration/test_face_detector.py -m dataset -q -rs` | `fetch_models` §4.5 + dataset |
| AntiSpoofing (AI) | `pytest tests/integration/test_anti_spoofing.py -m dataset -q -rs` | `fetch_models` §4.5 + `verify_face.jpg` |
| FaceEmbedding V-01/V-02 (AI) | `pytest tests/integration/test_face_embedding.py -m dataset -q -rs` | `fetch_models` §4.5 + `data/CFBD/` |
| FaceVerificationService (7.2) | `pytest tests/integration/test_face_verification_service.py -m dataset -q -rs` | `fetch_models` §4.5 + `data/CFBD/` + `verify_face.jpg` |

---

## 8. Script vận hành (PLAN 10.4)

Script cho staging nội bộ — không thay thế `docs/OPERATIONS.md` production đầy đủ.

### 8.1 Seed driver mẫu

Đăng ký tài xế qua API (pipeline AI + persist Postgres + MinIO) — dùng trước demo verify hoặc sau reset DB.

**Điều kiện:** stack up (`§3` / `§4.6`), `alembic upgrade head`, `./scripts/init-minio.sh`, model có trong container (`fetch_models` + dev overlay hoặc volume production).

```bash
COMPOSE_DEV="-f docker-compose.yml -f docker-compose.dev.yml"
docker compose $COMPOSE_DEV up -d
docker compose $COMPOSE_DEV exec app alembic upgrade head
./scripts/init-minio.sh
./scripts/seed_sample_driver.sh
```

| Biến | Mặc định | Ghi chú |
|------|----------|---------|
| `DRIVER_ID` | `D0001` | = `demo_users.username` sau seed (CFBD model) |
| `DRIVER_FULL_NAME` | `Sample Driver` | |
| `SEED_IMAGE` | `tests/fixtures/images/verify_face.jpg` | |
| `BASE_URL` | `http://localhost:8000` | |
| `FORCE=1` | — | `demo_pair.py purge` trước seed |

Ghi đè cặp đã tồn tại: `FORCE=1 ./scripts/seed_sample_driver.sh` — login sau seed: `D0001` / `12345678` (mặc định `DEMO_DEFAULT_DRIVER_PASSWORD`).

### 8.2 Backup PostgreSQL

`pg_dump` nén gzip vào `backups/postgres/` (gitignored). Ưu tiên dump qua container `postgres`; fallback `pg_dump` trên host nếu `.env` trỏ `localhost:5432`.

```bash
docker compose up -d postgres
./scripts/backup_postgres.sh
# → backups/postgres/faceverify_db_20260617T082000Z.sql.gz
```

| Biến | Mặc định |
|------|----------|
| `BACKUP_DIR` | `backups/postgres` |
| `POSTGRES_*` | từ `.env` |

Khôi phục (dev — **ghi đè** schema/data hiện tại):

```bash
gunzip -c backups/postgres/faceverify_db_*.sql.gz | \
  docker compose exec -T postgres psql -U faceverify -d faceverify_db
```

Embedding nằm trong dump — không backup riêng file embedding. Chi tiết: [`docs/DEPLOYMENT.md`](DEPLOYMENT.md) §11.

### 8.3 Docker build sạch

Bỏ cache layer Docker khi nghi ngờ image lỗi thời sau đổi `Dockerfile` / `requirements.txt`. Pip cache mount vẫn có thể giữ wheel local (§3.2).

```bash
export DOCKER_BUILDKIT=1
./scripts/docker-build-clean.sh
# hoặc thủ công:
docker compose build --no-cache app && docker compose up -d app
```

Sau build sạch trên DB mới: `alembic upgrade head`, `./scripts/init-minio.sh`, `./scripts/seed_sample_driver.sh`.

| Biến | Mặc định | Ghi chú |
|------|----------|---------|
| `COMPOSE_FILE` | `docker-compose.yml:docker-compose.dev.yml` | Production: `COMPOSE_FILE=docker-compose.yml` |
| `UP_AFTER=0` | — | Chỉ build, không `up -d app` |

Log chi tiết: `DOCKER_BUILDKIT=1 docker compose build app --progress=plain 2>&1 | tee build.log` (§3.2).

---

## 7. Tài liệu liên quan

| Tài liệu | Nội dung |
|----------|----------|
| [`AGENT.md`](../AGENT.md) | DoD, template Run instructions |
| [`docs/TESTING.md`](TESTING.md) | Test case, tiêu chí pass/fail |
| [`docs/API.md`](API.md) | Contract HTTP |
| [`docs/DATABASE.md`](DATABASE.md) | Schema, Alembic §Migration |
| [`docs/DEPLOYMENT.md`](DEPLOYMENT.md) | Docker, env CPU-only |
| [`models/README.md`](../models/README.md) | Fetch InsightFace, layout path |
| [`data/README.md`](../data/README.md) | Dataset **CFBD** (Chinese Face and Body) |
