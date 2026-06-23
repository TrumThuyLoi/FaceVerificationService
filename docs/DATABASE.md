# Database Schema

Đặc tả schema PostgreSQL cho **Face Verification Service**.

**Tham chiếu:** `AGENT.md` (Database Standards), `docs/DECISIONS.md`, `docs/MODELS.md` (`vector(512)`). Nếu mâu thuẫn, ưu tiên `AGENT.md`.

**Engine:** PostgreSQL 16 + extension [pgvector](https://github.com/pgvector/pgvector) (`pgvector/pgvector:pg16` trong Docker).

---

## ER Diagram

```mermaid
erDiagram
    drivers {
        bigserial id PK
        varchar driver_id UK
        varchar full_name
        varchar reference_image_path
        vector_512 reference_embedding
        timestamptz created_at
        timestamptz updated_at
    }

    verify_requests {
        bigserial id PK
        uuid request_id UK
        varchar driver_id
        varchar input_image_path
        float live_score
        float similarity_score
        varchar final_result
        varchar error_code
        int processing_time_ms
        timestamptz created_at
    }

    register_requests {
        bigserial id PK
        uuid request_id UK
        varchar driver_id
        varchar full_name
        varchar input_image_path
        varchar final_result
        varchar error_code
        int processing_time_ms
        timestamptz created_at
    }

    drivers ||--o{ verify_requests : "driver_id (logical)"
    drivers ||--o{ register_requests : "driver_id (logical)"
```

**Quan hệ logic:** Bảng audit (`verify_requests`, `register_requests`) tham chiếu `driver_id` dạng string — **không** dùng foreign key tới `drivers`, vì cần ghi log khi `DRIVER_NOT_FOUND` hoặc register thất bại trước khi tạo bản ghi driver.

---

## Extension

Extension `vector` (pgvector) **bắt buộc** trước khi tạo cột `vector(512)`.

- **Trên DB thật:** do Alembic tạo — xem revision `0001_create_drivers` trong §Migration.
- **DDL tham chiếu** (nếu đọc spec, không chạy tay trên production):

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

---

## DDL

> **Đặc tả tham chiếu:** DDL dưới đây mô tả **schema đích** (ER + review). Schema **thực thi** trên PostgreSQL nằm trong `migrations/versions/` và được áp bằng `alembic upgrade head` — xem §Migration. Không `CREATE TABLE` thủ công trên production.

---

## Kiểu dữ liệu `reference_embedding`

| Lựa chọn | Quyết định |
|----------|------------|
| `vector` (pgvector) | **Dùng** — cosine similarity, index HNSW/IVFFlat khi cần scale |
| `bytea` | Không — khó query/so sánh trong SQL |
| `jsonb` | Không — overhead, không tận dụng pgvector |

- Embedding được **normalize L2** trước khi lưu (theo `AGENT.md`).
- Không lưu embedding dưới dạng file — chỉ trong PostgreSQL.
- **Dimension:** `vector(512)` — chốt theo embedding model ArcFace (512-dim, xem `AGENT.md` Database Standards).

---

## Bảng

### `drivers`

Lưu metadata tài xế và embedding gốc (đăng ký thành công).

```sql
CREATE TABLE drivers (
    id                  BIGSERIAL PRIMARY KEY,
    driver_id           VARCHAR(64) NOT NULL,
    full_name           VARCHAR(255) NOT NULL,
    reference_image_path VARCHAR(512) NOT NULL,
    reference_embedding vector(512) NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_drivers_driver_id UNIQUE (driver_id)
);

CREATE INDEX idx_drivers_created_at ON drivers (created_at);
```

| Cột | Mô tả |
|-----|-------|
| `driver_id` | ID nghiệp vụ, unique |
| `reference_image_path` | MinIO **object key** (không gồm bucket), ví dụ `D001/reference.jpg` |
| `reference_embedding` | Vector đã normalize |

Bucket ảnh gốc: `MINIO_BUCKET_DRIVERS` (env). DB chỉ lưu object key.

---

### `verify_requests`

Audit mỗi request `POST /verify` — ghi **bất đồng bộ** sau response vào PostgreSQL (**mọi request**, kể cả `INVALID_IMAGE`). Upload ảnh MinIO chỉ khi không `INVALID_IMAGE` (kể cả `DRIVER_NOT_FOUND`, lỗi pipeline).

```sql
CREATE TABLE verify_requests (
    id                  BIGSERIAL PRIMARY KEY,
    request_id          UUID NOT NULL,
    driver_id           VARCHAR(64) NOT NULL,
    input_image_path    VARCHAR(512),
    live_score         DOUBLE PRECISION,
    similarity_score    DOUBLE PRECISION,
    final_result        VARCHAR(32),
    error_code          VARCHAR(64),
    processing_time_ms  INTEGER,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_verify_requests_request_id UNIQUE (request_id)
);

CREATE INDEX idx_verify_requests_driver_id ON verify_requests (driver_id);
CREATE INDEX idx_verify_requests_created_at ON verify_requests (created_at);
```

| Cột | Mô tả |
|-----|-------|
| `request_id` | UUID từ API response |
| `input_image_path` | MinIO object key khi upload thành công, ví dụ `2026/06/08/{request_id}.jpg`; `null` nếu `INVALID_IMAGE` hoặc upload thất bại |
| `live_score` | Có giá trị nếu đã chạy anti-spoof (cao = người thật) |
| `similarity_score` | Có giá trị nếu đã so sánh embedding |
| `final_result` | `verified` hoặc `not_match` khi pipeline thành công; `null` khi thất bại |
| `error_code` | Mã lỗi chuẩn (`DRIVER_NOT_FOUND`, `SPOOF_DETECTED`, ...); `null` khi thành công |
| `processing_time_ms` | Thời gian pipeline do orchestrator đo (detect → match); **chỉ audit** — không trả về client. Pre-check fail (`DRIVER_NOT_FOUND`, …) hoặc `INVALID_IMAGE`: **`0`** |

Bucket ảnh verify: `MINIO_BUCKET_VERIFY` (env). Upload ảnh audit MinIO khi không `INVALID_IMAGE` (kể cả `DRIVER_NOT_FOUND`).

---

### `register_requests`

Audit mỗi request `POST /drivers/register` — ghi **bất đồng bộ** sau response vào PostgreSQL (**mọi request**, kể cả `INVALID_IMAGE`). Upload ảnh MinIO chỉ khi không `INVALID_IMAGE` (kể cả pre-check / pipeline thất bại).

```sql
CREATE TABLE register_requests (
    id                  BIGSERIAL PRIMARY KEY,
    request_id          UUID NOT NULL,
    driver_id           VARCHAR(64) NOT NULL,
    full_name           VARCHAR(255) NOT NULL,
    input_image_path    VARCHAR(512),
    final_result        VARCHAR(32),
    error_code          VARCHAR(64),
    processing_time_ms  INTEGER,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_register_requests_request_id UNIQUE (request_id)
);

CREATE INDEX idx_register_requests_driver_id ON register_requests (driver_id);
CREATE INDEX idx_register_requests_created_at ON register_requests (created_at);
```

| Cột | Mô tả |
|-----|-------|
| `input_image_path` | Object key khi upload MinIO thành công (không `INVALID_IMAGE`; kể cả `DRIVER_ALREADY_EXISTS`, lỗi pipeline); `null` nếu `INVALID_IMAGE` hoặc upload thất bại |
| `final_result` | `registered` khi thành công; `null` khi thất bại |
| `error_code` | Mã lỗi chuẩn (`SPOOF_DETECTED`, `DRIVER_ALREADY_EXISTS`, ...); `null` khi thành công |
| `processing_time_ms` | Thời gian pipeline do orchestrator đo; **chỉ audit** — không trả về client. Pre-check fail (`DRIVER_ALREADY_EXISTS`, …) hoặc `INVALID_IMAGE`: **`0`** |

---

### `demo_users` (Demo Web UI — Phase 11)

Tài khoản **user demo** cho web UI — **tách** bảng `drivers` (face pipeline). **Phase 12:** không gộp schema; signup orchestration tạo cả hai (`driver_id` = `username`). Đặc tả: [`docs/DEMO_UI.md`](DEMO_UI.md).

```sql
CREATE TABLE demo_users (
    id              BIGSERIAL PRIMARY KEY,
    username        VARCHAR(64) NOT NULL,
    password_hash   VARCHAR(255) NOT NULL,
    role            VARCHAR(16) NOT NULL DEFAULT 'user',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_demo_users_username UNIQUE (username)
);
```

| Cột | Mô tả |
|-----|-------|
| `username` | Unique — **Phase 12.4b:** nhập lúc signup; đồng thời là `drivers.driver_id` (user thường) |
| `password_hash` | bcrypt — **không** lưu plaintext; **không** chuyển sang `drivers` |
| `role` *(Phase 12)* | `user` \| `admin` — admin seed; user tạo qua signup |

Bật route: `DEMO_UI_ENABLED=true` — xem [`.env.example`](../.env.example).

---

## Index & Constraint (tóm tắt)

| Bảng | Unique | Index |
|------|--------|-------|
| `drivers` | `driver_id` | `created_at` |
| `verify_requests` | `request_id` | `driver_id`, `created_at` |
| `register_requests` | `request_id` | `driver_id`, `created_at` |
| `demo_users` | `username` | — |

---

## Object key (MinIO)

DB chỉ lưu **object key**, không lưu bucket name.

| Bảng / field | Bucket (env) | Pattern object key |
|--------------|--------------|-------------------|
| `drivers.reference_image_path` | `MINIO_BUCKET_DRIVERS` | `{driver_id}/reference.jpg` |
| `verify_requests.input_image_path` | `MINIO_BUCKET_VERIFY` | `{yyyy}/{mm}/{dd}/{request_id}.jpg` |
| `register_requests.input_image_path` | `MINIO_BUCKET_REGISTER` | `{yyyy}/{mm}/{dd}/{request_id}.jpg` (audit MinIO — không `INVALID_IMAGE`) |

Chi tiết: `docs/DEPLOYMENT.md` §7.2.

---

## Migration (Alembic)

**Nguồn canonical** cho workflow migration — các tài liệu khác (`README.md`, `docs/DEPLOYMENT.md`, `docs/RUN.md`) link về đây.

### Alembic là gì?

[Alembic](https://alembic.sqlalchemy.org/) version-control **schema PostgreSQL**: mỗi thay đổi DDL (bảng, index, extension) là một **revision** trong `migrations/versions/`. Lệnh `alembic upgrade head` áp các revision chưa chạy lên DB; bảng `alembic_version` ghi revision hiện tại.

Alembic **không** chạy app, **không** seed data — chỉ migrate schema. ORM (`app/db/models.py`) và migration nên đồng bộ; DSN đọc từ `.env` qua `migrations/env.py` (override `alembic.ini`).

| Thành phần | Vai trò |
|------------|---------|
| `alembic.ini` | Cấu hình Alembic (script location = `migrations/`) |
| `migrations/env.py` | Kết nối DB từ `get_settings().database_url` |
| `migrations/versions/*.py` | DDL thực thi từng bước |
| `app/db/models.py` | SQLAlchemy ORM — metadata cho autogenerate / đối chiếu |

### DDL (§ trên) vs `migrations/versions/`

| | § DDL trong file này | `migrations/versions/` |
|--|----------------------|-------------------------|
| Mục đích | Spec đích — cả 3 bảng MVP | Schema **đang có** trên DB |
| Cập nhật | Khi thiết kế schema thay đổi | Mỗi implement Phase → revision mới |
| Production | Không chạy SQL tay | `alembic upgrade head` |

Phase 2 triển khai **từng bảng** (revision riêng), không gom một migration cho cả 3 bảng.

### Khi nào chạy

| Tình huống | Hành động |
|------------|-----------|
| Setup lần đầu / clone repo | `alembic upgrade head` sau khi Postgres healthy |
| Pull code có revision mới | Chạy lại `alembic upgrade head` (sau `docker compose up -d --build` nếu dùng Docker) |
| Trước integration test `-m db` | DB phải ở `head` |
| Thêm/sửa bảng | Tạo revision mới (§Tạo revision), không sửa DDL trực tiếp trên production |

### Lệnh chuẩn

**Docker (khuyến nghị — giống production):**

```bash
docker compose up -d --build          # image app phải có alembic.ini + migrations/
docker compose exec app alembic upgrade head
```

**Local venv (dev):**

```bash
docker compose up -d postgres         # Postgres publish :5432 trong compose
source .venv/bin/activate
pip install -r requirements.txt       # alembic, pgvector, psycopg2
alembic upgrade head                  # POSTGRES_HOST=localhost (mặc định từ .env)
```

**Kiểm tra:**

```bash
docker compose exec app alembic current
docker compose exec postgres psql -U faceverify -d faceverify_db -c "\dt"
```

### Revisions hiện có

| Revision | File | Nội dung | Trạng thái |
|----------|------|----------|------------|
| `0001_create_drivers` | `migrations/versions/0001_create_drivers.py` | `CREATE EXTENSION vector` + bảng `drivers` | ✅ Phase 2 |
| `0002_create_verify_requests` | `migrations/versions/0002_create_verify_requests.py` | Bảng `verify_requests` | ✅ Phase 2 |
| `0003_create_register_requests` | `migrations/versions/0003_create_register_requests.py` | Bảng `register_requests` | ✅ Phase 2 |
| `0004_rename_live_score` | `migrations/versions/0004_rename_live_score.py` | Đổi cột `verify_requests.spoof_score` → `live_score` | ✅ Phase 4.4 |
| `0005_create_demo_users` | `migrations/versions/0005_create_demo_users.py` | Bảng `demo_users` | ✅ Phase 11.1 |
| `0006_demo_users_role` | `migrations/versions/0006_demo_users_role.py` | Cột `role` + seed admin | ✅ Phase 12.1 |

Cập nhật bảng này mỗi khi thêm revision.

### Tạo revision mới

Sau khi thêm/sửa model trong `app/db/models.py`:

```bash
# Gợi ý tên: 0002_create_verify_requests
alembic revision -m "create verify_requests"
# Chỉnh file migrations/versions/<rev>_*.py — pgvector thường cần viết tay
alembic upgrade head
```

Tuỳ chọn autogenerate (so sánh ORM vs DB):

```bash
alembic revision --autogenerate -m "describe change"
# Luôn review diff — autogenerate có thể bỏ sót pgvector / index
```

**Quy tắc:** không sửa revision đã merge/deploy; không `CREATE TABLE` tay trên production; downgrade chỉ dùng khi dev cần rollback (`alembic downgrade -1`).

---

## Repository mapping

| Repository | Bảng | Ghi chú |
|------------|------|---------|
| `DriverRepository` | `drivers` | CRUD driver + embedding |
| `VerifyRequestRepository` | `verify_requests` | Insert async sau `/verify` |
| `RegisterRequestRepository` | `register_requests` | Insert async sau `/drivers/register` |
| `ImageStorageService` | MinIO + audit paths | Verify audit → `MINIO_BUCKET_VERIFY`; register audit → `MINIO_BUCKET_REGISTER`; reference → `MINIO_BUCKET_DRIVERS` |
