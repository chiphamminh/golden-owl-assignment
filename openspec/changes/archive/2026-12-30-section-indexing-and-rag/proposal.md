# Proposal

## Why

Sau khi hoàn thành Sprint 1 (`dataset-and-schema`) và Sprint 2 (`ingestion-and-extraction`), hệ thống đã đọc được CV đa định dạng (`text PDF`, `scanned PDF`, `JPG/PNG`) ra page cache có đánh số trang `1-based` và trích xuất JSON hợp lệ theo `resume.schema.json`, nhưng hai lệnh CLI bắt buộc `python run.py index` và `python run.py ask` vẫn đang là stub. Thay đổi này xây dựng trọn vẹn luồng **Section-Based Indexing & Grounded RAG QA** chạy 100% local (`sentence-transformers` + `FAISS` + `Ollama`) để lập chỉ mục CV theo từng mục nội dung, tự động định tuyến truy vấn theo ứng viên/loại câu hỏi, sinh câu trả lời kèm trích dẫn kiểm chứng được (`resume_id`, `page`, `quote`) và từ chối chính xác khi thông tin không tồn tại.

## What Changes

### Trong phạm vi (In Scope)
- **Chia nhỏ văn bản theo mục (Section-Based Chunking — `src/rag/chunker.py`):**
  - Tách văn bản từng trang (`PageRecord` 1-based từ page cache / parser) theo các tiêu đề mục chuẩn của CV tiếng Anh (`header/summary`, `experience`, `education`, `skills`, `projects`, `certifications`, `languages/other`), có chia đoạn phụ an toàn nếu một mục trên trang quá dài nhưng vẫn giữ nguyên ranh giới trang.
  - Bảo toàn đầy đủ metadata `chunk_id`, `resume_id`, `page` (1-based), `section`, và `raw_text` gốc của chunk để phục vụ trích dẫn và hậu kiểm `quote` cũng như tính `Recall@K` / `MRR` theo `(resume_id, page)` ở Sprint 4.
- **Đồng bộ cache IE theo mã băm & Lập chỉ mục Vector Local (`src/rag/indexer.py`):**
  - Cập nhật nhẹ bước `extract` để lưu thêm bản sao cache nội bộ gắn `source_sha256` (`data/cache/extracted/<resume_id>.json`), giúp `run.py index --input <dir>` trên tập test ẩn (khi giám khảo truyền `--output` bất kỳ ở lệnh `extract`) vẫn tự động ghép đúng dữ liệu JSON đã trích xuất mà không bao giờ dùng nhầm dữ liệu cũ; đồng thời hỗ trợ đọc trực tiếp `outputs/extracted/` cho tập `data/resumes/` sẵn có hoặc chạy độc lập (graceful fallback) khi chưa chạy `extract`.
  - Nhúng các section chunks bằng mô hình local `BAAI/bge-small-en-v1.5` (`sentence-transformers`, chuẩn hóa L2 để truy vấn cosine similarity qua `faiss.IndexFlatIP`).
  - Lưu chỉ mục `FAISS` và metadata store xuống đĩa (`data/index/`): gồm danh sách chunks, văn bản trang gốc (`pages`), và bảng hồ sơ ứng viên (`profiles`: ánh xạ `resume_id <-> candidate_name`, các biến thể tên chuẩn hóa, cùng tóm tắt có cấu trúc `skills`, `certifications`, `education`, `experience`, `projects`).
  - Hoàn thiện CLI bắt buộc `python run.py index --input <dir>` (hỗ trợ thư mục chứa CV gốc, JSON đã extract, hoặc kết hợp cả hai).
- **Bộ định tuyến truy vấn tự động & Truy xuất theo ngữ cảnh (`src/rag/router.py`, `src/rag/retriever.py`):**
  - Xây dựng bộ định tuyến tự động không tốn thêm lượt gọi LLM (deterministic entity + keyword routing): nhận diện tên ứng viên / `resume_id` trong câu hỏi tự nhiên và phân loại thành 4 nhánh `single_candidate`, `comparison`, `multi_candidate`, `jd_fit`.
  - Chiến lược truy xuất tương ứng:
    - `single_candidate`: lọc cứng chunks theo `resume_id` của ứng viên được hỏi.
    - `comparison`: truy xuất Top-$k$ chunks cân bằng cho từng ứng viên được nhắc tên.
    - `multi_candidate`: truy xuất Top-$K$ diện rộng trên toàn bộ FAISS index kết hợp bảng tóm tắt structured fields của các ứng viên để không bỏ sót ứng viên khớp điều kiện.
    - `jd_fit`: nạp thêm `data/job_description.md` làm ngữ cảnh tiêu chí tuyển dụng, kết hợp hồ sơ có cấu trúc và các chunks liên quan (theo ứng viên cụ thể hoặc toàn bộ tập ứng viên).
