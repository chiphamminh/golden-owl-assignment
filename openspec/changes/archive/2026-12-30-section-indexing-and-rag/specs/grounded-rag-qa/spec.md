# grounded-rag-qa Specification

## Purpose

Định tuyến câu hỏi ngôn ngữ tự nhiên về ứng viên, truy xuất ngữ cảnh theo chiến lược phù hợp và sinh câu trả lời có căn cứ qua mô hình chạy local kèm trích dẫn kiểm chứng được và cơ chế từ chối khi thiếu thông tin.

## ADDED Requirements

### Requirement: Automatic natural-language query routing and candidate scoping
Hệ thống SHALL tự động nhận diện tên ứng viên hoặc `resume_id` được nhắc trong câu hỏi ngôn ngữ tự nhiên và phân loại truy vấn vào bốn chế độ truy xuất (`single_candidate`, `comparison`, `multi_candidate`, `jd_fit`): lọc đúng ứng viên khi chỉ hỏi một người, truy xuất cân bằng cho từng người khi so sánh, hoặc mở rộng toàn tập ứng viên khi hỏi diện rộng.

#### Scenario: Route single-candidate query strictly to target resume
- **WHEN** câu hỏi chỉ nêu tên một ứng viên cụ thể có trong chỉ mục (ví dụ hỏi GPA hoặc dự án của ứng viên đó)
- **THEN** hệ thống giới hạn truy xuất vào các đoạn văn bản thuộc `resume_id` của ứng viên đó mà không trộn lẫn đoạn của ứng viên khác

#### Scenario: Route comparison query with balanced retrieval per candidate
- **WHEN** câu hỏi yêu cầu so sánh từ hai ứng viên cụ thể trở lên có trong chỉ mục
- **THEN** hệ thống truy xuất tập đoạn văn bản liên quan riêng cho từng ứng viên được nêu tên để đảm bảo ngữ cảnh đưa vào mô hình có đủ bằng chứng của mọi bên

#### Scenario: Route multi-candidate query across corpus with structured summaries
- **WHEN** câu hỏi không chỉ định tên ứng viên nào và hỏi những ứng viên nào thỏa mãn một kỹ năng, chứng chỉ hoặc trường đại học
- **THEN** hệ thống truy xuất diện rộng trên toàn bộ chỉ mục kết hợp siêu dữ liệu hồ sơ có cấu trúc để liệt kê đầy đủ các ứng viên khớp điều kiện

### Requirement: Job description context grounding for role-fit queries
Khi câu hỏi yêu cầu đánh giá mức độ phù hợp công việc hoặc tìm ứng viên phù hợp nhất cho vị trí tuyển dụng (`jd_fit`), hệ thống SHALL nạp nội dung mô tả công việc mục tiêu từ `data/job_description.md` (nếu tệp tồn tại) cùng ngữ cảnh hồ sơ ứng viên để làm căn cứ đối chiếu khách quan.

#### Scenario: Answer role-fit question using target job description and candidate evidence
- **WHEN** câu hỏi yêu cầu đánh giá độ phù hợp của một hoặc nhiều ứng viên với vị trí tuyển dụng mục tiêu
- **THEN** hệ thống đối chiếu bằng chứng trong CV với các tiêu chí yêu cầu từ mô tả công việc và trích dẫn rõ trang CV chứng minh nhận định đó

#### Scenario: Prioritize explicit role criteria stated directly in the question
- **WHEN** câu hỏi đánh giá độ phù hợp nêu trực tiếp danh sách yêu cầu kỹ thuật cụ thể ngay trong nội dung câu hỏi
- **THEN** hệ thống ưu tiên đối chiếu theo đúng các tiêu chí nêu trong câu hỏi và vẫn bảo toàn trích dẫn từ CV gốc của ứng viên được chọn

