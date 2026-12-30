# section-indexing Specification

## Purpose

Chia nhỏ văn bản CV theo từng mục nội dung trên từng trang, nhúng vector cục bộ và lưu trữ chỉ mục tìm kiếm kèm siêu dữ liệu ứng viên để phục vụ truy xuất ngữ cảnh và đối chiếu trích dẫn chính xác.

## ADDED Requirements

### Requirement: Page-preserving section-based chunking
Hệ thống SHALL tách văn bản từng trang CV (`1-based`) thành các đoạn theo mục nội dung chuẩn (như thông tin chung, kinh nghiệm, học vấn, kỹ năng, dự án, chứng chỉ) mà không ghép gộp văn bản xuyên qua ranh giới hai trang khác nhau, đồng thời MUST giữ nguyên `resume_id`, `page`, `section` và văn bản gốc của đoạn.

#### Scenario: Split single page into multiple section chunks
- **WHEN** một trang CV chứa các tiêu đề mục phân biệt như `Summary`, `Work Experience`, `Skills` và `Certifications`
- **THEN** hệ thống sinh các đoạn riêng biệt gắn nhãn `section` tương ứng, giữ cùng `resume_id` và `page` của trang đó cùng nội dung gốc không bị biến dạng

#### Scenario: Preserve page boundaries across multi-page resume
- **WHEN** một CV dài 2 trang có mục `Experience` nằm ở trang 1 và mục `Certifications` nằm ở trang 2
- **THEN** các đoạn sinh từ trang 1 luôn mang `page = 1` và các đoạn sinh từ trang 2 luôn mang `page = 2`, không có đoạn nào gộp chung văn bản của cả hai trang

#### Scenario: Fallback chunking when page lacks explicit section headers
- **WHEN** văn bản OCR của một trang không nhận diện được tiêu đề mục rõ ràng nhưng vẫn có nội dung thực
- **THEN** hệ thống vẫn tạo ít nhất một đoạn hợp lệ với nhãn mục mặc định, giữ nguyên `resume_id`, `page` và toàn bộ văn bản để không làm mất dữ liệu tìm kiếm

### Requirement: Candidate metadata integration during indexing
Khi lập chỉ mục, hệ thống SHALL kết hợp siêu dữ liệu ứng viên có cấu trúc (họ tên, kỹ năng, học vấn, kinh nghiệm, dự án, chứng chỉ) từ dữ liệu trích xuất hợp lệ khớp với tài liệu đó nếu sẵn có; nếu chưa có tệp trích xuất trước đó, hệ thống MUST tự suy luận tên ứng viên dự phòng từ trang đầu tiên và hoàn tất lập chỉ mục bình thường.

#### Scenario: Enrich index metadata from available extracted resume record
- **WHEN** tài liệu CV đã có bản ghi JSON trích xuất hợp lệ khớp với tệp đó
- **THEN** kho siêu dữ liệu của chỉ mục lưu đầy đủ ánh xạ `resume_id` với tên ứng viên và các trường kỹ năng, học vấn, kinh nghiệm, dự án, chứng chỉ đã chuẩn hóa

#### Scenario: Index raw resumes cleanly when prior extraction output is absent
- **WHEN** người dùng chạy lập chỉ mục trực tiếp trên thư mục CV gốc mà chưa chạy lệnh trích xuất trước đó
- **THEN** hệ thống vẫn hoàn tất lập chỉ mục không báo lỗi và tạo hồ sơ ứng viên dự phòng từ văn bản đầu trang 1

### Requirement: Local dense vector index persistence
Hệ thống SHALL nhúng toàn bộ các đoạn văn bản hoàn toàn bằng mô hình chạy local (không gọi API đám mây trả phí) và lưu bền vững chỉ mục vector cùng kho siêu dữ liệu (gồm các đoạn văn bản, văn bản gốc từng trang và hồ sơ ứng viên) xuống ổ đĩa để bước hỏi đáp tải lại trực tiếp.

#### Scenario: Persist searchable vector index and page store locally
- **WHEN** quá trình lập chỉ mục hoàn tất trên một tập CV hợp lệ
- **THEN** thư mục chỉ mục trên đĩa chứa đầy đủ dữ liệu vector và tệp siêu dữ liệu cho phép truy vấn tương đồng ngữ nghĩa cũng như tra cứu nguyên văn từng trang theo `(resume_id, page)`

### Requirement: Mandatory index CLI contract
Hệ thống SHALL cung cấp giao diện dòng lệnh chính xác `python run.py index --input <dir>` để lập chỉ mục từ thư mục chứa CV gốc, tệp JSON đã trích xuất hoặc cả hai, tái sử dụng cache trang hợp lệ khi mã băm tệp gốc không đổi, và trả về mã thoát khác `0` nếu thư mục đầu vào không tồn tại hoặc không có dữ liệu hợp lệ.

#### Scenario: Run index CLI on multi-format resume directory
- **WHEN** người dùng chạy `python run.py index --input data/resumes` trên tập CV gồm PDF văn bản, PDF scan và ảnh JPG/PNG
- **THEN** lệnh kết thúc với mã thoát `0`, ghi đè chỉ mục mới khớp đúng tập tài liệu trong `--input` và tái sử dụng cache trang đã có nếu nội dung tệp không đổi

#### Scenario: Run index CLI on directory containing extracted JSON files
- **WHEN** người dùng truyền `--input` là thư mục chỉ chứa các tệp `<resume_id>.json` hợp lệ theo `resume.schema.json`
- **THEN** hệ thống tổng hợp các mục nội dung từ dữ liệu JSON thành các đoạn có gắn `resume_id` và `page = 1`, lập chỉ mục thành công và kết thúc với mã thoát `0`

#### Scenario: Fail with non-zero exit code on invalid or empty input directory
- **WHEN** người dùng truyền đường dẫn `--input` không tồn tại hoặc thư mục không chứa bất kỳ CV hay JSON hợp lệ nào
- **THEN** lệnh kết thúc ngay với mã thoát khác `0` và in thông báo lỗi rõ ràng ra luồng lỗi chuẩn
