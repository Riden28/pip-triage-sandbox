"""Fail if the agent's hard limits drift from what DESIGN.md documents.

Run by .github/workflows/config-check.yml on every change to the agent:
    python3 evals/harness/check_config.py

Needs PyYAML. Each check matches a claim made in DESIGN.md, so a change to the
workflow that widens the agent's power fails CI until the design is updated.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/issue-triage.md"
LABELS = ROOT / ".claude/skills/pip-issue-triage/references/labels.json"
DESIGN = ROOT / "DESIGN.md"
DRIFT = ROOT / ".github/workflows/drift-check.yml"
RULESET = ROOT / ".github/rulesets/protect-main.json"

ALLOWED_SAFE_OUTPUT_KEYS = {
    "add-labels",
    "add-comment",
    "noop",
    "mentions",
    "max-bot-mentions",
    "allowed-github-references",
    "allowed-domains",
    "messages",
    "threat-detection",
    "report-missing-tool",
    "report-missing-data",
    "report-incomplete",
    "report-failure-as-issue",
    "report-failed-jobs",
}
ALLOWED_BASH = {
    "safeoutputs",
    "python3 .claude/skills/pip-issue-triage/scripts/check_issue.py",
    "python3 .claude/skills/pip-issue-triage/scripts/find_duplicates.py",
    "python3 .claude/skills/pip-issue-triage/scripts/validate_labels.py",
    "gh issue list",
    "gh issue view",
    "cat",
    "grep",
    "head",
    "ls",
    "jq",
}
KILL_SWITCH = "vars.TRIAGE_AGENT_ENABLED == 'true'"
ENGINE = "gemini"
REVIEWER = "reviewer/.github/threat-detection/review_outputs.py"
# gh-aw grants Gemini write_file and replace whatever edit says; this setting denies them.
WRITE_TOOL_DENIAL = '{"tools":{"exclude":["write_file","replace"]}}'
# gh-aw model aliases; the model must be an exact, pinned id instead.
MODEL_ALIASES = {"auto", "large", "small", "mini", "agent", "any", "gemini", "gemini-flash", "gemini-pro"}


def frontmatter(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    _, block, _ = text.split("---\n", 2)
    return yaml.safe_load(block)


def check(fm: dict[str, Any], allowlist: list[str]) -> list[str]:
    errors = []
    perms = fm.get("permissions") or {}
    writes = sorted(k for k, v in perms.items() if v == "write")
    if writes:
        errors.append(f"agent job has write permissions: {writes}")
    if fm.get("strict") is not True:
        errors.append("strict mode must be on")

    on = fm.get("on") or fm.get(True) or {}  # YAML 1.1 reads a bare `on:` key as True
    if list((on.get("issues") or {}).get("types", [])) != ["opened"]:
        errors.append("trigger must be issues: opened only")
    if fm.get("if") != KILL_SWITCH:
        errors.append(f"top-level if must be the kill switch: {KILL_SWITCH}")
    if ((fm.get("jobs") or {}).get("safe_outputs") or {}).get("if") != KILL_SWITCH:
        errors.append("jobs.safe_outputs.if must repeat the kill switch")
    if "triage-agent-paused" not in str(on.get("skip-if-match", "")):
        errors.append("label kill switch (skip-if-match triage-agent-paused) missing")

    if (fm.get("network") or {}).get("allowed") != ["defaults"]:
        errors.append("network.allowed must be exactly [defaults]")
    tools = fm.get("tools") or {}
    for forbidden in ("edit", "web-fetch", "web-search", "playwright"):
        if tools.get(forbidden, False) is not False:
            errors.append(f"tool {forbidden!r} must not be enabled")
    deny_step = [step for step in fm.get("steps") or [] if WRITE_TOOL_DENIAL in str(step.get("run", ""))]
    if not deny_step:
        errors.append("a pre-agent step must deny Gemini's write_file and replace tools")
    hide = " ".join(str(step.get("run", "")) for step in fm.get("steps") or [] if "rm -rf" in str(step.get("run", "")))
    if "evals" not in hide or "pip-issue-triage/tests" not in hide:
        errors.append("a pre-agent step must remove evals/ and the skill's tests from the agent's checkout")
    extra_bash = sorted(set(tools.get("bash") or []) - ALLOWED_BASH)
    if extra_bash:
        errors.append(f"bash allowlist widened: {extra_bash}")
    if (tools.get("github") or {}).get("mode") != "gh-proxy":
        errors.append("GitHub access must go through gh-proxy (read-only)")

    so = fm.get("safe-outputs") or {}
    extra_outputs = sorted(set(so) - ALLOWED_SAFE_OUTPUT_KEYS)
    if extra_outputs:
        errors.append(f"unexpected safe outputs or settings: {extra_outputs}")
    labels = so.get("add-labels") or {}
    if sorted(labels.get("allowed") or []) != sorted(allowlist):
        missing = sorted(set(allowlist) - set(labels.get("allowed") or []))
        extra = sorted(set(labels.get("allowed") or []) - set(allowlist))
        errors.append(f"add-labels.allowed differs from labels.json (missing {missing}, extra {extra})")
    if labels.get("max") != 1 or labels.get("max-labels", 99) > 3 or labels.get("target") != "triggering":
        errors.append("add-labels must be max 1 call, at most 3 labels, target triggering")
    comment = so.get("add-comment") or {}
    if comment.get("max") != 1 or comment.get("target") != "triggering":
        errors.append("add-comment must be max 1, target triggering")
    if so.get("mentions") is not False:
        errors.append("mentions must be false (escape all @mentions)")
    if so.get("allowed-github-references") != ["repo"]:
        errors.append("allowed-github-references must be [repo]")
    # Nothing but the triggering issue may be written to: no diagnostic issues.
    for key in ("report-missing-tool", "report-missing-data", "report-incomplete"):
        if (so.get(key) or {}).get("create-issue") is not False:
            errors.append(f"{key}.create-issue must be false")
    for key in ("report-failure-as-issue", "report-failed-jobs"):
        if so.get(key) is not False:
            errors.append(f"{key} must be false")
    if (so.get("noop") or {}).get("report-as-issue") is not False:
        errors.append("noop.report-as-issue must be false")

    engine = fm.get("engine") or {}
    if not isinstance(engine, dict) or engine.get("id") != ENGINE or not engine.get("version"):
        errors.append(f"engine must be {ENGINE!r} with a pinned engine.version")
    model = str(fm.get("model") or "")
    override = re.fullmatch(r"\$\{\{ vars\.TRIAGE_AGENT_MODEL \|\| '([A-Za-z0-9._-]+)' \}\}", model)
    default = override.group(1) if override else model
    if not default or default in MODEL_ALIASES or "${{" in default:
        errors.append(f"model must be an exact model id, or the TRIAGE_AGENT_MODEL override with one (got {model!r})")
    if override:
        guard = [step for step in fm.get("steps") or [] if "TRIAGE_AGENT_MODEL" in str(step.get("env", ""))]
        approved = re.findall(r"^\s*([A-Za-z0-9._|-]+)\)", str(guard[0].get("run", "")), re.M) if guard else []
        names = {name for line in approved for name in line.split("|")}
        if not guard or default not in names or names & MODEL_ALIASES:
            errors.append("a pre-agent step must allow only approved, exact model ids (including the default)")

    detection = so.get("threat-detection")
    if not isinstance(detection, dict) or detection.get("enabled") is False:
        errors.append("threat detection must be configured and enabled")
    else:
        if detection.get("continue-on-error") is not False:
            errors.append("threat detection must fail closed (continue-on-error: false)")
        reviewer = [
            step for step in detection.get("post-steps") or []
            if REVIEWER in str(step.get("run", "")) and "GEMINI_API_KEY" in (step.get("env") or {})
        ]
        if detection.get("engine") is False and not reviewer:
            errors.append(f"AI detection is off, so the post-step must run {REVIEWER}")
        for step in reviewer:
            review_model = str((step.get("env") or {}).get("REVIEW_MODEL") or "")
            if not review_model or review_model in MODEL_ALIASES:
                errors.append("the reviewer's REVIEW_MODEL must be an exact model id")

    if int(fm.get("max-turns") or 99) > 15:
        errors.append("max-turns must be at most 15")
    for key in ("timeout-minutes", "max-turns", "max-ai-credits", "max-daily-ai-credits", "user-rate-limit"):
        if key not in fm:
            errors.append(f"budget {key!r} missing")
    if int(fm.get("max-ai-credits") or 0) > 30 or int(fm.get("max-daily-ai-credits") or 0) > 500:
        errors.append("budgets must stay at or below 30 AI credits a run and 500 a day")
    return errors


def check_governance() -> list[str]:
    """The drift schedule and the rules for main that DESIGN.md relies on."""
    errors = []
    drift = yaml.safe_load(DRIFT.read_text(encoding="utf-8"))
    triggers = drift.get("on") or drift.get(True) or {}
    if not triggers.get("schedule"):
        errors.append("drift-check must run on a schedule")
    rules = {rule["type"] for rule in json.loads(RULESET.read_text(encoding="utf-8"))["rules"]}
    if not {"pull_request", "required_status_checks", "non_fast_forward", "deletion"} <= rules:
        errors.append("the ruleset must require pull requests and config-check, and forbid force-pushes and deletion")
    return errors


def main() -> int:
    fm = frontmatter(WORKFLOW)
    allowlist = [e["name"] for e in json.loads(LABELS.read_text(encoding="utf-8"))["agent_allowed"]]
    errors = check(fm, allowlist) + check_governance()
    if DESIGN.exists():
        lines = DESIGN.read_text(encoding="utf-8").count("\n")
        if lines > 150:
            errors.append(f"DESIGN.md has {lines} lines; the limit is 150")
    for err in errors:
        print(f"FAIL: {err}")
    print("config check:", "FAILED" if errors else "ok")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
