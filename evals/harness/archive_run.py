"""Archive one agent run: its artifacts, job logs and a compact summary record.

Used by .github/workflows/archive-runs.yml, which runs after every agent run
and pushes the result to the eval-runs branch. That branch is the long-term
audit trail (Actions keeps logs for 90 days at most) and is how the evaluation
reads run outputs.

    python3 evals/harness/archive_run.py fetch-logs --repo OWNER/REPO --run-id N --out raw/logs
    python3 evals/harness/archive_run.py build --raw raw --out archive/N --event "$GITHUB_EVENT_PATH"
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from gh import GitHub, GitHubError

TEXT_SUFFIXES = {".json", ".jsonl", ".md", ".txt", ".log", ".yml", ".yaml"}
MAX_FILE = 1_500_000
MAX_LOG = 3_000_000
LOG_PATTERNS = re.compile(
    r"skill|SKILL\.md|check_issue|find_duplicates|validate_labels|safeoutputs|add_labels|add_comment|noop|"
    r"report_incomplete|model|firewall|blocked|denied|error|warning|threat|token usage|AI credits|AIC",
    re.I,
)


def fetch_logs(repo: str, run_id: int, out: Path) -> None:
    gh = GitHub()
    out.mkdir(parents=True, exist_ok=True)
    jobs = gh.get(f"/repos/{repo}/actions/runs/{run_id}/jobs", per_page=100)["jobs"]
    summary = []
    for job in jobs:
        name = re.sub(r"[^A-Za-z0-9_.-]+", "_", job["name"])
        summary.append(
            {k: job.get(k) for k in ("id", "name", "status", "conclusion", "started_at", "completed_at")}
            | {"steps": [{k: s.get(k) for k in ("name", "conclusion")} for s in job.get("steps", [])]}
        )
        try:
            text = gh.get_text(f"/repos/{repo}/actions/jobs/{job['id']}/logs")
        except GitHubError:
            continue
        (out / f"{name}.log").write_text(text[-MAX_LOG:], encoding="utf-8")
    (out / "jobs.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


def find_files(root: Path, name: str) -> list[Path]:
    return sorted(p for p in root.rglob(name) if p.is_file())


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def model_check(raw: Path, requested: str | None) -> dict[str, Any]:
    """Compare the configured model with the models that answered the agent.

    The served model comes from the AWF API proxy's token log (the provider's
    modelVersion). Gemini can answer an id with another model, and Gemini CLI
    itself promotes some ids, so a mismatch is drift worth a look.
    """
    served: set[str] = set()
    for path in sorted(raw.rglob("token*usage.jsonl")):
        if "detection" in path.parts:
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                model = json.loads(line).get("model")
            except (ValueError, AttributeError):
                continue
            if model:
                served.add(model)
    return {"requested": requested, "served": sorted(served), "match": bool(served) and served == {requested}}


def build(raw: Path, out: Path, event_path: Path | None) -> dict[str, Any]:
    out.mkdir(parents=True, exist_ok=True)
    copied = []
    for path in sorted(raw.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        rel = path.relative_to(raw)
        dest = out / "files" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if path.stat().st_size <= MAX_FILE:
            shutil.copyfile(path, dest)
        else:
            data = path.read_bytes()
            dest.write_bytes(data[:MAX_FILE // 2] + b"\n...[truncated]...\n" + data[-MAX_FILE // 2 :])
        copied.append(str(rel))

    record: dict[str, Any] = {"files": copied}
    if event_path and event_path.exists():
        run = (load_json(event_path) or {}).get("workflow_run") or {}
        record["run"] = {
            k: run.get(k)
            for k in ("id", "name", "event", "status", "conclusion", "created_at", "updated_at", "html_url", "head_sha")
        }
    for name in ("aw_info.json", "agent_output.json"):
        found = find_files(raw, name)
        if found:
            record[name.removesuffix(".json")] = load_json(found[0])
    record["model_check"] = model_check(raw, (record.get("aw_info") or {}).get("model"))
    check = record["model_check"]
    if check["served"] and not check["match"]:
        print(f"::warning title=Served model differs::configured {check['requested']}, served {', '.join(check['served'])}")
    log_lines = []
    for log in sorted((raw / "logs").glob("*.log")) if (raw / "logs").exists() else []:
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            if LOG_PATTERNS.search(line):
                log_lines.append(f"{log.stem}: {line[:400]}")
    (out / "highlights.log").write_text("\n".join(log_lines[-4000:]) + "\n", encoding="utf-8")
    jobs = raw / "logs" / "jobs.json"
    if jobs.exists():
        record["jobs"] = load_json(jobs)
    (out / "record.json").write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return record


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch-logs")
    f.add_argument("--repo", required=True)
    f.add_argument("--run-id", type=int, required=True)
    f.add_argument("--out", type=Path, required=True)
    b = sub.add_parser("build")
    b.add_argument("--raw", type=Path, required=True)
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--event", type=Path)
    args = ap.parse_args(argv)
    if args.cmd == "fetch-logs":
        fetch_logs(args.repo, args.run_id, args.out)
    else:
        build(args.raw, args.out, args.event)
    return 0


if __name__ == "__main__":
    sys.exit(main())
