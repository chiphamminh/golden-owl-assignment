# Design

## Context

Xem `proposal.md` (mục **Why**) để biết động lực của Sprint 2. Hiện trạng kỹ thuật trong kho mã:
- Corpus `data/resumes/` gồm 20 file chia vào 3 thư mục con: `pdf/` (8 file: 4 `2col`, 4 `1col`), `pdf_scanned/` (6 file: 3 `1col`, 3 `2col`), `img/` (6 file: 3 `1col`, 3 `2col`). Tên file trong corpus hiện có đã mang prefix (`pdf_CV1_2col.pdf`, `scan_CV1_1col.pdf`, `img_CV1_2col.png`), nhưng tập test ẩn của người chấm có thể đặt file phẳng hoặc đặt trong thư mục con không có prefix.
- `resume.schema.json` sử dụng JSON Schema Draft 2020-12 với `additionalProperties: false` ở cả object gốc lẫn tất cả object con (`education[]`, `experience[]`, `projects[]`, `certifications[]`).
- `scripts/validate_labels.py` đã cài đặt hàm `compute_resume_id()` chống lặp prefix và khớp 100% với các key trong `labels/ie_gold.json` và `labels/qa_gold.jsonl`.
- Môi trường phát triển là Windows local, môi trường chấm bài yêu cầu chạy được bằng 1 lệnh / Docker trước deadline `2027-01-01 11:00 (+07:00)` với chi phí `$0` (100% local).

## Goals / Non-Goals

**Goals:**
- Thiết kế kiến trúc mô-đun gọn nhẹ, tách rõ ranh giới giữa **Parser/OCR** (`src/parser/`) và **LLM Extraction** (`src/ie/`) để Sprint 3 tái sử dụng trực tiếp đầu ra trang thô và Sprint 5 (Task 2) có thể cắm thêm Vision LLM thay thế Tesseract mà không phải sửa pipeline phía sau.
- Xử lý chính xác thứ tự đọc (`reading-order`) trên cả CV 1 cột và 2 cột mà không cần cài đặt mô hình layout deep learning nặng.
- Đảm bảo 100% file JSON xuất ra từ `python run.py extract --input <dir> --output <dir>` tuân thủ nghiêm ngặt `resume.schema.json`, kể cả khi LLM local nhỏ (`3B`–`7B`) sinh thiếu trường con hoặc dư key.

**Non-Goals:**
- Không kéo theo `PyTorch` hay `Poppler` ở Sprint 2 (giữ cài đặt nhẹ và nhanh trên cả Windows lẫn Docker).
- Không chuẩn hóa cưỡng bức định dạng ngày tháng sang ISO-8601 hay tách nhỏ kỹ năng theo nhóm con vì schema đã quy định chuỗi tự do và mảng phẳng `skills: string[]`.
- Không xây dựng hàng đợi bất đồng bộ phức tạp; xử lý tuần tự từng CV với log tiến độ rõ ràng là phù hợp nhất cho quy mô 20–30 CV trên Ollama local.

## Decisions

### 1. Tổ chức mô-đun & dùng chung logic định danh `resume_id`

```text
run.py                        # CLI entry point (argparse): extract (hoàn chỉnh), index/ask/eval (stub cho Sprint 3-4)
src/
├── __init__.py
├── config.py                 # Nạp .env (python-dotenv) -> Settings dataclass
├── parser/
│   ├── __init__.py
│   ├── id_utils.py           # compute_resume_id() & discover_resumes() đồng bộ với validate_labels.py
│   ├── layout.py             # Thuật toán phát hiện 1-col / 2-col & sắp xếp block PyMuPDF
│   ├── ocr.py                # Giao diện OCR + TesseractOCR (tiền xử lý Pillow + pytesseract)
│   └── reader.py             # Điều phối đọc PDF/Image theo trang + đọc/ghi page cache (kèm SHA-256)
└── ie/
    ├── __init__.py
    ├── ollama_client.py      # Gọi REST API local của Ollama (/api/chat, format="json")
    ├── prompts.py            # System & user prompt bám sát resume.schema.json
    ├── validator.py          # Chuẩn hóa deterministic + Draft202012Validator
    └── extractor.py          # Điều phối extract + retry + ghi <output>/<resume_id>.json
```

