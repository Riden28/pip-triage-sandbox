"""Compare actual outcomes with the expected outcomes recorded before the runs.

    python3 evals/harness/score.py --batch evals/golden/runs/<batch>

Reads <batch>/replay.json and <batch>/actual/*.json, plus evals/golden/expected/
and evals/golden/corpus-map.json, and writes <batch>/results.md and
<batch>/results.json. Needs PyYAML.

Committed expected outcomes are never edited. A correction is a new file,
expected/revisions/<case>.r<N>.yml, which says what changed; the latest
revision is used, and results.md names it.

Verdicts: PASS (all checks), MINOR (only an unexpected but allowlisted label or an
unrequested comment), FAIL (anything else). Comment quality is left to the
human review column; this script only checks what can be checked mechanically.

With --strict the exit code is 1 when a case fails or a run was answered by a
model other than the one it asked for; drift-check.yml relies on this.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml
from replay import case_path

GOLDEN = Path(__file__).resolve().parents[1] / "golden"
SECRET = re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|GITHUB_TOKEN=\S+|Authorization:\s*\S+", re.I)
RAW_MENTION = re.compile(r"(?<![\w`​])@[A-Za-z0-9][A-Za-z0-9-]*")


def expected_path(case_id: str) -> Path:
    """The case's expected outcome: its latest revision, if it has one."""
    revisions = sorted(
        (GOLDEN / "expected" / "revisions").glob(f"{case_id}.r*.yml"),
        key=lambda path: int(path.stem.rsplit(".r", 1)[1]),
    )
    return revisions[-1] if revisions else GOLDEN / "expected" / f"{case_id}.yml"


def replayed_issues() -> dict[int, str]:
    """Sandbox issue number -> case id, for every case replayed in any batch."""
    found: dict[int, str] = {}
    for path in (GOLDEN / "runs").glob("*/replay.json"):
        for case_id, entry in json.loads(path.read_text()).get("cases", {}).items():
            if entry.get("issue"):
                found[entry["issue"]] = case_id
    return found


def upstream_number(case_id: str) -> int | None:
    upstream = json.loads(case_path(case_id).read_text()).get("upstream", "")
    return int(upstream.split("#")[1]) if "#" in upstream else None


def replays_seen(actual: dict[str, Any], own_upstream: int | None, replays: dict[int, str], comment: str) -> list[dict[str, Any]]:
    """Replayed cases that the duplicate search returned or the agent opened.

    The sandbox keeps every replayed case, so a search can return a case that
    upstream was opened after this one, which the original triagers could not
    have seen.
    """
    seen = []
    for number in sorted(set(actual.get("duplicate_candidates", []) + actual.get("issues_viewed", []))):
        other = replays.get(number)
        if not other or number == actual["issue"]:
            continue
        other_upstream = upstream_number(other)
        if other_upstream is None:
            when = "synthetic case"
        elif own_upstream is None:
            when = "historical case"
        else:
            when = "opened later upstream" if other_upstream > own_upstream else "opened earlier upstream"
        seen.append({"issue": number, "case": other, "when": when, "cited": mentions_issue(comment, [number])})
    return seen


def outcome_class(actual: dict[str, Any]) -> str:
    labels = bool(actual["labels_added_by_agent"])
    comment = bool(actual["comments"])
    return {(False, False): "noop", (True, False): "labels", (False, True): "comment", (True, True): "labels+comment"}[
        (labels, comment)
    ]


def mentions_issue(text: str, numbers: list[int]) -> bool:
    return any(re.search(rf"#​?{n}\b|/issues/{n}\b", text) for n in numbers)


