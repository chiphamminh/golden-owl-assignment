# Design

## Context

Xem `proposal.md` để nắm bối cảnh và phạm vi thay đổi. Hiện tại dự án đã có:
- `src/parser/reader.py`: hàm `parse_resume_pages` trả về danh sách `PageRecord(resume_id, page, raw_text, source_type)` (`page` đánh số `1-based`), tự động lưu và kiểm tra cache tại `data/cache/pages/<resume_id>.json` bằng mã băm `SHA-256` của tệp gốc.
- `src/ie/extractor.py` & `src/ie/ollama_client.py`: client HTTP gọi `Ollama` local ở chế độ JSON (`temperature=0`) và bộ trích xuất + xác thực `resume.schema.json`.
- `labels/qa_gold.jsonl`: bộ 20 câu hỏi kiểm thử thực tế nhắc tới ứng viên bằng **họ tên** (không phải `resume_id`), phủ đủ 5 nhóm (`single_candidate`, `multi_candidate`, `comparison`, `jd_fit`, `unanswerable`) với nhãn nguồn chuẩn `sources: [{"resume_id", "page"}]`.
- Ràng buộc chấm bài tự động: giám khảo chạy tuần tự trên cả bộ nhãn cục bộ lẫn tập private test ẩn thông qua 4 lệnh CLI cố định (`extract`, `index`, `ask`, `eval`), trong đó `index --input <dir>` không nhận cờ `--extracted-dir`.

## Goals / Non-Goals

**Goals:**
- Thiết kế pipeline RAG 100% local gọn nhẹ trên CPU (`BAAI/bge-small-en-v1.5` + `faiss-cpu` + `Ollama`), chạy nhanh và ổn định trên 20–50 CV mà không cần GPU hay database server ngoài.
- Bảo toàn tuyệt đối ánh xạ `(resume_id, page)` xuyên suốt từ bước chia chunk đến bước truy xuất và hậu kiểm trích dẫn để tương thích trực tiếp với phép đo `Recall@K`, `MRR` và `Citation Accuracy` ở Sprint 4.
- Đảm bảo an toàn dữ liệu khi chuyển đổi giữa tập CV cục bộ và tập private test ẩn (không rò rỉ cache hay chỉ mục cũ).

**Non-Goals:**
- Không thêm giao diện `/slash` command override vào router ở Sprint 3 (đã thống nhất ghi nhận cho Sprint 5).
- Không đưa `BM25` hybrid search, cross-encoder reranker, fixed-size token chunking hay Vision LLM vào bản baseline Task 1 (giữ đường cơ sở đơn biến sạch cho các thí nghiệm Task 2 ở Sprint 5).
- Không cài đặt logic tính điểm đánh giá `run.py eval` trong thay đổi này (thuộc Sprint 4).

## Decisions

### 1. Section-Based Chunking giữ cứng ranh giới trang (`src/rag/chunker.py`)
- **Quyết định:** Thực hiện chia section độc lập trên từng `PageRecord` (không nối văn bản xuyên trang trước khi cắt). Nhận diện dòng tiêu đề mục bằng tập biểu thức chính quy thực dụng khớp các tiêu đề CV tiếng Anh phổ biến (`summary/profile`, `experience/employment`, `education`, `skills/technologies`, `projects`, `certifications/awards`, `languages`); phần mở đầu trang 1 trước tiêu đề đầu tiên được gán `section = "header"`. Nếu một section trên một trang dài quá `max_chunk_chars` (mặc định `1400` ký tự), tách thành các đoạn con theo ranh giới dòng/câu với phần gối nhẹ (`150` ký tự) nhưng vẫn giữ cùng `page`.
- **Chuỗi nhúng vs Văn bản gốc:** Khi tạo embedding, ghép tiền tố ngữ cảnh `Candidate: <name> | Resume: <resume_id> | Section: <section>\n<raw_text>` để vector mang thông tin định danh ứng viên và loại mục; trong khi trường `raw_text` lưu trong metadata vẫn là văn bản gốc nguyên vẹn của trang để trích xuất `quote`.
- **Phương án thay thế đã cân nhắc:** Nối toàn bộ các trang của một CV rồi mới cắt theo section. *Lý do loại bỏ:* Một mục `Experience` kéo dài từ trang 1 sang trang 2 sẽ làm chunk mất tính đơn trị của trường `page`, gây sai lệch số trang trích dẫn và không đối chiếu chính xác được với `sources: [{resume_id, page}]` ở bước `eval`.

