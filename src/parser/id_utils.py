"""Collision-free resume ID computation and input file discovery."""

from __future__ import annotations

from pathlib import Path

SUPPORTED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}


def compute_resume_id(file_path: Path, base_dir: Path) -> str:
    """Compute a collision-free resume_id relative to base_dir.

    Convention (kept in sync with scripts/validate_labels.py):
    - File directly inside base_dir -> <stem>
    - File whose stem already carries its folder prefix (e.g. pdf_*, img_*, scan_*)
      -> <stem> (avoids double prefixing like pdf_pdf_CV1)
    - Otherwise -> <rel_dir_joined_by_underscore>_<stem>
    """
    rel = file_path.relative_to(base_dir)
    if rel.parent == Path("."):
        return rel.stem
    folder = rel.parent.parts[0]
    if rel.stem.startswith(f"{folder}_"):
        return rel.stem
    if folder == "pdf_scanned" and rel.stem.startswith("scan_"):
        return rel.stem
    prefix = "_".join(rel.parent.parts)
    return f"{prefix}_{rel.stem}"


def discover_resumes(resumes_dir: Path) -> dict[str, Path]:
    """Recursively discover supported resume files and map resume_id -> path.

    Raises:
        FileNotFoundError: If resumes_dir does not exist.
        NotADirectoryError: If resumes_dir is not a directory.
        ValueError: If two distinct files produce the same resume_id.
    """
    if not resumes_dir.exists():
        raise FileNotFoundError(f"Input directory not found: {resumes_dir}")
    if not resumes_dir.is_dir():
        raise NotADirectoryError(f"Input path is not a directory: {resumes_dir}")

    mapping: dict[str, Path] = {}
    for path in sorted(resumes_dir.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        rid = compute_resume_id(path, resumes_dir)
        if rid in mapping:
            raise ValueError(
                f"Duplicate resume_id '{rid}' detected for '{path}' and '{mapping[rid]}'"
            )
        mapping[rid] = path
    return mapping
