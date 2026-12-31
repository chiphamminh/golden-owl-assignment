"""Deterministic text and structured-field normalization utilities."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

_PUNCT_RE = re.compile(r"[^\w\s]+", re.UNICODE)
_WS_RE = re.compile(r"\s+")
_PHONE_STRIP_RE = re.compile(r"[^\d+]")
_DATE_SEP_RE = re.compile(r"\s*[/.\-\u2013\u2014]+\s*")


def _to_str(value: object | None) -> str:
    if value is None:
        return ""
    return unicodedata.normalize("NFKC", str(value))


def normalize_text(value: object | None) -> str:
    """NFKC-normalize, lowercase, strip punctuation, and collapse whitespace."""
    text = _to_str(value).lower()
    text = text.replace("_", " ")
    text = _PUNCT_RE.sub(" ", text)
    return _WS_RE.sub(" ", text).strip()


def normalize_email(value: object | None) -> str:
    """Normalize an email address for exact comparison."""
    return _WS_RE.sub("", _to_str(value).strip().lower())


def normalize_phone(value: object | None) -> str:
    """Keep only digits and '+' characters."""
    text = _to_str(value).strip()
    cleaned = _PHONE_STRIP_RE.sub("", text)
    if "+" in cleaned:
        # Preserve only a leading '+' if present.
        has_leading_plus = cleaned.startswith("+")
        digits = cleaned.replace("+", "")
        return f"+{digits}" if has_leading_plus else digits
    return cleaned


def normalize_date(value: object | None) -> str:
    """Lowercase, collapse whitespace, and unify date separators to '-'."""
    text = _to_str(value).strip().lower()
    text = _DATE_SEP_RE.sub("-", text)
    text = _WS_RE.sub(" ", text)
    return text.strip(" -")


def normalize_gpa(value: object | None) -> str:
    """Lowercase and strip whitespace for GPA comparison (e.g. '3.7 / 4.0' -> '3.7/4.0')."""
    text = _to_str(value).strip().lower()
    return _WS_RE.sub("", text)


def tokenize(value: object | None) -> list[str]:
    """Split normalized text into lowercase word tokens."""
    norm = normalize_text(value)
    return norm.split() if norm else []


def token_f1(pred: object | None, gold: object | None) -> float:
    """Multiset token-level F1 score in [0.0, 1.0]."""
    pred_tokens = tokenize(pred)
    gold_tokens = tokenize(gold)
    if not pred_tokens and not gold_tokens:
        return 1.0
    if not pred_tokens or not gold_tokens:
        return 0.0

    common = sum((Counter(pred_tokens) & Counter(gold_tokens)).values())
    if common == 0:
        return 0.0
    precision = common / len(pred_tokens)
    recall = common / len(gold_tokens)
    return 2.0 * precision * recall / (precision + recall)


def normalize_field_value(value: object | None, kind: str) -> str:
    """Dispatch normalization according to field type."""
    if kind == "email":
        return normalize_email(value)
    if kind == "phone":
        return normalize_phone(value)
    if kind == "date":
        return normalize_date(value)
    if kind == "gpa":
        return normalize_gpa(value)
    return normalize_text(value)


def exact_match(pred: object | None, gold: object | None, kind: str = "text") -> float:
    """Return 1.0 if normalized values match and are non-empty, else 0.0."""
    n_pred = normalize_field_value(pred, kind)
    n_gold = normalize_field_value(gold, kind)
    if not n_gold or not n_pred:
        return 0.0
    return 1.0 if n_pred == n_gold else 0.0


def quote_in_text(quote: object | None, page_text: object | None) -> bool:
    """Return True if normalized quote is a non-empty substring of normalized page text."""
    n_quote = normalize_text(quote)
    n_page = normalize_text(page_text)
    if not n_quote or not n_page:
        return False
    return n_quote in n_page
