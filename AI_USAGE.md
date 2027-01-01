# AI Usage Log

This document records the AI tools used to build this Resume Intelligence System, key workflows/prompts, and concrete cases where AI/model output was wrong and how it was caught.

## Tools Used
- **Antigravity (AI coding agent):** OpenSpec planning, scaffolding, implementation of parser/OCR/IE/RAG/evaluation modules, experiment runners, unit tests, packaging, and documentation.
- **Web AI tools (Gemini):** Assisted in drafting initial gold labels (`labels/ie_gold.json`, `labels/qa_gold.jsonl`) using the templates in `labels/PROMPTS.md`, followed by manual verification against the source resumes.
- **Local runtime models (Ollama):** `llama3.2:latest` (IE & QA), `qwen2.5vl:3b` (Task 2 Vision OCR), and `qwen3-vl:2b` (initial Vision OCR trial, replaced after failure below).

## Key Prompt Categories
1. **Gold labeling prompts (`labels/PROMPTS.md`):** Strict no-hallucination schema extraction in batches of 3–4 resumes for `ie_gold.json`, plus QA generation covering single-candidate, multi-candidate, comparison, JD-fit, and unanswerable items.
2. **IE & QA runtime prompts (`src/ie/prompts.py`, `src/rag/generator.py`):** Structured JSON-only extraction validated against `resume.schema.json`, and grounded RAG prompts (`baseline` vs. shorter/stricter `v2`) requiring verbatim quotes and refusal when absent.
3. **OpenSpec planning & implementation prompts:** Scoped sprint proposals (`dataset-and-schema` → `submission-packaging-and-report`), unit test generation, and strict provenance checks requiring all report numbers to match `results/*.json`.

## Cases Where AI / Models Were Wrong & How They Were Caught

### 1. Interleaved 2-Column Text PDF & Noisy Raw OCR Output (Sprint 2, Task 2)
- **How it was caught:** After Task 2 generated companion human-readable previews (`data/cache/pages/<resume_id>.txt`), manual inspection immediately revealed two quality problems:
  1. **Two-column text PDF (`pdf_CV1_2col.txt`):** The initial AI-written `sort_blocks_reading_order()` in `src/parser/layout.py` interleaved left-column sidebar lines (`CONTACT`, `CORE SKILLS`) into the middle of right-column paragraphs (`PROFESSIONAL SUMMARY`, `KEY PROJECTS`).
  2. **Scanned PDF / Image OCR (`scan_CV1_1col.txt`, `img_CV1_2col.txt`):** Tesseract OCR at default `DPI=300` without contrast adjustment misread several characters and dates (e.g., `2016 → 2076`, `@gmail.com → wigmail.com`, `SQL → sal`, and corrupted phone digits `+84 OF? 402 319`).
- **Root cause & fixes applied:**
  1. **Fixed 2-column layout thresholds (`src/parser/layout.py`):** Inspecting real PyMuPDF block coordinates showed the resume used an asymmetric **~28% sidebar / ~68% main column** layout. The initial `_is_spanning()` heuristic (`x0 < 0.40W and x1 > 0.60W`) falsely classified every right-column paragraph as a full-width header/footer, forcing a 1-column fallback. Tightening `_is_spanning()` to `width >= 0.72 * page_width` and widening the gutter search range to `[0.22W, 0.78W]` resolved the issue.
  2. **Light OCR preprocessing (`src/parser/ocr.py`, `.env.example`, `src/config.py`):** Increased default `OCR_DPI` from `300` to `400` and added gentle `ImageOps.autocontrast(cutoff=0.5)` after alpha-to-white compositing.
- **Before vs. After (Observed):**
  - **`pdf_CV1_2col.txt`:** Went from broken interleaved text (`CONTACT` mixed inside `PROFESSIONAL SUMMARY`) to clean, natural reading order (entire left sidebar `NGUYEN TUAN ANH` → `CONTACT` → `CORE SKILLS` → `COMPETENCIES` → `EDUCATION` → `CERTIFICATIONS`, followed by intact right-column `PROFESSIONAL SUMMARY` → `KEY PROJECTS` → `PROFESSIONAL EXPERIENCE`).
  - **`scan_CV1_1col.txt`:** Recovered `@gmail.com` and cleaner technical words (`Kubernetes`, `operational`, `Spring MVC`, `experience`), while retaining realistic residual OCR digit errors as an honest Task 1 baseline for comparison against a local Vision LLM (`qwen2.5vl:3b`) in Task 2.

### 2. Vision Model `qwen3-vl:2b` Returned Empty Text (Sprint 5)
- **What went wrong:** During the initial Task 2 Vision OCR run, `qwen3-vl:2b` produced empty `raw_text: ""` responses on resume pages while taking several minutes per page on the 2 GB VRAM MX550.
- **How it was caught:** Page-level output inspection and OCR sanity checking immediately flagged blank extracted text before running full extraction/evaluation.
- **Resolution:** Switched `VISION_OCR_MODEL` to `qwen2.5vl:3b` for `exp1_vision_ocr` and `exp_combined` (which lifted overall IE F1 from `0.7537` to `0.8371`) and updated `.env.example` accordingly.

### 3. `llama3.2` Emitted Python List Literals in Multi-Candidate QA (`q08`, `q10`)
- **What went wrong:** On multi-candidate questions, `llama3.2:latest` intermittently returned stringified Python lists inside the `"answer"` field (recorded verbatim in `results/experiments/error_examples.json`):
  - `qa_q08` (baseline): `"['Le Van Hoang', 'NGUYEN TUAN ANH', 'Dang Minh Tuan']"` (also hallucinated `Dang Minh Tuan`).
  - `qa_q10` (`exp_combined`): `"['NGUYEN TUAN ANH', 'TRAN THI BICH THUY', 'LE VAN HOANG', 'NGUYEN THI KIM OANH', 'BUI THI NGOC TRAM', 'PHAM QUOC BAO', 'VO THI HONG NUNG']"`.
- **How it was caught:** Automated error extraction (`scripts/compare_experiments.py`) paired baseline and experiment predictions against `labels/qa_gold.jsonl` and surfaced low `token_f1` cases (`0.4000 → 0.2500` on `q08`, `0.3774 → 0.2553` on `q10`).
- **Takeaway:** Documented honestly in `REPORT.md` as a small-LLM formatting and precision limitation rather than hiding or post-editing model outputs.
