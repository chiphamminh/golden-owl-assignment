# Design

## Context

Xem `proposal.md` để nắm động cơ và phạm vi. Thiết kế này bám sát kiến trúc hiện có trong repo:

- Cấu hình tập trung ở `src/config.py` (`Settings`, `load_settings`), `.env` hiện đặt `OLLAMA_MODEL=llama3.2:latest` (default trong `config.py` là `qwen2.5:3b`) và `EMBEDDING_MODEL=BAAI/bge-small-en-v1.5`.
- Máy local có GPU **NVIDIA GeForce MX550 (2048 MiB VRAM, ~1.9 GB trống)** với các model Ollama đã sẵn có: text-only (`llama3.2:latest`, `qwen2.5:7b-instruct`) và vision (`qwen3-vl:2b`, `qwen2.5vl:3b` đã pull sẵn).
- `src/parser/ocr.py` đã định nghĩa sẵn protocol `OCREngine` (`image_to_text(image) -> str`). Kiểm tra metadata `data/cache/pages/*.json` cho thấy:
  - **7/20 CV** chỉ có `pdf_text` (`pdf_CV1_2col`, `pdf_CV2_2col`, `pdf_CV3_2col`, `pdf_CV5_1col`, `pdf_CV6_1col`, `pdf_CV7_1col`, `pdf_CV8_1col`) — văn bản đầu vào không đổi khi bật Vision OCR.
  - **13/20 CV** có trang đi qua nhánh OCR (tổng **17 trang**: 6 ảnh `img_*` [`image_ocr`], 10 trang `scan_*` [`pdf_ocr`], và **`pdf_CV4_2col` trang 1** [`pdf_ocr`]).
- `src/parser/reader.py` hiện chỉ kiểm tra `source_sha256` khi đọc cache trang (`_load_valid_cache`).
- `src/rag/indexer.py` lưu `store.json` (`version: 1`) chứa `chunks`, `pages`, `profiles`. `src/rag/retriever.py` chứa cả `retrieve` lẫn `rank_chunks_for_eval` (được `src/eval/runner.py` gọi trực tiếp).
- `src/rag/verifier.py` (dòng 16–25, 183) chỉ kiểm tra `_REFUSAL_PHRASE_RE` — chưa khớp câu phủ định tồn tại như *"None of the candidates hold a PhD..."* (`q19`).
- `src/rag/retriever.py` (dòng 16–21, 65–141, 194–206) đưa top `max(top_k, 10)` chunk dense cộng ứng viên khớp `>= 1` token vào `[CANDIDATE PROFILES]` (tối đa 16 chunk), và `_STOPWORDS` chưa loại các từ truy vấn chung chung → `q08–q11` nhận quá nhiều ứng viên thừa.
- Thư viện `rank_bm25` chưa cài trong `.venv`; `torch`, `transformers`, `requests`, `Pillow`, `numpy`, `faiss-cpu`, `sentence-transformers` đã sẵn có.

## Goals / Non-Goals

**Goals:**
- Mọi cải tiến đều bật/tắt sạch qua biến môi trường; default = đúng hành vi Task 1 baseline (`54 passed`, không làm đổi `results/baseline_metrics.json`).
- Từng thí nghiệm chính (`exp1_vision_ocr`, `exp2_hybrid_bm25`, `exp3_qa_v2`, và `exp4_entry_chunk` nếu làm) thay đổi đúng **1 biến**, giữ cố định `OLLAMA_MODEL=llama3.2:latest` để cô lập chính xác nguyên nhân delta metric.
- Không thêm dependency Python mới (giữ `Dockerfile`/setup gọn nhẹ).
- Tách biệt hoàn toàn dữ liệu/cache/index/output của từng thí nghiệm và sinh tự động bảng Before/After + ≥ 5 ví dụ lỗi thực tế.

**Non-Goals:**
- Không đổi chữ ký CLI bắt buộc của `run.py` (`extract`, `index`, `ask`, `eval`).
- Không thay đổi công thức chấm điểm trong `src/eval/ie_metrics.py`, `src/eval/rag_metrics.py` hoặc ngưỡng `0.5` của `q12`/`q17`.
- Không chạy Vision LLM trực tiếp qua `transformers` FP16/BF16 (sẽ OOM trên MX550 2 GB VRAM).
- Không viết `REPORT.md` hoặc sửa `Dockerfile` (Sprint 6).

