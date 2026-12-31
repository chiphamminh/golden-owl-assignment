"""Deterministic field-level IE evaluation metrics (micro P/R/F1 + per-field breakdown)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.eval.normalize import exact_match, token_f1

EXACT_FIELD_KINDS: dict[str, str] = {
    "email": "email",
    "phone": "phone",
    "start_date": "date",
    "end_date": "date",
    "date": "date",
    "gpa": "gpa",
}


@dataclass
class Counts:
    score_sum: float = 0.0
    n_gold: int = 0
    n_pred: int = 0

    def add(self, other: "Counts") -> None:
        self.score_sum += other.score_sum
        self.n_gold += other.n_gold
        self.n_pred += other.n_pred

    def to_metrics(self) -> dict[str, Any]:
        precision = self.score_sum / self.n_pred if self.n_pred > 0 else 0.0
        recall = self.score_sum / self.n_gold if self.n_gold > 0 else 0.0
        f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
        return {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "score_sum": round(self.score_sum, 4),
            "n_gold": self.n_gold,
            "n_pred": self.n_pred,
        }


def _is_present(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict)):
        return len(value) > 0
    return True


def _score_scalar(field_name: str, pred_val: Any, gold_val: Any) -> float:
    if not _is_present(pred_val):
        return 0.0
    kind = EXACT_FIELD_KINDS.get(field_name)
    if kind is not None:
        return exact_match(pred_val, gold_val, kind=kind)
    return token_f1(pred_val, gold_val)


def _greedy_match(sim_matrix: list[list[float]]) -> list[tuple[int, int, float]]:
    """Deterministic greedy one-to-one matching maximizing similarity."""
    pairs: list[tuple[float, int, int]] = []
    for gi, row in enumerate(sim_matrix):
        for pi, sim in enumerate(row):
            if sim > 0.0:
                pairs.append((sim, gi, pi))
    pairs.sort(key=lambda item: (-item[0], item[1], item[2]))

    used_g: set[int] = set()
    used_p: set[int] = set()
    matched: list[tuple[int, int, float]] = []
    for sim, gi, pi in pairs:
        if gi in used_g or pi in used_p:
            continue
        used_g.add(gi)
        used_p.add(pi)
        matched.append((gi, pi, sim))
    return matched


def _score_string_list(pred_list: Any, gold_list: list[Any]) -> Counts:
    g_items = [x for x in gold_list if _is_present(x)]
    p_items = [x for x in (pred_list or []) if _is_present(x)] if isinstance(pred_list, list) else []

    if not g_items:
        return Counts()

    sim_matrix = [[token_f1(pv, gv) for pv in p_items] for gv in g_items]
    matched = _greedy_match(sim_matrix)
    score_sum = sum(sim for _, _, sim in matched)
    return Counts(score_sum=score_sum, n_gold=len(g_items), n_pred=len(p_items))


def _count_object_gold_units(obj: dict[str, Any]) -> int:
    total = 0
    for val in obj.values():
        if not _is_present(val):
            continue
        if isinstance(val, list):
            total += sum(1 for item in val if _is_present(item))
        else:
            total += 1
    return total


def _count_object_pred_units(obj: dict[str, Any], allowed_keys: set[str]) -> int:
    total = 0
    for key, val in obj.items():
        if key not in allowed_keys or not _is_present(val):
            continue
        if isinstance(val, list):
            total += sum(1 for item in val if _is_present(item))
        else:
            total += 1
    return total


def _score_object_pair(pred_obj: dict[str, Any], gold_obj: dict[str, Any]) -> Counts:
    counts = Counts()
    for key, g_val in gold_obj.items():
        if not _is_present(g_val):
            continue
        p_val = pred_obj.get(key)
        if isinstance(g_val, list):
            counts.add(_score_string_list(p_val, g_val))
        else:
            counts.n_gold += 1
            if _is_present(p_val):
                counts.n_pred += 1
                counts.score_sum += _score_scalar(key, p_val, g_val)
    return counts


def _object_pair_similarity(pred_obj: dict[str, Any], gold_obj: dict[str, Any]) -> float:
    counts = _score_object_pair(pred_obj, gold_obj)
    if counts.n_gold == 0:
        return 0.0
    return counts.score_sum / counts.n_gold


def _score_object_list(pred_list: Any, gold_list: list[Any]) -> Counts:
    g_objs = [x for x in gold_list if isinstance(x, dict) and _is_present(x)]
    p_objs = (
        [x for x in (pred_list or []) if isinstance(x, dict) and _is_present(x)]
        if isinstance(pred_list, list)
        else []
    )
    if not g_objs:
        return Counts()

    # Only fields present (and non-empty) in at least one gold object of this list count in n_pred.
    allowed_keys: set[str] = set()
    for g_obj in g_objs:
        for key, val in g_obj.items():
            if _is_present(val):
                allowed_keys.add(key)

    sim_matrix = [[_object_pair_similarity(p_obj, g_obj) for p_obj in p_objs] for g_obj in g_objs]
    matched = _greedy_match(sim_matrix)
    matched_g = {gi for gi, _, _ in matched}
    matched_p = {pi for _, pi, _ in matched}

    counts = Counts()
    for gi, pi, _ in matched:
        counts.add(_score_object_pair(p_objs[pi], g_objs[gi]))
    for gi, g_obj in enumerate(g_objs):
        if gi not in matched_g:
            counts.n_gold += _count_object_gold_units(g_obj)
    for pi, p_obj in enumerate(p_objs):
        if pi not in matched_p:
            counts.n_pred += _count_object_pred_units(p_obj, allowed_keys)
    return counts


def score_resume_ie(pred: dict[str, Any], gold: dict[str, Any]) -> tuple[Counts, dict[str, Counts]]:
    """Score a single predicted resume JSON against its ground truth object."""
    total = Counts()
    per_field: dict[str, Counts] = {}

    for field, g_val in gold.items():
        if not _is_present(g_val):
            continue
        p_val = pred.get(field) if isinstance(pred, dict) else None
        if isinstance(g_val, list):
            if any(isinstance(item, dict) for item in g_val):
                c = _score_object_list(p_val, g_val)
            else:
                c = _score_string_list(p_val, g_val)
        else:
            c = Counts(
                score_sum=_score_scalar(field, p_val, g_val) if _is_present(p_val) else 0.0,
                n_gold=1,
                n_pred=1 if _is_present(p_val) else 0,
            )
        per_field[field] = c
        total.add(c)

    return total, per_field


def evaluate_ie(
    predictions: dict[str, dict[str, Any]],
    gold_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Evaluate IE predictions across all resumes present in ground truth."""
    total = Counts()
    per_field_counts: dict[str, Counts] = {}
    resumes_scored = 0

    for resume_id in sorted(gold_by_id):
        gold = gold_by_id[resume_id]
        if not isinstance(gold, dict):
            continue
        pred = predictions.get(resume_id) or {}
        resumes_scored += 1
        r_total, r_fields = score_resume_ie(pred, gold)
        total.add(r_total)
        for field, c in r_fields.items():
            if field not in per_field_counts:
                per_field_counts[field] = Counts()
            per_field_counts[field].add(c)

    result = total.to_metrics()
    result["per_field"] = {
        field: per_field_counts[field].to_metrics()
        for field in sorted(per_field_counts)
    }
    result["resumes_scored"] = resumes_scored
    result["resumes_total_gold"] = len(gold_by_id)
    result["resumes_total_pred"] = len(predictions)
    return result
