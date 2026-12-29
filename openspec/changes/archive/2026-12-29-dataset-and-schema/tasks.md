# Tasks

## 1. Schema & Job Description

- [x] 1.1 Tạo `resume.schema.json` ở thư mục gốc theo JSON Schema Draft 2020-12 gồm đủ 8 key bắt buộc (`name`, `email`, `phone`, `education`, `experience`, `skills`, `projects`, `certifications`), `additionalProperties: false` ở top-level, kiểu `string|null` cho 3 trường đầu và `array` cho 5 trường cuối; kiểm chứng bằng `python -c "import json, jsonschema; s=json.load(open('resume.schema.json', encoding='utf-8')); jsonschema.Draft202012Validator.check_schema(s); print('OK')"` (nếu chưa cài `jsonschema`, chạy `pip install jsonschema` trước).
- [x] 1.2 Ghi nội dung tiếng Anh cho `data/job_description.md` vị trí **Senior Backend Developer** (gồm Summary, Responsibilities, Must-Have Requirements, Nice-to-Have, Education); kiểm chứng file không rỗng và đủ 5 mục chính bằng `python -c "t=open('data/job_description.md', encoding='utf-8').read(); assert len(t)>300 and all(k in t for k in ['Responsibilities','Must-Have','Nice-to-Have']); print('OK', len(t))"`.

## 2. Script kiểm tra dữ liệu & nhãn

- [x] 2.1 Tạo `scripts/validate_labels.py` hỗ trợ kiểm tra: (a) thống kê 20 CV trong `data/resumes/` và sinh tập `resume_id` duy nhất theo quy ước `<parent_folder>_<stem>` (không đọc nội dung CV, không sửa file gốc), (b) kiểm tra tính hợp lệ của `resume.schema.json`, (c) kiểm tra `labels/ie_gold.json` (≥ 10 CV, phủ đủ `pdf`/`pdf_scanned`/`img` và 1-col/2-col, mọi key tồn tại, 100% pass schema), và (d) kiểm tra `labels/qa_gold.jsonl` (≥ 20 dòng JSON hợp lệ, ID không trùng, đủ 4 nhóm + ≥ 3 `answerable: false`, mọi `sources[].resume_id` hợp lệ, `page >= 1`); hỗ trợ cờ `--allow-missing-labels` để chạy được trước khi người dùng điền nhãn. Kiểm chứng bằng `python scripts/validate_labels.py --allow-missing-labels`.
- [x] 2.2 Viết kiểm thử tự kiểm tra nhanh logic của schema & `resume_id` (case hợp lệ, case thiếu key bắt buộc, case `skills: null`, case trùng tên gốc `pdf/CV1_2col.pdf` vs `img/CV1_2col.png`) trực tiếp qua lệnh inline hoặc `--self-test` trong `scripts/validate_labels.py`; kiểm chứng bằng `python scripts/validate_labels.py --self-test`.

## 3. Prompt templates hỗ trợ gán nhãn bằng AI web

- [x] 3.1 Tạo `labels/PROMPTS.md` chứa đầy đủ: (a) bảng ánh xạ 20 `resume_id` quy ước ↔ đường dẫn file trong `data/resumes/` và gợi ý chọn 12 CV cân bằng (4 `pdf`, 4 `pdf_scanned`, 4 `img`, mỗi nhóm đủ 1-col và 2-col), (b) Prompt 1 để dán lên AI web tạo `labels/ie_gold.json` theo đúng `resume.schema.json`, (c) Prompt 2 để dán lên AI web tạo `labels/qa_gold.jsonl` kèm `data/job_description.md` (đủ 4 nhóm + ≥ 3 `unanswerable`), và (d) checklist rà soát thủ công (contact, ngày tháng, số trang, quote, xác nhận câu `unanswerable` thật sự không có trong corpus). Kiểm chứng `labels/PROMPTS.md` chứa đủ 20 `resume_id`, 2 prompt block và checklist.

## 4. Sinh & rà soát nhãn chuẩn (người dùng thực hiện)

- [x] 4.1 Dùng Prompt 1 trong `labels/PROMPTS.md` trên AI web để tạo `labels/ie_gold.json` (≥ 10 CV, khuyến nghị 12 CV phủ đủ 3 loại input và 2 layout), rà soát thủ công lại với CV gốc, rồi kiểm chứng bằng `python scripts/validate_labels.py --check-ie`.
- [x] 4.2 Dùng Prompt 2 trong `labels/PROMPTS.md` trên AI web để tạo `labels/qa_gold.jsonl` (≥ 20 câu: `single_candidate`, `multi_candidate`, `comparison`, `jd_fit`, và ≥ 3 `unanswerable`), rà soát thủ công số trang/`resume_id`/đáp án, rồi kiểm chứng bằng `python scripts/validate_labels.py --check-qa`.

## 5. Xác minh tích hợp Sprint 1

- [x] 5.1 Chạy kiểm tra toàn bộ không cờ bỏ qua: `python scripts/validate_labels.py` và xác nhận trả mã thoát 0 (đủ 20 CV, `data/job_description.md` hợp lệ, `resume.schema.json` hợp lệ, `labels/ie_gold.json` ≥ 10 CV pass schema, `labels/qa_gold.jsonl` ≥ 20 câu đủ phân bổ).
- [x] 5.2 Xác nhận không có thay đổi nào dưới `assignments/` và `data/resumes/`, đồng thời xác nhận hợp đồng CLI dự kiến cho các sprint sau (`run.py extract --input <dir> --output <dir>`, `run.py index --input <dir>`, `run.py ask --questions <file.jsonl> --output <answers.jsonl>`, `run.py eval --labels labels/ --output metrics.json`) tương thích với `resume.schema.json`, `labels/ie_gold.json`, `labels/qa_gold.jsonl` và quy ước `resume_id`. Kiểm chứng bằng `git status --short assignments/ data/resumes/`.

## Workflow follow-up

- Sau khi hoàn thành và verify toàn bộ task, chạy `/openspec-archive-change dataset-and-schema` để đưa spec `resume-schema` và `benchmark-dataset` vào `openspec/specs/`.
- Chuyển sang Sprint 2 (`/openspec-propose ingestion-and-extraction`).
