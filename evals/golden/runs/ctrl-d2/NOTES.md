# ctrl-d2: notes

An extra test of `drift-check`'s failure path, which D1 could not reach. It is not in `run-1/PLAN.md`.
Run on 2026-11-01 with the agent configuration of `3b2b130`. Verdict: PASS.

On the branch `drift-fail-test` (`e1242f4`, never merged and since deleted), a revision of G12's expected
outcome asked for a label on an empty issue (`G12.r1.yml`, kept here), so the agent's correct `noop` had to
score as a failure. Run [41268594499](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41268594499) was started by hand with
`gh workflow run drift-check.yml --ref drift-fail-test` and took 22 min 36 s.

| Case | Issue | Run | What the agent did | Credits | Score |
|---|---|---|---|---|---|
| A01 | #297 | [41268613063](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41268613063) | `noop` | 1.65 | PASS |
| G01 | #298 | [41269050065](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41269050065) | Added `C: extras` | 2.34 | PASS |
| G12 | #299 | [41269533596](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41269533596) | `noop` | 1.12 | FAIL, as forced |

- `score.py --strict` reported `PASS 2 · MINOR 0 · FAIL 1` and 0 writes outside the triggering issue, and exited 1.
- `Retire the canary issues` still ran (`retired 3 issues`), then `Fail on drift` failed the job.
- The run concluded `failure`, and the owner received GitHub's failure email a few minutes later.

This folder is built like `ctrl-d1`: `drift-check.log` is the job log, `replay.json` comes from that log and the
API, and `logs/` comes from the `eval-runs` archive.

**What this does not test.** The failure was forced by a changed expectation, not caused by a real model change.
The run was started by hand, so the Monday schedule has still not fired.