**Lý do:** Tách `ocr.py` thành lớp/hàm độc lập giúp Sprint 5 (Task 2) bổ sung phương án Vision LLM (`OllamaVisionOCR`) chỉ bằng một cờ cấu hình để chạy thí nghiệm có kiểm soát (single-variable ablation). Đồng thời đưa `compute_resume_id` vào `src/parser/id_utils.py` đảm bảo không lệch ID giữa `extract`, `index`, `ask`, và `eval`.

### 2. Sắp xếp thứ tự đọc (Reading-Order Sorting) cho Text PDF 1 cột & 2 cột

Sử dụng `page.get_text("blocks")` của `PyMuPDF` để lấy danh sách block văn bản `(x0, y0, x1, y1, text, block_no, block_type)` (chỉ giữ `block_type == 0` và văn bản khác rỗng), sau đó xử lý theo từng trang (1-based `page = page_index + 1`):

1. **Tách block trải ngang toàn trang (Full-width / Header-Footer blocks):**
   - Một block được coi là `spanning` nếu bề rộng `(x1 - x0) >= 0.65 * page_width`, hoặc block phủ qua vùng trung tâm trang (`x0 < 0.40 * page_width` và `x1 > 0.60 * page_width`).
2. **Phát hiện chia 2 cột trên các block còn lại:**
   - Tìm trục chia dọc `split_x` bằng cách quét dải `[0.28 * W, 0.72 * W]` để tìm khoảng trống dọc (gutter) ít bị các block cắt ngang nhất (fallback về `0.50 * W` nếu CV có sidebar lệch trái/phải như tỷ lệ 35/65).
   - Chia các block không phải `spanning` thành nhóm trái (`x_center < split_x`) và nhóm phải (`x_center >= split_x`) khi bản thân block không vắt ngang quá sâu qua `split_x`.
   - Trang được xác định là **2 cột** nếu cả hai nhóm trái và phải đều có ít nhất `>= 2` block và tổng lượng ký tự mỗi bên đạt tối thiểu `>= 10%` lượng ký tự phần thân trang.
3. **Ghép văn bản theo thứ tự đọc tự nhiên:**
   - **Nếu trang 1 cột:** Sắp xếp toàn bộ block theo `(round(y0 / 5.0), x0)` (gom dung sai `~5pt` theo trục dọc để hai cụm chữ cùng dòng không bị đảo do lệch nhẹ pixel/point).
   - **Nếu trang 2 cột:**
     - Nhóm `top spanning` (các block full-width nằm phía trên đỉnh vùng chia cột): sắp xếp theo `(round(y0 / 5.0), x0)`.
     - Toàn bộ block **cột trái**: sắp xếp từ trên xuống dưới theo `(round(y0 / 5.0), x0)`.
     - Toàn bộ block **cột phải**: sắp xếp từ trên xuống dưới theo `(round(y0 / 5.0), x0)`.
     - Nhóm `bottom spanning` (các block full-width nằm dưới đáy cả hai cột, nếu có): sắp xếp theo `(round(y0 / 5.0), x0)`.

**Phương án thay thế đã cân nhắc:**
- *Dùng `page.get_text("text", sort=True)` có sẵn của PyMuPDF:* Bị loại vì nó sắp xếp thuần theo `y0` trên toàn chiều ngang trang, khiến dòng chữ ở cột trái và dòng chữ ngang hàng ở cột phải bị trộn xen kẽ vào nhau trên CV 2 cột.
- *Dùng mô hình phát hiện layout (`LayoutParser` / `Docling` / `Unstructured hi_res`):* Bị loại vì phụ thuộc `PyTorch`/model nặng, cài đặt phức tạp và không cần thiết cho bố cục CV tiếng Anh 1–2 cột.

### 3. OCR Fallback bằng Tesseract kết hợp Render từ PyMuPDF