### 2. Đồng bộ IE JSON qua cache `SHA-256` & Kho chỉ mục phẳng (`src/rag/indexer.py`)
- **Quyết định:**
  1. Trong `src/ie/extractor.py`, mỗi khi trích xuất xong một CV từ `file_path`, lưu thêm bản sao cache nội bộ tại `data/cache/extracted/<resume_id>.json` chứa `{"resume_id", "source_sha256", "record"}` (tương tự cơ chế `data/cache/pages/`).
  2. Khi chạy `python run.py index --input <dir>`:
     - Quét tài liệu CV gốc bằng `discover_resumes(<dir>)` và lấy `PageRecord` qua `parse_resume_pages` (tự tái sử dụng page cache nếu khớp `SHA-256`, hoặc tự parse/OCR mới nếu chưa có).
     - Tra cứu bản ghi IE JSON theo thứ tự an toàn: (a) tệp `<resume_id>.json` nằm trực tiếp trong `<dir>`, (b) `data/cache/extracted/<resume_id>.json` có `source_sha256` khớp đúng byte tệp gốc, (c) `outputs/extracted/<resume_id>.json` **chỉ khi** `<dir>` trỏ tới thư mục `data/resumes` của repo (tận dụng ngay kết quả Sprint 2 mà không cần gọi lại Ollama, đồng thời ngăn tuyệt đối việc áp nhầm JSON cũ lên tập private test ẩn), (d) fallback không có IE JSON: rút trích tên ứng viên dự phòng từ dòng đầu trang 1 để `index` vẫn chạy độc lập 100%.
     - Nếu `<dir>` không có tệp PDF/ảnh nào mà chỉ chứa các tệp `<resume_id>.json` hợp lệ `resume.schema.json`: tổng hợp văn bản từng trường JSON thành các section chunks (`page = 1`) để đáp ứng yêu cầu hỗ trợ cả thư mục JSON.
  3. Nhúng bằng `SentenceTransformer("BAAI/bge-small-en-v1.5")` với `normalize_embeddings=True` và lưu vào `data/index/vectors.faiss` (`faiss.IndexFlatIP` — tích vô hướng trên vector đơn vị chính là cosine similarity) kèm `data/index/store.json` (lưu `chunks`, `pages` nguyên văn theo `(resume_id, page)`, và `profiles` ứng viên).
- **Phương án thay thế đã cân nhắc:** Dùng ChromaDB / Qdrant local hoặc yêu cầu thêm cờ `--extracted-dir` cho `run.py index`. *Lý do loại bỏ:* Cờ phụ vi phạm hợp đồng CLI bắt buộc của đề bài; còn `FAISS` phẳng + `JSON` nhẹ hơn nhiều so với ChromaDB, tránh xung đột dependency `sqlite3`/`onnxruntime` trên Windows & Docker và tìm kiếm chính xác < 2ms cho quy mô hàng trăm chunks.

