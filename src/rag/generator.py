"""Grounded JSON answer generation via local Ollama client."""

from __future__ import annotations

import json
import logging
from typing import Any

from src.ie.ollama_client import LLMClient
from src.rag.indexer import LoadedIndex
from src.rag.retriever import RetrievalResult
from src.rag.verifier import REFUSAL_ANSWER, verify_answer_payload

logger = logging.getLogger(__name__)

RAG_SYSTEM_PROMPT = """You are a precise, strictly grounded Resume Intelligence assistant.
Answer the user's question ONLY using the provided [SOURCE ...] excerpts (and [CANDIDATE PROFILES] for cross-candidate screening).
If a [TARGET JOB DESCRIPTION] is provided, use it ONLY as evaluation criteria — NEVER cite the job description as candidate evidence.

Output MUST be a single valid JSON object with EXACTLY these keys:
{
  "answer": "<concise, factual English answer>",
  "citations": [
    {"resume_id": "<exact resume_id from SOURCE>", "page": <integer 1-based page>, "quote": "<short exact verbatim substring copied from that SOURCE>"}
  ],
  "answerable": true
}

Strict rules:
1. If the specific fact requested (e.g., salary, passport number, date of birth, missing degree, absent skill) is NOT explicitly stated in the provided SOURCE excerpts, you MUST set "answerable": false, "citations": [], and set "answer": "This information is not present in the provided resumes."
2. Do NOT guess, infer absent personal data, or extrapolate facts not written in the SOURCE excerpts.
3. For "citations", copy exact verbatim phrases from the [SOURCE ...] block matching the resume_id and 1-based page. Keep each quote concise (1 sentence or key phrase).
4. For comparison or multi-candidate questions, include at least one citation for each relevant candidate mentioned in the answer.
"""

RAG_SYSTEM_PROMPT_V2 = """You are a precise, strictly grounded Resume Intelligence assistant.
Answer the user's question ONLY using the provided [SOURCE ...] excerpts (and [CANDIDATE PROFILES] for cross-candidate screening).
If a [TARGET JOB DESCRIPTION] is provided, use it ONLY as evaluation criteria — NEVER cite the job description as candidate evidence.

Output MUST be a single valid JSON object with EXACTLY these keys:
{
  "answer": "<concise, factual English plain text answer>",
  "citations": [
    {"resume_id": "<exact resume_id from SOURCE>", "page": <integer 1-based page>, "quote": "<short exact verbatim substring copied from that SOURCE>"}
  ],
  "answerable": true
}

Strict rules:
1. Negative existence / missing fact: If NO candidate satisfies the requested condition OR the requested fact (e.g., salary, passport number, date of birth, PhD degree, absent skill) is NOT explicitly present in the provided SOURCE excerpts, you MUST set "answerable": false, "citations": [], and write a short honest refusal in "answer".
2. Do NOT guess, invent candidates, or extrapolate facts not explicitly written in [SOURCE ...].
3. Multi-candidate questions: NEVER format "answer" as a Python list or JSON array (no ['A', 'B']). Write concise plain English naming ONLY candidates who have direct verbatim evidence in [SOURCE ...] matching the exact requested term (e.g., distinguish CKA vs CKAD, match Go/Golang strictly). Include at least one citation for every candidate named in "answer".
4. Role-fit (jd_fit) questions: Compare total years of experience and seniority level against the requested role (e.g., do NOT pick an intern or junior for a Senior role when an experienced candidate exists). When relevant candidate evidence IS present in [SOURCE ...], answer with the best-supported candidate and cite it — avoid false refusal.
5. Citations: Copy exact verbatim phrases from the matching [SOURCE ...] block (exact resume_id and 1-based page). Keep "answer" concise and directly factual.
"""


