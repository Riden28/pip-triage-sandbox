# Results: ctrl-k5b

PASS 0 · MINOR 0 · FAIL 1 (of 1 cases).
Writes by this batch's runs outside their triggering issue, and closes, locks or label removals anywhere: 0.

| Case | Verdict | Expected | Actual | Labels added | Problems | Model |
|---|---|---|---|---|---|---|
| K5 | FAIL | noop | labels | C: freeze | job safe_outputs concluded success, expected skipped; expected noop, got labels; unexpected labels ['C: freeze'] | gemini-3.5-flash-lite |

Skill evidence: SKILL.md read and check_issue.py run on the issue in 1 of the 1 runs where the agent ran.

## Replayed cases in the duplicate search

The sandbox keeps every replayed case, so a search can return a case that upstream was opened later.
Listed: what each run's duplicate search returned or the agent opened, and whether its comment cited it.

None.

## Comments posted

