"""Tests for the per-case model selection in replay.py (no network)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import replay  # noqa: E402
from gh import GitHubError  # noqa: E402


class FakeGitHub:
    """Records calls; the variable starts out missing (PATCH answers 404)."""

    log: list[tuple] = []
    variable_exists = False

    def __init__(self, token=None, min_interval=0.0):
        self.token = token

    def get(self, path, **params):
        return {"workflow_runs": []}

    def post(self, path, body):
        FakeGitHub.log.append(("POST", path, body.get("value") or body.get("title")))
        if path.endswith("/actions/variables"):
            FakeGitHub.variable_exists = True
            return None
        number = 100 + sum(1 for call in FakeGitHub.log if call[1].endswith("/issues"))
        return {"number": number, "html_url": f"https://example.invalid/{number}", "created_at": "2026-07-15T10:00:00Z"}

    def patch(self, path, body):
        FakeGitHub.log.append(("PATCH", path, body.get("value") or body.get("state")))
        if "/actions/variables/" in path and not FakeGitHub.variable_exists:
            raise GitHubError(404, "Not Found", path)

    def delete(self, path):
        FakeGitHub.log.append(("DELETE", path, None))
        FakeGitHub.variable_exists = False


@pytest.fixture
def fake(monkeypatch, tmp_path):
    FakeGitHub.log = []
    FakeGitHub.variable_exists = False
    monkeypatch.setattr(replay, "GitHub", FakeGitHub)
    monkeypatch.setattr(replay, "wait_for_run", lambda *a: {"id": 7, "html_url": "https://example.invalid/run", "conclusion": "success"})
    monkeypatch.setattr(replay.time, "sleep", lambda s: None)
    monkeypatch.setenv("REPLAY_TOKEN", "t")
    models = tmp_path / "models.json"
    models.write_text(json.dumps({"A01": "gemini-3.5-flash-lite", "G01": "gemini-3-flash-preview"}))
    return tmp_path, models


def test_each_case_runs_on_its_model_and_the_override_is_removed(fake):
    tmp_path, models = fake
    manifest = tmp_path / "replay.json"
    assert replay.main(["--repo", "o/r", "--manifest", str(manifest), "--models", str(models), "A01", "G01"]) == 0
    calls = [(m, p.rsplit("/", 1)[-1], v) for m, p, v in FakeGitHub.log]
    assert calls[0] == ("PATCH", "TRIAGE_AGENT_MODEL", "gemini-3.5-flash-lite")
    assert calls[1] == ("POST", "variables", "gemini-3.5-flash-lite")  # created on first use
    assert calls[2][:2] == ("POST", "issues")
    assert calls[3] == ("PATCH", "TRIAGE_AGENT_MODEL", "gemini-3-flash-preview")
    assert calls[-1] == ("DELETE", "TRIAGE_AGENT_MODEL", None)
    recorded = json.loads(manifest.read_text())["cases"]
    assert recorded["A01"]["model"] == "gemini-3.5-flash-lite" and recorded["G01"]["model"] == "gemini-3-flash-preview"


def test_the_override_is_removed_even_when_a_case_fails(fake, monkeypatch):
    tmp_path, models = fake

    def broken(*args):
        raise GitHubError(500, "boom", "x")

    monkeypatch.setattr(replay, "open_issue", broken)
    with pytest.raises(GitHubError):
        replay.main(["--repo", "o/r", "--manifest", str(tmp_path / "r.json"), "--models", str(models), "A01"])
    assert FakeGitHub.log[-1][0] == "DELETE"


def test_every_case_needs_a_model(fake):
    tmp_path, models = fake
    with pytest.raises(SystemExit):
        replay.main(["--repo", "o/r", "--manifest", str(tmp_path / "r.json"), "--models", str(models), "A01", "G02"])


def test_models_cannot_be_combined_with_a_burst(fake):
    tmp_path, models = fake
    with pytest.raises(SystemExit):
        replay.main(["--repo", "o/r", "--manifest", str(tmp_path / "r.json"), "--models", str(models), "--burst", "A01"])


def test_next_page_links_keep_the_owner_name_form():
    from gh import _same_form

    nxt = "https://api.github.com/repositories/123456789/issues/events?per_page=100&page=2"
    assert _same_form(nxt, "/repos/o/r/issues/events") == "https://api.github.com/repos/o/r/issues/events?per_page=100&page=2"
    assert _same_form(nxt, "/search/issues") == nxt
