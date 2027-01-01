"""Pure-Python Okapi BM25 index and Reciprocal Rank Fusion (RRF) helper."""

from __future__ import annotations

import math
from collections import Counter
from typing import Sequence

from src.rag.router import tokenize


class BM25Index:
    """Lightweight in-memory Okapi BM25 index reusing the RAG router tokenizer."""

    def __init__(
        self,
        documents: Sequence[str],
        *,
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        self.k1 = k1
        self.b = b
        self.n_docs = len(documents)
        self._doc_freqs: list[Counter[str]] = []
        self._doc_lens: list[int] = []
        df_counts: Counter[str] = Counter()

        for text in documents:
            tokens = tokenize(text)
            tf = Counter(tokens)
            self._doc_freqs.append(tf)
            self._doc_lens.append(len(tokens))
            for term in tf:
                df_counts[term] += 1

        self.avg_doc_len = (sum(self._doc_lens) / self.n_docs) if self.n_docs > 0 else 0.0
        self._idf: dict[str, float] = {}
        for term, df in df_counts.items():
            # Standard Lucene/Okapi smoothed IDF ensuring strictly positive weights.
            self._idf[term] = math.log(1.0 + (self.n_docs - df + 0.5) / (df + 0.5))

    def score_all(self, query: str) -> list[float]:
        """Compute BM25 scores for every indexed document in original order."""
        if self.n_docs == 0:
            return []
        q_tokens = tokenize(query)
        if not q_tokens:
            return [0.0] * self.n_docs

        scores = [0.0] * self.n_docs
        denom_base = self.avg_doc_len if self.avg_doc_len > 0.0 else 1.0

        for term in set(q_tokens):
            idf = self._idf.get(term)
            if idf is None:
                continue
            for idx, (tf_map, doc_len) in enumerate(zip(self._doc_freqs, self._doc_lens)):
                tf = tf_map.get(term, 0)
                if tf == 0:
                    continue
                norm = 1.0 - self.b + self.b * (doc_len / denom_base)
                scores[idx] += idf * ((tf * (self.k1 + 1.0)) / (tf + self.k1 * norm))
        return scores

    def rank_indices(self, query: str) -> list[int]:
        """Return document indices sorted by BM25 score descending (ties broken by index)."""
        scores = self.score_all(query)
        return sorted(range(self.n_docs), key=lambda idx: (-scores[idx], idx))


def rrf_fuse(
    *,
    doc_ids: Sequence[str],
    dense_scores: Sequence[float],
    bm25_scores: Sequence[float],
    rrf_k: int = 60,
    bm25_weight: float = 1.0,
) -> list[tuple[int, float]]:
    """Fuse dense and BM25 rankings with Reciprocal Rank Fusion (1-based ranks).

    Returns list of `(doc_index, fused_score)` sorted by fused score descending,
    breaking ties deterministically by dense score descending then `doc_id` ascending.
    """
    n = len(doc_ids)
    if n == 0:
        return []
    if len(dense_scores) != n or len(bm25_scores) != n:
        raise ValueError("doc_ids, dense_scores, and bm25_scores must have equal length.")

    dense_order = sorted(range(n), key=lambda i: (-dense_scores[i], doc_ids[i]))
    bm25_order = sorted(range(n), key=lambda i: (-bm25_scores[i], doc_ids[i]))

    dense_rank = {doc_idx: rank for rank, doc_idx in enumerate(dense_order, start=1)}
    bm25_rank = {doc_idx: rank for rank, doc_idx in enumerate(bm25_order, start=1)}

    fused: list[tuple[int, float]] = []
    for i in range(n):
        score = (1.0 / (rrf_k + dense_rank[i])) + bm25_weight * (1.0 / (rrf_k + bm25_rank[i]))
        fused.append((i, score))

    fused.sort(key=lambda item: (-item[1], -dense_scores[item[0]], doc_ids[item[0]]))
    return fused
