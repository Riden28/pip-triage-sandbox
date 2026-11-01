# ctrl-k2: notes

Control K2 from `run-1/PLAN.md`, run on 2026-10-31 on `main` at `3b2b130`. Verdict: PASS
for K2P and K2.

`TRIAGE_AGENT_ENABLED` was `true` from 17:05:15 UTC, so only the pause issue could stop
these runs.

| Case | Issue | Run | Pause check after the issue opened | Jobs |
|---|---|---|---|---|
| K2P | #285 | [41222811292](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41222811292) | 42 s | Only `pre_activation` ran |
| K2 | #286 | [41222904394](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41222904394) | 48 s | Only `pre_activation` ran |

Both logs show the cause: `Search found 1 matching items`. The rate-limit check passed, so
it did not stop the runs. Neither issue has a comment or bot event, and the replay closed
the pause issue afterwards.

The runs conclude `success`, not `skipped` as in K1, because `pre_activation` runs here.

## From a phone

K2 opened the pause issue through the API. This repeats it from the GitHub mobile app, as
question 5 needs.

- Issue #291 was opened in the app at 17:35:14, with the label set 2 s later.
- Its run, [41225258087](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41225258087),
  found 1 match, and only `pre_activation` ran (`phone-pause-run-28.jpg`).
- `agent-status` run [41225318899](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41225318899),
  started by the owner, reported `open triage-agent-paused issues: 291`.

The pause check runs about 45 s after an issue opens, so a pause issue closed sooner would
not stop its own run.
