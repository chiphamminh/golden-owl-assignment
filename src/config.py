"""Environment-driven configuration for the Resume Intelligence System."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables / `.env`."""

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    ollama_timeout: int = 180
    tesseract_cmd: str | None = None
    ocr_min_chars_per_page: int = 40
    ocr_dpi: int = 400
    page_cache_dir: Path = Path("data/cache/pages")
    extracted_cache_dir: Path = Path("data/cache/extracted")
    index_dir: Path = Path("data/index")
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    job_description_path: Path = Path("data/job_description.md")
    rag_top_k: int = 5
    max_extract_retries: int = 1


def _get_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be an integer, got {raw!r}") from exc


def load_settings(env_path: Path | None = None) -> Settings:
    """Load settings from `.env` (if present) and process environment."""
    if env_path is not None:
        load_dotenv(dotenv_path=env_path, override=False)
    else:
        load_dotenv(override=False)

    tesseract_raw = (os.getenv("TESSERACT_CMD") or "").strip()
    cache_raw = (os.getenv("PAGE_CACHE_DIR") or "").strip() or "data/cache/pages"
    extracted_cache_raw = (os.getenv("EXTRACTED_CACHE_DIR") or "").strip() or "data/cache/extracted"
    index_raw = (os.getenv("INDEX_DIR") or "").strip() or "data/index"
    embedding_model = (os.getenv("EMBEDDING_MODEL") or "").strip() or "BAAI/bge-small-en-v1.5"
    jd_raw = (os.getenv("JOB_DESCRIPTION_PATH") or "").strip() or "data/job_description.md"
    base_url = (os.getenv("OLLAMA_BASE_URL") or "").strip().rstrip("/") or "http://localhost:11434"
    model = (os.getenv("OLLAMA_MODEL") or "").strip() or "qwen2.5:3b"

    return Settings(
        ollama_base_url=base_url,
        ollama_model=model,
        ollama_timeout=_get_int("OLLAMA_TIMEOUT", 180),
        tesseract_cmd=tesseract_raw or None,
        ocr_min_chars_per_page=_get_int("OCR_MIN_CHARS_PER_PAGE", 40),
        ocr_dpi=_get_int("OCR_DPI", 400),
        page_cache_dir=Path(cache_raw),
        extracted_cache_dir=Path(extracted_cache_raw),
        index_dir=Path(index_raw),
        embedding_model=embedding_model,
        job_description_path=Path(jd_raw),
        rag_top_k=max(1, _get_int("RAG_TOP_K", 5)),
        max_extract_retries=max(0, _get_int("MAX_EXTRACT_RETRIES", 1)),
    )
