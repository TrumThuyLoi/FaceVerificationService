# Demo Web UI

Web UI nội bộ: **tài khoản demo** (đăng ký / đăng nhập) + **demo face** (đăng ký / xác thực tài xế).

**Phạm vi:** onboarding và demo — **không** thay auth Face API (`X-API-Key`). Contract face API: [`docs/API.md`](API.md).

**Trạng thái:** ✅ Phase 11 (11.1–11.4). **Phase 12.1–12.4** ✅ (role, JWT, BFF RBAC, UI Bearer). **12.5–12.7** ⏳ — xem [`PLAN.md`](../PLAN.md) Phase 12.

**`driver_id` (Phase 12):** user thường — **trùng `username`** (nhập lúc đăng ký tài khoản demo); admin — nhập tùy ý (CFBD `D0001`, …).

---

## 1. Mục tiêu

- Trang **đăng ký tài khoản demo** (username + password).
- Trang **đăng nhập** — kiểm tra username/password trong PostgreSQL.
- Trang **demo face**: form đăng ký tài xế (`driver_id`, `full_name`, ảnh) và xác thực (`driver_id`, ảnh).
- Hiển thị kết quả face API: `final_result`, `live_score`, `similarity_score`, `error.code`.
- **Không lộ** `API_KEY` — BFF server-side gắn `X-API-Key` khi gọi face API.

**Không làm (MVP):** refresh token, OAuth, logout phức tạp.

**Phase 12.2:** JWT Bearer (HS256) — login JSON trả `access_token`; BFF probe `GET /demo/api/me`. Form HTML vẫn redirect `/demo` (UI lưu Bearer ở 12.4).

---

## 2. Phân tách tài khoản

| Khái niệm | Lưu ở đâu | Mục đích |
|-----------|-----------|----------|
| **User demo** | Bảng `demo_users` | Đăng ký / đăng nhập web UI |
| **Tài xế** | Bảng `drivers` | Face enrollment qua `POST /drivers/register` |
| **Liên kết user ↔ tài xế (Phase 12)** | `drivers.driver_id` = `demo_users.username` | 1 user = 1 tài xế; username do user nhập lúc `/demo/register` |
| **Face API** | Header `X-API-Key` | BFF gọi `/verify`, `/drivers/register` |

User demo **≠** tài xế về bảng DB, nhưng **Phase 12** gắn 1:1 qua cùng giá trị `username` / `driver_id`.

---

## 3. Kiến trúc

```
Browser
  │  GET/POST /demo/register     → tạo user trong demo_users
  │  GET/POST /demo/login        → so khớp username/password; JSON → access_token
  │  GET  /demo                  → trang face demo (form tài xế)
  │  GET  /demo/api/me           → JWT Bearer — claims sub/username/role (12.2)
  │  POST /demo/api/register     → BFF → POST /drivers/register + X-API-Key
  │  POST /demo/api/verify       → BFF → POST /verify + X-API-Key
  ▼
FastAPI (app/demo/) + PostgreSQL (demo_users)
  ▼
Face API (contract không đổi)
```

Static: `web/demo/` (HTML/CSS/JS) hoặc Jinja templates.

**Auth (12.2):**

- Form `POST /demo/login` (không `Accept: application/json`) → redirect `/demo` (tương thích Phase 11).
- JSON `POST /demo/login` (`Content-Type: application/json` hoặc `Accept: application/json`) → `{"access_token":"…","token_type":"bearer"}`.
- Route bảo vệ JWT: header `Authorization: Bearer <token>`; token hết hạn → 401.
- Claims: `sub` (demo_users.id), `username`, `role`.

**UI (12.4):** `login.js` lưu JWT vào `sessionStorage`; `app.js` redirect `/demo/login` nếu thiếu token; gửi `Authorization: Bearer` tới BFF; user ẩn `driver_id`, admin giữ form đầy đủ. `GET /demo` (HTML) mở — guard phía client; BFF vẫn yêu cầu JWT server-side.

---

## 4. Database — `demo_users`

| Cột | Kiểu | Ghi chú |
|-----|------|---------|
| `id` | `bigserial` PK | |
| `username` | `varchar` UNIQUE | Không trùng; Phase 12: = `driver_id` face (user thường) |
| `password_hash` | `varchar` | bcrypt (không lưu plaintext) |
| `role` | `varchar(16)` | `user` (mặc định) \| `admin` — seed migration `0006` |
| `created_at` | `timestamptz` | |

Seed admin: `DEMO_ADMIN_USERNAME` / `DEMO_ADMIN_PASSWORD` (xem `.env.example`). User không đăng ký được username `admin`.

Migration Alembic riêng (Phase 11). Chi tiết DDL khi implement — tham chiếu [`docs/DATABASE.md`](DATABASE.md) §`demo_users`.

---

## 5. Route demo