## Decisions

### 1. Bảng công tắc cấu hình tập trung (`src/config.py` + `.env.example`)
Tất cả field mới trong `Settings` có giá trị mặc định khớp baseline Task 1:

| Biến môi trường | Default (baseline) | Giá trị thí nghiệm | Gắn với |
|---|---|---|---|
| `OCR_BACKEND` | `tesseract` | `vision` | P1 |
| `VISION_OCR_MODEL` | `qwen3-vl:2b` | `qwen3-vl:2b` (fallback `qwen2.5vl:3b`) | P1 |
| `VISION_OCR_DPI` | `220` | `200–250` (nhẹ hơn `OCR_DPI=400`) | P1 |
| `VISION_OCR_MAX_SIDE` | `1600` | `1600` | P1 |
| `RETRIEVAL_MODE` | `dense` | `hybrid` | P2 |
| `RRF_K` | `60` | `60` | P2 |
| `BM25_WEIGHT` | `1.0` | `1.0` | P2 |
| `QA_PROMPT_MODE` | `baseline` | `v2` | P3 |
| `STRICT_TERM_FILTER` | `0` | `1` | P3 |
| `CHUNK_STRATEGY` | `section` | `entry` | P4 (tuỳ chọn) |
| `HF_HUB_OFFLINE` | *(không ép)* | `1` (ghi chú kèm `TRANSFORMERS_OFFLINE=1`) | Phụ |

*Lý do chọn env vars thay vì thêm flag mới vào `run.py`:* Giữ nguyên hợp đồng CLI bắt buộc (`extract`, `index`, `ask`, `eval`), `Settings` vẫn bất biến (`frozen=True`), và script `scripts/run_experiment.py` dễ ghi đè env theo từng `exp_id` mà không rủi ro xung đột flag.

### 2. [P1] `VisionOllamaOCR` qua Ollama `/api/generate` + Cache cô lập backend
- **Kiến trúc:** Thêm `VisionOllamaOCR` trong `src/parser/ocr.py` cài đặt protocol `OCREngine`, cộng helper `create_ocr_engine(settings)` trả về `TesseractOCR` khi `OCR_BACKEND=tesseract` hoặc `VisionOllamaOCR` khi `OCR_BACKEND=vision`.
- **Tiền xử lý ảnh cho VLM:** `ImageOps.exif_transpose`, ghép nền trắng nếu có alpha (`RGBA`/`LA`/`P`), chuyển `RGB`, thu nhỏ giữ tỉ lệ nếu `max(width, height) > vision_ocr_max_side` (mặc định `1600`), mã hóa PNG base64. Không convert grayscale/autocontrast mạnh như Tesseract vì VLM đọc tốt ảnh màu/bố cục gốc.
- **Render PDF scan:** Khi `OCR_BACKEND=vision`, `parse_resume_pages` dùng `vision_ocr_dpi` (mặc định `220`) thay vì `ocr_dpi=400` của Tesseract → giảm kích thước ảnh & thời gian vision encoder đáng kể.
- **Gọi API:** `POST {ollama_base_url}/api/generate` với `model`, `prompt` (yêu cầu chép nguyên văn 100% nội dung CV theo thứ tự đọc, giữ chính xác ký tự email/phone/URL/số/chữ viết hoa, không tóm tắt, không bịa), `images: [b64]`, `stream: false`, `options: {"temperature": 0, "num_predict": 2048}`. Kiểm tra trước qua `GET /api/tags` (`ensure_available`) báo lỗi rõ kèm lệnh `ollama pull <model>` nếu model chưa có.
- **Model chọn cho MX550 (2 GB VRAM):** Chạy trực tiếp **`qwen3-vl:2b`** trước (không cần benchmark tách 1 trang); nếu lỗi hoặc tốc độ quá chậm khi chạy thực tế thì chuyển sang fallback **`qwen2.5vl:3b`** (cả 2 đã pull sẵn).
- **Tối ưu thực thi P1 (tách 2 pha + reuse 7 CV `pdf_text`):**
  1. Kiểm tra `data/cache/pages/*.json`: với **7 CV chỉ có `pdf_text`** và khớp `source_sha256`, tái sử dụng trực tiếp `outputs/extracted/<resume_id>.json` + cache trang sang `exp1_vision_ocr` (giảm ~35% thời gian IE `extract`, kết quả đầu vào giống hệt 100%).
  2. Chạy **2 pha tách biệt** cho **13 CV có OCR** (gồm cả `pdf_CV4_2col`, tổng 17 trang OCR):
     - **Pha A (Parse):** gọi Vision LLM một lượt cho cả 17 trang OCR, lưu từng CV ngay vào `data/experiments/exp1_vision_ocr/cache/pages/` (chống mất dữ liệu nếu dừng giữa chừng).
     - **Pha B (Extract):** giữ nóng `llama3.2:latest` chạy một lượt extract 13 CV — tránh Ollama load/unload qua lại 2 model liên tục trên MX550 2 GB VRAM.
