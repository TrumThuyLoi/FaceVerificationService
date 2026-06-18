# Local datasets (not committed)

Face images are **PII** — do not commit to public git. Mount or copy datasets locally / on internal CI runners.

## `CFBD/` — Chinese Face and Body Dataset

**Tên chính thức:** **Chinese Face and Body Dataset (CFBD)** — *Lab and personal photos of the same individuals* (Hu et al., 2025, *Behavior Research Methods*, 57, 292). Tên viết tắt **CFBD** dùng trong repo; **không** dùng “Chinese Facial Behavior Database” (không khớp publication / OSF).

| Mục | Chi tiết |
|-----|----------|
| Mô tả (SciDB) | [Chinese Face and Body Dataset](https://www.scidb.cn/en/detail?dataSetId=6a94311dfe3d4a5684085e4c37949b0f) |
| Tải về (OSF) | [osf.io/nb963](https://osf.io/nb963/overview) |
| Bài báo | [doi:10.3758/s13428-025-02815-y](https://doi.org/10.3758/s13428-025-02815-y) |
| Quy mô (full release) | **117** model, **2 195** ảnh; **30** nam, **87** nữ; 10–31 ảnh/model |
| Bản local (kiểm chứng) | **117** model, **2 106** file trong `Stimuli/` (có thể thiếu so với release đủ nếu copy chưa trọn) |

### Mục đích nghiên cứu (theo paper)

CFBD phục vụ nghiên cứu biến thiên **within-person** trên ảnh người Trung Quốc — không chỉ nhận dạng danh tính tĩnh như LFW / CASIA-WebFace / VGGFace2 / MS1MV3:

- Face recognition & face verification (nhiều ảnh / cùng model)
- Biến thiên theo thời gian / tuổi chụp (`age.of.photo.taken`; một số model có ảnh cách nhau **> 5 năm**)
- Face perception — attractiveness, trustworthiness, distinctiveness (TraitRatings)
- Phân tích ảnh hưởng pose, blur, kính, biểu cảm, môi trường lên embedding / similarity

---

### Setup

1. Tải archive từ [OSF nb963](https://osf.io/nb963/overview).
2. **Giải nén nguyên bản** vào `data/CFBD/` — giữ cấu trúc release (không flatten ảnh ra root).
3. (Tuỳ chọn) `DATASET_CFBD_PATH` trỏ tới **root** bản giải nén (không phải `Stimuli/`).

```
data/CFBD/
├── Stimuli/                    # Ảnh stimulus (*.jpg, suffix _c trên disk)
├── Experimental results/
│   ├── MetaData.csv            # Thuộc tính ảnh personal (+ metadata người)
│   ├── TraitRatings.csv        # Điểm perception + cột type (personal/lab)
│   └── Explanation.docx        # Protocol rating & giải thích cột
└── Analysis code/
    ├── User Guide.txt
    ├── CFBD_analysis_of_ratings.R
    └── CFBD_personal_metadata.R
```

Ảnh pipeline nằm trong **`Stimuli/`**. CSV và script R là đặc tả gốc — dùng khi lọc subset (headshot, frontal, clear, …).

---

### Quy mô model (prefix) — đã kiểm chứng trên bản local

**117 model** = **117 class identity riêng**. Cột `model` trong CSV là label đúng (`D0001`, `PD0001`, …).

| Prefix | Số model (local) | Ghi chú |
|--------|------------------|---------|
| `D` | 67 | Model ID dạng `D0001`, `D0067`, … |
| `PD` | 22 | Model ID dạng `PD0001`, … — **khác** `D0001` |
| `PS` | 9 | Model ID dạng `PS0001`, … |
| `S` | 19 | Model ID dạng `S0001`, … |
| **Tổng** | **117** | 67 + 22 + 9 + 19 |

**Sai lầm thường gặp:** gom `D0001`, `PD0001`, `PS0001`, `S0001` thành cùng một người vì cùng bốn chữ số `0001`. Trên bản local có **26** nhóm số bị trùng như vậy — đây là **bốn model khác nhau**.

**Label đúng:** `label = model` (vd. `D0001`, `PD0001`).

**Label sai (tránh):** gom bốn chữ số (`0001`) — gộp nhầm `D0001` với `PD0001`. Helper `tests/datasets/cfbd.py` và `data/manifest.csv` dùng **`model` đầy đủ**.

**Prefix ≠ loại ảnh:** `D0001` vừa có ảnh **personal** (`D0001_19_1_c.jpg`) vừa có ảnh **lab** (`D0001_H_c.jpg`, `D0001_WANF_c.jpg`, …). Prefix `D` / `PD` / `PS` / `S` **không** đồng nghĩa “chỉ lab” hay “chỉ personal”.

Trong code R tác giả (`CFBD_personal_metadata.R`), `substring(model,1,2) ∈ {D0, PD}` được dùng để đếm cohort **“participants in both lab and personal photos”** — tức nhóm tham gia có **cả hai loại ảnh**, không phải quy ước đặt tên personal vs lab. Ý nghĩa đầy đủ của các prefix **chưa** được xác nhận trong README này; cần đọc mục Participants / Dataset Construction trong paper.

---

### Hai loại ảnh (theo **tên file**, không theo prefix model)

#### Personal photos

Do người tham gia cung cấp; tên có **tuổi lúc chụp** và **chỉ số ảnh**:

```
<ModelID>_<Age>_<Index>_c.jpg
```

Ví dụ: `D0001_19_1_c.jpg` → model `D0001`, tuổi 19, ảnh thứ 1 ở tuổi đó; `D0001_20_2_c.jpg` → cùng model, tuổi 20.

Suffix **`_c`** = **cropped** (đã crop khuôn mặt). Trong `MetaData.csv`, cột `image` **không** có `_c` (vd. `D0001_19_1.jpg`); file trên disk là `D0001_19_1_c.jpg`.

#### Laboratory photos

Chụp lab theo protocol chuẩn:

```
<ModelID>_<PhotoType>_c.jpg
```

| Mã | Ý nghĩa (theo quy ước dataset) |
|----|--------------------------------|
| `H` | Headshot |
| `U` | Uncontrolled frontal pose |
| `WAB` | Whole-body A pose, back |
| `WANF` | Whole-body A pose, neutral, frontal |
| `WANL` | Whole-body A pose, neutral, left |
| `WANR` | Whole-body A pose, neutral, right |
| `WASF` | Whole-body A pose, smile, frontal |
| `WASL` | Whole-body A pose, smile, left |
| `WASR` | Whole-body A pose, smile, right |

Ví dụ: `D0001_WANF_c.jpg`, `D0001_H_c.jpg`.

---

### File metadata (`Experimental results/`)

| File | Phạm vi | Nội dung chính |
|------|---------|----------------|
| **`MetaData.csv`** | ~1 417 dòng (ảnh personal) | `model`, `age.of.photo.taken`, `facial.expression`, `face.view`, `body.view`, `posture`, `photo.type`, `environment`, `quality`, `accessories`; thông tin người: `sex` (1=nam, 2=nữ), `age`, `region`, `height`, `weight` |
| **`TraitRatings.csv`** | ~2 106 dòng (khớp `Stimuli/`) | `attractiveness`, `trustworthiness`, `distinctiveness` (thang **1–7**); `type`: **0** = personal, **1** = laboratory |
| **`Explanation.docx`** | Protocol | Giải thích cột và quy trình đánh giá (90 người đánh giá, 3 nhóm trait — theo mô tả release) |

**Giá trị thuộc tính ảnh (MetaData)** — đã map sang tiếng Anh trong CSV:

| Trường | Giá trị |
|--------|---------|
| `facial.expression` | neutral, positive, negative, other |
| `face.view` / `body.view` | frontal, left, right |
| `posture` | standing, sitting, other |
| `photo.type` | headshot, half body, full body |
| `environment` | indoor, outdoor, other |
| `quality` | clear, blurry |
| `accessories` | none, glasses, mask, hat, … |

Không phải mọi ảnh lab đều có dòng trong `MetaData.csv`; ảnh lab vẫn có trong `Stimuli/` và `TraitRatings.csv` (`type=1`).

---

### Giá trị cho Face Verification (repo này)

| Ứng dụng | Cách dùng CFBD |
|----------|----------------|
| **Verify genuine** | Hai ảnh **cùng `model`**, khác tuổi / góc / lab vs personal |
| **Verify impostor** | Ảnh **khác `model`** (vd. `D0001` vs `PD0002`) |
| **Age / longitudinal** | So sánh similarity theo `age.of.photo.taken` hoặc khoảng thời gian |
| **Subset có điều kiện** | Lọc `MetaData.csv` / `TraitRatings.csv` (frontal, clear, headshot, …) |

Thí nghiệm tiềm năng (benchmark phase sau): tuổi vs similarity, clear vs blurry, glasses vs none, pose frontal vs profile — trên pipeline SCRFD → align → embed → cosine.

---

### Biến môi trường & integration test

| Variable | Default |
|----------|---------|
| `DATASET_CFBD_PATH` | `data/CFBD` |

```bash
pytest tests/integration/test_face_detector.py -m dataset -q
```

Cần InsightFace + `Stimuli/` có ảnh.

**Helper `tests/datasets/cfbd.py`:** quét `{DATASET_CFBD_PATH}/Stimuli/` (fallback root flat nếu chưa có `Stimuli/`); label = cột **`model` đầy đủ** (`D0001`, `PD0001`, …).

### `manifest.csv`

Registry benchmark — cột `identity` = **`model` đầy đủ** (`D0001`, không phải `0001`); `path` = `data/CFBD/Stimuli/D0001_19_1_c.jpg`; `role`: `reference` | `probe_live`. Chưa gồm spoof (`CFBD_spoof/` thêm sau).

Regenerate: `python scripts/build_manifest.py` (cần InsightFace + `Stimuli/`). Benchmark: `python scripts/benchmark_cfbd.py` — kết quả `data/benchmark_cfbd_latest.json` (có thể commit số liệu, không commit ảnh).

---

## PII & git

- `data/CFBD/` — **gitignore** (ảnh + CSV gốc).
- Không đưa ảnh khuôn mặt vào log hay artifact CI công khai.
