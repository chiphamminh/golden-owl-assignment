"""Unit tests for deterministic normalization and token-F1 helpers."""

from __future__ import annotations

import pytest

from src.eval.normalize import (
    exact_match,
    normalize_date,
    normalize_email,
    normalize_gpa,
    normalize_phone,
    normalize_text,
    quote_in_text,
    token_f1,
)


def test_normalize_text_strips_punctuation_and_case() -> None:
    assert normalize_text("  NGUYEN, Tuan-Anh!  ") == "nguyen tuan anh"
    assert normalize_text(None) == ""


def test_normalize_phone_matches_different_formats() -> None:
    assert normalize_phone("+84 912-345-678") == "+84912345678"
    assert normalize_phone("+84 (912) 345 678") == "+84912345678"
    assert exact_match("+84 912-345-678", "+84 912 345 678", kind="phone") == 1.0
    assert exact_match("0912345678", "+84 912 345 678", kind="phone") == 0.0


def test_normalize_email_date_gpa() -> None:
    assert normalize_email("  Tuan.Anh@Gmail.COM ") == "tuan.anh@gmail.com"
    assert exact_match("TUAN.ANH@GMAIL.COM", "tuan.anh@gmail.com", kind="email") == 1.0

    assert normalize_date("2020 / 04") == "2020-04"
    assert normalize_date("2020.04") == "2020-04"
    assert exact_match("Apr  2020", "apr 2020", kind="date") == 1.0

    assert normalize_gpa("3.7 / 4.0") == "3.7/4.0"
    assert exact_match("3.7 / 4.0", "3.7/4.0", kind="gpa") == 1.0


def test_token_f1_partial_and_empty() -> None:
    # 2 overlap out of pred=2, gold=4 -> P=1.0, R=0.5, F1=2/3
    score = token_f1("spring boot", "senior spring boot engineer")
    assert score == pytest.approx(2.0 / 3.0)

    assert token_f1("Java Kotlin", "kotlin java") == pytest.approx(1.0)
    assert token_f1("", "non empty") == 0.0
    assert token_f1("non empty", "") == 0.0
    assert token_f1("", "") == 1.0


def test_quote_in_text_ignores_case_and_punctuation() -> None:
    page = "Designed a reactive payment gateway achieving p99 latency of 38 ms under 50K RPS."
    assert quote_in_text("p99 latency of 38 ms under 50k rps", page) is True
    assert quote_in_text("p99 latency of 12 ms", page) is False
    assert quote_in_text("", page) is False
