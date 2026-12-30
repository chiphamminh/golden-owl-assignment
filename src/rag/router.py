"""Deterministic entity + keyword query router for natural-language resume questions."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any, Literal

QueryIntent = Literal["single_candidate", "comparison", "multi_candidate", "jd_fit"]

_WORD_RE = re.compile(r"[a-z0-9]+")

_JD_FIT_PATTERNS = [
    re.compile(r"\bfit\s+for\b", re.IGNORECASE),
    re.compile(r"\bsuited\s+for\b", re.IGNORECASE),
    re.compile(r"\bsuitable\s+for\b", re.IGNORECASE),
    re.compile(r"\bstrongest\s+candidate\b", re.IGNORECASE),
    re.compile(r"\bmost\s+relevant\b", re.IGNORECASE),
    re.compile(r"\bbest\s+candidate\b", re.IGNORECASE),
    re.compile(r"\bbest\s+fit\b", re.IGNORECASE),
    re.compile(r"\bbetter\s+suited\b", re.IGNORECASE),
    re.compile(r"\bevaluate\b.*\bfit\b", re.IGNORECASE),
    re.compile(r"\bjob\s+description\b", re.IGNORECASE),
    re.compile(r"\bjd[- ]fit\b", re.IGNORECASE),
]

_COMPARISON_RE = re.compile(r"\b(?:compare|comparison|versus|vs\.?|between\s+.+\s+and\s+)\b", re.IGNORECASE)


@dataclass(frozen=True)
class RouteDecision:
    """Routing result produced before retrieval."""

    intent: QueryIntent
    matched_resume_ids: list[str]
    question: str


def normalize_text(text: str) -> str:
    """Lowercase and fold Unicode accents to ASCII-friendly tokens."""
    nfkd = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return stripped.replace("đ", "d").replace("Đ", "D").lower()


def tokenize(text: str) -> list[str]:
    return _WORD_RE.findall(normalize_text(text))


def _find_phrase_position(haystack: list[str], needle: list[str]) -> int | None:
    if not needle or len(needle) > len(haystack):
        return None
    span = len(needle)
    for i in range(len(haystack) - span + 1):
        if haystack[i : i + span] == needle:
            return i
    return None


def _find_fuzzy_position(
    haystack: list[str],
    needle: list[str],
    *,
    threshold: float = 0.86,
) -> int | None:
    """Sliding-window fuzzy match for multi-word candidate names (e.g., light OCR typos)."""
    if len(needle) < 2 or len(needle) > len(haystack):
        return None
    target = " ".join(needle)
    span = len(needle)
    best_pos: int | None = None
    best_score = 0.0
    for i in range(len(haystack) - span + 1):
        window = " ".join(haystack[i : i + span])
        ratio = SequenceMatcher(None, window, target).ratio()
        if ratio >= threshold and ratio > best_score:
            best_score = ratio
            best_pos = i
    return best_pos


def match_candidates(
    question: str,
    profiles: dict[str, dict[str, Any]],
    *,
    fuzzy_threshold: float = 0.86,
) -> list[str]:
    """Identify candidate resume_ids mentioned in a natural-language question.

    Matches exact resume_id and full candidate name first, then falls back to
    fuzzy multi-token matching to tolerate minor OCR/spelling drift.
    Results are ordered by first appearance in the question.
    """
    q_norm = normalize_text(question)
    q_tokens = tokenize(question)
    if not q_tokens or not profiles:
        return []

    hits: list[tuple[int, str]] = []
    matched_set: set[str] = set()

    # Pass 1: exact resume_id or exact full candidate name match.
    for resume_id, profile in sorted(profiles.items()):
        rid_norm = normalize_text(resume_id)
        pos: int | None = None

        id_match = re.search(rf"(?<![a-z0-9]){re.escape(rid_norm)}(?![a-z0-9])", q_norm)
        if id_match:
            pos = len(tokenize(q_norm[: id_match.start()]))

        raw_name = profile.get("name")
        if pos is None and raw_name:
            name_tokens = tokenize(str(raw_name))
            if len(name_tokens) >= 2:
                pos = _find_phrase_position(q_tokens, name_tokens)
            elif len(name_tokens) == 1 and len(name_tokens[0]) >= 4:
                pos = _find_phrase_position(q_tokens, name_tokens)

        if pos is not None:
            hits.append((pos, resume_id))
            matched_set.add(resume_id)

    # Pass 2: fuzzy match on multi-word names only for unmatched candidates.
    for resume_id, profile in sorted(profiles.items()):
        if resume_id in matched_set:
            continue
        raw_name = profile.get("name")
        if not raw_name:
            continue
        name_tokens = tokenize(str(raw_name))
        if len(name_tokens) < 2:
            continue
        pos = _find_fuzzy_position(q_tokens, name_tokens, threshold=fuzzy_threshold)
        if pos is not None:
            hits.append((pos, resume_id))
            matched_set.add(resume_id)

    hits.sort(key=lambda item: (item[0], item[1]))
    return [rid for _, rid in hits]


def is_jd_fit_question(question: str) -> bool:
    return any(pattern.search(question) for pattern in _JD_FIT_PATTERNS)


def route_question(
    question: str,
    profiles: dict[str, dict[str, Any]],
) -> RouteDecision:
    """Classify a natural-language question into one of four deterministic RAG routes."""
    matched = match_candidates(question, profiles)
    if is_jd_fit_question(question):
        intent: QueryIntent = "jd_fit"
    elif len(matched) >= 2 and (_COMPARISON_RE.search(question) or len(matched) >= 2):
        intent = "comparison"
    elif len(matched) == 1:
        intent = "single_candidate"
    else:
        intent = "multi_candidate"

    return RouteDecision(
        intent=intent,
        matched_resume_ids=matched,
        question=question,
    )
