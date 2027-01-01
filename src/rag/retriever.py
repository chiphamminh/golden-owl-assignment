"""Route-aware context retriever over local FAISS index, optional BM25 RRF, and candidate profiles."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from src.rag.bm25 import BM25Index, rrf_fuse
from src.rag.chunker import SectionChunk
from src.rag.indexer import Embedder, LoadedIndex
from src.rag.router import RouteDecision, route_question, tokenize

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "between", "by", "candidate", "candidates",
    "compare", "did", "do", "does", "for", "from", "have", "has", "his", "her", "hold", "how",
    "in", "is", "list", "most", "of", "on", "or", "role", "section", "strongest", "suited",
    "that", "the", "their", "this", "to", "what", "which", "who", "with", "work", "years",
}

_STRICT_STOPWORDS = _STOPWORDS | {
    "all", "any", "both", "cert", "certificate", "certification", "certifications", "certified",
    "degree", "degrees", "developer", "engineer", "engineering", "experience", "experienced",
    "find", "fluent", "graduated", "graduate", "holding", "holds", "know", "knows",
    "language", "languages", "listed", "lists", "me", "mention", "mentioned", "mentions",
    "name", "names", "people", "person", "proficient", "programming", "relevant", "resume",
    "resumes", "skill", "skills", "speak", "speaks", "studied", "tell", "them", "they",
    "university", "used", "using", "worked", "working", "year", "best", "backend", "frontend",
    "fullstack",
}

_ALIAS_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"go", "golang"}),
    frozenset({"k8s", "kubernetes"}),
    frozenset({"js", "javascript"}),
    frozenset({"ts", "typescript"}),
    frozenset({"postgres", "postgresql"}),
)

_TOKEN_TO_ALIAS: dict[str, frozenset[str]] = {
    tok: group for group in _ALIAS_GROUPS for tok in group
}


@dataclass(frozen=True)
class RetrievedChunk:
    """A ranked chunk returned by retrieval."""

    chunk: SectionChunk
    score: float


@dataclass(frozen=True)
class RetrievalResult:
    """Full context package passed to grounded answer generation."""

    route: RouteDecision
    chunks: list[RetrievedChunk]
    profile_summaries: list[dict[str, Any]]
    job_description: str | None


def _l2_normalize_1d(vec: np.ndarray) -> np.ndarray:
    arr = np.asarray(vec, dtype=np.float32).reshape(1, -1)
    norm = float(np.linalg.norm(arr))
    if norm > 0.0:
        arr = arr / norm
    return arr


def _get_or_build_bm25(loaded_index: LoadedIndex) -> BM25Index:
    """Lazily build and cache an in-memory BM25 index on the LoadedIndex instance."""
    cached: BM25Index | None = getattr(loaded_index, "_bm25_index", None)
    cached_len: int | None = getattr(loaded_index, "_bm25_chunk_count", None)
    if cached is not None and cached_len == len(loaded_index.chunks):
        return cached

    docs: list[str] = []
    for chunk in loaded_index.chunks:
        name = (loaded_index.profiles.get(chunk.resume_id) or {}).get("name") or ""
        docs.append(f"{chunk.section} {name} {chunk.raw_text}")

    bm25 = BM25Index(docs)
    setattr(loaded_index, "_bm25_index", bm25)
    setattr(loaded_index, "_bm25_chunk_count", len(loaded_index.chunks))
    return bm25


def _search_all_scores(
    loaded_index: LoadedIndex,
    query_vec: np.ndarray,
    *,
    question: str = "",
    retrieval_mode: str = "dense",
    rrf_k: int = 60,
    bm25_weight: float = 1.0,
) -> list[RetrievedChunk]:
    """Return every chunk ranked by cosine similarity (dense) or Dense+BM25 RRF (hybrid)."""
    ntotal = int(loaded_index.index.ntotal)
    if ntotal == 0 or not loaded_index.chunks:
        return []

    q = _l2_normalize_1d(query_vec)
    scores, indices = loaded_index.index.search(q, ntotal)

    if retrieval_mode != "hybrid":
        results: list[RetrievedChunk] = []
        for score, idx in zip(scores[0].tolist(), indices[0].tolist()):
            if idx < 0 or idx >= len(loaded_index.chunks):
                continue
            results.append(RetrievedChunk(chunk=loaded_index.chunks[idx], score=float(score)))
        return results

    n_chunks = len(loaded_index.chunks)
    dense_scores = [0.0] * n_chunks
    for score, idx in zip(scores[0].tolist(), indices[0].tolist()):
        if 0 <= idx < n_chunks:
            dense_scores[idx] = float(score)

    bm25 = _get_or_build_bm25(loaded_index)
    bm25_scores = bm25.score_all(question)
    doc_ids = [c.chunk_id for c in loaded_index.chunks]

    fused = rrf_fuse(
        doc_ids=doc_ids,
        dense_scores=dense_scores,
        bm25_scores=bm25_scores,
        rrf_k=rrf_k,
        bm25_weight=bm25_weight,
    )
    return [RetrievedChunk(chunk=loaded_index.chunks[idx], score=float(score)) for idx, score in fused]


def _distinctive_query_tokens(question: str, *, strict: bool = False) -> set[str]:
    tokens = tokenize(question)
    stopwords = _STRICT_STOPWORDS if strict else _STOPWORDS
    return {t for t in tokens if len(t) >= 2 and t not in stopwords}


def _distinctive_query_groups(question: str) -> list[frozenset[str]]:
    """Group distinctive query tokens with their exact aliases (e.g. go <-> golang)."""
    q_tokens = _distinctive_query_tokens(question, strict=True)
    groups: list[frozenset[str]] = []
    seen: set[frozenset[str]] = set()
    for tok in sorted(q_tokens):
        group = _TOKEN_TO_ALIAS.get(tok, frozenset({tok}))
        if group not in seen:
            seen.add(group)
            groups.append(group)
    return groups


def _profile_blob_tokens(profile: dict[str, Any]) -> set[str]:
    blob_parts: list[str] = []
    for key in ("skills", "certifications", "education", "experience", "projects"):
        val = profile.get(key)
        if not val:
            continue
        blob_parts.append(str(val))
    return set(tokenize(" ".join(blob_parts)))


def _profile_matches_tokens(profile: dict[str, Any], tokens: set[str]) -> int:
    if not tokens:
        return 0
    blob_tokens = _profile_blob_tokens(profile)
    return len(tokens & blob_tokens)


def _profile_matches_groups(profile: dict[str, Any], groups: list[frozenset[str]]) -> int:
    """Count exact token-boundary matches per alias group (e.g. CKA never matches CKAD)."""
    if not groups:
        return 0
    blob_tokens = _profile_blob_tokens(profile)
    return sum(1 for group in groups if blob_tokens & group)


def _load_job_description(job_description_path: Path | None) -> str | None:
    if job_description_path is None or not job_description_path.exists():
        return None
    text = job_description_path.read_text(encoding="utf-8").strip()
    return text or None


def _profile_entry(resume_id: str, profile: dict[str, Any]) -> dict[str, Any]:
    return {
        "resume_id": resume_id,
        "name": profile.get("name"),
        "summary_text": profile.get("summary_text") or "",
    }


def _augment_with_structured_matches(
    ranked_all: list[RetrievedChunk],
    selected: list[RetrievedChunk],
    profiles: dict[str, dict[str, Any]],
    question: str,
    *,
    max_total: int = 16,
    strict_term_filter: bool = False,
) -> tuple[list[RetrievedChunk], list[str]]:
    """Ensure multi-candidate queries include the best chunk of structurally matching resumes."""
    if strict_term_filter:
        groups = _distinctive_query_groups(question)
        if not groups:
            return selected, []

        scored_resumes: list[tuple[int, str]] = []
        for rid, profile in profiles.items():
            overlap = _profile_matches_groups(profile, groups)
            if overlap > 0:
                scored_resumes.append((overlap, rid))
        scored_resumes.sort(key=lambda item: (-item[0], item[1]))
        if not scored_resumes:
            return selected, []

        # Prefer candidates matching all distinctive alias groups; otherwise top overlap tier.
        best_overlap = scored_resumes[0][0]
        target_overlap = len(groups) if best_overlap == len(groups) else best_overlap
        matched_rids = [rid for overlap, rid in scored_resumes if overlap >= target_overlap]
        matched_set = set(matched_rids)

        best_chunk_by_resume: dict[str, RetrievedChunk] = {}
        for rc in ranked_all:
            if rc.chunk.resume_id in matched_set and rc.chunk.resume_id not in best_chunk_by_resume:
                best_chunk_by_resume[rc.chunk.resume_id] = rc

        strict_selected: list[RetrievedChunk] = []
        selected_ids: set[str] = set()
        for rid in matched_rids:
            if len(strict_selected) >= max_total:
                break
            chunk = best_chunk_by_resume.get(rid)
            if chunk is not None and chunk.chunk.chunk_id not in selected_ids:
                strict_selected.append(chunk)
                selected_ids.add(chunk.chunk.chunk_id)

        # Preserve dense/hybrid signal on remaining slots only if matched set is small.
        if strict_selected:
            return strict_selected, matched_rids
        return selected, matched_rids

    q_tokens = _distinctive_query_tokens(question, strict=False)
    if not q_tokens:
        return selected, []

    selected_ids = {rc.chunk.chunk_id for rc in selected}
    present_resumes = {rc.chunk.resume_id for rc in selected}

    # Rank resumes by structured-field keyword overlap.
    scored_resumes = []
    for rid, profile in profiles.items():
        overlap = _profile_matches_tokens(profile, q_tokens)
        if overlap > 0:
            scored_resumes.append((overlap, rid))
    scored_resumes.sort(key=lambda item: (-item[0], item[1]))

    matched_rids = [rid for _, rid in scored_resumes]
    augmented = list(selected)

    best_chunk_by_resume = {}
    for rc in ranked_all:
        if rc.chunk.resume_id not in best_chunk_by_resume:
            best_chunk_by_resume[rc.chunk.resume_id] = rc

    for _, rid in scored_resumes:
        if len(augmented) >= max_total:
            break
        if rid in present_resumes:
            continue
        candidate_chunk = best_chunk_by_resume.get(rid)
        if candidate_chunk and candidate_chunk.chunk.chunk_id not in selected_ids:
            augmented.append(candidate_chunk)
            selected_ids.add(candidate_chunk.chunk.chunk_id)
            present_resumes.add(rid)

    return augmented, matched_rids


def retrieve(
    loaded_index: LoadedIndex,
    embedder: Embedder,
    question: str,
    *,
    top_k: int = 5,
    job_description_path: Path | None = None,
    retrieval_mode: str = "dense",
    rrf_k: int = 60,
    bm25_weight: float = 1.0,
    strict_term_filter: bool = False,
) -> RetrievalResult:
    """Route a question and retrieve grounded chunks + optional profile/JD context."""
    route = route_question(question, loaded_index.profiles)
    query_vec = embedder.embed_query(question)
    ranked_all = _search_all_scores(
        loaded_index,
        query_vec,
        question=question,
        retrieval_mode=retrieval_mode,
        rrf_k=rrf_k,
        bm25_weight=bm25_weight,
    )

    selected: list[RetrievedChunk] = []
    profile_summaries: list[dict[str, Any]] = []
    job_description: str | None = None

    if route.intent == "single_candidate" and route.matched_resume_ids:
        target_rid = route.matched_resume_ids[0]
        selected = [rc for rc in ranked_all if rc.chunk.resume_id == target_rid][:top_k]
        if target_rid in loaded_index.profiles:
            profile_summaries = [_profile_entry(target_rid, loaded_index.profiles[target_rid])]

    elif route.intent == "comparison" and route.matched_resume_ids:
        per_k = max(3, math.ceil(top_k / len(route.matched_resume_ids)))
        for rid in route.matched_resume_ids:
            selected.extend([rc for rc in ranked_all if rc.chunk.resume_id == rid][:per_k])
            if rid in loaded_index.profiles:
                profile_summaries.append(_profile_entry(rid, loaded_index.profiles[rid]))

    elif route.intent == "jd_fit":
        job_description = _load_job_description(job_description_path)
        if len(route.matched_resume_ids) == 1:
            rid = route.matched_resume_ids[0]
            selected = [rc for rc in ranked_all if rc.chunk.resume_id == rid][: max(top_k, 6)]
            if rid in loaded_index.profiles:
                profile_summaries = [_profile_entry(rid, loaded_index.profiles[rid])]
        elif len(route.matched_resume_ids) >= 2:
            per_k = max(3, math.ceil(top_k / len(route.matched_resume_ids)))
            for rid in route.matched_resume_ids:
                selected.extend([rc for rc in ranked_all if rc.chunk.resume_id == rid][:per_k])
                if rid in loaded_index.profiles:
                    profile_summaries.append(_profile_entry(rid, loaded_index.profiles[rid]))
        else:
            selected = ranked_all[: max(top_k, 10)]
            for rid in sorted(loaded_index.profiles):
                profile_summaries.append(_profile_entry(rid, loaded_index.profiles[rid]))

    else:
        # multi_candidate
        multi_k = max(top_k, 10)
        selected = ranked_all[:multi_k]
        selected, matched_rids = _augment_with_structured_matches(
            ranked_all,
            selected,
            loaded_index.profiles,
            question,
            max_total=max(multi_k + 6, 16),
            strict_term_filter=strict_term_filter,
        )
        if strict_term_filter and matched_rids:
            summary_rids = list(dict.fromkeys(matched_rids))
        else:
            summary_rids = list(dict.fromkeys(matched_rids + [rc.chunk.resume_id for rc in selected]))
        for rid in summary_rids:
            if rid in loaded_index.profiles:
                profile_summaries.append(_profile_entry(rid, loaded_index.profiles[rid]))

    return RetrievalResult(
        route=route,
        chunks=selected,
        profile_summaries=profile_summaries,
        job_description=job_description,
    )


def rank_chunks_for_eval(
    loaded_index: LoadedIndex,
    embedder: Embedder,
    question: str,
    *,
    top_k: int = 10,
    job_description_path: Path | None = None,
    retrieval_mode: str = "dense",
    rrf_k: int = 60,
    bm25_weight: float = 1.0,
    strict_term_filter: bool = False,
) -> list[RetrievedChunk]:
    """Return ordered retrieved chunks carrying (resume_id, page) for Sprint 4 Recall@K / MRR."""
    result = retrieve(
        loaded_index,
        embedder,
        question,
        top_k=top_k,
        job_description_path=job_description_path,
        retrieval_mode=retrieval_mode,
        rrf_k=rrf_k,
        bm25_weight=bm25_weight,
        strict_term_filter=strict_term_filter,
    )
    return result.chunks
