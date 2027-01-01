"""Offline unit tests for scripts.compare_experiments and scripts.run_experiment helpers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from PIL import Image

from scripts.compare_experiments import generate_comparison, main as compare_main
from scripts.run_experiment import run_two_phase_extract
from src.config import Settings
from src.parser.reader import compute_file_sha256


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")


def _empty_resume(name: str, email: str | None, phone: str | None, skills: list[str]) -> dict[str, Any]:
    return {
        "name": name,
        "email": email,
        "phone": phone,
        "education": [],
        "experience": [],
        "skills": skills,
        "projects": [],
        "certifications": [],
    }


def _seed_comparison_fixture(tmp_path: Path) -> dict[str, Path]:
    baseline_path = tmp_path / "results" / "baseline_metrics.json"
    exp_dir = tmp_path / "results" / "experiments"
    labels_dir = tmp_path / "labels"
    base_ext = tmp_path / "outputs" / "extracted"
    base_ans = tmp_path / "outputs" / "answers.jsonl"
    exp_ext = tmp_path / "outputs" / "experiments" / "exp_combined" / "extracted"
    exp_ans = tmp_path / "outputs" / "experiments" / "exp_combined" / "answers.jsonl"

    _write_json(
        baseline_path,
        {
            "ie": {"precision": 0.80, "recall": 0.70, "f1": 0.75},
            "retrieval": {"recall_at_k": {"1": 0.60, "3": 0.80, "5": 0.90, "10": 1.0}, "mrr": 0.90},
            "qa": {
                "correctness": 0.50,
                "mean_token_f1": 0.50,
                "citation_accuracy": 0.80,
                "refusal_rate": 0.6667,
                "false_refusal_rate": 0.10,
            },
        },
    )
    _write_json(
        exp_dir / "exp_combined.json",
        {
            "experiment_id": "exp_combined",
            "ie": {"precision": 0.88, "recall": 0.82, "f1": 0.85},
            "retrieval": {"recall_at_k": {"1": 0.70, "3": 0.85, "5": 0.95, "10": 1.0}, "mrr": 0.94},
            "qa": {
                "correctness": 0.75,
                "mean_token_f1": 0.72,
                "citation_accuracy": 0.92,
                "refusal_rate": 1.0,
                "false_refusal_rate": 0.0,
            },
            "config": {
                "extracted_dir": str(exp_ext),
                "answers_path": str(exp_ans),
            },
            "timings": {
                "parse_s": 120.5,
                "extract_s": 300.0,
                "index_s": 14.2,
                "retrieval_ms_per_query": 2.4,
                "qa_s_per_query": 6.5,
            },
            "cost_usd": 0.0,
        },
    )

    ie_gold = {
        "img_cv1": _empty_resume("Alice", "alice@gmail.com", "+84 900 111 222", ["Python", "Docker"]),
        "scan_cv2": _empty_resume("Bob", "bob@gmail.com", "+84 900 333 444", ["Go", "K8s"]),
        "img_cv3": _empty_resume("Carol", "carol@gmail.com", "+84 900 555 666", ["SQL", "Spark"]),
    }
    _write_json(labels_dir / "ie_gold.json", ie_gold)

    # Baseline has OCR errors; experiment fixes them.
    for rid, rec in ie_gold.items():
        _write_json(base_ext / f"{rid}.json", _empty_resume(rec["name"], "bad@gmad.com", None, []))
        _write_json(exp_ext / f"{rid}.json", rec)

    qa_gold = [
        {"id": "q07", "question": "English level?", "type": "single_candidate", "answerable": True, "expected_answer": "B2 and B1"},
        {"id": "q09", "question": "Who holds CKAD?", "type": "multi_candidate", "answerable": True, "expected_answer": "Bob"},
        {"id": "q19", "question": "Who holds a PhD?", "type": "unanswerable", "answerable": False, "expected_answer": ""},
    ]
    _write_jsonl(labels_dir / "qa_gold.jsonl", qa_gold)
    _write_jsonl(
        base_ans,
        [
            {"id": "q07", "answer": "B22 and 81", "citations": [], "answerable": True},
            {"id": "q09", "answer": "['Alice', 'Bob', 'Carol']", "citations": [], "answerable": True},
            {"id": "q19", "answer": "None of the candidates hold a PhD.", "citations": [], "answerable": True},
        ],
    )
    _write_jsonl(
        exp_ans,
        [
            {"id": "q07", "answer": "B2 and B1", "citations": [{"resume_id": "img_cv1", "page": 1, "quote": "B2"}], "answerable": True},
            {"id": "q09", "answer": "Bob holds CKAD.", "citations": [{"resume_id": "scan_cv2", "page": 1, "quote": "CKAD"}], "answerable": True},
            {"id": "q19", "answer": "None of the candidates hold a PhD.", "citations": [], "answerable": False},
        ],
    )

    return {
        "baseline_path": baseline_path,
        "exp_dir": exp_dir,
        "labels_dir": labels_dir,
        "base_ext": base_ext,
        "base_ans": base_ans,
    }


def test_compare_experiments_outputs_summary_and_at_least_5_error_cases(tmp_path: Path) -> None:
    fx = _seed_comparison_fixture(tmp_path)
    summary, md, examples = generate_comparison(
        baseline_path=fx["baseline_path"],
        experiments_dir=fx["exp_dir"],
        labels_dir=fx["labels_dir"],
        baseline_extracted_dir=fx["base_ext"],
        baseline_answers_path=fx["base_ans"],
    )

    assert len(summary["rows"]) == 2
    exp_row = summary["rows"][1]
    assert exp_row["experiment_id"] == "exp_combined"
    assert exp_row["delta_vs_baseline"]["ie_f1"] == 0.10
    assert exp_row["delta_vs_baseline"]["qa_correctness"] == 0.25
    assert exp_row["cost_usd"] == 0.0
    assert "`exp_combined`" in md
    assert "+0.1000" in md

    assert len(examples) >= 5
    case_ids = {e["case_id"] for e in examples}
    assert "ie_img_cv1" in case_ids
    assert "qa_q19" in case_ids

    assert (fx["exp_dir"] / "comparison_summary.json").exists()
    assert (fx["exp_dir"] / "comparison_summary.md").exists()
    assert (fx["exp_dir"] / "error_examples.json").exists()


def test_compare_experiments_fails_fast_when_baseline_missing(tmp_path: Path) -> None:
    rc = compare_main(
        [
            "--baseline", str(tmp_path / "missing_baseline.json"),
            "--experiments-dir", str(tmp_path / "experiments"),
        ]
    )
    assert rc == 1


def test_compare_experiments_fails_fast_when_error_artifacts_missing(tmp_path: Path) -> None:
    fx = _seed_comparison_fixture(tmp_path)
    fx["base_ans"].unlink()
    with pytest.raises(FileNotFoundError, match="answers.jsonl"):
        generate_comparison(
            baseline_path=fx["baseline_path"],
            experiments_dir=fx["exp_dir"],
            labels_dir=fx["labels_dir"],
            baseline_extracted_dir=fx["base_ext"],
            baseline_answers_path=fx["base_ans"],
        )


def test_two_phase_extract_reuses_pdf_text_and_orders_parse_before_extract(tmp_path: Path) -> None:
    input_dir = tmp_path / "resumes"
    input_dir.mkdir()
    base_cache_dir = tmp_path / "base_cache"
    base_ext_dir = tmp_path / "base_ext"
    exp_ext_dir = tmp_path / "exp_ext"

    # 1. Pure pdf_text resume (should be reused without OCR or LLM call)
    pdf_path = input_dir / "pdf_text_cv.pdf"
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((50, 80), "Alice Nguyen - Senior Backend Engineer with Python, Docker and PostgreSQL.")
    doc.save(str(pdf_path))
    doc.close()
    pdf_sha = compute_file_sha256(pdf_path)
    _write_json(
        base_cache_dir / "pdf_text_cv.json",
        {
            "resume_id": "pdf_text_cv",
            "source_sha256": pdf_sha,
            "num_pages": 1,
            "pages": [{"resume_id": "pdf_text_cv", "page": 1, "raw_text": "Alice text", "source_type": "pdf_text"}],
        },
    )
    _write_json(
        base_ext_dir / "pdf_text_cv.json",
        _empty_resume("Alice Nguyen", "alice@example.com", None, ["Python"]),
    )

    # 2. Image resume (must run Phase A OCR -> Phase B LLM)
    img_path = input_dir / "img_cv.png"
    Image.new("RGB", (60, 40), (255, 255, 255)).save(img_path)

    events: list[str] = []

    class _OrderedOCR:
        backend_name = "vision"
        model = "qwen3-vl:2b"

        def image_to_text(self, image: Image.Image) -> str:
            events.append("phase_a_ocr")
            return "Bob Tran\nbob@example.com\nSkills: Go, Docker"

    class _OrderedLLM:
        def ensure_available(self) -> None:
            events.append("llm_ensure")

        def chat_json(self, system_prompt: str, user_prompt: str) -> str:
            events.append("phase_b_llm")
            return json.dumps(_empty_resume("Bob Tran", "bob@example.com", None, ["Go", "Docker"]))

    settings = Settings(
        page_cache_dir=tmp_path / "exp_cache" / "pages",
        extracted_cache_dir=tmp_path / "exp_cache" / "extracted",
        index_dir=tmp_path / "exp_index",
        ocr_backend="vision",
        vision_ocr_model="qwen3-vl:2b",
    )

    parse_s, extract_s, split = run_two_phase_extract(
        input_dir=input_dir,
        extracted_out_dir=exp_ext_dir,
        settings=settings,
        reuse_pdf_text_from=base_ext_dir,
        baseline_page_cache_dir=base_cache_dir,
        ocr_engine=_OrderedOCR(),
        llm_client=_OrderedLLM(),
    )

    assert parse_s >= 0.0 and extract_s >= 0.0
    assert split["reused_pdf_text"] == ["pdf_text_cv"]
    assert split["processed"] == ["img_cv"]
    assert events == ["phase_a_ocr", "llm_ensure", "phase_b_llm"]
    assert (exp_ext_dir / "pdf_text_cv.json").exists()
    assert (exp_ext_dir / "img_cv.json").exists()
