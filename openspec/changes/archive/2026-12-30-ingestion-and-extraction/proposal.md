# Proposal

## Why

Sau khi hoàn tất Sprint 1 (`dataset-and-schema`) với `resume.schema.json`, 20 CV kiểm thử đa định dạng và bộ nhãn chuẩn (`labels/ie_gold.json`, `labels/qa_gold.jsonl`), hệ thống hiện chưa có mã nguồn xử lý tài liệu và trích xuất dữ liệu có cấu trúc. Thay đổi này xây dựng luồng **Offline Ingestion & Information Extraction** chạy 100% local (PyMuPDF + Tesseract OCR + Ollama) và hoàn thiện lệnh CLI bắt buộc đầu tiên `python run.py extract --input <dir> --output <dir>`, đồng thời lưu cache văn bản theo từng trang để Sprint 3 tái sử dụng trực tiếp cho section-based chunking và đối chiếu trích dẫn (`citations`).

## What Changes

### Trong phạm vi (In Scope)
- **Dựng khung mã nguồn dự án (Project Scaffold):**
  - Tạo entry point `run.py` (CLI chuẩn bị đủ cấu trúc subcommand, triển khai hoàn chỉnh lệnh `extract`, các lệnh `index`/`ask`/`eval` để stub rõ ràng cho Sprint 3–4).
  - Tạo `requirements.txt` và `.env.example` cấu hình local runtime (`OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `OLLAMA_TIMEOUT`, `TESSERACT_CMD`, ngưỡng OCR fallback, thư mục cache trang).
  - Tổ chức package `src/parser/` và `src/ie/` (kèm tiện ích dùng chung cho `compute_resume_id` và nạp cấu hình `.env`).
- **Xây dựng Document Parser 100% local (`src/parser/`):**
  - **Text PDF:** Dùng `PyMuPDF` (`fitz`) trích xuất các block văn bản kèm tọa độ hộp giới hạn (`bbox`), tự động nhận diện bố cục **1 cột và 2 cột** để sắp xếp đúng thứ tự đọc (`reading-order sorting`), bảo toàn số trang **1-based**.
  - **Scanned PDF & ảnh JPG/PNG (OCR fallback):** Dùng **Tesseract OCR** (`pytesseract` + `Pillow`, render trang PDF sang ảnh bằng `PyMuPDF` để không phụ thuộc Poppler) cho file `.png`/`.jpg`/`.jpeg` và cho bất kỳ trang PDF nào không có/có quá ít text layer; lựa chọn Tesseract làm baseline Task 1 gọn nhẹ trên CPU/Docker để tạo đường cơ sở rõ ràng trước khi so sánh với Vision LLM (ví dụ Qwen-VL trên Ollama) ở Task 2.
  - **Cache trung gian theo trang:** Xuất và lưu dữ liệu từng trang với cấu trúc chuẩn `{resume_id, page, raw_text, source_type}` (`source_type` thuộc `"pdf_text"` | `"pdf_ocr"` | `"image_ocr"`) để tái sử dụng cho cả bước IE và bước `run.py index` ở Sprint 3 mà không phải OCR lại.
- **Trích xuất thông tin bằng Local LLM & Schema Validation (`src/ie/`):**
  - Kết nối **Ollama HTTP API** local (cấu hình qua `.env`, mặc định `qwen2.5:3b` hoặc model chỉ định trong `.env`, ép định dạng JSON và `temperature=0`).
  - Chuẩn hóa đầu ra hậu xử lý an toàn (điền mặc định `null` cho trường scalar thiếu, `[]` cho trường mảng thiếu, lọc key thừa do `additionalProperties: false`, ép kiểu chuỗi/mảng hợp lệ) và kiểm tra nghiêm ngặt bằng `jsonschema` Draft 2020-12 đối với `resume.schema.json`.
  - Hỗ trợ cơ chế retry có phản hồi lỗi schema (tối đa 1–2 lần) và fallback an toàn hợp lệ schema nếu LLM vẫn trả thiếu trường con, đảm bảo batch chạy không gãy giữa chừng trên tập test ẩn.
- **Kết nối CLI bắt buộc:**
  - `python run.py extract --input <dir> --output <dir>` quét đệ quy các file `.pdf`, `.png`, `.jpg`, `.jpeg` trong `<input>`, sinh `<output>/<resume_id>.json` hợp lệ `resume.schema.json` cho từng CV, xử lý không trùng `resume_id` theo đúng quy ước hiện có.

### Ngoài phạm vi (Out of Scope)
- Không chỉnh sửa bất kỳ file nào trong `assignments/` và `data/resumes/`.
- Không đọc thủ công nội dung 20 file CV bằng agent trong giai đoạn lập kế hoạch.
- Không triển khai Vision LLM cho OCR ở Sprint 2 (để dành làm thí nghiệm cải tiến có kiểm soát ở Sprint 5 / Task 2).
- Không triển khai section-based chunking, vector embedding (`sentence-transformers`), `FAISS` index (`run.py index`), query router hay RAG QA (`run.py ask`) — thuộc Sprint 3.
- Không triển khai bộ tính điểm đánh giá tự động (`run.py eval`) — thuộc Sprint 4.

## Capabilities

### New Capabilities
- `document-parsing`: Trích xuất văn bản thô 100% local theo từng trang từ `text PDF`, `scanned PDF` và ảnh `JPG/PNG` bằng `PyMuPDF` (kèm thuật toán sắp xếp thứ tự đọc cho layout 1 cột / 2 cột) và `Tesseract OCR` fallback, bảo toàn số trang 1-based và lưu cache trung gian theo trang (`resume_id`, `page`, `raw_text`, `source_type`).
- `resume-extraction`: Trích xuất thông tin ứng viên có cấu trúc từ văn bản CV bằng local LLM (`Ollama` cấu hình qua `.env`), chuẩn hóa & xác thực đầu ra theo `resume.schema.json`, và cung cấp giao diện CLI bắt buộc `python run.py extract --input <dir> --output <dir>`.

### Modified Capabilities
- `resume-schema`: Cập nhật yêu cầu quy ước định danh `resume_id` (`Unique resume identifier convention`) để đồng bộ chính xác với quy tắc chống lặp prefix đang áp dụng trên corpus và bộ nhãn (`dùng stem khi file ở thư mục gốc hoặc stem đã có prefix pdf_/img_/scan_ khớp thư mục; ngược lại ghép <parent_folder>_<stem>`).

## Impact

- **Mã nguồn & cấu hình mới:**
  - `run.py`
  - `requirements.txt`, `.env.example`, `.gitignore` (cập nhật nếu cần cho `.env` và thư mục output/cache tạm)
  - `src/__init__.py`
  - `src/parser/` (`__init__.py`, định danh `resume_id`, layout sorting cho `PyMuPDF`, `Tesseract` OCR fallback, quản lý page cache)
  - `src/ie/` (`__init__.py`, Ollama client, prompt trích xuất, bộ chuẩn hóa + validator `resume.schema.json`, batch runner)
- **Phụ thuộc hệ thống & Python:**
  - Python packages gọn nhẹ: `PyMuPDF`, `pytesseract`, `Pillow`, `requests` (hoặc `httpx`), `python-dotenv`, `jsonschema`.
  - Local runtime: `tesseract-ocr` binary (trên Windows trỏ qua `TESSERACT_CMD` nếu chưa có trong `PATH`; trên Docker cài qua `apt-get install -y tesseract-ocr`) và dịch vụ `Ollama` chạy local.
- **Tương thích với các Sprint tiếp theo:**
  - Cache trang `{resume_id, page, raw_text, source_type}` là đầu vào trực tiếp cho bộ chia chunk theo section và đối chiếu `quote`/`page` ở Sprint 3 (`section-indexing-and-rag`).
  - Các file `<output>/<resume_id>.json` khớp trực tiếp với key `resume_id` trong `labels/ie_gold.json` để Sprint 4 (`evaluation-suite`) chấm IE Precision/Recall/F1.
