"""Environment-driven configuration for the Resume Intelligence System."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

VALID_OCR_BACKENDS = ("tesseract", "vision")
VALID_RETRIEVAL_MODES = ("dense", "hybrid")
VALID_QA_PROMPT_MODES = ("baseline", "v2")
VALID_CHUNK_STRATEGIES = ("section", "entry")


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables / `.env`."""

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2:latest"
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
    # Task 2 ablation switches (defaults match frozen Task 1 baseline exactly)
    ocr_backend: str = "tesseract"
    vision_ocr_model: str = "qwen3-vl:2b"
    vision_ocr_dpi: int = 220
    vision_ocr_max_side: int = 1600
    retrieval_mode: str = "dense"
    rrf_k: int = 60
    bm25_weight: float = 1.0
    qa_prompt_mode: str = "baseline"
    strict_term_filter: bool = False
    chunk_strategy: str = "section"


def _get_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be an integer, got {raw!r}") from exc


def _get_positive_int(name: str, default: int) -> int:
    val = _get_int(name, default)
    if val <= 0:
        raise ValueError(f"Environment variable {name} must be a positive integer, got {val!r}")
    return val


def _get_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be a number, got {raw!r}") from exc


def _get_non_negative_float(name: str, default: float) -> float:
    val = _get_float(name, default)
    if val < 0.0:
        raise ValueError(f"Environment variable {name} must be non-negative, got {val!r}")
    return val


def _get_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    norm = raw.strip().lower()
    if norm in {"1", "true", "yes", "on"}:
        return True
    if norm in {"0", "false", "no", "off"}:
        return False
    raise ValueError(
        f"Environment variable {name} must be a boolean (0/1, true/false), got {raw!r}"
    )


def _get_choice(name: str, default: str, allowed: tuple[str, ...]) -> str:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    norm = raw.strip().lower()
    if norm not in allowed:
        opts = ", ".join(allowed)
        raise ValueError(f"Environment variable {name} must be one of [{opts}], got {raw!r}")
    return norm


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
    model = (os.getenv("OLLAMA_MODEL") or "").strip() or "llama3.2:latest"
    vision_model = (os.getenv("VISION_OCR_MODEL") or "").strip() or "qwen3-vl:2b"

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
        ocr_backend=_get_choice("OCR_BACKEND", "tesseract", VALID_OCR_BACKENDS),
        vision_ocr_model=vision_model,
        vision_ocr_dpi=_get_positive_int("VISION_OCR_DPI", 220),
        vision_ocr_max_side=_get_positive_int("VISION_OCR_MAX_SIDE", 1600),
        retrieval_mode=_get_choice("RETRIEVAL_MODE", "dense", VALID_RETRIEVAL_MODES),
        rrf_k=_get_positive_int("RRF_K", 60),
        bm25_weight=_get_non_negative_float("BM25_WEIGHT", 1.0),
        qa_prompt_mode=_get_choice("QA_PROMPT_MODE", "baseline", VALID_QA_PROMPT_MODES),
        strict_term_filter=_get_bool("STRICT_TERM_FILTER", False),
        chunk_strategy=_get_choice("CHUNK_STRATEGY", "section", VALID_CHUNK_STRATEGIES),
    )
