# AI Model Specification

Đặc tả model AI cho **Face Verification Service** — detection, anti-spoofing, embedding và ngưỡng vận hành.

**Tham chiếu:** [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) §3, §8 (pipeline), [`docs/DEPLOYMENT.md`](DEPLOYMENT.md) §6–§8 (env, volume, warmup), [`docs/DATABASE.md`](DATABASE.md) (`vector(512)`), [`docs/API.md`](API.md) (`live_score`, `similarity_score`).

---

## 1. Tổng quan stack

| Bước pipeline | Model đã chọn | Ghi chú |
|---------------|---------------|---------|
| Face detection + landmarks + alignment + embedding | **InsightFace `buffalo_l`** | Một model pack (SCRFD + ArcFace); align trước embed |
| Anti-spoofing | **MiniFASNetV2** (Silent-Face-Anti-Spoofing) | Chạy sau detect, **trước** alignment |
| Face matching | Không dùng model file | Cosine similarity + `FACE_MATCH_THRESHOLD` |

Thứ tự cố định: detect (mặt lớn nhất) → anti-spoof → align → embed (L2 normalize) → load reference → match. Chi tiết: [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) §8.

Volume `model_storage` mount tại `/app/models` (read-only trong container `app`). Xem [`docs/DEPLOYMENT.md`](DEPLOYMENT.md) §4.2 (volume), §6.4 (env path), §8 (warmup).

### 1.1 Biến môi trường (model path)

| Biến env | Mô tả | Host / pytest | Container Docker |
|----------|-------|---------------|------------------|
| `INSIGHTFACE_BUFFALO_L_PATH` | Thư mục pack `buffalo_l` | `models/insightface/buffalo_l` (sau `scripts/fetch_models.py`) | `/app/models/insightface/buffalo_l` (volume hoặc dev bind-mount) |
| `ANTI_SPOOF_MODEL_PATH` | File weight MiniFASNetV2 | `scripts/fetch_models.py` | `models/anti_spoofing/2.7_80x80_MiniFASNetV2.pth` |

Layout local + symlink SDK: [`models/README.md`](../models/README.md). Runbook: [`docs/RUN.md`](RUN.md) §2, §4.5.

Đọc từ `app/core/config.py` (`Settings`); không hard-code trong service.

---

## 2. InsightFace `buffalo_l` (detect · align · embed)

### 2.1 Thông tin model

