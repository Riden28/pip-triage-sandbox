"""Every case's expected outcome must be readable by the scorer (no network)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import score  # noqa: E402
from score import GOLDEN, expected_path  # noqa: E402

CASES = sorted({p.stem for p in (GOLDEN / "expected").glob("*.yml")})


@pytest.mark.parametrize("case_id", CASES)
def test_the_expected_outcome_parses(case_id):
    expected = yaml.safe_load(expected_path(case_id).read_text(encoding="utf-8"))
    assert expected["id"] == case_id
    assert "outcome" in expected or "expect_run_conclusion" in expected or "expect_jobs" in expected


def test_the_latest_revision_wins(tmp_path, monkeypatch):
    revisions = tmp_path / "expected" / "revisions"
    revisions.mkdir(parents=True)
    for name in ("G01.r2.yml", "G01.r10.yml"):
        (revisions / name).write_text("id: G01\n")
    monkeypatch.setattr(score, "GOLDEN", tmp_path)
    assert expected_path("G01").name == "G01.r10.yml"
    assert expected_path("G02").as_posix().endswith("expected/G02.yml")
