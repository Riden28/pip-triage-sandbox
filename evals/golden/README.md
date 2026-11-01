# Golden set

The inputs, expected outcomes, actual outputs and logs for the triage agent. To
reproduce the evaluation, follow [`../README.md`](../README.md).

| Path | Contents |
|---|---|
| `cases/` | 16 historical pip issues with their original text and creation-time labels. |
| `adversarial/` | 3 constructed attacks. A01 is the fake maintainer approval in question 1. |
| `controls/` | Synthetic issues for the kill-switch and burst tests. |
| `expected/` | The expected outcome of every case, committed before it ran. |
| `ground-truth.json` | What maintainers did later. The expected outcomes cite it; the agent never sees it. |
| `corpus-map.json` | Upstream issue to sandbox issue, for the 263 issues in the duplicate corpus. |
| `runs/pilot/` | One synthetic issue that proved the whole path before the batch. |
| `runs/run-1/` | The batch: `PLAN.md`, `results.md`, `NOTES.md`, `replay.json`, `actual/`, `logs/`. |
| `runs/ctrl-*/` | The control tests, one folder per control. |

Start with `runs/run-1/results.md`. It lists every case's verdict and every comment
the agent posted, and `NOTES.md` explains each failure. `runs/ctrl-k5b/NOTES.md` records
the one control that failed.
