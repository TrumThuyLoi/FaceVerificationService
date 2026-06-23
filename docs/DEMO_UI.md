# Demo Web UI

Web UI nội bộ: **đăng ký tài xế đầy đủ** (tài khoản + ảnh tham chiếu) và **xác thực** sau login.

**Phạm vi:** onboarding và demo — **không** thay auth Face API (`X-API-Key`). Contract face API: [`docs/API.md`](API.md).

**Trạng thái:** ✅ Phase 11 (11.1–11.4). **Phase 12.1–12.8** ✅ (signup gộp, read/presign, dashboard, integration flow, camera capture).

**Kiến trúc dữ liệu (đã chốt):** giữ **2 bảng** `demo_users` + `drivers` — **không** gộp schema. Liên kết 1:1: `drivers.driver_id` = `demo_users.username`. Admin xóa driver **hoặc** user → xóa cả cặp liên kết (trừ tài xế enroll chỉ qua admin BFF, không có user).

---

## 1. Mục tiêu

- Trang **đăng ký tài xế** (`/demo/register`): username, password, `full_name`, ảnh tham chiếu — **một form, một request**.
- Trang **đăng nhập** — JWT Bearer (12.2).
- Trang **`/demo` (user):** chỉ **xác thực** + (12.6) lịch sử check-in — **không** enroll lần 2.
- Trang **`/demo` (admin):** enroll/verify đa `driver_id` như hiện tại.
- Hiển thị kết quả face API: `final_result`, `live_score`, `similarity_score`, `error.code`.
- **Không lộ** `API_KEY` — BFF server-side gắn `X-API-Key`.

**Không làm (MVP):** refresh token, OAuth; gộp `password` vào bảng `drivers`.

**Phase 12.2:** JWT Bearer (HS256) — login JSON trả `access_token`; signup thành công (12.4b) cũng trả JWT.

---

## 2. Phân tách tài khoản

| Khái niệm | Lưu ở đâu | Mục đích |
|-----------|-----------|----------|
| **User demo** | Bảng `demo_users` | Auth web (username, password_hash, role) |
| **Tài xế** | Bảng `drivers` | Face enrollment (`driver_id`, `full_name`, embedding, MinIO ref) |
| **Liên kết 1:1** | `drivers.driver_id` = `demo_users.username` | Server gán lúc signup — user **không** nhập `driver_id` |
| **Face API** | Header `X-API-Key` | BFF gọi `/verify`, `/drivers/register` |

User demo **≠** tài xế về bảng DB; signup orchestration tạo **cả hai** trong một transaction logic (rollback user nếu face fail).

---

## 3. Kiến trúc

```
Browser
  │  GET/POST /demo/register     → form signup (username, password, full_name, image)
  │  POST /demo/api/signup       → orchestration: demo_users + drivers/register (12.4b)
  │  GET/POST /demo/login        → JWT access_token
  │  GET  /demo                  → user: verify only; admin: enroll + verify
  │  GET  /demo/api/me           → JWT — claims + enrolled + presign ref (12.5)
  │  GET  /demo/api/me/verify-history → lịch sử verify user (12.5)
  │  POST /demo/api/register     → BFF enroll — **admin only** (user → 403)
  │  POST /demo/api/verify       → BFF → POST /verify + X-API-Key
  ▼
FastAPI (app/demo/) + PostgreSQL (demo_users, drivers, verify_requests)
  ▼
Face API (contract không đổi)
```

Static: `web/demo/` (HTML/CSS/JS).

**Auth (12.2):**

- Form `POST /demo/login` (không JSON) → redirect `/demo` (tương thích Phase 11).
- JSON login / signup thành công → `{"access_token":"…","token_type":"bearer"}`.
- Route bảo vệ: `Authorization: Bearer <token>`; hết hạn → 401.
- Claims: `sub` (demo_users.id), `username`, `role`.

**UI (12.4):** `login.js` / `register.js` lưu JWT `sessionStorage`; `app.js` redirect login nếu thiếu token; Bearer trên BFF. Nav công khai: chỉ Đăng ký / Đăng nhập. User ẩn tab enroll + field `driver_id`.

---

## 4. Database — `demo_users`

| Cột | Kiểu | Ghi chú |
|-----|------|---------|
| `id` | `bigserial` PK | |
| `username` | `varchar` UNIQUE | = `driver_id` face (user thường); **giữ nguyên hoa/thường** user nhập (vd. `D0001`, không ép lowercase) |
| `password_hash` | `varchar` | bcrypt |
| `role` | `varchar(16)` | `user` \| `admin` — seed `0006` |
| `created_at` | `timestamptz` | |

`full_name` tài xế lưu trên **`drivers.full_name`**, không thêm cột vào `demo_users`.

Seed admin: `DEMO_ADMIN_USERNAME` / `DEMO_ADMIN_PASSWORD`. User không đăng ký username `admin`.

Chi tiết: [`docs/DATABASE.md`](DATABASE.md) §`demo_users`.

---

## 5. Route demo

Prefix: `/demo`. Face API **giữ nguyên** [`docs/API.md`](API.md).

