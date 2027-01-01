# Tasks

## 1. Packaging & Repository Hygiene

- [x] 1.1 Update `.gitignore` to ignore `data/experiments/` and non-essential `outputs/` subpaths (`outputs/*` with `!outputs/extracted/` and `!outputs/answers.jsonl`) while keeping `data/cache/` and `.env` ignored; verify via `git check-ignore -v data/experiments outputs/experiments outputs/extracted_v1 outputs/answers_preview.md data/cache .env` (ignored) and `git check-ignore outputs/extracted/pdf_CV1_2col.json outputs/answers.jsonl` (not ignored).
- [x] 1.2 Update `.env.example` line 32 comment from `VISION_OCR_MODEL=qwen3-vl:2b` to `VISION_OCR_MODEL=qwen2.5vl:3b` (keeping `OCR_BACKEND=tesseract` as default) with a note recommending GPU ≥ 6 GB VRAM for vision mode; verify with `Select-String -Path .env.example -Pattern "OCR_BACKEND|VISION_OCR_MODEL"`.
- [x] 1.3 Create a lightweight `Dockerfile` based on `python:3.10-slim` installing `tesseract-ocr` and `requirements.txt` (without baking Ollama/model weights into the image) and check syntax/structure; if Docker CLI/daemon is available locally, run `docker build -t resume-intel .` (otherwise record Docker build as environment-limited without claiming it passed).

## 2. Documentation Deliverables

- [x] 2.1 Write submission-ready `README.md` covering setup (local Python + Docker), `.env.example` variables (default `tesseract` vs. optional `vision` with `qwen2.5vl:3b`), models used (`llama3.2`, `BAAI/bge-small-en-v1.5`, optional `qwen2.5vl:3b`), `$0.00` local cost, hardware-aware latency notes (measured on MX550 2 GB VRAM), the 4 mandatory CLI commands, and commands to reproduce `run.py eval` and Task 2 experiments; verify all documented CLI flags match `run.py --help` and subcommand `--help` outputs.
- [x] 2.2 Write concise `REPORT.md` (≤ 4 pages) covering architecture, design choices & rationale, dataset collection & labeling (`20` resumes, `12/20` IE gold, `20` QA gold = `17` answerable + `3` unanswerable, `data/job_description.md`), metric formulas matching `results/baseline_metrics.json`, Baseline & Task 2 before/after comparison tables with latency and `$0.00` cost, error analysis with ≥ 5 real examples verified from `results/experiments/error_examples.json` and `outputs/answers.jsonl` (`ie_img_CV5_1col`/`ie_img_CV4_1col`/`ie_scan_CV5_2col`, `qa_q07`, `qa_q08–qa_q11`, `qa_q12`, `qa_q15`, plus `q17`, `q19`, and `qwen3-vl:2b` empty output — describe any metric not stored verbatim in JSON qualitatively without inventing numbers), and honest limitations including MX550 2 GB VRAM spill; verify every number matches `results/baseline_metrics.json` and `results/experiments/comparison_summary.json` verbatim and line/word count stays compact for ≤ 4 pages.
- [x] 2.3 Update `AI_USAGE.md` preserving the Sprint 2 two-column/Tesseract entry and adding key prompt categories plus additional real AI/model failure cases (`qwen3-vl:2b` returning empty `raw_text` and `llama3.2` outputting Python list strings on `q08`/`q10`) and how they were detected; verify both cases match observed files in the repo (`results/experiments/error_examples.json` and Sprint 5 notes).

## 3. Final Smoke Test & Integrity Verification

- [x] 3.1 Run `pytest` and verify the full unit test suite passes (`0` failures).
- [x] 3.2 Run `python run.py eval --labels labels/ --output metrics.json` and compare `metrics.json` against `results/baseline_metrics.json` (e.g., via Python `json.load` equality check) to confirm 100% reproducible match.
- [x] 3.3 Run `--help` on all 4 mandatory CLI commands (`python run.py extract --help`, `python run.py index --help`, `python run.py ask --help`, `python run.py eval --help`) and verify exact required flags (`--input`, `--output`, `--questions`, `--labels`) are present with exit code `0`.
- [x] 3.4 Run `git status --short` and `git diff --name-only assignments/ data/resumes/ src/ run.py scripts/ labels/ results/` to confirm no protected or out-of-scope files were modified and only intended `outputs/` eval artifacts are visible for commit.

## Workflow follow-up

- Run `openspec validate submission-packaging-and-report` and archive the change once Sprint 6 is applied and verified.
- Confirm final `git status` / commit readiness before the `2027-01-01 11:00 AM (+07:00)` deadline.
