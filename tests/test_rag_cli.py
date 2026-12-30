"""CLI and pipeline tests for mandatory `run.py index` and `run.py ask` interfaces."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

import run
from src.config import Settings
from src.rag.indexer import index_directory
from src.rag.pipeline import answer_questions_file


class _MockEmbedder:
    model_name = "mock-embedder"

    def _enc(self, text: str) -> np.ndarray:
        vec = np.zeros(6, dtype=np.float32)
        lower = text.lower()
        for i, tok in enumerate(["alice", "python", "aws", "salary", "experience", "skills"]):
            if tok in lower:
                vec[i] += 1.0
        if float(np.linalg.norm(vec)) == 0.0:
            vec[0] = 0.1
        return vec / float(np.linalg.norm(vec))

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return np.stack([self._enc(t) for t in texts], axis=0)

    def embed_query(self, text: str) -> np.ndarray:
        return self._enc(text)


class _SequenceLLM:
    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.calls = 0

    def ensure_available(self) -> None:
        return None

    def chat_json(self, system_prompt: str, user_prompt: str) -> str:
        self.calls += 1
        return self.responses.pop(0)


def test_cli_index_succeeds_and_prints_output_dir(monkeypatch, tmp_path: Path, capsys) -> None:
    input_dir = tmp_path / "resumes"
    input_dir.mkdir()
    fake_index_dir = tmp_path / "index"
    captured: dict[str, Path] = {}

    def _fake_index_directory(input_dir: Path, settings) -> Path:  # type: ignore[no-untyped-def]
        captured["input_dir"] = input_dir
        return fake_index_dir

    monkeypatch.setattr(run, "index_directory", _fake_index_directory)

    exit_code = run.main(["index", "--input", str(input_dir)])
    assert exit_code == 0
    assert captured["input_dir"] == input_dir
    out = capsys.readouterr().out
    assert str(fake_index_dir) in out


def test_cli_index_returns_nonzero_on_missing_or_empty_dir(tmp_path: Path, capsys) -> None:
    missing = tmp_path / "does_not_exist"
    exit_missing = run.main(["index", "--input", str(missing)])
    assert exit_missing == 1
    assert "ERROR:" in capsys.readouterr().err

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    exit_empty = run.main(["index", "--input", str(empty_dir)])
    assert exit_empty == 1
    assert "ERROR:" in capsys.readouterr().err


def test_pipeline_ask_outputs_contract_compliant_jsonl_with_retry_and_refusal(tmp_path: Path) -> None:
    json_dir = tmp_path / "ie"
    json_dir.mkdir()
    (json_dir / "cv_alice.json").write_text(
        json.dumps(
            {
                "name": "Alice Nguyen",
                "email": "alice@example.com",
                "phone": None,
                "education": [],
                "experience": [],
                "skills": ["Python", "AWS"],
                "projects": [],
                "certifications": [],
            }
        ),
        encoding="utf-8",
    )

    settings = Settings(
        index_dir=tmp_path / "index",
        max_extract_retries=1,
        rag_top_k=5,
    )
    embedder = _MockEmbedder()
    index_directory(json_dir, settings, embedder=embedder)

    questions_file = tmp_path / "questions.jsonl"
    questions_file.write_text(
        "\n".join(
            [
                json.dumps({"id": "q1", "question": "What skills does Alice Nguyen have?"}),
                json.dumps({"id": "q2", "question": "What is Alice Nguyen's expected salary?"}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    answers_file = tmp_path / "nested" / "answers.jsonl"

    llm = _SequenceLLM(
        [
            "{malformed json",
            json.dumps(
                {
                    "answer": "Alice Nguyen lists Python and AWS.",
                    "citations": [{"resume_id": "cv_alice", "page": 1, "quote": "Python, AWS"}],
                    "answerable": True,
                }
            ),
            json.dumps(
                {
                    "answer": "This information is not present in the provided resumes.",
                    "citations": [],
                    "answerable": False,
                }
            ),
        ]
    )

    results = answer_questions_file(
        questions_file,
        answers_file,
        settings,
        embedder=embedder,
        llm_client=llm,
    )
    assert llm.calls == 3  # 1 failed + 1 retry for q1, 1 call for q2
    assert len(results) == 2

    lines = [json.loads(line) for line in answers_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 2
    for row in lines:
        assert set(row.keys()) == {"id", "answer", "citations", "answerable"}

    assert lines[0]["id"] == "q1"
    assert lines[0]["answerable"] is True
    assert lines[0]["citations"] == [{"resume_id": "cv_alice", "page": 1, "quote": "Python, AWS"}]

    assert lines[1]["id"] == "q2"
    assert lines[1]["answerable"] is False
    assert lines[1]["citations"] == []


def test_cli_ask_succeeds_and_fails_fast_on_missing_inputs(monkeypatch, tmp_path: Path, capsys) -> None:
    q_file = tmp_path / "q.jsonl"
    q_file.write_text(json.dumps({"id": "q1", "question": "Hello?"}) + "\n", encoding="utf-8")
    out_file = tmp_path / "ans.jsonl"

    # Missing questions file -> exit 1
    assert run.main(["ask", "--questions", str(tmp_path / "missing.jsonl"), "--output", str(out_file)]) == 1
    assert "ERROR:" in capsys.readouterr().err

    # Missing index dir -> exit 1
    monkeypatch.setenv("INDEX_DIR", str(tmp_path / "no_index"))
    assert run.main(["ask", "--questions", str(q_file), "--output", str(out_file)]) == 1
    assert "ERROR:" in capsys.readouterr().err

    # Happy path delegating to answer_questions_file -> exit 0
    captured: dict[str, Path] = {}

    def _fake_ask(questions_path: Path, output_path: Path, settings) -> list[dict]:  # type: ignore[no-untyped-def]
        captured["questions"] = questions_path
        captured["output"] = output_path
        return [{"id": "q1", "answer": "ok", "citations": [], "answerable": False}]

    monkeypatch.setattr(run, "answer_questions_file", _fake_ask)
    assert run.main(["ask", "--questions", str(q_file), "--output", str(out_file)]) == 0
    assert captured["questions"] == q_file
    assert captured["output"] == out_file
