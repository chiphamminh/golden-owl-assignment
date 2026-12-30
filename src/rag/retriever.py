"""Route-aware context retriever over local FAISS index and candidate profiles."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from src.rag.chunker import SectionChunk
from src.rag.indexer import Embedder, LoadedIndex
from src.rag.router import RouteDecision, normalize_text, route_question, tokenize

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "between", "by", "candidate", "candidates",
    "compare", "did", "do", "does", "for", "from", "have", "has", "his", "her", "hold", "how",
    "in", "is", "list", "most", "of", "on", "or", "role", "section", "strongest", "suited",
    "that", "the", "their", "this", "to", "what", "which", "who", "with", "work", "years",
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


def _search_all_scores(loaded_index: LoadedIndex, query_vec: np.ndarray) -> list[RetrievedChunk]:
    """Return every chunk ranked by cosine similarity (IndexFlatIP over normalized vectors)."""
    ntotal = int(loaded_index.index.ntotal)
    if ntotal == 0 or not loaded_index.chunks:
        return []
    q = _l2_normalize_1d(query_vec)
    scores, indices = loaded_index.index.search(q, ntotal)
    results: list[RetrievedChunk] = []
    for score, idx in zip(scores[0].tolist(), indices[0].tolist()):
        if idx < 0 or idx >= len(loaded_index.chunks):
            continue
        results.append(RetrievedChunk(chunk=loaded_index.chunks[idx], score=float(score)))
    return results


def _distinctive_query_tokens(question: str) -> set[str]:
    tokens = tokenize(question)
    return {t for t in tokens if len(t) >= 2 and t not in _STOPWORDS}


def _profile_matches_tokens(profile: dict[str, Any], tokens: set[str]) -> int:
    if not tokens:
        return 0
    blob_parts: list[str] = []
    for key in ("skills", "certifications", "education", "experience", "projects"):
        val = profile.get(key)
        if not val:
            continue
        blob_parts.append(str(val))
    blob_tokens = set(tokenize(" ".join(blob_parts)))
    return len(tokens & blob_tokens)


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
) -> tuple[list[RetrievedChunk], list[str]]:
    """Ensure multi-candidate queries include the best chunk of structurally matching resumes."""
    q_tokens = _distinctive_query_tokens(question)
    if not q_tokens:
        return selected, []

    selected_ids = {rc.chunk.chunk_id for rc in selected}
    present_resumes = {rc.chunk.resume_id for rc in selected}

    # Rank resumes by structured-field keyword overlap.
    scored_resumes: list[tuple[int, str]] = []
    for rid, profile in profiles.items():
        overlap = _profile_matches_tokens(profile, q_tokens)
        if overlap > 0:
            scored_resumes.append((overlap, rid))
    scored_resumes.sort(key=lambda item: (-item[0], item[1]))

    matched_rids = [rid for _, rid in scored_resumes]
    augmented = list(selected)

    best_chunk_by_resume: dict[str, RetrievedChunk] = {}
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
) -> RetrievalResult:
    """Route a question and retrieve grounded chunks + optional profile/JD context."""
    route = route_question(question, loaded_index.profiles)
    query_vec = embedder.embed_query(question)
    ranked_all = _search_all_scores(loaded_index, query_vec)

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
        )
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
) -> list[RetrievedChunk]:
    """Return ordered retrieved chunks carrying (resume_id, page) for Sprint 4 Recall@K / MRR."""
    result = retrieve(
        loaded_index,
        embedder,
        question,
        top_k=top_k,
        job_description_path=job_description_path,
    )
    return result.chunks