Prefix: `/demo`. Face API **giữ nguyên** path [`docs/API.md`](API.md).

### 5.1 Tài khoản demo

| Method | Path | Mô tả |
|--------|------|-------|
| `GET` | `/demo/register` | Form đăng ký (username, password) |
| `POST` | `/demo/register` | Tạo `demo_users`; trùng username → lỗi |
| `GET` | `/demo/login` | Form đăng nhập |
| `POST` | `/demo/login` | Form → redirect `/demo`; JSON → `access_token` (12.2) |

Form `application/x-www-form-urlencoded` hoặc `multipart` — MVP dùng HTML form POST.

### 5.2 Face demo (BFF)

| Method | Path | Forward tới |
|--------|------|-------------|
| `GET` | `/demo` | Trang form register/verify tài xế |
| `POST` | `/demo/api/register` | `POST /drivers/register` + `X-API-Key` |
| `POST` | `/demo/api/verify` | `POST /verify` + `X-API-Key` |
| `GET` | `/demo/api/me` | JWT Bearer — `sub`, `username`, `role` (12.2) |

BFF pass-through envelope JSON face API. Lỗi BFF nội bộ: HTTP 4xx/5xx gọn (không envelope face API).

---

## 6. Luồng sử dụng

1. `/demo/register` — tạo tài khoản demo.
2. `/demo/login` — đăng nhập → redirect `/demo`.
3. Trên `/demo`: upload ảnh + `driver_id` (+ `full_name` khi đăng ký tài xế).
4. JS gọi `/demo/api/*` (same-origin, **không** gửi `X-API-Key`).
5. BFF gọi face API nội bộ → trả JSON cho UI.

---

## 7. Biến môi trường

| Biến | Mặc định | Mô tả |
|------|----------|-------|
| `DEMO_UI_ENABLED` | `false` | Bật route `/demo/*` |
| `DEMO_JWT_SECRET` | (xem `.env.example`) | HMAC HS256 — đổi trước deploy |
| `DEMO_JWT_EXPIRE_MINUTES` | `60` | TTL access token |

`API_KEY` cho BFF — đọc từ env, không expose browser.

Xem [`.env.example`](../.env.example).

---

## 8. Cấu trúc code (khi implement)

```
web/demo/
├── register.html
├── login.html
├── index.html          # face register + verify
├── app.js
└── styles.css

app/demo/
├── router.py
├── auth.py             # register/login, demo_users repository
└── bff.py              # proxy face API
```

Load khi `DEMO_UI_ENABLED=true`.

---

## 9. Bảo mật và giới hạn

- MVP demo nội bộ — password bcrypt; không RBAC.
- Không JWT/session → không coi login là bảo vệ mạnh; tắt demo: `DEMO_UI_ENABLED=false`.
- Face API vẫn chỉ `X-API-Key` — browser không gọi trực tiếp `/verify`, `/drivers/register`.
- Không dùng `demo_users` cho auth production.

---

## 10. Phụ thuộc implement

| Phụ thuộc | Lý do |
|-----------|-------|
| PostgreSQL + Alembic | Bảng `demo_users` |
| `POST /drivers/register` (Phase 6) | Form đăng ký tài xế |
| `POST /verify` thật (Phase 7) | Form xác thực |
| `API_KEY` + stack Docker | BFF |

Xem [`PLAN.md`](../PLAN.md) Phase 11.

---

## 11. Test gợi ý

| Case | Kỳ vọng |
|------|---------|
| `POST /demo/register` username mới | 201/redirect; row trong `demo_users` |
| `POST /demo/register` trùng username | 409 hoặc form lỗi |
| `POST /demo/login` sai password | Form lỗi |
| `POST /demo/login` đúng (form) | Redirect `/demo` |
| `POST /demo/login` JSON | 200 + `access_token`; `GET /demo/api/me` + Bearer → claims |
| Token hết hạn | `GET /demo/api/me` → 401 |
| JWT (12.2) | `tests/unit/test_demo_jwt.py`, `tests/integration/test_demo_jwt.py -m db` |
| Flow đầy đủ (11.4) | `tests/integration/test_demo_flow.py` — register user → login → BFF register + verify |
| `POST /demo/api/verify` | 200, envelope face API |
| `POST /verify` không `X-API-Key` | 401 |
| `DEMO_UI_ENABLED=false` | `/demo/*` → 404 |

---

## 12. Tài liệu liên quan

| Tài liệu | Nội dung |
|----------|----------|
| [`docs/API.md`](API.md) | Contract face API |
| [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) §10 | Demo layer |
| [`docs/DECISIONS.md`](DECISIONS.md) ADR-5 | Quyết định demo UI |
| [`docs/RUN.md`](RUN.md) §1 | Registry |
| [`PLAN.md`](../PLAN.md) Phase 11 | Kế hoạch implement |
