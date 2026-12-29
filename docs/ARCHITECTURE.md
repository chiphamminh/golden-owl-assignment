# Resume Intelligence System — Architecture Overview

This document captures the high-level architecture, local tech stack, mandatory contracts, and planned OpenSpec roadmap for `assignments/01-resume-intelligence` (v1.0).

## 1. Scope & Guiding Principles

- **Language scope**: English-only resumes.
- **Execution mode**: 100% local stack by default (no paid API required). Model and runtime settings are configured via `.env` (documented in `.env.example`).
- **Task 1 baseline choice**: **Section-based chunking** is enabled from Task 1 (preserving `resume_id`, `page`, `section`, and raw text for verifiable citations).
- **Reproducibility first**: Every metric reported in `REPORT.md` must be reproducible via `python run.py eval --labels labels/ --output metrics.json`.
- **Assignment folder**: Keep `assignments/` untouched as reference.

## 2. Two-Flow Architecture

### Flow 1 — Offline / Ingestion (`extract` + `index`)

```text
Input files (Text PDF / Scanned PDF / JPG / PNG)
   │
   ▼
[1. Document Parser]
   - Text PDF  -> PyMuPDF (fitz) with layout/reading-order sorting & page numbers
   - Scan/Img  -> OCR fallback (EasyOCR / Tesseract) per page
   - Output    -> page-level raw text + metadata (resume_id, page, source_type)
   │
   ├──► [2. Information Extraction]  (`run.py extract`)
   │       - Local LLM (Ollama) + structured JSON prompt
   │       - Validate against `resume.schema.json`
   │       - Output: `<output>/<resume_id>.json`
   │
   └──► [3. Section-based Chunking & Indexing]  (`run.py index`)
           - Split raw page text by resume sections (Summary, Experience,
             Education, Skills, Projects, Certifications, etc.)
           - Attach metadata: `resume_id`, `page`, `section`, exact chunk text
           - Incorporate normalized extracted JSON fields
           - Embed with local `sentence-transformers` -> store in FAISS + metadata store
```

### Flow 2 — Online / Querying (`ask`)

```text
Questions JSONL (`id`, `question`)
   │
   ▼
[1. Lightweight Query Router]
   - Single-candidate  -> filter by `resume_id`
   - Comparison        -> retrieve Top-K per referenced candidate
   - Multi-candidate / JD-fit -> cross-candidate retrieval + structured JSON lookup
   │
   ▼
[2. Retrieval]
   - Baseline (Task 1): Dense vector search (FAISS) over section chunks
   - Task 2 options: Hybrid (Dense + BM25), Reranker, OCR vs Vision LLM
   │
   ▼
[3. Grounded Generation]
   - Local LLM (Ollama) given only retrieved chunks (+ `job_description.md` when needed)
   - Enforces JSON output: `answer`, `citations: [{resume_id, page, quote}]`, `answerable`
   - Post-check verifies citations/refusal threshold
   │
   ▼
Output JSONL (`<answers.jsonl>`)
```

## 3. Mandatory CLI Interface

```bash
# 1. Extract: one JSON file per resume, valid against resume.schema.json
python run.py extract --input <dir> --output <dir>

# 2. Index the extracted + raw documents
python run.py index --input <dir>

# 3. Answer questions: one JSON line per question
python run.py ask --questions <file.jsonl> --output <answers.jsonl>

# 4. Reproduce every metric from labels
python run.py eval --labels labels/ --output metrics.json
```

**Output line schema for `ask`:**

```json
{"id": "q01", "answer": "...", "citations": [{"resume_id": "cv_01", "page": 1, "quote": "..."}], "answerable": true}
```

**Required top-level keys in `resume.schema.json`:**
`name`, `email`, `phone`, `education`, `experience`, `skills`, `projects`, `certifications` (the last five are lists; missing values are `null` or `[]`).

## 4. Planned Local Tech Stack

