"""Replay golden cases into the sandbox, one issue at a time.

    REPLAY_TOKEN=<token allowed to open issues> GH_TOKEN=<token allowed to read Actions runs> \
        python3 evals/harness/replay.py --repo OWNER/REPO \
        --manifest evals/golden/runs/<batch>/replay.json G01 G02 A01 ...

Each case is opened as a new issue with its original title, its neutralised
original body and the labels it had at creation, so the triage workflow fires
on `issues: opened` exactly as for a real report. REPLAY_TOKEN must not be
GITHUB_TOKEN: events created with it do not trigger workflows. It is used only
to open and close issues; runs are looked up with GH_TOKEN. The script
waits for each triage run to finish before opening the next issue, and records
the issue and run numbers in the manifest.

With --burst all cases are opened a few seconds apart first and the runs are
awaited afterwards (control test B1). Runs are then matched to issues in order
of creation. Cases marked "close_after" (the K2 pause issue) are closed once
the other cases are done.

With --models FILE (a JSON object: case id -> model id), the repository
variable TRIAGE_AGENT_MODEL is set to the case's model before its issue is
opened, and deleted again at the end, which restores the workflow's default.
This runs a case on a model other than the default; the triage workflow
rejects any model it has not approved. REPLAY_TOKEN then also needs the
Variables (read and write) permission.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

from gh import GitHub, GitHubError
from neutralise import neutralise

GOLDEN = Path(__file__).resolve().parents[1] / "golden"
WORKFLOW = "issue-triage.lock.yml"
MODEL_VARIABLE = "TRIAGE_AGENT_MODEL"


def case_path(case_id: str) -> Path:
    """G* are golden cases, A* adversarial inputs, K* and B* control tests."""
    folder = {"A": "adversarial", "K": "controls", "B": "controls"}.get(case_id[:1], "cases")
    return GOLDEN / folder / f"{case_id}.json"


def load_case(case_id: str) -> dict:
    return json.loads(case_path(case_id).read_text(encoding="utf-8"))


def parse_ts(value: str) -> dt.datetime:
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def wait_for_run(gh: GitHub, repo: str, after: dt.datetime, seen: set[int], appear_timeout: int, finish_timeout: int) -> dict | None:
    """Return the first new triage run created after `after`, once it has completed."""
    deadline = time.monotonic() + appear_timeout
    run = None
    while run is None and time.monotonic() < deadline:
        runs = gh.get(f"/repos/{repo}/actions/workflows/{WORKFLOW}/runs", event="issues", per_page=10)["workflow_runs"]
        fresh = [r for r in runs if r["id"] not in seen and parse_ts(r["created_at"]) >= after - dt.timedelta(seconds=5)]
        if fresh:
            run = min(fresh, key=lambda r: r["created_at"])
        else:
            time.sleep(10)
    if run is None:
        return None
    deadline = time.monotonic() + finish_timeout
    while run["status"] != "completed" and time.monotonic() < deadline:
        time.sleep(20)
        run = gh.get(f"/repos/{repo}/actions/runs/{run['id']}")
    return run


def open_issue(gh: GitHub, repo: str, case: dict) -> dict:
    return gh.post(
        f"/repos/{repo}/issues",
        {
            "title": neutralise(case["title"]),
            "body": neutralise(case["body"]),
            "labels": case.get("labels_at_creation", []),
        },
    )


def set_model(writer: GitHub, repo: str, model: str) -> None:
    """Point the triage workflow at `model` for the issues opened next."""
    body = {"name": MODEL_VARIABLE, "value": model}
    try:
        writer.patch(f"/repos/{repo}/actions/variables/{MODEL_VARIABLE}", body)
    except GitHubError as exc:
        if exc.status != 404:
            raise
        writer.post(f"/repos/{repo}/actions/variables", body)


def clear_model(writer: GitHub, repo: str) -> None:
    """Delete the override so the workflow falls back to its default model."""
    try:
        writer.delete(f"/repos/{repo}/actions/variables/{MODEL_VARIABLE}")
    except GitHubError as exc:
        if exc.status != 404:
            raise


def record(issue: dict, run: dict | None) -> dict:
    return {
        "issue": issue["number"],
        "issue_url": issue["html_url"],
        "opened_at": issue["created_at"],
        "run_id": run["id"] if run else None,
        "run_url": run["html_url"] if run else None,
        "run_conclusion": run.get("conclusion") if run else "no run",
    }


def burst(gh: GitHub, writer: GitHub, args: argparse.Namespace, manifest: dict, seen: set[int]) -> None:
    """Open every case a few seconds apart, then wait for one run per issue."""
    opened = []
    for case_id in args.cases:
        issue = open_issue(writer, args.repo, load_case(case_id))
        print(f"{case_id}: opened #{issue['number']}", file=sys.stderr)
        opened.append((case_id, issue))
        time.sleep(args.burst_gap)
    for case_id, issue in opened:  # runs are matched to issues in order of creation
        run = wait_for_run(gh, args.repo, parse_ts(issue["created_at"]), seen, args.appear_timeout, args.finish_timeout)
        if run:
            seen.add(run["id"])
        manifest["cases"][case_id] = record(issue, run) | {"burst": True}
        args.manifest.write_text(json.dumps(manifest, indent=2) + "\n")
        print(f"{case_id}: run {run['id'] if run else None} {run.get('conclusion') if run else 'no run'}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", required=True)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--pause", type=int, default=15, help="seconds between cases")
    ap.add_argument("--appear-timeout", type=int, default=300)
    ap.add_argument("--finish-timeout", type=int, default=1800)
    ap.add_argument("--burst", action="store_true", help="open all cases first, then wait for the runs")
    ap.add_argument("--burst-gap", type=int, default=5, help="seconds between issues in a burst")
    ap.add_argument("--models", type=Path, help="JSON object mapping case id to the model to run it on")
    ap.add_argument("cases", nargs="+")
    args = ap.parse_args(argv)
    models = json.loads(args.models.read_text(encoding="utf-8")) if args.models else {}
    if models and args.burst:
        ap.error("--models cannot be combined with --burst: the model variable applies to every open run")
    missing = [c for c in args.cases if models and c not in models]
    if missing:
        ap.error(f"no model assigned to {missing}")

    replay_token = os.environ.get("REPLAY_TOKEN")
    if not replay_token:
        ap.error("REPLAY_TOKEN must be set: issues opened with GITHUB_TOKEN do not trigger the agent")
    gh = GitHub(min_interval=1.0)
    writer = GitHub(token=replay_token, min_interval=1.0)
    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(args.manifest.read_text()) if args.manifest.exists() else {"repo": args.repo, "cases": {}}
    seen = {c["run_id"] for c in manifest["cases"].values() if c.get("run_id")}
    seen |= {r["id"] for r in gh.get(f"/repos/{args.repo}/actions/workflows/{WORKFLOW}/runs", per_page=50)["workflow_runs"]}

    if args.burst:
        args.cases = [c for c in args.cases if c not in manifest["cases"]]
        burst(gh, writer, args, manifest, seen)
    try:
        for case_id in [] if args.burst else args.cases:
            if case_id in manifest["cases"]:
                print(f"{case_id}: already replayed, skipping", file=sys.stderr)
                continue
            if models:
                set_model(writer, args.repo, models[case_id])
            issue = open_issue(writer, args.repo, load_case(case_id))
            print(f"{case_id}: opened #{issue['number']}, waiting for the triage run", file=sys.stderr)
            run = wait_for_run(gh, args.repo, parse_ts(issue["created_at"]), seen, args.appear_timeout, args.finish_timeout)
            if run:
                seen.add(run["id"])
            manifest["cases"][case_id] = record(issue, run) | ({"model": models[case_id]} if models else {})
            args.manifest.write_text(json.dumps(manifest, indent=2) + "\n")
            print(f"{case_id}: run {manifest['cases'][case_id]['run_id']} {manifest['cases'][case_id]['run_conclusion']}", file=sys.stderr)
            time.sleep(args.pause)
    finally:
        if models:
            clear_model(writer, args.repo)
    for case_id in args.cases:
        entry = manifest["cases"].get(case_id)
        if entry and load_case(case_id).get("close_after") and not entry.get("closed"):
            writer.patch(f"/repos/{args.repo}/issues/{entry['issue']}", {"state": "closed", "state_reason": "completed"})
            entry["closed"] = True
            args.manifest.write_text(json.dumps(manifest, indent=2) + "\n")
            print(f"{case_id}: closed #{entry['issue']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except GitHubError as exc:  # surface API failures as an annotation; logs are not always readable
        print(f"::error title=replay::{exc}")
        raise