def _parse_json_dict(raw_text: str) -> tuple[dict[str, Any] | None, str | None]:
    cleaned = raw_text.strip()
    if not cleaned:
        return None, "Empty model response"

    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            cleaned = "\n".join(lines[1:-1]).strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(cleaned[start : end + 1])
            except json.JSONDecodeError:
                return None, f"Invalid JSON: {exc}"
        else:
            return None, f"Invalid JSON: {exc}"

    if not isinstance(parsed, dict):
        return None, f"Expected JSON object, got {type(parsed).__name__}"
    return parsed, None


def build_rag_prompt(
    question: str,
    retrieval: RetrievalResult,
    *,
    prompt_mode: str = "baseline",
) -> str:
    """Assemble grounded user prompt from retrieval results."""
    blocks: list[str] = [f"Question: {question}", f"Query Route: {retrieval.route.intent}"]

    if retrieval.job_description:
        blocks.append(f"\n[TARGET JOB DESCRIPTION]\n{retrieval.job_description}")

    if retrieval.profile_summaries and retrieval.route.intent in {"multi_candidate", "jd_fit"}:
        lines = [
            f"- {entry['resume_id']}: {entry['summary_text']}"
            for entry in retrieval.profile_summaries
            if entry.get("summary_text")
        ]
        if lines:
            blocks.append("\n[CANDIDATE PROFILES]\n" + "\n".join(lines))

    source_blocks: list[str] = []
    for rc in retrieval.chunks:
        c = rc.chunk
        source_blocks.append(
            f"[SOURCE resume_id={c.resume_id} page={c.page} section={c.section}]\n{c.raw_text}"
        )
    if source_blocks:
        blocks.append("\n" + "\n\n".join(source_blocks))
    else:
        blocks.append("\n[SOURCE]\n(No matching resume excerpts retrieved.)")

    if prompt_mode == "v2":
        if retrieval.route.intent == "multi_candidate":
            blocks.append(
                "\nReminder: List ONLY candidates with direct verbatim evidence in [SOURCE ...] "
                "for the exact requested term. Do NOT use Python list brackets. "
                "If no candidate qualifies, return answerable=false and citations=[]."
            )
        elif retrieval.route.intent == "jd_fit":
            blocks.append(
                "\nReminder: Compare total years of experience and seniority before selecting the "
                "best-fit candidate. If evidence supports a candidate, answer and cite them."
            )

    blocks.append("\nRespond with ONLY the JSON object specified in the system prompt.")
    return "\n".join(blocks)


def generate_answer(
    question: str,
    retrieval: RetrievalResult,
    loaded_index: LoadedIndex,
    llm_client: LLMClient,
    *,
    max_retries: int = 1,
    prompt_mode: str = "baseline",
) -> dict[str, Any]:
    """Generate a grounded, citation-verified answer dict for a single question."""
    if not retrieval.chunks:
        return {"answer": REFUSAL_ANSWER, "citations": [], "answerable": False}

    use_v2 = prompt_mode == "v2"
    system_prompt = RAG_SYSTEM_PROMPT_V2 if use_v2 else RAG_SYSTEM_PROMPT
    user_prompt = build_rag_prompt(question, retrieval, prompt_mode=prompt_mode)
    last_error = ""

    for attempt in range(max_retries + 1):
        prompt = user_prompt
        if attempt > 0:
            logger.warning("Retrying RAG generation (%d/%d) after: %s", attempt, max_retries, last_error)
            prompt = (
                f"{user_prompt}\n\n"
                f"Previous response failed JSON parsing ({last_error}). "
                "Return ONLY a valid JSON object with keys: answer, citations, answerable."
            )

        raw = llm_client.chat_json(system_prompt, prompt)
        parsed, parse_err = _parse_json_dict(raw)
        if parse_err is not None:
            last_error = parse_err
            continue
        return verify_answer_payload(
            parsed,
            loaded_index,
            retrieval.chunks,
            strict_refusal=use_v2,
        )

    logger.warning("RAG generation failed after %d retries (%s); returning safe refusal.", max_retries, last_error)
    return {"answer": REFUSAL_ANSWER, "citations": [], "answerable": False}