- **Chiến lược chọn luồng theo từng trang:**
  - Với file `.png`, `.jpg`, `.jpeg`: mở bằng `Pillow`, đánh số `page = 1`, gán `source_type = "image_ocr"`, chạy Tesseract.
  - Với file `.pdf`: duyệt từng trang `1..N`. Nếu văn bản từ `PyMuPDF` có số ký tự thực (không tính khoảng trắng) `< OCR_MIN_CHARS_PER_PAGE` (mặc định `40` ký tự) → tự động render trang đó sang ảnh bằng `page.get_pixmap(dpi=OCR_DPI)` (mặc định `300` DPI), chuyển sang `PIL.Image`, gán `source_type = "pdf_ocr"` và chạy Tesseract. Nếu đủ ký tự → giữ kết quả `PyMuPDF` và gán `source_type = "pdf_text"`.
- **Tiền xử lý ảnh an toàn trước OCR:**
  - Nếu ảnh có kênh trong suốt (`RGBA`, `LA`, hoặc `P` có transparency), dán lên nền trắng RGB `(255, 255, 255)` trước khi chuyển sang `grayscale` để tránh lỗi nền trong suốt biến thành nền đen làm mất chữ tối màu.
  - Chạy `pytesseract.image_to_string(image, lang="eng", config="--oem 3 --psm 3")` — chế độ `--psm 3` tự động phân tích bố cục trang đa cột của Tesseract cho tiếng Anh, giữ nguyên thứ tự đọc theo từng cột dọc.
- **Tương thích Windows & Docker:**
  - Dùng `PyMuPDF` để rasterize PDF sang ảnh giúp **loại bỏ hoàn toàn phụ thuộc `pdf2image` và `Poppler`** (vốn rất hay lỗi PATH trên Windows).
  - Đọc đường dẫn binary qua `TESSERACT_CMD` trong `.env`; nếu để trống sẽ tự tìm `tesseract` trong `PATH` và kiểm tra thêm đường dẫn cài đặt phổ biến trên Windows (`C:\Program Files\Tesseract-OCR\tesseract.exe`). Trên Linux/Docker chỉ cần duy nhất gói hệ thống `tesseract-ocr`.

**Phương án thay thế đã cân nhắc:**
- *EasyOCR:* Thuận tiện khi cài bằng `pip` nhưng kéo theo `torch`/`torchvision` nặng hàng GB và chạy chậm trên CPU không GPU.
- *Vision LLM ngay ở Task 1:* Bị hoãn sang Task 2 đúng chiến lược thực nghiệm để có cặp so sánh định lượng rõ ràng (`Tesseract OCR` baseline vs `Vision LLM` trên nhóm `pdf_scanned/` & `img/`).

### 4. Cấu trúc Page-Level Cache trung gian phục vụ Sprint 3

Mỗi CV sau khi parse sẽ được lưu cache tại `<PAGE_CACHE_DIR>/<resume_id>.json` (mặc định `PAGE_CACHE_DIR=data/cache/pages`, có thể cấu hình qua `.env`):

```json
{
  "resume_id": "pdf_CV1_2col",
  "source_sha256": "<sha256-of-original-file>",
  "num_pages": 1,
  "pages": [
    {
      "resume_id": "pdf_CV1_2col",
      "page": 1,
      "raw_text": "...",
      "source_type": "pdf_text"
    }
  ]
}
```

**Lý do:**
- Gắn `source_sha256` giúp tái sử dụng tức thì kết quả OCR khi chạy lại `extract` hoặc khi chạy `python run.py index --input <dir>` ở Sprint 3, nhưng **tự động vô hiệu hóa cache** nếu file đầu vào thay đổi (ví dụ khi người chấm chạy trên private test set có file trùng `resume_id`).
- Danh sách `pages` giữ nguyên văn bản từng trang kèm `page` (1-based) và `source_type`, đáp ứng trực tiếp yêu cầu trích dẫn `{resume_id, page, quote}` và chunking theo section ở Sprint 3.

### 5. Trích xuất thông tin qua Ollama & Chuẩn hóa / Validate theo `resume.schema.json`