| Mục | Giá trị |
|-----|---------|
| Tên / version | InsightFace **`buffalo_l`** (model zoo) |
| Nguồn | [InsightFace model zoo](https://github.com/deepinsight/insightface/blob/master/python-package/README.md#model-zoo) |
| Kiến trúc | **SCRFD-10GF** (detection) + **ResNet50** @ WebFace600K (`w600k_r50`, recognition) |
| Embedding | **512 chiều** — khớp `reference_embedding vector(512)` trong [`docs/DATABASE.md`](DATABASE.md) |
| Định dạng weight | ONNX (pack nhiều file: detect, landmark, recognition) |
| License | InsightFace recognition OSS pack — nghiên cứu / phi thương mại theo điều khoản upstream |

### 2.2 Đường dẫn trong container

Copy toàn bộ pack `buffalo_l` vào volume:

```
/app/models/insightface/buffalo_l/
├── det_10g.onnx          # SCRFD-10GF — face detection
├── w600k_r50.onnx        # ArcFace recognition — embedding 512-D
├── 1k3d68.onnx           # landmark 3D (alignment)
├── 2d106det.onnx         # landmark 2D (alignment)
└── …                     # các file kèm theo pack
```

Các service `FaceDetector`, `FaceAlignment`, `FaceEmbedding` dùng chung pack này. Tại startup, **detect** (`det_10g.onnx`) và **embedder** (`w600k_r50.onnx`) load qua loader riêng — xem §6.

### 2.3 Input, preprocessing, output

| Giai đoạn | Input | Preprocessing | Output |
|-----------|-------|---------------|--------|
| **Detection** | Ảnh RGB gốc (jpg/png từ API) | SCRFD trên ảnh gốc (không pad border); chọn **bbox diện tích lớn nhất** ([`docs/DECISIONS.md`](DECISIONS.md) ADR-4) | Bbox, score, landmarks |
| **Alignment** | Ảnh + landmarks | `norm_crop` → ảnh mặt chuẩn hóa | Ảnh aligned (112×112) |
| **Embedding** | Ảnh aligned 112×112 | Không đưa crop thô vào model nhận diện | Vector **512-D** |
| **Sau embed** | Vector 512-D | **L2 normalize** trước lưu DB / so khớp | `reference_embedding` / embedding request |

Không có mặt → `NO_FACE_DETECTED`. Alignment thất bại → `ALIGNMENT_FAILED`. Embedding thất bại → `EMBEDDING_FAILED`.

### 2.4 Export / triển khai

- Pack **`buffalo_l`** đã ở dạng **ONNX** — không cần export thêm cho MVP.
- Tải pack: `python scripts/fetch_models.py` (host) hoặc copy vào volume `/app/models/insightface/buffalo_l/` (Docker).
- Inference: ONNX Runtime **`CPUExecutionProvider`** ([`docs/RUN.md`](RUN.md), [`docs/DECISIONS.md`](DECISIONS.md) ADR-1).

---

## 3. MiniFASNetV2 (anti-spoofing)

### 3.1 Thông tin model

| Mục | Giá trị |
|-----|---------|
| Tên / version | **MiniFASNetV2** — weight `2.7_80x80_MiniFASNetV2` |
| Nguồn | [Silent-Face-Anti-Spoofing](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing) |
| Weight file | `2.7_80x80_MiniFASNetV2.pth` |
| Định dạng | PyTorch `.pth` (MVP); export ONNX tùy chọn phase sau |

### 3.2 Đường dẫn trong container

```
/app/models/anti_spoofing/2.7_80x80_MiniFASNetV2.pth
```

### 3.3 Input, preprocessing, output

| Mục | Chi tiết |
|-----|----------|
| **Input** | Ảnh RGB gốc + bbox InsightFace `(x1, y1, x2, y2)` sau detect |
| **Bbox** | Convert → SFAS `[x, y, width, height]` (`insightface_bbox_to_xywh` trong `app/utils/anti_spoof_crop.py`) |
| **Crop** | `CropImage._get_new_box` + `CropImage.crop` (vendored SFAS `src/generate_patches.py`) — **scale đọc từ tên weight** (vd. `2.7_80x80_MiniFASNetV2.pth` → scale **`2.7`**, size **80**) |
| **Màu / resize** | Crop patch **BGR** (OpenCV) → resize **80×80** → tensor float32 **[0, 255]** (SFAS `ToTensor`, không `/255`) |
| **Output** | `live_score` ∈ [0, 1] — càng cao càng nghiêng về **live** (người thật) |
| **API field** | Giá trị ghi audit / response: `live_score` — [`docs/API.md`](API.md) |
| **Quyết định** | `live_score` ≥ `ANTI_SPOOF_THRESHOLD` → tiếp tục pipeline; ngược lại → `SPOOF_DETECTED` |

Anti-spoof chạy **trước** alignment và embedding; khi spoof không chạy các bước sau.

### 3.4 Export / triển khai

- MVP: load **PyTorch** `.pth` trực tiếp (theo repo Silent-Face-Anti-Spoofing).
- Tùy chọn sau: export **ONNX** để đồng nhất runtime với InsightFace; cần validate lại metric sau export.
- Weight upstream: [2.7_80x80_MiniFASNetV2.pth](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing/blob/master/resources/anti_spoof_models/2.7_80x80_MiniFASNetV2.pth).

---

## 4. Ngưỡng (threshold)

Mọi ngưỡng đọc từ biến môi trường — **không hard-code** ([`docs/DEPLOYMENT.md`](DEPLOYMENT.md) §6.2).

**Phân biệt hai loại ngưỡng:**

| Loại | Ý nghĩa | Nguồn |
|------|---------|-------|
| **Vận hành (default env)** | Giá trị đặt trong `.env` / production | §4.1, §4.2 — khuyến nghị triển khai |
| **Đo benchmark (pilot metric)** | Ngưỡng cố định khi chạy báo cáo §5 — **không** phải default env | §5.1 — dùng so sánh BPCER/APCER giữa các lần đánh giá |

### 4.1 `ANTI_SPOOF_THRESHOLD`

| Mục | Nội dung |
|-----|----------|
| Biến env | `ANTI_SPOOF_THRESHOLD` |
| Ý nghĩa | Ngưỡng cắt `live_score` — chấp nhận live khi score ≥ ngưỡng |
| **Mặc định / khuyến nghị vận hành** | **`0.3`** — giá trị trong `.env.example`, [`docs/DEPLOYMENT.md`](DEPLOYMENT.md) §6.2 |
| Lý do chọn @ 0.3 | **`drivers_250_fn`:** BPCER **5.9%** (23/393). **`face_antispoofing_vn`:** BPCER **3.0%** (223/7541), APCER **60.5%** (2321/3835) — ưu tiên không reject nhầm live trên tập VN |
| Ngưỡng benchmark (§5.1) | **`0.5`** — chỉ dùng khi **đo và báo cáo** metric pilot; không thay thế default env trừ khi team quyết định siết sau go-live |
| Hiệu chỉnh | Tăng ngưỡng (vd. 0.5 / 0.7) để giảm spoof lọt nếu vận hành yêu cầu; chạy lại benchmark §5.1 và cập nhật tài liệu |

### 4.2 `FACE_MATCH_THRESHOLD`

| Mục | Nội dung |
|-----|----------|
| Biến env | `FACE_MATCH_THRESHOLD` |
| Ý nghĩa | Ngưỡng **cosine similarity** (embedding đã L2 normalize) → `verified` / `not_match` |
| Khuyến nghị | **`0.25`** (xem [`docs/DEPLOYMENT.md`](DEPLOYMENT.md) §6.2) |
| Tham chiếu đánh giá | **`drivers_250_fn`:** EER **1.74%**, TAR @ FAR=1% **97.9%** — khuyến nghị **0.25** gần τ_EER nội bộ. **`CFBD`:** EER **1.74%**, FAR **1.69%** @ 0.25 — xem §5.2, `python scripts/benchmark_cfbd.py` |
| Hiệu chỉnh | Tăng ngưỡng → chặt `verified` (giảm false accept); giảm → dễ `verified` hơn (giảm false reject) |

### 4.3 `MAX_IMAGE_SIZE_MB`

Giới hạn upload ảnh — mặc định **3 MB** ([`docs/DEPLOYMENT.md`](DEPLOYMENT.md) §6.2, [`docs/API.md`](API.md)).

---

## 5. Kết quả benchmark

Hai tập bổ trợ nhau — chỉ số liệu **MiniFASNetV2** và **`buffalo_l`** (model đã chọn).

**Dataset trong repo (integration test):** `data/CFBD` — giải nén nguyên bản từ [OSF nb963](https://osf.io/nb963/overview); ảnh pipeline nằm trong `Stimuli/`. Xem [`data/README.md`](../data/README.md), env `DATASET_CFBD_PATH`.

Bảng anti-spoof §5.1 quét nhiều ngưỡng để so sánh; **`0.5` là ngưỡng đo benchmark (pilot metric)** — cột tham chiếu khi báo cáo BPCER/APCER. **Default env vận hành vẫn là `0.3`** (§4.1).

| Tập | Vai trò | Anti-spoof | Embedding |
|-----|---------|------------|-----------|
| **`CFBD`** | Dataset repo — **117 model**, **2 195** ảnh release (`Stimuli/`; bản local có thể ít hơn — [`data/README.md`](../data/README.md)) | BPCER (live-only) | Integration detect + benchmark embedding (§5.2) |
| **`drivers_250_fn`** *(benchmark nội bộ)* | Tài xế thực địa | 393 live → **BPCER** | Avatar ↔ check-in, 576 cặp |
| **`face_antispoofing_vn`** | Live + spoof người Việt | 7 541 live + 3 835 spoof → **BPCER + APCER** | Bổ sung anti-spoof |

Điều kiện chung anti-spoof: crop SFAS `CropImage` + scale từ tên weight (vd. **2.7**), input **80×80 BGR**.

### 5.1 Anti-spoofing — MiniFASNetV2

#### `drivers_250_fn` (live vận hành)

| Ngưỡng | BPCER | Ghi chú |
|--------|-------|---------|
| **0.3** | 5.9% (23/393) | **Default env** — gate BPCER ≤ 10% |
| **0.5** | 8.4% (33/393) | **Ngưỡng đo benchmark (pilot)** — không phải default env |
| 0.7 | 10.9% (43/393) | Vượt gate 10% trên live thực tế |

#### `face_antispoofing_vn` (người Việt Nam, có spoof)

11 376 mẫu (7 541 live, 3 835 spoof).

| Ngưỡng | BPCER | APCER | Ghi chú |
|--------|-------|-------|---------|
| **0.3** | 3.0% (223/7541) | 60.5% (2321/3835) | **Default env** — live tốt; spoof lọt cao |
| **0.5** | 4.0% (300/7541) | 53.4% (2047/3835) | **Ngưỡng đo benchmark (pilot)** — cân bằng tham chiếu |
| 0.7 | 5.4% (405/7541) | 45.9% (1759/3835) | Chặt spoof hơn; live reject tăng nhẹ |

**Đọc kết hợp:** `drivers_250_fn` xác nhận **không từ chối nhầm tài xế thật** (ưu tiên production). `face_antispoofing_vn` xác nhận model **phân biệt được live/spoof trên khuôn mặt Việt** — APCER @ ngưỡng benchmark 0.5 còn cao; vận hành mặc định @ 0.3, theo dõi spoof thực tế và có thể siết ngưỡng env sau go-live.

### 5.2 Embedding / verify — InsightFace `buffalo_l`

#### `drivers_250_fn` (thực địa — metric chốt)

Protocol template enrollment (anchor ↔ probe), 393 ảnh, 88 identity.

| Metric | Giá trị |
|--------|---------|
| AUC | 0.9941 |
| EER | 1.74% |
| τ_EER (cosine) | 0.2212 |
| TAR @ FAR = 1% | 97.92% |
| TAR @ FAR = 0.1% | 97.22% |

#### `CFBD` (dataset repo — Chinese Face and Body)

[Chinese Face and Body Dataset](https://www.scidb.cn/en/detail?dataSetId=6a94311dfe3d4a5684085e4c37949b0f): **117 model**, **2 195** ảnh trên release đủ trong `Stimuli/` (lab + personal; mặt và toàn thân). Label đúng = cột `model` (`D0001`, `PD0001`, … — **không** gom 4 chữ số). Metadata: `Experimental results/MetaData.csv`. Tải: [osf.io/nb963](https://osf.io/nb963/overview). Paper: Hu et al. (2025), *Behavior Research Methods*, [doi:10.3758/s13428-025-02815-y](https://doi.org/10.3758/s13428-025-02815-y).

Protocol: `data/manifest.csv` — mỗi **model** một ảnh `reference` (enrollment) và các ảnh `probe_live`; genuine = probe ↔ reference cùng model; impostor = probe ↔ reference model khác. Chạy: `python scripts/benchmark_cfbd.py` (xem [`docs/RUN.md`](RUN.md)). Kết quả mới nhất: `data/benchmark_cfbd_latest.json`.

| Metric | Giá trị @ ngưỡng vận hành | Ghi chú |
|--------|---------------------------|---------|
| FAR | **1.69%** (3823/225 852) | @ `FACE_MATCH_THRESHOLD=0.25` — **deviation:** gate go-live ≤ 1% ([`docs/TESTING.md`](TESTING.md) §4.2); theo dõi trên staging |
| FRR | **1.80%** (35/1947) | @ `0.25` |
| EER | **1.74%** | τ_EER ≈ **0.249** — khớp thứ tự `drivers_250_fn` (1.74%) |
| BPCER | **1.99%** (41/2064) | @ `ANTI_SPOOF_THRESHOLD=0.3`; CFBD chỉ live — không đo APCER |

42 ảnh manifest bị skip (không detect được mặt). **Đọc kết hợp:** CFBD xác nhận embedding/anti-spoof trên biến thiên within-model (lab/personal, tuổi chụp). FAR trên CFBD cao hơn gate 1% một chút; metric chặt vận hành tài xế vẫn lấy `drivers_250_fn` §5.2 phía trên.

---

## 6. Warmup tại startup

Yêu cầu bắt buộc ([`docs/DEPLOYMENT.md`](DEPLOYMENT.md) §5, §8):

1. Device: **`cpu`** (CPU-only, ADR-1).
2. Load **một lần** tại startup (FastAPI lifespan — `app/main.py`):

   | Loader | Module | Weight | Warmup dummy |
   |--------|--------|--------|--------------|
   | Detect (3.1) | `app/core/insightface_loader.py` | `det_10g.onnx` | ảnh 640×640 RGB |
   | Anti-spoof (4.1) | `app/core/anti_spoof_loader.py` | `2.7_80x80_MiniFASNetV2.pth` | tensor 1×3×80×80 |
   | Embedder (5.2) | `app/core/insightface_embedder_loader.py` | `w600k_r50.onnx` | ảnh aligned 112×112 RGB |

   Cả detect và embedder đọc cùng `INSIGHTFACE_BUFFALO_L_PATH`; thiếu file weight tương ứng → loader đó skip (log warning), app vẫn start.

3. **Warmup inference** — dummy input qua từng model đã load (tránh latency spike request đầu tiên).
4. Inject qua `app.state` (`insightface_app`, `anti_spoof_model`, `insightface_embedder`).
5. Chờ `postgres` và `minio` healthy trước khi nhận traffic.

Log startup kỳ vọng (khi đủ model): `Inference device: cpu` → detect ready → anti-spoof ready → embedder ready (mỗi bước có dòng warmup complete).

`GET /health` expose `device: "cpu"` — [`docs/API.md`](API.md).

---

## 7. Cấu trúc volume `model_storage` (tóm tắt)

```
/app/models/
├── insightface/
│   └── buffalo_l/              # ONNX pack — detect, align, embed
└── anti_spoofing/
    └── 2.7_80x80_MiniFASNetV2.pth
```

Không lưu embedding dưới dạng file — chỉ trong PostgreSQL ([`docs/DATABASE.md`](DATABASE.md)).

---

## 8. Rủi ro và việc cần làm trước production

| Hạng mục | Trạng thái / hành động |
|----------|------------------------|
| APCER trên `face_antispoofing_vn` @ ngưỡng benchmark **0.5** | **53.4%** — chỉ số pilot; vận hành default **0.3** (§4.1); thu thập spoof thực tế và hiệu chỉnh ngưỡng env nếu cần |
| Đồng bộ pipeline crop | Bắt buộc SFAS `CropImage` + scale từ filename weight (vd. `2.7_80x80_*`) |
| Latency tích hợp | Inference **chỉ CPU** — đo khi cần ([`docs/TESTING.md`](TESTING.md) §4.3); **không SLA** |
| License InsightFace | Xác nhận phạm vi nội bộ / thương mại với điều khoản upstream |
| Export ONNX MiniFASNet | Tùy chọn — validate metric nếu chuyển runtime |

---

## 9. Tài liệu liên quan

| Tài liệu | Nội dung |
|----------|----------|
| [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) | Pipeline, early exit, orchestrator |
| [`docs/API.md`](API.md) | `live_score`, `similarity_score`, error codes |
| [`docs/DATABASE.md`](DATABASE.md) | `vector(512)`, audit |
| [`docs/DEPLOYMENT.md`](DEPLOYMENT.md) | Env, Docker, volume (CPU) |
| [`docs/DECISIONS.md`](DECISIONS.md) | ADR CPU-only, largest face, async audit |
