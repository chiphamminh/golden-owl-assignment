"""Unit tests for Task 2 opt-in ablation configuration in src.config."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.config import Settings, load_settings

_TASK2_ENV_KEYS = (
    "OCR_BACKEND",
    "VISION_OCR_MODEL",
    "VISION_OCR_DPI",
    "VISION_OCR_MAX_SIDE",
    "RETRIEVAL_MODE",
    "RRF_K",
    "BM25_WEIGHT",
    "QA_PROMPT_MODE",
    "STRICT_TERM_FILTER",
    "CHUNK_STRATEGY",
)


def _clear_task2_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in _TASK2_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


def test_settings_defaults_match_task1_baseline(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _clear_task2_env(monkeypatch)
    empty_env = tmp_path / ".env"
    empty_env.write_text("", encoding="utf-8")

    s = load_settings(env_path=empty_env)
    assert s == Settings(
        ollama_base_url=s.ollama_base_url,
        ollama_model=s.ollama_model,
        ollama_timeout=s.ollama_timeout,
        tesseract_cmd=s.tesseract_cmd,
        ocr_min_chars_per_page=s.ocr_min_chars_per_page,
        ocr_dpi=s.ocr_dpi,
        page_cache_dir=s.page_cache_dir,
        extracted_cache_dir=s.extracted_cache_dir,
        index_dir=s.index_dir,
        embedding_model=s.embedding_model,
        job_description_path=s.job_description_path,
        rag_top_k=s.rag_top_k,
        max_extract_retries=s.max_extract_retries,
    )
    assert s.ocr_backend == "tesseract"
    assert s.vision_ocr_model == "qwen3-vl:2b"
    assert s.vision_ocr_dpi == 220
    assert s.vision_ocr_max_side == 1600
    assert s.retrieval_mode == "dense"
    assert s.rrf_k == 60
    assert s.bm25_weight == 1.0
    assert s.qa_prompt_mode == "baseline"
    assert s.strict_term_filter is False
    assert s.chunk_strategy == "section"


def test_settings_valid_task2_overrides(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _clear_task2_env(monkeypatch)
    empty_env = tmp_path / ".env"
    empty_env.write_text("", encoding="utf-8")

    monkeypatch.setenv("OCR_BACKEND", "VISION")
    monkeypatch.setenv("VISION_OCR_MODEL", "qwen2.5vl:3b")
    monkeypatch.setenv("VISION_OCR_DPI", "250")
    monkeypatch.setenv("VISION_OCR_MAX_SIDE", "1400")
    monkeypatch.setenv("RETRIEVAL_MODE", "Hybrid")
    monkeypatch.setenv("RRF_K", "40")
    monkeypatch.setenv("BM25_WEIGHT", "0.75")
    monkeypatch.setenv("QA_PROMPT_MODE", "V2")
    monkeypatch.setenv("STRICT_TERM_FILTER", "1")
    monkeypatch.setenv("CHUNK_STRATEGY", "entry")

    s = load_settings(env_path=empty_env)
    assert s.ocr_backend == "vision"
    assert s.vision_ocr_model == "qwen2.5vl:3b"
    assert s.vision_ocr_dpi == 250
    assert s.vision_ocr_max_side == 1400
    assert s.retrieval_mode == "hybrid"
    assert s.rrf_k == 40
    assert s.bm25_weight == 0.75
    assert s.qa_prompt_mode == "v2"
    assert s.strict_term_filter is True
    assert s.chunk_strategy == "entry"


@pytest.mark.parametrize(
    ("env_name", "bad_value"),
    [
        ("OCR_BACKEND", "easyocr"),
        ("VISION_OCR_DPI", "0"),
        ("VISION_OCR_DPI", "high"),
        ("VISION_OCR_MAX_SIDE", "-100"),
        ("RETRIEVAL_MODE", "bm25_only"),
        ("RRF_K", "0"),
        ("BM25_WEIGHT", "-0.5"),
        ("BM25_WEIGHT", "abc"),
        ("QA_PROMPT_MODE", "v3"),
        ("STRICT_TERM_FILTER", "maybe"),
        ("CHUNK_STRATEGY", "paragraph"),
    ],
)
def test_settings_rejects_invalid_task2_values(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    env_name: str,
    bad_value: str,
) -> None:
    _clear_task2_env(monkeypatch)
    empty_env = tmp_path / ".env"
    empty_env.write_text("", encoding="utf-8")
    monkeypatch.setenv(env_name, bad_value)

    with pytest.raises(ValueError, match=env_name):
        load_settings(env_path=empty_env)
