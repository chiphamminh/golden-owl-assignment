"""Unit tests for page-preserving section-based chunking."""

from __future__ import annotations

from src.parser.reader import PageRecord
from src.rag.chunker import (
    chunk_pages,
    chunks_from_extracted_record,
    detect_section_header,
    format_chunk_for_embedding,
    pages_from_extracted_record,
)


def test_detect_section_header_recognizes_common_headings() -> None:
    assert detect_section_header("SUMMARY") == "summary"
    assert detect_section_header("Work Experience:") == "experience"
    assert detect_section_header("• Technical Skills") == "skills"
    assert detect_section_header("EDUCATION") == "education"
    assert detect_section_header("Certifications & Licenses") == "certifications"
    assert detect_section_header("Personal Projects") == "projects"
    assert detect_section_header("Languages") == "languages"
    assert detect_section_header("Built a high-throughput API with Kafka and Spring Boot.") is None


def test_chunk_pages_splits_sections_and_preserves_page_boundaries() -> None:
    pages = [
        PageRecord(
            resume_id="cv_01",
            page=1,
            raw_text=(
                "Jane Doe\njane@example.com\n\n"
                "Summary\nSenior backend engineer.\n\n"
                "Work Experience\nAcme Corp - Built REST APIs\n\n"
                "Skills\nPython, PostgreSQL, Docker"
            ),
            source_type="pdf_text",
        ),
        PageRecord(
            resume_id="cv_01",
            page=2,
            raw_text="Certifications\nAWS Solutions Architect (2023)",
            source_type="pdf_text",
        ),
    ]

    chunks = chunk_pages(pages)
    p1_chunks = [c for c in chunks if c.page == 1]
    p2_chunks = [c for c in chunks if c.page == 2]

    assert [c.section for c in p1_chunks] == ["header", "summary", "experience", "skills"]
    assert [c.section for c in p2_chunks] == ["certifications"]
    assert all(c.resume_id == "cv_01" for c in chunks)
    # Never mix page 1 text into page 2 chunks or vice versa.
    assert all("AWS Solutions Architect" not in c.raw_text for c in p1_chunks)
    assert all("Jane Doe" not in c.raw_text for c in p2_chunks)

    embedded_text = format_chunk_for_embedding(p1_chunks[0], candidate_name="Jane Doe")
    assert "Candidate: Jane Doe" in embedded_text
    assert "Resume: cv_01" in embedded_text
    assert "Section: header" in embedded_text


def test_chunk_pages_fallback_without_headers_and_splits_long_section() -> None:
    long_lines = "\n".join(f"Bullet point number {i} describing backend services." for i in range(60))
    page = PageRecord(
        resume_id="scan_01",
        page=1,
        raw_text=long_lines,
        source_type="pdf_ocr",
    )

    chunks = chunk_pages([page], max_chunk_chars=400, overlap_chars=60)
    assert len(chunks) > 1
    assert all(c.section == "header" for c in chunks)
    assert all(c.page == 1 for c in chunks)
    assert all(len(c.raw_text) <= 400 for c in chunks)


def test_chunks_and_pages_from_extracted_record() -> None:
    record = {
        "name": "Minh Nguyen",
        "email": "minh@example.com",
        "phone": "0901234567",
        "education": [
            {
                "degree": "B.Eng CS",
                "institution": "HCMUT",
                "start_date": "2018",
                "end_date": "2022",
                "gpa": "3.6/4.0",
            }
        ],
        "experience": [
            {
                "title": "Backend Engineer",
                "company": "VNG",
                "start_date": "2022",
                "end_date": "Present",
                "location": "HCMC",
                "highlights": ["Built Go microservices"],
            }
        ],
        "skills": ["Go", "Kafka", "PostgreSQL"],
        "projects": [],
        "certifications": [{"name": "CKA", "issuer": "CNCF", "date": "2023"}],
    }

    chunks = chunks_from_extracted_record("cv_minh", record)
    assert {c.section for c in chunks} == {
        "header",
        "education",
        "experience",
        "skills",
        "certifications",
    }
    assert all(c.page == 1 and c.resume_id == "cv_minh" for c in chunks)

    pages = pages_from_extracted_record("cv_minh", record)
    assert len(pages) == 1
    assert pages[0].page == 1
    assert "CKA" in pages[0].raw_text
    assert "Go, Kafka, PostgreSQL" in pages[0].raw_text
