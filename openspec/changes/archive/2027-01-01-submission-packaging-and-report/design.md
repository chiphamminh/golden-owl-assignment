# Design

## Context

See `proposal.md` for motivation and scope. Current observed repository state:
- All core source code (`src/`, `run.py`, `scripts/`), schemas (`resume.schema.json`), dataset (`data/resumes/`: 8 `pdf/`, 6 `pdf_scanned/`, 6 `img/`), labels (`labels/ie_gold.json`: 12 resumes; `labels/qa_gold.jsonl`: 20 questions), and frozen results (`results/baseline_metrics.json` + `results/experiments/`) are already complete.
- `data/index/store.json`, `data/index/vectors.faiss`, and `results/**` are already tracked in Git.
- `.gitignore` currently ignores all of `outputs/` and does **not** ignore `data/experiments/` (currently showing as untracked in `git status`).
- Total size of reproducible `eval` artifacts (`outputs/extracted/`, `outputs/answers.jsonl`, and `data/index/`) is `544,814` bytes (~532 KB).
- `.env.example` keeps `OCR_BACKEND=tesseract` as the default (commented out under Task 2 switches), while line 32 still references `VISION_OCR_MODEL=qwen3-vl:2b` instead of `qwen2.5vl:3b`.
- `Dockerfile` does not exist yet.
- `README.md` is still the generic assignment-repo index (9 lines), and `AI_USAGE.md` already documents the Sprint 2 two-column layout and Tesseract DPI/contrast fixes.
- `assignments/` contains the read-only assignment brief and template (`01-resume-intelligence/`, `_template/`).

## Goals / Non-Goals

**Goals:**
- Enable a fresh clone to run `python run.py eval --labels labels/ --output metrics.json` immediately and match `results/baseline_metrics.json` 100%, without bloating the repo with caches or experiment scratch dirs.
- Provide a clean, reproducible `Dockerfile` + `.env.example` setup that stays lightweight (no bundled LLM/VLM/HF weights) and defaults safely to `OCR_BACKEND=tesseract`.
- Produce a crisp, honest, submission-ready `REPORT.md` (≤ 4 pages), `README.md`, and updated `AI_USAGE.md` strictly grounded in existing JSON artifacts and observed logs.
- Report hardware-bound latency honestly (actual MX550 2 GB VRAM timings from `results/experiments/*.json`) with qualitative notes on GPU VRAM spill rather than invented benchmarks.

**Non-Goals:**
- Changing Python code, schemas, CLI flags, prompts, or test suites.
- Modifying `assignments/`, `data/resumes/`, `labels/`, or `results/`.
- Bundling Ollama or pulling multi-GB model weights inside the Docker image.
- Adding unmeasured runtime claims for hardware not tested locally.

## Decisions

1. **Minimal `.gitignore` un-ignore rule for `run.py eval` reproducibility**
   - *Decision:* Replace `outputs/` in `.gitignore` with:
     ```gitignore
     outputs/*
     !outputs/extracted/
     !outputs/answers.jsonl
     ```
     and add `data/experiments/`. Keep `data/cache/` and `.env` ignored.
   - *Rationale:* Git cannot un-ignore files inside an ignored directory (`outputs/`). Using `outputs/*` plus explicit negations tracks only the ~532 KB (combined with `data/index/`) required for `python run.py eval`, while keeping `outputs/experiments/`, `outputs/extracted_v1/`, `outputs/answers_preview.md`, and `data/experiments/` out of Git.
   - *Alternative considered:* Leave `outputs/` fully ignored and tell graders to re-run `extract`/`index`/`ask`. Rejected because running full local extraction + QA on CPU/weak GPUs takes tens of minutes and risks failing one-command `eval` grading.

2. **Lightweight `Dockerfile` with external Ollama host**
   - *Decision:* Base on `python:3.10-slim` (matching current local `.venv` Python 3.10 bytecode), install `tesseract-ocr`, copy `requirements.txt` and `pip install --no-cache-dir -r requirements.txt`, copy project files (excluding ignored caches via `.dockerignore`? Keep minimal or note standard `docker run --env-file .env`), and set `OLLAMA_BASE_URL` documentation in `README.md` (e.g., `http://host.docker.internal:11434`).
   - *Rationale:* Meets the assignment's Docker/one-command setup requirement while keeping image size reasonable and avoiding baking multi-GB Ollama/HF weights.
   - *Alternative considered:* Multi-stage image bundling Ollama and `qwen2.5vl:3b`. Rejected due to huge image size, slow build, and GPU passthrough variability across grader machines.

