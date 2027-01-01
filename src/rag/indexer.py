"""Local dense vector indexing (FAISS + JSON metadata store) for resumes."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

import faiss
import numpy as np

from src.config import Settings
from src.ie.extractor import load_extracted_cache
from src.ie.validator import DEFAULT_SCHEMA_PATH, load_schema_validator, validate_resume
from src.parser.id_utils import discover_resumes
from src.parser.ocr import OCREngine, create_ocr_engine
from src.parser.reader import PageRecord, compute_file_sha256, parse_resume_pages
from src.rag.chunker import (
    SectionChunk,
    chunk_pages,
    chunks_from_extracted_record,
    detect_section_header,
    format_chunk_for_embedding,
    pages_from_extracted_record,
)

logger = logging.getLogger(__name__)

VECTORS_FILENAME = "vectors.faiss"
STORE_FILENAME = "store.json"
DEFAULT_REPO_RESUMES_DIR = Path("data/resumes")
DEFAULT_REPO_EXTRACTED_DIR = Path("outputs/extracted")

_BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
_EMAIL_RE = re.compile(r"\S+@\S+\.\S+")
_URL_RE = re.compile(r"(?:https?://|www\.|linkedin\.com|github\.com)", re.IGNORECASE)
_PHONE_LIKE_RE = re.compile(r"^\+?[\d\s\-().]{7,}$")
_GENERIC_HEADERS = {"resume", "curriculum vitae", "cv", "profile", "contact", "page 1"}


class Embedder(Protocol):
    """Protocol for local dense text embedders."""

    model_name: str

    def embed_documents(self, texts: list[str]) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray: ...


class SentenceTransformerEmbedder:
    """Lazy-loading local SentenceTransformer embedder producing L2-normalized float32 vectors."""

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5") -> None:
        self.model_name = model_name
        self._model: Any = None

    def _load(self) -> Any:
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            logger.info("Loading embedding model: %s", self.model_name)
            self._model = SentenceTransformer(self.model_name)
        return self._model

    def _is_bge(self) -> bool:
        return "bge-" in self.model_name.lower()

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)
        model = self._load()
        vecs = model.encode(texts, normalize_embeddings=True, convert_to_numpy=True)
        return np.asarray(vecs, dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        model = self._load()
        query_text = f"{_BGE_QUERY_PREFIX}{text}" if self._is_bge() else text
        vec = model.encode([query_text], normalize_embeddings=True, convert_to_numpy=True)
        return np.asarray(vec[0], dtype=np.float32)


@dataclass
class LoadedIndex:
    """In-memory representation of a persisted FAISS index and metadata store."""

    index: Any  # faiss.Index
    embedding_model: str
    chunks: list[SectionChunk]
    pages: dict[tuple[str, int], str]
    profiles: dict[str, dict[str, Any]]

    def get_page_text(self, resume_id: str, page: int) -> str | None:
        return self.pages.get((resume_id, int(page)))

    def get_resume_pages(self, resume_id: str) -> list[tuple[int, str]]:
        return sorted(
            ((p, txt) for (rid, p), txt in self.pages.items() if rid == resume_id),
            key=lambda item: item[0],
        )


def _l2_normalize(vectors: np.ndarray) -> np.ndarray:
    arr = np.asarray(vectors, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms = np.where(norms == 0, 1.0, norms)
    return arr / norms


def _write_faiss_index(index: Any, path: Path) -> None:
    """Write FAISS index safely even if path contains non-ASCII characters on Windows."""
    raw = faiss.serialize_index(index)
    path.write_bytes(raw.tobytes())


def _read_faiss_index(path: Path) -> Any:
    """Read FAISS index safely even if path contains non-ASCII characters on Windows."""
    buf = np.frombuffer(path.read_bytes(), dtype=np.uint8)
    return faiss.deserialize_index(buf)


def infer_candidate_name(page1_text: str | None) -> str | None:
    """Heuristically infer candidate name from the first plausible line on page 1."""
    if not page1_text:
        return None
    for raw_line in page1_text.splitlines()[:12]:
        line = re.sub(r"\s+", " ", raw_line).strip(" |•·-–—")
        if not line or len(line) < 3 or len(line) > 55:
            continue
        lower = line.lower()
        if lower in _GENERIC_HEADERS:
            continue
        if detect_section_header(line) is not None:
            return None
        if _EMAIL_RE.search(line) or _URL_RE.search(line) or _PHONE_LIKE_RE.match(line):
            continue
        if sum(ch.isdigit() for ch in line) > 2:
            continue
        words = line.split()
        if 2 <= len(words) <= 5 and all(re.match(r"^[A-Za-zÀ-ỹ'.-]+$", w) for w in words):
            return line
    return None


def _summarize_profile(record: dict[str, Any] | None, name: str | None) -> str:
    """Create a concise structured summary string (~60-80 words) for multi-candidate / JD-fit."""
    if not record:
        return f"Name: {name}" if name else ""
    parts: list[str] = []
    if name:
        parts.append(f"Name: {name}")
    edu = record.get("education") or []
    if edu:
        edu_strs = []
        for item in edu[:2]:
            if isinstance(item, dict):
                deg = item.get("degree") or ""
                inst = item.get("institution") or ""
                gpa = f" (GPA {item['gpa']})" if item.get("gpa") else ""
                entry = " - ".join(x for x in (deg, inst) if x) + gpa
                if entry.strip():
                    edu_strs.append(entry.strip())
        if edu_strs:
            parts.append("Education: " + "; ".join(edu_strs))
    exp = record.get("experience") or []
    if exp:
        exp_strs = []
        for item in exp[:3]:
            if isinstance(item, dict):
                title = item.get("title") or ""
                company = item.get("company") or ""
                dates = " to ".join(x for x in (item.get("start_date"), item.get("end_date")) if x)
                entry = " @ ".join(x for x in (title, company) if x)
                if dates:
                    entry += f" ({dates})"
                if entry.strip():
                    exp_strs.append(entry.strip())
        if exp_strs:
            parts.append("Experience: " + "; ".join(exp_strs))
    skills = [str(s).strip() for s in (record.get("skills") or []) if s and str(s).strip()]
    if skills:
        parts.append("Skills: " + ", ".join(skills[:25]))
    certs = record.get("certifications") or []
    if certs:
        cert_strs = [
            str(c.get("name")).strip()
            for c in certs[:10]
            if isinstance(c, dict) and c.get("name")
        ]
        if cert_strs:
            parts.append("Certifications: " + ", ".join(cert_strs))
    return " | ".join(parts)


def build_candidate_profile(
    resume_id: str,
    record: dict[str, Any] | None,
    page1_text: str | None,
    *,
    num_pages: int = 1,
) -> dict[str, Any]:
    """Build normalized candidate profile stored in index metadata."""
    raw_name = record.get("name") if isinstance(record, dict) else None
    name = str(raw_name).strip() if raw_name and str(raw_name).strip() else infer_candidate_name(page1_text)
    skills = (
        [str(s).strip() for s in (record.get("skills") or []) if s and str(s).strip()]
        if isinstance(record, dict)
        else []
    )
    education = list(record.get("education") or []) if isinstance(record, dict) else []
    experience = list(record.get("experience") or []) if isinstance(record, dict) else []
    projects = list(record.get("projects") or []) if isinstance(record, dict) else []
    certifications = list(record.get("certifications") or []) if isinstance(record, dict) else []

    return {
        "resume_id": resume_id,
        "name": name,
        "email": record.get("email") if isinstance(record, dict) else None,
        "phone": record.get("phone") if isinstance(record, dict) else None,
        "num_pages": num_pages,
        "has_extracted_json": record is not None,
        "skills": skills,
        "education": education,
        "experience": experience,
        "projects": projects,
        "certifications": certifications,
        "summary_text": _summarize_profile(record, name),
    }


def _load_valid_json_record(path: Path, validator: Any) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    if validate_resume(data, validator):
        return None
    return data


def _resolve_extracted_record(
    *,
    resume_id: str,
    file_path: Path,
    input_dir: Path,
    source_sha256: str,
    extracted_cache_dir: Path,
    validator: Any,
    repo_resumes_dir: Path = DEFAULT_REPO_RESUMES_DIR,
    repo_extracted_dir: Path = DEFAULT_REPO_EXTRACTED_DIR,
) -> dict[str, Any] | None:
    """Resolve matching IE JSON safely without leaking stale repo outputs onto private sets."""
    # (a) JSON directly inside input_dir
    for candidate in (input_dir / f"{resume_id}.json", file_path.with_suffix(".json")):
        rec = _load_valid_json_record(candidate, validator)
        if rec is not None:
            return rec

    # (b) SHA-256 keyed internal extraction cache
    cached = load_extracted_cache(extracted_cache_dir, resume_id, source_sha256)
    if cached is not None and not validate_resume(cached, validator):
        return cached

    # (c) Existing repo outputs/extracted/ ONLY when indexing repo data/resumes/
    try:
        is_repo_corpus = input_dir.resolve() == repo_resumes_dir.resolve()
    except OSError:
        is_repo_corpus = False
    if is_repo_corpus:
        rec = _load_valid_json_record(repo_extracted_dir / f"{resume_id}.json", validator)
        if rec is not None:
            return rec

    # (d) Graceful fallback: no IE JSON available
    return None


def _discover_extracted_jsons(input_dir: Path, validator: Any) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    for path in sorted(input_dir.rglob("*.json")):
        if not path.is_file():
            continue
        rec = _load_valid_json_record(path, validator)
        if rec is not None:
            records[path.stem] = rec
    return records


def index_directory(
    input_dir: Path,
    settings: Settings,
    *,
    index_dir: Path | None = None,
    embedder: Embedder | None = None,
    ocr_engine: OCREngine | None = None,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
) -> Path:
    """Build and persist FAISS vector index + metadata store from input_dir."""
    if not input_dir.exists():
        raise FileNotFoundError(f"Input directory not found: {input_dir}")
    if not input_dir.is_dir():
        raise NotADirectoryError(f"Input path is not a directory: {input_dir}")

    target_index_dir = index_dir or settings.index_dir
    validator = load_schema_validator(schema_path)

    chunks: list[SectionChunk] = []
    pages_payload: list[dict[str, Any]] = []
    profiles: dict[str, dict[str, Any]] = {}

    raw_resumes = discover_resumes(input_dir)
    if raw_resumes:
        active_ocr_engine = ocr_engine if ocr_engine is not None else create_ocr_engine(settings)
        active_ocr_dpi = (
            settings.vision_ocr_dpi
            if (ocr_engine is None and settings.ocr_backend == "vision")
            else settings.ocr_dpi
        )
        total = len(raw_resumes)
        for idx, (resume_id, file_path) in enumerate(raw_resumes.items(), start=1):
            print(f"[{idx}/{total}] Indexing {resume_id} ({file_path.name})...")
            page_records = parse_resume_pages(
                file_path,
                resume_id,
                cache_dir=settings.page_cache_dir,
                ocr_engine=active_ocr_engine,
                tesseract_cmd=settings.tesseract_cmd,
                min_chars_per_page=settings.ocr_min_chars_per_page,
                ocr_dpi=active_ocr_dpi,
            )
            source_sha256 = compute_file_sha256(file_path)
            ie_record = _resolve_extracted_record(
                resume_id=resume_id,
                file_path=file_path,
                input_dir=input_dir,
                source_sha256=source_sha256,
                extracted_cache_dir=settings.extracted_cache_dir,
                validator=validator,
            )
            page1_text = next((p.raw_text for p in page_records if p.page == 1), None)
            profiles[resume_id] = build_candidate_profile(
                resume_id,
                ie_record,
                page1_text,
                num_pages=len(page_records),
            )
            for p in sorted(page_records, key=lambda rec: rec.page):
                pages_payload.append(asdict(p))
            chunks.extend(chunk_pages(page_records))
    else:
        json_records = _discover_extracted_jsons(input_dir, validator)
        if not json_records:
            raise ValueError(
                f"No supported resume files (.pdf, .png, .jpg, .jpeg) or schema-valid "
                f"extracted JSON files found in {input_dir}"
            )
        total = len(json_records)
        for idx, (resume_id, ie_record) in enumerate(json_records.items(), start=1):
            print(f"[{idx}/{total}] Indexing extracted JSON {resume_id}...")
            synthesized_pages = pages_from_extracted_record(resume_id, ie_record)
            page1_text = synthesized_pages[0].raw_text if synthesized_pages else ""
            profiles[resume_id] = build_candidate_profile(
                resume_id,
                ie_record,
                page1_text,
                num_pages=len(synthesized_pages),
            )
            for p in synthesized_pages:
                pages_payload.append(asdict(p))
            chunks.extend(chunks_from_extracted_record(resume_id, ie_record))

    if not chunks:
        raise ValueError(f"No text content could be extracted for indexing from {input_dir}")

    active_embedder: Embedder = embedder or SentenceTransformerEmbedder(settings.embedding_model)
    embed_texts = [
        format_chunk_for_embedding(
            chunk,
            candidate_name=(profiles.get(chunk.resume_id) or {}).get("name"),
        )
        for chunk in chunks
    ]
    raw_vectors = active_embedder.embed_documents(embed_texts)
    vectors = _l2_normalize(raw_vectors)

    dim = int(vectors.shape[1])
    faiss_index = faiss.IndexFlatIP(dim)
    faiss_index.add(vectors)

    target_index_dir.mkdir(parents=True, exist_ok=True)
    _write_faiss_index(faiss_index, target_index_dir / VECTORS_FILENAME)

    store_payload = {
        "version": 1,
        "embedding_model": active_embedder.model_name,
        "dimension": dim,
        "num_chunks": len(chunks),
        "chunks": [asdict(c) for c in chunks],
        "pages": pages_payload,
        "profiles": profiles,
    }
    store_path = target_index_dir / STORE_FILENAME
    store_path.write_text(json.dumps(store_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return target_index_dir


def load_index(index_dir: Path) -> LoadedIndex:
    """Load persisted FAISS vector index and metadata store from disk."""
    vectors_path = index_dir / VECTORS_FILENAME
    store_path = index_dir / STORE_FILENAME
    if not vectors_path.exists() or not store_path.exists():
        raise FileNotFoundError(
            f"Index not found in {index_dir}. Run `python run.py index --input <dir>` first."
        )

    faiss_index = _read_faiss_index(vectors_path)
    store = json.loads(store_path.read_text(encoding="utf-8"))

    chunks = [
        SectionChunk(
            chunk_id=str(item["chunk_id"]),
            resume_id=str(item["resume_id"]),
            page=int(item["page"]),
            section=str(item["section"]),
            raw_text=str(item["raw_text"]),
        )
        for item in store.get("chunks") or []
    ]
    pages: dict[tuple[str, int], str] = {}
    for item in store.get("pages") or []:
        pages[(str(item["resume_id"]), int(item["page"]))] = str(item["raw_text"])

    profiles = store.get("profiles") or {}
    return LoadedIndex(
        index=faiss_index,
        embedding_model=str(store.get("embedding_model") or "BAAI/bge-small-en-v1.5"),
        chunks=chunks,
        pages=pages,
        profiles=profiles,
    )
