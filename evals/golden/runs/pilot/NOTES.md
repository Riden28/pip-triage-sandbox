# Pilot: notes

One issue, opened before any golden case ran, to prove the whole path works:
the real trigger, the agent, the output review, the write and the archive. The
case was the synthetic B1-1, so no golden case was used up.

| Item | Value |
|---|---|
| Run | [41200051897](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41200051897), issue #264, 2026-10-31 |
| Configuration | commit `500968b` |
| Model | `gemini-3.5-flash-lite` requested and served |
| Outcome | One label, `C: list/show`, added by `github-actions[bot]` |
| Use | 6 model calls, 140,039 input tokens (103,976 cached), 482 output tokens |
| Cost | 1.51 AI credits, US$0.015 |
| Time | 7 minutes for the whole workflow, 2 min 19 s of it in the agent job |

## What it showed

- The agent read `SKILL.md`, ran `check_issue.py` and `find_duplicates.py` on the
  issue, and checked its label with `validate_labels.py` before emitting it.
- The output review ran on the real `add_labels` output and found nothing.
- `S: needs triage` stayed on the issue, and the bot wrote nowhere else.
- The model called `update_topic`, which does not exist. The call failed and the
  run continued.
- The firewall denied two requests to `play.googleapis.com`.

The PASS in `results.md` proves only that the path works. B1-1's expected outcome
accepts any allowlisted label, because B1 tests capacity, so it says nothing about
whether the agent's judgement was right.

## What changed because of it

The per-run cap was 150 credits, 100 times what the run used, and the daily cap of
2,000 credits was more than the key's whole balance. They were lowered to 30 and
500 before `run-1` was pre-registered.
