# Design

## Context

Xem `proposal.md`. Hiện trạng đã quan sát:
- `run.py` có `_cmd_not_implemented` cho `eval`; `src/eval/` chưa tồn tại.
- `rank_chunks_for_eval(loaded_index, embedder, question, top_k)` ở `src/rag/retriever.py` trả danh sách chunk có `chunk.resume_id`, `chunk.page`; `load_index` và `SentenceTransformerEmbedder` ở `src/rag/indexer.py`; `LoadedIndex.get_page_text` dùng để verify quote.
- `ie_gold.json`: dict `resume_id -> object` theo schema (12 resume). `qa_gold.jsonl`: 20 dòng `{id, type, question, expected_answer, answerable, sources:[{resume_id,page}]}`.
- Eval retrieval phải embed câu hỏi bằng model local (`bge-small`); không cần LLM/Ollama.

## Goals / Non-Goals

**Goals:** metric deterministic, thuần Python, hàm thuần dễ unit test; một lệnh tái lập mọi số.
**Non-Goals:** LLM-judge, tối ưu retrieval, thay đổi pipeline `extract/index/ask`.

## Decisions

1. **Cấu trúc module** (`src/eval/`): `normalize.py` (chuẩn hoá, token-F1), `ie_metrics.py`, `rag_metrics.py`, `runner.py` (đọc file, gọi metric, ghi JSON). Metric là hàm thuần nhận dict/list, I/O chỉ nằm ở `runner.py`.
2. **Phân loại field IE theo tên field** (bảng tĩnh):
   - exact: `email`, `phone`, `start_date`, `end_date`, `date`, `gpa`.
   - token-F1: `name`, `title`, `company`, `location`, `degree`, `institution`, `description`, `issuer`, và `name` trong project/certification.
   - mảng chuỗi (`skills`, `highlights`): ghép phần tử.
   - mảng object (`education`, `experience`, `projects`, `certifications`): ghép phần tử rồi chấm từng field con.
3. **Chuẩn hoá**: lowercase, NFKC, bỏ dấu câu thừa/khoảng trắng; phone chỉ giữ chữ số và `+`; date/GPA bỏ khoảng trắng, đồng nhất dấu phân cách. Token-F1 tính trên multiset token.
4. **Công thức IE (micro)**: mỗi đơn vị gold (field vô hướng hoặc phần tử mảng) nhận điểm `s ∈ [0,1]` (exact = 0/1, text = token-F1). `Recall = Σs / N_gold`. `Precision = Σs / N_pred`, trong đó `N_pred` đếm đơn vị dự đoán chỉ trong các field có trong gold (field vô hướng non-null, phần tử mảng). `F1 = 2PR/(P+R)`. Field thiếu/null/rỗng ở prediction: s = 0. Resume không có gold bị bỏ qua và ghi coverage.
   - Ghép phần tử mảng: greedy one-to-one theo similarity giảm dần (với object: trung bình điểm các field con); phần tử gold không ghép được có s = 0, phần tử dự đoán dư làm tăng `N_pred`.
   - Lý do chọn greedy thay vì Hungarian: không thêm dependency, đủ chính xác cho mảng ≤ vài chục phần tử.
5. **Retrieval**: gọi `rank_chunks_for_eval(top_k=10)`, gộp chunk theo cặp `(resume_id, page)` giữ thứ tự xuất hiện đầu tiên, rồi tính Recall@{1,3,5,10} và MRR. Chỉ câu answerable. Lưu ý: bộ truy xuất đa ứng viên có thể trả > 10 chunk; cắt theo thứ tự sau khi gộp, và ghi chú điều này trong `formulas`.
6. **QA**:
   - Correctness: token-F1(answer, expected_answer) ≥ **0.5** là đúng (ngưỡng hằng số trong `runner`, ghi vào output); báo thêm `mean_token_f1`. Câu unanswerable không vào correctness.
   - Citation accuracy = (#citation hợp lệ)/(#citation của câu answerable). Hợp lệ = `(resume_id, page)` thuộc gold sources **và** quote (chuẩn hoá) là substring của `get_page_text`.
   - Refusal rate = #(gold false ∧ pred false)/#gold false; `false_refusal_rate` = #(gold true ∧ pred false)/#gold true.
   - Dòng answer thiếu → coi là sai/không citation.
7. **Output**: `metrics.json` gồm `ie`, `retrieval`, `qa`, `config` (K, ngưỡng, embedding model), `coverage`, `formulas`. Snapshot baseline: `run.py eval` thêm tuỳ chọn không bắt buộc `--snapshot results/baseline_metrics.json` (không đổi flag bắt buộc); cùng nội dung `metrics.json`, cùng lần chạy.
8. **CLI**: thay stub bằng `_cmd_eval`, lỗi thiếu file in ra stderr, trả mã 1.

## Risks / Trade-offs

- [Gold IE chỉ 12/20 resume] → báo coverage minh bạch; không bịa điểm cho 8 resume còn lại.
- [Token-F1 ≥ 0.5 có thể chấm sai câu đúng nhưng diễn đạt khác] → báo thêm `mean_token_f1`, ghi limitation trong REPORT.
- [Gold viết hoa/khác định dạng so với extracted, vd. name "NGUYEN TUAN ANH"] → chuẩn hoá lowercase trước khi so.
- [Greedy matching không tối ưu tuyệt đối] → nhất quán và deterministic; ghi chú công thức.
- [Gold do AI web hỗ trợ gán nhãn, có thể sai] → ngoài phạm vi sprint; ghi trong limitations.
- [Chạy retrieval load model embedding, chậm lần đầu] → chỉ 20 câu, chấp nhận được.

## Migration Plan

Thuần additive: thêm `src/eval/`, thay stub `eval`. Rollback = revert các file mới và subcommand. Không đổi artifact cũ.