### 3. Deterministic Entity + Keyword Query Router (`src/rag/router.py`, `src/rag/retriever.py`)
- **Quyết định:** Định tuyến tự động bằng quy tắc xác định kết hợp đối sánh thực thể ứng viên, không gọi LLM ở bước route:
  1. **Nhận diện ứng viên (`Candidate Matching`):** Chuẩn hóa câu hỏi và tên ứng viên trong `store.profiles` (chữ thường, bỏ dấu Unicode, tách từ). Khớp `resume_id` hoặc họ tên ứng viên (khớp chuỗi từ đầy đủ; hỗ trợ khớp cụm tên riêng đủ dài >= 2 từ không nhập nhằng để chịu được biến thể viết tắt hoặc nhiễu OCR nhẹ). Thu được danh sách `matched_resume_ids` ($N$ ứng viên).
  2. **Phân nhánh Intent & Truy xuất:**
     - `jd_fit`: Câu hỏi chứa mẫu từ khóa đánh giá vị trí (`fit for`, `suited for`, `suitable`, `strongest candidate`, `most relevant`, `best candidate`, `evaluate ... fit`). Nạp `data/job_description.md` (nếu tồn tại). Nếu $N = 1$, lấy toàn bộ/Top-$K$ chunks của ứng viên đó; nếu $N \ge 2$, lấy Top-$k$ chunks cân bằng cho từng ứng viên; nếu $N = 0$, kết hợp bảng tóm tắt `profiles` toàn tập ứng viên với Top-$K$ chunks liên quan nhất.
     - `comparison`: $N \ge 2$ (hoặc có từ khóa so sánh `compare`, `between`, `versus`, `vs` đi kèm $\ge 2$ ứng viên). Truy xuất riêng Top-$k$ chunks cho **từng** `resume_id` ($k = \max(3, \lceil K / N \rceil)$) để không ứng viên nào bị chèn ép khỏi Top-$K$.
     - `single_candidate`: $N = 1$ và không phải `jd_fit`. Lọc cứng chỉ giữ chunks thuộc `matched_resume_ids[0]`, xếp hạng theo điểm tương đồng với câu hỏi (được gắn prefix truy vấn chuẩn của BGE).
     - `multi_candidate`: $N = 0$ và không phải `jd_fit`. Truy xuất Top-$K_{multi}$ (mặc định `10`) trên toàn bộ chỉ mục FAISS, đồng thời quét nhanh từ khóa câu hỏi trên các trường có cấu trúc (`skills`, `certifications`, `education`, `experience`) của `store.profiles` để bổ sung thêm chunk trang gốc của ứng viên khớp cấu trúc nhưng điểm dense vector xếp ngay dưới ngưỡng cắt.
  3. Cung cấp hàm truy xuất độc lập trả về danh sách chunks đã xếp hạng (`resume_id`, `page`, `section`, `score`, `raw_text`) để Sprint 4 tái sử dụng trực tiếp khi chấm `Recall@K` và `MRR`.
- **Phương án thay thế đã cân nhắc:** Dùng một lượt gọi Ollama riêng để phân loại intent và trích tên ứng viên. *Lý do loại bỏ:* Tốn gấp đôi độ trễ mỗi câu hỏi (~3–8s/câu trên CPU) và model 3B đôi khi viết sai chính tả tên ứng viên khiến bộ lọc `resume_id` trượt hoàn toàn.

### 4. Grounded Generation & Hậu kiểm Trích dẫn (`src/rag/generator.py`, `src/rag/verifier.py`)
- **Quyết định:**
  - Gọi `OllamaClient.chat_json` (`temperature=0`, `num_ctx=8192`) với system prompt nghiêm ngặt: chỉ sử dụng bằng chứng từ các khối `[SOURCE resume_id=... page=... section=...]` được cung cấp (và khối `[TARGET JOB DESCRIPTION]` chỉ dùng làm tiêu chí đối chiếu chứ không phải nguồn trích dẫn ứng viên); trả về JSON `{"answer": str, "citations": [{"resume_id": str, "page": int, "quote": str}], "answerable": bool}`.
  - Bộ hậu kiểm `verify_answer_payload` chạy deterministic sau mỗi phản hồi LLM:
    1. Nếu LLM lỗi cú pháp JSON, thử bóc tách khối `{...}` và retry tối đa 1 lần; nếu vẫn lỗi, trả bản ghi từ chối an toàn (`answerable: false`, `citations: []`) để batch `ask` không bao giờ dừng đột ngột.
    2. Nếu `answerable == false` (hoặc nội dung `answer` mang mẫu từ chối rõ ràng khi `citations` rỗng): ép `answerable = false` và `citations = []`.
    3. Với từng trích dẫn ứng viên `{resume_id, page, quote}`:
       - Kiểm tra `resume_id` có trong `store.pages`.
       - Đối chiếu `quote` với văn bản trang nguồn sau khi chuẩn hóa khoảng trắng/ký tự xuống dòng:
         - Nếu khớp trên đúng `(resume_id, page)`: trích lại đoạn nguyên văn sạch từ `raw_text` của trang đó.
         - Nếu không khớp trên `page` đó nhưng khớp chính xác trên một trang khác của **cùng `resume_id`**: tự động hiệu chỉnh `page` về đúng trang thực tế chứa `quote`.
         - Nếu LLM diễn giải nhẹ làm lệch chuỗi con nguyên văn nhưng `(resume_id, page)` nằm trong tập chunks đã truy xuất và có câu chứa độ chồng lấp từ khóa thực cao ($\ge 70\%$ content tokens của `quote`): rút trích câu nguyên văn gần nhất từ trang đó làm `quote` xác thực; ngược lại loại bỏ trích dẫn đó.
    4. Sau khi lọc và khử trùng lặp, nếu `answerable == true` nhưng `citations` trở thành rỗng `[]`, tự động hạ xuống `answerable = false`, `citations = []` với câu trả lời từ chối chuẩn.

