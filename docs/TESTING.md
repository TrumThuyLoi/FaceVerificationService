# Testing Specification

Đặc tả kiểm thử cho **Face Verification Service** — test case tối thiểu, tiêu chí pass/fail, phạm vi unit/integration, dataset mẫu và mục tiêu latency.

**Tham chiếu:** [`AGENT.md`](../AGENT.md) (Definition Of Done, Performance Targets, Error Codes), [`docs/API.md`](API.md), [`docs/MODELS.md`](MODELS.md) (threshold, benchmark), [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) (pipeline, early exit), [`docs/DATABASE.md`](DATABASE.md) (audit), [`docs/DECISIONS.md`](DECISIONS.md) (ADR-1 CPU-only, ADR-2 async audit, ADR-4 largest face), [`docs/DEPLOYMENT.md`](DEPLOYMENT.md).

Nếu mâu thuẫn về hành vi API hoặc error code, ưu tiên [`AGENT.md`](../AGENT.md) và [`docs/API.md`](API.md).

---

## 1. Mục tiêu kiểm thử

| Mục tiêu | Mô tả |
|----------|-------|
| **Đúng nghiệp vụ** | Verify/register trả đúng `final_result`, error code và response format |
| **An toàn sinh trắc** | Giới hạn false accept (FAR), false reject (FRR) và spoof lọt theo ngưỡng đã benchmark |
| **Hiệu năng CPU** | Đo latency verify trên CPU khi cần — **không SLA** |
| **Ổn định pipeline** | Early exit đúng thứ tự; không bypass anti-spoofing; audit ghi đủ theo Pattern 5 |
| **Definition Of Done** | Theo loại task trong [`AGENT.md`](../AGENT.md) → Definition Of Done (feature: unit test; model: benchmark; docs: khớp spec) |

---

## 2. Phạm vi unit test vs integration test

### 2.1 Unit test

**Mục đích:** Kiểm tra logic cô lập, nhanh, không phụ thuộc GPU/DB/MinIO thật.

| Thành phần | Nội dung kiểm tra | Mock / stub |
|------------|-------------------|-------------|
| `FaceMatchingService` | Cosine similarity, ngưỡng `FACE_MATCH_THRESHOLD` → `verified` / `not_match` | Vector numpy cố định |
| Orchestrator (`FaceVerificationService`, `DriverRegistrationService`) | Thứ tự gọi service con, early exit, `processing_time_ms` | Mock toàn bộ service con + repository |
| `DriverRepository`, `VerifyRequestRepository`, `RegisterRequestRepository` | Query/insert đúng schema | SQLite in-memory hoặc mock session |
| API layer | Validate input, `X-API-Key`, response envelope, HTTP status | Mock orchestrator |
| `ImageStorageService` | Object key pattern, bucket đúng env | Mock MinIO client |
| Config / utils | Đọc env, format response | Env tạm hoặc `monkeypatch` |

**Không bắt buộc load model AI** trong unit test — dùng mock output (bbox, `live_score`, embedding) cho orchestrator.

**Vị trí đề xuất:** `tests/unit/` (theo cấu trúc [`PLAN.md`](../PLAN.md)).

### 2.2 Integration test

**Mục đích:** Xác nhận luồng end-to-end qua HTTP, DB và (tuỳ chọn) MinIO; inference thật khi có model.

| Lớp | Nội dung | Hạ tầng |
|-----|----------|---------|
| **API integration** | `POST /verify`, `POST /drivers/register`, `GET /health` | Stack Docker + pytest trên **host** (`.env` §2 [`docs/RUN.md`](RUN.md)); hoặc `TestClient` unit cho handler mock |
| **Repository integration** | Ghi/đọc `drivers`, `verify_requests`, `register_requests`, `vector(512)` | PostgreSQL + pgvector |
| **Storage integration** | Upload audit/reference, object key | MinIO test hoặc mock S3-compatible |
| **Pipeline integration (AI)** | Detect → anti-spoof → align → embed → match với ảnh fixture | `python scripts/fetch_models.py`; path host `models/insightface/buffalo_l`; CPU-only — xem [`docs/RUN.md`](RUN.md) §5.3 |
| **Audit async** | Sau response, bản ghi audit xuất hiện trong DB; ảnh MinIO theo quy tắc `INVALID_IMAGE` | Poll DB / MinIO với timeout ngắn |

**Vị trí đề xuất:** `tests/integration/`.

