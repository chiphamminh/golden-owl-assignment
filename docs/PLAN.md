# Implementation Plan (3-Day Sprint Roadmap)

**Deadline:** 2027-01-01 11:00 AM (`+07:00`)  
**Architecture reference:** [docs/ARCHITECTURE.md](ARCHITECTURE.md)  
**Workflow:** For each sprint, run `/openspec-propose <change-name>` using the scope below, implement with `/openspec-apply-change`, verify, then `/openspec-archive-change`.

---

## Sprint 0 — Foundation & Setup *(Done)*
- **Status:** Complete
- **Deliverables:**
  - OpenSpec initialized for Antigravity (`openspec/config.yaml`, `.agents/skills/`).
  - High-level architecture & local stack documented in `docs/ARCHITECTURE.md`.
  - Git remote switched to your own GitHub/GitLab repository.

---

## Sprint 1 — Dataset & Schema
- **Target:** Day 1 (afternoon) — ~3–4 hours
- **OpenSpec change:** `dataset-and-schema`
- **Scope:**
  - Define `resume.schema.json` (8 required top-level keys: `name`, `email`, `phone`, `education`, `experience`, `skills`, `projects`, `certifications`).
  - Write `data/job_description.md` (target role for JD-fit questions).
  - Collect or generate **≥ 20 English resumes** (public/synthetic only) covering:
    - Text PDFs, scanned PDFs, JPG/PNG images.
    - Single-column, multi-column, and designed layouts.
  - Create `labels/ie_gold.json` for **≥ 10 resumes**.
  - Create `labels/qa_gold.jsonl` with **≥ 20 questions** (single-candidate, multi-candidate, comparison, JD-fit, and **≥ 3 unanswerable**).
- **Done criteria:** Every resume is synthetic/consented; gold labels cover the required counts and validate cleanly against `resume.schema.json`.

---

## Sprint 2 — Ingestion & Information Extraction
- **Target:** Day 1 (evening) / Day 2 (morning) — ~4–5 hours
- **OpenSpec change:** `ingestion-and-extraction`
- **Scope:**
  - Project scaffold: `run.py`, `requirements.txt`, `.env.example`, `src/parser/`, `src/ie/`.
  - Document parser: `PyMuPDF` (`fitz`) with reading-order sorting for text PDFs + OCR fallback (`EasyOCR` / `Tesseract`) for scanned PDFs and images.
  - Page-level cache/intermediate output (`resume_id`, `page`, raw text, source type).
  - Local LLM (Ollama) extraction producing JSON validated against `resume.schema.json`.
  - Wire up `python run.py extract --input <dir> --output <dir>`.
- **Done criteria:** Running `extract` on the full `data/resumes/` folder produces one schema-valid `.json` per resume, handling all 3 input formats.

---

## Sprint 3 — Section-Based Indexing & RAG Chatbot
- **Target:** Day 2 (afternoon) — ~4–5 hours
- **OpenSpec change:** `section-indexing-and-rag`
- **Scope:**
  - **Section-based chunking** (used from Task 1 baseline) preserving `resume_id`, `page`, `section`, and raw chunk text.
  - Local embedding (`BAAI/bge-small-en-v1.5`) + `FAISS` index + metadata store (incorporating normalized extracted JSON fields).
  - Wire up `python run.py index --input <dir>` (supports raw files, extracted JSONs, or both).
  - Lightweight query router (single-candidate, comparison, multi-candidate / JD-fit).
  - Grounded generation via Ollama returning `{"id", "answer", "citations": [{"resume_id", "page", "quote"}], "answerable": true|false}`.
  - Wire up `python run.py ask --questions <file.jsonl> --output <answers.jsonl>`.
- **Done criteria:** `index` and `ask` run end-to-end; citations reference real `resume_id`/`page`/`quote`; unanswerable questions return `answerable: false`.

---

