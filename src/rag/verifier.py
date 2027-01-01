"""Deterministic citation verification and refusal enforcement for RAG answers."""

from __future__ import annotations

import re
from typing import Any

from src.rag.indexer import LoadedIndex
from src.rag.retriever import RetrievedChunk
from src.rag.router import tokenize

REFUSAL_ANSWER = "This information is not present in the provided resumes."

_WS_RE = re.compile(r"\s+")
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_REFUSAL_PHRASE_RE = re.compile(
    r"\b(?:not\s+present\s+in\s+the\s+(?:provided\s+)?resumes?|"
    r"not\s+mentioned\s+in\s+the\s+(?:provided\s+)?resumes?|"
    r"cannot\s+find\s+(?:this|the)\s+information|"
    r"no\s+information\s+(?:available|found|provided)|"
    r"does\s+not\s+contain\s+(?:this|any)\s+information|"
    r"not\s+specified\s+in\s+the\s+resumes?|"
    r"i\s+don't\s+have\s+(?:enough|that)\s+information)\b",
    re.IGNORECASE,
)

# Activated only when strict_refusal=True (QA_PROMPT_MODE=v2) to catch global negative-existence
# statements (e.g. "None of the candidates hold a PhD...") mislabeled as answerable=true.
_NEGATIVE_EXISTENCE_RE = re.compile(
    r"\b(?:none\s+of\s+the\s+(?:candidates?|resumes?|applicants?|profiles?)|"
    r"no\s+(?:candidate|resume|applicant|one)\s+(?:has|have|holds?|possesses?|meets?|lists?|mentions?)|"
    r"there\s+(?:is|are)\s+no\s+(?:candidates?|resumes?|applicants?))\b",
    re.IGNORECASE,
)

_TOKEN_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have",
    "in", "is", "of", "on", "or", "the", "to", "was", "were", "with",
}


def _collapse_ws(text: str) -> str:
    return _WS_RE.sub(" ", text).strip()


def _content_tokens(text: str) -> set[str]:
    return {t for t in tokenize(text) if len(t) >= 2 and t not in _TOKEN_STOPWORDS}


def _extract_verbatim_match(page_text: str, quote: str) -> str | None:
    """Return a clean verbatim slice from page_text if quote matches ignoring whitespace/case."""
    collapsed_quote = _collapse_ws(quote).strip("\"'` ")
    if not collapsed_quote:
        return None

    collapsed_page = _collapse_ws(page_text)
    lower_page = collapsed_page.lower()
    lower_quote = collapsed_quote.lower()

    pos = lower_page.find(lower_quote)
    if pos != -1:
        return collapsed_page[pos : pos + len(collapsed_quote)]
    return None


def _best_overlap_line(page_text: str, quote: str, *, min_overlap: float = 0.70) -> str | None:
    """Fallback matching when a small LLM paraphrases slightly from a retrieved page."""
    q_tokens = _content_tokens(quote)
    if len(q_tokens) < 2:
        return None

    best_segment: str | None = None
    best_score = 0.0
    for segment in _SENT_SPLIT_RE.split(page_text):
        cleaned = _collapse_ws(segment)
        if len(cleaned) < 8:
            continue
        seg_tokens = _content_tokens(cleaned)
        if not seg_tokens:
            continue
        coverage = len(q_tokens & seg_tokens) / len(q_tokens)
        if coverage >= min_overlap and coverage > best_score:
            best_score = coverage
            best_segment = cleaned

    if best_segment is not None and len(best_segment) > 260:
        best_segment = best_segment[:260].rstrip()
    return best_segment


def _verify_single_citation(
    raw_citation: Any,
    loaded_index: LoadedIndex,
    retrieved_pages: set[tuple[str, int]],
) -> dict[str, Any] | None:
    if not isinstance(raw_citation, dict):
        return None

    rid_raw = raw_citation.get("resume_id")
    page_raw = raw_citation.get("page")
    quote_raw = raw_citation.get("quote")

    if not rid_raw or not isinstance(rid_raw, str):
        return None
    resume_id = rid_raw.strip()

    try:
        page = int(page_raw)
    except (TypeError, ValueError):
        return None
    if page < 1:
        return None

    if not quote_raw or not isinstance(quote_raw, str):
        return None
    quote = _collapse_ws(quote_raw)
    if not quote:
        return None

    # 1. Exact/whitespace-normalized match on claimed (resume_id, page).
    page_text = loaded_index.get_page_text(resume_id, page)
    if page_text is not None:
        matched = _extract_verbatim_match(page_text, quote)
        if matched is not None:
            return {"resume_id": resume_id, "page": page, "quote": matched}

    # 2. Check other pages of the SAME resume_id to auto-correct wrong page numbers.
    for alt_page, alt_text in loaded_index.get_resume_pages(resume_id):
        if alt_page == page:
            continue
        matched = _extract_verbatim_match(alt_text, quote)
        if matched is not None:
            return {"resume_id": resume_id, "page": alt_page, "quote": matched}

    # 3. High-overlap sentence recovery ONLY when (resume_id, page) was actually retrieved.
    if page_text is not None and (resume_id, page) in retrieved_pages:
        fallback = _best_overlap_line(page_text, quote, min_overlap=0.70)
        if fallback is not None:
            return {"resume_id": resume_id, "page": page, "quote": fallback}

    return None


def verify_answer_payload(
    payload: dict[str, Any] | None,
    loaded_index: LoadedIndex,
    retrieved_chunks: list[RetrievedChunk],
    *,
    strict_refusal: bool = False,
) -> dict[str, Any]:
    """Normalize and deterministically verify LLM RAG JSON output.

    Enforces:
    - Mandatory keys: answer (str), citations (list[{resume_id, page, quote}]), answerable (bool)
    - Verifiable citations grounded in indexed page text
    - Refusal (`answerable: false`, `citations: []`) whenever unsupported or unanswerable
    """
    if not isinstance(payload, dict):
        return {"answer": REFUSAL_ANSWER, "citations": [], "answerable": False}

    raw_answer = payload.get("answer")
    answer = _collapse_ws(str(raw_answer)) if raw_answer is not None else ""
    raw_answerable = payload.get("answerable")
    answerable = bool(raw_answerable) if isinstance(raw_answerable, bool) else False
    raw_citations = payload.get("citations")

    if not answerable:
        return {
            "answer": answer or REFUSAL_ANSWER,
            "citations": [],
            "answerable": False,
        }

    retrieved_pages = {(rc.chunk.resume_id, rc.chunk.page) for rc in retrieved_chunks}
    verified: list[dict[str, Any]] = []
    seen: set[tuple[str, int, str]] = set()

    if isinstance(raw_citations, list):
        for item in raw_citations:
            checked = _verify_single_citation(item, loaded_index, retrieved_pages)
            if checked is None:
                continue
            dedup_key = (checked["resume_id"], checked["page"], checked["quote"].lower())
            if dedup_key in seen:
                continue
            seen.add(dedup_key)
            verified.append(checked)

    if not verified:
        # Downgrade unsupported affirmative claims to honest refusal.
        refusal_text = answer if (answer and _REFUSAL_PHRASE_RE.search(answer)) else REFUSAL_ANSWER
        return {"answer": refusal_text, "citations": [], "answerable": False}

    if not answer or _REFUSAL_PHRASE_RE.search(answer):
        return {"answer": answer or REFUSAL_ANSWER, "citations": [], "answerable": False}

    if strict_refusal and _NEGATIVE_EXISTENCE_RE.search(answer):
        return {"answer": answer, "citations": [], "answerable": False}

    return {"answer": answer, "citations": verified, "answerable": True}