### 2.3 Benchmark / performance test

Tách khỏi unit/integration thông thường — benchmark latency/accuracy trên CPU khi cần (không bắt buộc mỗi PR).

| Loại | Mục đích | Ghi chú |
|------|----------|---------|
| **Latency benchmark** | Đo verify end-to-end trên CPU | Ghi log — xem §4.3; **không SLA** |
| **Accuracy benchmark** | FAR, FRR, BPCER, APCER trên dataset chuẩn | So sánh với [`docs/MODELS.md`](MODELS.md) §5.1–§5.2 |
| **Regression model** | Sau đổi weight hoặc ngưỡng | Bắt buộc trước go-live / đổi model |

**Vị trí đề xuất:** `tests/benchmark/` hoặc script ngoài repo CI (chạy thủ công). Đã có: `python scripts/benchmark_cfbd.py`, `pytest tests/benchmark/ -m benchmark`.

---

## 3. Test case tối thiểu

Các case dưới đây là **bắt buộc** trước go-live. Mỗi case nên có ít nhất một integration test (API hoặc orchestrator + fixture ảnh); case thuần logic có thể chỉ unit test.

### 3.1 `POST /verify`

| ID | Kịch bản | Input | Kỳ vọng HTTP | Kỳ vọng body |
|----|----------|-------|--------------|--------------|
| V-01 | Ảnh **đúng** tài xế | `driver_id` đã register, ảnh cùng người (probe khác góc/ánh sáng với reference) | `200` | `success: true`, `final_result: "verified"`, `similarity_score` ≥ `FACE_MATCH_THRESHOLD`, `live_score` ≥ `ANTI_SPOOF_THRESHOLD` |
| V-02 | Ảnh **sai** tài xế | `driver_id` hợp lệ, ảnh người khác (live, có mặt) | `200` | `success: true`, `final_result: "not_match"`, `similarity_score` &lt; `FACE_MATCH_THRESHOLD` |
| V-03 | **Không có mặt** | Ảnh phong cảnh / object, không face | `200` | `success: false`, `error.code: "NO_FACE_DETECTED"`; không có `similarity_score` |
| V-04 | **Nhiều mặt** | Ảnh ≥ 2 khuôn mặt | `200` | Pipeline **không** lỗi vì multi-face — chọn **bbox diện tích lớn nhất** ([`docs/DECISIONS.md`](DECISIONS.md) ADR-4); kết quả `verified` / `not_match` / lỗi vision tùy ảnh |
| V-05 | **Spoof** | Ảnh in/ màn hình / mask (tập spoof) | `200` | `success: false`, `error.code: "SPOOF_DETECTED"`, `live_score` &lt; `ANTI_SPOOF_THRESHOLD`; **không** có `similarity_score` |
| V-06 | **Driver không tồn tại** | `driver_id` chưa register | `200` | `success: false`, `error.code: "DRIVER_NOT_FOUND"`; audit: `processing_time_ms = 0` |
| V-07 | **File không phải ảnh** | Upload `.txt`, `.pdf`, bytes ngẫu nhiên | `200` | `success: false`, `error.code: "INVALID_IMAGE"` |
| V-08 | **Sai định dạng ảnh** | `.webp`, `.bmp` (ngoài jpg/jpeg/png) | `200` | `success: false`, `error.code: "INVALID_IMAGE"` |
| V-09 | **Vượt kích thước** | File &gt; `MAX_IMAGE_SIZE_MB` | `200` | `success: false`, `error.code: "INVALID_IMAGE"` |
| V-10 | **Thiếu/sai API key** | Không header hoặc sai `X-API-Key` | `401` | `error.code: "UNAUTHORIZED"` |

**Early exit (verify):** V-03 dừng sau detect; V-05 sau anti-spoof — không chạy align/embed/match ([`docs/ARCHITECTURE.md`](ARCHITECTURE.md) §8).

### 3.2 `POST /drivers/register`

