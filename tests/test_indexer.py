"""Unit tests for local FAISS indexer and candidate metadata integration."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from src.config import Settings
from src.ie.extractor import save_extracted_cache
from src.parser.reader import compute_file_sha256
from src.rag.indexer import (
    STORE_FILENAME,
    VECTORS_FILENAME,
    index_directory,
    infer_candidate_name,
    load_index,
)


class _DeterministicEmbedder:
    model_name = "mock-embedder"

    def _encode_one(self, text: str) -> np.ndarray:
        vec = np.zeros(8, dtype=np.float32)
        lower = text.lower()
        for idx, token in enumerate(["java", "spring", "python", "kubernetes", "aws", "go", "sql", "react"]):
            if token in lower:
                vec[idx] += 1.0
        if float(np.linalg.norm(vec)) == 0.0:
            vec[0] = 0.1
        vec /= float(np.linalg.norm(vec))
        return vec

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return np.stack([self._encode_one(t) for t in texts], axis=0)

    def embed_query(self, text: str) -> np.ndarray:
        return self._encode_one(text)


class _StubOCR:
    def __init__(self, text: str) -> None:
        self.text = text

    def image_to_text(self, image) -> str:  # type: ignore[no-untyped-def]
        return self.text


def test_infer_candidate_name_from_page1() -> None:
    assert infer_candidate_name("Nguyen Tuan Anh\nemail@example.com\nSUMMARY\n") == "Nguyen Tuan Anh"
    assert infer_candidate_name("RESUME\n+84 901 234 567\nAlice Tran\nSkills\n") == "Alice Tran"
    assert infer_candidate_name("SUMMARY\nExperienced engineer") is None


def test_index_raw_resume_without_and_with_sha256_cache(tmp_path: Path) -> None:
    from PIL import Image

    resumes_dir = tmp_path / "resumes"
    resumes_dir.mkdir()
    img_path = resumes_dir / "cv_alpha.png"
    Image.new("RGB", (64, 32), color="white").save(img_path)

    settings = Settings(
        page_cache_dir=tmp_path / "cache" / "pages",
        extracted_cache_dir=tmp_path / "cache" / "extracted",
        index_dir=tmp_path / "index",
    )
    ocr = _StubOCR(
        "Alice Tran\nalice@example.com\n\n"
        "Skills\nPython, SQL, AWS\n\n"
        "Experience\nBackend Engineer at Acme\n"
    )
    embedder = _DeterministicEmbedder()

    # Case 1: no extracted JSON cache yet -> fallback still succeeds cleanly.
    out_dir = index_directory(resumes_dir, settings, embedder=embedder, ocr_engine=ocr)
    assert (out_dir / VECTORS_FILENAME).exists()
    assert (out_dir / STORE_FILENAME).exists()

    loaded = load_index(out_dir)
    assert loaded.index.ntotal == len(loaded.chunks)
    assert loaded.profiles["cv_alpha"]["name"] == "Alice Tran"
    assert loaded.profiles["cv_alpha"]["has_extracted_json"] is False
    assert "Python" in (loaded.get_page_text("cv_alpha", 1) or "")

    # Case 2: populate SHA-256 matching IE cache -> metadata enriched.
    sha = compute_file_sha256(img_path)
    save_extracted_cache(
        settings.extracted_cache_dir,
        "cv_alpha",
        sha,
        {
            "name": "Alice M. Tran",
            "email": "alice@example.com",
            "phone": "0900111222",
            "education": [],
            "experience": [],
            "skills": ["Python", "AWS", "Kubernetes"],
            "projects": [],
            "certifications": [{"name": "CKA", "issuer": "CNCF", "date": "2023"}],
        },
    )
    index_directory(resumes_dir, settings, embedder=embedder, ocr_engine=ocr)
    loaded_enriched = load_index(out_dir)
    assert loaded_enriched.profiles["cv_alpha"]["has_extracted_json"] is True
    assert loaded_enriched.profiles["cv_alpha"]["name"] == "Alice M. Tran"
    assert "CKA" in loaded_enriched.profiles["cv_alpha"]["summary_text"]


def test_index_json_only_directory(tmp_path: Path) -> None:
    json_dir = tmp_path / "extracted_only"
    json_dir.mkdir()
    (json_dir / "cv_bob.json").write_text(
        json.dumps(
            {
                "name": "Bob Le",
                "email": "bob@example.com",
                "phone": None,
                "education": [],
                "experience": [],
                "skills": ["Java", "Spring", "SQL"],
                "projects": [],
                "certifications": [],
            }
        ),
        encoding="utf-8",
    )

    settings = Settings(index_dir=tmp_path / "index")
    out_dir = index_directory(json_dir, settings, embedder=_DeterministicEmbedder())
    loaded = load_index(out_dir)
    assert loaded.profiles["cv_bob"]["name"] == "Bob Le"
    assert loaded.get_page_text("cv_bob", 1) is not None
    assert all(c.resume_id == "cv_bob" and c.page == 1 for c in loaded.chunks)


def test_index_empty_directory_raises(tmp_path: Path) -> None:
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    settings = Settings(index_dir=tmp_path / "index")
    with pytest.raises(ValueError, match="No supported resume files"):
        index_directory(empty_dir, settings, embedder=_DeterministicEmbedder())
