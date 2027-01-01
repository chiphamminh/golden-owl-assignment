# Proposal

## Why

Baseline Task 1 đã đóng băng tại `results/baseline_metrics.json` (`IE F1=0.7537`, `MRR=0.9202`, `Recall@5=0.9118`, `QA correctness=0.5294` [9/17], `citation_accuracy=0.8125`, `refusal_rate=0.6667` [2/3], `false_refusal_rate=0.0588` [1/17]), nhưng bộc lộ 3 nút thắt lỗi rõ ràng: (1) 6/6 CV điểm IE thấp nhất đều là ảnh/scan bị lỗi Tesseract OCR (sai email/phone, mất `skills`/`highlights` ở `img_CV5_1col`, sai `q07`), (2) 4/4 câu `multi_candidate` (`q08–q11`) đều dính `wrong_src` do prompt/filter lỏng khiến trả tràn danh sách hoặc Python list, và (3) lỗi refusal & seniority reasoning (`q19` trả *"None of the candidates hold a PhD..."* nhưng lại gán `answerable: true`, `q15` false refusal, `q16` chọn intern thay vì senior 10 năm). Đề bài Task 2 yêu cầu thực hiện các cải tiến có đo lường Before/After, latency, cost và phân tích lỗi trước deadline `11h00 01/01/2027` mà không làm mất khả năng tái lập baseline.

## What Changes

Tất cả thay đổi đều **opt-in qua biến môi trường** (giá trị mặc định giữ nguyên 100% hành vi Baseline Task 1, không có thay đổi phá vỡ **non-breaking**):

- **[P1 — Cao nhất] Vision LLM OCR (`OCR_BACKEND=tesseract|vision`):** Bổ sung `VisionOllamaOCR` theo protocol `OCREngine`, gọi Ollama `/api/generate` kèm ảnh base64 đã resize (`VISION_OCR_MAX_SIDE=1600`, `VISION_OCR_DPI=220`) cho đúng 17 trang đi qua nhánh fallback OCR (`image_ocr` + `pdf_ocr`, gồm cả `pdf_CV4_2col` trang 1), giữ nguyên các trang `pdf_text`. Ghi nhận `ocr_backend` + `ocr_model` vào metadata cache trang để tránh dùng nhầm cache Tesseract. *(Cả `qwen3-vl:2b` và `qwen2.5vl:3b` đã được pull sẵn; ưu tiên chạy `qwen3-vl:2b` trước và fallback `qwen2.5vl:3b` nếu lỗi hoặc quá chậm trên GPU MX550 2 GB VRAM).*
- **[P2] Hybrid Search Dense + BM25 RRF (`RETRIEVAL_MODE=dense|hybrid`):** Bổ sung chỉ mục Okapi BM25 thuần Python (tái sử dụng `router.tokenize`, 0 thư viện ngoài) dựng trong bộ nhớ từ `LoadedIndex.chunks` và trộn hạng bằng Reciprocal Rank Fusion (`RRF_K=60`, `BM25_WEIGHT=1.0`) đồng bộ ở cả `retrieve` lẫn `rank_chunks_for_eval`. Hoạt động trực tiếp trên `data/index` hiện có, không cần re-index, latency < 10 ms/query CPU.
- **[P3] Siết Prompt, Structured Filtering & Refusal Consistency (`QA_PROMPT_MODE=baseline|v2`, `STRICT_TERM_FILTER=0|1`):**
  - Mở rộng stopword truy vấn, lọc exact token/word-boundary và alias thuật ngữ (`go`/`golang`, phân biệt `CKA` vs `CKAD`) trong bước augment ứng viên `multi_candidate`.
  - Prompt v2 cấm format Python list, chỉ liệt kê ứng viên có bằng chứng trực tiếp trong `[SOURCE ...]`, hướng dẫn so sánh thâm niên/seniority cho `jd_fit` (`q16`), và hạn chế từ chối nhầm khi đã có bằng chứng liên quan (`q15`).
  - Mở rộng nhận diện câu phủ định tồn tại trong `verifier.py` (`"none of the candidates..."`, `"no candidate holds/has..."`) để bảo đảm `answerable: false` và `citations: []` (`q19`).
- **[P4 — Tuỳ chọn] Entry-level chunking (`CHUNK_STRATEGY=section|entry`):** Tách từng job/project trong mục `experience`/`projects` thành chunk riêng theo heuristic header/date trong `chunker.py`, bảo toàn `resume_id`, `page` và text gốc verbatim. Chỉ triển khai sau khi P1–P3 và `exp_combined` hoàn tất nếu còn thời gian.
- **Hạ tầng thí nghiệm & bảng Before/After (`experiment-ablation`):**
  - Cô lập toàn bộ cache/index/output theo `data/experiments/<exp_id>/`, `outputs/experiments/<exp_id>/`, `results/experiments/<exp_id>.json`.
  - Runner thí nghiệm tái lập từng ablation đơn biến và `exp_combined` (tùy chọn bonus `exp_llm_7b` đổi sang `qwen2.5:7b-instruct` đã sẵn trên máy nếu cần), ghi `timings.json` (`parse_s`, `extract_s`, `index_s`, `retrieval_ms_per_query`, `qa_s_per_query`), `cost_usd: 0.0` và `experiment_config`.
  - Script tổng hợp sinh tự động `comparison_summary.md` + `comparison_summary.json` và `error_examples.json` (≥ 5 ví dụ lỗi thực tế trước/sau phục vụ Sprint 6 `REPORT.md`).