| ID | Kịch bản | Input | Kỳ vọng HTTP | Kỳ vọng body |
|----|----------|-------|--------------|--------------|
| R-01 | **Đăng ký thành công** | `driver_id` mới, ảnh live có một mặt rõ | `200` | `success: true`, `reference_image_path` dạng `{driver_id}/reference.jpg`; bản ghi `drivers` + embedding `vector(512)` |
| R-02 | **Driver đã tồn tại** | `driver_id` đã có trong `drivers` | `200` | `success: false`, `error.code: "DRIVER_ALREADY_EXISTS"`; `processing_time_ms = 0` |
| R-03 | **Không có mặt** | Ảnh không face | `200` | `success: false`, `error.code: "NO_FACE_DETECTED"` |
| R-04 | **Nhiều mặt** | Ảnh multi-face | `200` | Chọn mặt lớn nhất; đăng ký thành công nếu ảnh hợp lệ |
| R-05 | **Spoof** | Ảnh spoof | `200` | `success: false`, `error.code: "SPOOF_DETECTED"` |
| R-06 | **File không phải ảnh / sai format / quá lớn** | Tương tự V-07–V-09 | `200` | `success: false`, `error.code: "INVALID_IMAGE"` |
| R-07 | **Thiếu/sai API key** | — | `401` | `error.code: "UNAUTHORIZED"` |

### 3.3 `GET /health`

| ID | Kịch bản | Kỳ vọng |
|----|----------|---------|
| H-01 | Service healthy | `200`, `data.status: "ok"`, `data.device: "cpu"` |
| H-02 | Không yêu cầu auth | Gọi không có `X-API-Key` vẫn `200` |

### 3.4 Audit (integration bổ sung)

| ID | Kịch bản | Kỳ vọng |
|----|----------|---------|
| A-01 | Mọi request verify/register | Có bản ghi trong `verify_requests` / `register_requests` (poll sau response) |
| A-02 | `INVALID_IMAGE` | Audit PostgreSQL có; `input_image_path` = `null`; **không** upload MinIO |
| A-03 | `DRIVER_NOT_FOUND` / lỗi pipeline (không `INVALID_IMAGE`) | Audit có; upload ảnh audit MinIO (async) |
| A-04 | Pre-check fail | `processing_time_ms = 0` trong audit |

Chi tiết cột audit: [`docs/DATABASE.md`](DATABASE.md).

---

## 4. Tiêu chí pass/fail

### 4.1 API & pipeline (functional)

| Tiêu chí | Pass | Fail |
|----------|------|------|
| Response format | Luôn có `success`, `request_id`, `data`, `error` ([`docs/API.md`](API.md)) | Thiếu field hoặc sai kiểu |
| Error code | Chỉ dùng mã chuẩn [`AGENT.md`](../AGENT.md) | Mã/message tự phát |
| `not_match` vs lỗi | `not_match`: `success: true`; lỗi pipeline: `success: false` | Nhầm lẫn hai trạng thái |
| Anti-spoof | Không có nhánh bypass trong code/test production | Spoof đi qua align/embed |
| Multi-face | Không trả lỗi chỉ vì nhiều mặt; xử lý mặt lớn nhất | Reject cứng multi-face (trái ADR-4) |
| Test case §3 | **100%** case V-01–V-10, R-01–R-07, H-01–H-02 pass trên môi trường tích hợp | Bất kỳ case bắt buộc nào fail |

### 4.2 Độ chính xác sinh trắc (accuracy)

Ngưỡng vận hành mặc định: `FACE_MATCH_THRESHOLD=0.25`, `ANTI_SPOOF_THRESHOLD=0.3` ([`docs/MODELS.md`](MODELS.md) §4). Ngưỡng **0.5** trong [`docs/MODELS.md`](MODELS.md) §5.1 chỉ dùng đo benchmark — không dùng làm tiêu chí pass go-live trừ khi team đổi env có chủ đích.

| Metric | Định nghĩa | Ngưỡng pass (go-live) | Nguồn benchmark |
|--------|------------|----------------------|-----------------|
| **False Accept Rate (FAR)** | Impostor được `verified` nhầm | ≤ **1%** @ `FACE_MATCH_THRESHOLD` khuyến nghị (tham chiếu `drivers_250_fn`: TAR @ FAR=1% 97.9%) | [`docs/MODELS.md`](MODELS.md) §5.2 |
| **False Reject Rate (FRR)** | Genuine bị `not_match` | EER ≤ **5%** trên tập benchmark nội bộ / CFBD (chạy lại sau khi có metric) | [`docs/MODELS.md`](MODELS.md) §5.2 |
| **BPCER** (live bị reject spoof) | Live bị `SPOOF_DETECTED` | ≤ **10%** @ ngưỡng anti-spoof đã chọn (tham chiếu `face_antispoofing_vn`: BPCER 3.0% @ 0.3) | [`docs/MODELS.md`](MODELS.md) §5.1 |
| **APCER** (spoof lọt) | Spoof được coi live | Ghi nhận và theo dõi; **không** coi là blocker MVP nếu ≤ **60%** @ 0.3 trên `face_antispoofing_vn` — pilot có điều kiện, siết ngưỡng khi có dữ liệu spoof nội bộ | [`docs/MODELS.md`](MODELS.md) §5.1, §8 |

