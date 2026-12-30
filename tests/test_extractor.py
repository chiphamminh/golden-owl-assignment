"""Unit tests for SHA-256 extraction cache persistence and invalidation."""

from __future__ import annotations

import json
from pathlib import Path

from src.config import Settings
from src.ie.extractor import extract_directory, load_extracted_cache, save_extracted_cache
from src.parser.reader import compute_file_sha256


class _StubLLM:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def ensure_available(self) -> None:
        return None

    def chat_json(self, system_prompt: str, user_prompt: str) -> str:
        return json.dumps(self.payload)


class _StubOCR:
    def __init__(self, text: str) -> None:
        self.text = text

    def image_to_text(self, image) -> str:  # type: ignore[no-untyped-def]
        return self.text


def test_extracted_cache_roundtrip_and_invalidation(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache" / "extracted"
    record = {
        "name": "Alice Tran",
        "email": "alice@example.com",
        "phone": None,
        "education": [],
        "experience": [],
        "skills": ["Python", "FastAPI"],
        "projects": [],
        "certifications": [],
    }

    save_extracted_cache(cache_dir, "cv_alice", "sha_v1", record)
    assert load_extracted_cache(cache_dir, "cv_alice", "sha_v1") == record
    assert load_extracted_cache(cache_dir, "cv_alice", "sha_v2") is None
    assert load_extracted_cache(cache_dir, "missing_id", "sha_v1") is None


def test_extract_directory_writes_sha256_cache(tmp_path: Path) -> None:
    from PIL import Image

    resumes_dir = tmp_path / "resumes"
    resumes_dir.mkdir()
    img_path = resumes_dir / "sample.png"
    Image.new("RGB", (64, 32), color="white").save(img_path)

    out_dir = tmp_path / "custom_out"
    page_cache_dir = tmp_path / "cache" / "pages"
    extracted_cache_dir = tmp_path / "cache" / "extracted"

    settings = Settings(
        page_cache_dir=page_cache_dir,
        extracted_cache_dir=extracted_cache_dir,
        max_extract_retries=0,
    )
    record = {
        "name": "Bob Le",
        "email": "bob@example.com",
        "phone": None,
        "education": [],
        "experience": [],
        "skills": ["Java"],
        "projects": [],
        "certifications": [],
    }

    written = extract_directory(
        input_dir=resumes_dir,
        output_dir=out_dir,
        settings=settings,
        llm_client=_StubLLM(record),
        ocr_engine=_StubOCR("Bob Le\nbob@example.com\nSkills\nJava\n"),
    )

    assert len(written) == 1
    assert written[0] == out_dir / "sample.json"

    expected_sha = compute_file_sha256(img_path)
    assert load_extracted_cache(extracted_cache_dir, "sample", expected_sha) == record

    # Changing source bytes must invalidate lookup with the new SHA-256.
    Image.new("RGB", (64, 32), color="black").save(img_path)
    new_sha = compute_file_sha256(img_path)
    assert new_sha != expected_sha
    assert load_extracted_cache(extracted_cache_dir, "sample", new_sha) is None