### 5.1 Tài khoản & signup

| Method | Path | Mô tả |
|--------|------|-------|
| `GET` | `/demo/register` | Form signup: username, password, full_name, image |
| `POST` | `/demo/register` | *(legacy Phase 11)* chỉ tạo `demo_users` — **thay bằng** `POST /demo/api/signup` (12.4b) |
| `POST` | `/demo/api/signup` | Multipart orchestration → JWT (12.4b) |
| `GET` | `/demo/login` | Form đăng nhập |
| `POST` | `/demo/login` | Form redirect `/demo`; JSON → `access_token` |

### 5.2 Face demo (BFF)

| Method | Path | Forward / ghi chú |
|--------|------|---------------------|
| `GET` | `/demo` | User: verify UI; admin: enroll + verify |
| `POST` | `/demo/api/register` | `POST /drivers/register` — **admin only** |
| `POST` | `/demo/api/verify` | `POST /verify` |
| `GET` | `/demo/api/me` | JWT + `enrolled`, presign ref (12.5) |
| `GET` | `/demo/api/me/verify-history` | User verify audit (12.5) |
| `GET` | `/demo/api/admin/drivers` | Admin list drivers (12.5) |
| `GET` | `/demo/api/admin/drivers/{driver_id}` | Admin detail + history (12.5) |
| `GET` | `/demo/api/admin/users` | Admin list `demo_users` |
| `DELETE` | `/demo/api/admin/users/{username}` | Xóa user + driver enroll liên kết (`driver_id` = `username`) |
| `DELETE` | `/demo/api/admin/drivers/{driver_id}` | Xóa driver + user liên kết + audit; best-effort xóa ảnh ref MinIO |

BFF pass-through envelope JSON face API.

### 5.3 Signup orchestration (12.4b) — hành vi server

1. Validate username/password/`full_name`/image.
2. Username trùng `demo_users` hoặc `drivers.driver_id` → **409**.
3. Tạo `demo_users` (role `user`).
4. Gọi `DriverRegistrationService` với `driver_id=username`, `full_name`, image.
5. Face thành công → JWT + 200/201.
6. Face thất bại (`NO_FACE_DETECTED`, …) → **xóa** row `demo_users` vừa tạo → 4xx envelope tương ứng.

---

## 6. Luồng sử dụng

### Tài xế (role `user`)

1. `/demo/register` — nhập username, password, họ tên, ảnh mặt.
2. `POST /demo/api/signup` — thành công → JWT, redirect `/demo`.
3. Trên `/demo`: chỉ tab **xác thực** — **chọn file** hoặc **chụp camera** (12.8); `driver_id` server gán = `username`.
4. (12.6) Xem ảnh ref + lịch sử verify.

**Admin enroll trên `/demo`:** form đăng ký tài xế cũng hỗ trợ chọn file / chụp camera (12.8).

### Admin (seed)

1. `/demo/login` — tài khoản `DEMO_ADMIN_*`.
2. `/demo` — enroll/verify với `driver_id` tùy ý (CFBD, …).
3. (12.6) Dashboard toàn bộ tài xế + check-in.

---

## 7. Biến môi trường

| Biến | Mặc định | Mô tả |
|------|----------|-------|
| `DEMO_UI_ENABLED` | `false` | Bật `/demo/*` |
| `DEMO_JWT_SECRET` | (`.env.example`) | HMAC HS256 |
| `DEMO_PRESIGN_EXPIRE_SECONDS` | `300` | TTL presigned URL MinIO (dashboard) |
| `DEMO_ADMIN_USERNAME` / `DEMO_ADMIN_PASSWORD` | — | Seed admin (12.1) |

`API_KEY` cho BFF — không expose browser. Xem [`.env.example`](../.env.example).

---

## 8. Cấu trúc code

```
web/demo/
├── register.html       # signup form đầy đủ (12.4b)
├── login.html
├── index.html          # verify (user) / enroll+verify (admin); camera UI (12.8)
├── register.js         # POST /demo/api/signup (12.4b)
├── login.js
├── app.js
├── camera.js           # getUserMedia + capture → File (12.8)
├── dashboard.js
├── demo-common.js
└── styles.css

app/demo/
├── router.py
├── auth.py
├── signup.py           # orchestration (12.4b)
├── jwt_tokens.py, deps.py, rbac.py
└── bff.py
```

---

## 9. Bảo mật và giới hạn

- Demo nội bộ — bcrypt + JWT Bearer trên BFF (12.2+).
- RBAC (12.3): user chỉ verify `driver_id=username`; admin enroll/verify mọi id.
- Face API chỉ `X-API-Key` — browser không gọi trực tiếp.
- Không dùng `demo_users` cho auth production.

---

## 10. Phụ thuộc implement

| Phụ thuộc | Lý do |
|-----------|-------|
| PostgreSQL + Alembic | `demo_users`, `drivers` |
| `DriverRegistrationService` (Phase 6) | Signup orchestration |
| `POST /verify` (Phase 7) | Tab xác thực user |
| MinIO presign (12.5) | Ảnh ref + audit thumbnails |
| `API_KEY` + Docker | BFF |

