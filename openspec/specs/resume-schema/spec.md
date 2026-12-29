# Resume Schema Specification

## Purpose

Định nghĩa hợp đồng JSON Schema chuẩn và quy ước định danh cho dữ liệu trích xuất từ CV, đảm bảo tính nhất quán giữa khâu gán nhãn chuẩn, bước trích xuất tự động và bước đánh giá ở các sprint sau.

## Requirements

### Requirement: Mandatory top-level resume fields
Schema `resume.schema.json` SHALL tuân thủ JSON Schema Draft 2020-12 (hoặc Draft-07) và MUST khai báo đủ 8 key top-level bắt buộc: `name`, `email`, `phone`, `education`, `experience`, `skills`, `projects`, `certifications`. Ba trường đầu MUST chấp nhận `string` hoặc `null`, và năm trường cuối MUST có kiểu `array`.

#### Scenario: Validate extracted resume with all fields present
- **WHEN** một đối tượng JSON chứa đủ 8 key top-level hợp lệ (3 trường scalar là `string`, 5 trường còn lại là `array`)
- **THEN** bộ kiểm tra JSON Schema xác nhận tài liệu hợp lệ không có lỗi

#### Scenario: Reject resume missing required top-level key
- **WHEN** một đối tượng JSON thiếu bất kỳ key nào trong 8 key bắt buộc (ví dụ thiếu `certifications`)
- **THEN** bộ kiểm tra JSON Schema từ chối tài liệu và chỉ rõ key bị thiếu

### Requirement: Missing value representation
Schema `resume.schema.json` SHALL quy định giá trị thiếu cho các trường không bắt buộc hoặc không tìm thấy trong CV là `null` đối với trường scalar (`name`, `email`, `phone` và các trường chuỗi con) và mảng rỗng `[]` đối với các trường danh sách (`education`, `experience`, `skills`, `projects`, `certifications`).

#### Scenario: Validate resume with missing contact and empty sections
- **WHEN** một CV không có số điện thoại, không có dự án và không có chứng chỉ được biểu diễn với `"phone": null`, `"projects": []`, `"certifications": []`
- **THEN** bộ kiểm tra JSON Schema xác nhận tài liệu hợp lệ

#### Scenario: Reject null for list fields
- **WHEN** một đối tượng JSON gán `"skills": null` hoặc `"experience": null` thay vì `[]`
- **THEN** bộ kiểm tra JSON Schema từ chối tài liệu do sai kiểu dữ liệu `array`

### Requirement: Structured item definitions for list fields
Schema `resume.schema.json` SHALL định nghĩa cấu trúc gọn nhẹ, thống nhất cho các phần tử trong `education`, `experience`, `projects`, `certifications` (dạng object với các trường nullable phù hợp) và `skills` (mảng chuỗi `string`), đồng thời không từ chối quá chặt khi CV thực tế có biến thể trường ngày tháng hoặc mô tả ngắn.

#### Scenario: Validate structured experience and skills entries
- **WHEN** một bản ghi `experience` chứa `title`, `company`, `start_date`, `end_date`, `location`, `highlights` và `skills` là mảng các chuỗi
- **THEN** bộ kiểm tra JSON Schema xác nhận tài liệu hợp lệ

#### Scenario: Reject non-string entries in skills list
- **WHEN** mảng `skills` chứa phần tử không phải chuỗi (ví dụ số hoặc object)
- **THEN** bộ kiểm tra JSON Schema từ chối tài liệu

### Requirement: Unique resume identifier convention
Mọi tham chiếu giữa dữ liệu CV, file nhãn chuẩn và kết quả trích xuất SHALL sử dụng định danh `resume_id` duy nhất theo quy ước `<parent_folder>_<stem>` (ví dụ `pdf_CV1_2col`, `scan_CV1_1col`, `img_CV1_2col`) khi có nhiều thư mục con, để ngăn va chạm giữa các file trùng tên gốc ở định dạng khác nhau.

#### Scenario: Distinguish files sharing the same filename stem
- **WHEN** tồn tại đồng thời `data/resumes/pdf/CV1_2col.pdf` và `data/resumes/img/CV1_2col.png`
- **THEN** hai tài liệu nhận hai `resume_id` phân biệt là `pdf_CV1_2col` và `img_CV1_2col`
