# Resume Intelligence System

100% local, zero-cost (**`$0.00`**) Resume Intelligence System built for the GoldenOwl AI Intern Assignment (`v1.0`). It parses **text PDFs, scanned PDFs, and images (PNG/JPG)**, extracts schema-validated structured JSON (`resume.schema.json`), indexes section-level chunks into a local FAISS vector store, answers grounded single-candidate / multi-candidate / comparison / JD-fit questions with verifiable citations and refusal behavior, and reproduces every reported metric via one command.

> See [REPORT.md](REPORT.md) for architecture, evaluation methodology, Task 1 & Task 2 results, error analysis, and limitations. See [AI_USAGE.md](AI_USAGE.md) for AI tool usage and observed model/AI failure cases.

---

## 1. Repository Layout

- `run.py` — mandatory CLI entrypoint (`extract`, `index`, `ask`, `eval`).
- `src/` — modular pipeline (`parser/`, `ie/`, `rag/`, `eval/`, `config.py`).
- `resume.schema.json` — JSON Schema contract for extracted resumes.
- `data/resumes/` — 20 synthetic/public English resumes (`8` `pdf/`, `6` `pdf_scanned/`, `6` `img/`).
- `data/job_description.md` — target Senior Backend Developer JD.
- `data/index/` — pre-built FAISS index (`vectors.faiss`, `store.json`) for reproducible `eval`.
- `labels/` — `ie_gold.json` (`12/20` resumes), `qa_gold.jsonl` (`20` questions: `17` answerable, `3` unanswerable), `PROMPTS.md`.
- `outputs/extracted/` & `outputs/answers.jsonl` — frozen Task 1 baseline outputs used by `run.py eval`.
- `results/` — verified `baseline_metrics.json` and Task 2 ablation snapshots (`results/experiments/`).
- `scripts/` — `validate_labels.py`, `run_experiment.py`, `compare_experiments.py`.
- `tests/` — unit test suite (`pytest`).

---

## 2. Models & Cost

All models run locally — **total processing cost is `$0.00`** (no paid API keys required).

| Component | Default (Task 1 Baseline) | Optional Task 2 Variant |
| --- | --- | --- |
| Text PDF parsing | `PyMuPDF` (`fitz`) + 2-column layout sorter | — |
| OCR (scan/image) | `Tesseract OCR` (`OCR_DPI=400`, CPU-friendly) | `qwen2.5vl:3b` via Ollama (`OCR_BACKEND=vision`, GPU ≥ 6 GB VRAM recommended) |
| IE & RAG LLM | `llama3.2:latest` via Ollama (`OLLAMA_MODEL`) | Configurable via `.env` |
| Embeddings | `BAAI/bge-small-en-v1.5` (`sentence-transformers`) | — |
| Vector store | `faiss-cpu` + JSON metadata store | + pure-Python Okapi BM25 with RRF (`RETRIEVAL_MODE=hybrid`) |

---

## 3. Setup

### Option A — Local Python Setup

