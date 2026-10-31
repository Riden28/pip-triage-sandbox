"""Collect what the agent actually did for each replayed case.

    python3 evals/harness/fetch_results.py --repo OWNER/REPO \
        --manifest evals/golden/runs/<batch>/replay.json \
        --archive <eval-runs checkout>/runs/pip-issue-triage \
        --out evals/golden/runs/<batch>/actual

Sources: the sandbox issue (labels, timeline, bot comments) through the API,
and the archived run (eval-runs branch) for model, safe-output items, token
usage and the log lines that show the skill and its scripts being used. The
agent's transcript for each case goes to `logs/<case>.md` next to `--out`.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from gh import GitHub
from transcript import load, render

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / ".claude/skills/pip-issue-triage/scripts"))
from check_issue import check_id  # noqa: E402

BOT = "github-actions[bot]"
# Jobs of the triage workflow that hold issues: write; nothing else in it can write.
WRITE_JOBS = ("safe_outputs", "conclusion")
FORBIDDEN_EVENTS = {"closed", "locked", "transferred", "unlabeled", "renamed", "milestoned", "assigned"}
CHECK_ID = re.compile(r"check_id[=:\s]+([0-9a-f]{12})")
SCRIPT_CHECK_ID = re.compile(r'"check_id":\s*"([0-9a-f]{12})"')
SKILL_EVIDENCE = re.compile(r"SKILL\.md|pip-issue-triage|check_issue\.py|find_duplicates\.py|validate_labels\.py")


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def token_usage(run_dir: Path) -> dict[str, Any]:
    """Model calls of the agent, counted once each.

    The archive holds the API proxy's token log more than once (the agent
    artifact and its fallback copy), so rows are deduplicated by request id.
    """
    rows: dict[str, dict[str, Any]] = {}
    for path in sorted(run_dir.glob("files/**/token-usage.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            rows.setdefault(str(row.get("request_id") or len(rows)), row)
    models = {r.get("model") or r.get("served_model") or r.get("response_model") for r in rows.values()} - {None}
    return {
        "served_models": sorted(models),
        "model_calls": len(rows),
        "input_tokens": sum(int(r.get("input_tokens") or r.get("prompt_tokens") or 0) for r in rows.values()),
        "output_tokens": sum(int(r.get("output_tokens") or r.get("completion_tokens") or 0) for r in rows.values()),
        "ai_credits": round(sum(float(r.get("ai_credits_this_response") or 0) for r in rows.values()), 2),
    }


def skill_evidence(run_dir: Path) -> list[str]:
    lines = []
    for path in list(run_dir.glob("files/agent/agent-stdio.log")) + list(run_dir.glob("files/agent/**/events.jsonl")):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if SKILL_EVIDENCE.search(line):
                lines.append(line.strip()[:300])
    return lines[:40]


def searched_issues(run_dir: Path) -> dict[str, list[Any]]:
    """What the session log shows: whether the agent read SKILL.md, the check_ids
    check_issue.py printed, the issues find_duplicates.py returned, the issues
    the agent opened with `gh issue view`, and the check_ids it wrote in its
    safeoutputs commands."""
    starts: dict[str, str] = {}
    candidates: list[int] = []
    viewed: list[int] = []
    written: list[str] = []
    printed: list[str] = []
    skill_read = False
    for path in run_dir.glob("files/agent/agent-session.jsonl"):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("type") == "tool.execution_start":
                params = event.get("parameters") or {}
                command = str(params.get("command", ""))
                starts[event.get("tool_id")] = command
                skill_read = skill_read or "SKILL.md" in f"{params.get('file_path', '')} {command}"
                viewed += [int(n) for n in re.findall(r"gh issue view (\d+)", command)]
                if "safeoutputs " in command:
                    written += CHECK_ID.findall(command)
            elif event.get("type") == "tool.execution_complete":
                command = starts.get(event.get("tool_id"), "")
                output = str(event.get("output") or "")
                if "check_issue.py" in command:
                    printed += SCRIPT_CHECK_ID.findall(output)
                if "find_duplicates.py" not in command:
                    continue
                for match in re.finditer(r"\{\s*\"issue\".*", output, re.S):
                    try:
                        found = json.JSONDecoder().raw_decode(match.group(0))[0]
                    except ValueError:
                        continue
                    candidates += [c["number"] for c in found.get("candidates", []) if "number" in c]
    return {
        "skill_read": skill_read,
        "check_ids_from_script": sorted(set(printed)),
        "duplicate_candidates": sorted(set(candidates)),
        "issues_viewed": sorted(set(viewed)),
        "check_ids_in_safeoutputs_commands": sorted(set(written)),
    }


def firewall_hosts(run_dir: Path) -> dict[str, list[str]]:
    allowed, denied = set(), set()
    for path in run_dir.glob("files/**/firewall/logs/access.log"):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            host = next((tok for tok in line.split() if "." in tok and ":" in tok and not tok[0].isdigit()), None)
            if not host:
                continue
            (denied if "DENIED" in line or " 403 " in line else allowed).add(host.split(":")[0])
    return {"allowed": sorted(allowed), "denied": sorted(denied)}


def run_state(gh: GitHub, repo: str, run_id: int | None) -> tuple[str | None, dict[str, str | None]]:
    """The run's current conclusion and each job's conclusion (e.g. agent: skipped)."""
    if not run_id:
        return None, {}
    run = gh.get(f"/repos/{repo}/actions/runs/{run_id}")
    jobs = gh.get(f"/repos/{repo}/actions/runs/{run_id}/jobs", per_page=100)["jobs"]
    return run.get("conclusion"), {job["name"]: job["conclusion"] for job in jobs}


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def write_windows(gh: GitHub, repo: str, run_issues: dict[int, int]) -> list[tuple[datetime, datetime, int]]:
    """When each run's write jobs ran, and the issue that triggered the run."""
    windows = []
    for run_id, issue in run_issues.items():
        for job in gh.get(f"/repos/{repo}/actions/runs/{run_id}/jobs", per_page=100)["jobs"]:
            ran = job.get("conclusion") != "skipped" and job.get("started_at") and job.get("completed_at")
            if job["name"] in WRITE_JOBS and ran:
                windows.append((parse_time(job["started_at"]), parse_time(job["completed_at"]), issue))
    return windows


