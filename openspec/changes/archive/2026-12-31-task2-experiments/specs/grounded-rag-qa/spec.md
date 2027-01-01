# Spec Delta

## ADDED Requirements

### Requirement: Optional hybrid Dense and BM25 RRF retrieval
Hệ thống SHALL hỗ trợ chọn chế độ truy xuất qua `RETRIEVAL_MODE` với mặc định `dense` (baseline); khi đặt `RETRIEVAL_MODE=hybrid`, hệ thống SHALL kết hợp xếp hạng tương đồng dense với xếp hạng từ khóa BM25 cục bộ bằng Reciprocal Rank Fusion trên cùng tập đoạn đã lập chỉ mục mà không cần lập lại chỉ mục.

#### Scenario: Default retrieval mode remains dense-only
- **WHEN** cấu hình không đặt `RETRIEVAL_MODE` hoặc đặt `RETRIEVAL_MODE=dense`
- **THEN** thứ tự xếp hạng đoạn văn bản trong cả hỏi đáp lẫn đánh giá giống hệt truy xuất dense-only của baseline Task 1

#### Scenario: Hybrid mode fuses exact keyword matches into retrieval ranking
- **WHEN** `RETRIEVAL_MODE=hybrid` được bật cho câu hỏi chứa thuật ngữ chính xác hoặc mã chứng chỉ hiếm (như `CKAD`, `Go`)
- **THEN** cả quy trình trả lời lẫn đánh giá đều áp dụng trộn hạng Dense + BM25 RRF, đẩy đoạn khớp từ khóa chính xác lên thứ hạng cao hơn và giữ tương thích hoàn toàn với chỉ mục hiện có

### Requirement: Strict multi-candidate term filtering and concise prompt mode
Hệ thống SHALL hỗ trợ công tắc `STRICT_TERM_FILTER` (`0`/`1`, mặc định `0`) và `QA_PROMPT_MODE` (`baseline`/`v2`, mặc định `baseline`) để loại bỏ từ khóa chung chung khi lọc ứng viên theo cấu trúc, so khớp ranh giới từ/bí danh chính xác (như phân biệt `CKA` và `CKAD`, nhận diện `Go`/`Golang`), cấm xuất danh sách Python list và hướng dẫn so sánh thâm niên cho `jd_fit`.

#### Scenario: Exact term boundary avoids substring confusion between certifications
- **WHEN** `STRICT_TERM_FILTER=1` được bật cho câu hỏi về chứng chỉ `CKAD` hoặc kỹ năng `Go`
- **THEN** bộ lọc ứng viên chỉ tính khớp khi đúng ranh giới từ hoặc bí danh hợp lệ đã khai báo, không kéo nhầm ứng viên chỉ khớp từ phổ thông hoặc chuỗi con không liên quan

#### Scenario: Prompt v2 enforces concise evidence-only answers and seniority reasoning
- **WHEN** `QA_PROMPT_MODE=v2` được bật cho câu hỏi `multi_candidate` hoặc `jd_fit`
- **THEN** prompt yêu cầu chỉ nêu ứng viên có bằng chứng trực tiếp trong đoạn nguồn, không dùng định dạng Python list, ưu tiên đối chiếu số năm kinh nghiệm với yêu cầu vị trí và tránh từ chối nhầm khi đã có bằng chứng liên quan

### Requirement: Negative-existence refusal consistency
Khi `QA_PROMPT_MODE=v2` được bật và câu trả lời khẳng định rằng không ứng viên nào hoặc không hồ sơ nào đáp ứng thông tin được hỏi (ví dụ *"None of the candidates hold a PhD..."* hoặc *"No candidate has..."*), hệ thống SHALL chuẩn hóa kết quả về `answerable: false` và `citations: []` để bảo đảm nhất quán với hợp đồng từ chối trung thực.

#### Scenario: Downgrade negative-existence answer mislabeled as answerable
- **WHEN** `QA_PROMPT_MODE=v2` đang bật và mô hình sinh câu trả lời dạng *"None of the candidates hold a PhD degree."* nhưng đặt `answerable: true`
- **THEN** bộ hậu kiểm tự động chuyển kết quả sang `answerable: false` và xóa rỗng `citations: []`

#### Scenario: Preserve valid affirmative answers containing unrelated negation
- **WHEN** `QA_PROMPT_MODE=v2` đang bật và câu trả lời khẳng định hợp lệ chỉ đề cập việc một ứng viên cụ thể không có chứng chỉ phụ nhưng vẫn trả lời câu hỏi chính kèm trích dẫn xác thực
- **THEN** hệ thống vẫn giữ nguyên `answerable: true` và các trích dẫn hợp lệ

#### Scenario: Baseline mode keeps legacy refusal behavior unchanged
- **WHEN** `QA_PROMPT_MODE=baseline` đang bật
- **THEN** bộ hậu kiểm giữ nguyên quy tắc nhận diện cụm từ từ chối của baseline Task 1 để đảm bảo tái lập chính xác số liệu cũ