- **Alternative đã loại:** (a) Chạy `Qwen3-VL-2B-Instruct`/`Qwen2.5-VL-3B-Instruct` bằng `transformers` FP16 trực tiếp → vượt 2 GB VRAM MX550, cần `bitsandbytes` phức tạp trên Windows; (b) Hardcode tiền tố `img_`/`scan_` → bỏ sót `pdf_CV4_2col` page 1 (`pdf_ocr`). Gắn vào nhánh fallback `image_ocr`/`pdf_ocr` là sạch và tổng quát.
- **Cache safety (`src/parser/reader.py`):** `_save_cache` ghi thêm `ocr_backend` và `ocr_model` vào JSON cache; `_load_valid_cache` nhận thêm tham số tùy chọn `expected_ocr_backend` / `expected_ocr_model`:
  - Cache cũ không có trường `ocr_backend` vẫn hợp lệ khi `expected_ocr_backend == "tesseract"` (bảo toàn cache baseline).
  - Nếu `expected_ocr_backend == "vision"`, cache thiếu field hoặc khác backend/model → coi là cache miss và chạy lại OCR.
  - Ngoài ra `exp1_vision_ocr` vẫn dùng thư mục riêng `data/experiments/exp1_vision_ocr/cache/pages/` để tuyệt đối không đụng `data/cache/pages/`.

### 3. [P2] Okapi BM25 thuần Python + Reciprocal Rank Fusion (RRF)
- Thêm `src/rag/bm25.py` (~60–80 dòng) cài `BM25Index` (Okapi BM25: `k1=1.5`, `b=0.75`), tái sử dụng `src.rag.router.tokenize` (accent-folding + lowercase + alphanumeric tokens) trên chuỗi `"{section} {candidate_name} {raw_text}"` (hoặc `raw_text` + `section`).
- Dựng `BM25Index` **lazy trong bộ nhớ** (cache theo `(id(loaded_index), len(loaded_index.chunks))` hoặc field tùy chọn trên `LoadedIndex`), không sửa định dạng `store.json` v1 → chạy thẳng trên `data/index` hiện có, không cần re-index, latency truy vấn ~1–3 ms CPU.
- Công thức trộn hạng RRF trên toàn bộ tập chunk:
  $$\text{RRF}(d) = \frac{1}{k + \text{rank}_{\text{dense}}(d)} + w_{\text{bm25}} \cdot \frac{1}{k + \text{rank}_{\text{bm25}}(d)}$$
  với `k = settings.rrf_k` (`60`), `w_bm25 = settings.bm25_weight` (`1.0`), `rank` tính từ `1`. Tie-break ổn định theo điểm dense giảm dần rồi `chunk_id` tăng dần.
- Cập nhật **cả** `retrieve()` lẫn `rank_chunks_for_eval()` (và `src/eval/runner.py` truyền `retrieval_mode`, `rrf_k`, `bm25_weight` từ `settings`).
- *Alternative đã loại:* cài `rank_bm25` (thêm dependency không cần thiết cho corpus ~100–200 chunk); cross-encoder reranker (chậm hơn ngưỡng < 10 ms/query).

