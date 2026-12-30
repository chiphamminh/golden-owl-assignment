"""Unit tests for src.parser modules (id_utils, layout, ocr, reader cache)."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest
from PIL import Image

from src.parser.id_utils import compute_resume_id, discover_resumes
from src.parser.layout import TextBlock, sort_blocks_reading_order
from src.parser.ocr import preprocess_for_ocr
from src.parser.reader import parse_resume_pages


class _FakeOCR:
    def __init__(self, text: str = "OCR extracted resume text with enough characters.") -> None:
        self.text = text
        self.calls = 0

    def image_to_text(self, image: Image.Image) -> str:
        self.calls += 1
        return self.text


def test_id_utils_conventions_and_discovery(tmp_path: Path) -> None:
    base = tmp_path / "resumes"
    (base / "pdf").mkdir(parents=True)
    (base / "img").mkdir(parents=True)
    (base / "pdf_scanned").mkdir(parents=True)

    f_flat = base / "alice.pdf"
    f_pdf = base / "pdf" / "CV1_2col.pdf"
    f_img = base / "img" / "CV1_2col.png"
    f_prefixed = base / "pdf" / "pdf_CV2_1col.pdf"
    f_scan = base / "pdf_scanned" / "scan_CV1_1col.pdf"
    f_ignored = base / "notes.txt"

    for f in (f_flat, f_pdf, f_img, f_prefixed, f_scan, f_ignored):
        f.write_bytes(b"dummy")

    assert compute_resume_id(f_flat, base) == "alice"
    assert compute_resume_id(f_pdf, base) == "pdf_CV1_2col"
    assert compute_resume_id(f_img, base) == "img_CV1_2col"
    assert compute_resume_id(f_prefixed, base) == "pdf_CV2_1col"
    assert compute_resume_id(f_scan, base) == "scan_CV1_1col"

    discovered = discover_resumes(base)
    assert set(discovered.keys()) == {
        "alice",
        "pdf_CV1_2col",
        "img_CV1_2col",
        "pdf_CV2_1col",
        "scan_CV1_1col",
    }


def test_id_utils_rejects_duplicate_and_missing_dir(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        discover_resumes(tmp_path / "does_not_exist")

    base = tmp_path / "dup"
    base.mkdir()
    (base / "same.pdf").write_bytes(b"a")
    (base / "same.png").write_bytes(b"b")
    with pytest.raises(ValueError, match="Duplicate resume_id"):
        discover_resumes(base)


def test_layout_single_column_top_to_bottom() -> None:
    blocks = [
        TextBlock(50, 200, 500, 220, "Experience: Engineer"),
        TextBlock(50, 40, 500, 70, "Jane Doe"),
        TextBlock(50, 120, 500, 140, "Summary: Backend developer"),
    ]
    ordered = sort_blocks_reading_order(blocks, page_width=600)
    assert [b.text for b in ordered] == [
        "Jane Doe",
        "Summary: Backend developer",
        "Experience: Engineer",
    ]


def test_layout_two_column_no_interleaving() -> None:
    blocks = [
        TextBlock(40, 20, 560, 60, "HEADER: Alex Nguyen - Senior Engineer"),
        # Left column (sidebar 35%)
        TextBlock(40, 100, 200, 140, "LEFT-1: Skills Python Go"),
        TextBlock(40, 180, 200, 220, "LEFT-2: Education BSc CS"),
        # Right column (main 65%)
        TextBlock(240, 100, 560, 140, "RIGHT-1: Experience Acme Corp"),
        TextBlock(240, 180, 560, 220, "RIGHT-2: Projects Distributed Cache"),
        TextBlock(40, 760, 560, 790, "FOOTER: Page 1"),
    ]
    ordered = sort_blocks_reading_order(blocks, page_width=600)
    texts = [b.text for b in ordered]
    assert texts == [
        "HEADER: Alex Nguyen - Senior Engineer",
        "LEFT-1: Skills Python Go",
        "LEFT-2: Education BSc CS",
        "RIGHT-1: Experience Acme Corp",
        "RIGHT-2: Projects Distributed Cache",
        "FOOTER: Page 1",
    ]


def test_ocr_preprocess_transparent_rgba_becomes_white_bg() -> None:
    rgba = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    rgba.putpixel((5, 5), (0, 0, 0, 255))
    processed = preprocess_for_ocr(rgba)
    assert processed.mode == "L"
    assert processed.getpixel((0, 0)) == 255
    assert processed.getpixel((5, 5)) == 0


def test_ocr_preprocess_upscales_low_res_image() -> None:
    img = Image.new("RGB", (500, 700), (255, 255, 255))
    processed = preprocess_for_ocr(img)
    assert processed.mode == "L"
    assert processed.width == 2000
    assert processed.height == 2800


def test_reader_image_cache_hit_and_invalidation(tmp_path: Path) -> None:
    img_path = tmp_path / "cv.png"
    cache_dir = tmp_path / "cache"
    Image.new("RGB", (60, 30), (255, 255, 255)).save(img_path)

    ocr1 = _FakeOCR("First OCR pass")
    pages1 = parse_resume_pages(img_path, "img_cv", cache_dir=cache_dir, ocr_engine=ocr1)
    assert len(pages1) == 1
    assert pages1[0].page == 1
    assert pages1[0].source_type == "image_ocr"
    assert pages1[0].raw_text == "First OCR pass"
    assert ocr1.calls == 1
    preview = cache_dir / "img_cv.txt"
    assert preview.exists()
    preview_text = preview.read_text(encoding="utf-8")
    assert "=== PAGE 1 (image_ocr) ===" in preview_text
    assert "First OCR pass" in preview_text

    # Cache hit: OCR should not run again
    ocr2 = _FakeOCR("Second OCR pass")
    pages2 = parse_resume_pages(img_path, "img_cv", cache_dir=cache_dir, ocr_engine=ocr2)
    assert pages2[0].raw_text == "First OCR pass"
    assert ocr2.calls == 0

    # Modify file bytes -> cache invalidated
    Image.new("RGB", (60, 30), (250, 250, 250)).save(img_path)
    pages3 = parse_resume_pages(img_path, "img_cv", cache_dir=cache_dir, ocr_engine=ocr2)
    assert pages3[0].raw_text == "Second OCR pass"
    assert ocr2.calls == 1


def test_reader_pdf_text_and_ocr_fallback(tmp_path: Path) -> None:
    pdf_path = tmp_path / "mixed.pdf"
    doc = pymupdf.open()

    # Page 1: text PDF
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text(
        (50, 80),
        "Alex Nguyen - Senior Backend Developer with Python, Go, PostgreSQL and Docker experience.",
    )
    # Page 2: blank/scan page -> triggers OCR fallback
    doc.new_page(width=595, height=842)
    doc.save(str(pdf_path))
    doc.close()

    ocr = _FakeOCR("Scanned page 2 text")
    pages = parse_resume_pages(
        pdf_path,
        "pdf_mixed",
        cache_dir=tmp_path / "cache",
        ocr_engine=ocr,
        min_chars_per_page=40,
        ocr_dpi=72,
    )
    assert len(pages) == 2
    assert pages[0].page == 1 and pages[0].source_type == "pdf_text"
    assert "Alex Nguyen" in pages[0].raw_text
    assert pages[1].page == 2 and pages[1].source_type == "pdf_ocr"
    assert pages[1].raw_text == "Scanned page 2 text"
    assert ocr.calls == 1
