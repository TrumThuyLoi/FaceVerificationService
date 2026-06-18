# Face Verification Service

## 1. Mục tiêu

Xây dựng service xác thực tài xế bằng khuôn mặt nhằm đảm bảo người đang thực hiện thao tác là đúng tài xế đã đăng ký trong hệ thống.

Service hoạt động độc lập (monolith FastAPI), cung cấp REST API (`POST /verify`, `POST /drivers/register`, `GET /health`) để tích hợp với hệ thống khác. Inference **chỉ CPU**; mọi request được audit (PostgreSQL + MinIO).

**Trạng thái code hiện tại** (endpoint nào đã có): bảng trong [`README.md`](README.md) §Trạng thái implement — `/drivers/register` và pipeline AI đầy đủ vẫn ⏳ theo [`PLAN.md`](PLAN.md).

---

## 2. Bài toán

### Đầu vào

* Mã tài xế (`driver_id`)
* Ảnh khuôn mặt (jpg/jpeg/png, ≤ 3 MB) — đăng ký hoặc xác thực
* Header `X-API-Key` (trừ `/health`)

### Đầu ra

* Kết quả xác thực: `verified` / `not_match`
* `live_score` (anti-spoof), `similarity_score` (cosine với embedding gốc)
* `request_id` — truy vết audit

### Các trường hợp cần xử lý

* Không phát hiện khuôn mặt (`NO_FACE_DETECTED`)
* Nhiều khuôn mặt — chọn **bbox lớn nhất**, không reject
* Khuôn mặt giả mạo — ảnh in, màn hình, … (`SPOOF_DETECTED`)
* Khuôn mặt không khớp embedding gốc (`not_match`)
* Tài xế chưa đăng ký (`DRIVER_NOT_FOUND`) hoặc đã tồn tại khi register (`DRIVER_ALREADY_EXISTS`)
* Ảnh không hợp lệ (`INVALID_IMAGE`); alignment/embedding lỗi (`ALIGNMENT_FAILED`, `EMBEDDING_FAILED`)

---

## 3. Luồng hệ thống

### 3.1 Luồng đăng ký tài xế

Ảnh + `driver_id` + `full_name`
→ Pre-check (`driver_id` chưa tồn tại)
→ Detect Face (mặt lớn nhất)
→ Anti-Spoofing
→ Face Alignment
→ Face Embedding (512-D, L2 normalize)
→ **Đồng bộ:** lưu `drivers` + upload ảnh reference (MinIO)
→ Trả response
→ **Bất đồng bộ:** audit `register_requests` + ảnh input (MinIO)

### 3.2 Luồng xác thực tài xế

Ảnh + `driver_id`
→ Pre-check (`driver_id` tồn tại)
→ Detect Face (mặt lớn nhất)
→ Anti-Spoofing
→ Face Alignment
→ Face Embedding
→ Load embedding gốc (PostgreSQL)
→ Face Matching (cosine + ngưỡng)
→ Trả kết quả (`verified` / `not_match`)
→ **Bất đồng bộ:** audit `verify_requests` + ảnh input (MinIO)

### 3.3 Luồng lưu vết

Request
→ Tạo `request_id`
→ Xử lý pipeline (đo `processing_time_ms` cho audit)
→ Trả JSON response ngay
→ Ghi `verify_requests` / `register_requests` (PostgreSQL, async)
→ Upload ảnh audit MinIO (async; bỏ qua nếu `INVALID_IMAGE`)

---

## 4. Các chức năng hệ thống

### 4.1 Đăng ký tài xế

Mục đích:

Lưu thông tin tài xế, embedding tham chiếu `vector(512)` và ảnh gốc.

Chức năng:

* `POST /drivers/register` — tạo tài xế mới
* Upload ảnh gốc, chạy pipeline AI
* Sinh và lưu embedding tham chiếu
* Upload ảnh reference lên MinIO (`{driver_id}/reference.jpg`)

---

### 4.2 Xác thực tài xế

Mục đích:

Xác minh ảnh hiện tại có thuộc về tài xế đã đăng ký hay không.

Chức năng:

* `POST /verify` — nhận ảnh + `driver_id`
* Kiểm tra chống giả mạo
* So khớp cosine với embedding gốc
* Trả `verified` hoặc `not_match`

---

### 4.3 Chống giả mạo (Anti-Spoofing)

Mục đích:

Ngăn chặn việc sử dụng ảnh hoặc màn hình để qua mặt hệ thống.

Chức năng:

* MiniFASNetV2 — SFAS `CropImage` scale **2.7** (từ weight `2.7_80x80_*`), input 80×80
* Sinh `live_score` (cao = người thật)
* So với `ANTI_SPOOF_THRESHOLD` (mặc định **0.3**) → chặn `SPOOF_DETECTED`

---

### 4.4 Quản lý tài xế

Chức năng:

* Đăng ký qua API (`POST /drivers/register`)
* Lưu/đọc embedding và metadata qua `DriverRepository` (PostgreSQL)
* Ảnh tham chiếu trên MinIO (`MINIO_BUCKET_DRIVERS`)
* MVP **không** có API tra cứu/cập nhật/xóa tài xế công khai

---

### 4.5 Lịch sử xác thực

Chức năng:

* Bảng `verify_requests`, `register_requests` — mọi request
* Lưu `live_score`, `similarity_score`, `final_result`, `error_code`, `processing_time_ms`
* Ảnh input trên MinIO (bucket verify/register)
* Hỗ trợ audit và điều tra sự cố theo `request_id`

---

### 4.6 Theo dõi hệ thống

Chức năng:

* `GET /health` — `status: ok`, `device: cpu`
* Model load + warmup một lần tại startup (detect SCRFD, embedder ArcFace, MiniFASNetV2 anti-spoof)
* Stack Docker: app, PostgreSQL (+ pgvector), MinIO

---

## 5. Thành phần hệ thống

### API Service

FastAPI — auth `X-API-Key`, validate input, gọi orchestrator, trả JSON, đăng ký background audit.

### Face Detection

InsightFace `buffalo_l` (SCRFD) — phát hiện khuôn mặt, chọn bbox lớn nhất.

### Face Anti-Spoofing

MiniFASNetV2 (PyTorch `.pth`) — phân biệt live / spoof.

### Face Alignment & Embedding

Cùng pack `buffalo_l` — align 112×112, vector **512-D**, L2 normalize.

### Face Matching

Cosine similarity + `FACE_MATCH_THRESHOLD` (mặc định **0.25**) — không dùng model file.

### PostgreSQL

Lưu `drivers`, embedding `vector(512)`, audit `verify_requests` / `register_requests`.

### Image Storage (MinIO)

Lưu ảnh audit verify/register và ảnh reference tài xế (S3-compatible).

---

## 6. Fine-tune / Huấn luyện mô hình

*Phần dưới là template stakeholder — điền khi có kế hoạch fine-tune. Model baseline và benchmark hiện tại: [`docs/MODELS.md`](docs/MODELS.md).*

### 6.1 Face Anti-Spoofing

Người phụ trách:

[Tên đồng nghiệp]

Mô hình sử dụng:

[Điền sau]

Dataset sử dụng:

[Điền sau]

Chiến lược fine-tune:

[Điền sau]

Kết quả đánh giá:

[Điền sau]

### 6.2 Face Embedding

Người phụ trách:

[Tên đồng nghiệp]

Mô hình sử dụng:

[Điền sau]

Dataset sử dụng:

[Điền sau]

Chiến lược fine-tune:

[Điền sau]

Kết quả đánh giá:

[Điền sau]

---

## 7. Công nghệ sử dụng

### Backend

* FastAPI
* Python 3.11

### AI

* InsightFace `buffalo_l` — detect, align, embed (ONNX Runtime, CPU)
* MiniFASNetV2 — anti-spoof (PyTorch)
* Face matching — cosine similarity (không model file)

### Database & Storage

* PostgreSQL 16 + pgvector
* MinIO (S3-compatible)

### Triển khai

* Docker — image CPU (`python:3.11-slim`)
* Docker Compose — `app`, `postgres`, `minio`
* Alembic — migration schema

Runbook: [`docs/RUN.md`](docs/RUN.md)

**Demo Web UI (tùy chọn):** đăng ký/đăng nhập user demo + form face — [`docs/DEMO_UI.md`](docs/DEMO_UI.md).

---

## 8. Kết quả đầu ra mong muốn

* Service chạy hoàn toàn bằng Docker (CPU-only)
* Có API đăng ký tài xế (`POST /drivers/register`)
* Có API xác thực tài xế (`POST /verify`)
* Có cơ chế chống giả mạo (MiniFASNetV2)
* Có lưu lịch sử verify/register (PostgreSQL + MinIO)
* Model load + warmup tại startup (detect + embedder + anti-spoof); `/health` báo `device: cpu`
* Có khả năng tích hợp với hệ thống khác qua REST API + `X-API-Key`
* *(Tùy chọn)* Web UI demo — tài khoản user + form face; không lộ `API_KEY`