### 4. [P3] Strict Term Filtering + QA Prompt v2 + Refusal Consistency
Tất cả 3 cơ chế bám sát các lỗi đã chẩn đoán (`q08–q11`, `q15`, `q16`, `q19`):
- **`STRICT_TERM_FILTER=1` (`src/rag/retriever.py`):**
  - Mở rộng bộ stopword truy vấn (`university`, `degree`, `certified`, `certificate`, `certification`, `programming`, `language`, `languages`, `developer`, `engineer`, `engineering`, `backend`, `frontend`, `fullstack`, `experience`, `experienced`, `using`, `used`, `know`, `knows`, `proficient`, `fluent`, `speak`, `speaks`, `mentioned`, `listed`, `resume`, `resumes`, `work`, `worked`, `role`, `strongest`, `best`, `relevant`, `most`, `all`, `any`, `both`, `tell`, `me`, `find`, `name`, `names`, `people`, `person`, ...).
  - Bảng alias chuẩn hóa nhỏ gọn, tổng quát cho thuật ngữ viết tắt kỹ thuật: ví dụ `go` ↔ `golang`, `k8s` ↔ `kubernetes`, `js` ↔ `javascript`, `ts` ↔ `typescript`, `postgres` ↔ `postgresql` — match theo ranh giới token/word-boundary (`(?<![a-z0-9])term(?![a-z0-9])`) nên `cka` **không bao giờ** khớp `ckad` và `go` **không bao giờ** khớp `google`/`mongo`.
  - Khi `multi_candidate` có ứng viên khớp exact với các token đặc trưng (score == đủ token đặc trưng hoặc ưu tiên tập `matched_rids` exact cao nhất), chỉ đưa đúng các `matched_rids` đó (+ top chunk liên quan giới hạn chặt) vào `[CANDIDATE PROFILES]` thay vì trộn 10–16 ứng viên nhiễu.
- **`QA_PROMPT_MODE=v2` (`src/rag/generator.py` & `src/rag/verifier.py`):**
  - Prompt v2 bổ sung luật theo route:
    - `multi_candidate`: **không dùng** Python list / JSON list trong trường `answer`; viết câu văn/liệt kê ngắn gọn bằng văn bản thường; chỉ nêu tên ứng viên **có bằng chứng trực tiếp** khớp **đúng** yêu cầu trong `[SOURCE ...]`, không liệt kê thêm người không khớp; bắt buộc ≥ 1 citation cho mỗi ứng viên được nêu.
    - `jd_fit`: đối chiếu **tổng số năm kinh nghiệm / seniority** với yêu cầu vị trí trước khi chọn ứng viên (tránh chọn thực tập sinh/junior cho vai trò Senior); nếu có ứng viên đáp ứng phần lớn tiêu chí cốt lõi thì chọn và nêu lý do + citation, tránh từ chối nhầm.
    - Negative existence: nhắc rõ khi kết luận không có ứng viên nào đáp ứng điều kiện hỏi → bắt buộc `answerable: false`, `citations: []`.
  - Hậu kiểm `verify_answer_payload(..., strict_refusal=(settings.qa_prompt_mode == "v2"))`: khi `strict_refusal=True`, bổ sung regex `_NEGATIVE_EXISTENCE_RE` khớp các mẫu mở đầu/mệnh đề toàn cục kiểu:
    - `\bnone of the (?:candidates|resumes|applicants|profiles)\b`
    - `\bno (?:candidate|resume|applicant|one) (?:has|have|holds?|possesses?|meets?|lists?|mentions?)\b`
    - `\bthere (?:is|are) no (?:candidates?|resumes?|applicants?)\b`
    - → ép `answerable: false`, `citations: []` (chỉ áp dụng khi `strict_refusal=True`, không đụng câu khẳng định hợp lệ chỉ nhắc một ứng viên đơn lẻ thiếu chứng chỉ phụ).
- **Gating bảo toàn baseline:** khi `QA_PROMPT_MODE=baseline` và `STRICT_TERM_FILTER=0`, hành vi hệt Task 1 (tái lập được `q19` bug và `baseline_metrics.json`).

