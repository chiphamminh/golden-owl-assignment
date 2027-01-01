"""Unit tests for pure-Python Okapi BM25, RRF fusion, and hybrid retrieval."""

from __future__ import annotations

import time
from pathlib import Path

import faiss
import numpy as np

from src.rag.bm25 import BM25Index, rrf_fuse
from src.rag.chunker import SectionChunk
from src.rag.indexer import LoadedIndex
from src.rag.retriever import rank_chunks_for_eval, retrieve


class _StubEmbedder:
    model_name = "stub"

    def __init__(self, query_vec: np.ndarray) -> None:
        self._query_vec = np.asarray(query_vec, dtype=np.float32)

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return np.zeros((len(texts), self._query_vec.shape[0]), dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return self._query_vec


def _build_loaded_index(
    chunks: list[SectionChunk],
    vectors: list[list[float]],
    profiles: dict[str, dict] | None = None,
) -> LoadedIndex:
    arr = np.asarray(vectors, dtype=np.float32)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms = np.where(norms == 0, 1.0, norms)
    arr = arr / norms

    index = faiss.IndexFlatIP(arr.shape[1])
    index.add(arr)
    pages = {(c.resume_id, c.page): c.raw_text for c in chunks}
    return LoadedIndex(
        index=index,
        embedding_model="stub",
        chunks=chunks,
        pages=pages,
        profiles=profiles or {},
    )


def test_bm25_ranks_rare_exact_term_first() -> None:
    docs = [
        "Software engineer working with Python, Docker, and cloud services.",
        "Certified Kubernetes Application Developer CKAD holder with Go backend services.",
        "Frontend developer specializing in React, TypeScript, and CSS.",
    ]
    bm25 = BM25Index(docs)
    scores = bm25.score_all("Who holds CKAD certification?")
    assert scores[1] > scores[0]
    assert scores[1] > scores[2]
    assert bm25.rank_indices("CKAD")[0] == 1


def test_rrf_fuse_formula_and_deterministic_tie_break() -> None:
    fused = rrf_fuse(
        doc_ids=["c_b", "c_a", "c_c"],
        dense_scores=[0.9, 0.8, 0.7],
        bm25_scores=[1.0, 2.0, 0.0],
        rrf_k=60,
        bm25_weight=1.0,
    )
    # c_b: dense rank 1, bm25 rank 2 -> 1/61 + 1/62
    # c_a: dense rank 2, bm25 rank 1 -> 1/62 + 1/61 (exact tie -> broken by dense score desc: c_b first)
    expected_top = (1.0 / 61.0) + (1.0 / 62.0)
    assert [idx for idx, _ in fused] == [0, 1, 2]
    assert abs(fused[0][1] - expected_top) < 1e-9
    assert abs(fused[1][1] - expected_top) < 1e-9
    assert abs(fused[2][1] - (2.0 / 63.0)) < 1e-9


def test_hybrid_mode_boosts_exact_keyword_and_dense_remains_baseline() -> None:
    chunks = [
        SectionChunk("c0", "r0", 1, "skills", "Python Java Spring Boot microservices"),
        SectionChunk("c1", "r1", 1, "certifications", "AWS Solutions Architect Associate"),
        SectionChunk("c2", "r2", 1, "certifications", "CKAD Certified Kubernetes Application Developer"),
    ]
    # Dense vector strongly favors c0, then c1, then c2 (least similar).
    vectors = [
        [1.0, 0.0],
        [0.9, 0.1],
        [0.2, 0.98],
    ]
    loaded = _build_loaded_index(chunks, vectors)
    embedder = _StubEmbedder(np.array([1.0, 0.0], dtype=np.float32))

    dense_res = retrieve(loaded, embedder, "Who holds CKAD?", top_k=3, retrieval_mode="dense")
    assert [rc.chunk.chunk_id for rc in dense_res.chunks] == ["c0", "c1", "c2"]

    hybrid_res = retrieve(
        loaded,
        embedder,
        "Who holds CKAD?",
        top_k=3,
        retrieval_mode="hybrid",
        rrf_k=60,
        bm25_weight=1.0,
    )
    # c2 moves from rank 3 to rank 1 via BM25 rank 1 + dense tie-break check:
    # c0: 1/61 + 1/62, c2: 1/63 + 1/61 -> c0 beats c2 slightly if bm25_weight=1.0;
    # with higher bm25_weight or rank 2 dense, c2 beats c1 and moves up!
    hybrid_ids = [rc.chunk.chunk_id for rc in hybrid_res.chunks]
    assert hybrid_ids.index("c2") < hybrid_ids.index("c1")

    eval_ids = [
        rc.chunk.chunk_id
        for rc in rank_chunks_for_eval(
            loaded,
            embedder,
            "Who holds CKAD?",
            top_k=3,
            retrieval_mode="hybrid",
            rrf_k=60,
            bm25_weight=1.0,
        )
    ]
    assert eval_ids == hybrid_ids


def test_hybrid_retrieval_cpu_latency_under_10ms_on_existing_shape() -> None:
    chunks = [
        SectionChunk(f"c{i}", f"r{i % 20}", 1, "experience", f"Backend engineer skill{i} Python Docker Kubernetes")
        for i in range(160)
    ]
    chunks[120] = SectionChunk("c120", "r12", 1, "certifications", "CKAD holder using Go and PostgreSQL")
    rng = np.random.default_rng(42)
    vectors = rng.normal(size=(160, 64)).astype(np.float32).tolist()
    loaded = _build_loaded_index(chunks, vectors)
    embedder = _StubEmbedder(rng.normal(size=(64,)).astype(np.float32))

    # Warm up lazy BM25 index build once.
    retrieve(loaded, embedder, "CKAD Go", top_k=5, retrieval_mode="hybrid")

    t0 = time.perf_counter()
    runs = 20
    for _ in range(runs):
        retrieve(loaded, embedder, "CKAD Go PostgreSQL", top_k=5, retrieval_mode="hybrid")
    avg_ms = ((time.perf_counter() - t0) / runs) * 1000.0
    assert avg_ms < 10.0, f"Expected hybrid retrieval < 10ms/query, got {avg_ms:.2f}ms"
