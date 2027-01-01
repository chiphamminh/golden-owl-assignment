"""Batch resume extraction pipeline combining parser cache, Ollama IE, retry, and validation."""

from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from src.config import Settings
from src.ie.ollama_client import LLMClient, OllamaClient
from src.ie.prompts import SYSTEM_PROMPT, build_extraction_prompt, build_retry_prompt
from src.ie.validator import (
    DEFAULT_SCHEMA_PATH,
    empty_resume,
    load_schema_validator,
    normalize_resume,
    validate_resume,
)
from src.parser.id_utils import discover_resumes
from src.parser.ocr import OCREngine, create_ocr_engine
from src.parser.reader import combine_pages_text, compute_file_sha256, parse_resume_pages

logger = logging.getLogger(__name__)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?\d{1,3}[\s.\-]?)?(?:\(\d{2,4}\)[\s.\-]?|\d{2,4}[\s.\-])\d{3,4}[\s.\-]?\d{3,4}(?!\d)"
)


def _apply_contact_fallbacks(record: dict[str, Any], resume_text: str) -> dict[str, Any]:
    """Deterministically fill missing email/phone using regex when the LLM leaves them null."""
    if not record.get("email"):
        match = _EMAIL_RE.search(resume_text)
        if match:
            record["email"] = match.group(0)
    if not record.get("phone"):
        match = _PHONE_RE.search(resume_text)
        if match:
            record["phone"] = match.group(0).strip()
    return record


def _parse_json_object(raw_text: str) -> tuple[dict[str, Any] | None, str | None]:
    """Parse JSON string into a dict, tolerating optional code fences around the object."""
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
        # Fallback: try slicing outermost {...}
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
        return None, f"Expected top-level JSON object, got {type(parsed).__name__}"
    return parsed, None


def extract_from_text(
    resume_text: str,
    resume_id: str,
    llm_client: LLMClient,
    validator: Draft202012Validator,
    *,
    max_retries: int = 1,
) -> dict[str, Any]:
    """Extract, normalize, validate, and retry a single resume from combined page text."""
    if not resume_text.strip():
        logger.warning("[%s] Empty parsed text; emitting empty schema-valid resume.", resume_id)
        return empty_resume()

    prompt = build_extraction_prompt(resume_text)
    last_raw = ""
    last_errors = ""

    for attempt in range(max_retries + 1):
        if attempt == 0:
            raw_response = llm_client.chat_json(SYSTEM_PROMPT, prompt)
        else:
            logger.warning(
                "[%s] Retrying extraction (%d/%d) after error: %s",
                resume_id,
                attempt,
                max_retries,
                last_errors,
            )
            retry_prompt = build_retry_prompt(resume_text, last_errors, last_raw)
            raw_response = llm_client.chat_json(SYSTEM_PROMPT, retry_prompt)

        last_raw = raw_response
        parsed, parse_err = _parse_json_object(raw_response)
        if parse_err is not None:
            last_errors = parse_err
            continue

        normalized = normalize_resume(parsed)
        normalized = _apply_contact_fallbacks(normalized, resume_text)
        schema_errors = validate_resume(normalized, validator)
        if not schema_errors:
            return normalized
        last_errors = "; ".join(schema_errors)

    logger.warning(
        "[%s] Extraction failed after %d retries (%s); emitting empty schema-valid resume.",
        resume_id,
        max_retries,
        last_errors,
    )
    return empty_resume()


def save_extracted_cache(
    cache_dir: Path,
    resume_id: str,
    source_sha256: str,
    record: dict[str, Any],
) -> Path:
    """Persist an extracted IE JSON record keyed by source file SHA-256."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{resume_id}.json"
    payload = {
        "resume_id": resume_id,
        "source_sha256": source_sha256,
        "record": record,
    }
    cache_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return cache_file


def load_extracted_cache(
    cache_dir: Path,
    resume_id: str,
    expected_sha256: str,
) -> dict[str, Any] | None:
    """Load cached IE JSON record only when its source_sha256 matches expected_sha256."""
    cache_file = cache_dir / f"{resume_id}.json"
    if not cache_file.exists():
        return None
    try:
        payload = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("source_sha256") != expected_sha256:
        return None
    record = payload.get("record")
    if not isinstance(record, dict):
        return None
    return record


def extract_directory(
    input_dir: Path,
    output_dir: Path,
    settings: Settings,
    *,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
    llm_client: LLMClient | None = None,
    ocr_engine: OCREngine | None = None,
) -> list[Path]:
    """Run offline ingestion + extraction over every supported resume in input_dir."""
    resumes = discover_resumes(input_dir)
    if not resumes:
        raise ValueError(f"No supported resume files (.pdf, .png, .jpg, .jpeg) found in {input_dir}")

    validator = load_schema_validator(schema_path)
    client: LLMClient = llm_client or OllamaClient(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        timeout=settings.ollama_timeout,
    )
    client.ensure_available()

    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    total = len(resumes)

    active_ocr_engine = ocr_engine if ocr_engine is not None else create_ocr_engine(settings)
    active_ocr_dpi = (
        settings.vision_ocr_dpi
        if (ocr_engine is None and settings.ocr_backend == "vision")
        else settings.ocr_dpi
    )

    for idx, (resume_id, file_path) in enumerate(resumes.items(), start=1):
        print(f"[{idx}/{total}] Parsing {resume_id} ({file_path.name})...")
        pages = parse_resume_pages(
            file_path,
            resume_id,
            cache_dir=settings.page_cache_dir,
            ocr_engine=active_ocr_engine,
            tesseract_cmd=settings.tesseract_cmd,
            min_chars_per_page=settings.ocr_min_chars_per_page,
            ocr_dpi=active_ocr_dpi,
        )
        combined_text = combine_pages_text(pages)

        print(f"[{idx}/{total}] Extracting {resume_id} via {settings.ollama_model}...")
        t0 = time.perf_counter()
        record = extract_from_text(
            combined_text,
            resume_id,
            client,
            validator,
            max_retries=settings.max_extract_retries,
        )
        elapsed = time.perf_counter() - t0
        print(f"[{idx}/{total}] Done {resume_id} in {elapsed:.1f}s.")

        # Final hard safety assertion before writing disk output
        final_errors = validate_resume(record, validator)
        if final_errors:
            raise RuntimeError(
                f"Internal error: output for '{resume_id}' failed schema validation: {final_errors}"
            )

        out_path = output_dir / f"{resume_id}.json"
        out_path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
        source_sha256 = compute_file_sha256(file_path)
        save_extracted_cache(settings.extracted_cache_dir, resume_id, source_sha256, record)
        written.append(out_path)

    return written
