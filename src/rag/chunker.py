"""Page-preserving section-based chunking for English resumes."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from src.parser.reader import PageRecord

DEFAULT_MAX_CHUNK_CHARS = 1400
DEFAULT_CHUNK_OVERLAP_CHARS = 150

# Ordered list of (canonical_section, header_regex) matched against normalized header lines.
_SECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "summary",
        re.compile(
            r"^(?:professional\s+summary|executive\s+summary|career\s+summary|summary|"
            r"career\s+objective|objective|profile|professional\s+profile|about\s+me|about)$",
            re.IGNORECASE,
        ),
    ),
    (
        "experience",
        re.compile(
            r"^(?:work\s+experience|professional\s+experience|relevant\s+experience|"
            r"employment\s+history|work\s+history|career\s+history|employment|"
            r"experience|internships?)$",
            re.IGNORECASE,
        ),
    ),
    (
        "education",
        re.compile(
            r"^(?:educational\s+background|academic\s+background|academics|"
            r"education(?:\s+&\s+training)?|qualifications)$",
            re.IGNORECASE,
        ),
    ),
    (
        "skills",
        re.compile(
            r"^(?:technical\s+skills|core\s+skills|key\s+skills|skills\s*&\s*technologies|"
            r"tools\s*&\s*technologies|core\s+competencies|competencies|technologies|"
            r"tech\s+stack|technical\s+expertise|skills|programming\s+languages)$",
            re.IGNORECASE,
        ),
    ),
    (
        "projects",
        re.compile(
            r"^(?:personal\s+projects|selected\s+projects|key\s+projects|notable\s+projects|"
            r"academic\s+projects|projects(?:\s*&\s*activities)?|open\s+source)$",
            re.IGNORECASE,
        ),
    ),
    (
        "certifications",
        re.compile(
            r"^(?:licenses\s*&\s*certifications|certifications\s*&\s*licenses|"
            r"certifications|certificates|licenses|honors\s*&\s*awards|awards|"
            r"achievements|courses\s*&\s*certifications|courses|training)$",
            re.IGNORECASE,
        ),
    ),
    (
        "languages",
        re.compile(
            r"^(?:spoken\s+languages|language\s+proficiency|languages)$",
            re.IGNORECASE,
        ),
    ),
    (
        "other",
        re.compile(
            r"^(?:publications|volunteer(?:ing|\s+experience)?|activities|extracurricular|"
            r"interests|hobbies|references|additional\s+information)$",
            re.IGNORECASE,
        ),
    ),
]

_DECORATION_PREFIX_RE = re.compile(r"^[\s•·▪▸►*\-–—#\d.)\]]+")
_DECORATION_SUFFIX_RE = re.compile(r"[:\s\-–—_=|]+$")


@dataclass(frozen=True)
class SectionChunk:
    """A single page-scoped chunk preserving raw text for citation verification."""

    chunk_id: str
    resume_id: str
    page: int  # 1-based
    section: str
    raw_text: str


def format_chunk_for_embedding(chunk: SectionChunk, candidate_name: str | None = None) -> str:
    """Build an identity-aware text representation for dense embedding only."""
    parts = []
    if candidate_name and candidate_name.strip():
        parts.append(f"Candidate: {candidate_name.strip()}")
    parts.append(f"Resume: {chunk.resume_id}")
    parts.append(f"Section: {chunk.section}")
    return f"{' | '.join(parts)}\n{chunk.raw_text}"


def detect_section_header(line: str) -> str | None:
    """Return canonical section name if line looks like a resume section heading."""
    stripped = line.strip()
    if not stripped or len(stripped) > 60:
        return None
    cleaned = _DECORATION_PREFIX_RE.sub("", stripped)
    cleaned = _DECORATION_SUFFIX_RE.sub("", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return None
    for canonical, pattern in _SECTION_PATTERNS:
        if pattern.match(cleaned):
            return canonical
    return None


def _split_long_text(
    text: str,
    max_chunk_chars: int = DEFAULT_MAX_CHUNK_CHARS,
    overlap_chars: int = DEFAULT_CHUNK_OVERLAP_CHARS,
) -> list[str]:
    """Split text exceeding max_chunk_chars along line boundaries with light overlap."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chunk_chars:
        return [cleaned]

    lines = [ln.rstrip() for ln in cleaned.splitlines()]
    chunks: list[str] = []
    current_lines: list[str] = []
    current_len = 0

    for line in lines:
        line_len = len(line) + 1  # account for newline
        if current_lines and current_len + line_len > max_chunk_chars:
            chunks.append("\n".join(current_lines).strip())
            # Keep trailing lines up to overlap_chars for continuity.
            overlap_lines: list[str] = []
            overlap_len = 0
            if overlap_chars > 0:
                for prev in reversed(current_lines):
                    if overlap_len + len(prev) + 1 > overlap_chars and overlap_lines:
                        break
                    overlap_lines.append(prev)
                    overlap_len += len(prev) + 1
                overlap_lines.reverse()
            current_lines = overlap_lines
            current_len = sum(len(x) + 1 for x in current_lines)

        if len(line) > max_chunk_chars:
            # Flush anything buffered first, then slice the oversized line by words/chars.
            if current_lines:
                chunks.append("\n".join(current_lines).strip())
                current_lines = []
                current_len = 0
            step = max(1, max_chunk_chars - max(0, overlap_chars))
            start = 0
            while start < len(line):
                end = min(len(line), start + max_chunk_chars)
                piece = line[start:end].strip()
                if piece:
                    chunks.append(piece)
                if end >= len(line):
                    break
                start += step
        else:
            current_lines.append(line)
            current_len += line_len

    if current_lines:
        tail = "\n".join(current_lines).strip()
        if tail and (not chunks or tail != chunks[-1]):
            chunks.append(tail)

    return [c for c in chunks if c]