- **Sinh câu trả lời có căn cứ, hậu kiểm trích dẫn & từ chối câu hỏi không trả lời được (`src/rag/generator.py`, `src/rag/verifier.py`):**
  - Gọi dịch vụ `Ollama` local ở chế độ xuất JSON xác định (`temperature=0`), chỉ cung cấp ngữ cảnh đã truy xuất (kèm JD khi thuộc nhánh `jd_fit`).
  - Hậu kiểm định danh & trích dẫn (deterministic post-check): xác nhận `resume_id` và `page` tồn tại trong tập tài liệu đã index, đối chiếu `quote` với văn bản gốc của trang đó (chuẩn hóa khoảng trắng / sửa trích dẫn gần nhất nếu khớp nội dung trang, loại bỏ trích dẫn bịa đặt), ép `citations = []` khi `answerable = false`, và chuyển sang từ chối an toàn (`answerable = false`) nếu câu trả lời khẳng định nhưng không còn bất kỳ trích dẫn hợp lệ nào.
  - Hoàn thiện CLI bắt buộc `python run.py ask --questions <file.jsonl> --output <answers.jsonl>` xuất đúng hợp đồng JSONL trên từng dòng:
    `{"id", "answer", "citations": [{"resume_id", "page", "quote"}], "answerable": true|false}`.
- **Cấu hình, phụ thuộc & kiểm thử:**
  - Cập nhật `requirements.txt` (`sentence-transformers`, `faiss-cpu`), `.env.example`, và `src/config.py` (cấu hình thư mục index, model embedding, `RAG_TOP_K`, đường dẫn `job_description.md`).
  - Bổ sung bộ unit tests & integration tests cho chunker, indexer, query router, citation verifier và 2 lệnh CLI `index` / `ask`.

### Ngoài phạm vi (Out of Scope)
- Không chỉnh sửa bất kỳ tệp nào trong `assignments/` và `data/resumes/`.
- Không đọc thủ công nội dung 20 tệp CV gốc bằng agent trong giai đoạn lập kế hoạch.
- **Chưa triển khai tiền tố `/slash` override cho Query Router** ở Sprint 3 (ví dụ `/single-candidate`, `/comparison`, `/jd-fit`) — ghi chú sang Sprint 5 (`docs/PLAN.md`) như một cải tiến UX/routing tùy chọn cho người dùng HR.
- Chưa triển khai Hybrid Search (`BM25 + Dense`), Cross-Encoder Reranker, Fixed-size token chunking hay Vision LLM OCR — để dành cho các thí nghiệm đối chứng đơn biến ở Sprint 5 (Task 2).
- Chưa triển khai lệnh `python run.py eval --labels labels/ --output metrics.json` — thuộc Sprint 4 (`evaluation-suite`), nhưng cấu trúc hàm truy xuất của `src/rag/` sẽ được thiết kế sẵn để Sprint 4 gọi lại trực tiếp khi đo `Recall@K` và `MRR`.

## Capabilities

### New Capabilities
- `section-indexing`: Chia nhỏ văn bản CV từng trang theo mục nội dung (`section-based chunking`) bảo toàn `resume_id`, `page` (1-based), `section`, `raw_text`; nhúng vector local bằng `sentence-transformers` và lưu trữ chỉ mục `FAISS` kèm kho metadata hồ sơ ứng viên qua giao diện CLI bắt buộc `python run.py index --input <dir>`.
- `grounded-rag-qa`: Tự động định tuyến câu hỏi ngôn ngữ tự nhiên (`single_candidate`, `comparison`, `multi_candidate`, `jd_fit`), truy xuất ngữ cảnh kết hợp `data/job_description.md`, sinh câu trả lời JSON qua local LLM (`Ollama`) kèm hậu kiểm trích dẫn (`resume_id`, `page`, `quote`) và cơ chế từ chối (`answerable: false`) qua CLI bắt buộc `python run.py ask --questions <file.jsonl> --output <answers.jsonl>`.

### Modified Capabilities
- `resume-extraction`: Bổ sung yêu cầu lưu bản sao cache trích xuất nội bộ gắn mã băm `source_sha256` của tệp CV gốc khi chạy `extract`, giúp bước `index --input <dir>` sau đó tự động liên kết đúng hồ sơ JSON đã trích xuất trên cả tập dữ liệu cục bộ lẫn tập private test ẩn mà không phụ thuộc vào đường dẫn `--output` tùy ý của lệnh `extract`.

## Impact

- **Mã nguồn & cấu hình cập nhật / thêm mới:**
  - `run.py` (kết nối subcommand `index` và `ask`)
  - `src/config.py`, `.env.example`, `requirements.txt`
  - `src/ie/extractor.py` (ghi thêm cache IE gắn `source_sha256` tại `data/cache/extracted/`)
  - `src/rag/__init__.py`, `src/rag/chunker.py`, `src/rag/indexer.py`, `src/rag/router.py`, `src/rag/retriever.py`, `src/rag/generator.py`, `src/rag/verifier.py`, `src/rag/pipeline.py`
  - `tests/test_chunker.py`, `tests/test_router.py`, `tests/test_verifier.py`, `tests/test_rag_cli.py`
- **Phụ thuộc mới (100% local CPU-friendly):**
  - `sentence-transformers` (chạy model nhẹ `BAAI/bge-small-en-v1.5`, ~130MB, tốc độ nhúng nhanh trên CPU)
  - `faiss-cpu` (chỉ mục vector cục bộ lưu tệp phẳng, không cần database server)
- **Tương thích liền mạch với Sprint 4 & Sprint 5:**
  - Các chunks lưu nguyên `(resume_id, page)` khớp trực tiếp với trường `sources` trong `labels/qa_gold.jsonl` để Sprint 4 tính `Recall@K` và `MRR`.
  - Đầu ra JSONL của `run.py ask` khớp 100% schema bắt buộc để Sprint 4 chấm `answer correctness`, `citation accuracy` và `refusal rate`.
