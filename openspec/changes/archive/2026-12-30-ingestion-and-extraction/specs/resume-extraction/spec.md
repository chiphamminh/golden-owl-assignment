# Resume Extraction Specification

## Purpose

Trích xuất thông tin ứng viên có cấu trúc từ văn bản CV bằng mô hình ngôn ngữ lớn chạy local cấu hình qua biến môi trường, xác thực nghiêm ngặt đầu ra theo `resume.schema.json` và cung cấp giao diện dòng lệnh bắt buộc cho bước `extract`.

## ADDED Requirements

### Requirement: Environment-configured local LLM extraction
Hệ thống SHALL trích xuất thông tin ứng viên từ văn bản các trang CV thông qua dịch vụ LLM chạy local với địa chỉ kết nối, tên mô hình và thời gian chờ được cấu hình qua tệp `.env` (kèm bản mẫu `.env.example`), không yêu cầu khóa API trả phí.

#### Scenario: Extract structured resume fields using local model configuration
- **WHEN** người dùng cấu hình mô hình LLM local trong `.env` (hoặc dùng giá trị mặc định từ `.env.example`) và chạy trích xuất trên văn bản CV tiếng Anh
- **THEN** hệ thống gọi dịch vụ LLM local ở chế độ xuất JSON xác định (`temperature = 0`) và thu về đủ 8 trường thông tin theo cấu trúc yêu cầu

#### Scenario: Fail fast with actionable message when local LLM service is unreachable
- **WHEN** dịch vụ LLM local chưa khởi chạy hoặc tên mô hình cấu hình không tồn tại trên máy
- **THEN** tiến trình trả về mã thoát khác `0` và in thông báo lỗi nêu rõ địa chỉ dịch vụ/tên mô hình cần kiểm tra

### Requirement: Schema normalization, validation, and retry recovery
Mọi đối tượng JSON trích xuất từ CV MUST được chuẩn hóa giá trị thiếu (`null` cho trường đơn, `[]` cho trường danh sách, loại bỏ khóa ngoài quy định) và xác thực theo `resume.schema.json`; khi đầu ra vi phạm schema hoặc lỗi cú pháp JSON, hệ thống SHALL thử yêu cầu mô hình sửa lỗi có kèm chi tiết vi phạm và đảm bảo tệp xuất cuối cùng luôn hợp lệ `resume.schema.json`.

#### Scenario: Normalize minor model formatting quirks into schema-valid JSON
- **WHEN** mô hình trả về chuỗi rỗng `""` cho `phone`, `null` cho `certifications` hoặc thêm một khóa phụ không nằm trong `resume.schema.json`
- **THEN** bộ chuẩn hóa chuyển `phone` thành `null`, `certifications` thành `[]`, loại bỏ khóa thừa và đối tượng kết quả vượt qua kiểm tra `resume.schema.json`

#### Scenario: Retry when model returns malformed or schema-invalid JSON
- **WHEN** lần gọi mô hình đầu tiên trả về chuỗi JSON bị cắt cụt hoặc sai kiểu dữ liệu không thể tự ép kiểu trực tiếp
- **THEN** hệ thống gửi yêu cầu thử lại kèm thông báo lỗi cụ thể và chỉ ghi tệp kết quả sau khi dữ liệu vượt qua kiểm tra `resume.schema.json`

### Requirement: Mandatory extract CLI contract
Hệ thống SHALL cung cấp giao diện dòng lệnh chính xác `python run.py extract --input <dir> --output <dir>` để quét toàn bộ CV hợp lệ trong `<input>`, tự động tạo thư mục `<output>` nếu chưa tồn tại và xuất đúng một tệp `<output>/<resume_id>.json` hợp lệ theo `resume.schema.json` cho mỗi CV.

#### Scenario: Run batch extraction on multi-format resume directory
- **WHEN** người dùng chạy `python run.py extract --input data/resumes --output outputs/extracted` trên tập 20 CV gồm `pdf/`, `pdf_scanned/` và `img/`
- **THEN** lệnh kết thúc với mã thoát `0` và thư mục `outputs/extracted/` chứa đủ 20 tệp `<resume_id>.json` không trùng tên và hợp lệ 100% với `resume.schema.json`

#### Scenario: Reject non-existent input directory with non-zero exit code
- **WHEN** người dùng truyền đường dẫn `--input` không tồn tại
- **THEN** lệnh kết thúc ngay với mã thoát khác `0` và báo rõ đường dẫn đầu vào không hợp lệ