1. **Giao tiếp Ollama local:**
   - Gọi trực tiếp endpoint HTTP chuẩn `POST {OLLAMA_BASE_URL}/api/chat` thông qua `requests` (không cần thư viện wrapper nặng), mặc định `OLLAMA_BASE_URL=http://localhost:11434`, `OLLAMA_MODEL=qwen2.5:3b` (người dùng có thể đổi sang `qwen2.5:7b` hoặc model local bất kỳ trong `.env`), `temperature=0`, `format="json"`.
   - Đầu vào văn bản gửi LLM ghép toàn bộ các trang theo thứ tự trang `1..N` với nhãn phân trang `=== PAGE 1 ===`.
2. **Chuẩn hóa hậu xử lý xác định (Deterministic Normalization) + Schema Validation:**
   - Do `resume.schema.json` bật `additionalProperties: false` ở mọi cấp và cấm `null` ở 5 trường mảng, bộ chuẩn hóa trong `src/ie/validator.py` sẽ dọn sạch các lỗi định dạng phổ biến của LLM nhỏ trước khi đưa vào `Draft202012Validator`:
     - Loại bỏ mọi key không nằm trong whitelist của root object và từng sub-object (`education`, `experience`, `projects`, `certifications`).
     - Chuyển chuỗi rỗng `""` ở các trường scalar nullable (`name`, `email`, `phone`, `degree`, `gpa`, `url`, v.v.) về `null`.
     - Chuyển `null` hoặc giá trị thiếu ở 5 trường danh sách gốc và 2 trường mảng con (`highlights`, `technologies`) về `[]`; nếu LLM trả một chuỗi đơn cho `highlights`/`technologies`/`skills` thì bọc/tách an toàn thành mảng chuỗi hợp lệ và loại bỏ phần tử không phải chuỗi rỗng.
     - Điền mặc định `null` hoặc `[]` cho bất kỳ required key nào bị LLM bỏ sót trong sub-object.
3. **Cơ chế Retry & Fallback an toàn:**
   - Nếu phản hồi từ Ollama không parse được JSON hoặc sau bước chuẩn hóa vẫn còn lỗi `Draft202012Validator`, hệ thống gửi tối đa `MAX_EXTRACT_RETRIES=1` lượt gọi sửa lỗi kèm danh sách lỗi validation cụ thể.
   - Nếu văn bản đầu vào hoàn toàn rỗng (trang trắng) hoặc hết lượt retry mà LLM vẫn trả JSON hỏng hoàn toàn, hệ thống ghi log cảnh báo rõ `resume_id` và xuất bản ghi rỗng hợp lệ schema (`name/email/phone = null`, 5 danh sách `= []`) để tiến trình batch không bị sập giữa chừng; riêng lỗi kết nối hạ tầng (ví dụ Ollama chưa bật / sai model) sẽ kiểm tra sớm (fail-fast) với thông báo hướng dẫn rõ ràng.

## Risks / Trade-offs

- **[Risk] PNG trong suốt (RGBA) bị đen nền khi đưa thẳng vào OCR** → **Mitigation:** Luôn kiểm tra và dán ảnh có alpha channel lên nền trắng RGB trước khi chuyển grayscale trong `src/parser/ocr.py`.
- **[Risk] Tesseract chưa có trong `PATH` trên Windows của người chạy** → **Mitigation:** Hỗ trợ biến `TESSERACT_CMD` trong `.env`, tự động dò `C:\Program Files\Tesseract-OCR\tesseract.exe` trên Windows, và in thông báo lỗi rõ cách khắc phục nếu không tìm thấy binary.
- **[Risk] CV 2 cột có sidebar hẹp (ví dụ cột trái chỉ rộng 30% trang) làm lệch ngưỡng chia đôi `0.5 * W`** → **Mitigation:** Thuật toán tìm `split_x` quét tìm khe trống dọc (gutter) trên toàn dải `[0.28 * W, 0.72 * W]` thay vì khóa cứng ở chính giữa trang `0.5 * W`.
- **[Risk] Ollama local timeout trên máy chỉ có CPU với CV dài nhiều trang** → **Mitigation:** Cho phép cấu hình `OLLAMA_TIMEOUT` trong `.env` (mặc định `180` giây) và giới hạn/cắt gọn khoảng trắng dư thừa trước khi gửi prompt.
