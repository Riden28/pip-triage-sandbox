"""Collect pypa/pip issue data for the need analysis and the golden set.

Runs in GitHub Actions (``.github/workflows/collect-data.yml``) with the workflow
token, which can read public repositories. It only reads from pypa/pip.

Outputs, all under ``--out``:

  collection.json      when and how the data was collected
  labels.json          pip's label taxonomy
  window-issues.jsonl  one record per issue opened in the metrics window
  backlog.json         open issues still labelled "S: needs triage"
  corpus.jsonl         earlier issues, used as the duplicate-search corpus

Logins are replaced by salted hashes ("u:..."): the analysis needs to know
whether two events came from the same person, not who that person is.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

from gh import GitHub, GitHubError

OWNER, NAME = "pypa", "pip"
REPO = f"{OWNER}/{NAME}"
SEARCH_PAUSE = 2.5  # the search API allows 30 requests per minute
EXCERPT = 1500
_REF = re.compile(r"(?<![\w/])#(\d{2,6})\b")


def pseudonym(login: str | None, salt: str) -> str | None:
    if not login:
        return None
    return "u:" + hashlib.sha256((salt + login.lower()).encode()).hexdigest()[:12]


def is_bot(user: dict[str, Any] | None) -> bool:
    if not user:
        return False
    return user.get("type") == "Bot" or user.get("login", "").endswith("[bot]")


def search_issues(gh: GitHub, query: str, **params: Any) -> list[dict[str, Any]]:
    items = list(
        gh.paginate(
            "/search/issues",
            {"q": query, **params},
            items_key="items",
            page_pause=SEARCH_PAUSE,
        )
    )
    time.sleep(SEARCH_PAUSE)
    return [i for i in items if "pull_request" not in i]


def month_ranges(start: dt.date, end: dt.date) -> list[tuple[dt.date, dt.date]]:
    """Split [start, end] into calendar months so no search exceeds 1000 hits."""
    ranges = []
    cur = start
    while cur <= end:
        nxt = (cur.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
        ranges.append((cur, min(end, nxt - dt.timedelta(days=1))))
        cur = nxt
    return ranges


def timeline(gh: GitHub, number: int) -> list[dict[str, Any]]:
    try:
        return list(gh.paginate(f"/repos/{REPO}/issues/{number}/timeline"))
    except GitHubError as exc:
        if exc.status in (404, 410):
            return []
        raise


def summarise_events(
    raw: list[dict[str, Any]], author: str | None, salt: str, keep_text: bool
) -> list[dict[str, Any]]:
    events = []
    for ev in raw:
        kind = ev.get("event")
        if kind not in {
            "commented",
            "labeled",
            "unlabeled",
            "closed",
            "reopened",
            "marked_as_duplicate",
            "unmarked_as_duplicate",
            "cross-referenced",
        }:
            continue
        actor = ev.get("actor") or ev.get("user")
        rec: dict[str, Any] = {
            "type": kind,
            "at": ev.get("created_at"),
            "actor": pseudonym((actor or {}).get("login"), salt),
            "by_author": bool(author and actor and actor.get("login") == author),
            "by_bot": is_bot(actor),
        }
        if kind in ("labeled", "unlabeled"):
            rec["label"] = (ev.get("label") or {}).get("name")
        elif kind == "closed":
            rec["state_reason"] = ev.get("state_reason")
        elif kind == "commented":
            rec["association"] = ev.get("author_association")
            body = ev.get("body") or ""
            rec["refs"] = sorted({int(n) for n in _REF.findall(body)})
            if keep_text:
                rec["excerpt"] = body[:EXCERPT]
        elif kind == "cross-referenced":
            src = (ev.get("source") or {}).get("issue") or {}
            rec["source_number"] = src.get("number")
            rec["source_is_pr"] = "pull_request" in src
            rec["source_repo"] = (src.get("repository") or {}).get("full_name")
            rec["at"] = ev.get("created_at") or ev.get("updated_at")
        events.append(rec)
    return events


EDITS_QUERY = """
query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
%s
  }
}
"""
EDITS_FIELD = """
    i%d: issue(number: %d) {
      body
      userContentEdits(first: 100) { totalCount nodes { createdAt diff } }
      timelineItems(itemTypes: [MARKED_AS_DUPLICATE_EVENT], first: 10) {
        nodes { ... on MarkedAsDuplicateEvent { createdAt canonical { ... on Issue { number } } } }
      }
    }"""


def original_bodies(gh: GitHub, numbers: list[int]) -> dict[int, dict[str, Any]]:
    """Return the body as first submitted and any duplicate markings.

    GitHub keeps each revision of an edited body in userContentEdits; the
    oldest revision is the text the triager would have seen first.
    """
    out: dict[int, dict[str, Any]] = {}
    for start in range(0, len(numbers), 20):
        batch = numbers[start : start + 20]
        query = EDITS_QUERY % "".join(EDITS_FIELD % (n, n) for n in batch)
        data = gh.graphql(query, {"owner": OWNER, "name": NAME})["repository"]
        for n in batch:
            node = data.get(f"i{n}")
            if not node:
                continue
            edits = sorted(
                (e for e in node["userContentEdits"]["nodes"] if e.get("diff") is not None),
                key=lambda e: e["createdAt"],
            )
            dups = [
                x["canonical"]["number"]
                for x in node["timelineItems"]["nodes"]
                if x and x.get("canonical") and "number" in x["canonical"]
            ]
            out[n] = {
                "body_now": node["body"],
                "body_original": edits[0]["diff"] if edits else node["body"],
                "edit_count": node["userContentEdits"]["totalCount"],
                "newest_edit_matches_body": (edits[-1]["diff"] == node["body"]) if edits else None,
                "marked_duplicate_of": dups,
            }
    return out


def creation_labels(issue: dict[str, Any], events: list[dict[str, Any]]) -> list[str]:
    """Labels applied by the author within two minutes of creation (issue templates)."""
    created = parse_ts(issue["created_at"])
    labels = []
    for ev in events:
        if ev["type"] == "labeled" and ev["by_author"] and ev["at"]:
            if (parse_ts(ev["at"]) - created).total_seconds() <= 120:
                labels.append(ev["label"])
    return labels


def parse_ts(value: str) -> dt.datetime:
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def issue_record(issue: dict[str, Any]) -> dict[str, Any]:
    return {
        "number": issue["number"],
        "title": issue["title"],
        "created_at": issue["created_at"],
        "closed_at": issue.get("closed_at"),
        "state": issue["state"],
        "state_reason": issue.get("state_reason"),
        "author_association": issue.get("author_association"),
        "author_is_bot": is_bot(issue.get("user")),
        "comments": issue.get("comments", 0),
        "labels_now": sorted(label["name"] for label in issue.get("labels", [])),
    }


def collect_window(
    gh: GitHub, start: dt.date, end: dt.date, case_start: dt.date, salt: str
) -> list[dict[str, Any]]:
    issues: dict[int, dict[str, Any]] = {}
    for lo, hi in month_ranges(start, end):
        found = search_issues(gh, f"repo:{REPO} is:issue created:{lo}..{hi}", sort="created", order="asc")
        print(f"window {lo}..{hi}: {len(found)} issues", file=sys.stderr)
        for issue in found:
            issues[issue["number"]] = issue

    case_numbers = sorted(n for n, i in issues.items() if parse_ts(i["created_at"]).date() >= case_start)
    bodies = original_bodies(gh, case_numbers)

    records = []
    for n in sorted(issues):
        issue = issues[n]
        author = (issue.get("user") or {}).get("login")
        in_cases = n in bodies
        events = summarise_events(timeline(gh, n), author, salt, keep_text=in_cases)
        rec = issue_record(issue)
        rec["author"] = pseudonym(author, salt)
        rec["creation_labels"] = creation_labels(issue, events)
        rec["events"] = events
        if in_cases:
            rec.update(bodies[n])
        records.append(rec)
    return records


def collect_corpus(
    gh: GitHub, cutoff: dt.date, window: list[dict[str, Any]], recent: int, popular: int
) -> list[dict[str, Any]]:
    before = (cutoff - dt.timedelta(days=1)).isoformat()
    query = f"repo:{REPO} is:issue created:<={before}"
    picked: dict[int, dict[str, Any]] = {}
    for sort, limit in (("created", recent), ("comments", popular)):
        pages = max(1, (limit + 99) // 100)
        items = list(
            gh.paginate(
                "/search/issues",
                {"q": query, "sort": sort, "order": "desc"},
                items_key="items",
                max_pages=pages,
                page_pause=SEARCH_PAUSE,
            )
        )[:limit]
        time.sleep(SEARCH_PAUSE)
        for item in items:
            if "pull_request" not in item:
                picked.setdefault(item["number"], item | {"_why": sort})

    # Issues that the window's maintainers pointed to, e.g. "Duplicate of #1234".
    referenced: set[int] = set()
    for rec in window:
        referenced.update(rec.get("marked_duplicate_of", []))
        for ev in rec["events"]:
            if ev["type"] == "commented" and not ev["by_author"]:
                referenced.update(ev.get("refs", []))
    window_numbers = {r["number"] for r in window}
    for n in sorted(referenced - set(picked)):
        try:
            item = gh.get(f"/repos/{REPO}/issues/{n}")
        except GitHubError:
            continue
        if "pull_request" in item:
            continue
        item["_why"] = "referenced-window" if n in window_numbers else "referenced"
        picked[n] = item

    corpus = []
    for n in sorted(picked):
        item = picked[n]
        closed_at = item.get("closed_at")
        closed_before = bool(closed_at) and parse_ts(closed_at).date() < cutoff
        rec = issue_record(item)
        rec.update(
            {
                "body": item.get("body") or "",
                "why": item["_why"],
                "state_at_cutoff": "closed" if closed_before else "open",
                "state_reason_at_cutoff": item.get("state_reason") if closed_before else None,
            }
        )
        corpus.append(rec)
    return corpus


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--metrics-start", type=dt.date.fromisoformat, default=dt.date(2026, 4, 1))
    ap.add_argument("--metrics-end", type=dt.date.fromisoformat, default=dt.date(2026, 9, 30))
    ap.add_argument("--case-start", type=dt.date.fromisoformat, default=dt.date(2026, 7, 1))
    ap.add_argument("--corpus-recent", type=int, default=300)
    ap.add_argument("--corpus-popular", type=int, default=200)
    args = ap.parse_args(argv)

    salt = os.environ.get("PSEUDONYM_SALT") or os.urandom(16).hex()
    gh = GitHub()
    args.out.mkdir(parents=True, exist_ok=True)
    started = dt.datetime.now(dt.UTC)

    labels = sorted(
        ({"name": x["name"], "description": x.get("description") or ""} for x in gh.paginate(f"/repos/{REPO}/labels")),
        key=lambda x: x["name"].lower(),
    )
    write_json(args.out / "labels.json", labels)

    window = collect_window(gh, args.metrics_start, args.metrics_end, args.case_start, salt)
    with open(args.out / "window-issues.jsonl", "w", encoding="utf-8") as fh:
        for rec in window:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    backlog = search_issues(gh, f'repo:{REPO} is:issue is:open label:"S: needs triage"')
    write_json(
        args.out / "backlog.json",
        sorted(({"number": i["number"], "created_at": i["created_at"]} for i in backlog), key=lambda x: x["number"]),
    )

    corpus = collect_corpus(gh, args.case_start, window, args.corpus_recent, args.corpus_popular)
    with open(args.out / "corpus.jsonl", "w", encoding="utf-8") as fh:
        for rec in corpus:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    write_json(
        args.out / "collection.json",
        {
            "repository": REPO,
            "started_at": started.isoformat(timespec="seconds"),
            "finished_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
            "metrics_window": [args.metrics_start.isoformat(), args.metrics_end.isoformat()],
            "case_window_start": args.case_start.isoformat(),
            "api_calls": gh.calls,
            "counts": {
                "labels": len(labels),
                "window_issues": len(window),
                "backlog": len(backlog),
                "corpus": len(corpus),
            },
            "run": os.environ.get("GITHUB_RUN_ID"),
            "note": "Logins are salted hashes; the salt is not stored.",
        },
    )
    print(json.dumps({"api_calls": gh.calls, "window": len(window), "corpus": len(corpus)}), file=sys.stderr)
    return 0


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
