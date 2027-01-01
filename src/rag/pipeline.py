"""Batch JSONL QA pipeline backing `python run.py ask --questions ... --output ...`."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from src.config import Settings
from src.ie.ollama_client import LLMClient, OllamaClient
from src.rag.generator import generate_answer
from src.rag.indexer import Embedder, SentenceTransformerEmbedder, load_index
from src.rag.retriever import retrieve


def load_questions_jsonl(questions_path: Path) -> list[dict[str, str]]:
    """Read and validate JSONL questions file (`id`, `question` required per line)."""
    if not questions_path.exists():
        raise FileNotFoundError(f"Questions file not found: {questions_path}")

    items: list[dict[str, str]] = []
    for line_no, raw_line in enumerate(questions_path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON on line {line_no} of {questions_path}: {exc}") from exc
        if not isinstance(obj, dict) or "id" not in obj or "question" not in obj:
            raise ValueError(
                f"Line {line_no} of {questions_path} must be a JSON object with 'id' and 'question'."
            )
        items.append({"id": str(obj["id"]), "question": str(obj["question"])})
    return items


def answer_questions_file(
    questions_path: Path,
    output_path: Path,
    settings: Settings,
    *,
    index_dir: Path | None = None,
    embedder: Embedder | None = None,
    llm_client: LLMClient | None = None,
    job_description_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Run routed RAG QA over a questions JSONL file and write contract-compliant answers JSONL."""
    questions = load_questions_jsonl(questions_path)
    target_index_dir = index_dir or settings.index_dir
    loaded_index = load_index(target_index_dir)

    client: LLMClient = llm_client or OllamaClient(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        timeout=settings.ollama_timeout,
        num_ctx=8192,
        num_predict=768,
    )
    client.ensure_available()

    active_embedder: Embedder = embedder or SentenceTransformerEmbedder(
        loaded_index.embedding_model or settings.embedding_model
    )
    jd_path = job_description_path if job_description_path is not None else settings.job_description_path

    answers: list[dict[str, Any]] = []
    total = len(questions)
    for idx, item in enumerate(questions, start=1):
        qid = item["id"]
        question = item["question"]
        t0 = time.perf_counter()
        retrieval = retrieve(
            loaded_index,
            active_embedder,
            question,
            top_k=settings.rag_top_k,
            job_description_path=jd_path,
            retrieval_mode=settings.retrieval_mode,
            rrf_k=settings.rrf_k,
            bm25_weight=settings.bm25_weight,
            strict_term_filter=settings.strict_term_filter,
        )
        result = generate_answer(
            question,
            retrieval,
            loaded_index,
            client,
            max_retries=settings.max_extract_retries,
            prompt_mode=settings.qa_prompt_mode,
        )
        elapsed = time.perf_counter() - t0
        record = {
            "id": qid,
            "answer": result["answer"],
            "citations": result["citations"],
            "answerable": result["answerable"],
        }
        answers.append(record)
        print(
            f"[{idx}/{total}] {qid} ({retrieval.route.intent}) -> "
            f"answerable={record['answerable']}, citations={len(record['citations'])} ({elapsed:.1f}s)"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        for rec in answers:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    return answers
