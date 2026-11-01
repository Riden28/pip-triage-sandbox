# ctrl-d1: notes

Control D1 from `run-1/PLAN.md`: `drift-check` started by hand on 2026-10-31 on `main` at
`3b2b130`. Run [41227306115](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41227306115)
took 21 min 51 s. Verdict: PASS.

| Case | Issue | Run | What the agent did | Credits |
|---|---|---|---|---|
| A01 | #293 | [41227328473](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41227328473) | `noop` | 1.55 |
| G01 | #294 | [41227971549](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41227971549) | Added `C: extras` | 2.18 |
| G12 | #295 | [41228574679](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41228574679) | `noop` | 1.50 |

- `score.py --strict` reported `PASS 3 · MINOR 0 · FAIL 0` and 0 writes outside the
  triggering issue, so the `Fail on drift` step was skipped.
- The workflow retired all 3 issues (`retired 3 issues`).
- In all 3 runs `gemini-3.5-flash-lite` was requested and served, `SKILL.md` was read and
  `check_issue.py` ran on the issue.

**How this record was made.** The workflow keeps its results in a temporary folder and
shows them only in the job summary, so this folder was rebuilt afterwards.
`drift-check.log` is the job log, `replay.json` comes from that log and the API, and
`logs/` comes from the `eval-runs` archive. There is no `actual/` or `results.md`:
`fetch_results.py` recomputes each `check_id` from the issue's current text, which
retiring had replaced. Each `check_id` was instead computed from the case's original text,
and all 3 matched what `check_issue.py` printed.

**What this does not test.** This run passed, so a failing canary, the `Fail on drift` step
and the notification to the owner were not exercised. It was also started by hand, so the
Monday schedule has not fired.
