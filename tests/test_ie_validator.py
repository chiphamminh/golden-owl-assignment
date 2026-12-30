"""Unit tests for IE normalization, schema validation, and extraction retry flow."""

from __future__ import annotations

import json

from src.ie.extractor import extract_from_text
from src.ie.validator import (
    empty_resume,
    load_schema_validator,
    normalize_resume,
    validate_resume,
)


class _SequenceLLM:
    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.calls = 0
        self.prompts: list[str] = []

    def ensure_available(self) -> None:
        return None

    def chat_json(self, system_prompt: str, user_prompt: str) -> str:
        self.calls += 1
        self.prompts.append(user_prompt)
        return self.responses.pop(0)


def test_normalize_strips_extra_keys_and_fixes_quirks() -> None:
    validator = load_schema_validator()
    raw = {
        "name": "  Alex Nguyen  ",
        "email": "alex@example.com",
        "phone": "",
        "extra_root_key": "should be removed",
        "education": [
            {
                "degree": "B.Sc. CS",
                "institution": "HCMUT",
                "gpa": "",
                "bonus": "strip me",
            }
        ],
        "experience": [
            {
                "title": "Backend Engineer",
                "company": "Acme",
                "highlights": "Built REST APIs",
                "extra": 123,
            }
        ],
        "skills": ["Python", "", 42, "Docker"],
        "projects": None,
        "certifications": None,
    }

    normalized = normalize_resume(raw)
    assert validate_resume(normalized, validator) == []
    assert normalized["name"] == "Alex Nguyen"
    assert normalized["phone"] is None
    assert "extra_root_key" not in normalized
    assert normalized["education"][0]["start_date"] is None
    assert normalized["education"][0]["gpa"] is None
    assert "bonus" not in normalized["education"][0]
    assert normalized["experience"][0]["highlights"] == ["Built REST APIs"]
    assert normalized["skills"] == ["Python", "42", "Docker"]
    assert normalized["projects"] == []
    assert normalized["certifications"] == []


def test_empty_resume_passes_schema() -> None:
    validator = load_schema_validator()
    assert validate_resume(empty_resume(), validator) == []


def test_extract_retries_on_malformed_json_then_succeeds() -> None:
    validator = load_schema_validator()
    good_json = json.dumps(
        {
            "name": "Jordan Lee",
            "email": "jordan@example.com",
            "phone": None,
            "education": [],
            "experience": [],
            "skills": ["Go", "PostgreSQL"],
            "projects": [],
            "certifications": [],
        }
    )
    llm = _SequenceLLM(["{not valid json", good_json])

    result = extract_from_text("Jordan Lee resume text", "pdf_jordan", llm, validator, max_retries=1)
    assert llm.calls == 2
    assert "failed validation" in llm.prompts[1]
    assert result["name"] == "Jordan Lee"
    assert result["skills"] == ["Go", "PostgreSQL"]
    assert validate_resume(result, validator) == []


def test_extract_blank_text_and_exhausted_retries_return_safe_empty() -> None:
    validator = load_schema_validator()

    llm_blank = _SequenceLLM([])
    res_blank = extract_from_text("   ", "blank_cv", llm_blank, validator, max_retries=1)
    assert llm_blank.calls == 0
    assert res_blank == empty_resume()
    assert validate_resume(res_blank, validator) == []

    llm_bad = _SequenceLLM(["not json at all", "still not json"])
    res_bad = extract_from_text("Some resume text", "bad_cv", llm_bad, validator, max_retries=1)
    assert llm_bad.calls == 2
    assert res_bad == empty_resume()
    assert validate_resume(res_bad, validator) == []


def test_extract_fills_missing_contact_fields_via_regex_fallback() -> None:
    validator = load_schema_validator()
    llm_json = json.dumps(
        {
            "name": "Robert Smith",
            "email": None,
            "phone": None,
            "education": [],
            "experience": [],
            "skills": [],
            "projects": [],
            "certifications": [],
        }
    )
    llm = _SequenceLLM([llm_json])
    raw_text = "Robert Smith\nEmail: info@qwikresume.com\nPhone: (123)-456-7899\n"
    result = extract_from_text(raw_text, "img_robert", llm, validator, max_retries=0)
    assert result["email"] == "info@qwikresume.com"
    assert result["phone"] == "(123)-456-7899"
    assert validate_resume(result, validator) == []
