# API Specification

Đặc tả API cho **Face Verification Service**.

**Tham chiếu:** `AGENT.md` (API Standards), `docs/MODELS.md` (threshold). Nếu mâu thuẫn, ưu tiên `AGENT.md`.

**Base URL (local):** `http://localhost:8000`

**Content-Type:** `multipart/form-data` cho `POST /verify` và `POST /drivers/register`.

**Authentication:** `POST /verify` và `POST /drivers/register` yêu cầu header `X-API-Key` khớp `API_KEY`. `GET /health` không yêu cầu auth.

**Demo Web UI** (tùy chọn, [`docs/DEMO_UI.md`](docs/DEMO_UI.md)): trang đăng ký/đăng nhập user demo (`demo_users`); BFF `/demo/api/*` gọi face API kèm `X-API-Key`.

**Ảnh cho phép:** jpg, jpeg, png. Kích thước ≤ `MAX_IMAGE_SIZE_MB` (mặc định 3).

**OpenAPI:** `openapi.yaml` — TODO (phase sau).

---

## Response Format (chung)

Mọi endpoint trả về cùng cấu trúc:

```json
{
  "success": true,
  "request_id": "uuid",
  "data": {},
  "error": null
}
```

Lỗi:

```json
{
  "success": false,
  "request_id": "uuid",
  "data": {},
  "error": {
    "code": "ERROR_CODE",
    "message": "Human-readable message in English"
  }
}
```

- `request_id`: UUID, tạo mỗi request
- `error.message`: tiếng Anh (theo `AGENT.md`)
- Khi `success: false`: `data` là object với các field của endpoint — giá trị chưa có thì `null`
- `processing_time_ms`: orchestrator đo cho audit (`verify_requests`, `register_requests`) — **không** có trong response body của `POST /verify` và `POST /drivers/register`. Pre-check fail (`DRIVER_NOT_FOUND`, `DRIVER_ALREADY_EXISTS`) hoặc `INVALID_IMAGE`: **`0`**
- **Audit PostgreSQL** (`verify_requests`, `register_requests`): **mọi request**, bất đồng bộ sau response
- **Ảnh audit MinIO:** chỉ khi **không bị** `INVALID_IMAGE` (kể cả `DRIVER_NOT_FOUND`, `DRIVER_ALREADY_EXISTS`, lỗi pipeline); `input_image_path` = `null` nếu `INVALID_IMAGE` hoặc upload thất bại

---

## HTTP Status

| Status | Khi nào |
|--------|---------|
| `200` | Request được xử lý; dùng `success` trong body để phân biệt kết quả nghiệp vụ |
| `401` | `POST` thiếu hoặc sai `X-API-Key` |

---

## Error Codes

| Code | HTTP | Khi nào |
|------|------|---------|
| `UNAUTHORIZED` | 401 | Thiếu hoặc sai `X-API-Key` |
| `DRIVER_NOT_FOUND` | 200 | `driver_id` không tồn tại (`/verify`) |
| `DRIVER_ALREADY_EXISTS` | 200 | `driver_id` đã đăng ký (`/drivers/register`) |
| `NO_FACE_DETECTED` | 200 | Không detect được mặt |
| `SPOOF_DETECTED` | 200 | Anti-spoofing phát hiện giả mạo |
| `INVALID_IMAGE` | 200 | File không hợp lệ, sai format, hoặc > `MAX_IMAGE_SIZE_MB` |
| `ALIGNMENT_FAILED` | 200 | Face alignment thất bại |
| `EMBEDDING_FAILED` | 200 | Sinh embedding thất bại |
| `DATABASE_ERROR` | 200 | Lỗi database |
| `INTERNAL_ERROR` | 200 | Lỗi không mong đợi |

---

## GET /health

Health check. **Không** yêu cầu `X-API-Key`.

**Response `data`:**

| Field | Type | Mô tả |
|-------|------|-------|
| `status` | string | `"ok"` |
| `device` | string | `"cpu"` |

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

---

## POST /verify

**Orchestrator:** `FaceVerificationService`

Response **không** gồm `processing_time_ms` (chỉ ghi audit bảng `verify_requests`).

### Request

| Field | Type | Bắt buộc | Mô tả |
|-------|------|----------|-------|
| `driver_id` | string | yes | ID tài xế |
| `image` | file | yes | Ảnh chụp (jpg/jpeg/png), ≤ `MAX_IMAGE_SIZE_MB` |

### Response `data` (khi `success: true`)

| Field | Type | Mô tả |
|-------|------|-------|
| `driver_id` | string | ID tài xế |
| `final_result` | string | `"verified"` hoặc `"not_match"` |
| `live_score` | float | Điểm liveness anti-spoof (cao = người thật) |
| `similarity_score` | float | Cosine similarity với embedding gốc |

