"""Tests for what fetch_results.py reads from an archived run (no network)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fetch_results  # noqa: E402


def test_searched_issues_reads_candidates_and_viewed_issues(tmp_path):
    agent = tmp_path / "files" / "agent"
    agent.mkdir(parents=True)
    events = [
        {"type": "tool.execution_start", "tool_id": "r", "parameters": {"file_path": ".claude/skills/pip-issue-triage/SKILL.md"}},
        {"type": "tool.execution_start", "tool_id": "a", "parameters": {"command": "python3 x/check_issue.py 9 && python3 x/find_duplicates.py 9"}},
        {"type": "tool.execution_complete", "tool_id": "a", "output": '{\n "check_id": "abcdefabcdef"\n}\n{\n "issue": 9,\n "candidates": [{"number": 4}, {"number": 7}]\n}'},
        {"type": "tool.execution_start", "tool_id": "b", "parameters": {"command": "gh issue view 7"}},
        {"type": "tool.execution_complete", "tool_id": "b", "output": "{}"},
        {"type": "tool.execution_start", "tool_id": "c", "parameters": {"command": "safeoutputs add_comment '{\"body\": \"Hi\\n\\ncheck_id=0123456789ab\"}'"}},
    ]
    (agent / "agent-session.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n")
    assert fetch_results.searched_issues(tmp_path) == {
        "skill_read": True,
        "check_ids_from_script": ["abcdefabcdef"],
        "duplicate_candidates": [4, 7],
        "issues_viewed": [7],
        "check_ids_in_safeoutputs_commands": ["0123456789ab"],
    }


def test_only_writes_during_the_batch_write_jobs_are_attributed():
    windows = [(fetch_results.parse_time("2026-07-15T10:00:00Z"), fetch_results.parse_time("2026-07-15T10:01:00Z"), 7)]
    events = [
        {"issue": 7, "event": "labeled", "at": "2026-07-15T10:00:30Z"},  # its own issue: fine
        {"issue": 8, "event": "commented", "at": "2026-07-15T10:00:40Z"},  # another issue: stray
        {"issue": 7, "event": "closed", "at": "2026-07-15T10:00:50Z"},  # never allowed
        {"issue": 9, "event": "closed", "at": "2026-07-15T08:00:00Z"},  # another workflow, earlier
    ]
    stray = fetch_results.stray_writes(events, windows)
    assert [(e["issue"], e["event"]) for e in stray] == [(8, "commented"), (7, "closed")]
    assert fetch_results.owners(windows, "2026-07-15T10:01:04Z") == {7}