## Risks / Trade-offs

- **[Risk] Tên ứng viên trên CV scan/ảnh bị lỗi ký tự OCR (Tesseract baseline) làm lệch khớp tên tuyệt đối** → **Mitigation:** Kết hợp tên chuẩn hóa từ IE JSON (nơi LLM thường đã sửa lỗi chính tả nhỏ của tên) với dòng tiêu đề trang 1, kèm khớp mờ có ngưỡng an toàn (`SequenceMatcher >= 0.86` trên cụm từ cùng số lượng từ trong câu hỏi) khi không tìm thấy khớp chính xác.
- **[Risk] Model local nhỏ (`qwen2.5:3b`) quá dễ dãi trả lời `answerable: true` cho câu hỏi không có thông tin (ví dụ hỏi mức lương mong muốn hoặc bằng PhD)** → **Mitigation:** Nhắc rõ quy tắc từ chối trong prompt ("Nếu thuộc tính cụ thể được hỏi không xuất hiện tường minh trong văn bản nguồn, BẮT BUỘC đặt `answerable: false`") kết hợp hàng rào hậu kiểm bắt buộc `quote` phải tồn tại thực sự trên trang CV và hạ xuống `answerable: false` khi không có trích dẫn hợp lệ.
- **[Risk] Lần đầu tải model `BAAI/bge-small-en-v1.5` cần tải trọng số (~130MB)** → **Mitigation:** Khai báo tên model qua biến môi trường `EMBEDDING_MODEL` trong `.env` / `src/config.py`, tải sẵn một lần vào cache HuggingFace local (và sẽ đóng gói sẵn trong `Dockerfile` ở Sprint 6) đồng thời cho phép inject mock embedder trong unit tests để test chạy offline tức thì.
- **[Risk] Ngữ cảnh câu hỏi `multi_candidate` hoặc `jd_fit` trên tập lớn vượt giới hạn `num_ctx = 4096` mặc định của `OllamaClient`** → **Mitigation:** Cho phép cấu hình `num_ctx` (mặc định `8192` cho bước RAG generation) và giới hạn độ dài bảng tóm tắt `profiles` ở mức gọn (~60–80 từ/ứng viên).

## Migration Plan

1. Bổ sung `sentence-transformers` và `faiss-cpu` vào `requirements.txt` và cài đặt vào `.venv`.
2. Mở rộng `Settings` trong `src/config.py` và `.env.example` với các tham số có giá trị mặc định tương thích ngược (`INDEX_DIR=data/index`, `EXTRACTED_CACHE_DIR=data/cache/extracted`, `EMBEDDING_MODEL=BAAI/bge-small-en-v1.5`, `JOB_DESCRIPTION_PATH=data/job_description.md`, `RAG_TOP_K=5`), không làm ảnh hưởng các test hiện có của Sprint 2.
3. Cập nhật `src/ie/extractor.py` để ghi thêm cache `SHA-256` vào `EXTRACTED_CACHE_DIR` song song với `--output`.
4. Triển khai gói `src/rag/` và nối vào hai hàm xử lý `index` và `ask` trong `run.py` (giữ nguyên stub `eval` cho Sprint 4).
