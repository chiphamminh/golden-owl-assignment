# Design

## Context

Xem `proposal.md` (mục Why) để biết động lực chung. Trạng thái hiện tại của repo:
- `data/resumes/` đã có 20 CV synthetic chia vào 3 thư mục:
  - `pdf/` (8 file: `CV1_2col.pdf`–`CV4_2col.pdf`, `CV5_1col.pdf`–`CV8_1col.pdf`)
  - `pdf_scanned/` (6 file: `CV1_scan1col.pdf`–`CV3_scan1col.pdf`, `CV4_scan2col.pdf`–`CV6_scan2col.pdf`)
  - `img/` (6 file: `CV1_2col.png`–`CV3_2col.png`, `CV4_1col.png`–`CV6_1col.png`)
- Phát hiện 3 cặp trùng tên file gốc (`CV1_2col`, `CV2_2col`, `CV3_2col`) giữa `pdf/` và `img/`.
- `data/job_description.md` hiện tồn tại nhưng rỗng (0 byte).
- Để tiết kiệm token và thời gian trước deadline `2027-01-01 11:00`, agent không đọc nội dung các file CV; việc gán nhãn `ie_gold.json` và `qa_gold.jsonl` sẽ do người dùng chạy qua prompt trên AI web rồi rà soát thủ công.

## Goals / Non-Goals

**Goals:**
- Chốt một `resume.schema.json` đủ chặt để validate cấu trúc nhưng đủ linh hoạt cho LLM local nhỏ (`qwen2.5:3b` / `7b`) trích xuất ổn định.
- Đảm bảo `resume_id` không bao giờ va chạm giữa các thư mục con và dễ tái sử dụng cho cả private test set ở Sprint 2–4.
- Thiết kế định dạng `labels/ie_gold.json` và `labels/qa_gold.jsonl` tối giản, thuận tiện để `src/eval/` (Sprint 4) tính trực tiếp IE P/R/F1, Recall@K, MRR, QA correctness, citation accuracy, refusal rate.
- Cung cấp prompt dán-và-chạy trong `labels/PROMPTS.md` cùng script `scripts/validate_labels.py` kiểm tra tự động sau khi người dùng tạo file nhãn.

**Non-Goals:**
- Không đổi tên hoặc chuyển đổi định dạng các file gốc trong `data/resumes/`.
- Không xây dựng giao diện gán nhãn phức tạp hay pipeline sinh dữ liệu tự động.
- Không bổ sung các trường ngoài yêu cầu đề bài gây khó cho mô hình trích xuất local (ví dụ: không bắt buộc `gpa_scale`, `salary_expectation`, hay `end_date` ISO-8601 cứng).

## Decisions

### 1. Cấu trúc `resume.schema.json`
Dùng JSON Schema **Draft 2020-12** với `additionalProperties: false` ở top-level (đảm bảo đầu ra gọn sạch) và 8 key bắt buộc:
- `name`: `["string", "null"]`
- `email`: `["string", "null"]`
- `phone`: `["string", "null"]`
- `education`: `array` of object `{degree, institution, start_date, end_date, gpa}` (tất cả `["string", "null"]`)
- `experience`: `array` of object `{title, company, start_date, end_date, location, highlights}` (`highlights` là `array` of `string`, các trường còn lại `["string", "null"]`)
- `skills`: `array` of `string`
- `projects`: `array` of object `{name, description, technologies, url}` (`technologies` là `array` of `string`, các trường còn lại `["string", "null"]`)
- `certifications`: `array` of object `{name, issuer, date}` (tất cả `["string", "null"]`)

**Lý do chọn cấu trúc này:**
- Khớp hoàn toàn với yêu cầu của đề bài (`name`, `email`, `phone`, `education`, `experience`, `skills`, `projects`, `certifications`; 5 key cuối là list).
- Giữ `start_date` / `end_date` / `date` dạng chuỗi tự do (ví dụ `"2021-06"`, `"Jun 2021"`, `"Present"`) thay vì ràng buộc regex ISO cứng, tránh đánh rớt các CV viết ngày khác định dạng.
- Đặt `skills` phẳng là `string[]` thay vì object theo nhóm để dễ chuẩn hóa và tính Precision/Recall/F1 xác định (deterministic) ở Sprint 4.