def chunk_page(
    page_record: PageRecord,
    *,
    initial_section: str | None = None,
    max_chunk_chars: int = DEFAULT_MAX_CHUNK_CHARS,
    overlap_chars: int = DEFAULT_CHUNK_OVERLAP_CHARS,
) -> tuple[list[SectionChunk], str]:
    """Split a single 1-based PageRecord into SectionChunk items without crossing pages."""
    raw = page_record.raw_text.strip()
    if not raw:
        fallback = initial_section or ("header" if page_record.page == 1 else "other")
        return [], fallback

    current_section = initial_section or ("header" if page_record.page == 1 else "other")
    sections: list[tuple[str, list[str]]] = []
    buffer: list[str] = []

    for line in raw.splitlines():
        detected = detect_section_header(line)
        if detected is not None:
            if any(x.strip() for x in buffer):
                sections.append((current_section, buffer))
            current_section = detected
            buffer = [line]
        else:
            buffer.append(line)

    if any(x.strip() for x in buffer):
        sections.append((current_section, buffer))

    chunks: list[SectionChunk] = []
    counter = 0
    for section_name, section_lines in sections:
        section_text = "\n".join(section_lines).strip()
        if not section_text:
            continue
        for piece in _split_long_text(
            section_text,
            max_chunk_chars=max_chunk_chars,
            overlap_chars=overlap_chars,
        ):
            counter += 1
            chunk_id = f"{page_record.resume_id}_p{page_record.page}_{section_name}_{counter}"
            chunks.append(
                SectionChunk(
                    chunk_id=chunk_id,
                    resume_id=page_record.resume_id,
                    page=int(page_record.page),
                    section=section_name,
                    raw_text=piece,
                )
            )

    return chunks, current_section


def chunk_pages(
    pages: list[PageRecord],
    *,
    max_chunk_chars: int = DEFAULT_MAX_CHUNK_CHARS,
    overlap_chars: int = DEFAULT_CHUNK_OVERLAP_CHARS,
) -> list[SectionChunk]:
    """Chunk all pages of a resume in ascending page order while keeping page boundaries."""
    all_chunks: list[SectionChunk] = []
    carry_section: str | None = None
    for page_record in sorted(pages, key=lambda rec: rec.page):
        page_chunks, carry_section = chunk_page(
            page_record,
            initial_section=carry_section if page_record.page > 1 else None,
            max_chunk_chars=max_chunk_chars,
            overlap_chars=overlap_chars,
        )
        all_chunks.extend(page_chunks)
    return all_chunks


