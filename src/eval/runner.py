"""Evaluation runner: loads artifacts, computes IE/Retrieval/QA metrics, writes JSON."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.config import Settings
from src.eval.ie_metrics import evaluate_ie
from src.eval.rag_metrics import (
    DEFAULT_CORRECTNESS_THRESHOLD,
    DEFAULT_KS,
    evaluate_qa,
    evaluate_retrieval,
)
from src.rag.indexer import Embedder, LoadedIndex, SentenceTransformerEmbedder, load_index
from src.rag.retriever import rank_chunks_for_eval

FORMULAS: dict[str, str] = {
    "ie_precision": "sum(s_i) / N_pred, where s_i in [0,1] is the field/element match score and N_pred counts non-empty predicted units only within fields present in ground truth.",
    "ie_recall": "sum(s_i) / N_gold, where N_gold counts all non-empty ground-truth units (missing/null/empty predictions receive s_i = 0).",
    "ie_f1": "2 * (ie_precision * ie_recall) / (ie_precision + ie_recall), micro-averaged across all scored resumes.",
    "ie_field_matching": "Normalized exact match (0/1) for email, phone, start_date, end_date, date, gpa; multiset token-F1 for text fields; greedy one-to-one element matching for string and object arrays.",
    "retrieval_recall_at_k": "Mean over answerable questions of |gold_pairs ∩ top_k_dedup_pairs| / |gold_pairs|, using (resume_id, page) pairs ordered by first appearance from rank_chunks_for_eval.",
    "retrieval_mrr": "Mean over answerable questions of 1 / rank of the first gold (resume_id, page) pair in deduplicated retrieved results (0 if absent). Note: multi-candidate retrieval may return > top_k chunks before deduplication.",
    "qa_correctness": "Fraction of answerable questions with multiset token-F1(answer, expected_answer) >= correctness_threshold (false refusals and missing answers score 0).",
    "qa_mean_token_f1": "Mean multiset token-F1 between normalized answer and expected_answer over all answerable questions.",
    "qa_citation_accuracy": "valid_citations / total_citations over answerable questions, where a citation is valid iff (resume_id, page) is in gold sources and normalized quote is a substring of that page's raw text.",
    "qa_refusal_rate": "count(gold answerable=false AND pred answerable=false) / count(gold answerable=false).",
    "qa_false_refusal_rate": "count(gold answerable=true AND pred answerable=false) / count(gold answerable=true).",
}


def _load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            stripped = line.strip()
            if not stripped:
                continue
            rows.append(json.loads(stripped))
    return rows


def _require_path(path: Path, label: str) -> None:
    if not path.exists():
        raise FileNotFoundError(f"Missing required {label}: {path}")


def _load_extracted_predictions(extracted_dir: Path) -> dict[str, dict[str, Any]]:
    preds: dict[str, dict[str, Any]] = {}
    for file_path in sorted(extracted_dir.glob("*.json")):
        data = _load_json(file_path)
        if isinstance(data, dict):
            preds[file_path.stem] = data
    return preds


def run_evaluation(
    *,
    labels_dir: Path,
    output_path: Path,
    settings: Settings,
    extracted_dir: Path = Path("outputs/extracted"),
    answers_path: Path = Path("outputs/answers.jsonl"),
    index_dir: Path | None = None,
    snapshot_path: Path | None = None,
    ks: tuple[int, ...] = DEFAULT_KS,
    correctness_threshold: float = DEFAULT_CORRECTNESS_THRESHOLD,
    loaded_index: LoadedIndex | None = None,
    embedder: Embedder | None = None,
) -> dict[str, Any]:
    """Run deterministic IE, Retrieval, and QA evaluation and write JSON output."""
    ie_gold_path = labels_dir / "ie_gold.json"
    qa_gold_path = labels_dir / "qa_gold.jsonl"
    resolved_index_dir = index_dir if index_dir is not None else settings.index_dir

    _require_path(ie_gold_path, "IE gold labels file")
    _require_path(qa_gold_path, "QA gold labels file")
    _require_path(extracted_dir, "extracted resumes directory")
    _require_path(answers_path, "QA answers JSONL file")
    if loaded_index is None:
        _require_path(resolved_index_dir / "vectors.faiss", "FAISS index file")
        _require_path(resolved_index_dir / "store.json", "index metadata store file")

    ie_gold = _load_json(ie_gold_path)
    qa_gold = _load_jsonl(qa_gold_path)
    predictions = _load_extracted_predictions(extracted_dir)
    answer_rows = _load_jsonl(answers_path)
    answers_by_id = {str(row.get("id", "")): row for row in answer_rows}

    if loaded_index is None:
        loaded_index = load_index(resolved_index_dir)
    if embedder is None:
        embedder = SentenceTransformerEmbedder(settings.embedding_model)

    ie_metrics = evaluate_ie(predictions, ie_gold)

    max_k = max(ks)
    ranked_pairs_by_id: dict[str, list[tuple[str, int]]] = {}
    for q in qa_gold:
        if not q.get("answerable", False):
            continue
        qid = str(q.get("id", ""))
        chunks = rank_chunks_for_eval(
            loaded_index,
            embedder,
            str(q.get("question", "")),
            top_k=max_k,
            retrieval_mode=settings.retrieval_mode,
            rrf_k=settings.rrf_k,
            bm25_weight=settings.bm25_weight,
            strict_term_filter=settings.strict_term_filter,
        )
        ranked_pairs_by_id[qid] = [(rc.chunk.resume_id, rc.chunk.page) for rc in chunks]

    retrieval_metrics = evaluate_retrieval(qa_gold, ranked_pairs_by_id, ks=ks)
    qa_metrics = evaluate_qa(
        qa_gold,
        answers_by_id,
        loaded_index.get_page_text,
        correctness_threshold=correctness_threshold,
    )

    report: dict[str, Any] = {
        "ie": ie_metrics,
        "retrieval": retrieval_metrics,
        "qa": qa_metrics,
        "config": {
            "ks": list(ks),
            "correctness_threshold": correctness_threshold,
            "embedding_model": settings.embedding_model,
            "labels_dir": str(labels_dir).replace("\\", "/"),
            "extracted_dir": str(extracted_dir).replace("\\", "/"),
            "answers_path": str(answers_path).replace("\\", "/"),
            "index_dir": str(resolved_index_dir).replace("\\", "/"),
        },
        "coverage": {
            "ie_resumes": f"{ie_metrics['resumes_scored']}/{ie_metrics['resumes_total_pred']}",
            "ie_resumes_scored": ie_metrics["resumes_scored"],
            "ie_resumes_total_gold": ie_metrics["resumes_total_gold"],
            "ie_resumes_total_pred": ie_metrics["resumes_total_pred"],
            "qa_questions_total": len(qa_gold),
            "qa_answerable_total": qa_metrics["answerable_total"],
            "qa_unanswerable_total": qa_metrics["unanswerable_total"],
        },
        "formulas": FORMULAS,
    }

    serialized = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(serialized, encoding="utf-8")

    if snapshot_path is not None:
        snapshot_path.parent.mkdir(parents=True, exist_ok=True)
        snapshot_path.write_text(serialized, encoding="utf-8")

    return report
