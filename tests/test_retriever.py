"""Unit tests for route-aware retrieval over FAISS index and structured profiles."""

from __future__ import annotations

from pathlib import Path

import faiss
import numpy as np

from src.rag.chunker import SectionChunk
from src.rag.indexer import LoadedIndex
from src.rag.retriever import retrieve


class _TokenEmbedder:
    model_name = "mock-token-embedder"
    _VOCAB = ["alice", "bob", "carol", "java", "go", "cka", "kubernetes", "aws", "backend", "gpa"]

    def _encode(self, text: str) -> np.ndarray:
        vec = np.zeros(len(self._VOCAB), dtype=np.float32)
        lower = text.lower()
        for idx, tok in enumerate(self._VOCAB):
            if tok in lower:
                vec[idx] += 1.0
        if float(np.linalg.norm(vec)) == 0.0:
            vec[0] = 0.05
        vec /= float(np.linalg.norm(vec))
        return vec

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return np.stack([self._encode(t) for t in texts], axis=0)

    def embed_query(self, text: str) -> np.ndarray:
        return self._encode(text)


def _build_fixture_index() -> LoadedIndex:
    embedder = _TokenEmbedder()
    chunks = [
        SectionChunk("c1", "cv_alice", 1, "experience", "Alice built Java backend services on AWS."),
        SectionChunk("c2", "cv_alice", 1, "education", "Alice graduated with GPA 3.9."),
        SectionChunk("c3", "cv_bob", 1, "skills", "Bob skills: Go, Docker, PostgreSQL."),
        SectionChunk("c4", "cv_bob", 2, "certifications", "Bob holds CKA Kubernetes certification."),
        SectionChunk("c5", "cv_carol", 1, "skills", "Carol skills: Java, Spring, Kubernetes."),
        SectionChunk("c6", "cv_carol", 2, "certifications", "Carol holds CKA certification."),
    ]
    vecs = embedder.embed_documents([f"{c.resume_id} {c.section} {c.raw_text}" for c in chunks])
    idx = faiss.IndexFlatIP(vecs.shape[1])
    idx.add(vecs)

    pages = {(c.resume_id, c.page): c.raw_text for c in chunks}
    profiles = {
        "cv_alice": {
            "resume_id": "cv_alice",
            "name": "Alice Nguyen",
            "skills": ["Java", "AWS"],
            "certifications": [],
            "education": [{"degree": "BSc CS", "gpa": "3.9"}],
            "experience": [],
            "projects": [],
            "summary_text": "Name: Alice Nguyen | Skills: Java, AWS",
        },
        "cv_bob": {
            "resume_id": "cv_bob",
            "name": "Bob Tran",
            "skills": ["Go", "Docker"],
            "certifications": [{"name": "CKA"}],
            "education": [],
            "experience": [],
            "projects": [],
            "summary_text": "Name: Bob Tran | Skills: Go, Docker | Certifications: CKA",
        },
        "cv_carol": {
            "resume_id": "cv_carol",
            "name": "Carol Le",
            "skills": ["Java", "Kubernetes"],
            "certifications": [{"name": "CKA"}],
            "education": [],
            "experience": [],
            "projects": [],
            "summary_text": "Name: Carol Le | Skills: Java, Kubernetes | Certifications: CKA",
        },
    }
    return LoadedIndex(index=idx, embedding_model="mock", chunks=chunks, pages=pages, profiles=profiles)


def test_single_candidate_retrieval_filters_strictly() -> None:
    loaded = _build_fixture_index()
    res = retrieve(loaded, _TokenEmbedder(), "What is Alice Nguyen's GPA?", top_k=5)
    assert res.route.intent == "single_candidate"
    assert res.chunks
    assert all(rc.chunk.resume_id == "cv_alice" for rc in res.chunks)
    assert res.chunks[0].chunk.section == "education"


def test_comparison_retrieval_balances_candidates() -> None:
    loaded = _build_fixture_index()
    res = retrieve(loaded, _TokenEmbedder(), "Compare Alice Nguyen and Bob Tran on certifications.", top_k=4)
    assert res.route.intent == "comparison"
    returned_rids = {rc.chunk.resume_id for rc in res.chunks}
    assert returned_rids == {"cv_alice", "cv_bob"}


def test_multi_candidate_retrieval_includes_structured_matches() -> None:
    loaded = _build_fixture_index()
    res = retrieve(loaded, _TokenEmbedder(), "Which candidates hold the CKA certification?", top_k=2)
    assert res.route.intent == "multi_candidate"
    returned_rids = {rc.chunk.resume_id for rc in res.chunks}
    assert {"cv_bob", "cv_carol"}.issubset(returned_rids)
    summary_rids = {p["resume_id"] for p in res.profile_summaries}
    assert {"cv_bob", "cv_carol"}.issubset(summary_rids)


def test_jd_fit_loads_job_description(tmp_path: Path) -> None:
    jd_file = tmp_path / "job_description.md"
    jd_file.write_text("# Senior Backend Developer\nMust have Java and Kubernetes.\n", encoding="utf-8")

    loaded = _build_fixture_index()
    res = retrieve(
        loaded,
        _TokenEmbedder(),
        "Who is the strongest candidate for this Senior Backend role?",
        top_k=5,
        job_description_path=jd_file,
    )
    assert res.route.intent == "jd_fit"
    assert res.job_description is not None and "Senior Backend Developer" in res.job_description
    assert len(res.profile_summaries) == 3
