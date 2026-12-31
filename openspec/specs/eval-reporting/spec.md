# eval-reporting Specification

## Purpose

Cung cấp lệnh `eval` bắt buộc, định dạng `metrics.json` và snapshot baseline kèm công thức, để mọi con số trong báo cáo tái lập được bằng một lệnh.

## Requirements

### Requirement: Lệnh eval
Hệ thống SHALL cung cấp `python run.py eval --labels <dir> --output <file>` đọc gold từ thư mục labels, đánh giá IE, retrieval và QA, rồi ghi JSON vào `--output`.

#### Scenario: Chạy thành công
- **WHEN** chạy `python run.py eval --labels labels/ --output metrics.json` khi đã có extracted JSON, index và `answers.jsonl`
- **THEN** `metrics.json` chứa các khối `ie`, `retrieval`, `qa` và lệnh thoát với mã 0

#### Scenario: Thiếu artifact đầu vào
- **WHEN** thiếu gold, index, hoặc `answers.jsonl`
- **THEN** lệnh in lỗi rõ ràng nêu file thiếu và thoát với mã khác 0, không ghi metric giả

### Requirement: Tính tái lập
Hệ thống SHALL cho cùng một đầu vào ra cùng một `metrics.json` (không phụ thuộc mạng, LLM hay thứ tự ngẫu nhiên).

#### Scenario: Chạy hai lần
- **WHEN** chạy `eval` hai lần trên cùng artifact
- **THEN** các giá trị metric giống hệt nhau

### Requirement: Snapshot baseline kèm công thức
Hệ thống SHALL lưu snapshot baseline Task 1 vào `results/baseline_metrics.json`, sinh từ chính lệnh `eval`, gồm số liệu, cấu hình (K, ngưỡng, model embedding), coverage và mô tả công thức từng metric.

#### Scenario: Snapshot đầy đủ
- **WHEN** snapshot được tạo
- **THEN** file có số liệu trùng với `metrics.json` cùng lần chạy và có mục `formulas` cho mọi metric đã báo cáo
