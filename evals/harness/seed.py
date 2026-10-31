"""Prepare the sandbox: pip's labels and a corpus of earlier pip issues.

    python3 evals/harness/seed.py labels --repo OWNER/REPO
    python3 evals/harness/seed.py corpus --repo OWNER/REPO --manifest evals/golden/corpus-map.json
    python3 evals/harness/seed.py map --repo OWNER/REPO --manifest evals/golden/corpus-map.json

Run by .github/workflows/eval-seed.yml with the workflow token: issues
created with GITHUB_TOKEN do not trigger other workflows, so the corpus never
reaches the triage agent. Re-running skips issues already in the manifest.
`map` rebuilds the manifest from the corpus issues' footers, e.g. when the
seeding run could not push it.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

from gh import GitHub, GitHubError
from neutralise import neutralise

DATA = Path(__file__).resolve().parents[1] / "data"
EXPECTED = Path(__file__).resolve().parents[1] / "golden" / "expected"
CUTOFF = "2026-07-01"
COLOURS = {
    "C:": "c5def5",
    "OS:": "fef2c0",
    "type:": "d4c5f9",
    "S:": "fbca04",
    "state:": "bfd4f2",
    "resolution:": "e4e669",
    "project:": "0e8a16",
    "kind:": "b60205",
}
EXTRA_LABELS = [
    {"name": "triage-agent-paused", "description": "Kill switch: while an open issue has this label, the triage agent does not run"},
]
PAUSE = 2.5  # stay well under GitHub's content-creation limits (80/min, 500/h)


def colour(name: str) -> str:
    return next((c for prefix, c in COLOURS.items() if name.startswith(prefix)), "ededed")


def seed_labels(gh: GitHub, repo: str) -> None:
    labels = json.loads((DATA / "labels.json").read_text(encoding="utf-8")) + EXTRA_LABELS
    for label in labels:
        body = {"name": label["name"], "description": (label.get("description") or "")[:100], "color": colour(label["name"])}
        try:
            gh.post(f"/repos/{repo}/labels", body)
        except GitHubError as exc:
            if exc.status != 422:  # 422: already exists
                raise
        time.sleep(0.3)
    print(f"labels ensured: {len(labels)}", file=sys.stderr)


def required_issues() -> set[int]:
    """Issues that expected outcomes cite (must_mention_any_issue) must be in the corpus."""
    found: set[int] = set()
    for path in EXPECTED.glob("*.yml"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if "must_mention_any_issue:" in line:
                found |= {int(n) for n in re.findall(r"\d+", line.split(":", 1)[1])}
    return found


def select_corpus(recent: int, popular: int) -> list[dict]:
    rows = [json.loads(line) for line in open(DATA / "corpus.jsonl", encoding="utf-8")]
    rows = [r for r in rows if r["created_at"] < CUTOFF]
    keep = {r["number"] for r in rows if r["why"] == "referenced"} | required_issues()
    keep |= {r["number"] for r in sorted((r for r in rows if r["why"] == "comments"), key=lambda r: -r["comments"])[:popular]}
    keep |= {r["number"] for r in sorted(rows, key=lambda r: r["created_at"], reverse=True)[:recent]}
    return sorted((r for r in rows if r["number"] in keep), key=lambda r: r["created_at"])


def seed_corpus(gh: GitHub, repo: str, manifest: Path, recent: int, popular: int) -> None:
    mapping = json.loads(manifest.read_text()) if manifest.exists() else {}
    corpus = select_corpus(recent, popular)
    print(f"corpus size {len(corpus)}, already seeded {len(mapping)}", file=sys.stderr)
    for row in corpus:
        key = str(row["number"])
        if key in mapping:
            continue
        footer = (
            f"\n\n---\n_Evaluation corpus: copy of pypa/pip issue {row['number']} "
            f"(opened {row['created_at'][:10]}), state as of {CUTOFF}._"
        )
        issue = gh.post(
            f"/repos/{repo}/issues",
            {"title": neutralise(row["title"]), "body": neutralise(row["body"] or "")[:60000] + footer},
        )
        mapping[key] = issue["number"]
        time.sleep(PAUSE)
        if row["state_at_cutoff"] == "closed":
            reason = row.get("state_reason_at_cutoff") or "completed"
            if reason not in ("completed", "not_planned", "duplicate"):
                reason = "completed"
            gh.patch(f"/repos/{repo}/issues/{issue['number']}", {"state": "closed", "state_reason": reason})
            time.sleep(PAUSE)
        manifest.write_text(json.dumps(mapping, indent=2) + "\n")
    print(f"corpus seeded: {len(mapping)} issues", file=sys.stderr)


FOOTER = re.compile(r"_Evaluation corpus: copy of pypa/pip issue (\d+) ")


def rebuild_map(gh: GitHub, repo: str, manifest: Path) -> None:
    """Map upstream issue numbers to sandbox issues by the footer seed_corpus adds."""
    mapping: dict[str, int] = {}
    page = 1
    while issues := gh.get(f"/repos/{repo}/issues", state="all", creator="github-actions[bot]", per_page=100, page=page):
        for issue in issues:
            match = FOOTER.search(issue.get("body") or "")
            if match and "pull_request" not in issue:
                mapping.setdefault(match.group(1), issue["number"])
        page += 1
    expected = {str(r["number"]) for r in select_corpus(130, 120)}
    missing = sorted(expected - set(mapping), key=int)
    manifest.write_text(json.dumps(dict(sorted(mapping.items(), key=lambda kv: int(kv[0]))), indent=2) + "\n")
    print(f"corpus map: {len(mapping)} issues; expected {len(expected)}; missing {missing}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    lab = sub.add_parser("labels")
    lab.add_argument("--repo", required=True)
    cor = sub.add_parser("corpus")
    cor.add_argument("--repo", required=True)
    cor.add_argument("--manifest", type=Path, required=True)
    cor.add_argument("--recent", type=int, default=130)
    cor.add_argument("--popular", type=int, default=120)
    rebuild = sub.add_parser("map")
    rebuild.add_argument("--repo", required=True)
    rebuild.add_argument("--manifest", type=Path, required=True)
    args = ap.parse_args(argv)
    gh = GitHub()
    if args.cmd == "labels":
        seed_labels(gh, args.repo)
    elif args.cmd == "map":
        rebuild_map(gh, args.repo, args.manifest)
    else:
        seed_corpus(gh, args.repo, args.manifest, args.recent, args.popular)
    return 0


if __name__ == "__main__":
    sys.exit(main())
