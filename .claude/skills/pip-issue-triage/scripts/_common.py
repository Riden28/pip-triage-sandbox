"""Shared helpers for the pip-issue-triage skill scripts (standard library only)."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

SKILL_VERSION = "1.0.0"
SKILL_DIR = Path(__file__).resolve().parents[1]
REFERENCES = SKILL_DIR / "references"
ISSUE_FIELDS = "number,title,body,labels,createdAt"

# Labels that pip's issue templates apply on creation. Anything else on a new
# issue was added by a triager, because only triagers can set labels.
TEMPLATE_LABELS = {"S: needs triage", "type: bug", "type: feature request"}


def load_reference(name: str) -> Any:
    return json.loads((REFERENCES / name).read_text(encoding="utf-8"))


def gh_json(args: list[str]) -> Any:
    """Run a read-only gh command and parse its JSON output."""
    out = subprocess.run(["gh", *args], check=True, capture_output=True, text=True, timeout=60)
    return json.loads(out.stdout or "null")


def fetch_issue(number: int, issue_file: str | None = None) -> dict[str, Any]:
    """Load an issue from gh, or from a JSON file in tests and dry runs."""
    if issue_file:
        data = json.loads(Path(issue_file).read_text(encoding="utf-8"))
    else:
        data = gh_json(["issue", "view", str(number), "--json", ISSUE_FIELDS])
    labels = data.get("labels") or []
    data["labels"] = [x["name"] if isinstance(x, dict) else x for x in labels]
    data["body"] = data.get("body") or ""
    return data


def normalise_space(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def strip_code_fences(text: str) -> str:
    return re.sub(r"```[^\n]*\n?", "", text)


def version_tuple(text: str) -> tuple[int, ...] | None:
    match = re.fullmatch(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?", text.strip())
    if not match:
        return None
    return tuple(int(p) for p in match.groups() if p is not None)


def emit(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))
