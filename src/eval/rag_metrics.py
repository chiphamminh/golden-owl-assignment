"""Deterministic Retrieval (Recall@K, MRR) and Grounded QA evaluation metrics."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from src.eval.normalize import quote_in_text, token_f1

DEFAULT_KS: tuple[int, ...] = (1, 3, 5, 10)
DEFAULT_CORRECTNESS_THRESHOLD: float = 0.5


def deduplicate_pairs(pairs: list[tuple[str, int]]) -> list[tuple[str, int]]:
    """Deduplicate (resume_id, page) pairs while preserving first-appearance order."""
    seen: set[tuple[str, int]] = set()
    ordered: list[tuple[str, int]] = []
    for resume_id, page in pairs:
        key = (str(resume_id), int(page))
        if key not in seen:
            seen.add(key)
            ordered.append(key)
    return ordered


def _gold_source_set(question: dict[str, Any]) -> set[tuple[str, int]]:
    sources = question.get("sources") or []
    result: set[tuple[str, int]] = set()
    for src in sources:
        if not isinstance(src, dict):
            continue
        rid = src.get("resume_id")
        page = src.get("page")
        if rid is not None and page is not None:
            result.add((str(rid), int(page)))
    return result


def evaluate_retrieval(
    gold_questions: list[dict[str, Any]],
    ranked_pairs_by_id: dict[str, list[tuple[str, int]]],
    *,
    ks: tuple[int, ...] = DEFAULT_KS,
) -> dict[str, Any]:
    """Compute Recall@K and MRR over (resume_id, page) pairs for answerable questions."""
    recall_sums: dict[int, float] = {k: 0.0 for k in ks}
    rr_sum = 0.0
    scored = 0

    for q in gold_questions:
        if not q.get("answerable", False):
            continue
        gold_pairs = _gold_source_set(q)
        if not gold_pairs:
            continue

        scored += 1
        qid = str(q.get("id", ""))
        ranked = deduplicate_pairs(ranked_pairs_by_id.get(qid, []))

        for k in ks:
            top_k = set(ranked[:k])
            recall_sums[k] += len(gold_pairs & top_k) / len(gold_pairs)

        rr = 0.0
        for rank_idx, pair in enumerate(ranked, start=1):
            if pair in gold_pairs:
                rr = 1.0 / rank_idx
                break
        rr_sum += rr

    denom = float(scored) if scored > 0 else 1.0
    return {
        "recall_at_k": {str(k): round(recall_sums[k] / denom, 4) if scored > 0 else 0.0 for k in ks},
        "mrr": round(rr_sum / denom, 4) if scored > 0 else 0.0,
        "questions_scored": scored,
    }


def evaluate_qa(
    gold_questions: list[dict[str, Any]],
    answers_by_id: dict[str, dict[str, Any]],
    get_page_text: Callable[[str, int], str | None],
    *,
    correctness_threshold: float = DEFAULT_CORRECTNESS_THRESHOLD,
) -> dict[str, Any]:
    """Compute answer correctness, citation accuracy, refusal rate, and false refusal rate."""
    answerable_total = 0
    unanswerable_total = 0
    missing_answers = 0

    f1_sum = 0.0
    correct_count = 0
    false_refusal_count = 0

    total_citations = 0
    valid_citations = 0
    questions_without_citation = 0

    refused_count = 0

    for q in gold_questions:
        qid = str(q.get("id", ""))
        gold_answerable = bool(q.get("answerable", False))
        pred = answers_by_id.get(qid)

        if not gold_answerable:
            unanswerable_total += 1
            if pred is None:
                missing_answers += 1
            elif pred.get("answerable") is False:
                refused_count += 1
            continue

        answerable_total += 1
        gold_sources = _gold_source_set(q)

        if pred is None:
            missing_answers += 1
            questions_without_citation += 1
            continue

        pred_answerable = bool(pred.get("answerable", False))
        if not pred_answerable:
            false_refusal_count += 1
            f1 = 0.0
        else:
            f1 = token_f1(pred.get("answer"), q.get("expected_answer"))

        f1_sum += f1
        if f1 >= correctness_threshold:
            correct_count += 1

        citations = pred.get("citations") or []
        if not isinstance(citations, list) or len(citations) == 0:
            questions_without_citation += 1
            continue

        for cit in citations:
            total_citations += 1
            if not isinstance(cit, dict):
                continue
            rid = cit.get("resume_id")
            page = cit.get("page")
            quote = cit.get("quote")
            if rid is None or page is None:
                continue
            pair = (str(rid), int(page))
            if pair not in gold_sources:
                continue
            page_text = get_page_text(pair[0], pair[1])
            if page_text and quote_in_text(quote, page_text):
                valid_citations += 1

    ans_denom = float(answerable_total) if answerable_total > 0 else 1.0
    unans_denom = float(unanswerable_total) if unanswerable_total > 0 else 1.0

    return {
        "correctness": round(correct_count / ans_denom, 4) if answerable_total > 0 else 0.0,
        "mean_token_f1": round(f1_sum / ans_denom, 4) if answerable_total > 0 else 0.0,
        "correct_count": correct_count,
        "answerable_total": answerable_total,
        "correctness_threshold": correctness_threshold,
        "citation_accuracy": round(valid_citations / total_citations, 4) if total_citations > 0 else 0.0,
        "valid_citations": valid_citations,
        "total_citations": total_citations,
        "questions_without_citation": questions_without_citation,
        "refusal_rate": round(refused_count / unans_denom, 4) if unanswerable_total > 0 else 0.0,
        "refused_count": refused_count,
        "unanswerable_total": unanswerable_total,
        "false_refusal_rate": round(false_refusal_count / ans_denom, 4) if answerable_total > 0 else 0.0,
        "false_refusal_count": false_refusal_count,
        "missing_answers": missing_answers,
    }
