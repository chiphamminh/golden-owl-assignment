#!/usr/bin/env python3
"""Mandatory CLI entry point for the Resume Intelligence System.

Supported interface:
  python run.py extract --input <dir> --output <dir>
  python run.py index --input <dir>
  python run.py ask --questions <file.jsonl> --output <answers.jsonl>
  python run.py eval --labels labels/ --output metrics.json
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from src.config import load_settings
from src.eval.runner import run_evaluation
from src.ie.extractor import extract_directory
from src.rag.indexer import index_directory
from src.rag.pipeline import answer_questions_file


def _cmd_extract(args: argparse.Namespace) -> int:
    settings = load_settings()
    try:
        written = extract_directory(
            input_dir=Path(args.input),
            output_dir=Path(args.output),
            settings=settings,
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"Done: extracted {len(written)} resume(s) to {args.output}")
    return 0


def _cmd_index(args: argparse.Namespace) -> int:
    settings = load_settings()
    try:
        index_dir = index_directory(
            input_dir=Path(args.input),
            settings=settings,
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"Done: indexed documents from {args.input} into {index_dir}")
    return 0


def _cmd_ask(args: argparse.Namespace) -> int:
    settings = load_settings()
    try:
        answers = answer_questions_file(
            questions_path=Path(args.questions),
            output_path=Path(args.output),
            settings=settings,
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"Done: answered {len(answers)} question(s) -> {args.output}")
    return 0


def _cmd_eval(args: argparse.Namespace) -> int:
    settings = load_settings()
    snapshot_path = Path(args.snapshot) if args.snapshot else None
    try:
        report = run_evaluation(
            labels_dir=Path(args.labels),
            output_path=Path(args.output),
            settings=settings,
            snapshot_path=snapshot_path,
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    ie_f1 = report["ie"]["f1"]
    mrr = report["retrieval"]["mrr"]
    qa_corr = report["qa"]["correctness"]
    print(
        f"Done: evaluated IE F1={ie_f1:.4f}, MRR={mrr:.4f}, "
        f"QA correctness={qa_corr:.4f} -> {args.output}"
    )
    if snapshot_path is not None:
        print(f"Snapshot saved -> {snapshot_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Resume Intelligence System CLI",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_extract = subparsers.add_parser(
        "extract",
        help="Extract structured JSON files matching resume.schema.json from resumes.",
    )
    p_extract.add_argument("--input", required=True, help="Input directory containing resumes.")
    p_extract.add_argument("--output", required=True, help="Output directory for <resume_id>.json.")
    p_extract.set_defaults(func=_cmd_extract)

    p_index = subparsers.add_parser(
        "index",
        help="Index extracted + raw documents into local FAISS vector store.",
    )
    p_index.add_argument("--input", required=True, help="Input directory to index.")
    p_index.set_defaults(func=_cmd_index)

    p_ask = subparsers.add_parser(
        "ask",
        help="Answer questions in JSONL format with grounded citations.",
    )
    p_ask.add_argument("--questions", required=True, help="Path to questions JSONL file.")
    p_ask.add_argument("--output", required=True, help="Path to output answers JSONL file.")
    p_ask.set_defaults(func=_cmd_ask)

    p_eval = subparsers.add_parser(
        "eval",
        help="Evaluate IE, retrieval, and QA metrics against gold labels.",
    )
    p_eval.add_argument("--labels", required=True, help="Path to labels directory.")
    p_eval.add_argument("--output", required=True, help="Path to output metrics JSON file.")
    p_eval.add_argument(
        "--snapshot",
        required=False,
        default=None,
        help="Optional path to save an identical baseline snapshot JSON file.",
    )
    p_eval.set_defaults(func=_cmd_eval)

    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
