# rag-evaluation Specification

## Purpose

Đo chất lượng truy xuất (Recall@K, MRR) và hỏi đáp có trích dẫn (answer correctness, citation accuracy, refusal rate) bằng metric deterministic từ `labels/qa_gold.jsonl`.

## Requirements

### Requirement: Retrieval Recall@K và MRR
Hệ thống SHALL tính Recall@K và MRR theo cặp `(resume_id, page)` cho các câu `answerable: true`, dựa trên danh sách chunk đã xếp hạng của bộ truy xuất hiện có, với K ∈ {1, 3, 5, 10}.

#### Scenario: Recall@K nhiều nguồn
- **WHEN** gold có 2 cặp nguồn và top-K chứa 1 trong 2 cặp
- **THEN** Recall@K của câu đó là 0.5 và Recall@K tổng là trung bình các câu

#### Scenario: MRR
- **WHEN** cặp gold đầu tiên xuất hiện ở hạng 3 (sau khi gộp chunk trùng cặp)
- **THEN** reciprocal rank của câu là 1/3; không có cặp gold nào trong danh sách thì là 0

#### Scenario: Câu unanswerable
- **WHEN** câu có `answerable: false`
- **THEN** câu bị loại khỏi Recall@K và MRR

### Requirement: Answer correctness
Hệ thống SHALL chấm đúng/sai cho câu answerable bằng token-F1 giữa `answer` và `expected_answer` (sau chuẩn hoá) so với một ngưỡng cố định, và báo cả token-F1 trung bình.

#### Scenario: Câu trả lời đạt ngưỡng
- **WHEN** token-F1 của câu trả lời không thấp hơn ngưỡng
- **THEN** câu được tính là đúng; kết quả có `correctness` (tỉ lệ đúng) và `mean_token_f1`

#### Scenario: Thiếu câu trả lời
- **WHEN** một id trong gold không có dòng tương ứng trong `answers.jsonl`
- **THEN** câu đó được tính sai (0 điểm) và không làm eval dừng

### Requirement: Citation accuracy
Hệ thống SHALL tính citation accuracy là tỉ lệ citation hợp lệ trên tổng citation của các câu answerable; citation hợp lệ khi `(resume_id, page)` nằm trong nguồn gold và `quote` xuất hiện trong text trang đó sau chuẩn hoá.

#### Scenario: Citation đúng trang nhưng quote bịa
- **WHEN** citation có `(resume_id, page)` đúng nhưng `quote` không có trong text trang
- **THEN** citation bị tính không hợp lệ

#### Scenario: Không có citation
- **WHEN** câu answerable không có citation nào
- **THEN** câu đó đóng góp 0 citation hợp lệ và được báo trong `questions_without_citation`

### Requirement: Refusal rate
Hệ thống SHALL tính refusal rate là tỉ lệ câu gold `answerable: false` mà hệ thống trả `answerable: false`, đồng thời báo tỉ lệ từ chối nhầm trên câu answerable.

#### Scenario: Từ chối đúng
- **WHEN** gold `answerable: false` và dòng answer có `answerable: false`
- **THEN** câu được tính là từ chối đúng

#### Scenario: Từ chối nhầm
- **WHEN** gold `answerable: true` nhưng answer có `answerable: false`
- **THEN** câu được tính vào `false_refusal_rate`
