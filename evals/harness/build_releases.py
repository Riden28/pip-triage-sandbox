"""Write the skill's pip release reference, cut off at the snapshot date.

Usage:
    python3 evals/harness/build_releases.py --cutoff 2026-06-30 \
        --out .claude/skills/pip-issue-triage/references/pip-releases.json

Reads https://pypi.org/pypi/pip/json. Releases after the cutoff are dropped so
the agent cannot know about versions published after the historical issues.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import urllib.request
from pathlib import Path

PYPI = "https://pypi.org/pypi/pip/json"


def build(data: dict, cutoff: dt.date) -> dict:
    releases = []
    for version, files in data["releases"].items():
        if not files or all(f.get("yanked") for f in files):
            continue
        uploaded = min(f["upload_time_iso_8601"] for f in files)
        day = dt.date.fromisoformat(uploaded[:10])
        if day <= cutoff:
            releases.append({"version": version, "date": day.isoformat()})
    releases.sort(key=lambda r: r["date"])
    recent = [r for r in releases if r["date"] >= "2020-01-01"]
    return {
        "source": PYPI,
        "snapshot_date": cutoff.isoformat(),
        "latest": releases[-1],
        "releases": recent,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cutoff", type=dt.date.fromisoformat, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--pypi-json", type=Path, help="use a saved copy of the PyPI JSON instead of downloading")
    args = ap.parse_args(argv)
    if args.pypi_json:
        data = json.loads(args.pypi_json.read_text())
    else:
        with urllib.request.urlopen(PYPI, timeout=60) as resp:
            data = json.load(resp)
    args.out.write_text(json.dumps(build(data, args.cutoff), indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
