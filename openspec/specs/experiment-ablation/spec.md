# experiment-ablation Specification

## Purpose

Điều phối các thí nghiệm ablation đơn biến cô lập hoàn toàn khỏi baseline Task 1, ghi nhận metric, độ trễ và chi phí cục bộ (`$0`), đồng thời tự động sinh bảng so sánh Before/After và tập ví dụ lỗi thực tế phục vụ báo cáo Task 2.

## Requirements

### Requirement: Isolated experiment artifact layout
Hệ thống SHALL lưu toàn bộ cache trang, cache trích xuất, chỉ mục, tệp đầu ra, số đo thời gian và JSON metric của từng thí nghiệm vào không gian tên riêng theo `exp_id` dưới `data/experiments/`, `outputs/experiments/` và `results/experiments/`, không ghi đè `results/baseline_metrics.json`, `data/cache/`, `data/index/` hay `outputs/`.

#### Scenario: Run experiment without overwriting baseline snapshot
- **WHEN** người dùng chạy một thí nghiệm với mã định danh `exp_id` (ví dụ `exp2_hybrid_bm25`)
- **THEN** kết quả được ghi vào `results/experiments/exp2_hybrid_bm25.json` cùng các artifact riêng dưới `outputs/experiments/exp2_hybrid_bm25/`, trong khi `results/baseline_metrics.json` giữ nguyên byte-for-byte

#### Scenario: Reuse frozen baseline artifacts for single-variable ablation
- **WHEN** một thí nghiệm chỉ thay đổi truy xuất hoặc prompt QA mà không thay đổi OCR hay chia đoạn
- **THEN** thí nghiệm được phép đọc chỉ mục và JSON trích xuất sẵn có nhưng vẫn ghi `answers.jsonl` và JSON metric vào thư mục riêng của `exp_id`

### Requirement: Experiment latency, cost, and configuration recording
Mỗi kết quả thí nghiệm SHALL ghi kèm cấu hình biến thể (`experiment_config`), thời gian xử lý theo từng giai đoạn (`parse_s`, `extract_s`, `index_s`, `retrieval_ms_per_query`, `qa_s_per_query`) và chi phí cục bộ `cost_usd: 0.0`, đồng thời giữ nguyên cấu trúc các khối `ie`, `retrieval`, `qa` từ lệnh đánh giá chuẩn.

#### Scenario: Persist timings and zero local cost alongside evaluation metrics
- **WHEN** một thí nghiệm hoàn tất các bước chạy và đánh giá
- **THEN** tệp `results/experiments/<exp_id>.json` chứa đầy đủ khối `ie`, `retrieval`, `qa`, `experiment_config`, `timings` và `cost_usd` bằng `0.0`

#### Scenario: Single-variable experiment metadata traceability
- **WHEN** một thí nghiệm chạy ở chế độ cô lập một biến (ví dụ chỉ bật hybrid search)
- **THEN** `experiment_config` ghi rõ giá trị của từng cờ OCR, retrieval, prompt, filter, chunking và tên mô hình LLM để tái lập lại kết quả

### Requirement: Automated Before/After comparison summary
Hệ thống SHALL cung cấp tiện ích tổng hợp đọc `results/baseline_metrics.json` cùng các tệp `results/experiments/*.json` để xuất tự động bảng Before/After gồm các metric IE, Retrieval, QA, độ lệch so với baseline, latency và chi phí ở cả định dạng JSON và Markdown.

#### Scenario: Generate comparison table across baseline and completed experiments
- **WHEN** người dùng chạy tiện ích tổng hợp khi đã có `results/baseline_metrics.json` và ít nhất một tệp trong `results/experiments/`
- **THEN** hệ thống xuất `results/experiments/comparison_summary.json` và `results/experiments/comparison_summary.md` với giá trị khớp tuyệt đối số liệu trong từng tệp JSON nguồn

#### Scenario: Missing baseline snapshot fails fast
- **WHEN** tệp `results/baseline_metrics.json` không tồn tại khi chạy tiện ích tổng hợp
- **THEN** tiện ích dừng ngay với mã thoát khác `0` và thông báo rõ tệp còn thiếu mà không tạo bảng giả

### Requirement: Real error example extraction for reporting
Hệ thống SHALL cung cấp tiện ích đối chiếu đầu ra baseline và thí nghiệm với nhãn gold để xuất ít nhất 5 ví dụ lỗi thực tế (kèm `case_id`, `category`, giá trị gold, đầu ra trước, đầu ra sau) vào `results/experiments/error_examples.json`.

#### Scenario: Extract concrete before-and-after error cases
- **WHEN** đã có đầu ra baseline và ít nhất một thí nghiệm hoàn tất trên bộ nhãn `labels/`
- **THEN** `results/experiments/error_examples.json` chứa tối thiểu 5 trường hợp thực tế từ dữ liệu IE hoặc QA kèm bằng chứng đối chiếu trước và sau thay đổi

#### Scenario: Reject fabricated error entries when outputs are incomplete
- **WHEN** thiếu tệp đầu ra của baseline hoặc của thí nghiệm cần đối chiếu
- **THEN** tiện ích báo lỗi rõ ràng nêu tệp còn thiếu và thoát với mã khác `0`
