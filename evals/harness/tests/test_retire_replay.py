"""Tests for retiring replayed issues (no network)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import retire_replay  # noqa: E402


class FakeGitHub:
    def __init__(self):
        self.patches = []

    def patch(self, path, body):
        self.patches.append((path, body))


def test_every_replayed_issue_is_closed_and_replaced_with_a_pointer():
    gh = FakeGitHub()
    manifest = {"cases": {"G01": {"issue": 7}, "K1": {"issue": None}, "A01": {"issue": 9}}}
    assert retire_replay.retire(gh, "o/r", manifest) == [7, 9]
    assert [path for path, _ in gh.patches] == ["/repos/o/r/issues/7", "/repos/o/r/issues/9"]
    body = gh.patches[0][1]
    assert body["state"] == "closed" and body["title"] == "[superseded] replay of G01"
    assert "G01" in body["body"]