### 5. [P4 — Tuỳ chọn] Entry-level Chunking (`src/rag/chunker.py`)
- Thêm tham số `strategy: str = "section"` cho `chunk_pages` (giữ mặc định `"section"`).
- Khi `strategy == "entry"`, chỉ với `section in {"experience", "projects"}`, tách các dòng trong cùng page theo heuristic ranh giới entry:
  - `experience`: dòng chứa khoảng thời gian (`(?:19|20)\d{2}\s*[-–—to]+\s*(?:(?:19|20)\d{2}|present|current)` hoặc `Jan..Dec \d{4}`) hoặc dòng tiêu đề ngắn in hoa/chứa dấu `|`/`—`/`-` ngay trước dòng mô tả bullet.
  - `projects`: dòng tiêu đề ngắn không bắt đầu bằng bullet (`-`, `*`, `•`) đứng sau dòng trống hoặc chứa dấu phân cách `|`/`—` hoặc mốc năm.
- Bỏ qua tách nếu kết quả tạo ra < 2 entry hoặc segment quá ngắn (< 40 ký tự); giữ nguyên `resume_id`, `page`, `section` và nội dung gốc verbatim (chỉ cắt theo ranh giới dòng trên cùng trang, không sửa ký tự → citation verification luôn khớp).
- Truyền `settings.chunk_strategy` từ `src/rag/indexer.py`.

### 6. Kiến trúc thư mục, Experiment Runner & Comparison Scripts
Layout cô lập:
```text
data/experiments/<exp_id>/{cache/pages, cache/extracted, index}/
outputs/experiments/<exp_id>/{extracted/, answers.jsonl, timings.json}
results/baseline_metrics.json                 # Bất biến (read-only)
results/experiments/
  <exp_id>.json                               # Output eval + experiment_config + timings + cost_usd=0.0
  comparison_summary.json
  comparison_summary.md
  error_examples.json
```

Ma trận thí nghiệm dự kiến (không cần chạy lại đủ 4 lệnh cho mỗi exp):
1. `exp1_vision_ocr`: chỉ đổi `OCR_BACKEND=vision` (`qwen3-vl:2b`, fallback `qwen2.5vl:3b` nếu lỗi/chậm), reuse 7 CV `pdf_text` thuần từ baseline, chạy **2 pha** (`parse` 17 trang OCR → `extract` 13 CV gồm `pdf_CV4_2col`), rồi `index` + `ask` + `eval`. Giữ `RETRIEVAL_MODE=dense`, `QA_PROMPT_MODE=baseline`, `STRICT_TERM_FILTER=0`, `CHUNK_STRATEGY=section`, `OLLAMA_MODEL=llama3.2:latest`.
2. `exp2_hybrid_bm25`: chỉ đổi `RETRIEVAL_MODE=hybrid`, tái sử dụng trực tiếp `data/index` và `outputs/extracted` baseline (0s `extract`/`index`), chỉ chạy `ask` + `eval`.
3. `exp3_qa_v2`: chỉ đổi `QA_PROMPT_MODE=v2` + `STRICT_TERM_FILTER=1`, tái sử dụng trực tiếp `data/index` và `outputs/extracted` baseline (0s `extract`/`index`), chỉ chạy `ask` + `eval`.
4. `exp4_entry_chunk` *(tuỳ chọn P4)*: chỉ đổi `CHUNK_STRATEGY=entry`, tái sử dụng `outputs/extracted`, chạy `index` + `ask` + `eval`.
5. `exp_combined`: kết hợp các biến **thực sự cải thiện metric** từ exp1–exp4, tái sử dụng `extracted`/`index` từ exp thắng (chỉ chạy lại `index` nếu thêm P4), sau đó `ask` + `eval`.
6. `exp_llm_7b` *(tuỳ chọn bonus, không cần pull thêm)*: chỉ đổi `OLLAMA_MODEL=qwen2.5:7b-instruct` (tái sử dụng `extracted` và `index`) để so sánh tác động model size nếu còn thời gian và `llama3.2:latest` vẫn hạn chế ở `jd_fit`.

