"""Offline unit tests for VisionOllamaOCR, engine factory, and backend-aware OCR cache."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import pymupdf
import pytest
import requests
from PIL import Image

from src.config import Settings
from src.parser.ocr import (
    TesseractOCR,
    VisionOllamaOCR,
    _strip_outer_code_fence,
    create_ocr_engine,
    preprocess_for_vision_ocr,
)
from src.parser.reader import compute_file_sha256, parse_resume_pages


class _FakeResponse:
    def __init__(self, payload: dict[str, Any], status_error: Exception | None = None) -> None:
        self._payload = payload
        self._status_error = status_error

    def raise_for_status(self) -> None:
        if self._status_error is not None:
            raise self._status_error

    def json(self) -> dict[str, Any]:
        return self._payload


class _FakeVisionOCR:
    backend_name = "vision"

    def __init__(self, model: str, text: str) -> None:
        self.model = model
        self.text = text
        self.calls = 0

    def image_to_text(self, image: Image.Image) -> str:
        self.calls += 1
        return self.text


class _FakeTesseractOCR:
    backend_name = "tesseract"
    model: str | None = None

    def __init__(self, text: str) -> None:
        self.text = text
        self.calls = 0

    def image_to_text(self, image: Image.Image) -> str:
        self.calls += 1
        return self.text


def test_preprocess_for_vision_ocr_rgba_and_downscale() -> None:
    rgba = Image.new("RGBA", (2400, 1200), (0, 0, 0, 0))
    rgba.putpixel((1200, 600), (10, 20, 30, 255))
    processed = preprocess_for_vision_ocr(rgba, max_side=1600)
    assert processed.mode == "RGB"
    assert processed.size == (1600, 800)
    assert processed.getpixel((0, 0)) == (255, 255, 255)


def test_preprocess_for_vision_ocr_does_not_upscale_small_image() -> None:
    img = Image.new("RGB", (500, 700), (255, 255, 255))
    processed = preprocess_for_vision_ocr(img, max_side=1600)
    assert processed.mode == "RGB"
    assert processed.size == (500, 700)


def test_strip_outer_code_fence() -> None:
    assert _strip_outer_code_fence("```text\nAlice Doe\nalice@example.com\n```") == (
        "Alice Doe\nalice@example.com"
    )
    assert _strip_outer_code_fence("Plain OCR text") == "Plain OCR text"


def test_vision_ocr_ensure_available_and_missing_model(monkeypatch: pytest.MonkeyPatch) -> None:
    get_calls: list[str] = []

    def fake_get(url: str, timeout: int) -> _FakeResponse:
        get_calls.append(url)
        return _FakeResponse({"models": [{"name": "qwen3-vl:2b"}, {"name": "llama3.2:latest"}]})

    monkeypatch.setattr("src.parser.ocr.requests.get", fake_get)

    engine = VisionOllamaOCR(base_url="http://localhost:11434", model="qwen3-vl:2b")
    engine.ensure_available()
    engine.ensure_available()
    assert len(get_calls) == 1

    missing = VisionOllamaOCR(base_url="http://localhost:11434", model="qwen2.5vl:3b")
    with pytest.raises(RuntimeError, match="ollama pull qwen2.5vl:3b"):
        missing.ensure_available()


def test_vision_ocr_ensure_available_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_get(url: str, timeout: int) -> _FakeResponse:
        raise requests.ConnectionError("refused")

    monkeypatch.setattr("src.parser.ocr.requests.get", fail_get)
    engine = VisionOllamaOCR(base_url="http://localhost:11434", model="qwen3-vl:2b")
    with pytest.raises(RuntimeError, match="Cannot reach Ollama server"):
        engine.ensure_available()


def test_vision_ocr_image_to_text_sends_base64_and_parses_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_get(url: str, timeout: int) -> _FakeResponse:
        return _FakeResponse({"models": [{"name": "qwen3-vl:2b"}]})

    def fake_post(url: str, json: dict[str, Any], timeout: int) -> _FakeResponse:
        captured["url"] = url
        captured["payload"] = json
        captured["timeout"] = timeout
        return _FakeResponse({"response": "```text\nJane Doe\njane@example.com\n```"})

    monkeypatch.setattr("src.parser.ocr.requests.get", fake_get)
    monkeypatch.setattr("src.parser.ocr.requests.post", fake_post)

    engine = VisionOllamaOCR(
        base_url="http://localhost:11434/",
        model="qwen3-vl:2b",
        timeout=240,
        max_side=1000,
    )
    text = engine.image_to_text(Image.new("RGBA", (2000, 1000), (255, 255, 255, 255)))
    assert text == "Jane Doe\njane@example.com"
    assert captured["url"] == "http://localhost:11434/api/generate"
    assert captured["timeout"] == 240
    payload = captured["payload"]
    assert payload["model"] == "qwen3-vl:2b"
    assert payload["stream"] is False
    assert payload["options"]["temperature"] == 0
    assert payload["options"]["num_predict"] == 2048
    assert len(payload["images"]) == 1
    decoded = base64.b64decode(payload["images"][0])
    assert decoded.startswith(b"\x89PNG")


def test_create_ocr_engine_selects_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    default_engine = create_ocr_engine(Settings())
    assert isinstance(default_engine, TesseractOCR)
    assert default_engine.backend_name == "tesseract"

    vision_engine = create_ocr_engine(
        Settings(
            ocr_backend="vision",
            vision_ocr_model="qwen3-vl:2b",
            vision_ocr_max_side=1200,
            ollama_timeout=250,
        )
    )
    assert isinstance(vision_engine, VisionOllamaOCR)
    assert vision_engine.backend_name == "vision"
    assert vision_engine.model == "qwen3-vl:2b"
    assert vision_engine.max_side == 1200
    assert vision_engine.timeout == 250


def test_cache_isolation_across_legacy_tesseract_and_vision_models(tmp_path: Path) -> None:
    img_path = tmp_path / "img_cv.png"
    cache_dir = tmp_path / "cache"
    Image.new("RGB", (80, 40), (255, 255, 255)).save(img_path)
    sha = compute_file_sha256(img_path)

    # Seed legacy Task 1 cache (no ocr_backend / ocr_model fields).
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / "img_cv.json"
    cache_file.write_text(
        json.dumps(
            {
                "resume_id": "img_cv",
                "source_sha256": sha,
                "num_pages": 1,
                "pages": [
                    {
                        "resume_id": "img_cv",
                        "page": 1,
                        "raw_text": "Legacy Tesseract text",
                        "source_type": "image_ocr",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    # Legacy cache HIT for Tesseract mode.
    tess = _FakeTesseractOCR("Should not run")
    pages_tess = parse_resume_pages(img_path, "img_cv", cache_dir=cache_dir, ocr_engine=tess)
    assert pages_tess[0].raw_text == "Legacy Tesseract text"
    assert tess.calls == 0

    # Legacy cache MISS when switching to Vision mode -> runs Vision OCR and writes metadata.
    vis_a = _FakeVisionOCR("qwen3-vl:2b", "Vision 2B text")
    pages_vis_a = parse_resume_pages(img_path, "img_cv", cache_dir=cache_dir, ocr_engine=vis_a)
    assert pages_vis_a[0].raw_text == "Vision 2B text"
    assert vis_a.calls == 1
    meta_a = json.loads(cache_file.read_text(encoding="utf-8"))
    assert meta_a["ocr_backend"] == "vision"
    assert meta_a["ocr_model"] == "qwen3-vl:2b"

    # Same backend + same model -> cache HIT.
    vis_a_repeat = _FakeVisionOCR("qwen3-vl:2b", "Should not rerun")
    pages_hit = parse_resume_pages(img_path, "img_cv", cache_dir=cache_dir, ocr_engine=vis_a_repeat)
    assert pages_hit[0].raw_text == "Vision 2B text"
    assert vis_a_repeat.calls == 0

    # Same backend + different model -> cache MISS.
    vis_b = _FakeVisionOCR("qwen2.5vl:3b", "Vision 3B text")
    pages_vis_b = parse_resume_pages(img_path, "img_cv", cache_dir=cache_dir, ocr_engine=vis_b)
    assert pages_vis_b[0].raw_text == "Vision 3B text"
    assert vis_b.calls == 1
    meta_b = json.loads(cache_file.read_text(encoding="utf-8"))
    assert meta_b["ocr_model"] == "qwen2.5vl:3b"

    # Switching back to Tesseract -> cache MISS (must not reuse Vision output).
    tess2 = _FakeTesseractOCR("Fresh Tesseract text")
    pages_tess2 = parse_resume_pages(img_path, "img_cv", cache_dir=cache_dir, ocr_engine=tess2)
    assert pages_tess2[0].raw_text == "Fresh Tesseract text"
    assert tess2.calls == 1


def test_vision_ocr_only_runs_on_ocr_fallback_pages_and_pdf_text_cache_hits(tmp_path: Path) -> None:
    pdf_path = tmp_path / "mixed.pdf"
    cache_dir = tmp_path / "cache"

    doc = pymupdf.open()
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text(
        (50, 80),
        "Alex Nguyen - Senior Backend Engineer with Python, Go, Docker, Kubernetes experience.",
    )
    doc.new_page(width=595, height=842)  # blank scan page -> pdf_ocr
    doc.save(str(pdf_path))
    doc.close()

    vis = _FakeVisionOCR("qwen3-vl:2b", "Vision transcribed scanned page 2")
    pages = parse_resume_pages(
        pdf_path,
        "pdf_mixed",
        cache_dir=cache_dir,
        ocr_engine=vis,
        min_chars_per_page=40,
        ocr_dpi=72,
    )
    assert vis.calls == 1
    assert pages[0].source_type == "pdf_text"
    assert "Alex Nguyen" in pages[0].raw_text
    assert pages[1].source_type == "pdf_ocr"
    assert pages[1].raw_text == "Vision transcribed scanned page 2"

    # Pure pdf_text cache remains valid even when switching OCR backend.
    text_only_pdf = tmp_path / "text_only.pdf"
    doc2 = pymupdf.open()
    tp1 = doc2.new_page(width=595, height=842)
    tp1.insert_text(
        (50, 80),
        "Jordan Tran - Data Engineer with SQL, Spark, Airflow, Python and AWS experience.",
    )
    doc2.save(str(text_only_pdf))
    doc2.close()

    tess = _FakeTesseractOCR("unused")
    parse_resume_pages(text_only_pdf, "pdf_text_only", cache_dir=cache_dir, ocr_engine=tess)
    vis_unused = _FakeVisionOCR("qwen3-vl:2b", "should never be called")
    cached_text = parse_resume_pages(
        text_only_pdf, "pdf_text_only", cache_dir=cache_dir, ocr_engine=vis_unused
    )
    assert cached_text[0].source_type == "pdf_text"
    assert vis_unused.calls == 0
