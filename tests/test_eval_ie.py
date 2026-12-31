"""Unit tests for deterministic field-level IE evaluation metrics."""

from __future__ import annotations

import pytest

from src.eval.ie_metrics import evaluate_ie


def test_ie_ignores_fields_not_in_gold_and_extra_resumes() -> None:
    gold = {
        "cv_1": {
            "name": "Nguyen Tuan Anh",
            "email": "a@example.com",
            "phone": "+84 912 345 678",
        }
    }
    preds = {
        "cv_1": {
            "name": "NGUYEN TUAN ANH",
            "email": "A@EXAMPLE.COM",
            "phone": "+84 912-345-678",
            "skills": ["Python", "Docker"],  # not in gold -> ignored
        },
        "cv_extra": {
            "name": "Someone Else",
            "email": "wrong@example.com",
        },
    }
    res = evaluate_ie(preds, gold)
    assert res["precision"] == pytest.approx(1.0)
    assert res["recall"] == pytest.approx(1.0)
    assert res["f1"] == pytest.approx(1.0)
    assert res["resumes_scored"] == 1
    assert res["resumes_total_pred"] == 2
    assert "skills" not in res["per_field"]


def test_ie_missing_field_counts_zero_in_recall() -> None:
    gold = {"cv_1": {"name": "Alice Smith", "email": "alice@example.com"}}
    preds = {"cv_1": {"name": "Alice Smith", "email": None}}

    res = evaluate_ie(preds, gold)
    assert res["recall"] == pytest.approx(0.5)
    assert res["precision"] == pytest.approx(1.0)
    assert res["per_field"]["email"]["score_sum"] == 0.0
    assert res["per_field"]["email"]["n_gold"] == 1
    assert res["per_field"]["email"]["n_pred"] == 0


def test_ie_string_array_matching_with_missing_and_extra() -> None:
    gold = {"cv_1": {"skills": [f"skill{i}" for i in range(10)]}}
    preds = {"cv_1": {"skills": [f"skill{i}" for i in range(8)] + ["extra1", "extra2"]}}

    res = evaluate_ie(preds, gold)
    assert res["recall"] == pytest.approx(0.8)
    assert res["precision"] == pytest.approx(0.8)
    assert res["f1"] == pytest.approx(0.8)
    assert res["per_field"]["skills"]["n_gold"] == 10
    assert res["per_field"]["skills"]["n_pred"] == 10


def test_ie_object_array_matches_and_ignores_extra_subfield() -> None:
    gold = {
        "cv_1": {
            "education": [
                {
                    "degree": "B.Eng. Computer Science",
                    "institution": "HCMUT",
                    "gpa": "3.7/4.0",
                }
            ]
        }
    }
    preds = {
        "cv_1": {
            "education": [
                {
                    "degree": "B.Eng. Computer Science",
                    "institution": "HCMUT",
                    "gpa": "3.7 / 4.0",
                    "start_date": "2009",  # not in gold -> ignored
                }
            ]
        }
    }
    res = evaluate_ie(preds, gold)
    assert res["precision"] == pytest.approx(1.0)
    assert res["recall"] == pytest.approx(1.0)
    assert res["f1"] == pytest.approx(1.0)


def test_ie_unmatched_pred_object_reduces_precision() -> None:
    gold = {
        "cv_1": {
            "certifications": [
                {"name": "AWS SAA", "issuer": "Amazon", "date": "2022"}
            ]
        }
    }
    preds = {
        "cv_1": {
            "certifications": [
                {"name": "AWS SAA", "issuer": "Amazon", "date": "2022"},
                {"name": "CKA", "issuer": "CNCF", "date": "2023"},
            ]
        }
    }
    res = evaluate_ie(preds, gold)
    assert res["recall"] == pytest.approx(1.0)
    assert res["precision"] == pytest.approx(0.5)
    assert res["n_gold"] == 3
    assert res["n_pred"] == 6
