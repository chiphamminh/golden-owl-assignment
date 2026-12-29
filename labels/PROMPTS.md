# Web-AI Labeling Prompts (`labels/ie_gold.json` & `labels/qa_gold.jsonl`)

Hướng dẫn dùng AI web (ChatGPT / Claude / Gemini) để gán nhãn chuẩn nhanh, tiết kiệm token và vẫn giữ chất lượng đánh giá trung thực theo *AI tools policy* của đề bài.

> **Quan trọng:** Sau khi dán kết quả từ AI web vào file, luôn thực hiện **checklist rà soát thủ công** ở cuối tài liệu để đối chiếu lại với CV gốc.

---

## 1. Bảng ánh xạ 20 `resume_id` quy ước

Quy ước: dùng tên file duy nhất đã có sẵn prefix (`pdf_*`, `scan_*`, `img_*`); với thư mục con khác chưa có prefix thì ghép `<parent_folder>_<stem>` để tránh trùng tên.

| `resume_id` | Đường dẫn file | Loại | Layout | Gợi ý IE Gold (12 CV) |
| --- | --- | --- | --- | --- |
| `pdf_CV1_2col` | `data/resumes/pdf/pdf_CV1_2col.pdf` | Text PDF | 2-col | ✅ Chọn |
| `pdf_CV2_2col` | `data/resumes/pdf/pdf_CV2_2col.pdf` | Text PDF | 2-col | ✅ Chọn |
| `pdf_CV3_2col` | `data/resumes/pdf/pdf_CV3_2col.pdf` | Text PDF | 2-col | — |
| `pdf_CV4_2col` | `data/resumes/pdf/pdf_CV4_2col.pdf` | Text PDF | 2-col | — |
| `pdf_CV5_1col` | `data/resumes/pdf/pdf_CV5_1col.pdf` | Text PDF | 1-col | ✅ Chọn |
| `pdf_CV6_1col` | `data/resumes/pdf/pdf_CV6_1col.pdf` | Text PDF | 1-col | ✅ Chọn |
| `pdf_CV7_1col` | `data/resumes/pdf/pdf_CV7_1col.pdf` | Text PDF | 1-col | — |
| `pdf_CV8_1col` | `data/resumes/pdf/pdf_CV8_1col.pdf` | Text PDF | 1-col | — |
| `scan_CV1_1col` | `data/resumes/pdf_scanned/scan_CV1_1col.pdf` | Scanned PDF | 1-col | ✅ Chọn |
| `scan_CV2_1col` | `data/resumes/pdf_scanned/scan_CV2_1col.pdf` | Scanned PDF | 1-col | ✅ Chọn |
| `scan_CV3_1col` | `data/resumes/pdf_scanned/scan_CV3_1col.pdf` | Scanned PDF | 1-col | — |
| `scan_CV4_2col` | `data/resumes/pdf_scanned/scan_CV4_2col.pdf` | Scanned PDF | 2-col | ✅ Chọn |
| `scan_CV5_2col` | `data/resumes/pdf_scanned/scan_CV5_2col.pdf` | Scanned PDF | 2-col | ✅ Chọn |
| `scan_CV6_2col` | `data/resumes/pdf_scanned/scan_CV6_2col.pdf` | Scanned PDF | 2-col | — |
| `img_CV1_2col` | `data/resumes/img/img_CV1_2col.png` | Image (PNG) | 2-col | ✅ Chọn |
| `img_CV2_2col` | `data/resumes/img/img_CV2_2col.png` | Image (PNG) | 2-col | ✅ Chọn |
| `img_CV3_2col` | `data/resumes/img/img_CV3_2col.png` | Image (PNG) | 2-col | — |
| `img_CV4_1col` | `data/resumes/img/img_CV4_1col.png` | Image (PNG) | 1-col | ✅ Chọn |
| `img_CV5_1col` | `data/resumes/img/img_CV5_1col.png` | Image (PNG) | 1-col | ✅ Chọn |
| `img_CV6_1col` | `data/resumes/img/img_CV6_1col.png` | Image (PNG) | 1-col | — |

> **Gợi ý chia lô:** Đính kèm **3–4 CV mỗi lần** để AI web đọc kỹ, ít bỏ sót và không bịa thông tin.

---

## 2. Prompt 1 — Tạo `labels/ie_gold.json`

Đính kèm 3–4 file CV (trong danh sách 12 CV gợi ý ở trên) cùng prompt sau, thay `<LIST_OF_RESUME_IDS>` bằng `resume_id` tương ứng:

