# AI Usage Log

This document records the AI tools used to build this Resume Intelligence System, key workflows/prompts, and concrete cases where AI-generated output had errors that were caught and fixed through manual review.

## Tools Used
- **Antigravity (AI coding agent):** OpenSpec planning, scaffolding, implementation of parser/OCR/IE modules, unit tests, and verification scripts.
- **Web AI tools (Gemini):** Assisted in drafting initial gold labels (`labels/ie_gold.json`, `labels/qa_gold.jsonl`) using the templates in `labels/PROMPTS.md`, followed by manual verification against the source resumes.

## Case Where AI Was Wrong & How It Was Caught

### Issue: Interleaved 2-Column Text PDF & Noisy Raw OCR Output (Sprint 2, Task 2)
- **How it was caught:** After Task 2 generated companion human-readable previews (`data/cache/pages/<resume_id>.txt`), manual inspection immediately revealed two quality problems:
  1. **Two-column text PDF (`pdf_CV1_2col.txt`):** The initial AI-written `sort_blocks_reading_order()` in `src/parser/layout.py` interleaved left-column sidebar lines (`CONTACT`, `CORE SKILLS`) into the middle of right-column paragraphs (`PROFESSIONAL SUMMARY`, `KEY PROJECTS`).
  2. **Scanned PDF / Image OCR (`scan_CV1_1col.txt`, `img_CV1_2col.txt`):** Tesseract OCR at default `DPI=300` without contrast adjustment misread several characters and dates (e.g., `2016 → 2076`, `@gmail.com → wigmail.com`, `SQL → sal`, and corrupted phone digits `+84 OF? 402 319`).
- **Root cause & fixes applied:**
  1. **Fixed 2-column layout thresholds (`src/parser/layout.py`):** Inspecting real PyMuPDF block coordinates showed the resume used an asymmetric **~28% sidebar / ~68% main column** layout. The initial `_is_spanning()` heuristic (`x0 < 0.40W and x1 > 0.60W`) falsely classified every right-column paragraph as a full-width header/footer, forcing a 1-column fallback. Tightening `_is_spanning()` to `width >= 0.72 * page_width` and widening the gutter search range to `[0.22W, 0.78W]` resolved the issue.
  2. **Light OCR preprocessing (`src/parser/ocr.py`, `.env.example`, `src/config.py`):** Increased default `OCR_DPI` from `300` to `400` and added gentle `ImageOps.autocontrast(cutoff=0.5)` after alpha-to-white compositing.
- **Before vs. After (Observed):**
  - **`pdf_CV1_2col.txt`:** Went from broken interleaved text (`CONTACT` mixed inside `PROFESSIONAL SUMMARY`) to clean, natural reading order (entire left sidebar `NGUYEN TUAN ANH` → `CONTACT` → `CORE SKILLS` → `COMPETENCIES` → `EDUCATION` → `CERTIFICATIONS`, followed by intact right-column `PROFESSIONAL SUMMARY` → `KEY PROJECTS` → `PROFESSIONAL EXPERIENCE`).
  - **`scan_CV1_1col.txt`:** Recovered `@gmail.com` and cleaner technical words (`Kubernetes`, `operational`, `Spring MVC`, `experience`), while retaining realistic residual OCR digit errors as an honest Task 1 baseline for comparison against a local Vision LLM (e.g., `qwen2.5vl`) in Task 2.