**Phương án thay thế đã cân nhắc:**
- *Schema lồng sâu (phân loại hard/soft skills, parse địa chỉ, chuẩn hóa ngày ISO)* → Bị loại vì làm giảm tỷ lệ pass schema với LLM local nhỏ và tăng công gán nhãn thủ công mà không tăng giá trị đánh giá cốt lõi.

### 2. Quy ước `resume_id` theo thư mục con
Quy ước:
```text
Nếu file nằm trực tiếp trong <input_dir>: resume_id = <stem>
Nếu file nằm trong thư mục con:          resume_id = <rel_dir_joined_by_underscore>_<stem>
```
Ví dụ thực tế với `data/resumes/`:
- `data/resumes/pdf/CV1_2col.pdf` → `pdf_CV1_2col`
- `data/resumes/pdf_scanned/CV1_scan1col.pdf` → `pdf_scanned_CV1_scan1col`
- `data/resumes/img/CV1_2col.png` → `img_CV1_2col`

**Lý do:** Không cần đụng vào file gốc trong `data/resumes/`, giải quyết dứt điểm 3 cặp trùng tên stem, và hoạt động nhất quán khi bộ chấm chạy `run.py extract --input <private_dir>` (kể cả khi thư mục test phẳng hoặc lồng nhau).

### 3. Định dạng `labels/ie_gold.json` và `labels/qa_gold.jsonl`
- **`labels/ie_gold.json`**: Dùng JSON object map từ `resume_id` sang đối tượng resume tuân thủ `resume.schema.json`:
  ```json
  {
    "pdf_CV1_2col": {
      "name": "...",
      "email": "...",
      "phone": null,
      "education": [],
      "experience": [],
      "skills": [],
      "projects": [],
      "certifications": []
    }
  }
  ```
  Giúp tra cứu O(1) khi chạy `run.py eval`, tránh trùng `resume_id` do đặc tính key duy nhất của JSON object.
- **`labels/qa_gold.jsonl`**: Mỗi dòng là một JSON object:
  ```json
  {
    "id": "q01",
    "type": "single_candidate | multi_candidate | comparison | jd_fit | unanswerable",
    "question": "...",
    "expected_answer": "...",
    "answerable": true,
    "sources": [{"resume_id": "pdf_CV1_2col", "page": 1}]
  }
  ```
  **Lưu ý nhỏ:** Với câu `unanswerable`, đặt `"answerable": false` và `"sources": []`. Đề xuất phân bổ thực tế cho 20–24 câu hỏi:
  - 6–8 `single_candidate`
  - 4–5 `multi_candidate`
  - 4 `comparison`
  - 3–4 `jd_fit` (dựa trên `data/job_description.md`)
  - 3–4 `unanswerable` (đủ ngưỡng ≥ 3 của đề bài)
  Chọn **12 CV** cho `ie_gold.json` (vượt nhẹ ngưỡng ≥ 10 để an toàn: ví dụ 4 `pdf`, 4 `pdf_scanned`, 4 `img`, mỗi loại có cả 1-col và 2-col).

### 4. Nội dung `data/job_description.md` (Senior Backend Developer)
Viết ngắn gọn (~1 trang), tiếng Anh rõ ràng, gồm các mục:
- **Role / Title & Summary**: Senior Backend Developer (5+ years experience, distributed systems / APIs).
- **Responsibilities**: thiết kế REST/gRPC API, tối ưu database, CI/CD, observability, code review & mentoring.
- **Must-Have Requirements**: ít nhất 1 ngôn ngữ BE chính (Python/Java/Go/Node.js), SQL (PostgreSQL/MySQL), thiết kế hệ thống microservices/API, Docker, Git, kinh nghiệm production.
- **Nice-to-Have**: Kubernetes, Redis/Kafka/RabbitMQ, Cloud (AWS/GCP/Azure), CI/CD, testing/monitoring.
- **Education**: Bachelor's degree in Computer Science or equivalent experience.

