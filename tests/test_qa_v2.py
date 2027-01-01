"""Unit tests for Task 2 P3: strict term filtering, QA prompt v2, and refusal consistency."""

from __future__ import annotations

import faiss
import numpy as np

from src.rag.chunker import SectionChunk
from src.rag.generator import RAG_SYSTEM_PROMPT_V2, build_rag_prompt
from src.rag.indexer import LoadedIndex
from src.rag.retriever import RetrievalResult, retrieve
from src.rag.router import RouteDecision
from src.rag.verifier import verify_answer_payload


class _StubEmbedder:
    model_name = "stub"

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return np.zeros((len(texts), 2), dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return np.array([1.0, 0.0], dtype=np.float32)


def _make_loaded_index(
    chunks: list[SectionChunk],
    profiles: dict[str, dict],
) -> LoadedIndex:
    vecs = np.tile(np.array([[1.0, 0.0]], dtype=np.float32), (len(chunks), 1))
    index = faiss.IndexFlatIP(2)
    index.add(vecs)
    pages = {(c.resume_id, c.page): c.raw_text for c in chunks}
    return LoadedIndex(
        index=index,
        embedding_model="stub",
        chunks=chunks,
        pages=pages,
        profiles=profiles,
    )


def test_strict_term_filter_distinguishes_cka_vs_ckad_and_go_vs_google_mongo() -> None:
    chunks = [
        SectionChunk("c1", "alice", 1, "certifications", "Certified Kubernetes Administrator (CKA)"),
        SectionChunk("c2", "bob", 1, "certifications", "Certified Kubernetes Application Developer (CKAD)"),
        SectionChunk("c3", "charlie", 1, "skills", "Google Cloud, MongoDB, Python"),
        SectionChunk("c4", "dana", 1, "skills", "Golang microservices, Docker"),
        SectionChunk("c5", "evan", 1, "skills", "Go backend APIs, PostgreSQL"),
    ]
    profiles = {
        "alice": {"name": "Alice Tran", "certifications": ["CKA"], "summary_text": "Alice CKA"},
        "bob": {"name": "Bob Le", "certifications": ["CKAD"], "summary_text": "Bob CKAD"},
        "charlie": {"name": "Charlie Pham", "skills": ["Google Cloud", "MongoDB"], "summary_text": "Charlie GCP"},
        "dana": {"name": "Dana Vo", "skills": ["Golang", "Docker"], "summary_text": "Dana Golang"},
        "evan": {"name": "Evan Ngo", "skills": ["Go", "PostgreSQL"], "summary_text": "Evan Go"},
    }
    loaded = _make_loaded_index(chunks, profiles)
    embedder = _StubEmbedder()

    res_ckad = retrieve(
        loaded,
        embedder,
        "Which candidates hold the CKAD certification?",
        top_k=5,
        strict_term_filter=True,
    )
    assert [p["resume_id"] for p in res_ckad.profile_summaries] == ["bob"]
    assert [rc.chunk.resume_id for rc in res_ckad.chunks] == ["bob"]

    res_cka = retrieve(
        loaded,
        embedder,
        "Which candidates hold CKA certification?",
        top_k=5,
        strict_term_filter=True,
    )
    assert [p["resume_id"] for p in res_cka.profile_summaries] == ["alice"]

    res_go = retrieve(
        loaded,
        embedder,
        "List all candidates with Go or Golang programming experience.",
        top_k=5,
        strict_term_filter=True,
    )
    assert {p["resume_id"] for p in res_go.profile_summaries} == {"dana", "evan"}
    assert "charlie" not in {p["resume_id"] for p in res_go.profile_summaries}


def test_prompt_v2_includes_route_specific_constraints() -> None:
    assert "NEVER format \"answer\" as a Python list" in RAG_SYSTEM_PROMPT_V2
    assert "Negative existence" in RAG_SYSTEM_PROMPT_V2
    assert "years of experience and seniority" in RAG_SYSTEM_PROMPT_V2

    chunk = SectionChunk("c1", "bob", 1, "skills", "Golang, Kubernetes")
    multi_retrieval = RetrievalResult(
        route=RouteDecision(intent="multi_candidate", matched_resume_ids=[], question="Who knows Go?"),
        chunks=[],
        profile_summaries=[{"resume_id": "bob", "name": "Bob", "summary_text": "Bob skills: Go"}],
        job_description=None,
    )
    p_multi = build_rag_prompt("Who knows Go?", multi_retrieval, prompt_mode="v2")
    assert "Do NOT use Python list brackets" in p_multi

    jd_retrieval = RetrievalResult(
        route=RouteDecision(intent="jd_fit", matched_resume_ids=[], question="Best Senior Backend candidate?"),
        chunks=[],
        profile_summaries=[{"resume_id": "bob", "name": "Bob", "summary_text": "10 years backend"}],
        job_description="Senior Backend Developer (5+ years)",
    )
    p_jd = build_rag_prompt("Best Senior Backend candidate?", jd_retrieval, prompt_mode="v2")
    assert "Compare total years of experience and seniority" in p_jd

    # Baseline prompt remains untouched (no v2 reminder).
    p_base = build_rag_prompt("Who knows Go?", multi_retrieval, prompt_mode="baseline")
    assert "Do NOT use Python list brackets" not in p_base


def test_negative_existence_refusal_consistency_v2_vs_baseline() -> None:
    chunk = SectionChunk("c1", "alice", 1, "education", "BSc Computer Science, GPA 3.8")
    loaded = _make_loaded_index([chunk], {"alice": {"name": "Alice"}})
    from src.rag.retriever import RetrievedChunk

    retrieved = [RetrievedChunk(chunk=chunk, score=0.9)]
    payload = {
        "answer": "None of the candidates hold a PhD degree.",
        "citations": [{"resume_id": "alice", "page": 1, "quote": "BSc Computer Science"}],
        "answerable": True,
    }

    # Baseline mode preserves legacy behavior.
    res_base = verify_answer_payload(payload, loaded, retrieved, strict_refusal=False)
    assert res_base["answerable"] is True
    assert len(res_base["citations"]) == 1

    # v2 mode enforces honest refusal for global negative-existence statement.
    res_v2 = verify_answer_payload(payload, loaded, retrieved, strict_refusal=True)
    assert res_v2["answerable"] is False
    assert res_v2["citations"] == []

    # Valid affirmative answer with minor candidate-specific negation remains answerable=true.
    valid_payload = {
        "answer": "Alice holds a BSc Computer Science degree (she does not list a Master's degree).",
        "citations": [{"resume_id": "alice", "page": 1, "quote": "BSc Computer Science"}],
        "answerable": True,
    }
    res_valid = verify_answer_payload(valid_payload, loaded, retrieved, strict_refusal=True)
    assert res_valid["answerable"] is True
    assert len(res_valid["citations"]) == 1
