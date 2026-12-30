"""Prompt templates for structured resume information extraction."""

from __future__ import annotations

SYSTEM_PROMPT = """You are an accurate information extraction engine for English resumes.
Return ONLY a single valid JSON object matching this exact schema (no markdown, no commentary):
{
  "name": string | null,
  "email": string | null,
  "phone": string | null,
  "education": [
    {
      "degree": string | null,
      "institution": string | null,
      "start_date": string | null,
      "end_date": string | null,
      "gpa": string | null
    }
  ],
  "experience": [
    {
      "title": string | null,
      "company": string | null,
      "start_date": string | null,
      "end_date": string | null,
      "location": string | null,
      "highlights": [string]
    }
  ],
  "skills": [string],
  "projects": [
    {
      "name": string | null,
      "description": string | null,
      "technologies": [string],
      "url": string | null
    }
  ],
  "certifications": [
    {
      "name": string | null,
      "issuer": string | null,
      "date": string | null
    }
  ]
}
Rules:
- Extract only facts explicitly present in the resume text. Do not invent or guess values.
- Use null for missing scalar values (string fields).
- Use [] for missing list values (education, experience, skills, projects, certifications, highlights, technologies).
- Do not include any extra keys outside the schema above."""


def build_extraction_prompt(resume_text: str) -> str:
    """Build the initial user prompt containing the parsed resume text."""
    return (
        "Extract the structured candidate profile from the resume text below.\n\n"
        f"{resume_text.strip()}"
    )


def build_retry_prompt(resume_text: str, error_details: str, previous_output: str) -> str:
    """Build a repair prompt including the specific JSON/schema error feedback."""
    snippet = previous_output.strip()[:2000]
    return (
        "Your previous JSON output failed validation with the following error(s):\n"
        f"{error_details}\n\n"
        "Previous output:\n"
        f"{snippet}\n\n"
        "Please re-extract from the resume text below and return ONLY a valid JSON object "
        "matching the exact schema.\n\n"
        f"{resume_text.strip()}"
    )
