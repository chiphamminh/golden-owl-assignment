# grounded-rag-qa Specification

## Purpose

Định tuyến câu hỏi ngôn ngữ tự nhiên về ứng viên, truy xuất ngữ cảnh theo chiến lược phù hợp và sinh câu trả lời có căn cứ qua mô hình chạy local kèm trích dẫn kiểm chứng được và cơ chế từ chối khi thiếu thông tin.

## Requirements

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