`not_match` là kết quả nghiệp vụ hợp lệ (`success: true`) — pipeline chạy xong nhưng không khớp embedding gốc. Khác `success: false` (pipeline lỗi).

### Response `data` (khi `success: false`)

| Field | Type | Mô tả |
|-------|------|-------|
| `driver_id` | string \| null | ID tài xế nếu có |
| `final_result` | string \| null | — |
| `live_score` | float \| null | Điểm liveness (cao = người thật) nếu đã chạy anti-spoof |
| `similarity_score` | float \| null | — |

### Ví dụ: verified

```json
{
  "success": true,
  "request_id": "...",
  "data": {
    "driver_id": "D001",
    "final_result": "verified",
    "live_score": 0.95,
    "similarity_score": 0.71
  },
  "error": null
}
```

### Ví dụ: not_match

```json
{
  "success": true,
  "request_id": "...",
  "data": {
    "driver_id": "D001",
    "final_result": "not_match",
    "live_score": 0.91,
    "similarity_score": 0.32
  },
  "error": null
}
```

### Ví dụ: SPOOF_DETECTED

```json
{
  "success": false,
  "request_id": "...",
  "data": {
    "driver_id": "D001",
    "final_result": null,
    "live_score": 0.12,
    "similarity_score": null
  },
  "error": { "code": "SPOOF_DETECTED", "message": "Spoof detected" }
}
```

### Ví dụ: DRIVER_NOT_FOUND

```json
{
  "success": false,
  "request_id": "...",
  "data": {
    "driver_id": "D999",
    "final_result": null,
    "live_score": null,
    "similarity_score": null
  },
  "error": { "code": "DRIVER_NOT_FOUND", "message": "Driver not found" }
}
```

### Ví dụ: INVALID_IMAGE

```json
{
  "success": false,
  "request_id": "...",
  "data": {
    "driver_id": null,
    "final_result": null,
    "live_score": null,
    "similarity_score": null
  },
  "error": { "code": "INVALID_IMAGE", "message": "Invalid image file" }
}
```

### Ví dụ: NO_FACE_DETECTED

```json
{
  "success": false,
  "request_id": "...",
  "data": {
    "driver_id": "D001",
    "final_result": null,
    "live_score": null,
    "similarity_score": null
  },
  "error": { "code": "NO_FACE_DETECTED", "message": "No face detected" }
}
```

### curl

```bash
curl http://localhost:8000/health

curl -X POST http://localhost:8000/verify \
  -H "X-API-Key: your-api-key" \
  -F "driver_id=D001" \
  -F "image=@/path/to/photo.jpg"
```

---

## POST /drivers/register

**Orchestrator:** `DriverRegistrationService`

Response **không** gồm `processing_time_ms` (chỉ ghi audit bảng `register_requests`).

### Request

| Field | Type | Bắt buộc | Mô tả |
|-------|------|----------|-------|
| `driver_id` | string | yes | ID tài xế (unique) |
| `full_name` | string | yes | Tên tài xế |
| `image` | file | yes | Ảnh gốc (jpg/jpeg/png), ≤ `MAX_IMAGE_SIZE_MB` |

### Response `data` (khi `success: true`)

| Field | Type | Mô tả |
|-------|------|-------|
| `driver_id` | string | ID tài xế |
| `full_name` | string | Tên tài xế |
| `reference_image_path` | string | MinIO object key |

### Response `data` (khi `success: false`)

| Field | Type | Mô tả |
|-------|------|-------|
| `driver_id` | string \| null | — |
| `full_name` | string \| null | — |
| `reference_image_path` | null | — |

### Ví dụ: thành công

```json
{
  "success": true,
  "request_id": "...",
  "data": {
    "driver_id": "D001",
    "full_name": "Nguyen Van A",
    "reference_image_path": "D001/reference.jpg"
  },
  "error": null
}
```

### Ví dụ: DRIVER_ALREADY_EXISTS

```json
{
  "success": false,
  "request_id": "...",
  "data": {
    "driver_id": "D001",
    "full_name": "Nguyen Van A",
    "reference_image_path": null
  },
  "error": { "code": "DRIVER_ALREADY_EXISTS", "message": "Driver already exists" }
}
```

### Ví dụ: NO_FACE_DETECTED

```json
{
  "success": false,
  "request_id": "...",
  "data": {
    "driver_id": "D002",
    "full_name": "Nguyen Van B",
    "reference_image_path": null
  },
  "error": { "code": "NO_FACE_DETECTED", "message": "No face detected" }
}
```

### curl

```bash
curl -X POST http://localhost:8000/drivers/register \
  -H "X-API-Key: your-api-key" \
  -F "driver_id=D001" \
  -F "full_name=Nguyen Van A" \
  -F "image=@/path/to/reference.jpg"
```
