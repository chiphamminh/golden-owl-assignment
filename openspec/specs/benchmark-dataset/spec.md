# Benchmark Dataset Specification

## Purpose

Quản lý bộ dữ liệu kiểm thử gồm CV tiếng Anh synthetic, mô tả công việc mục tiêu và các bộ nhãn chuẩn (IE & QA), kèm công cụ xác thực nhằm bảo đảm mọi phép đo đánh giá sau này trung thực, tái lập được và không dùng dữ liệu cá nhân thật.

## Requirements

### Requirement: Diverse synthetic resume corpus
Thư mục `data/resumes/` SHALL lưu trữ ít nhất 20 CV tiếng Anh synthetic (không chứa dữ liệu người thật chưa có sự đồng ý), phủ đủ 3 loại định dạng đầu vào (`text PDF`, `scanned PDF`, `JPG/PNG`) và đa dạng bố cục (1 cột, 2 cột / multi-column).

#### Scenario: Verify corpus count and format coverage
- **WHEN** kiểm kê thư mục `data/resumes/` mà không chỉnh sửa file gốc
- **THEN** tìm thấy 20 file CV gồm 8 file trong `pdf/` (4 file 2-col, 4 file 1-col), 6 file trong `pdf_scanned/` (3 file 1-col, 3 file 2-col) và 6 file trong `img/` (3 file 1-col, 3 file 2-col)

### Requirement: Target job description for JD-fit queries
File `data/job_description.md` SHALL chứa một bản mô tả công việc tiếng Anh hoàn chỉnh cho vị trí Senior Backend Developer, nêu rõ yêu cầu bắt buộc, yêu cầu ưu tiên, số năm kinh nghiệm và tech stack cốt lõi để làm căn cứ khách quan cho các câu hỏi đánh giá mức độ phù hợp (JD-fit).

#### Scenario: Check job description completeness
- **WHEN** mở `data/job_description.md` để trả lời câu hỏi JD-fit
- **THEN** file không rỗng, viết bằng tiếng Anh và có các mục rõ ràng gồm vai trò, trách nhiệm, yêu cầu bắt buộc (must-have) và yêu cầu ưu tiên (nice-to-have)

### Requirement: Gold labels for information extraction
File `labels/ie_gold.json` SHALL cung cấp nhãn chuẩn cho ít nhất 10 CV phân biệt thuộc `data/resumes/`, phủ đủ cả 3 loại đầu vào (`pdf`, `pdf_scanned`, `img`) và cả bố cục 1 cột lẫn 2 cột. Mỗi bản ghi MUST gắn với một `resume_id` tồn tại và MUST hợp lệ theo `resume.schema.json`.

#### Scenario: Validate IE gold coverage and schema compliance
- **WHEN** chạy script kiểm tra nhãn trên `labels/ie_gold.json`
- **THEN** file chứa ít nhất 10 mục với `resume_id` hợp lệ, phủ đủ 3 thư mục định dạng và 100% mục vượt qua kiểm tra `resume.schema.json`

#### Scenario: Reject IE gold with invalid resume_id or schema violation
- **WHEN** một bản ghi trong `labels/ie_gold.json` tham chiếu `resume_id` không tồn tại hoặc vi phạm `resume.schema.json`
- **THEN** script kiểm tra trả về mã thoát khác 0 và báo rõ `resume_id` cùng lỗi tương ứng

### Requirement: Gold labels for question answering
File `labels/qa_gold.jsonl` SHALL chứa ít nhất 20 câu hỏi kiểm thử dạng JSONL, bao phủ đủ 4 nhóm (`single_candidate`, `multi_candidate`, `comparison`, `jd_fit`) cộng với ít nhất 3 câu không thể trả lời (`answerable: false`). Mỗi dòng MUST có `id`, `type`, `question`, `expected_answer`, `answerable`, và `sources` (`resume_id`, `page`).

#### Scenario: Validate QA gold distribution and integrity
- **WHEN** chạy script kiểm tra nhãn trên `labels/qa_gold.jsonl`
- **THEN** file có ít nhất 20 dòng JSON hợp lệ, đủ 4 nhóm câu hỏi, tối thiểu 3 dòng `answerable: false` và mọi `resume_id` trong `sources` đều tồn tại trong `data/resumes/`

#### Scenario: Handle unanswerable QA entries
- **WHEN** một dòng trong `labels/qa_gold.jsonl` có `answerable: false`
- **THEN** danh sách `sources` được phép để rỗng `[]` và câu hỏi phản ánh thông tin thực sự vắng mặt trong corpus

### Requirement: Web-AI labeling prompt templates and manual verification
Dự án SHALL cung cấp file `labels/PROMPTS.md` chứa các prompt mẫu có thể dán trực tiếp lên công cụ AI web để hỗ trợ tạo `labels/ie_gold.json` và `labels/qa_gold.jsonl` đúng định dạng, kèm checklist rà soát thủ công để người làm tự đối chiếu lại với CV gốc.

#### Scenario: Prepare prompts matching schema and ID convention
- **WHEN** người dùng mở `labels/PROMPTS.md` để gán nhãn bằng AI web
- **THEN** file có đủ 2 prompt (cho IE gold và QA gold), nhúng đúng danh sách `resume_id` quy ước, cấu trúc `resume.schema.json`, format JSONL và hướng dẫn tự kiểm tra quote/số trang/giá trị thiếu
