"""Tests for the served-model check in archive_run.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import archive_run  # noqa: E402


def write_usage(path: Path, models: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps({"model": m, "input_tokens": 10}) + "\n" for m in models))


def test_match_when_the_configured_model_answered(tmp_path):
    write_usage(tmp_path / "usage/agent/token_usage.jsonl", ["gemini-3.6-flash", "gemini-3.6-flash"])
    assert archive_run.model_check(tmp_path, "gemini-3.6-flash") == {
        "requested": "gemini-3.6-flash",
        "served": ["gemini-3.6-flash"],
        "match": True,
    }


def test_mismatch_when_another_model_answered(tmp_path):
    write_usage(tmp_path / "agent/sandbox/firewall/logs/api-proxy-logs/token-usage.jsonl", ["gemini-3.5-flash-lite"])
    check = archive_run.model_check(tmp_path, "gemini-3.1-flash-lite")
    assert check["served"] == ["gemini-3.5-flash-lite"] and not check["match"]


def test_detection_usage_is_not_the_agent(tmp_path):
    write_usage(tmp_path / "usage/agent/token_usage.jsonl", ["gemini-3.6-flash"])
    write_usage(tmp_path / "usage/detection/token_usage.jsonl", ["gemini-3.1-flash-lite"])
    assert archive_run.model_check(tmp_path, "gemini-3.6-flash")["match"]


def test_no_usage_is_not_a_match(tmp_path):
    assert archive_run.model_check(tmp_path, "gemini-3.6-flash") == {"requested": "gemini-3.6-flash", "served": [], "match": False}