```text
You are creating strict ground-truth labels for a Resume Information Extraction benchmark.
Extract structured data from ONLY the attached resumes. Do NOT invent, infer, or guess any information not explicitly written in the resume.

Use these exact top-level keys in a single JSON object mapped by `resume_id`:
<LIST_OF_RESUME_IDS>

For each `resume_id`, output an object matching this EXACT schema (no extra keys allowed):
{
  "name": string or null,
  "email": string or null,
  "phone": string or null,
  "education": [
    {
      "degree": string or null,
      "institution": string or null,
      "start_date": string or null,
      "end_date": string or null,
      "gpa": string or null
    }
  ],
  "experience": [
    {
      "title": string or null,
      "company": string or null,
      "start_date": string or null,
      "end_date": string or null,
      "location": string or null,
      "highlights": [string]
    }
  ],
  "skills": [string],
  "projects": [
    {
      "name": string or null,
      "description": string or null,
      "technologies": [string],
      "url": string or null
    }
  ],
  "certifications": [
    {
      "name": string or null,
      "issuer": string or null,
      "date": string or null
    }
  ]
}

Rules:
1. Missing scalar fields -> null. Missing list fields -> []. Never put null for a list field.
2. Copy names, emails, phones, dates, companies, degrees, and skills faithfully as written in the resume.
3. For two-column or scanned/image resumes, carefully verify reading order so you do not mix text across columns.
4. Keep `skills` as a flat list of concise skill names (strings only).
5. Return ONLY valid JSON (no markdown commentary before or after).
```

Sau khi ghép các lô vào `labels/ie_gold.json`, chạy:

```bash
python scripts/validate_labels.py --check-ie
```

---

## 3. Prompt 2 — Tạo `labels/qa_gold.jsonl`

Đính kèm `data/job_description.md` cùng các CV bạn muốn dùng để tạo câu hỏi (nên dùng ít nhất 12 CV đã gán nhãn IE hoặc toàn bộ 20 CV theo lô), rồi dán prompt sau:

```text
You are creating a ground-truth QA evaluation dataset in JSONL format for a Resume RAG benchmark.
Use ONLY the attached resumes and `data/job_description.md` (Senior Backend Developer).

Output EXACTLY 20 JSON lines (one JSON object per line, NO markdown fences, NO blank lines), distributed as follows:
- 7 questions with "type": "single_candidate" (facts from one specific resume, referencing the candidate by name or resume_id)
- 4 questions with "type": "multi_candidate" (listing or aggregating across multiple resumes, e.g. who knows a specific technology or has a degree/certification)
- 3 questions with "type": "comparison" (comparing 2 specific candidates on experience, tech stack, education, or certifications)
- 3 questions with "type": "jd_fit" (evaluating or ranking candidates against the attached Senior Backend Developer job_description.md)
- 3 questions with "type": "unanswerable" ("answerable": false, information truly ABSENT from every attached resume, e.g. expected salary, passport number, home street address, or a rare credential none of the candidates hold)

Each line MUST follow this exact JSON schema:
{"id": "q01", "type": "single_candidate", "question": "...", "expected_answer": "...", "answerable": true, "sources": [{"resume_id": "pdf_CV1_2col", "page": 1}]}

Rules:
1. Use ONLY these exact `resume_id` values in `sources`:
   pdf_CV1_2col, pdf_CV2_2col, pdf_CV3_2col, pdf_CV4_2col, pdf_CV5_1col, pdf_CV6_1col, pdf_CV7_1col, pdf_CV8_1col,
   scan_CV1_1col, scan_CV2_1col, scan_CV3_1col, scan_CV4_2col, scan_CV5_2col, scan_CV6_2col,
   img_CV1_2col, img_CV2_2col, img_CV3_2col, img_CV4_1col, img_CV5_1col, img_CV6_1col
2. `page` MUST be a 1-based integer (1, 2, ...). Single-page images always have `"page": 1`.
3. For `"answerable": false`, set `"type": "unanswerable"`, `"sources": []`, and write an expected_answer stating that the information is not present in the resumes.
4. Make `expected_answer` concise, factual, and grounded directly in the resume text.
5. Make sure `single_candidate` and `comparison` questions name the candidate clearly (and optionally mention `resume_id` if two resumes look similar).
6. Output ONLY raw JSONL lines (q01..20).
```

Sau khi lưu vào `labels/qa_gold.jsonl`, chạy:

```bash
python scripts/validate_labels.py --check-qa
```

---

## 4. Checklist rà soát thủ công (bắt buộc)

Trước khi chốt `labels/ie_gold.json` và `labels/qa_gold.jsonl`:

- [ ] **Contact & Tên (`ie_gold.json`)**: kiểm tra từng CV xem `name`, `email`, `phone` có bị AI đọc nhầm ký tự (đặc biệt trên CV scan/ảnh: `0`/`O`, `1`/`l`, `.`/`-`) hay không.
- [ ] **Ngày tháng & cột (`ie_gold.json`)**: kiểm tra `experience` / `education` của CV 2 cột không bị trộn công ty này với mô tả công ty khác.
- [ ] **Giá trị thiếu (`ie_gold.json`)**: trường không có trong CV phải là `null` (scalar) hoặc `[]` (list), không tự suy đoán.
- [ ] **Độ chính xác `page` & `resume_id` (`qa_gold.jsonl`)**: mở lại ít nhất 5–10 câu (đặc biệt CV nhiều trang) để xác nhận đúng `resume_id` và số trang 1-based.
- [ ] **Câu `unanswerable` (`qa_gold.jsonl`)**: xác nhận chắc chắn không có CV nào trong toàn bộ 20 file chứa thông tin đó (sẽ kiểm chứng thêm bằng tìm kiếm toàn văn sau Sprint 2).
- [ ] Chạy toàn bộ validator:
  ```bash
  python scripts/validate_labels.py
  ```