| Layer | Task 1 Baseline | Task 2 Candidates (one change at a time) |
| --- | --- | --- |
| CLI & Schema | Python 3.11+, `argparse`/`typer`, `pydantic`, `jsonschema` | — |
| PDF Parsing | `PyMuPDF` (`fitz`) | `pdfplumber` / block-order tuning |
| OCR (Scan/Img) | `Tesseract` or `EasyOCR` | Local Vision LLM (e.g. `qwen2.5vl:3b`) |
| LLM (IE + RAG) | Ollama (`qwen2.5:3b` or `qwen2.5:7b`, configurable via `.env`) | Model size / prompt comparison |
| Chunking | **Section-based chunking** | Fixed-size token chunking (ablation comparison) |
| Embeddings | `sentence-transformers` (`BAAI/bge-small-en-v1.5`) | `BAAI/bge-base-en-v1.5` |
| Vector / Index | `FAISS` (local file) + JSON metadata | + `rank-bm25` (Hybrid RRF) |
| Reranking | None | `BAAI/bge-reranker-base` or `ms-marco-MiniLM-L-6-v2` |
| Evaluation | Deterministic Python metrics (IE P/R/F1, Recall@K, MRR, QA correctness, citation accuracy, refusal rate) | Optional LLM-as-judge validated on ≥ 10 manual items |

## 5. Planned Repository Layout

```text
ai-intern-assignment/
├── assignments/                  # Original assignment instructions (unchanged)
├── docs/
│   └── ARCHITECTURE.md           # This overview
├── openspec/                     # OpenSpec config, specs, and changes
├── data/
│   ├── resumes/                  # >= 20 English resumes (text PDF, scan PDF, JPG/PNG)
│   └── job_description.md        # Target role for JD-fit questions
├── labels/
│   ├── ie_gold.json              # Ground truth for >= 10 resumes
│   └── qa_gold.jsonl             # >= 20 Q&A items (>= 3 unanswerable)
├── src/
│   ├── parser/                   # PDF text extraction + OCR fallback
│   ├── ie/                       # LLM extraction + schema validation
│   ├── rag/                      # Section chunking, indexing, retrieval, router, generation
│   └── eval/                     # IE, Retrieval, QA evaluation metrics
├── run.py                        # Mandatory CLI entry point
├── resume.schema.json            # Full JSON Schema for extracted resumes
├── requirements.txt
├── Dockerfile
├── .env.example
├── README.md                     # Submission setup & execution guide
├── REPORT.md                     # Max 4 pages: architecture, results, Task 2, error analysis
└── AI_USAGE.md                   # Optional bonus
```

## 6. OpenSpec Roadmap (Proposed Changes)

1. **`dataset-and-schema`**: Define `resume.schema.json`, `data/job_description.md`, collect/generate ≥ 20 diverse English resumes, and create `labels/ie_gold.json` + `labels/qa_gold.jsonl`.
2. **`ingestion-and-extraction`**: Implement document parser (text PDF + OCR fallback), LLM-based IE, schema validation, and `python run.py extract`.
3. **`section-indexing-and-rag`**: Implement section-based chunking, FAISS indexing (`python run.py index`), lightweight query router, grounded generation with citations & refusal (`python run.py ask`).
4. **`evaluation-suite`**: Implement `python run.py eval` computing IE P/R/F1, Retrieval Recall@K & MRR, QA correctness, citation accuracy, and refusal rate.
5. **`task2-experiments`**: Identify weakest Task 1 metric and run ≥ 2 single-variable controlled ablations (e.g., Hybrid BM25+Dense, Reranker, OCR vs Vision LLM, or Section vs Fixed chunking) with cost/latency table.
6. **`packaging-and-report`**: Finalize `Dockerfile`, `.env.example`, `README.md`, `REPORT.md` (≤ 4 pages, ≥ 5 failure examples), and optional `AI_USAGE.md`.