**False accept** = impostor nhận `verified` (rủi ro bảo mật cao — ưu tiên siết).  
**False reject** = genuine nhận `not_match` (ảnh hưởng trải nghiệm tài xế).

Khi hiệu chỉnh ngưỡng env, **chạy lại benchmark** trên cùng protocol và cập nhật kết quả trong [`docs/MODELS.md`](MODELS.md).

### 4.3 Latency (performance)

Triển khai **CPU-only** — **không có SLA latency**.

| Metric | Môi trường | Ghi chú |
|--------|------------|---------|
| Verify end-to-end | CPU, model warmup, stack Docker | Ghi log / benchmark — không ngưỡng pass/fail |
| Audit async | Mọi môi trường | Không tính vào latency response ([`docs/DECISIONS.md`](DECISIONS.md) ADR-2) |

**Điều kiện đo latency (khi benchmark):**

- Model đã load + warmup tại startup ([`docs/MODELS.md`](MODELS.md) §6)
- Ảnh đầu vào chuẩn: `tests/fixtures/images/verify_face.jpg` (640×480 JPEG — docker smoke)
- Warmup request: ≥ 10 request trước khi đo; mẫu ≥ 100 request verify thành công
- Đọc `processing_time_ms` từ bảng `verify_requests` (không có trong HTTP response)

**Script (PLAN 9.2):** `python scripts/profile_verify_latency.py` — per-stage breakdown trên host; Docker stack đo `verify_requests.processing_time_ms` khi compose up + Postgres host reachable. Kết quả: `data/profile_verify_latency_latest.json`.

**Unit (PLAN 9.3):** `pytest tests/unit/test_image_validation.py tests/unit/test_audit_latency_budget.py -q` — oversize → `INVALID_IMAGE` + `processing_time_ms=0`; audit qua `BackgroundTasks.add_task`, không gồm I/O audit trong `processing_time_ms`.

| Môi trường | Fixture | Total (mean / p50) | Ghi chú |
|------------|---------|-------------------|---------|
| Host pipeline | `verify_face.jpg` | **442 ms / 439 ms** | detect ~317 ms, embed ~81 ms, anti-spoof ~44 ms |
| Host orchestrator | cùng fixture | **393 ms / 385 ms** | `FaceVerificationService.processing_time_ms` |
| Docker stack | cùng fixture | *(chạy khi stack up)* | `pytest tests/integration/test_verify_latency_docker.py -m docker` |

Không SLA — số liệu trên CPU dev local; chạy lại sau đổi model hoặc trước release.

---

## 5. Dataset mẫu cần chuẩn bị

Dataset **không** commit ảnh khuôn mặt thật vào git public — lưu nội bộ hoặc mount volume khi chạy test.

### 5.0 Dataset local — `data/CFBD`