- **Cải thiện phụ:** Tài liệu hóa & hỗ trợ `HF_HUB_OFFLINE=1` (+ `TRANSFORMERS_OFFLINE=1`) trong `.env.example` và runner để tránh `SentenceTransformer` retry mất ~30–40s khi chạy offline.

### In Scope
- P1 (`VisionOllamaOCR` + cache metadata), P2 (Okapi BM25 + RRF), P3 (strict filtering + QA prompt v2 + negative-existence refusal), `HF_HUB_OFFLINE=1`.
- Thí nghiệm đơn biến (`exp1_vision_ocr`, `exp2_hybrid_bm25`, `exp3_qa_v2`), tổ hợp tốt nhất (`exp_combined`), và P4 (`exp4_entry_chunk`) ở mức tuỳ chọn.
- Runner đo latency/cost, script sinh bảng Before/After và trích ≥ 5 ví dụ lỗi thực tế từ artifact thật.
- Kiểm thử đơn vị offline (`pytest`) xác nhận chế độ mặc định tương thích baseline và các chế độ mới hoạt động đúng.

### Out of Scope
- Chỉnh sửa `assignments/`, `data/resumes/`, `labels/` hoặc ghi đè `results/baseline_metrics.json`, `data/cache/`, `data/index/`, `outputs/`.
- Thay đổi công thức chấm điểm trong `src/eval/ie_metrics.py`, `src/eval/rag_metrics.py` hoặc `src/eval/runner.py` (kể cả ngưỡng `0.5` của `q12`/`q17` — giữ nguyên trung thực và ghi nhận làm limitation ở `REPORT.md`).
- Thay đổi interface CLI bắt buộc của `run.py` (`extract`, `index`, `ask`, `eval`).
- Cross-encoder reranker nặng, API cloud trả phí, fine-tuning, hoặc `transformers` FP16 trực tiếp (vượt VRAM MX550 2 GB).
- Viết báo cáo cuối `REPORT.md`, cập nhật `Dockerfile` và smoke test đóng gói (thuộc Sprint 6).

## Capabilities

### New Capabilities
- `experiment-ablation`: Điều phối chạy thí nghiệm ablation đơn biến cô lập khỏi baseline, đo lường latency và cost (`$0` local), tổng hợp bảng Before/After so với `results/baseline_metrics.json` và xuất ≥ 5 ví dụ lỗi thực tế trước/sau phục vụ báo cáo Task 2.

### Modified Capabilities
- `document-parsing`: Mở rộng cơ chế OCR local và cache trang để hỗ trợ chọn backend `tesseract` (mặc định) hoặc `vision` (Vision LLM qua Ollama local trên nhánh fallback `image_ocr`/`pdf_ocr`) kèm metadata `ocr_backend`/`ocr_model` chống va chạm cache.
- `section-indexing`: Bổ sung chiến lược chia đoạn tuỳ chọn `entry` cho `experience`/`projects` (mặc định giữ nguyên `section`) vẫn bảo toàn ranh giới trang, `resume_id`, `page` và văn bản gốc verbatim.
- `grounded-rag-qa`: Bổ sung chế độ truy xuất hybrid Dense + BM25 RRF (`RETRIEVAL_MODE=hybrid`, mặc định `dense`), siết bộ lọc `multi_candidate` theo word-boundary/alias + prompt v2 (`STRICT_TERM_FILTER`, `QA_PROMPT_MODE`), và chuẩn hóa phát hiện câu phủ định tồn tại thành `answerable: false, citations: []`.

## Impact

- **Cấu hình & môi trường:** `src/config.py`, `.env.example` (thêm biến môi trường opt-in với default = baseline, không đổi hành vi `.env` cũ).
- **Parser (P1):** `src/parser/ocr.py` (`VisionOllamaOCR`, factory theo settings), `src/parser/reader.py` (metadata `ocr_backend`/`ocr_model` trong cache), `src/ie/extractor.py` & `src/rag/indexer.py` (chỉ truyền OCR backend từ settings khi chưa inject `ocr_engine`).
- **RAG (P2, P3, P4):** `src/rag/bm25.py` (mới, Okapi BM25 thuần Python), `src/rag/retriever.py` (hybrid RRF + strict structured filter), `src/rag/generator.py` (prompt v2), `src/rag/verifier.py` (negative-existence refusal regex), `src/rag/pipeline.py` (truyền settings flags), `src/rag/chunker.py` (tuỳ chọn P4 `entry` chunking).
- **Eval & Scripts:** `src/eval/runner.py` (chỉ truyền `retrieval_mode` / RRF params từ settings vào `rank_chunks_for_eval`, giữ nguyên công thức & JSON baseline), `scripts/run_experiment.py` (mới), `scripts/compare_experiments.py` (mới).
- **Tests:** Thêm unit tests offline trong `tests/test_vision_ocr.py`, `tests/test_hybrid_retrieval.py`, `tests/test_qa_v2.py`, `tests/test_experiment_compare.py` (và `tests/test_entry_chunking.py` nếu triển khai P4).
- **Dependencies:** Không cần cài thêm thư viện Python mới (`requests`, `Pillow`, `numpy`, `faiss-cpu`, `sentence-transformers` đã có sẵn; BM25 thuần Python).
- **Artifacts mới:** `data/experiments/<exp_id>/`, `outputs/experiments/<exp_id>/`, `results/experiments/`.
- **Model local đã sẵn sàng:** `llama3.2:latest`, `qwen2.5:7b-instruct` (text LLM), `qwen3-vl:2b` và `qwen2.5vl:3b` (Vision LLM đã pull sẵn).
