# Tasks

## 1. Cấu hình, Phụ thuộc & Đồng bộ Cache Trích xuất

- [x] 1.1 Bổ sung `sentence-transformers` và `faiss-cpu` vào `requirements.txt`, cài đặt vào `.venv`, và kiểm tra bằng lệnh `.\.venv\Scripts\python.exe -c "import faiss, sentence_transformers; print('OK')"` trả về mã thoát `0`.
- [x] 1.2 Mở rộng `Settings` trong `src/config.py` cùng `.env.example` với các biến `INDEX_DIR`, `EXTRACTED_CACHE_DIR`, `EMBEDDING_MODEL`, `JOB_DESCRIPTION_PATH`, `RAG_TOP_K`, và xác nhận toàn bộ test hiện có vẫn xanh qua `.\.venv\Scripts\python.exe -m pytest tests/`.
- [x] 1.3 Cập nhật `src/ie/extractor.py` để lưu thêm bản sao cache trích xuất gắn `source_sha256` vào `EXTRACTED_CACHE_DIR` khi trích xuất CV (kèm hàm đọc cache khớp mã băm), bổ sung unit test kiểm tra tái sử dụng và vô hiệu hóa cache khi nội dung tệp đổi, xác nhận bằng `.\.venv\Scripts\python.exe -m pytest tests/test_extractor.py`.

## 2. Section-Based Chunking & Local FAISS Indexing (`run.py index`)

- [x] 2.1 Triển khai `src/rag/chunker.py` tách `PageRecord` (`1-based`) thành các `SectionChunk(chunk_id, resume_id, page, section, raw_text)` bảo toàn ranh giới trang, chia đoạn phụ khi mục quá dài và hỗ trợ tổng hợp chunks từ bản ghi JSON đã trích xuất; viết `tests/test_chunker.py` và kiểm tra bằng `.\.venv\Scripts\python.exe -m pytest tests/test_chunker.py`.
- [x] 2.2 Triển khai bộ nhúng vector (`BAAI/bge-small-en-v1.5`, cho phép truyền mock embedder khi test) và trình lập chỉ mục `src/rag/indexer.py` lưu `vectors.faiss` + `store.json` (`chunks`, `pages`, `profiles`), xử lý đầy đủ cả thư mục CV gốc (có/không có IE JSON) lẫn thư mục chỉ chứa JSON trích xuất; viết `tests/test_indexer.py` và xác nhận bằng `.\.venv\Scripts\python.exe -m pytest tests/test_indexer.py`.
- [x] 2.3 Kết nối lệnh `python run.py index --input <dir>` trong `run.py`, bổ sung test CLI cho trường hợp thành công và thư mục lỗi/rỗng trong `tests/test_rag_cli.py`, xác nhận bằng `.\.venv\Scripts\python.exe -m pytest tests/test_rag_cli.py -k index`.

## 3. Lightweight Query Router & Context Retrieval

- [x] 3.1 Triển khai `src/rag/router.py` tự động nhận diện tên ứng viên / `resume_id` từ câu hỏi ngôn ngữ tự nhiên (kèm khớp mờ an toàn cho biến thể tên) và phân loại chính xác 4 chế độ `single_candidate`, `comparison`, `multi_candidate`, `jd_fit`; viết `tests/test_router.py` bao phủ các mẫu câu hỏi đại diện và xác nhận bằng `.\.venv\Scripts\python.exe -m pytest tests/test_router.py`.
- [x] 3.2 Triển khai `src/rag/retriever.py` thực thi chiến lược truy xuất theo từng intent (lọc cứng `resume_id` cho 1 ứng viên, lấy Top-$k$ cân bằng cho so sánh, truy xuất diện rộng kết hợp quét `profiles` cho đa ứng viên, và nạp `data/job_description.md` cho `jd_fit`) với đầu ra hàm truy xuất xếp hạng sẵn sàng cho Sprint 4 đo `Recall@K`/`MRR`; viết test trong `tests/test_retriever.py` và kiểm tra bằng `.\.venv\Scripts\python.exe -m pytest tests/test_retriever.py`.

## 4. Grounded Generation, Citation Verification & CLI `run.py ask`

- [x] 4.1 Triển khai `src/rag/verifier.py` kiểm chứng và chuẩn hóa phản hồi JSON từ LLM: xác nhận `resume_id` và `page` tồn tại, đối chiếu/hiệu chỉnh `quote` và `page` theo văn bản trang gốc, ép `citations = []` khi `answerable = false` và tự động hạ xuống từ chối khi thiếu trích dẫn hợp lệ; viết `tests/test_verifier.py` và kiểm tra bằng `.\.venv\Scripts\python.exe -m pytest tests/test_verifier.py`.
- [x] 4.2 Triển khai `src/rag/generator.py` và `src/rag/pipeline.py` kết nối bộ định tuyến, truy xuất, prompt `Ollama` JSON mode (`temperature=0`, retry nhẹ khi lỗi cú pháp JSON) và bộ hậu kiểm để xử lý danh sách câu hỏi JSONL; bổ sung unit test với mock `LLMClient` và xác nhận bằng `.\.venv\Scripts\python.exe -m pytest tests/test_rag_cli.py`.
- [x] 4.3 Kết nối lệnh `python run.py ask --questions <file.jsonl> --output <answers.jsonl>` trong `run.py`, kiểm tra hợp đồng tham số CLI và xử lý lỗi khi thiếu chỉ mục hoặc thiếu tệp câu hỏi qua `.\.venv\Scripts\python.exe -m pytest tests/test_rag_cli.py -k ask`.

## 5. Kiểm thử Tích hợp End-to-End trên Corpus Thực tế

- [x] 5.1 Chạy toàn bộ bộ unit test của dự án qua `.\.venv\Scripts\python.exe -m pytest -q` và xác nhận 100% test đều pass, đồng thời kiểm tra `git status` để chắc chắn `assignments/` và `data/resumes/` không bị chỉnh sửa.
- [x] 5.2 Chạy thực tế lệnh `.\.venv\Scripts\python.exe run.py index --input data/resumes` và xác nhận chỉ mục `data/index/vectors.faiss` cùng `data/index/store.json` được tạo thành công cho đủ 20 CV (tái sử dụng page cache & dữ liệu IE sẵn có).
- [x] 5.3 Chạy thực tế lệnh `.\.venv\Scripts\python.exe run.py ask --questions labels/qa_gold.jsonl --output outputs/answers.jsonl` với dịch vụ `Ollama` local và kiểm tra tự động mọi dòng trong `outputs/answers.jsonl` đều đúng schema `{"id", "answer", "citations": [{"resume_id", "page", "quote"}], "answerable": true|false}`, trích dẫn tồn tại thật và các câu unanswerable trả về `answerable: false`.

## Workflow follow-up

- Đối chiếu toàn bộ OpenSpec specs bằng `openspec validate "section-indexing-and-rag" --strict`.
- Archive change `section-indexing-and-rag` sau khi người dùng nghiệm thu kết quả thực thi Sprint 3.