## Sprint 4 — Evaluation Suite (Task 1 Baseline) — DONE
- **Target:** Day 2 (evening) — ~2–3 hours
- **OpenSpec change:** `evaluation-suite`
- **Scope:**
  - Implemented `src/eval/` (`normalize.py`, `ie_metrics.py`, `rag_metrics.py`, `runner.py`) and wired up `python run.py eval --labels labels/ --output metrics.json` (plus optional `--snapshot`).
  - Computed deterministic metrics (`54 passed` unit tests):
    - **IE (12/20 resumes scored):** `P=0.8093`, `R=0.7052`, `F1=0.7537` (weakest: `experience F1=0.6969`, `email F1=0.7000`, `projects F1=0.7494`, `skills F1=0.7544`).
    - **Retrieval (17 answerable):** `Recall@1=0.6373`, `Recall@3=0.8529`, `Recall@5=0.9118`, `Recall@10=1.0000`, `MRR=0.9202`.
    - **QA (20 questions):** `correctness=0.5294` (9/17, `mean_token_f1=0.5294`), `citation_accuracy=0.8125` (26/32), `refusal_rate=0.6667` (2/3), `false_refusal_rate=0.0588` (1/17).
  - Documented exact formulas and baseline snapshot in `results/baseline_metrics.json` (identical to `metrics.json`).
  - **Weakest components for Sprint 5 (Task 2):**
    1. **QA correctness (`0.5294`)** and **refusal rate (`0.6667`, 2/3)** — generation/prompting/grounding quality (note: token-F1 ≥ 0.5 also penalizes concise paraphrases; inspect real failures in Sprint 5).
    2. **IE `experience` (`F1=0.6969`, `R=0.6308`) and `email` (`0.7000`, 7/10)** — extraction recall and Tesseract OCR errors on scanned/image resumes.
    3. **Retrieval `Recall@1` (`0.6373`)** — room for Hybrid BM25+Dense or reranker, even though `Recall@10=1.0`.
- **Done criteria:** Single command `python run.py eval --labels labels/ --output metrics.json` reproduces all reported Task 1 numbers cleanly.

---

## Sprint 5 — Improvement Experiments (Task 2 Bonus)
- **Target:** Day 3 (morning / early afternoon) — ~3–4 hours
- **OpenSpec change:** `task2-experiments`
- **Scope:**
  - Identify the **weakest component** from Sprint 4 baseline metrics with numbers.
  - Run **≥ 2 controlled single-variable experiments** against the same baseline, e.g.:
    - Hybrid search (Dense + BM25 RRF) vs Dense only.
    - Reranker (`bge-reranker-base` / `ms-marco-MiniLM-L-6-v2`) vs no reranker.
    - Local Vision LLM vs OCR on scanned PDFs/images.
    - Section-based vs fixed-size token chunking (ablation).
  - Record before/after table including **metrics, latency, and cost**.
  - Collect **≥ 5 concrete failure examples** for error analysis.
  - **Key experiment planned (from Task 1 observation):** Keep **Tesseract OCR** as the honest Task 1 baseline (measurable errors on `pdf_scanned/` & `img/`, e.g., misread phone/email/years like `2016 → 2076`), record those numbers in Sprint 4, then switch to a **local Vision LLM (e.g. `qwen2.5vl`)** in Task 2 to produce a strong Before/After table for `REPORT.md`.
  - **Optional HR UX / Query Router enhancement (deferred from Sprint 3):** Add explicit `/slash` command intent overrides (e.g., `/single-candidate`, `/comparison`, `/multi-candidate`, `/jd-fit`) on top of the automatic natural-language query router so trained HR users can deterministically lock query intent when desired (while keeping natural-language auto-routing as default for automated JSONL evaluation).
- **Done criteria:** Reproducible experiment scripts/flags and a clean before/after comparison table explaining why each change helped or did not.

---

## Sprint 6 — Packaging, Report & Final Verification
- **Target:** Day 3 (late afternoon / evening) — ~3 hours (submit before 2027-01-01 11:00 AM)
- **OpenSpec change:** `packaging-and-report`
- **Scope:**
  - Finalize `Dockerfile` (or one-command setup) and `.env.example`.
  - Write submission `README.md` (setup, exact run commands, models used, expected cost = \$0 local).
  - Write `REPORT.md` (≤ 4 pages): architecture, choices & trade-offs, dataset collection/labeling, Task 1 metrics, Task 2 table, error analysis (≥ 5 failure examples), limitations.
  - Write `AI_USAGE.md` (optional bonus: tools used, key prompts, 1 real case where AI was wrong and how you caught it).
  - Clean-environment smoke test running all 4 CLI commands (`extract`, `index`, `ask`, `eval`).
- **Done criteria:** Fresh clone / container runs all 4 mandatory commands cleanly, repo is accessible to reviewers, and submission email is sent before deadline.
