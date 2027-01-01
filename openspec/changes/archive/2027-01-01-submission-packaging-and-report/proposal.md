# Proposal

## Why

Sprints 1–5 (`dataset-and-schema`, `ingestion-and-extraction`, `section-indexing-and-rag`, `evaluation-suite`, `task2-experiments`) are implemented and archived, and all baseline and Task 2 ablation metrics are finalized in `results/`. Before the `2027-01-01 11:00 AM (+07:00)` deadline, the repository must be packaged to meet every deliverable in `assignments/01-resume-intelligence/README.md`: complete setup/run documentation (`README.md`), a concise ≤4-page technical report (`REPORT.md`), a container definition (`Dockerfile`), updated `.gitignore`/`.env.example`, an AI usage log (`AI_USAGE.md`), and reproducible final smoke-test verification.

## What Changes

### In Scope
- **Submission `README.md`**: Replace the generic assignment-repo index with full Resume Intelligence System documentation covering local & Docker setup, the 4 mandatory CLI commands, models used, `.env.example` configuration (default `OCR_BACKEND=tesseract`, optional `OCR_BACKEND=vision` with `qwen2.5vl:3b` for GPU ≥ 6 GB VRAM), hardware-aware runtime expectations (actual timings recorded on MX550 2 GB VRAM vs. qualitative note for stronger GPUs), `$0.00` local cost, and instructions to reproduce `run.py eval` and Task 2 experiments.
- **Technical `REPORT.md` (≤ 4 pages)**: Architecture overview, design choices & rationale, dataset collection & labeling process (20 English resumes: 8 `pdf/`, 6 `pdf_scanned/`, 6 `img/`; 12 IE gold; 20 QA gold = 17 answerable + 3 unanswerable; `data/job_description.md`), metric formulas matching `results/baseline_metrics.json`, Task 1 baseline & Task 2 before/after comparison tables with latency and `$0.00` cost, error analysis with ≥ 5 concrete failure examples from `results/experiments/error_examples.json` (including `q07`, `q08–q11`, `q12`/`q17` near the `0.5` threshold, `q15`, `q19`, and `qwen3-vl:2b` empty output), and honest limitations (including MX550 2 GB VRAM spill latency).
- **Container & Repo Hygiene**:
  - Add `Dockerfile` installing `tesseract-ocr` and `requirements.txt` without baking heavy LLM/VLM weights into the image.
  - Update `.gitignore` to ignore `data/experiments/`, `data/cache/`, `.env`, and non-essential `outputs/` subpaths (`outputs/experiments/`, `outputs/extracted_v1/`, `outputs/answers_preview.md`) while keeping reproducible `eval` artifacts trackable (`outputs/extracted/`, `outputs/answers.jsonl`, alongside already-tracked `data/index/` and `results/`; total `outputs/extracted` + `outputs/answers.jsonl` + `data/index` = ~532 KB).
  - Update `.env.example` comment line 32 from `VISION_OCR_MODEL=qwen3-vl:2b` to `VISION_OCR_MODEL=qwen2.5vl:3b` (keeping `OCR_BACKEND=tesseract` as the default) with a note recommending GPU ≥ 6 GB VRAM for vision OCR.
- **Update `AI_USAGE.md`**: Keep the existing Sprint 2 2-column layout/OCR case and concisely document tools used, key prompt categories, and additional real AI/model failure cases encountered (such as `qwen3-vl:2b` returning `raw_text: ""` and `llama3.2` emitting Python list strings on multi-candidate QA like `q08`/`q10`) and how they were caught.
- **Final Smoke Test Verification**: Run `pytest`, run `python run.py eval --labels labels/ --output metrics.json` and confirm 100% match with `results/baseline_metrics.json`, verify `--help` on all 4 mandatory CLI commands (`extract`, `index`, `ask`, `eval`), and verify `git status` leaves `assignments/` and `data/resumes/` untouched.

### Out of Scope
- Any runtime code changes to `src/`, `run.py`, `scripts/`, or `resume.schema.json`.
- Any edits to `assignments/`, `data/resumes/`, `labels/`, or `results/` (all reported numbers must remain strictly read-only copies of verified JSON outputs).
- Running new Task 2 experiments or fabricating/extrapolating GPU benchmark numbers that were not measured locally.
- Baking Ollama models or HuggingFace weights into the Docker image.

## Capabilities

### New Capabilities
<!-- None: pure packaging, documentation, containerization, and final verification. -->

### Modified Capabilities
<!-- None: no spec-level runtime behavior changes across the 10 existing specs. `skip_specs: true` is set in `.openspec.yaml`. -->

## Impact
- **Documentation added/updated**: `README.md`, `REPORT.md`, `AI_USAGE.md`.
- **Packaging/config files added/updated**: `Dockerfile`, `.gitignore`, `.env.example` (comment only).
- **Artifact tracking**: `outputs/extracted/` and `outputs/answers.jsonl` become un-ignored so a fresh clone can execute `python run.py eval --labels labels/ --output metrics.json` immediately; `data/experiments/` becomes ignored.
- **Unmodified**: `src/`, `run.py`, `scripts/`, `tests/`, `assignments/`, `data/resumes/`, `labels/`, `results/`, `resume.schema.json`, and all 10 specs under `openspec/specs/`.
