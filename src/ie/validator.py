"""Deterministic normalization and JSON Schema validation against resume.schema.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

DEFAULT_SCHEMA_PATH = Path("resume.schema.json")


def empty_resume() -> dict[str, Any]:
    """Return a minimal schema-valid resume object representing missing/blank input."""
    return {
        "name": None,
        "email": None,
        "phone": None,
        "education": [],
        "experience": [],
        "skills": [],
        "projects": [],
        "certifications": [],
    }


def load_schema_validator(schema_path: Path = DEFAULT_SCHEMA_PATH) -> Draft202012Validator:
    """Load resume.schema.json and return a Draft 2020-12 validator instance."""
    if not schema_path.exists():
        raise FileNotFoundError(f"Schema file not found: {schema_path}")
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _norm_nullable_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned if cleaned else None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return None


def _norm_str_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        cleaned = value.strip()
        return [cleaned] if cleaned else []
    if not isinstance(value, list):
        return []
    result: list[str] = []
    for item in value:
        if isinstance(item, str):
            cleaned = item.strip()
            if cleaned:
                result.append(cleaned)
        elif isinstance(item, (int, float)) and not isinstance(item, bool):
            result.append(str(item))
    return result


def _norm_education_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    out: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "degree": _norm_nullable_str(item.get("degree")),
                "institution": _norm_nullable_str(item.get("institution")),
                "start_date": _norm_nullable_str(item.get("start_date")),
                "end_date": _norm_nullable_str(item.get("end_date")),
                "gpa": _norm_nullable_str(item.get("gpa")),
            }
        )
    return out


def _norm_experience_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    out: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "title": _norm_nullable_str(item.get("title")),
                "company": _norm_nullable_str(item.get("company")),
                "start_date": _norm_nullable_str(item.get("start_date")),
                "end_date": _norm_nullable_str(item.get("end_date")),
                "location": _norm_nullable_str(item.get("location")),
                "highlights": _norm_str_list(item.get("highlights")),
            }
        )
    return out


def _norm_projects_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    out: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "name": _norm_nullable_str(item.get("name")),
                "description": _norm_nullable_str(item.get("description")),
                "technologies": _norm_str_list(item.get("technologies")),
                "url": _norm_nullable_str(item.get("url")),
            }
        )
    return out


def _norm_certifications_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    out: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "name": _norm_nullable_str(item.get("name")),
                "issuer": _norm_nullable_str(item.get("issuer")),
                "date": _norm_nullable_str(item.get("date")),
            }
        )
    return out


def normalize_resume(raw: Any) -> dict[str, Any]:
    """Deterministically normalize LLM output to match resume.schema.json shape.

    Strips unexpected extra keys (additionalProperties: false), converts empty strings
    on nullable scalars to None, ensures list fields are lists, and fills missing
    required keys with None / [].
    """
    if not isinstance(raw, dict):
        return empty_resume()
    return {
        "name": _norm_nullable_str(raw.get("name")),
        "email": _norm_nullable_str(raw.get("email")),
        "phone": _norm_nullable_str(raw.get("phone")),
        "education": _norm_education_list(raw.get("education")),
        "experience": _norm_experience_list(raw.get("experience")),
        "skills": _norm_str_list(raw.get("skills")),
        "projects": _norm_projects_list(raw.get("projects")),
        "certifications": _norm_certifications_list(raw.get("certifications")),
    }


def validate_resume(
    data: dict[str, Any],
    validator: Draft202012Validator,
) -> list[str]:
    """Return a list of human-readable schema validation errors (empty if valid)."""
    errors: list[str] = []
    for err in sorted(validator.iter_errors(data), key=lambda e: list(e.path)):
        loc = ".".join(str(p) for p in err.path) or "<root>"
        errors.append(f"{loc}: {err.message}")
    return errors
