# Spec Delta

## ADDED Requirements

### Requirement: Selectable local OCR backend for fallback pages
Hệ thống SHALL cho phép chọn công cụ OCR local qua cấu hình giữa chế độ mặc định (`tesseract`) và chế độ mô hình thị giác cục bộ (`vision`), áp dụng thống nhất cho mọi trang đi qua nhánh OCR (`image_ocr` và `pdf_ocr`) mà không thay đổi đường đọc lớp văn bản gốc (`pdf_text`) hoặc mặc định baseline.

#### Scenario: Default OCR backend remains Tesseract
- **WHEN** cấu hình không đặt `OCR_BACKEND` hoặc đặt `OCR_BACKEND=tesseract`
- **THEN** hệ thống xử lý các trang ảnh và PDF scan bằng Tesseract giống hệt baseline Task 1

#### Scenario: Vision OCR runs only on OCR-fallback pages
- **WHEN** `OCR_BACKEND=vision` được bật khi đọc tập CV gồm PDF văn bản, PDF scan (kể cả trang PDF thiếu lớp text) và ảnh
- **THEN** hệ thống chỉ gọi mô hình thị giác cục bộ trên các trang `image_ocr` và `pdf_ocr`, giữ nguyên văn bản trích xuất từ lớp text gốc của các trang `pdf_text`, và báo lỗi rõ ràng nếu mô hình thị giác chưa sẵn có trên máy local

### Requirement: Backend-aware OCR page cache isolation
Khi lưu hoặc tái sử dụng cache trang có nguồn OCR (`image_ocr`, `pdf_ocr`), hệ thống SHALL ghi nhận `ocr_backend` và `ocr_model` trong metadata cache và chỉ tái sử dụng cache khi cả mã băm nội dung tệp gốc lẫn cấu hình OCR trùng khớp.

#### Scenario: Cache miss when switching OCR backend or vision model
- **WHEN** một tệp ảnh đã có cache trang sinh bởi `tesseract` nhưng người dùng chạy lại với `OCR_BACKEND=vision` trên cùng thư mục cache
- **THEN** hệ thống không tái sử dụng bản cache của Tesseract mà chạy lại OCR bằng mô hình thị giác và cập nhật cache kèm thông tin backend mới

#### Scenario: Legacy cache remains valid for default Tesseract mode
- **WHEN** cache trang cũ từ Task 1 chưa có trường `ocr_backend` và cấu hình hiện tại là `OCR_BACKEND=tesseract`
- **THEN** hệ thống vẫn tái sử dụng cache cũ hợp lệ khi mã băm nội dung tệp gốc khớp mà không buộc OCR lại toàn bộ
