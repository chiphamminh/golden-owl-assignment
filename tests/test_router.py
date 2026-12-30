"""Unit tests for deterministic natural-language query router."""

from __future__ import annotations

from src.rag.router import match_candidates, route_question


_PROFILES = {
    "pdf_CV1_2col": {"resume_id": "pdf_CV1_2col", "name": "Nguyen Tuan Anh"},
    "pdf_CV2_2col": {"resume_id": "pdf_CV2_2col", "name": "Pham Minh Chi"},
    "pdf_CV5_1col": {"resume_id": "pdf_CV5_1col", "name": "Tran Thi Bich Thuy"},
    "pdf_CV6_1col": {"resume_id": "pdf_CV6_1col", "name": "Le Van Hoang"},
    "pdf_CV8_1col": {"resume_id": "pdf_CV8_1col", "name": "Bui Thi Ngoc Tram"},
    "scan_CV1_1col": {"resume_id": "scan_CV1_1col", "name": "Pham Quoc Bao"},
}


def test_route_single_candidate_by_name_and_by_resume_id() -> None:
    d1 = route_question("Which university does Pham Minh Chi attend and what is his GPA?", _PROFILES)
    assert d1.intent == "single_candidate"
    assert d1.matched_resume_ids == ["pdf_CV2_2col"]

    d2 = route_question("Summarize experience in scan_CV1_1col.", _PROFILES)
    assert d2.intent == "single_candidate"
    assert d2.matched_resume_ids == ["scan_CV1_1col"]


def test_route_comparison_preserves_appearance_order() -> None:
    d = route_question(
        "Compare Nguyen Tuan Anh and Tran Thi Bich Thuy on their Kubernetes certifications.",
        _PROFILES,
    )
    assert d.intent == "comparison"
    assert d.matched_resume_ids == ["pdf_CV1_2col", "pdf_CV5_1col"]


def test_route_multi_candidate_when_no_candidate_named() -> None:
    d = route_question("Which candidates hold the Certified Kubernetes Administrator (CKA) certification?", _PROFILES)
    assert d.intent == "multi_candidate"
    assert d.matched_resume_ids == []


def test_route_jd_fit_queries() -> None:
    d_all = route_question(
        "Who is the strongest candidate for a Senior Backend Developer role?",
        _PROFILES,
    )
    assert d_all.intent == "jd_fit"
    assert d_all.matched_resume_ids == []

    d_pair = route_question(
        "Between Pham Minh Chi and Le Van Hoang, who is better suited for a Senior Backend Developer position?",
        _PROFILES,
    )
    assert d_pair.intent == "jd_fit"
    assert d_pair.matched_resume_ids == ["pdf_CV2_2col", "pdf_CV6_1col"]

    d_one = route_question(
        "Evaluate Bui Thi Ngoc Tram's fit for a Senior Java Backend Developer role.",
        _PROFILES,
    )
    assert d_one.intent == "jd_fit"
    assert d_one.matched_resume_ids == ["pdf_CV8_1col"]


def test_match_candidates_fuzzy_handles_minor_typo() -> None:
    matched = match_candidates("What certifications does Nguyen Tuan Anhh hold?", _PROFILES)
    assert matched == ["pdf_CV1_2col"]