**Prerequisites:** Python `3.10+`, [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) on `PATH` (or set `TESSERACT_CMD` in `.env`), and [Ollama](https://ollama.com/) running locally for `extract` and `ask`.

```bash
# 1. Create and activate virtual environment
python -m venv .venv
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# Linux / macOS:
source .venv/bin/activate

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Configure environment (defaults already match reported runs)
cp .env.example .env

# 4. Pull local Ollama model(s)
ollama pull llama3.2
# Optional — only if enabling Vision OCR (GPU >= 6 GB VRAM recommended):
# ollama pull qwen2.5vl:3b
```

> **Note:** On a fresh clone, you can run `python run.py eval --labels labels/ --output metrics.json` immediately **without** Ollama or Tesseract because the baseline artifacts (`outputs/extracted/`, `outputs/answers.jsonl`, `data/index/`) are included.

### Option B — Docker Setup

The `Dockerfile` installs `python:3.10-slim`, `tesseract-ocr`, and `requirements.txt`. Ollama and multi-GB model weights are **not** bundled into the image; point `OLLAMA_BASE_URL` to your host Ollama server.

```bash
# Build image
docker build -t resume-intel .

# Reproduce evaluation metrics inside the container (no Ollama required)
docker run --rm resume-intel python run.py eval --labels labels/ --output metrics.json

# Run extraction/indexing/QA against host Ollama
docker run --rm --env-file .env \
  -e OLLAMA_BASE_URL=http://host.docker.internal:11434 \
  -v "$(pwd)/data:/app/data" \
  -v "$(pwd)/outputs:/app/outputs" \
  resume-intel python run.py extract --input data/resumes --output outputs/extracted
```

---

## 4. Environment Configuration (`.env.example`)

Copy `.env.example` to `.env` to override defaults:

| Variable | Default | Purpose |
| --- | --- | --- |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Local Ollama endpoint |
| `OLLAMA_MODEL` | `llama3.2:latest` | LLM used for IE and QA |
| `OLLAMA_TIMEOUT` | `180` | Per-request timeout (seconds) |
| `TESSERACT_CMD` | *(auto-detect)* | Explicit path to `tesseract` binary if not on `PATH` |
| `OCR_MIN_CHARS_PER_PAGE` | `40` | Sparse-text threshold triggering OCR fallback on PDFs |
| `OCR_DPI` | `400` | Rasterization DPI for Tesseract OCR |
| `EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | Local dense embedding model |
| `RAG_TOP_K` | `5` | Retrieved chunks per query |
| `OCR_BACKEND` | `tesseract` | Task 2 switch: `tesseract` (CPU-friendly) \| `vision` |
| `VISION_OCR_MODEL` | `qwen2.5vl:3b` | Ollama VLM when `OCR_BACKEND=vision` (GPU ≥ 6 GB VRAM recommended) |
| `RETRIEVAL_MODE` | `dense` | Task 2 switch: `dense` \| `hybrid` (Dense + BM25 RRF) |
| `QA_PROMPT_MODE` | `baseline` | Task 2 switch: `baseline` \| `v2` |
| `STRICT_TERM_FILTER` | `0` | Task 2 switch: `0` \| `1` (strict multi-candidate term filter) |
| `HF_HUB_OFFLINE` | *(unset)* | Set `1` after caching `bge-small-en-v1.5` to avoid offline network retries |

> **Default safety:** `OCR_BACKEND` stays `tesseract` by default so CPU-only or low-VRAM machines do not stall on Vision OCR.

---

## 5. Mandatory CLI Commands

```bash
# 1. Extract structured JSON matching resume.schema.json
python run.py extract --input data/resumes --output outputs/extracted

# 2. Index extracted JSON + raw page text into local FAISS store
python run.py index --input data/resumes

# 3. Answer questions in JSONL format with grounded citations
python run.py ask --questions labels/qa_gold.jsonl --output outputs/answers.jsonl

# 4. Reproduce every reported metric from gold labels
python run.py eval --labels labels/ --output metrics.json
```

Each line in `<answers.jsonl>` follows:
`{"id": "q01", "answer": "...", "citations": [{"resume_id": "...", "page": 1, "quote": "..."}], "answerable": true}`

---

## 6. Reproducing Evaluation & Task 2 Experiments

### Reproduce Baseline Metrics (Fast, Offline)

```bash
python run.py eval --labels labels/ --output metrics.json
```

`metrics.json` reproduces `results/baseline_metrics.json` exactly (IE `F1=0.7537`, Retrieval `R@5=0.9118` / `MRR=0.9202`, QA `correctness=0.5294`, `citation_accuracy=0.8125`, `refusal_rate=0.6667`, `false_refusal_rate=0.0588`).

### Reproduce Task 2 Ablations

Task 2 experiments run in isolated namespaces (`data/experiments/`, `outputs/experiments/`, `results/experiments/`) without overwriting the Task 1 baseline:

```bash
# Exp 1 — Vision OCR (qwen2.5vl:3b; slow on 2 GB VRAM, GPU >= 6 GB recommended)
python scripts/run_experiment.py --exp-id exp1_vision_ocr \
  --ocr-backend vision --vision-ocr-model qwen2.5vl:3b \
  --reuse-pdf-text-from outputs/extracted

# Exp 2 — Hybrid Dense + Okapi BM25 (RRF)
python scripts/run_experiment.py --exp-id exp2_hybrid_bm25 \
  --retrieval-mode hybrid --rrf-k 60 --bm25-weight 1.0 \
  --reuse-extract-from outputs/extracted --reuse-index-from data/index

# Exp 3 — QA Prompt v2 + Strict Term Filter
python scripts/run_experiment.py --exp-id exp3_qa_v2 \
  --qa-prompt-mode v2 --strict-term-filter 1 \
  --reuse-extract-from outputs/extracted --reuse-index-from data/index

# Combined — Exp 1 + Hybrid + QA v2
python scripts/run_experiment.py --exp-id exp_combined \
  --ocr-backend vision --vision-ocr-model qwen2.5vl:3b \
  --retrieval-mode hybrid --qa-prompt-mode v2 --strict-term-filter 1 \
  --reuse-extract-from outputs/experiments/exp1_vision_ocr/extracted \
  --reuse-index-from data/experiments/exp1_vision_ocr/index

# Regenerate comparison table & real error examples
python scripts/compare_experiments.py --error-exp-id exp_combined
```

---

## 7. Hardware & Runtime Notes

Measured locally on a **laptop GPU with 2 GB VRAM (NVIDIA MX550)**:
- `exp1_vision_ocr` (`qwen2.5vl:3b` + `llama3.2:latest`): `parse_s=2357.22 s` (~39.3 min for 13 scan/image/sparse-PDF files), `extract_s=1025.17 s` (~17.1 min), `index_s=16.85 s`, `qa_total_s=1005.13 s` (~16.8 min, `50.26 s/q`).
- `exp3_qa_v2` (`QA_PROMPT_MODE=v2`): `qa_total_s=517.32 s` (~8.6 min, `25.87 s/q` — ~2× faster than baseline prompt).
- On a GPU with **≥ 6–8 GB VRAM**, 3B models fit in VRAM without CPU/RAM offloading, so inference should run substantially faster (no benchmark on other GPUs was measured locally).

## 8. Running Tests

```bash
pytest
```
