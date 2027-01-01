#!/usr/bin/env python3
"""Isolated single-variable ablation experiment runner for Task 2.

Writes all experiment artifacts under:
  - data/experiments/<exp_id>/
  - outputs/experiments/<exp_id>/
  - results/experiments/<exp_id>.json

Never modifies results/baseline_metrics.json, data/cache/, data/index/, or outputs/.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import sys
import time
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

# Add repo root to sys.path when invoked as `python scripts/run_experiment.py`
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Avoid ~30-40s HuggingFace network retry stalls when running locally offline.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

from src.config import (  # noqa: E402
    VALID_CHUNK_STRATEGIES,
    VALID_OCR_BACKENDS,
    VALID_QA_PROMPT_MODES,
    VALID_RETRIEVAL_MODES,
    Settings,
    load_settings,
)
from src.eval.runner import run_evaluation  # noqa: E402
from src.ie.extractor import extract_from_text, save_extracted_cache  # noqa: E402
from src.ie.ollama_client import OllamaClient  # noqa: E402
from src.ie.validator import DEFAULT_SCHEMA_PATH, load_schema_validator, validate_resume  # noqa: E402
from src.parser.id_utils import discover_resumes  # noqa: E402
from src.parser.ocr import create_ocr_engine  # noqa: E402
from src.parser.reader import (  # noqa: E402
    PageRecord,
    combine_pages_text,
    compute_file_sha256,
    parse_resume_pages,
)
from src.rag.indexer import SentenceTransformerEmbedder, index_directory, load_index  # noqa: E402
from src.rag.pipeline import answer_questions_file  # noqa: E402
from src.rag.retriever import retrieve  # noqa: E402

logger = logging.getLogger(__name__)


def _is_pure_pdf_text_cache(cache_file: Path, expected_sha256: str) -> bool:
    """Return True iff cache_file matches expected_sha256 and every page is pdf_text."""
    if not cache_file.exists():
        return False
    try:
        payload = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(payload, dict) or payload.get("source_sha256") != expected_sha256:
        return False
    pages = payload.get("pages")
    if not isinstance(pages, list) or not pages:
        return False
    return all(isinstance(p, dict) and p.get("source_type") == "pdf_text" for p in pages)


def _experiment_config_dict(settings: Settings) -> dict[str, Any]:
    return {
        "ollama_model": settings.ollama_model,
        "embedding_model": settings.embedding_model,
        "ocr_backend": settings.ocr_backend,
        "vision_ocr_model": settings.vision_ocr_model if settings.ocr_backend == "vision" else None,
        "vision_ocr_dpi": settings.vision_ocr_dpi if settings.ocr_backend == "vision" else None,
        "vision_ocr_max_side": settings.vision_ocr_max_side if settings.ocr_backend == "vision" else None,
        "retrieval_mode": settings.retrieval_mode,
        "rrf_k": settings.rrf_k,
        "bm25_weight": settings.bm25_weight,
        "qa_prompt_mode": settings.qa_prompt_mode,
        "strict_term_filter": settings.strict_term_filter,
        "chunk_strategy": settings.chunk_strategy,
        "rag_top_k": settings.rag_top_k,
        "hf_hub_offline": os.environ.get("HF_HUB_OFFLINE", ""),
    }


def _copy_if_exists(src: Path, dst: Path) -> None:
    if src.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def run_two_phase_extract(
    *,
    input_dir: Path,
    extracted_out_dir: Path,
    settings: Settings,
    reuse_pdf_text_from: Path | None = None,
    baseline_page_cache_dir: Path = Path("data/cache/pages"),
    schema_path: Path = DEFAULT_SCHEMA_PATH,
    ocr_engine: Any = None,
    llm_client: Any = None,
) -> tuple[float, float, dict[str, list[str]]]:
    """Run extraction in 2 phases (Phase A: parse/OCR all, Phase B: IE extract all).

    Separating parse and extract avoids swapping Vision and text LLMs per resume on
    low-VRAM GPUs. When `reuse_pdf_text_from` is provided, resumes whose baseline
    page cache contains ONLY `pdf_text` pages (matching source_sha256) are copied
    directly without re-running OCR or IE extraction.
    """
    resumes = discover_resumes(input_dir)
    if not resumes:
        raise ValueError(f"No supported resumes found in {input_dir}")

    validator = load_schema_validator(schema_path)
    extracted_out_dir.mkdir(parents=True, exist_ok=True)
    settings.page_cache_dir.mkdir(parents=True, exist_ok=True)
    settings.extracted_cache_dir.mkdir(parents=True, exist_ok=True)

    reused_ids: list[str] = []
    pending: list[tuple[str, Path, str]] = []

    for resume_id, file_path in resumes.items():
        sha = compute_file_sha256(file_path)
        if reuse_pdf_text_from is not None:
            baseline_cache = baseline_page_cache_dir / f"{resume_id}.json"
            prior_json = reuse_pdf_text_from / f"{resume_id}.json"
            if prior_json.exists() and _is_pure_pdf_text_cache(baseline_cache, sha):
                record = json.loads(prior_json.read_text(encoding="utf-8"))
                if not validate_resume(record, validator):
                    shutil.copy2(prior_json, extracted_out_dir / f"{resume_id}.json")
                    _copy_if_exists(baseline_cache, settings.page_cache_dir / f"{resume_id}.json")
                    _copy_if_exists(
                        baseline_cache.with_suffix(".txt"),
                        settings.page_cache_dir / f"{resume_id}.txt",
                    )
                    save_extracted_cache(settings.extracted_cache_dir, resume_id, sha, record)
                    reused_ids.append(resume_id)
                    continue
        pending.append((resume_id, file_path, sha))

    print(
        f"Extraction plan: {len(reused_ids)} reused (pure pdf_text), "
        f"{len(pending)} to parse & extract."
    )

    # Phase A: parse / OCR all pending resumes (keeps Vision model warm).
    active_ocr_engine = ocr_engine if ocr_engine is not None else create_ocr_engine(settings)
    active_ocr_dpi = (
        settings.vision_ocr_dpi
        if (ocr_engine is None and settings.ocr_backend == "vision")
        else settings.ocr_dpi
    )
    parsed_pages: dict[str, list[PageRecord]] = {}

    t_parse_start = time.perf_counter()
    for idx, (resume_id, file_path, _sha) in enumerate(pending, start=1):
        print(f"[Phase A {idx}/{len(pending)}] Parsing {resume_id} ({file_path.name})...")
        tp0 = time.perf_counter()
        pages = parse_resume_pages(
            file_path,
            resume_id,
            cache_dir=settings.page_cache_dir,
            ocr_engine=active_ocr_engine,
            tesseract_cmd=settings.tesseract_cmd,
            min_chars_per_page=settings.ocr_min_chars_per_page,
            ocr_dpi=active_ocr_dpi,
        )
        parsed_pages[resume_id] = pages
        source_types = ",".join(p.source_type for p in pages)
        print(f"  -> {len(pages)} page(s) [{source_types}] in {time.perf_counter() - tp0:.1f}s")
    parse_s = round(time.perf_counter() - t_parse_start, 3)

    # Phase B: IE extract all pending resumes (keeps text LLM warm).
    client = llm_client or OllamaClient(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        timeout=settings.ollama_timeout,
        keep_alive="10m",
    )
    if pending:
        client.ensure_available()

    t_extract_start = time.perf_counter()
    extracted_ids: list[str] = []
    for idx, (resume_id, _file_path, sha) in enumerate(pending, start=1):
        combined_text = combine_pages_text(parsed_pages[resume_id])
        print(f"[Phase B {idx}/{len(pending)}] Extracting {resume_id} via {settings.ollama_model}...")
        te0 = time.perf_counter()
        record = extract_from_text(
            combined_text,
            resume_id,
            client,
            validator,
            max_retries=settings.max_extract_retries,
        )
        final_errors = validate_resume(record, validator)
        if final_errors:
            raise RuntimeError(f"Output for '{resume_id}' failed schema validation: {final_errors}")
        out_path = extracted_out_dir / f"{resume_id}.json"
        out_path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
        save_extracted_cache(settings.extracted_cache_dir, resume_id, sha, record)
        extracted_ids.append(resume_id)
        print(f"  -> done in {time.perf_counter() - te0:.1f}s")
    extract_s = round(time.perf_counter() - t_extract_start, 3)

    return parse_s, extract_s, {"reused_pdf_text": reused_ids, "processed": extracted_ids}


def _measure_retrieval_ms_per_query(
    *,
    index_dir: Path,
    labels_dir: Path,
    settings: Settings,
) -> float:
    qa_gold_path = labels_dir / "qa_gold.jsonl"
    questions = [
        json.loads(line)["question"]
        for line in qa_gold_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and json.loads(line).get("answerable", False)
    ]
    if not questions:
        return 0.0

    loaded = load_index(index_dir)
    embedder = SentenceTransformerEmbedder(loaded.embedding_model or settings.embedding_model)
    # Warm up embedder + lazy BM25 index once before timing.
    retrieve(
        loaded,
        embedder,
        questions[0],
        top_k=settings.rag_top_k,
        job_description_path=settings.job_description_path,
        retrieval_mode=settings.retrieval_mode,
        rrf_k=settings.rrf_k,
        bm25_weight=settings.bm25_weight,
        strict_term_filter=settings.strict_term_filter,
    )

    t0 = time.perf_counter()
    for q in questions:
        retrieve(
            loaded,
            embedder,
            q,
            top_k=settings.rag_top_k,
            job_description_path=settings.job_description_path,
            retrieval_mode=settings.retrieval_mode,
            rrf_k=settings.rrf_k,
            bm25_weight=settings.bm25_weight,
            strict_term_filter=settings.strict_term_filter,
        )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return round(elapsed_ms / len(questions), 3)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run an isolated Task 2 ablation experiment.")
    parser.add_argument("--exp-id", required=True, help="Experiment ID (e.g. exp1_vision_ocr).")
    parser.add_argument("--input-dir", default="data/resumes", help="Resume directory.")
    parser.add_argument("--labels-dir", default="labels", help="Gold labels directory.")
    parser.add_argument("--baseline-cache-dir", default="data/cache/pages", help="Baseline page cache.")
    parser.add_argument("--reuse-extract-from", default=None, help="Reuse extracted JSON dir (0s extract).")
    parser.add_argument("--reuse-index-from", default=None, help="Reuse FAISS index dir (0s index).")
    parser.add_argument(
        "--reuse-pdf-text-from",
        default=None,
        help="Reuse extracted JSONs + page cache for resumes whose baseline cache is pure pdf_text.",
    )
    parser.add_argument("--skip-ask", action="store_true", help="Skip `ask` if answers.jsonl already exists.")

    # Single-variable overrides (unset flags inherit .env / baseline defaults)
    parser.add_argument("--ocr-backend", choices=VALID_OCR_BACKENDS, default=None)
    parser.add_argument("--vision-ocr-model", default=None)
    parser.add_argument("--vision-ocr-dpi", type=int, default=None)
    parser.add_argument("--vision-ocr-max-side", type=int, default=None)
    parser.add_argument("--retrieval-mode", choices=VALID_RETRIEVAL_MODES, default=None)
    parser.add_argument("--rrf-k", type=int, default=None)
    parser.add_argument("--bm25-weight", type=float, default=None)
    parser.add_argument("--qa-prompt-mode", choices=VALID_QA_PROMPT_MODES, default=None)
    parser.add_argument("--strict-term-filter", choices=("0", "1"), default=None)
    parser.add_argument("--chunk-strategy", choices=VALID_CHUNK_STRATEGIES, default=None)
    parser.add_argument("--ollama-model", default=None)
    parser.add_argument("--ollama-timeout", type=int, default=None)
    parser.add_argument("--rag-top-k", type=int, default=None)
    return parser


def _apply_overrides(base: Settings, args: argparse.Namespace, exp_data_dir: Path) -> Settings:
    updates: dict[str, Any] = {
        "page_cache_dir": exp_data_dir / "cache" / "pages",
        "extracted_cache_dir": exp_data_dir / "cache" / "extracted",
        "index_dir": exp_data_dir / "index",
    }
    if args.ocr_backend is not None:
        updates["ocr_backend"] = args.ocr_backend
    if args.vision_ocr_model is not None:
        updates["vision_ocr_model"] = args.vision_ocr_model
    if args.vision_ocr_dpi is not None:
        updates["vision_ocr_dpi"] = args.vision_ocr_dpi
    if args.vision_ocr_max_side is not None:
        updates["vision_ocr_max_side"] = args.vision_ocr_max_side
    if args.retrieval_mode is not None:
        updates["retrieval_mode"] = args.retrieval_mode
    if args.rrf_k is not None:
        updates["rrf_k"] = args.rrf_k
    if args.bm25_weight is not None:
        updates["bm25_weight"] = args.bm25_weight
    if args.qa_prompt_mode is not None:
        updates["qa_prompt_mode"] = args.qa_prompt_mode
    if args.strict_term_filter is not None:
        updates["strict_term_filter"] = args.strict_term_filter == "1"
    if args.chunk_strategy is not None:
        updates["chunk_strategy"] = args.chunk_strategy
    if args.ollama_model is not None:
        updates["ollama_model"] = args.ollama_model
    if args.ollama_timeout is not None:
        updates["ollama_timeout"] = args.ollama_timeout
    if args.rag_top_k is not None:
        updates["rag_top_k"] = args.rag_top_k
    return replace(base, **updates)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = build_parser().parse_args(argv)

    exp_id: str = args.exp_id.strip()
    if not exp_id:
        print("ERROR: --exp-id must be non-empty.", file=sys.stderr)
        return 1

    input_dir = Path(args.input_dir)
    labels_dir = Path(args.labels_dir)
    exp_data_dir = Path("data/experiments") / exp_id
    exp_out_dir = Path("outputs/experiments") / exp_id
    result_path = Path("results/experiments") / f"{exp_id}.json"

    base_settings = load_settings()
    settings = _apply_overrides(base_settings, args, exp_data_dir)
    exp_out_dir.mkdir(parents=True, exist_ok=True)
    result_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. Extract (or reuse)
    reuse_details: dict[str, Any] = {}
    if args.reuse_extract_from:
        extracted_dir = Path(args.reuse_extract_from)
        if not extracted_dir.is_dir():
            print(f"ERROR: --reuse-extract-from not found: {extracted_dir}", file=sys.stderr)
            return 1
        parse_s, extract_s = 0.0, 0.0
        reuse_details["extracted_from"] = str(extracted_dir).replace("\\", "/")
        print(f"Reusing extracted JSONs from {extracted_dir} (0s)")
    else:
        extracted_dir = exp_out_dir / "extracted"
        reuse_pdf_text = Path(args.reuse_pdf_text_from) if args.reuse_pdf_text_from else None
        parse_s, extract_s, split_info = run_two_phase_extract(
            input_dir=input_dir,
            extracted_out_dir=extracted_dir,
            settings=settings,
            reuse_pdf_text_from=reuse_pdf_text,
            baseline_page_cache_dir=Path(args.baseline_cache_dir),
        )
        reuse_details["extraction_split"] = split_info

    # 2. Index (or reuse)
    if args.reuse_index_from:
        index_dir = Path(args.reuse_index_from)
        if not (index_dir / "vectors.faiss").exists() or not (index_dir / "store.json").exists():
            print(f"ERROR: --reuse-index-from missing index files: {index_dir}", file=sys.stderr)
            return 1
        index_s = 0.0
        reuse_details["index_from"] = str(index_dir).replace("\\", "/")
        print(f"Reusing FAISS index from {index_dir} (0s)")
    else:
        t_idx = time.perf_counter()
        index_dir = index_directory(input_dir=input_dir, settings=settings, index_dir=settings.index_dir)
        index_s = round(time.perf_counter() - t_idx, 3)
        print(f"Built index into {index_dir} in {index_s:.2f}s")

    # 3. Ask QA
    questions_path = labels_dir / "qa_gold.jsonl"
    answers_path = exp_out_dir / "answers.jsonl"
    if args.skip_ask:
        if not answers_path.exists():
            print(f"ERROR: --skip-ask set but {answers_path} does not exist.", file=sys.stderr)
            return 1
        qa_total_s, qa_s_per_query = 0.0, 0.0
        print(f"Skipping ask; reusing {answers_path}")
    else:
        t_qa = time.perf_counter()
        answers = answer_questions_file(
            questions_path=questions_path,
            output_path=answers_path,
            settings=settings,
            index_dir=index_dir,
        )
        qa_total_s = round(time.perf_counter() - t_qa, 3)
        qa_s_per_query = round(qa_total_s / len(answers), 3) if answers else 0.0
        print(f"Answered {len(answers)} questions in {qa_total_s:.1f}s ({qa_s_per_query:.2f}s/q)")

    # 4. Measure pure retrieval latency (warm embedder + BM25)
    retrieval_ms_per_query = _measure_retrieval_ms_per_query(
        index_dir=index_dir,
        labels_dir=labels_dir,
        settings=settings,
    )

    # 5. Evaluate via standard runner
    report = run_evaluation(
        labels_dir=labels_dir,
        output_path=result_path,
        settings=settings,
        extracted_dir=extracted_dir,
        answers_path=answers_path,
        index_dir=index_dir,
    )

    timings = {
        "parse_s": parse_s,
        "extract_s": extract_s,
        "index_s": index_s,
        "retrieval_ms_per_query": retrieval_ms_per_query,
        "qa_total_s": qa_total_s,
        "qa_s_per_query": qa_s_per_query,
    }
    (exp_out_dir / "timings.json").write_text(
        json.dumps(timings, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    report["experiment_id"] = exp_id
    report["experiment_config"] = _experiment_config_dict(settings)
    report["reuse"] = reuse_details
    report["timings"] = timings
    report["cost_usd"] = 0.0

    result_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(
        f"\nDONE {exp_id}: IE F1={report['ie']['f1']:.4f}, "
        f"R@5={report['retrieval']['recall_at_k']['5']:.4f}, "
        f"MRR={report['retrieval']['mrr']:.4f}, "
        f"QA corr={report['qa']['correctness']:.4f}, "
        f"cite={report['qa']['citation_accuracy']:.4f}, "
        f"refusal={report['qa']['refusal_rate']:.4f}, "
        f"retr={retrieval_ms_per_query:.2f}ms/q, cost=$0.00"
    )
    print(f"Saved -> {result_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
