# Spec Delta

## ADDED Requirements

### Requirement: Optional entry-level chunking for experience and projects
Hệ thống SHALL hỗ trợ tùy chọn chiến lược chia đoạn qua `CHUNK_STRATEGY` với mặc định là `section` (giữ nguyên hành vi baseline); khi đặt `CHUNK_STRATEGY=entry`, hệ thống SHALL tách các mục con thuộc `experience` và `projects` thành từng đoạn riêng biệt mà vẫn bảo toàn `resume_id`, `page` (`1-based`), nhãn `section` và văn bản gốc để đối chiếu trích dẫn.

#### Scenario: Default strategy preserves section-level chunks
- **WHEN** cấu hình không đặt `CHUNK_STRATEGY` hoặc đặt `CHUNK_STRATEGY=section`
- **THEN** hệ thống tạo danh sách đoạn văn bản giống hệt chiến lược chia theo mục của baseline Task 1

#### Scenario: Entry strategy separates distinct jobs and projects on the same page
- **WHEN** `CHUNK_STRATEGY=entry` được bật trên một trang chứa nhiều công việc trong `Experience` hoặc nhiều dự án trong `Projects`
- **THEN** mỗi công việc hoặc dự án được tách thành một đoạn riêng cùng `resume_id`, `page` và `section` tương ứng mà không làm mất văn bản gốc hoặc gộp xuyên trang

#### Scenario: Entry strategy falls back cleanly when no entry boundary is detected
- **WHEN** `CHUNK_STRATEGY=entry` chạy trên một mục `experience` hoặc `projects` không có ranh giới ngày tháng hay tiêu đề rõ ràng
- **THEN** hệ thống vẫn giữ nguyên nội dung thành đoạn hợp lệ mà không loại bỏ dữ liệu hoặc báo lỗi
