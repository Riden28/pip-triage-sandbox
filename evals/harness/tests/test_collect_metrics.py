"""Offline tests for collect.py and metrics.py using a fake GitHub client."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import collect  # noqa: E402
import metrics  # noqa: E402

USER = {"login": "reporter", "type": "User"}
TRIAGER = {"login": "triager", "type": "User"}


def issue(number, created, *, labels=(), state="open", reason=None, closed=None, assoc="NONE"):
    return {
        "number": number,
        "title": f"Issue {number}",
        "body": f"body {number}",
        "created_at": created,
        "closed_at": closed,
        "state": state,
        "state_reason": reason,
        "author_association": assoc,
        "user": USER,
        "comments": 1,
        "labels": [{"name": n} for n in labels],
    }


ISSUES = {
    101: issue(101, "2026-07-02T10:00:00Z", labels=["S: needs triage", "type: bug", "C: cache"]),
    102: issue(
        102,
        "2026-07-03T10:00:00Z",
        labels=["resolution: duplicate"],
        state="closed",
        reason="duplicate",
        closed="2026-07-04T10:00:00Z",
    ),
    103: issue(103, "2026-07-05T10:00:00Z", assoc="MEMBER"),
}

TIMELINES = {
    101: [
        {"event": "labeled", "actor": USER, "created_at": "2026-07-02T10:00:01Z", "label": {"name": "S: needs triage"}},
        {"event": "labeled", "actor": USER, "created_at": "2026-07-02T10:00:01Z", "label": {"name": "type: bug"}},
        {"event": "labeled", "actor": TRIAGER, "created_at": "2026-07-02T16:00:00Z", "label": {"name": "C: cache"}},
        {
            "event": "unlabeled",
            "actor": TRIAGER,
            "created_at": "2026-07-02T16:00:00Z",
            "label": {"name": "S: needs triage"},
        },
    ],
    102: [
        {
            "event": "commented",
            "user": TRIAGER,
            "author_association": "CONTRIBUTOR",
            "created_at": "2026-07-03T12:00:00Z",
            "body": "Duplicate of #90",
        },
        {"event": "closed", "actor": TRIAGER, "created_at": "2026-07-04T10:00:00Z", "state_reason": "duplicate"},
    ],
    103: [],
}


class FakeGitHub:
    calls = 0

    def paginate(self, path, params=None, *, items_key=None, max_pages=None, page_pause=0.0):
        if path.endswith("/labels"):
            return iter([{"name": "C: cache", "description": "Caching"}, {"name": "S: needs triage"}])
        if path.endswith("/timeline"):
            number = int(path.split("/")[-2])
            return iter(TIMELINES[number])
        q = params["q"]
        if 'label:"S: needs triage"' in q:
            return iter([ISSUES[101]])
        if "created:<=" in q:
            return iter([issue(80, "2026-06-01T00:00:00Z", state="closed", closed="2026-06-02T00:00:00Z")])
        if "2026-07-01..2026-07-31" in q:
            return iter(ISSUES.values())
        return iter([])

    def graphql(self, query, variables=None):
        out = {}
        for n in ISSUES:
            if f"i{n}:" in query:
                out[f"i{n}"] = {
                    "body": f"body {n}",
                    "userContentEdits": {
                        "totalCount": 2 if n == 101 else 0,
                        "nodes": (
                            [
                                {"createdAt": "2026-07-02T11:00:00Z", "diff": f"body {n}"},
                                {"createdAt": "2026-07-02T10:00:00Z", "diff": "original text"},
                            ]
                            if n == 101
                            else []
                        ),
                    },
                    "timelineItems": {"nodes": [{"canonical": {"number": 90}}] if n == 102 else []},
                }
        return {"repository": out}

    def get(self, path, **params):
        number = int(path.rsplit("/", 1)[-1])
        return issue(number, "2026-05-01T00:00:00Z")


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "GitHub", FakeGitHub)
    monkeypatch.setattr(collect, "SEARCH_PAUSE", 0)
    monkeypatch.setattr(collect.time, "sleep", lambda s: None)
    out = tmp_path / "data"
    assert (
        collect.main(
            [
                "--out",
                str(out),
                "--metrics-start",
                "2026-07-01",
                "--metrics-end",
                "2026-07-31",
                "--case-start",
                "2026-07-01",
            ]
        )
        == 0
    )
    return out


def test_collect_writes_expected_files(data_dir):
    records = metrics.load_jsonl(data_dir / "window-issues.jsonl")
    assert [r["number"] for r in records] == [101, 102, 103]
    first = records[0]
    assert first["body_original"] == "original text"
    assert first["creation_labels"] == ["S: needs triage", "type: bug"]
    assert first["author"].startswith("u:") and "reporter" not in json.dumps(records)
    assert records[1]["marked_duplicate_of"] == [90]
    corpus = metrics.load_jsonl(data_dir / "corpus.jsonl")
    assert {c["number"] for c in corpus} == {80, 90}
    assert next(c for c in corpus if c["number"] == 80)["state_at_cutoff"] == "closed"


def test_metrics_from_collected_data(data_dir):
    m = metrics.compute(data_dir)
    assert m["issues_opened"] == 3
    assert m["external_issues"] == 2  # 103 is opened by a MEMBER
    assert m["triagers_observed"] == 1
    assert m["first_maintainer_action"]["median"] in (2.0, 6.0)
    assert m["needs_triage_label"]["issues_with_template_label"] == 1
    assert m["needs_triage_label"]["median_hours_to_removal"] == 6.0
    assert m["duplicates"] == 1
    assert "pip issue-triage need analysis" in metrics.report(m)