**Chinese Face and Body Dataset (CFBD)** — **117 model**, **2 195** ảnh trên release đủ (lab + personal, mặt + toàn thân); bản local có thể ít hơn — xem [`data/README.md`](../data/README.md). Mô tả: [SciDB](https://www.scidb.cn/en/detail?dataSetId=6a94311dfe3d4a5684085e4c37949b0f). Tải: [OSF nb963](https://osf.io/nb963/overview). **Giải nén nguyên bản** vào `data/CFBD/` (ảnh trong `Stimuli/`; metadata trong `Experimental results/`).

| Biến env | Mặc định |
|----------|----------|
| `DATASET_CFBD_PATH` | `data/CFBD` (root bản giải nén; ảnh tại `Stimuli/`) |

Helper `tests/datasets/cfbd.py` quét `Stimuli/`; label = cột **`model`** (`D0001`, …) — xem [`data/README.md`](../data/README.md). Integration `-m dataset` dùng subset cố định — không quét full tập mỗi PR.

**Quy ước `driver_id` trong test:**

| Phạm vi | Ví dụ | Ghi chú |
|---------|-------|---------|
| Demo UI / signup / smoke / CFBD | `D0001`, `D0002`, … | `app.demo.defaults.DEMO_CFBD_DRIVER_ID_SMOKE`; `tests/support/demo_pair.py` |
| Face API contract (unit/integration) | `D001` | `tests/support/face_api_ids.FACE_API_GENERIC_DRIVER_ID` — **không** đổi sang `D0001` |
| Benchmark latency | `LATENCY_PROFILE` | `tests/benchmark/verify_latency.py` |

Registry benchmark (phase 8): `data/manifest.csv` — cột `identity` = **`model` đầy đủ**, `path` = `data/CFBD/Stimuli/...`; regenerate: `python scripts/build_manifest.py`.

### 5.1 Cấu trúc dataset & fixture

**CFBD (PII — gitignore):**

```
data/
├── CFBD/                       # Giải nén nguyên bản OSF
│   ├── Stimuli/                # Ảnh *.jpg — pipeline test/benchmark
│   └── Experimental results/   # MetaData.csv, TraitRatings.csv, …
└── manifest.csv                # Registry reference + probe_live (tuỳ chọn; chưa spoof)
```

**Smoke / CI (committed):**

```
tests/fixtures/images/
├── minimal.jpg                 # No face (blank JPEG)
├── verify_face.jpg             # Docker smoke — regenerate: scripts/generate_test_fixtures.py
├── no_face/                    # Synthetic
└── invalid/                    # .txt, wrong format, …
```

Subset PII (`genuine/`, `impostor/`, `spoof/`, …) nếu có — gitignore; full sweep dùng `manifest.csv` + `Stimuli/`, không maintain `pairs.json` tay.

### 5.2 Tập dữ liệu benchmark (tham chiếu)

| Tập | Vai trò | Dùng cho |
|-----|---------|----------|
| **`CFBD`** | Dataset repo — integration `-m dataset`, within-**model** variation (lab/personal, nhiều tuổi chụp) | Detect; embedding V-01/V-02 (`tests/integration/test_face_embedding.py`); benchmark verify (khi có script) |
| **`face_antispoofing_vn`** | Live + spoof người Việt | BPCER + APCER anti-spoof |
| **`drivers_250_fn`** *(nội bộ, lịch sử)* | Tài xế thực địa — benchmark deploy cũ | Tham chiếu metric trong [`docs/MODELS.md`](MODELS.md) §5 |

Chi tiết metric: [`docs/MODELS.md`](MODELS.md) §5.

### 5.3 Fixture tối thiểu cho CI / integration

| Nhóm | Số lượng tối thiểu | Ghi chú |
|------|-------------------|---------|
| Identity đăng ký | ≥ 2 `driver_id` | 1 dùng happy path, 1 dùng impostor |
| Ảnh genuine / impostor | ≥ 2 cặp mỗi identity | V-01, V-02 |
| Spoof | ≥ 3 ảnh | In, màn hình, (tuỳ chọn) mask |
| No face | ≥ 2 ảnh | V-03, R-03 |
| Multi-face | ≥ 1 ảnh | V-04, R-04 — ghi rõ bbox nào được chọn (optional assert) |
| Invalid files | ≥ 3 file | `.txt`, oversize, wrong extension |

**Seed test:** script hoặc fixture SQL tạo driver mẫu trước integration test; dọn dẹp sau test (transaction rollback hoặc DB riêng).

### 5.4 Quyền riêng tư (PII)

- Ảnh khuôn mặt là dữ liệu nhạy cảm — chỉ lưu trên storage nội bộ / volume CI riêng
- Không đưa ảnh tài xế thật vào log hoặc artifact CI công khai
- Retention fixture: theo chính sách nội bộ (xem [`docs/SECURITY.md`](SECURITY.md) khi có)

---

## 6. Công cụ và cách chạy

### 6.1 Stack đề xuất

| Công cụ | Mục đích |
|---------|----------|
| **pytest** | Runner chính |
| **pytest-asyncio** | Test background task / async audit (nếu cần) |
| **httpx** / Starlette `TestClient` | Unit API; integration HTTP smoke (`test_docker_smoke.py`) |
| **Docker Compose** | Postgres + MinIO + app — canonical: [`docs/RUN.md`](RUN.md) §3, §5.3 |

*Ghi chú:* repo có `tests/benchmark/` (marker `benchmark`) — chạy thủ công / trước release; không bắt buộc mỗi PR.

### 6.2 Lệnh (khi đã có code test)

```bash
# Unit — nhanh, không model
pytest tests/unit -q

# Integration — cần DB (+ model cho AI pipeline)
pytest tests/integration -q --tb=short

# Toàn bộ (0 skip): dev overlay + migrate + MinIO — checklist docs/RUN.md §5.5
#   COMPOSE_DEV="-f docker-compose.yml -f docker-compose.dev.yml"
#   docker compose $COMPOSE_DEV up -d && ./scripts/init-minio.sh
#   docker compose $COMPOSE_DEV exec app alembic upgrade head && pytest tests/ -q -rs
# pytest.ini loại -m benchmark mặc định (~264 tests); benchmark riêng: pytest tests/ -m benchmark -q
pytest tests/ -q -rs

# Integration API contract (docs/TESTING.md §3 — mock AI)
pytest tests/integration/test_api_contract.py -m integration_api -q -rs

# Integration AI contract (real models + fixtures)
pytest tests/integration/test_api_contract.py -m integration_ai -q -rs

# Benchmark — CFBD accuracy/latency (manual / pre-release; không bắt buộc mỗi PR)
python scripts/benchmark_cfbd.py              # full accuracy + latency
python scripts/profile_verify_latency.py      # verify latency fixture (PLAN 9.2)
python scripts/benchmark_cfbd.py --skip-latency   # accuracy only (~15–20 min CPU)
pytest tests/benchmark/ -m benchmark -q       # quick subset (5 models; default)
BENCHMARK_FULL=1 pytest tests/benchmark/ -m benchmark -q   # full CFBD (~17 min)
```

Biến test dùng `.env` host (copy từ `.env.example`) — xem checklist [`docs/RUN.md`](RUN.md) §5.5; không commit credential production.

### 6.3 CI (GitHub Actions)

Workflow: [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) — PLAN 10.2.

| Job | Nội dung | Lệnh |
|-----|----------|------|
| **unit** | Mọi PR | `pytest tests/unit -q` |
| **integration-api** | V-02–V-10, R-01–R-07 mocked, H-*, A-* | Postgres + MinIO trên runner; `alembic upgrade head`; `pytest tests/integration/test_api_contract.py -m integration_api -q -rs` |
| **integration-ai** | V-01–V-05, R-01, R-03–R-05 | Không trên PR — CPU + model + fixtures |
| **benchmark** | Latency + accuracy regression | Không trên PR — trước release |

Local reproduce integration-api: [`docs/RUN.md`](RUN.md) §5.6 (`./scripts/ci-integration-api.sh`).

Theo [`docs/DECISIONS.md`](DECISIONS.md) ADR-1: inference chỉ CPU.

---

## 7. Definition Of Done — checklist kiểm thử

Ánh xạ từ [`AGENT.md`](../AGENT.md) → Definition Of Done (**DoD chung** + **DoD theo loại task**):

| Hạng mục / loại task | Yêu cầu test |
|----------------------|--------------|
| **Implement feature** (DoD chung + feature) | Unit test logic mới; integration nếu chạm API/DB |
| **Endpoint mới** | Test auth, validate, response envelope, ít nhất 1 happy + 1 error path |
| **Thêm / đổi model AI** (DoD model) | Benchmark accuracy + latency; cập nhật [`docs/MODELS.md`](MODELS.md) |
| **Sửa pipeline** | Regression toàn bộ case §3 liên quan |
| **Audit / MinIO** | Case A-01–A-04 khi đụng Pattern 5 |
| **Viết / sửa tài liệu** | Không bắt unit test — case §3/§4 là checklist review thủ công hoặc QA staging |

**Go-live nội bộ:** pass 100% case §3 trên môi trường staging; accuracy §4.2 đạt ngưỡng ([`docs/MODELS.md`](MODELS.md)).

---

## 8. Tài liệu liên quan

| Tài liệu | Nội dung |
|----------|----------|
| [`AGENT.md`](../AGENT.md) | DoD, performance, error codes, audit pattern |
| [`docs/API.md`](API.md) | Contract, ví dụ response |
| [`docs/MODELS.md`](MODELS.md) | Threshold, benchmark FAR/FRR/BPCER/APCER |
| [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) | Pipeline, early exit |
| [`docs/DATABASE.md`](DATABASE.md) | Audit schema |
| [`docs/DEPLOYMENT.md`](DEPLOYMENT.md) | Docker, env CPU-only |
| [`docs/DECISIONS.md`](DECISIONS.md) | ADR CPU-only, async audit, largest face |