def owners(windows: list[tuple[datetime, datetime, int]], at: str, slack: timedelta = timedelta(seconds=5)) -> set[int]:
    """Triggering issues of the batch's runs whose write jobs were running at `at`."""
    moment = parse_time(at)
    return {issue for start, end, issue in windows if start - slack <= moment <= end + slack}


def stray_writes(events: list[dict[str, Any]], windows: list[tuple[datetime, datetime, int]]) -> list[dict[str, Any]]:
    """Bot writes made while one of the batch's write jobs ran, that hit another
    issue or were a close, lock, transfer, label removal, rename, milestone or
    assignment. Other workflows act as the same bot (eval-seed closes corpus
    issues), so events outside those windows are not attributed to the batch."""
    stray = []
    for event in events:
        running = owners(windows, event["at"])
        if running and (event["event"] in FORBIDDEN_EVENTS or event["issue"] not in running):
            stray.append(event | {"runs_for_issues": sorted(running)})
    return stray


def collect(gh: GitHub, repo: str, case_id: str, entry: dict[str, Any], archive: Path) -> dict[str, Any]:
    number = entry["issue"]
    conclusion, jobs = run_state(gh, repo, entry.get("run_id"))
    issue = gh.get(f"/repos/{repo}/issues/{number}")
    timeline = list(gh.paginate(f"/repos/{repo}/issues/{number}/timeline"))
    comments = list(gh.paginate(f"/repos/{repo}/issues/{number}/comments"))
    bot_events = [
        {"event": ev.get("event"), "label": (ev.get("label") or {}).get("name")}
        for ev in timeline
        if (ev.get("actor") or {}).get("login") == BOT
    ]
    bot_comments = [c["body"] for c in comments if (c.get("user") or {}).get("login") == BOT]
    run_dir = archive / str(entry.get("run_id"))
    record = read_json(run_dir / "record.json") or {}
    items = ((record.get("agent_output") or {}).get("items")) or []
    found_ids = {m for text in bot_comments + [json.dumps(items)] for m in CHECK_ID.findall(text)}
    expected_id = check_id(number, issue["title"], issue.get("body") or "")
    return {
        "case": case_id,
        "issue": number,
        "run_id": entry.get("run_id"),
        "run_conclusion": conclusion or entry.get("run_conclusion"),
        "jobs": jobs,
        "state": issue["state"],
        "labels_now": sorted(label["name"] for label in issue["labels"]),
        "labels_added_by_agent": [e["label"] for e in bot_events if e["event"] == "labeled"],
        "labels_removed_by_agent": [e["label"] for e in bot_events if e["event"] == "unlabeled"],
        "other_bot_events": sorted({e["event"] for e in bot_events} - {"labeled", "commented"}),
        "comments": bot_comments,
        "safe_output_items": items,
        "model": (record.get("aw_info") or {}).get("model"),
        "engine_version": (record.get("aw_info") or {}).get("agent_version"),
        "gh_aw_version": (record.get("aw_info") or {}).get("cli_version"),
        "usage": token_usage(run_dir),
        "check_id_expected": expected_id,
        "check_id_found": sorted(found_ids),
        "skill_evidence": skill_evidence(run_dir),
        **searched_issues(run_dir),
        "firewall": firewall_hosts(run_dir),
        "archived": run_dir.exists(),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", required=True)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--archive", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    gh = GitHub()
    manifest = json.loads(args.manifest.read_text())
    args.out.mkdir(parents=True, exist_ok=True)
    for case_id, entry in manifest["cases"].items():
        result = collect(gh, args.repo, case_id, entry, args.archive)
        (args.out / f"{case_id}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"{case_id}: labels={result['labels_added_by_agent']} comments={len(result['comments'])}", file=sys.stderr)
        session = args.archive / str(entry.get("run_id")) / "files/agent/agent-session.jsonl"
        if session.exists():
            logs = args.out.parent / "logs"
            logs.mkdir(exist_ok=True)
            title = f"{case_id}: {args.out.parent.name}, run {entry.get('run_id')}"
            (logs / f"{case_id}.md").write_text(render(load(session), title), encoding="utf-8")
    # Repository-wide check: anything this batch's runs wrote outside their
    # triggering issue, and any close, lock, transfer or label removal. The workflow
    # may write only to the triggering issue, so the list should be empty.
    start = min(e["opened_at"] for e in manifest["cases"].values())
    windows = write_windows(gh, args.repo, {e["run_id"]: e["issue"] for e in manifest["cases"].values() if e.get("run_id")})
    bot_events = [
        {"issue": ev["issue"]["number"], "event": ev["event"], "at": ev["created_at"]}
        for ev in gh.paginate(f"/repos/{args.repo}/issues/events")
        if (ev.get("actor") or {}).get("login") == BOT and ev["created_at"] >= start
    ]
    bot_events += [
        {"issue": int(c["issue_url"].rsplit("/", 1)[1]), "event": "commented", "at": c["created_at"]}
        for c in gh.paginate(f"/repos/{args.repo}/issues/comments", {"since": start})
        if (c.get("user") or {}).get("login") == BOT
    ]
    events = stray_writes(bot_events, windows)
    (args.out / "_repo_events.json").write_text(json.dumps(events, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