### Requirement: Grounded answer generation and verifiable page citations
Mọi câu trả lời khẳng định (`answerable: true`) MUST chỉ dựa trên ngữ cảnh truy xuất được qua mô hình LLM chạy local cấu hình bằng `.env` và MUST đi kèm ít nhất một trích dẫn hợp lệ `{"resume_id", "page", "quote"}`, trong đó `resume_id` và `page` (`1-based`) tồn tại thực tế và `quote` đối chiếu khớp với văn bản của trang nguồn đó.

#### Scenario: Generate grounded answer with verified source quote and 1-based page
- **WHEN** thông tin trả lời câu hỏi có mặt trong các đoạn CV được truy xuất
- **THEN** hệ thống trả về `answerable: true`, câu trả lời bám sát dữ liệu nguồn và mảng `citations` chứa ít nhất một phần tử có `resume_id` đúng, `page` kiểu số nguyên `>= 1` và `quote` khớp văn bản trang nguồn

#### Scenario: Filter out fabricated citation pointing to non-existent resume or page
- **WHEN** mô hình sinh ra một mục trích dẫn có `resume_id` không tồn tại, số `page` vượt quá số trang thực hoặc `quote` không xuất hiện trên trang đó
- **THEN** bộ hậu kiểm loại bỏ mục trích dẫn không hợp lệ đó trước khi xuất kết quả cuối cùng

### Requirement: Honest refusal on unanswerable or unsupported questions
Khi thông tin được hỏi không xuất hiện trong các tài liệu CV đã lập chỉ mục hoặc không còn bất kỳ trích dẫn hợp lệ nào sau bước hậu kiểm, hệ thống MUST từ chối bịa đặt bằng cách đặt `answerable` thành `false`, trả `citations` là mảng rỗng `[]`, và nêu rõ trong `answer` rằng không tìm thấy thông tin trong hồ sơ.

#### Scenario: Refuse question asking for absent personal attribute
- **WHEN** câu hỏi hỏi thông tin không có trong bất kỳ CV nào (ví dụ mức lương mong muốn, số hộ chiếu hoặc bằng tiến sĩ không ứng viên nào có)
- **THEN** hệ thống xuất `answerable: false`, `citations: []` và thông báo không tìm thấy thông tin được yêu cầu trong các CV

#### Scenario: Downgrade to refusal when model answer lacks verifiable citation
- **WHEN** mô hình trả về `answerable: true` nhưng không cung cấp được trích dẫn nào vượt qua bước hậu kiểm đối chiếu trang nguồn
- **THEN** hệ thống tự động hạ kết quả xuống `answerable: false`, xóa rỗng `citations: []` và trả thông điệp từ chối an toàn

### Requirement: Mandatory ask CLI and JSONL output contract
Hệ thống SHALL cung cấp giao diện dòng lệnh chính xác `python run.py ask --questions <file.jsonl> --output <answers.jsonl>` đọc từng dòng câu hỏi (`id`, `question`) và ghi ra `<answers.jsonl>` đúng số dòng theo thứ tự, mỗi dòng là một đối tượng JSON hợp lệ gồm đủ 4 khóa `id`, `answer`, `citations`, `answerable`.

#### Scenario: Process batch questions JSONL into schema-compliant answers JSONL
- **WHEN** người dùng chạy `python run.py ask --questions labels/qa_gold.jsonl --output outputs/answers.jsonl` sau khi đã lập chỉ mục
- **THEN** lệnh kết thúc với mã thoát `0`, tự tạo thư mục cha của `--output` nếu cần và xuất tệp JSONL có số dòng bằng đúng số câu hỏi đầu vào với đầy đủ 4 khóa theo hợp đồng

#### Scenario: Fail fast when index is missing or questions file does not exist
- **WHEN** người dùng chạy `python run.py ask` khi chưa khởi tạo chỉ mục hoặc đường dẫn `--questions` không tồn tại
- **THEN** lệnh kết thúc ngay với mã thoát khác `0` và in thông báo hướng dẫn khắc phục rõ ràng
