"""Compute the need-analysis metrics from data written by collect.py.

Usage: python evals/harness/metrics.py --data evals/data --out evals/metrics

A "maintainer action" on an issue is the earliest of:
  * a comment by someone with OWNER/MEMBER/COLLABORATOR association, or by a
    person seen labelling or closing other people's issues in the same data
    (pip's triagers are not all PyPA members);
  * a label added or removed by someone other than the author, excluding
    the template labels applied at creation;
  * closing, or marking as duplicate, by someone other than the author.
Bots never count. Issues opened by maintainers are excluded.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import statistics
from collections import Counter
from pathlib import Path
from typing import Any

MAINTAINER_ASSOC = {"OWNER", "MEMBER", "COLLABORATOR"}
TRIAGE_LABEL = "S: needs triage"


def parse_ts(value: str) -> dt.datetime:
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def triagers(records: list[dict[str, Any]]) -> set[str]:
    people = set()
    for rec in records:
        for ev in rec["events"]:
            if ev["by_bot"] or ev["by_author"] or not ev["actor"]:
                continue
            if ev["type"] in {"labeled", "unlabeled", "closed", "marked_as_duplicate"}:
                people.add(ev["actor"])
    return people


def is_maintainer_issue(rec: dict[str, Any], team: set[str]) -> bool:
    return rec["author_association"] in MAINTAINER_ASSOC or rec.get("author") in team


def first_action(rec: dict[str, Any], team: set[str]) -> tuple[dt.datetime, str] | None:
    created = parse_ts(rec["created_at"])
    template = set(rec.get("creation_labels") or [])
    hits = []
    for ev in rec["events"]:
        if ev["by_bot"] or ev["by_author"] or not ev["at"]:
            continue
        at = parse_ts(ev["at"])
        kind = ev["type"]
        if kind == "commented" and (ev.get("association") in MAINTAINER_ASSOC or ev["actor"] in team):
            hits.append((at, "comment"))
        elif kind in ("labeled", "unlabeled"):
            if kind == "labeled" and ev.get("label") in template and (at - created).total_seconds() <= 120:
                continue
            hits.append((at, "label"))
        elif kind in ("closed", "marked_as_duplicate"):
            hits.append((at, "close"))
    return min(hits) if hits else None


def hours(delta: dt.timedelta) -> float:
    return delta.total_seconds() / 3600


def quantile(values: list[float], q: float) -> float | None:
    """Quantile where float('inf') stands for 'no action yet' (right-censored)."""
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))
    return ordered[idx]


def fmt_hours(value: float | None) -> str:
    if value is None:
        return "n/a"
    if value == float("inf"):
        return "no action yet"
    if value < 48:
        return f"{value:.1f} h"
    return f"{value / 24:.1f} d"


def compute(data: Path) -> dict[str, Any]:
    meta = json.loads((data / "collection.json").read_text())
    measured_at = parse_ts(meta["started_at"])
    records = load_jsonl(data / "window-issues.jsonl")
    backlog = json.loads((data / "backlog.json").read_text())
    team = triagers(records)

    external = [r for r in records if not r["author_is_bot"] and not is_maintainer_issue(r, team)]
    waits, kinds = [], Counter()
    for rec in external:
        hit = first_action(rec, team)
        if hit is None:
            waits.append(float("inf"))
        else:
            waits.append(hours(hit[0] - parse_ts(rec["created_at"])))
            kinds[hit[1]] += 1

    def share_within(limit_h: float) -> float:
        return round(100 * sum(w <= limit_h for w in waits) / len(waits), 1) if waits else 0.0

    labelled = [r for r in external if TRIAGE_LABEL in (r.get("creation_labels") or [])]
    removal = []
    for rec in labelled:
        removed = [
            parse_ts(ev["at"])
            for ev in rec["events"]
            if ev["type"] == "unlabeled" and ev.get("label") == TRIAGE_LABEL and ev["at"]
        ]
        removal.append(hours(min(removed) - parse_ts(rec["created_at"])) if removed else float("inf"))

    closed = [r for r in external if r["state"] == "closed"]
    reasons = Counter(r.get("state_reason") or "unknown" for r in closed)
    duplicates = [
        r
        for r in external
        if r.get("state_reason") == "duplicate"
        or r.get("marked_duplicate_of")
        or any(ev["type"] == "marked_as_duplicate" for ev in r["events"])
        or "resolution: duplicate" in r["labels_now"]
    ]
    resolution = Counter(lbl for r in external for lbl in r["labels_now"] if lbl.startswith("resolution:"))
    monthly = Counter(r["created_at"][:7] for r in records)

    ages = [hours(measured_at - parse_ts(i["created_at"])) / 24 for i in backlog]
    return {
        "measured_at": meta["started_at"],
        "metrics_window": meta["metrics_window"],
        "issues_opened": len(records),
        "issues_by_month": dict(sorted(monthly.items())),
        "opened_by_maintainers_or_bots": len(records) - len(external),
        "external_issues": len(external),
        "triagers_observed": len(team),
        "first_maintainer_action": {
            "median": quantile(waits, 0.5),
            "p75": quantile(waits, 0.75),
            "p90": quantile(waits, 0.9),
            "within_24h_pct": share_within(24),
            "within_7d_pct": share_within(24 * 7),
            "none_yet_pct": round(100 * sum(w == float("inf") for w in waits) / len(waits), 1) if waits else 0.0,
            "first_action_kind": dict(kinds),
        },
        "needs_triage_label": {
            "issues_with_template_label": len(labelled),
            "median_hours_to_removal": quantile(removal, 0.5),
            "still_labelled_pct": round(100 * sum(r == float("inf") for r in removal) / len(removal), 1)
            if removal
            else 0.0,
        },
        "closed_external": len(closed),
        "close_reasons": dict(reasons),
        "duplicates": len(duplicates),
        "duplicates_pct_of_external": round(100 * len(duplicates) / len(external), 1) if external else 0.0,
        "resolution_labels_now": dict(resolution.most_common()),
        "backlog_needs_triage_open": len(backlog),
        "backlog_age_days": {
            "median": round(statistics.median(ages), 1) if ages else None,
            "older_than_90d": sum(a > 90 for a in ages),
            "older_than_365d": sum(a > 365 for a in ages),
        },
    }


def report(m: dict[str, Any]) -> str:
    fma = m["first_maintainer_action"]
    nt = m["needs_triage_label"]
    lines = [
        "# pip issue-triage need analysis",
        "",
        f"Measured at {m['measured_at']} for issues opened {m['metrics_window'][0]} to {m['metrics_window'][1]}.",
        "Generated by `evals/harness/metrics.py` from `evals/data/` (see the module docstring for definitions).",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Issues opened | {m['issues_opened']} ({m['external_issues']} by non-maintainers) |",
        f"| Time to first maintainer action, median | {fmt_hours(fma['median'])} |",
        f"| Time to first maintainer action, p75 / p90 | {fmt_hours(fma['p75'])} / {fmt_hours(fma['p90'])} |",
        f"| First action within 24 h / 7 days | {fma['within_24h_pct']}% / {fma['within_7d_pct']}% |",
        f"| No maintainer action by measurement time | {fma['none_yet_pct']}% |",
        f"| Issues still carrying `S: needs triage` (of {nt['issues_with_template_label']} template issues) "
        f"| {nt['still_labelled_pct']}% |",
        f"| Median time until `S: needs triage` removed | {fmt_hours(nt['median_hours_to_removal'])} |",
        f"| Closed as duplicate (any signal) | {m['duplicates']} ({m['duplicates_pct_of_external']}%) |",
        f"| Close reasons (external issues) | {', '.join(f'{k}: {v}' for k, v in m['close_reasons'].items())} |",
        f"| Open issues labelled `S: needs triage` today | {m['backlog_needs_triage_open']} "
        f"(median age {m['backlog_age_days']['median']} d, {m['backlog_age_days']['older_than_365d']} older than a year) |",
        "",
        "Issues per month: " + ", ".join(f"{k}: {v}" for k, v in m["issues_by_month"].items()),
        "",
        "## Limitations",
        "",
        "- Author association is the value at measurement time, not when the issue was opened.",
        "- Replies outside the issue (linked PRs, Discord, discuss.python.org) are not counted.",
        "- Issues with no action yet are right-censored at the measurement time.",
        "- Deleted spam and transferred issues are invisible to the API.",
        "- Triagers are inferred from labelling/closing behaviour inside this window only.",
        "- The metric measures speed of first response, not its quality.",
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    metrics = compute(args.data)
    args.out.mkdir(parents=True, exist_ok=True)
    clean = json.loads(json.dumps(metrics, default=str).replace("Infinity", "null"))
    (args.out / "summary.json").write_text(json.dumps(clean, indent=2) + "\n", encoding="utf-8")
    (args.out / "report.md").write_text(report(metrics), encoding="utf-8")
    print(report(metrics))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
