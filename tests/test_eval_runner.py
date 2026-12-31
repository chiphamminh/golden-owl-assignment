"""Tests for eval runner determinism, snapshot output, and CLI error handling."""

from __future__ import annotations

import json
from pathlib import Path

import faiss
import numpy as np
import pytest

import run as cli
from src.config import Settings
from src.eval.runner import run_evaluation
from src.rag.chunker import SectionChunk
from src.rag.indexer import LoadedIndex


class _FakeEmbedder:
    def embed_documents(self, texts: list[str]) -> np.ndarray:
        vecs = np.zeros((len(texts), 2), dtype=np.float32)
        for i in range(len(texts)):
            vecs[i, 0] = 1.0
        return vecs

    def embed_query(self, text: str) -> np.ndarray:
        return np.array([1.0, 0.0], dtype=np.float32)


def _mock_index() -> LoadedIndex:
    chunks = [
        SectionChunk(
            "c1",
            "cv_1",
            1,
            "experience",
            "Nguyen Tuan Anh built a reactive payment gateway achieving 38 ms latency.",
        )
    ]
    index = faiss.IndexFlatIP(2)
    index.add(np.array([[1.0, 0.0]], dtype=np.float32))
    return LoadedIndex(
        index=index,
        chunks=chunks,
        profiles={
            "cv_1": {
                "resume_id": "cv_1",
                "name": "Nguyen Tuan Anh",
                "summary": "Java Spring Boot Engineer",
                "record": {"name": "Nguyen Tuan Anh", "skills": ["Java"]},
            }
        },
        pages={
            ("cv_1", 1): "Nguyen Tuan Anh built a reactive payment gateway achieving 38 ms latency."
        },
        embedding_model="fake-model",
    )


def _write_fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    labels_dir = tmp_path / "labels"
    extracted_dir = tmp_path / "extracted"
    labels_dir.mkdir()
    extracted_dir.mkdir()

    (labels_dir / "ie_gold.json").write_text(
        json.dumps({"cv_1": {"name": "Nguyen Tuan Anh", "email": "a@example.com"}}),
        encoding="utf-8",
    )
    (labels_dir / "qa_gold.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "id": "q1",
                        "answerable": True,
                        "question": "What latency did Nguyen Tuan Anh achieve?",
                        "expected_answer": "38 ms latency",
                        "sources": [{"resume_id": "cv_1", "page": 1}],
                    }
                ),
                json.dumps(
                    {
                        "id": "q2",
                        "answerable": False,
                        "question": "What is his salary?",
                        "expected_answer": "Not present.",
                        "sources": [],
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (extracted_dir / "cv_1.json").write_text(
        json.dumps({"name": "NGUYEN TUAN ANH", "email": "a@example.com"}),
        encoding="utf-8",
    )
    answers_path = tmp_path / "answers.jsonl"
    answers_path.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "id": "q1",
                        "answer": "38 ms latency",
                        "citations": [
                            {"resume_id": "cv_1", "page": 1, "quote": "achieving 38 ms latency"}
                        ],
                        "answerable": True,
                    }
                ),
                json.dumps(
                    {
                        "id": "q2",
                        "answer": "Not found.",
                        "citations": [],
                        "answerable": False,
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    return labels_dir, extracted_dir, answers_path


def test_run_evaluation_is_deterministic_and_writes_snapshot(tmp_path: Path) -> None:
    labels_dir, extracted_dir, answers_path = _write_fixture(tmp_path)
    out1 = tmp_path / "m1.json"
    out2 = tmp_path / "m2.json"
    snap = tmp_path / "baseline.json"
    settings = Settings()

    run_evaluation(
        labels_dir=labels_dir,
        output_path=out1,
        settings=settings,
        extracted_dir=extracted_dir,
        answers_path=answers_path,
        snapshot_path=snap,
        loaded_index=_mock_index(),
        embedder=_FakeEmbedder(),
    )
    run_evaluation(
        labels_dir=labels_dir,
        output_path=out2,
        settings=settings,
        extracted_dir=extracted_dir,
        answers_path=answers_path,
        loaded_index=_mock_index(),
        embedder=_FakeEmbedder(),
    )

    text1 = out1.read_text(encoding="utf-8")
    text2 = out2.read_text(encoding="utf-8")
    assert text1 == text2
    assert snap.read_text(encoding="utf-8") == text1

    data = json.loads(text1)
    assert set(data.keys()) == {"ie", "retrieval", "qa", "config", "coverage", "formulas"}
    assert data["ie"]["f1"] == pytest.approx(1.0)
    assert data["retrieval"]["mrr"] == pytest.approx(1.0)
    assert data["qa"]["correctness"] == pytest.approx(1.0)
    assert data["qa"]["citation_accuracy"] == pytest.approx(1.0)
    assert data["qa"]["refusal_rate"] == pytest.approx(1.0)
    assert data["coverage"]["ie_resumes"] == "1/1"


def test_cli_eval_missing_labels_returns_nonzero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing_dir = tmp_path / "does_not_exist"
    out_file = tmp_path / "metrics.json"
    exit_code = cli.main(["eval", "--labels", str(missing_dir), "--output", str(out_file)])
    assert exit_code != 0
    assert not out_file.exists()
    err = capsys.readouterr().err
    assert "Missing required" in err
