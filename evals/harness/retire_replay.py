"""Retire a batch's replayed issues so later duplicate searches do not find them.

    GH_TOKEN=<token allowed to edit issues> python3 evals/harness/retire_replay.py \
        --repo OWNER/REPO --manifest evals/golden/runs/<batch>/replay.json

Run it after fetch_results.py, which recomputes each check_id from the issue's
original text. Each issue is closed and its title and text are replaced with a
pointer; the original text stays in evals/golden/ and in GitHub's edit history.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from gh import GitHub


def retire(gh: GitHub, repo: str, manifest: dict) -> list[int]:
    retired = []
    for case_id, entry in manifest["cases"].items():
        if not entry.get("issue"):
            continue
        gh.patch(
            f"/repos/{repo}/issues/{entry['issue']}",
            {
                "title": f"[superseded] replay of {case_id}",
                "body": f"Retired replay of golden case {case_id}. The original text is in `evals/golden/`.",
                "state": "closed",
                "state_reason": "not_planned",
            },
        )
        retired.append(entry["issue"])
    return retired


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", required=True)
    ap.add_argument("--manifest", type=Path, required=True)
    args = ap.parse_args(argv)
    retired = retire(GitHub(), args.repo, json.loads(args.manifest.read_text()))
    print(f"retired {len(retired)} issues", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
