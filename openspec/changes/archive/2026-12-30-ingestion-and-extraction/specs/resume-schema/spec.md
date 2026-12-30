# Resume Schema Specification (Delta)

## MODIFIED Requirements

### Requirement: Unique resume identifier convention
Mọi tham chiếu giữa dữ liệu CV, bộ nhãn chuẩn và kết quả trích xuất SHALL dùng định danh `resume_id` duy nhất: dùng trực tiếp `<stem>` khi tệp nằm ngay tại thư mục gốc đầu vào hoặc khi `<stem>` đã mang sẵn tiền tố khớp thư mục cha (`pdf_`, `img_`, hoặc `scan_` trong `pdf_scanned/`), ngược lại ghép `<parent_folder>_<stem>`, và MUST báo lỗi nếu phát hiện hai tệp khác nhau sinh trùng `resume_id`.

#### Scenario: Distinguish files sharing the same filename stem
- **WHEN** tồn tại đồng thời `data/resumes/pdf/CV1_2col.pdf` và `data/resumes/img/CV1_2col.png`
- **THEN** hai tài liệu nhận hai `resume_id` phân biệt là `pdf_CV1_2col` và `img_CV1_2col`

#### Scenario: Avoid double prefixing when filename stem already carries folder prefix
- **WHEN** tệp đầu vào là `data/resumes/pdf/pdf_CV1_2col.pdf`, `data/resumes/pdf_scanned/scan_CV1_1col.pdf` hoặc tệp phẳng `private_test/candidate_01.pdf`
- **THEN** hệ thống sinh `resume_id` tương ứng là `pdf_CV1_2col`, `scan_CV1_1col` và `candidate_01` mà không tạo tiền tố kép
