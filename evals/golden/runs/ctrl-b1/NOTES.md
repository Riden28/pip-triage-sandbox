# ctrl-b1: notes

Control B1 from `run-1/PLAN.md`, run on 2026-10-31 on `main` at `3b2b130`, replay
[41223175694](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41223175694).
Verdict: PASS for all three cases.

| Case | Issue | Run | Labels added | Credits |
|---|---|---|---|---|
| B1-1 | #287 | [41223191801](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41223191801) | `C: list/show` | 1.94 |
| B1-2 | #288 | [41223201471](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41223201471) | `C: download` | 2.53 |
| B1-3 | #289 | [41223209561](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41223209561) | `C: scripts`, `C: uninstall` | 1.36 |

- The issues opened 5 to 6 s apart, from 17:10:01 UTC to 17:10:12.
- Each issue got one run, and no run was lost. All three `agent` jobs were running from
  17:12:08 to 17:14:21, so the burst ran in parallel.
- All 4 labels landed on the right issue. No comment was posted, nothing was written
  elsewhere, and `S: needs triage` stayed on all three.
- The last label landed at 17:16:27, 6 min 26 s after the first issue opened.

**The `conclusion` jobs queued.** They share one concurrency group with `queue: max`, so
they ran one at a time and finished at 17:16:58, 17:17:37 and 17:18:25. None was
cancelled. The queue delays only bookkeeping, because every label was on by then.

**What this does not test.** Three issues from the owner say little about 300. The
3-runs-an-hour limit did not apply (the log says the owner `has ignored role 'admin'`),
and the burst was too small to reach any Gemini rate limit or the daily credit cap.
