#!/usr/bin/env python3
"""Validate dataset inventory, resume.schema.json, and gold label files.

This script inspects filenames only under data/resumes/ (never reads CV bytes)
and validates JSON/JSONL contracts for Sprint 1 (dataset-and-schema).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

SUPPORTED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}
EXPECTED_FOLDERS = ("pdf", "pdf_scanned", "img")
REQUIRED_QA_TYPES = {"single_candidate", "multi_candidate", "comparison", "jd_fit"}
ALLOWED_QA_TYPES = REQUIRED_QA_TYPES | {"unanswerable"}


def compute_resume_id(file_path: Path, base_dir: Path) -> str:
    """Compute a collision-free resume_id relative to base_dir.

    Convention:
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


def detect_layout(stem: str) -> str:
    lower = stem.lower()
    if "2col" in lower:
        return "2col"
    if "1col" in lower:
        return "1col"
    return "unknown"


def discover_resumes(resumes_dir: Path) -> dict[str, Path]:
    """Discover resume files without reading their contents."""
    if not resumes_dir.exists():
        raise FileNotFoundError(f"Resumes directory not found: {resumes_dir}")
    mapping: dict[str, Path] = {}
    for path in sorted(resumes_dir.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        rid = compute_resume_id(path, resumes_dir)
        if rid in mapping:
            raise ValueError(f"Duplicate resume_id '{rid}' for {path} and {mapping[rid]}")
        mapping[rid] = path
    return mapping


def load_validator(schema_path: Path) -> Draft202012Validator:
    if not schema_path.exists():
        raise FileNotFoundError(f"Schema file not found: {schema_path}")
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def summarize_corpus(resumes: dict[str, Path], resumes_dir: Path) -> list[str]:
    errors: list[str] = []
    counts: dict[str, dict[str, int]] = {}
    for rid, path in resumes.items():
        rel = path.relative_to(resumes_dir)
        folder = rel.parent.parts[0] if rel.parent != Path(".") else "."
        layout = detect_layout(path.stem)
        counts.setdefault(folder, {}).setdefault(layout, 0)
        counts[folder][layout] += 1

    print(f"[corpus] Found {len(resumes)} resumes in {resumes_dir}")
    for folder in sorted(counts):
        detail = ", ".join(f"{k}={v}" for k, v in sorted(counts[folder].items()))
        print(f"  - {folder}: {sum(counts[folder].values())} ({detail})")

    if len(resumes) < 20:
        errors.append(f"Expected >= 20 resumes, found {len(resumes)}")
    for folder in EXPECTED_FOLDERS:
        if folder not in counts:
            errors.append(f"Missing expected input folder in corpus: {folder}/")
    return errors


def validate_jd(jd_path: Path) -> list[str]:
    if not jd_path.exists():
        return [f"Missing job description file: {jd_path}"]
    text = jd_path.read_text(encoding="utf-8").strip()
    errors: list[str] = []
    if len(text) < 300:
        errors.append(f"{jd_path} looks too short ({len(text)} chars, expected >= 300)")
    for marker in ("Responsibilities", "Must-Have", "Nice-to-Have"):
        if marker not in text:
            errors.append(f"{jd_path} missing expected section marker: '{marker}'")
    if not errors:
        print(f"[jd] OK ({len(text)} chars): {jd_path}")
    return errors


def validate_ie_gold(
    ie_path: Path,
    resumes: dict[str, Path],
    resumes_dir: Path,
    validator: Draft202012Validator,
    allow_missing: bool,
) -> list[str]:
    if not ie_path.exists():
        if allow_missing:
            print(f"[ie_gold] SKIP (not created yet): {ie_path}")
            return []
        return [f"Missing IE gold file: {ie_path}"]

    errors: list[str] = []
    try:
        data = json.loads(ie_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"Invalid JSON in {ie_path}: {exc}"]

    if not isinstance(data, dict):
        return [f"{ie_path} must be a JSON object keyed by resume_id"]

    folders_seen: set[str] = set()
    layouts_seen: set[str] = set()

    for rid, record in data.items():
        if rid not in resumes:
            errors.append(f"[ie_gold] Unknown resume_id '{rid}'")
            continue
        rel = resumes[rid].relative_to(resumes_dir)
        folders_seen.add(rel.parent.parts[0] if rel.parent != Path(".") else ".")
        layouts_seen.add(detect_layout(resumes[rid].stem))

        schema_errors = sorted(validator.iter_errors(record), key=lambda e: list(e.path))
        for err in schema_errors:
            loc = ".".join(str(p) for p in err.path) or "<root>"
            errors.append(f"[ie_gold] {rid} @ {loc}: {err.message}")

    if len(data) < 10:
        errors.append(f"[ie_gold] Expected >= 10 labeled resumes, found {len(data)}")
    for folder in EXPECTED_FOLDERS:
        if folder not in folders_seen:
            errors.append(f"[ie_gold] Missing coverage for input folder '{folder}/'")
    for layout in ("1col", "2col"):
        if layout not in layouts_seen:
            errors.append(f"[ie_gold] Missing coverage for layout '{layout}'")

    if not errors:
        print(
            f"[ie_gold] OK ({len(data)} resumes; folders={sorted(folders_seen)}; "
            f"layouts={sorted(layouts_seen)})"
        )
    return errors


def validate_qa_gold(
    qa_path: Path,
    resumes: dict[str, Path],
    allow_missing: bool,
) -> list[str]:
    if not qa_path.exists():
        if allow_missing:
            print(f"[qa_gold] SKIP (not created yet): {qa_path}")
            return []
        return [f"Missing QA gold file: {qa_path}"]

    errors: list[str] = []
    seen_ids: set[str] = set()
    type_counts: dict[str, int] = {}
    unanswerable_count = 0
    total = 0

    lines = qa_path.read_text(encoding="utf-8").splitlines()
    for line_no, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        total += 1
        try:
            item: Any = json.loads(stripped)
        except json.JSONDecodeError as exc:
            errors.append(f"[qa_gold] Line {line_no}: invalid JSON ({exc})")
            continue
        if not isinstance(item, dict):
            errors.append(f"[qa_gold] Line {line_no}: must be a JSON object")
            continue

        qid = item.get("id")
        if not isinstance(qid, str) or not qid.strip():
            errors.append(f"[qa_gold] Line {line_no}: missing/invalid 'id'")
        elif qid in seen_ids:
            errors.append(f"[qa_gold] Line {line_no}: duplicate id '{qid}'")
        else:
            seen_ids.add(qid)

        qtype = item.get("type")
        if qtype not in ALLOWED_QA_TYPES:
            errors.append(
                f"[qa_gold] {qid or f'line {line_no}'}: invalid 'type'={qtype!r} "
                f"(allowed: {sorted(ALLOWED_QA_TYPES)})"
            )
        else:
            type_counts[qtype] = type_counts.get(qtype, 0) + 1

        if not isinstance(item.get("question"), str) or not item["question"].strip():
            errors.append(f"[qa_gold] {qid or f'line {line_no}'}: missing/empty 'question'")

        if not isinstance(item.get("expected_answer"), str) or not item["expected_answer"].strip():
            errors.append(
                f"[qa_gold] {qid or f'line {line_no}'}: missing/empty 'expected_answer'"
            )

        answerable = item.get("answerable")
        if not isinstance(answerable, bool):
            errors.append(f"[qa_gold] {qid or f'line {line_no}'}: 'answerable' must be boolean")
            answerable = True
        if not answerable:
            unanswerable_count += 1

        sources = item.get("sources")
        if not isinstance(sources, list):
            errors.append(f"[qa_gold] {qid or f'line {line_no}'}: 'sources' must be a list")
            continue

        if answerable and len(sources) == 0:
            errors.append(
                f"[qa_gold] {qid or f'line {line_no}'}: answerable question must cite >= 1 source"
            )

        for idx, src in enumerate(sources):
            if not isinstance(src, dict):
                errors.append(
                    f"[qa_gold] {qid or f'line {line_no}'} source[{idx}]: must be an object"
                )
                continue
            s_rid = src.get("resume_id")
            if not isinstance(s_rid, str) or s_rid not in resumes:
                errors.append(
                    f"[qa_gold] {qid or f'line {line_no}'} source[{idx}]: "
                    f"unknown resume_id {s_rid!r}"
                )
            page = src.get("page")
            if isinstance(page, bool) or not isinstance(page, int) or page < 1:
                errors.append(
                    f"[qa_gold] {qid or f'line {line_no}'} source[{idx}]: "
                    f"'page' must be integer >= 1 (got {page!r})"
                )

    if total < 20:
        errors.append(f"[qa_gold] Expected >= 20 questions, found {total}")
    for qtype in sorted(REQUIRED_QA_TYPES):
        if type_counts.get(qtype, 0) == 0:
            errors.append(f"[qa_gold] Missing question type: '{qtype}'")
    if unanswerable_count < 3:
        errors.append(
            f"[qa_gold] Expected >= 3 unanswerable questions, found {unanswerable_count}"
        )

    if not errors:
        detail = ", ".join(f"{k}={v}" for k, v in sorted(type_counts.items()))
        print(f"[qa_gold] OK ({total} questions; unanswerable={unanswerable_count}; {detail})")
    return errors


def run_self_test(schema_path: Path) -> int:
    """Run built-in unit checks for resume.schema.json and resume_id collision handling."""
    validator = load_validator(schema_path)

    valid_full = {
        "name": "Alex Nguyen",
        "email": "alex@example.com",
        "phone": "+1-555-0100",
        "education": [
            {
                "degree": "B.Sc. Computer Science",
                "institution": "State University",
                "start_date": "2016",
                "end_date": "2020",
                "gpa": "3.7/4.0",
            }
        ],
        "experience": [
            {
                "title": "Senior Backend Engineer",
                "company": "Acme Corp",
                "start_date": "2021-01",
                "end_date": "Present",
                "location": "Remote",
                "highlights": ["Built distributed REST APIs in Go and PostgreSQL."],
            }
        ],
        "skills": ["Go", "Python", "PostgreSQL", "Docker"],
        "projects": [
            {
                "name": "Order Engine",
                "description": "Event-driven order service.",
                "technologies": ["Kafka", "Go"],
                "url": None,
            }
        ],
        "certifications": [
            {
                "name": "AWS Certified Developer",
                "issuer": "Amazon Web Services",
                "date": "2023",
            }
        ],
    }

    valid_sparse = {
        "name": "Jordan Lee",
        "email": "jordan@example.com",
        "phone": None,
        "education": [],
        "experience": [],
        "skills": [],
        "projects": [],
        "certifications": [],
    }

    missing_key = dict(valid_sparse)
    del missing_key["certifications"]

    skills_null = dict(valid_sparse)
    skills_null["skills"] = None

    skills_non_string = dict(valid_sparse)
    skills_non_string["skills"] = ["Python", 123]

    assert validator.is_valid(valid_full), f"Expected valid_full to pass: {list(validator.iter_errors(valid_full))}"
    assert validator.is_valid(valid_sparse), f"Expected valid_sparse to pass: {list(validator.iter_errors(valid_sparse))}"
    assert not validator.is_valid(missing_key), "Expected missing_key to fail"
    assert not validator.is_valid(skills_null), "Expected skills_null to fail"
    assert not validator.is_valid(skills_non_string), "Expected skills_non_string to fail"

    base = Path("data/resumes")
    rid_pdf = compute_resume_id(base / "pdf" / "CV1_2col.pdf", base)
    rid_img = compute_resume_id(base / "img" / "CV1_2col.png", base)
    rid_prefixed = compute_resume_id(base / "pdf" / "pdf_CV1_2col.pdf", base)
    rid_scan = compute_resume_id(base / "pdf_scanned" / "scan_CV1_1col.pdf", base)
    rid_flat = compute_resume_id(base / "CV1_2col.pdf", base)
    assert rid_pdf == "pdf_CV1_2col", rid_pdf
    assert rid_img == "img_CV1_2col", rid_img
    assert rid_pdf != rid_img, "Collision not prevented!"
    assert rid_prefixed == "pdf_CV1_2col", rid_prefixed
    assert rid_scan == "scan_CV1_1col", rid_scan
    assert rid_flat == "CV1_2col", rid_flat

    print("[self-test] OK (all 10 assertions passed)")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate Sprint 1 dataset, schema, and gold labels.")
    parser.add_argument("--resumes-dir", type=Path, default=Path("data/resumes"))
    parser.add_argument("--jd", type=Path, default=Path("data/job_description.md"))
    parser.add_argument("--schema", type=Path, default=Path("resume.schema.json"))
    parser.add_argument("--ie-gold", type=Path, default=Path("labels/ie_gold.json"))
    parser.add_argument("--qa-gold", type=Path, default=Path("labels/qa_gold.jsonl"))
    parser.add_argument(
        "--allow-missing-labels",
        action="store_true",
        help="Skip missing ie_gold.json / qa_gold.jsonl before manual labeling is done.",
    )
    parser.add_argument("--check-ie", action="store_true", help="Validate only ie_gold.json (+ schema & corpus).")
    parser.add_argument("--check-qa", action="store_true", help="Validate only qa_gold.jsonl (+ corpus).")
    parser.add_argument("--self-test", action="store_true", help="Run built-in unit checks and exit.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.self_test:
        return run_self_test(args.schema)

    errors: list[str] = []
    resumes = discover_resumes(args.resumes_dir)
    validator = load_validator(args.schema)
    print(f"[schema] OK: {args.schema}")

    errors.extend(summarize_corpus(resumes, args.resumes_dir))

    only_ie = args.check_ie and not args.check_qa
    only_qa = args.check_qa and not args.check_ie

    if not only_ie and not only_qa:
        errors.extend(validate_jd(args.jd))

    if not only_qa:
        errors.extend(
            validate_ie_gold(
                args.ie_gold, resumes, args.resumes_dir, validator, args.allow_missing_labels
            )
        )

    if not only_ie:
        errors.extend(validate_qa_gold(args.qa_gold, resumes, args.allow_missing_labels))

    if errors:
        print("\nValidation FAILED:")
        for err in errors:
            print(f"  - {err}")
        return 1

    print("\nValidation PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
