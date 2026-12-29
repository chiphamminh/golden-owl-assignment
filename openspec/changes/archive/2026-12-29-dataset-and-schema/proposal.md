# Proposal

## Why

Hệ thống Resume Intelligence System cần một **schema dữ liệu chuẩn** và **bộ dữ liệu đánh giá (benchmark dataset + gold labels)** trước khi xây dựng pipeline `extract`, `index`, `ask`, và `eval` ở các sprint tiếp theo. Do đã có sẵn 20 CV synthetic trong `data/resumes/`, việc chốt `resume.schema.json`, viết JD cho vị trí Senior Backend Developer, quy ước `resume_id` tránh trùng tên file, và tạo bộ nhãn chuẩn + script kiểm tra ngay ở Sprint 1 đảm bảo mọi bước trích xuất và đánh giá phía sau bám đúng hợp đồng đầu ra của đề bài (`assignments/01-resume-intelligence/README.md`).

## What Changes

### Trong phạm vi (In Scope)
- **Tạo `resume.schema.json`** ở thư mục gốc với đủ 8 key top-level bắt buộc (`name`, `email`, `phone`, `education`, `experience`, `skills`, `projects`, `certifications`), trong đó 5 key cuối là mảng (`array`); quy ước giá trị thiếu là `null` hoặc `[]`.
- **Chuẩn hóa quy ước `resume_id`** theo `<subfolder>_<stem>` (ví dụ `pdf_CV1_2col`, `scan_CV1_1col`, `img_CV1_2col`) để xử lý triệt để việc trùng tên gốc (`CV1_2col`, `CV2_2col`, `CV3_2col`) giữa `img/` và `pdf/` mà không cần đổi tên file gốc.
- **Cập nhật `data/job_description.md`** (hiện đang rỗng) bằng 1 JD tiếng Anh cho vị trí **Senior Backend Developer** để phục vụ nhóm câu hỏi JD-fit.
- **Ghi nhận & kiểm kê bộ 20 CV synthetic hiện có** trong `data/resumes/` (không chỉnh sửa nội dung, không đọc hàng loạt để tiết kiệm token):
  - `pdf/`: 8 file (4 file 2-col, 4 file 1-col)
  - `pdf_scanned/`: 6 file (3 file 1-col, 3 file 2-col)
  - `img/`: 6 file (3 file 1-col, 3 file 2-col)
- **Tạo hướng dẫn prompt (`labels/PROMPTS.md`)** để người dùng dán trực tiếp lên AI web nhằm sinh nhanh 2 bộ nhãn (tiết kiệm token, đúng AI tools policy của đề bài) kèm bước rà soát thủ công:
  - `labels/ie_gold.json`: nhãn chuẩn cho ≥ 10 CV (phủ đủ 3 loại input và layout 1-col / 2-col), validate khớp `resume.schema.json`.
  - `labels/qa_gold.jsonl`: ≥ 20 câu hỏi (gồm single-candidate, multi-candidate, comparison, JD-fit, và ≥ 3 câu `unanswerable`) kèm đáp án kỳ vọng và nguồn `resume_id` / `page`.
- **Tạo script kiểm tra tự động `scripts/validate_labels.py`** (và `manifest` kiểm kê dataset nếu cần) để xác thực `resume.schema.json`, `labels/ie_gold.json`, `labels/qa_gold.jsonl`, sự tồn tại của `resume_id`, và tỷ lệ phân bổ các loại input/câu hỏi.

### Ngoài phạm vi (Out of Scope)
- Không chỉnh sửa bất kỳ file nào trong `assignments/`.
- Không triển khai code parsing/OCR, trích xuất LLM, chunking, FAISS indexing, RAG chatbot hay suite `run.py eval` (thuộc Sprint 2–4).
- Không tự đọc trực tiếp nội dung 20 file CV bằng agent (để tiết kiệm token; phần gán nhãn do người dùng chạy qua prompt trên AI web và rà soát thủ công).
- Không thu thập thêm CV mới vì 20 CV hiện tại đã đạt ngưỡng tối thiểu và phủ đủ 3 loại định dạng + đa dạng layout.
- Không sửa đổi hoặc đổi tên các file gốc trong `data/resumes/`.

## Capabilities

### New Capabilities
- `resume-schema`: Định nghĩa hợp đồng JSON Schema chuẩn (`resume.schema.json`) cho dữ liệu trích xuất từ CV, bao gồm 8 key top-level bắt buộc, kiểu dữ liệu, cấu trúc item con gọn nhẹ, quy tắc giá trị thiếu (`null`/`[]`), và quy ước định danh `resume_id` duy nhất.
- `benchmark-dataset`: Quản lý bộ dataset kiểm thử tiếng Anh (`data/resumes/`, `data/job_description.md`), bộ nhãn chuẩn (`labels/ie_gold.json`, `labels/qa_gold.jsonl`), template prompt hỗ trợ gán nhãn bằng AI web (`labels/PROMPTS.md`), và quy trình kiểm tra tự động tính toàn vẹn dữ liệu & nhãn.

### Modified Capabilities
<!-- Không có capability nào tồn tại trước đó -->

## Impact

- **File mới / cập nhật:**
  - `resume.schema.json` (mới)
  - `data/job_description.md` (ghi nội dung JD Senior Backend Developer)
  - `labels/PROMPTS.md` (mới — prompt template cho AI web để sinh `ie_gold.json` và `qa_gold.jsonl`)
  - `labels/ie_gold.json` (do người dùng tạo qua AI web + rà soát thủ công)
  - `labels/qa_gold.jsonl` (do người dùng tạo qua AI web + rà soát thủ công)
  - `scripts/validate_labels.py` (mới — kiểm tra schema & bộ nhãn bằng Python)
- **Phụ thuộc:** Dùng Python 3.11+ và gói `jsonschema` để chạy script validate.
- **Tương thích ngược & Sprint tiếp theo:** Là đầu vào trực tiếp cho:
  - Sprint 2 (`ingestion-and-extraction`): `python run.py extract --input <dir> --output <dir>` phải sinh JSON khớp `resume.schema.json` và dùng đúng quy ước `resume_id`.
  - Sprint 3 (`section-indexing-and-rag`): `ask` sử dụng `data/job_description.md` cho câu hỏi JD-fit và trả citation trỏ đúng `resume_id`/`page`.
  - Sprint 4 (`evaluation-suite`): `python run.py eval --labels labels/ --output metrics.json` đọc trực tiếp `labels/ie_gold.json` và `labels/qa_gold.jsonl`.
