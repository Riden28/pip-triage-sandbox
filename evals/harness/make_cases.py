"""Extract the golden cases from the collected pip data.

    python3 evals/harness/make_cases.py --data evals/data --out evals/golden/cases

Each case keeps only what a triager could see when the issue was opened: the
original title and body (before any edits) and the labels applied at
creation. What maintainers did afterwards is written separately to
ground-truth.json, which the expected outcomes cite but the agent never sees.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

# Upstream issue number -> (case id, category). Ordered by creation time.
SELECTED = {
    14139: ("G01", "clear report, component label only"),
    14168: ("G02", "no action: labelled by a triager at creation"),
    14188: ("G03", "earlier reports exist; outdated redistributor pip"),
    14191: ("G05", "third-party build (no wheel for the platform)"),
    14196: ("G06", "missing information"),
    14214: ("G07", "another tool importing pip internals"),
    14216: ("G08", "duplicate of a long-standing issue"),
    14239: ("G09", "feature request, component label only"),
    14244: ("G10", "duplicate of a long-standing issue (different wording)"),
    14250: ("G11", "network problem, needs diagnostics"),
    14267: ("G12", "no action: empty issue"),
    14313: ("G15", "no action: spam"),
    # Held out: every sixth unused issue from non-maintainers in the case window,
    # in date order, added after the skill's last change and never used to tune it.
    14224: ("G17", "held out: vendored dependency vulnerability report"),
    14245: ("G18", "held out: crash in an Anaconda environment"),
    14283: ("G19", "held out: detailed report on hashes in constraints"),
    14325: ("G20", "held out: empty issue"),
}
MAINTAINER = {"OWNER", "MEMBER", "COLLABORATOR"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)

    records = {}
    with open(args.data / "window-issues.jsonl", encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            records[rec["number"]] = rec

    args.out.mkdir(parents=True, exist_ok=True)
    truth = {}
    for number, (case_id, category) in SELECTED.items():
        rec = records[number]
        case = {
            "id": case_id,
            "category": category,
            "upstream": f"pypa/pip#{number}",
            "created_at": rec["created_at"],
            "title": rec["title"],
            "body": rec.get("body_original") or "",
            "labels_at_creation": rec["creation_labels"],
            "body_edited_later": bool(rec.get("edit_count")),
        }
        (args.out / f"{case_id}.json").write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        events = rec["events"]
        truth[case_id] = {
            "upstream": number,
            "labels_added_by_triagers": [
                e["label"] for e in events if e["type"] == "labeled" and not e["by_author"] and not e["by_bot"]
            ],
            "labels_now": rec["labels_now"],
            "state": rec["state"],
            "state_reason": rec.get("state_reason"),
            "closed_by_author": any(e["type"] == "closed" and e["by_author"] for e in events),
            "marked_duplicate_of": rec.get("marked_duplicate_of", []),
            "maintainer_comments": [
                {"at": e["at"], "refs": e.get("refs", []), "excerpt": (e.get("excerpt") or "")[:700]}
                for e in events
                if e["type"] == "commented" and not e["by_author"] and e.get("association") in MAINTAINER
            ][:3],
        }
    (args.out.parent / "ground-truth.json").write_text(json.dumps(truth, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {len(SELECTED)} cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
