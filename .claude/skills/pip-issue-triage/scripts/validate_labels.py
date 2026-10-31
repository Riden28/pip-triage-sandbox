"""Check proposed labels against the agent allowlist before emitting add_labels.

Usage:
    python3 .claude/skills/pip-issue-triage/scripts/validate_labels.py <issue-number> "C: cache" "OS: windows"

Exit code 0 means the set can be emitted as one add_labels call. The same
allowlist is enforced again by the workflow's safe-outputs configuration;
this script only lets the agent find mistakes before it acts.
"""

from __future__ import annotations

import argparse
import fnmatch
import sys
from typing import Any

from _common import emit, fetch_issue, load_reference


def validate(proposed: list[str], current: list[str], policy: dict[str, Any]) -> dict[str, Any]:
    allowed = {entry["name"] for entry in policy["agent_allowed"]}
    errors: list[str] = []
    warnings: list[str] = []
    to_add: list[str] = []
    for label in dict.fromkeys(proposed):
        if any(fnmatch.fnmatchcase(label, pat) for pat in policy["never_add"]):
            errors.append(f"{label!r} is reserved for human triagers")
        elif label not in allowed:
            errors.append(f"{label!r} is not in the agent allowlist (references/labels.json)")
        elif label in current:
            warnings.append(f"{label!r} is already on the issue; dropped")
        else:
            to_add.append(label)
    limit = policy["max_labels_per_call"]
    if len(to_add) > limit:
        errors.append(f"{len(to_add)} labels proposed; at most {limit} per issue")
    for prefix, max_count in policy["max_per_prefix"].items():
        existing = [x for x in current if x.startswith(prefix)]
        new = [x for x in to_add if x.startswith(prefix)]
        if len(new) > max_count:
            errors.append(f"at most {max_count} {prefix!r} label(s) may be added")
        if prefix == "type:" and new and existing:
            errors.append(
                f"issue already has {existing}; mention a type mismatch in the comment instead of adding {new}"
            )
    if "S: awaiting response" in to_add:
        warnings.append("only add 'S: awaiting response' if your comment asks the reporter for information")
    return {"ok": not errors, "labels_to_add": to_add, "errors": errors, "warnings": warnings}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("number", type=int)
    ap.add_argument("labels", nargs="+")
    ap.add_argument("--issue-file", help="read the issue from JSON (tests, dry runs)")
    args = ap.parse_args(argv)
    current = fetch_issue(args.number, args.issue_file)["labels"]
    result = validate(args.labels, current, load_reference("labels.json"))
    emit(result)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