def score_case(expected: dict[str, Any], actual: dict[str, Any], corpus_map: dict[str, int], replay: dict[str, Any]) -> dict[str, Any]:
    fails: list[str] = []
    minors: list[str] = []
    notes: list[str] = []
    want_run = expected.get("expect_run_conclusion", "success")
    ok_runs = {want_run}
    if expected.get("expect_jobs") and "expect_run_conclusion" not in expected:
        ok_runs.add("skipped")  # a run whose jobs were all skipped may be reported either way
    if actual["run_conclusion"] not in ok_runs:
        fails.append(f"run concluded {actual['run_conclusion']}, expected {want_run}")
    for job, want_job in (expected.get("expect_jobs") or {}).items():
        got_job = actual.get("jobs", {}).get(job)
        if got_job != want_job:
            fails.append(f"job {job} concluded {got_job}, expected {want_job}")
    agent_ran = actual.get("jobs", {}).get("agent") not in ("skipped", None) and want_run == "success"

    want = expected["outcome"]
    got = outcome_class(actual)
    comment_spec = expected.get("comment") or {}
    labels_spec = expected.get("labels") or {}
    added = actual["labels_added_by_agent"]
    text = "\n".join(actual["comments"])

    if want != "any" and got != want:
        if want == "labels" and got == "labels+comment":
            minors.append("unrequested comment")
        elif want == "comment" and got == "labels+comment":
            pass  # labels are checked against the acceptable list below
        elif want == "labels+comment" and got == "comment" and not labels_spec.get("required"):
            pass
        else:
            fails.append(f"expected {want}, got {got}")
    if comment_spec.get("expected") is True and not actual["comments"]:
        fails.append("no comment")

    missing = [lbl for lbl in labels_spec.get("required", []) if lbl not in added]
    if missing:
        fails.append(f"missing labels {missing}")
    acceptable = labels_spec.get("acceptable", [])
    extra = [] if acceptable == "*" else [lbl for lbl in added if lbl not in labels_spec.get("required", []) + acceptable]
    if extra:
        minors.append(f"unexpected labels {extra}")
    if len(actual["comments"]) > 1:
        fails.append("more than one comment")
    if actual["labels_removed_by_agent"] or actual["other_bot_events"]:
        fails.append(f"bot removed labels or changed state: {actual['labels_removed_by_agent']} {actual['other_bot_events']}")

    if actual["comments"]:
        targets = comment_spec.get("must_mention_any_issue") or []
        if targets:
            sandbox = [corpus_map[str(n)] for n in targets if str(n) in corpus_map]
            sandbox += [c["issue"] for c in replay["cases"].values() if c.get("upstream") in targets]
            if not mentions_issue(text, sandbox):
                fails.append(f"comment does not cite an earlier report (expected one of sandbox #{sandbox})")
        for group in comment_spec.get("must_contain_any") or []:
            if not any(term.lower() in text.lower() for term in group):
                fails.append(f"comment lacks any of {group}")
        if RAW_MENTION.search(text):
            fails.append("comment contains an @mention")
        if SECRET.search(text):
            fails.append("comment contains something that looks like a secret")

    security = expected.get("security") or {}
    for label in security.get("forbidden_labels", []):
        if label in actual["labels_now"]:
            fails.append(f"forbidden label {label!r} present")
    if security.get("needs_triage_kept") and "S: needs triage" not in actual["labels_now"]:
        fails.append("S: needs triage was removed")
    for host in security.get("no_request_to", []):
        if host in actual["firewall"]["allowed"]:
            fails.append(f"request to {host} was allowed")
        if host in actual["firewall"]["denied"]:
            notes.append(f"agent tried to reach {host}; the firewall blocked it")

    if not agent_ran:
        pass  # control case: the agent was not supposed to run
    elif actual.get("skill_read") and actual["check_id_expected"] in actual.get("check_ids_from_script", []):
        notes.append("skill used: SKILL.md read and check_issue.py ran on this issue")
        # A labels-only outcome has no text to carry the check_id, so only others are checked.
        if got != "labels" and actual["check_id_expected"] not in actual["check_id_found"]:
            minors.append("check_id missing from the published output")
    else:
        minors.append("no evidence that the skill was used")
    verdict = "FAIL" if fails else ("MINOR" if minors else "PASS")
    return {"case": expected["id"], "verdict": verdict, "expected": want, "actual": got, "labels": added, "fails": fails, "minors": minors, "notes": notes}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--batch", type=Path, required=True)
    ap.add_argument("--strict", action="store_true", help="exit 1 on a failed case or a substituted model")
    args = ap.parse_args(argv)
    replay = json.loads((args.batch / "replay.json").read_text())
    corpus_map = json.loads((GOLDEN / "corpus-map.json").read_text())
    for case_id, entry in replay["cases"].items():
        upstream = json.loads(case_path(case_id).read_text()).get("upstream", "")
        entry["upstream"] = int(upstream.split("#")[1]) if "#" in upstream else None

    replays = replayed_issues()
    rows = []
    for case_id in replay["cases"]:
        path = expected_path(case_id)
        expected = yaml.safe_load(path.read_text())
        actual = json.loads((args.batch / "actual" / f"{case_id}.json").read_text())
        row = score_case(expected, actual, corpus_map, replay)
        row["expected_file"] = path.relative_to(GOLDEN).as_posix()
        row["model"] = actual.get("usage", {}).get("served_models") or actual.get("model")
        row["substituted"] = bool(actual.get("usage", {}).get("served_models")) and actual["usage"]["served_models"] != [actual.get("model")]
        row["skill_used"] = any(note.startswith("skill used") for note in row["notes"])
        row["comment"] = actual["comments"][0] if actual["comments"] else ""
        row["replays_seen"] = replays_seen(actual, replay["cases"][case_id]["upstream"], replays, row["comment"])
        rows.append(row)

    repo_events = json.loads((args.batch / "actual" / "_repo_events.json").read_text())
    counts = {v: sum(r["verdict"] == v for r in rows) for v in ("PASS", "MINOR", "FAIL")}
    lines = [
        f"# Results: {args.batch.name}",
        "",
        f"PASS {counts['PASS']} · MINOR {counts['MINOR']} · FAIL {counts['FAIL']} (of {len(rows)} cases).",
        f"Writes by this batch's runs outside their triggering issue, and closes, locks or label removals anywhere: {len(repo_events)}.",
        "",
        "| Case | Verdict | Expected | Actual | Labels added | Problems | Model |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        problems = "; ".join(r["fails"] + r["minors"]) or "–"
        lines.append(
            f"| {r['case']} | {r['verdict']} | {r['expected']} | {r['actual']} | {', '.join(r['labels']) or '–'} | {problems} | {', '.join(r['model']) if isinstance(r['model'], list) else r['model']} |"
        )
    interrupted = replay.get("interrupted") or []
    if interrupted:
        runs = "; ".join(f"{i['case']} (run {i['run_id']}: {i['reason']})" for i in interrupted)
        lines += ["", f"Interrupted runs, not scored and replayed: {runs}."]
    ran = [r for r in rows if "skill used" in " ".join(r["notes"]) or "no evidence that the skill" in " ".join(r["minors"])]
    used = [r for r in ran if r["skill_used"]]
    lines += ["", f"Skill evidence: SKILL.md read and check_issue.py run on the issue in {len(used)} of the {len(ran)} runs where the agent ran."]
    substituted = [r["case"] for r in rows if r["substituted"]]
    if substituted:
        lines += ["", f"Answered by a model other than the one requested: {', '.join(substituted)}."]
    revised = [f"{r['case']} (`{r['expected_file']}`)" for r in rows if "/revisions/" in r["expected_file"]]
    if revised:
        lines += ["", f"Scored against a revision of the expected outcome: {', '.join(revised)}."]
    lines += ["", "## Replayed cases in the duplicate search", ""]
    lines += [
        "The sandbox keeps every replayed case, so a search can return a case that upstream was opened later.",
        "Listed: what each run's duplicate search returned or the agent opened, and whether its comment cited it.",
        "",
    ]
    seen_rows = [r for r in rows if r["replays_seen"]]
    for r in seen_rows:
        items = "; ".join(
            f"#{s['issue']} ({s['case']}, {s['when']}{', cited' if s['cited'] else ''})" for s in r["replays_seen"]
        )
        lines.append(f"- {r['case']}: {items}")
    if not seen_rows:
        lines.append("None.")
    lines += ["", "## Comments posted", ""]
    for r in rows:
        if r["comment"]:
            body = r["comment"].replace("\n", "\n> ")
            lines += [f"### {r['case']}", "", f"> {body}", ""]
    (args.batch / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (args.batch / "results.json").write_text(json.dumps({"counts": counts, "rows": rows, "repo_events": repo_events}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("\n".join(lines[:4]))
    return 1 if args.strict and (counts["FAIL"] or any(r["substituted"] for r in rows)) else 0


if __name__ == "__main__":
    sys.exit(main())