Scripts:
- `scripts/run_experiment.py`: nhận `--exp-id`, `--reuse-extract-from`, `--reuse-index-from` và override biến môi trường rõ ràng; chạy tuần tự các bước cần thiết (`parse/extract` nếu đổi OCR, `index` nếu đổi OCR/chunking, `ask` nếu đổi OCR/retrieval/prompt/chunking/model, sau đó `eval`); đo thời gian từng giai đoạn (`time.perf_counter()`), đo `retrieval_ms_per_query` trực tiếp trên 17 câu answerable, gắn `cost_usd: 0.0` và `experiment_config` vào `results/experiments/<exp_id>.json`. Tự set `HF_HUB_OFFLINE=1` nếu không bị ghi đè khi chạy local offline.
- `scripts/compare_experiments.py`:
  - Đọc `results/baseline_metrics.json` + mọi `results/experiments/*.json` (bỏ qua `comparison_summary.json` và `error_examples.json`).
  - Xuất `comparison_summary.json` & `comparison_summary.md` với bảng Before/After: `IE P/R/F1`, `Recall@1/@3/@5/@10`, `MRR`, `QA correctness`, `mean_token_f1`, `citation_accuracy`, `refusal_rate`, `false_refusal_rate`, delta so với baseline, latency (`parse_s`, `extract_s`, `index_s`, `retrieval_ms/q`, `qa_s/q`), `cost_usd`.
  - Xuất `error_examples.json`: tự động chấm per-resume IE (đặc biệt 6 CV ảnh/scan thấp nhất) và per-question QA (`q07`, `q08–q11`, `q15`, `q16`, `q19`, ghi chú `q12`/`q17` gần ngưỡng `0.49`) đối chiếu baseline vs experiment, chọn ≥ 5 ví dụ lỗi thực tế cụ thể có giá trị gold, output before và output after (không bịa dữ liệu).

## Risks / Trade-offs

- **[Risk] Vision LLM (`qwen3-vl:2b`) chạy chậm hoặc lỗi khi parse 17 trang trên MX550 2 GB VRAM** → Dùng `VISION_OCR_DPI=220`, resize `max_side=1600`, tách 2 pha `parse`→`extract` để không swap model với `llama3.2:latest`, lưu disk cache ngay từng CV, đặt `ollama_timeout=300`s; nếu lỗi hoặc quá chậm thì chuyển ngay sang `qwen2.5vl:3b` (đã pull sẵn).
- **[Risk] `qwen3-vl:2b` có thể bị hallucinate/lặp dòng hoặc thêm lời dẫn kiểu "Here is the text:"** → System/user prompt ép `"Output ONLY the verbatim transcribed text, no markdown fences, no commentary"`, `temperature=0`, `num_predict=2048`, và kiểm tra nhanh `raw_text` sau parse trên vài trang khó (`img_CV5_1col`, `scan_CV5_2col`, `pdf_CV4_2col`).
- **[Risk] `STRICT_TERM_FILTER=1` lọc quá chặt làm rớt mất ứng viên đúng (giảm recall)** → Unit test kiểm tra cả case exact (`CKA` vs `CKAD`, `Go`/`Golang`) lẫn case alias/multi-token; nếu strict filter làm tụt `Recall@5`, đối chiếu trực tiếp trên `exp3_qa_v2` vs baseline và ghi nhận đánh đổi trung thực.
- **[Risk] `q12` và `q17` đang ở `token_f1 = 0.49` (thiếu `0.01`)** → Giữ nguyên evaluator và threshold `0.5` để so sánh công bằng với baseline; `QA_PROMPT_MODE=v2` khuyến khích câu trả lời ngắn gọn đúng trọng tâm (có thể cải thiện tự nhiên mà không chỉnh metric).
- **[Risk] Thời gian sát deadline (`11h00 01/01/2027`)** → Ưu tiên tuyệt đối: P1 → P2 → P3 → `exp_combined` → comparison/error examples; P4 (`exp4_entry_chunk`) và `exp_llm_7b` đánh dấu tuỳ chọn ở cuối để chừa buffer cho Sprint 6 (`REPORT.md`, `Dockerfile`, smoke test).

## Migration Plan

Không có migration phá vỡ: mặc định của mọi biến môi trường mới trùng với hành vi baseline Task 1. Rollback đơn giản là bỏ đặt các biến mới trong `.env` (hoặc xóa thư mục `data/experiments/`, `outputs/experiments/`, `results/experiments/`) — baseline gốc và `54` test cũ không bị ảnh hưởng.
