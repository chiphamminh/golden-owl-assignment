# resume-extraction Specification (Delta)

## ADDED Requirements

### Requirement: Reusable SHA-256 extraction cache for downstream indexing
Khi trích xuất thành công một CV, ngoài tệp kết quả tại thư mục `--output`, hệ thống SHALL lưu bản sao cache trích xuất nội bộ gắn kèm mã băm nội dung tệp gốc để bước lập chỉ mục về sau tự động liên kết đúng hồ sơ JSON đã trích xuất mà không dùng nhầm cache cũ khi tệp CV thay đổi.

#### Scenario: Reuse extracted record during indexing regardless of custom extract output path
- **WHEN** người dùng chạy `python run.py extract --input <dir> --output <custom_out>` rồi chạy tiếp `python run.py index --input <dir>` trên cùng tập CV chưa bị sửa đổi
- **THEN** bước lập chỉ mục tự động tìm thấy và tái sử dụng bản ghi JSON đã trích xuất khớp mã băm của từng tệp CV mà không yêu cầu truyền thêm cờ đường dẫn phụ

#### Scenario: Ignore stale extraction cache when source resume content changes
- **WHEN** một tệp CV mới có cùng `resume_id` nhưng khác nội dung byte so với bản đã lưu trong cache trích xuất
- **THEN** hệ thống bỏ qua bản cache trích xuất cũ không khớp mã băm để tránh gán nhầm thông tin của ứng viên cũ
