"""Unit tests for citation verification and unanswerable refusal enforcement."""

from __future__ import annotations

import faiss

from src.rag.chunker import SectionChunk
from src.rag.indexer import LoadedIndex
from src.rag.retriever import RetrievedChunk
from src.rag.verifier import REFUSAL_ANSWER, verify_answer_payload


def _mock_index() -> LoadedIndex:
    chunks = [
        SectionChunk(
            "c1",
            "cv_01",
            1,
            "experience",
            "Designed a reactive payment gateway achieving p99 latency of 38 ms under 50K RPS.",
        ),
        SectionChunk(
            "c2",
            "cv_01",
            2,
            "certifications",
            "Certified Kubernetes Administrator (CKA), Aug 2021.",
        ),
    ]
    pages = {
        ("cv_01", 1): chunks[0].raw_text,
        ("cv_01", 2): chunks[1].raw_text,
    }
    return LoadedIndex(
        index=faiss.IndexFlatIP(4),
        embedding_model="mock",
        chunks=chunks,
        pages=pages,
        profiles={"cv_01": {"resume_id": "cv_01", "name": "Nguyen Tuan Anh"}},
    )


def test_verify_accepts_exact_quote_and_deduplicates() -> None:
    loaded = _mock_index()
    retrieved = [RetrievedChunk(chunk=loaded.chunks[0], score=0.9)]
    payload = {
        "answer": "He achieved p99 latency of 38 ms under 50K RPS.",
        "answerable": True,
        "citations": [
            {"resume_id": "cv_01", "page": 1, "quote": "p99 latency of 38 ms under 50K RPS"},
            {"resume_id": "cv_01", "page": 1, "quote": "p99 latency of 38 ms under 50K RPS"},
        ],
    }

    verified = verify_answer_payload(payload, loaded, retrieved)
    assert verified["answerable"] is True
    assert len(verified["citations"]) == 1
    assert verified["citations"][0] == {
        "resume_id": "cv_01",
        "page": 1,
        "quote": "p99 latency of 38 ms under 50K RPS",
    }


def test_verify_autocorrects_wrong_page_within_same_resume() -> None:
    loaded = _mock_index()
    retrieved = [RetrievedChunk(chunk=loaded.chunks[1], score=0.8)]
    payload = {
        "answer": "He holds the CKA certification.",
        "answerable": True,
        "citations": [
            # Claimed page 1, actually on page 2.
            {"resume_id": "cv_01", "page": 1, "quote": "Certified Kubernetes Administrator (CKA)"},
        ],
    }

    verified = verify_answer_payload(payload, loaded, retrieved)
    assert verified["answerable"] is True
    assert verified["citations"][0]["page"] == 2


def test_verify_filters_fabricated_citation_and_downgrades_to_refusal() -> None:
    loaded = _mock_index()
    retrieved = [RetrievedChunk(chunk=loaded.chunks[0], score=0.7)]
    payload = {
        "answer": "His expected salary is $5000/month.",
        "answerable": True,
        "citations": [
            {"resume_id": "cv_nonexistent", "page": 1, "quote": "expected salary $5000"},
            {"resume_id": "cv_01", "page": 9, "quote": "expected salary $5000"},
        ],
    }

    verified = verify_answer_payload(payload, loaded, retrieved)
    assert verified["answerable"] is False
    assert verified["citations"] == []
    assert verified["answer"] == REFUSAL_ANSWER


def test_verify_clears_citations_when_unanswerable() -> None:
    loaded = _mock_index()
    payload = {
        "answer": "This information is not present in the resumes.",
        "answerable": False,
        "citations": [{"resume_id": "cv_01", "page": 1, "quote": "p99 latency of 38 ms"}],
    }

    verified = verify_answer_payload(payload, loaded, [])
    assert verified["answerable"] is False
    assert verified["citations"] == []
