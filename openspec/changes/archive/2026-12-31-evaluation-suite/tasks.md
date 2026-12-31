## 1. Nền tảng chuẩn hoá

- [x] 1.1 Tạo `src/eval/__init__.py` và `src/eval/normalize.py` (chuẩn hoá text/phone/date/GPA, `token_f1`)
- [x] 1.2 Unit test `tests/test_eval_normalize.py` (phone khác định dạng, token-F1 khớp một phần, chuỗi rỗng)

## 2. Metric IE

- [x] 2.1 Tạo `src/eval/ie_metrics.py`: phân loại field, chấm vô hướng, ghép phần tử mảng (greedy), micro P/R/F1 + `per_field`
- [x] 2.2 Unit test `tests/test_eval_ie.py`: field thiếu = 0, field ngoài gold bị bỏ qua, mảng thừa/thiếu, object array

## 3. Metric Retrieval & QA

- [x] 3.1 Tạo `src/eval/rag_metrics.py`: Recall@K, MRR (gộp theo `(resume_id, page)`), correctness, citation accuracy, refusal/false-refusal
- [x] 3.2 Unit test `tests/test_eval_rag.py`: nhiều nguồn, hạng 3 → 1/3, quote bịa, câu thiếu answer, refusal

## 4. Runner & CLI

- [x] 4.1 Tạo `src/eval/runner.py`: đọc labels/extracted/answers/index, gọi `rank_chunks_for_eval`, ghi `metrics.json` (gồm `config`, `coverage`, `formulas`)
- [x] 4.2 Thay stub `eval` trong `run.py` bằng `_cmd_eval` (+ `--snapshot` tuỳ chọn); lỗi thiếu file → stderr, mã 1
- [x] 4.3 Test CLI/runner với fixture nhỏ (thiếu file → mã khác 0; chạy 2 lần cho kết quả giống nhau)

## 5. Baseline & xác minh

- [x] 5.1 Chạy `.\.venv\Scripts\python.exe run.py eval --labels labels/ --output metrics.json --snapshot results/baseline_metrics.json`
- [x] 5.2 Kiểm tra snapshot khớp `metrics.json`, có `formulas`, coverage (12/20 IE) và xác nhận không có số bịa
- [x] 5.3 Chạy `pytest` (kỳ vọng toàn bộ pass) và `openspec validate evaluation-suite`
- [x] 5.4 Cập nhật `docs/PLAN.md` (đánh dấu Sprint 4) và ghi weakest component từ số liệu thật làm đầu vào Task 2
