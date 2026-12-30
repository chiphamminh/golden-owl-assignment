"""Page-level document reader with PyMuPDF text extraction, OCR fallback, and SHA-256 caching."""

from __future__ import annotations

import hashlib
import io
import json
from dataclasses import asdict, dataclass
from pathlib import Path

import pymupdf
from PIL import Image

from src.parser.layout import extract_page_text_pymupdf
from src.parser.ocr import OCREngine, TesseractOCR

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}


@dataclass(frozen=True)
class PageRecord:
    """Standard intermediate page representation shared with Sprint 3 indexing/citations."""

    resume_id: str
    page: int  # 1-based
    raw_text: str
    source_type: str  # "pdf_text" | "pdf_ocr" | "image_ocr"


def compute_file_sha256(file_path: Path) -> str:
    """Compute SHA-256 digest of a file's raw bytes."""
    hasher = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _non_ws_len(text: str) -> int:
    return sum(1 for ch in text if not ch.isspace())


def _load_valid_cache(cache_file: Path, expected_sha256: str) -> list[PageRecord] | None:
    if not cache_file.exists():
        return None
    try:
        payload = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict) or payload.get("source_sha256") != expected_sha256:
        return None
    raw_pages = payload.get("pages")
    if not isinstance(raw_pages, list) or not raw_pages:
        return None

    records: list[PageRecord] = []
    for item in raw_pages:
        if not isinstance(item, dict):
            return None
        try:
            records.append(
                PageRecord(
                    resume_id=str(item["resume_id"]),
                    page=int(item["page"]),
                    raw_text=str(item["raw_text"]),
                    source_type=str(item["source_type"]),
                )
            )
        except (KeyError, TypeError, ValueError):
            return None
    return records


def format_pages_preview(pages: list[PageRecord]) -> str:
    """Format pages as human-readable plain text with page & source_type headers."""
    sections = []
    for p in sorted(pages, key=lambda rec: rec.page):
        sections.append(f"=== PAGE {p.page} ({p.source_type}) ===\n{p.raw_text.strip()}")
    return "\n\n".join(sections).strip() + "\n"


def _save_cache(
    cache_file: Path,
    resume_id: str,
    source_sha256: str,
    pages: list[PageRecord],
) -> None:
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "resume_id": resume_id,
        "source_sha256": source_sha256,
        "num_pages": len(pages),
        "pages": [asdict(p) for p in pages],
    }
    cache_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    # Companion human-readable text preview (does not alter the JSON cache contract).
    preview_file = cache_file.with_suffix(".txt")
    preview_file.write_text(format_pages_preview(pages), encoding="utf-8")


def parse_resume_pages(
    file_path: Path,
    resume_id: str,
    *,
    cache_dir: Path | None = None,
    ocr_engine: OCREngine | None = None,
    tesseract_cmd: str | None = None,
    min_chars_per_page: int = 40,
    ocr_dpi: int = 400,
) -> list[PageRecord]:
    """Parse a PDF or image resume into 1-based PageRecord entries with optional caching."""
    if not file_path.exists():
        raise FileNotFoundError(f"Resume file not found: {file_path}")

    source_sha256 = compute_file_sha256(file_path)
    cache_file = cache_dir / f"{resume_id}.json" if cache_dir is not None else None
    if cache_file is not None:
        cached = _load_valid_cache(cache_file, source_sha256)
        if cached is not None:
            return cached

    engine = ocr_engine
    suffix = file_path.suffix.lower()
    pages: list[PageRecord] = []

    if suffix in IMAGE_EXTENSIONS:
        if engine is None:
            engine = TesseractOCR(tesseract_cmd=tesseract_cmd)
        with Image.open(file_path) as img:
            raw_text = engine.image_to_text(img)
        pages.append(
            PageRecord(
                resume_id=resume_id,
                page=1,
                raw_text=raw_text,
                source_type="image_ocr",
            )
        )
    elif suffix == ".pdf":
        with pymupdf.open(str(file_path)) as doc:
            for idx, page in enumerate(doc):
                page_num = idx + 1
                text = extract_page_text_pymupdf(page)
                if _non_ws_len(text) < min_chars_per_page:
                    if engine is None:
                        engine = TesseractOCR(tesseract_cmd=tesseract_cmd)
                    pixmap = page.get_pixmap(dpi=ocr_dpi)
                    with Image.open(io.BytesIO(pixmap.tobytes("png"))) as img:
                        ocr_text = engine.image_to_text(img)
                    pages.append(
                        PageRecord(
                            resume_id=resume_id,
                            page=page_num,
                            raw_text=ocr_text,
                            source_type="pdf_ocr",
                        )
                    )
                else:
                    pages.append(
                        PageRecord(
                            resume_id=resume_id,
                            page=page_num,
                            raw_text=text,
                            source_type="pdf_text",
                        )
                    )
    else:
        raise ValueError(f"Unsupported resume file extension: {file_path.suffix!r}")

    if cache_file is not None:
        _save_cache(cache_file, resume_id, source_sha256, pages)

    return pages


def combine_pages_text(pages: list[PageRecord]) -> str:
    """Combine page records with explicit 1-based page markers for LLM extraction."""
    sections = []
    for p in sorted(pages, key=lambda rec: rec.page):
        sections.append(f"=== PAGE {p.page} ===\n{p.raw_text.strip()}")
    return "\n\n".join(sections).strip()