Phạm vi công nghệ đủ rộng để đối chiếu thực tế với đa số CV developer trong corpus mà vẫn tạo được sự phân hóa khi xếp hạng ứng viên phù hợp nhất.

### 5. Quy trình gán nhãn bằng prompt AI web + validation script
1. `labels/PROMPTS.md` cung cấp:
   - **Prompt 1 (IE Gold)**: người dùng đính kèm từng nhóm 2–4 CV lên AI web cùng `resume.schema.json` và danh sách `resume_id` tương ứng → nhận JSON chuẩn để ghép vào `labels/ie_gold.json`.
   - **Prompt 2 (QA Gold)**: người dùng đính kèm `data/job_description.md` + các CV đã chọn (tốt nhất cùng tập CV hoặc toàn bộ 20 CV theo lô) → nhận JSONL đủ 5 nhóm câu hỏi + nguồn `resume_id`/`page`.
   - **Checklist rà soát thủ công**: đối chiếu lại `email`/`phone`, số trang (`page`), `skills` chính xác, và xác nhận các câu `unanswerable` thực sự không xuất hiện ở bất kỳ CV nào.
2. `scripts/validate_labels.py`:
   - Chỉ dùng stdlib Python + `jsonschema`.
   - Quét `data/resumes/` để xây tập `resume_id` hợp lệ theo quy ước `<subfolder>_<stem>`.
   - Kiểm tra `resume.schema.json` có phải JSON Schema hợp lệ không.
   - Kiểm tra `labels/ie_gold.json` (nếu đã tồn tại, hoặc fail cứng với cờ `--require-labels`): ≥ 10 CV, phủ đủ 3 thư mục, mọi key nằm trong tập `resume_id` hợp lệ, 100% pass `resume.schema.json`.
   - Kiểm tra `labels/qa_gold.jsonl`: ≥ 20 dòng JSON hợp lệ, ID không trùng, đủ các `type` yêu cầu, ≥ 3 câu `answerable: false`, mọi `sources[].resume_id` tồn tại, `page` là số nguyên ≥ 1.

## Risks / Trade-offs

- **[Risk] AI web có thể bịa hoặc bỏ sót chi tiết nhỏ trên CV scan/ảnh mờ** → **Mitigation:** Chia lô nhỏ (2–4 CV mỗi prompt), yêu cầu trích nguyên văn (không suy diễn), và bắt buộc người dùng rà soát thủ công theo checklist trong `labels/PROMPTS.md` trước khi chốt nhãn.
- **[Risk] Câu `unanswerable` vô tình có câu trả lời ở 1 CV chưa được đọc kỹ** → **Mitigation:** Chọn câu hỏi về thông tin hầu như không có trong CV (ví dụ: mức lương kỳ vọng, số hộ chiếu, chứng chỉ hiếm/giả định, ngôn ngữ lập trình lạ) và kiểm chứng nhanh bằng tìm kiếm toàn văn sau khi Sprint 2 hoàn tất parse text.
- **[Risk] `jsonschema` chưa được cài trong môi trường hiện tại** → **Mitigation:** Ghi rõ lệnh cài hoặc fallback hướng dẫn trong `tasks.md` (`pip install jsonschema`), không tự động sửa `requirements.txt` nếu Sprint 2 mới tạo file đó.
- **[Risk] Khác biệt giữa `resume_id` khi chạy `run.py` trên private test set phẳng so với `data/resumes/` có thư mục con** → **Mitigation:** Quy ước rõ `if relative_dir == ".": stem else: f"{rel_dir}_{stem}"` để dùng chung một hàm duy nhất ở Sprint 2–4.