def _format_extracted_sections(record: dict[str, Any]) -> list[tuple[str, str]]:
    """Convert a validated resume JSON record into (section, text) pairs."""
    sections: list[tuple[str, str]] = []

    header_parts = [
        str(record[key]).strip()
        for key in ("name", "email", "phone")
        if record.get(key) and str(record.get(key)).strip()
    ]
    if header_parts:
        sections.append(("header", "\n".join(header_parts)))

    edu_lines: list[str] = []
    for item in record.get("education") or []:
        if not isinstance(item, dict):
            continue
        line_parts = [
            str(item.get(k)).strip()
            for k in ("degree", "institution", "start_date", "end_date")
            if item.get(k)
        ]
        if item.get("gpa"):
            line_parts.append(f"GPA: {item['gpa']}")
        if line_parts:
            edu_lines.append(" | ".join(line_parts))
    if edu_lines:
        sections.append(("education", "Education\n" + "\n".join(edu_lines)))

    exp_lines: list[str] = []
    for item in record.get("experience") or []:
        if not isinstance(item, dict):
            continue
        head = " | ".join(
            str(item.get(k)).strip()
            for k in ("title", "company", "start_date", "end_date", "location")
            if item.get(k)
        )
        if head:
            exp_lines.append(head)
        for hl in item.get("highlights") or []:
            if hl and str(hl).strip():
                exp_lines.append(f"- {str(hl).strip()}")
    if exp_lines:
        sections.append(("experience", "Experience\n" + "\n".join(exp_lines)))

    skills = [str(s).strip() for s in (record.get("skills") or []) if s and str(s).strip()]
    if skills:
        sections.append(("skills", "Skills\n" + ", ".join(skills)))

    proj_lines: list[str] = []
    for item in record.get("projects") or []:
        if not isinstance(item, dict):
            continue
        head = " | ".join(str(item.get(k)).strip() for k in ("name", "url") if item.get(k))
        if head:
            proj_lines.append(head)
        if item.get("description"):
            proj_lines.append(str(item["description"]).strip())
        techs = [str(t).strip() for t in (item.get("technologies") or []) if t and str(t).strip()]
        if techs:
            proj_lines.append("Technologies: " + ", ".join(techs))
    if proj_lines:
        sections.append(("projects", "Projects\n" + "\n".join(proj_lines)))

    cert_lines: list[str] = []
    for item in record.get("certifications") or []:
        if not isinstance(item, dict):
            continue
        parts = [str(item.get(k)).strip() for k in ("name", "issuer", "date") if item.get(k)]
        if parts:
            cert_lines.append(" | ".join(parts))
    if cert_lines:
        sections.append(("certifications", "Certifications\n" + "\n".join(cert_lines)))

    return sections


def pages_from_extracted_record(resume_id: str, record: dict[str, Any]) -> list[PageRecord]:
    """Synthesize a single 1-based PageRecord from an extracted resume JSON record."""
    sections = _format_extracted_sections(record)
    combined = "\n\n".join(text for _, text in sections).strip()
    return [
        PageRecord(
            resume_id=resume_id,
            page=1,
            raw_text=combined,
            source_type="extracted_json",
        )
    ]


def chunks_from_extracted_record(
    resume_id: str,
    record: dict[str, Any],
    *,
    max_chunk_chars: int = DEFAULT_MAX_CHUNK_CHARS,
    overlap_chars: int = DEFAULT_CHUNK_OVERLAP_CHARS,
) -> list[SectionChunk]:
    """Create page-1 SectionChunk items directly from an extracted resume JSON record."""
    chunks: list[SectionChunk] = []
    counter = 0
    for section_name, section_text in _format_extracted_sections(record):
        for piece in _split_long_text(
            section_text,
            max_chunk_chars=max_chunk_chars,
            overlap_chars=overlap_chars,
        ):
            counter += 1
            chunks.append(
                SectionChunk(
                    chunk_id=f"{resume_id}_p1_{section_name}_{counter}",
                    resume_id=resume_id,
                    page=1,
                    section=section_name,
                    raw_text=piece,
                )
            )
    return chunks
