# ie-evaluation Specification

## Purpose

Đo chất lượng trích xuất thông tin (IE) bằng Precision/Recall/F1 mức field, so khớp deterministic giữa output của `extract` và ground truth, để số liệu báo cáo tái lập được.

## Requirements

### Requirement: Phạm vi chấm điểm IE
Hệ thống SHALL chỉ chấm các resume có trong `labels/ie_gold.json` và chỉ chấm các field có trong ground truth. Field không có trong ground truth MUST NOT ảnh hưởng điểm.

#### Scenario: Field không có trong ground truth
- **WHEN** prediction có field mà ground truth của resume đó không có
- **THEN** field đó không được tính vào Precision, Recall hay F1

#### Scenario: Resume không có gold
- **WHEN** một resume có trong `outputs/extracted/` nhưng không có trong `ie_gold.json`
- **THEN** resume đó bị bỏ qua và `metrics.json` ghi rõ số resume được chấm trên tổng số

### Requirement: Luật so khớp theo loại field
Hệ thống SHALL dùng normalized exact match cho email, phone, date và GPA; token-F1 cho field text; và so khớp từng phần tử cho field dạng mảng.

#### Scenario: Field có cấu trúc khớp sau chuẩn hoá
- **WHEN** phone dự đoán là `+84 912-345-678` và gold là `+84 912 345 678`
- **THEN** field đó được 1.0 điểm vì khớp sau chuẩn hoá

#### Scenario: Field text khớp một phần
- **WHEN** giá trị text dự đoán chỉ trùng một phần token với gold
- **THEN** field đó nhận điểm token-F1 trong khoảng (0, 1)

#### Scenario: Mảng khớp từng phần tử
- **WHEN** gold có 10 skills và prediction có 8 skills đúng cùng 2 skills thừa
- **THEN** Recall tính trên 10 phần tử gold, Precision tính trên 10 phần tử dự đoán, mỗi phần tử gold được ghép tối đa một lần

### Requirement: Field thiếu bị tính 0
Hệ thống SHALL tính điểm 0 cho field có trong ground truth nhưng thiếu, null hoặc rỗng trong prediction.

#### Scenario: Prediction thiếu field
- **WHEN** ground truth có `email` nhưng prediction để `null`
- **THEN** `email` đóng góp 0 điểm vào Recall

### Requirement: Báo cáo tổng hợp IE
Hệ thống SHALL xuất Precision, Recall, F1 tổng (micro trên mọi đơn vị gold/dự đoán) và breakdown theo field cấp cao nhất.

#### Scenario: Kết quả IE
- **WHEN** đánh giá IE hoàn tất
- **THEN** kết quả gồm `precision`, `recall`, `f1`, `per_field` và `resumes_scored`
