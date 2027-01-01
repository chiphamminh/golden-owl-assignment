# document-parsing Specification

## Purpose

Cung cấp khả năng đọc và trích xuất văn bản thô 100% local theo từng trang từ tài liệu CV đa định dạng (`text PDF`, `scanned PDF`, ảnh `JPG/PNG`), bảo toàn thứ tự đọc đa cột và lưu cache trang chuẩn hóa để dùng chung cho trích xuất thông tin và lập chỉ mục RAG.

## Requirements

### Requirement: Multi-format local document ingestion
Hệ thống SHALL đọc và trích xuất văn bản hoàn toàn local (không gọi dịch vụ đám mây trả phí) cho tất cả các tệp CV có phần mở rộng `.pdf`, `.png`, `.jpg` và `.jpeg` (không phân biệt chữ hoa/thường) khi quét đệ quy thư mục đầu vào.

#### Scenario: Discover and parse supported resume formats
- **WHEN** thư mục đầu vào chứa các tệp `.pdf` (cả bản text và bản scan) cùng ảnh `.png`, `.jpg` nằm ở thư mục gốc hoặc các thư mục con
- **THEN** hệ thống phát hiện toàn bộ các tệp hợp lệ và trích xuất văn bản theo từng trang hoàn toàn bằng công cụ local

#### Scenario: Ignore unsupported auxiliary files in input directory
- **WHEN** thư mục đầu vào có lẫn các tệp không phải định dạng CV hỗ trợ (ví dụ `.DS_Store`, `.md`, `.txt`, `.json`)
- **THEN** hệ thống bỏ qua các tệp phụ đó mà không báo lỗi dừng chương trình

### Requirement: Reading-order preservation across single-column and multi-column PDFs
Đối với trang PDF có lớp văn bản gốc, hệ thống SHALL nhận diện bố cục một cột hoặc hai cột trên từng trang và sắp xếp các khối chữ theo thứ tự đọc tự nhiên (phần tiêu đề trải ngang trước, sau đó đọc hết cột trái rồi mới sang cột phải) thay vì ghép lẫn dòng ngang giữa hai cột.

#### Scenario: Parse two-column text PDF without interleaving columns
- **WHEN** hệ thống đọc một trang PDF văn bản có bố cục 2 cột (ví dụ cột trái là `Skills` / `Education`, cột phải là `Experience`)
- **THEN** văn bản đầu ra của trang giữ liền mạch nội dung cột trái rồi đến nội dung cột phải mà không trộn xen kẽ từng dòng ngang của hai mục

#### Scenario: Parse single-column text PDF top-to-bottom
- **WHEN** hệ thống đọc một trang PDF văn bản bố cục 1 cột tiêu chuẩn
- **THEN** văn bản đầu ra được ghép theo đúng trình tự từ trên xuống dưới, từ trái sang phải trên từng dòng

### Requirement: Automatic local OCR fallback for scanned PDFs and images
Hệ thống SHALL tự động kích hoạt OCR local cho mọi tệp ảnh (`.png`, `.jpg`, `.jpeg`) và cho bất kỳ trang PDF nào không có lớp văn bản hoặc có lượng ký tự thực thấp hơn ngưỡng tối thiểu cấu hình được, đồng thời xử lý an toàn ảnh có nền trong suốt trước khi nhận dạng.

#### Scenario: Fallback to OCR on scanned PDF pages
- **WHEN** một trang trong tệp `.pdf` chỉ chứa ảnh scan và có số ký tự text layer thấp hơn ngưỡng cấu hình
- **THEN** hệ thống tự động chuyển trang đó sang ảnh độ phân giải cao, nhận dạng chữ bằng OCR local và đánh dấu `source_type` là `"pdf_ocr"`

#### Scenario: Perform OCR on PNG resume with transparent background
- **WHEN** hệ thống đọc một tệp CV định dạng `.png` có kênh alpha trong suốt và chữ màu tối
- **THEN** hệ thống chuẩn hóa nền trắng trước khi OCR, thu được văn bản khác rỗng và đánh dấu `source_type` là `"image_ocr"` với `page` bằng `1`

### Requirement: Page-level output and reusable intermediate cache
Hệ thống SHALL xuất dữ liệu từng trang với số trang đánh từ 1 (`1-based`) gồm đủ bốn trường `resume_id`, `page`, `raw_text`, `source_type` (`"pdf_text"`, `"pdf_ocr"`, hoặc `"image_ocr"`), và lưu cache trung gian gắn mã băm nội dung tệp gốc để tái sử dụng ở các bước sau mà không dùng nhầm cache cũ khi tệp thay đổi.

#### Scenario: Persist 1-based page metadata and reuse valid cache
- **WHEN** một tệp PDF gồm 2 trang được xử lý xong và được yêu cầu đọc lại khi nội dung tệp gốc không đổi
- **THEN** cache trả về đúng 2 bản ghi trang có `page` lần lượt là `1` và `2` kèm `resume_id`, `raw_text`, `source_type` mà không phải chạy lại OCR

#### Scenario: Invalidate page cache when input file content changes
- **WHEN** một tệp đầu vào mới có cùng `resume_id` nhưng khác nội dung byte (khác mã băm) so với bản đã lưu trong cache
- **THEN** hệ thống tự động bỏ qua cache cũ, trích xuất lại từ tệp mới và cập nhật lại file cache tương ứng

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