3. **Safe `.env.example` default & comment alignment**
   - *Decision:* Keep `OCR_BACKEND=tesseract` as the default (fast on CPU-only machines). Update line 32 comment from `VISION_OCR_MODEL=qwen3-vl:2b` to `VISION_OCR_MODEL=qwen2.5vl:3b` and add a brief inline note recommending GPU ≥ 6 GB VRAM for `vision` mode.
   - *Rationale:* Prevents graders on CPU-only machines from hitting a ~39-minute Vision OCR run by default, while keeping the ablation config consistent with what actually produced `exp1_vision_ocr` and `exp_combined`.

4. **Strict metric provenance & hardware-honest latency reporting in `REPORT.md`**
   - *Decision:* Structure `REPORT.md` concisely to stay within 4 printed pages:
     1. Architecture & Pipeline (concise Mermaid or text flow: Ingestion/Layout/OCR → IE JSON → Section Chunking & Indexing → Router/Retriever/Generator/Verifier → Eval).
     2. Key Design Choices & Rationale (100% local stack `$0.00`, asymmetric 2-column layout sort, SHA-256 caching, section chunking with raw-page provenance, pure-Python BM25 + RRF, deterministic rule-based evaluation without LLM-as-judge).
     3. Dataset & Labeling (`20` English resumes: `8` `pdf/`, `6` `pdf_scanned/`, `6` `img/`; `12/20` IE gold; `20` QA gold = `17` answerable + `3` unanswerable; `data/job_description.md`).
     4. Evaluation Metrics & Formulas (exact definitions matching `results/baseline_metrics.json["formulas"]`).
     5. Results: Task 1 Baseline & Task 2 Before/After table (exact numbers from `results/baseline_metrics.json` and `results/experiments/comparison_summary.json`, including `parse_s`, `extract_s`, `index_s`, `retrieval_ms_per_query`, `qa_s_per_query`, `cost_usd: $0.00`).
     6. Error Analysis (≥ 5 concrete failures from `results/experiments/error_examples.json` plus observed cases: `ie_img_CV5_1col`/`ie_img_CV4_1col`/`ie_scan_CV5_2col` OCR recovery, `qa_q07` language proficiency, `qa_q08–qa_q11` multi-candidate precision/list-format issues, `qa_q12` near `0.5` threshold `0.4935 -> 0.5195`, `qa_q17` note from `outputs/answers.jsonl`, `qa_q15` false refusal on JD fit, `qa_q19` negative-existence phrasing marked `answerable: true`, and `qwen3-vl:2b` returning `raw_text: ""`).
     7. Limitations & Hardware Notes (actual MX550 2 GB VRAM spill causing `parse_s=2357.22s`, `extract_s=1025.17s`, `qa_s/q=50.26s -> 25.87s`; qualitative expectation of substantially faster inference on GPU ≥ 6–8 GB VRAM without fabricated numbers; small 12/20 IE & 20 QA sample size; English-only; token-F1 threshold sensitivity).
   - *Rationale:* Every number maps verbatim to `results/`, meets the ≤ 4 page limit, and directly addresses honesty on weak-laptop latency.

5. **Concise `AI_USAGE.md` update**
   - *Decision:* Preserve the existing Sprint 2 two-column/Tesseract case and append a short summary of key prompt categories plus the `qwen3-vl:2b` empty output and `llama3.2` Python-list string output (`q08`/`q10`) failure cases and how they were detected.

## Risks / Trade-offs

- **Risk: `REPORT.md` exceeds 4 pages when rendered** → Mitigation: Use compact markdown tables, tight bullet points, no redundant prose, and keep total length roughly ≤ 220–260 lines (~1,600–2,000 words).
- **Risk: Un-ignoring `outputs/extracted/` accidentally stages `outputs/experiments/` or `outputs/extracted_v1/`** → Mitigation: Verify with `git status --short` and `git check-ignore` during final smoke test.
- **Risk: Accidental drift between prose metrics and JSON files** → Mitigation: Copy all metrics directly from `results/baseline_metrics.json` and `results/experiments/comparison_summary.json`; note `python run.py eval --labels labels/ --output metrics.json` diff check as a mandatory task.
- **Risk: Docker build not tested if Docker daemon is unavailable locally** → Mitigation: Write a clean, minimal `Dockerfile` and run `docker build` only if Docker is installed/running; otherwise explicitly report it as a deferred/environment-limited check without claiming it passed.
- **Risk: `q17` exact token-F1 not stored in `error_examples.json`** → Mitigation: Before citing any number for `q17` or `qwen3-vl:2b` in `REPORT.md`, verify the exact value directly from existing repo logs/outputs (`outputs/answers.jsonl`, `labels/qa_gold.jsonl`, or `src/eval/` run); if a value cannot be verified verbatim from repo files, describe the case qualitatively without inventing a number.