Xem [`PLAN.md`](../PLAN.md) Phase 11–12.

---

## 11. Test gợi ý

| Case | Kỳ vọng |
|------|---------|
| `POST /demo/api/signup` OK | `demo_users` + `drivers`; JWT; redirect `/demo` |
| Signup trùng username | 409 |
| Signup `NO_FACE_DETECTED` | Không còn `demo_users`; không có `drivers` |
| User `POST /demo/api/register` | 403 |
| User verify đúng username | 200 envelope |
| User verify sai `driver_id` | 403 |
| Admin enroll `D0001` | 200 |
| `GET /demo/api/me` | `enrolled: true`, presign ref (12.5) |
| `GET /demo/api/me/verify-history` | Chỉ rows `driver_id=username` |
| Flow đầy đủ (12.7) | `test_demo_signup_flow.py`: signup → JWT → `/demo` → verify; face fail rollback; user BFF 403/404; admin multi-driver |
| JWT sau signup (12.7) | `test_demo_jwt.py`: signup gộp → login JSON / `GET /demo/api/me` |
| JWT / RBAC | `test_demo_rbac.py` |
| Static UI + camera assets (12.8) | `test_demo_ui.py`: `/demo` có markup camera; `GET /demo/static/camera.js` |
| `DEMO_UI_ENABLED=false` | `/demo/*` → 404 |

Integration API **không cần** case riêng cho camera — ảnh chụp vẫn là multipart `image` (JPEG); flow upload đã cover trong `test_demo_signup_flow.py` / `test_demo_bff.py`.

E2E browser (Playwright + fake media stream) — **tuỳ chọn**, ngoài CI unit hiện tại.

---

## 12. Camera capture (Phase 12.8)

Chụp ảnh trực tiếp từ webcam/phone camera trên form **đăng ký tài xế** và **xác thực** (`/demo`), và *(tuỳ chọn)* signup `/demo/register`.

### 12.1 Mục tiêu

- Hybrid: **Chọn file** (giữ `<input type="file">`) **hoặc** **Chụp camera** (`navigator.mediaDevices.getUserMedia`).
- Live preview trong vùng xem trước; nút **Chụp** / **Dùng ảnh này** → JPEG → gán vào `input[name=image]` → submit BFF như hiện tại.
- Một module `camera.js` bind cho `#reg-image` / `#ver-image` (và signup nếu bật).

### 12.2 Không thay đổi backend

| Layer | Thay đổi |
|-------|----------|
| `POST /demo/api/signup`, `/demo/api/register`, `/demo/api/verify` | Không |
| BFF → face API multipart | Không |
| Validation JPEG/PNG, `MAX_IMAGE_SIZE_MB` | Không — client nén/resize nếu canvas quá lớn |

### 12.3 UI (stack form)

1. Hàng nút: **Chọn file** \| **Chụp camera**
2. *(Chế độ camera)* `<video playsinline>` mirror selfie (`scaleX(-1)` chỉ preview; ảnh gửi API không mirror)
3. Chọn file hoặc sau khi chụp → **Xem trước**
4. **Gửi đăng ký** / **Gửi xác thực**

### 12.4 Hành vi client

- `facingMode: "user"` (front camera); fallback nếu thiết bị không hỗ trợ.
- **Dừng stream** (`MediaStreamTrack.stop()`) khi: chụp xong chuyển preview; đổi tab register↔verify; đổi page tab sidebar; `beforeunload`.
- Từ chối quyền / không có camera → message trong form (không crash).
- **Secure context:** `https://` hoặc `http://localhost` — HTTP IP LAN có thể bị browser chặn `getUserMedia`.

### 12.5 Test & QA

| Loại | Nội dung |
|------|----------|
| **Unit (CI)** | `tests/unit/test_demo_ui.py`: HTML/script tag `camera.js`; export/hàm `getUserMedia` trong asset |
| **Integration API** | Không bắt buộc — upload `capture.jpg` đã tương đương |
| **QA thủ công** | Chrome/Firefox desktop; Safari iOS; từ chối quyền; đổi tab → đèn camera tắt; verify → `verified` |

**Checklist QA (gợi ý):**

1. Login user → tab Xác thực → Chụp camera → Allow → Chụp → Gửi → envelope OK.
2. Admin → tab Đăng ký tài xế → chụp ảnh tham chiếu → enroll OK.
3. Đang preview camera → chuyển tab Lịch sử check-in → stream dừng.
4. Deny permission → thông báo lỗi, vẫn chọn file được.

---

## 13. Tài liệu liên quan

| Tài liệu | Nội dung |
|----------|----------|
| [`docs/API.md`](API.md) | Contract face API |
| [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) §10 | Demo layer |
| [`docs/DECISIONS.md`](DECISIONS.md) ADR-5 | Quyết định demo UI + amend Phase 12 |
| [`docs/RUN.md`](RUN.md) §1 | Registry |
| [`PLAN.md`](../PLAN.md) Phase 12 | Kế hoạch JWT, signup gộp, dashboard, **12.8 camera** |
