#!/usr/bin/env python3
"""Aggregate baseline + Task 2 experiment JSONs into Before/After tables & error examples."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.eval.ie_metrics import evaluate_ie  # noqa: E402
from src.eval.rag_metrics import token_f1  # noqa: E402

_IGNORED_RESULT_FILES = {"comparison_summary.json", "error_examples.json"}
_TARGET_QA_IDS = ("q07", "q08", "q09", "q10", "q11", "q12", "q15", "q16", "q17", "q19")


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped:
            rows.append(json.loads(stripped))
    return rows


def _extract_row(exp_id: str, report: dict[str, Any], baseline: dict[str, Any] | None) -> dict[str, Any]:
    ie = report["ie"]
    ret = report["retrieval"]
    r_at_k = ret["recall_at_k"]
    qa = report["qa"]
    timings = report.get("timings") or {}

    row: dict[str, Any] = {
        "experiment_id": exp_id,
        "ie_precision": ie["precision"],
        "ie_recall": ie["recall"],
        "ie_f1": ie["f1"],
        "recall_at_1": r_at_k.get("1"),
        "recall_at_3": r_at_k.get("3"),
        "recall_at_5": r_at_k.get("5"),
        "recall_at_10": r_at_k.get("10"),
        "mrr": ret["mrr"],
        "qa_correctness": qa["correctness"],
        "qa_mean_token_f1": qa["mean_token_f1"],
        "citation_accuracy": qa["citation_accuracy"],
        "refusal_rate": qa["refusal_rate"],
        "false_refusal_rate": qa["false_refusal_rate"],
        "parse_s": timings.get("parse_s"),
        "extract_s": timings.get("extract_s"),
        "index_s": timings.get("index_s"),
        "retrieval_ms_per_query": timings.get("retrieval_ms_per_query"),
        "qa_s_per_query": timings.get("qa_s_per_query"),
        "cost_usd": report.get("cost_usd", 0.0),
    }

    if baseline is not None:
        b_ie = baseline["ie"]
        b_ret = baseline["retrieval"]
        b_r = b_ret["recall_at_k"]
        b_qa = baseline["qa"]
        row["delta_vs_baseline"] = {
            "ie_f1": round(ie["f1"] - b_ie["f1"], 4),
            "recall_at_5": round(r_at_k.get("5", 0.0) - b_r.get("5", 0.0), 4),
            "mrr": round(ret["mrr"] - b_ret["mrr"], 4),
            "qa_correctness": round(qa["correctness"] - b_qa["correctness"], 4),
            "citation_accuracy": round(qa["citation_accuracy"] - b_qa["citation_accuracy"], 4),
            "refusal_rate": round(qa["refusal_rate"] - b_qa["refusal_rate"], 4),
            "false_refusal_rate": round(qa["false_refusal_rate"] - b_qa["false_refusal_rate"], 4),
        }
    else:
        row["delta_vs_baseline"] = None
    return row


def _fmt_metric(val: float | None, delta: float | None = None) -> str:
    if val is None:
        return "—"
    base = f"{val:.4f}"
    if delta is None:
        return base
    sign = "+" if delta > 0 else ""
    return f"{base} ({sign}{delta:.4f})"


def _fmt_num(val: float | None, suffix: str = "") -> str:
    if val is None:
        return "—"
    return f"{val:.2f}{suffix}"


def _render_markdown(rows: list[dict[str, Any]]) -> str:
    lines = [
        "# Task 2 Experiment Comparison Summary",
        "",
        "| Experiment | IE F1 (P / R) | Recall@5 | MRR | QA Corr | Cite Acc | Refusal | False Ref | Retr ms/q | QA s/q | Parse s | Extract s | Cost |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        d = r.get("delta_vs_baseline") or {}
        ie_cell = f"{_fmt_metric(r['ie_f1'], d.get('ie_f1'))} ({r['ie_precision']:.4f}/{r['ie_recall']:.4f})"
        cost = f"${float(r['cost_usd']):.2f}"
        lines.append(
            f"| `{r['experiment_id']}` | {ie_cell} | "
            f"{_fmt_metric(r['recall_at_5'], d.get('recall_at_5'))} | "
            f"{_fmt_metric(r['mrr'], d.get('mrr'))} | "
            f"{_fmt_metric(r['qa_correctness'], d.get('qa_correctness'))} | "
            f"{_fmt_metric(r['citation_accuracy'], d.get('citation_accuracy'))} | "
            f"{_fmt_metric(r['refusal_rate'], d.get('refusal_rate'))} | "
            f"{_fmt_metric(r['false_refusal_rate'], d.get('false_refusal_rate'))} | "
            f"{_fmt_num(r['retrieval_ms_per_query'])} | "
            f"{_fmt_num(r['qa_s_per_query'])} | "
            f"{_fmt_num(r['parse_s'])} | "
            f"{_fmt_num(r['extract_s'])} | "
            f"{cost} |"
        )
    lines.append("")
    return "\n".join(lines)


def _load_extracted_dir(extracted_dir: Path) -> dict[str, dict[str, Any]]:
    preds: dict[str, dict[str, Any]] = {}
    for p in sorted(extracted_dir.glob("*.json")):
        obj = _load_json(p)
        if isinstance(obj, dict):
            preds[p.stem] = obj
    return preds


def _extract_error_examples(
    *,
    labels_dir: Path,
    baseline_extracted_dir: Path,
    baseline_answers_path: Path,
    exp_id: str,
    exp_extracted_dir: Path,
    exp_answers_path: Path,
) -> list[dict[str, Any]]:
    for req in (
        labels_dir / "ie_gold.json",
        labels_dir / "qa_gold.jsonl",
        baseline_extracted_dir,
        baseline_answers_path,
        exp_extracted_dir,
        exp_answers_path,
    ):
        if not req.exists():
            raise FileNotFoundError(f"Missing required artifact for error comparison: {req}")

    ie_gold = _load_json(labels_dir / "ie_gold.json")
    qa_gold = _load_jsonl(labels_dir / "qa_gold.jsonl")
    base_ie = _load_extracted_dir(baseline_extracted_dir)
    exp_ie = _load_extracted_dir(exp_extracted_dir)
    base_qa = {str(r["id"]): r for r in _load_jsonl(baseline_answers_path)}
    exp_qa = {str(r["id"]): r for r in _load_jsonl(exp_answers_path)}

    examples: list[dict[str, Any]] = []

    # 1. Per-resume IE error comparisons (prioritize lowest baseline F1 resumes)
    ie_candidates: list[tuple[float, str, float]] = []
    for rid, gold_rec in ie_gold.items():
        if rid not in base_ie or rid not in exp_ie:
            continue
        b_score = evaluate_ie({rid: base_ie[rid]}, {rid: gold_rec})["f1"]
        e_score = evaluate_ie({rid: exp_ie[rid]}, {rid: gold_rec})["f1"]
        ie_candidates.append((b_score, rid, e_score))
    ie_candidates.sort(key=lambda item: item[0])

    for b_f1, rid, e_f1 in ie_candidates[:3]:
        gold_rec = ie_gold[rid]
        b_rec = base_ie[rid]
        e_rec = exp_ie[rid]
        examples.append(
            {
                "case_id": f"ie_{rid}",
                "category": "ie_ocr_error",
                "experiment_id": exp_id,
                "gold": {
                    "email": gold_rec.get("email"),
                    "phone": gold_rec.get("phone"),
                    "n_skills": len(gold_rec.get("skills") or []),
                },
                "before": {
                    "email": b_rec.get("email"),
                    "phone": b_rec.get("phone"),
                    "n_skills": len(b_rec.get("skills") or []),
                },
                "after": {
                    "email": e_rec.get("email"),
                    "phone": e_rec.get("phone"),
                    "n_skills": len(e_rec.get("skills") or []),
                },
                "metric_before": {"ie_f1": b_f1},
                "metric_after": {"ie_f1": e_f1},
                "notes": f"IE F1 changed {b_f1:.4f} -> {e_f1:.4f} ({e_f1 - b_f1:+.4f}).",
            }
        )

    # 2. Per-question QA error comparisons (prioritize diagnosed q07-q19 + worst baseline F1)
    gold_by_id = {str(q["id"]): q for q in qa_gold}
    ordered_qids = [qid for qid in _TARGET_QA_IDS if qid in gold_by_id]
    for q in qa_gold:
        qid = str(q["id"])
        if qid not in ordered_qids:
            ordered_qids.append(qid)

    qa_added = 0
    for qid in ordered_qids:
        if qid not in base_qa or qid not in exp_qa:
            continue
        q = gold_by_id[qid]
        b_ans = base_qa[qid]
        e_ans = exp_qa[qid]
        is_answerable = bool(q.get("answerable", False))
        expected = str(q.get("expected_answer") or "")
        b_f1 = round(token_f1(str(b_ans.get("answer") or ""), expected), 4) if is_answerable else None
        e_f1 = round(token_f1(str(e_ans.get("answer") or ""), expected), 4) if is_answerable else None

        changed = (
            b_ans.get("answerable") != e_ans.get("answerable")
            or (b_f1 is not None and e_f1 is not None and abs(e_f1 - b_f1) >= 0.05)
            or (is_answerable and b_f1 is not None and b_f1 < 0.5)
            or (not is_answerable and b_ans.get("answerable") is True)
        )
        if not changed and qa_added >= 4:
            continue

        examples.append(
            {
                "case_id": f"qa_{qid}",
                "category": "qa_refusal" if not is_answerable else str(q.get("type") or "qa_error"),
                "experiment_id": exp_id,
                "question": q.get("question"),
                "gold": {
                    "answerable": is_answerable,
                    "expected_answer": expected,
                },
                "before": {
                    "answerable": b_ans.get("answerable"),
                    "answer": b_ans.get("answer"),
                    "n_citations": len(b_ans.get("citations") or []),
                },
                "after": {
                    "answerable": e_ans.get("answerable"),
                    "answer": e_ans.get("answer"),
                    "n_citations": len(e_ans.get("citations") or []),
                },
                "metric_before": {"token_f1": b_f1},
                "metric_after": {"token_f1": e_f1},
                "notes": (
                    "Refusal alignment check"
                    if not is_answerable
                    else f"token_f1 {b_f1:.4f} -> {e_f1:.4f}"
                ),
            }
        )
        qa_added += 1
        if len(examples) >= 10:
            break

    return examples


def generate_comparison(
    *,
    baseline_path: Path = Path("results/baseline_metrics.json"),
    experiments_dir: Path = Path("results/experiments"),
    labels_dir: Path = Path("labels"),
    baseline_extracted_dir: Path = Path("outputs/extracted"),
    baseline_answers_path: Path = Path("outputs/answers.jsonl"),
    outputs_experiments_dir: Path = Path("outputs/experiments"),
    error_exp_id: str | None = None,
) -> tuple[dict[str, Any], str, list[dict[str, Any]]]:
    if not baseline_path.exists():
        raise FileNotFoundError(f"Missing baseline metrics snapshot: {baseline_path}")
    if not experiments_dir.is_dir():
        raise FileNotFoundError(f"Experiments results directory not found: {experiments_dir}")

    exp_files = sorted(
        p for p in experiments_dir.glob("*.json") if p.name not in _IGNORED_RESULT_FILES
    )
    if not exp_files:
        raise FileNotFoundError(f"No experiment result JSON files found in {experiments_dir}")

    baseline = _load_json(baseline_path)
    rows = [_extract_row("baseline", baseline, None)]
    exp_reports: dict[str, dict[str, Any]] = {}

    for p in exp_files:
        report = _load_json(p)
        exp_id = str(report.get("experiment_id") or p.stem)
        exp_reports[exp_id] = report
        rows.append(_extract_row(exp_id, report, baseline))

    summary_payload = {
        "baseline_path": str(baseline_path).replace("\\", "/"),
        "rows": rows,
    }
    markdown = _render_markdown(rows)

    experiments_dir.mkdir(parents=True, exist_ok=True)
    (experiments_dir / "comparison_summary.json").write_text(
        json.dumps(summary_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (experiments_dir / "comparison_summary.md").write_text(markdown, encoding="utf-8")

    # Pick target experiment for real error comparison (prefer exp_combined if present).
    target_exp_id = error_exp_id
    if target_exp_id is None:
        if "exp_combined" in exp_reports:
            target_exp_id = "exp_combined"
        else:
            target_exp_id = next(iter(exp_reports))

    if target_exp_id not in exp_reports:
        raise FileNotFoundError(f"Target experiment '{target_exp_id}' not found in {experiments_dir}")

    target_report = exp_reports[target_exp_id]
    cfg = target_report.get("config") or {}
    exp_extracted_dir = Path(cfg.get("extracted_dir") or (outputs_experiments_dir / target_exp_id / "extracted"))
    exp_answers_path = Path(cfg.get("answers_path") or (outputs_experiments_dir / target_exp_id / "answers.jsonl"))

    examples = _extract_error_examples(
        labels_dir=labels_dir,
        baseline_extracted_dir=baseline_extracted_dir,
        baseline_answers_path=baseline_answers_path,
        exp_id=target_exp_id,
        exp_extracted_dir=exp_extracted_dir,
        exp_answers_path=exp_answers_path,
    )
    (experiments_dir / "error_examples.json").write_text(
        json.dumps(
            {
                "baseline_path": str(baseline_path).replace("\\", "/"),
                "compared_experiment": target_exp_id,
                "count": len(examples),
                "examples": examples,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    return summary_payload, markdown, examples


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate Before/After comparison and error examples.")
    parser.add_argument("--baseline", default="results/baseline_metrics.json")
    parser.add_argument("--experiments-dir", default="results/experiments")
    parser.add_argument("--labels-dir", default="labels")
    parser.add_argument("--baseline-extracted-dir", default="outputs/extracted")
    parser.add_argument("--baseline-answers", default="outputs/answers.jsonl")
    parser.add_argument("--outputs-experiments-dir", default="outputs/experiments")
    parser.add_argument("--error-exp-id", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        _, markdown, examples = generate_comparison(
            baseline_path=Path(args.baseline),
            experiments_dir=Path(args.experiments_dir),
            labels_dir=Path(args.labels_dir),
            baseline_extracted_dir=Path(args.baseline_extracted_dir),
            baseline_answers_path=Path(args.baseline_answers),
            outputs_experiments_dir=Path(args.outputs_experiments_dir),
            error_exp_id=args.error_exp_id,
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(markdown)
    print(f"Wrote {args.experiments_dir}/comparison_summary.json, comparison_summary.md, error_examples.json ({len(examples)} cases).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
