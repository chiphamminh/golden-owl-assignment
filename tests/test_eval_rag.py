"""Unit tests for deterministic Retrieval and QA evaluation metrics."""

from __future__ import annotations

import pytest

from src.eval.rag_metrics import evaluate_qa, evaluate_retrieval


def test_retrieval_multi_source_and_mrr_rank_3() -> None:
    gold = [
        {
            "id": "q1",
            "answerable": True,
            "sources": [{"resume_id": "cv1", "page": 1}, {"resume_id": "cv2", "page": 1}],
        },
        {
            "id": "q2",
            "answerable": True,
            "sources": [{"resume_id": "cv3", "page": 2}],
        },
        {
            "id": "q3",
            "answerable": False,
            "sources": [],
        },
    ]
    ranked = {
        # cv1 p1 appears twice -> deduplicated to rank 1; cv2 p1 not in top-3
        "q1": [("cv1", 1), ("cv1", 1), ("cv9", 1), ("cv4", 1)],
        # First gold pair for q2 appears at deduplicated rank 3 -> RR = 1/3
        "q2": [("cv1", 1), ("cv1", 1), ("cv2", 1), ("cv3", 2)],
        "q3": [("cv1", 1)],
    }
    res = evaluate_retrieval(gold, ranked, ks=(1, 3, 5))
    assert res["questions_scored"] == 2
    assert res["recall_at_k"]["1"] == pytest.approx(0.25)  # (0.5 + 0.0) / 2
    assert res["recall_at_k"]["3"] == pytest.approx(0.75)  # (0.5 + 1.0) / 2
    assert res["mrr"] == pytest.approx((1.0 + 1.0 / 3.0) / 2.0, abs=1e-4)


def test_qa_correctness_fake_quote_missing_answer_and_refusal() -> None:
    pages = {
        ("cv1", 1): "Achieved p99 latency of 38 ms under 50K RPS at MoMo.",
    }
    gold = [
        {
            "id": "q1",
            "answerable": True,
            "expected_answer": "p99 latency of 38 ms under 50K RPS",
            "sources": [{"resume_id": "cv1", "page": 1}],
        },
        {
            "id": "q2",
            "answerable": True,
            "expected_answer": "HCMUT University",
            "sources": [{"resume_id": "cv2", "page": 1}],
        },
        {
            "id": "q3",
            "answerable": True,
            "expected_answer": "5 years of Java experience",
            "sources": [{"resume_id": "cv1", "page": 1}],
        },
        {
            "id": "q4",
            "answerable": False,
            "expected_answer": "Not present.",
            "sources": [],
        },
    ]
    answers = {
        "q1": {
            "id": "q1",
            "answer": "p99 latency of 38 ms under 50K RPS",
            "citations": [
                {"resume_id": "cv1", "page": 1, "quote": "p99 latency of 38 ms"},
                {"resume_id": "cv1", "page": 1, "quote": "fabricated quote not on page"},
            ],
            "answerable": True,
        },
        # q2 is missing from answers
        "q3": {
            "id": "q3",
            "answer": "Not found in resumes.",
            "citations": [],
            "answerable": False,
        },
        "q4": {
            "id": "q4",
            "answer": "Not found in resumes.",
            "citations": [],
            "answerable": False,
        },
    }
    res = evaluate_qa(gold, answers, lambda r, p: pages.get((r, p)), correctness_threshold=0.5)
    assert res["answerable_total"] == 3
    assert res["correct_count"] == 1
    assert res["correctness"] == pytest.approx(1.0 / 3.0, abs=1e-4)
    assert res["missing_answers"] == 1
    assert res["total_citations"] == 2
    assert res["valid_citations"] == 1
    assert res["citation_accuracy"] == pytest.approx(0.5)
    assert res["questions_without_citation"] == 2  # q2 missing, q3 empty citations
    assert res["refusal_rate"] == pytest.approx(1.0)
    assert res["false_refusal_count"] == 1
    assert res["false_refusal_rate"] == pytest.approx(1.0 / 3.0, abs=1e-4)
