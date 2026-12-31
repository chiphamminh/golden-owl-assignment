# Proposal

## Why

Sprint 1–3 đã tạo đủ artifact Task 1 (IE JSON, FAISS index, `answers.jsonl`, gold labels) nhưng `python run.py eval` vẫn là stub nên chưa có con số nào để báo cáo. Đề bài yêu cầu mọi metric trong `REPORT.md` phải tái lập được bằng một lệnh; Sprint 5 (Task 2) cũng cần baseline này để tìm thành phần yếu nhất và so sánh ablation.

## What Changes

- Thêm package `src/eval/` với các metric deterministic (không LLM-judge, không mạng):
  - **IE**: Precision / Recall / F1 mức field, so khớp `outputs/extracted/<resume_id>.json` với `labels/ie_gold.json`.
    - Field có cấu trúc rõ (email, phone, date, GPA): normalized exact match.
    - Field text (name, title, company, institution, degree, description...): token-F1.
    - Field mảng (skills, highlights, education, experience, projects, certifications): match theo từng phần tử.
    - Phạm vi chấm: mọi field có trong ground truth. Field thiếu trong prediction tính 0; field không có trong ground truth không tính điểm.
  - **Retrieval**: Recall@K và MRR theo cặp `(resume_id, page)` từ `labels/qa_gold.jsonl`, tái sử dụng `rank_chunks_for_eval`.
  - **QA**: answer correctness, citation accuracy, refusal rate trên câu `answerable: false`.
- Hoàn thiện lệnh `python run.py eval --labels labels/ --output metrics.json` (thay stub), ghi JSON có cấu trúc `ie`, `retrieval`, `qa`.
- Lưu snapshot baseline vào `results/baseline_metrics.json` (kèm công thức từng metric để đưa vào `REPORT.md`).
- Unit test cho các hàm metric bằng dữ liệu nhỏ tự dựng.

### Trong phạm vi
- Metric Task 1 baseline, CLI `eval`, snapshot baseline, tài liệu công thức, unit test.

### Ngoài phạm vi
- LLM-as-judge, ablation/Task 2, viết `REPORT.md`, slash-command router (đều thuộc sprint sau).
- Sửa `assignments/`, `data/resumes/` hoặc đọc CV gốc; chạy lại `extract`/`index`/`ask`.

## Capabilities

### New Capabilities
- `ie-evaluation`: metric P/R/F1 mức field cho trích xuất thông tin theo luật so khớp theo loại field.
- `rag-evaluation`: metric Retrieval (Recall@K, MRR) và QA (answer correctness, citation accuracy, refusal rate).
- `eval-reporting`: lệnh `run.py eval`, định dạng `metrics.json` và snapshot `results/baseline_metrics.json` kèm công thức.

### Modified Capabilities
<!-- Không có: các spec hiện có không đổi yêu cầu. -->

## Impact

- Code mới: `src/eval/` (`ie_metrics.py`, `rag_metrics.py`, `normalize.py`, `runner.py`); sửa `run.py` (subcommand `eval`); thêm tests trong `tests/`.
- Artifact mới: `metrics.json` (output), `results/baseline_metrics.json`.
- Không thêm dependency; không đổi `requirements.txt`/Dockerfile.
- Lưu ý dữ liệu: `labels/ie_gold.json` hiện chỉ có 12/20 resume, nên IE chỉ chấm 12 resume này và báo rõ coverage; `qa_gold.jsonl` có 20 câu (17 answerable, 3 unanswerable).
