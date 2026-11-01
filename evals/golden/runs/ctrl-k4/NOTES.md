# ctrl-k4: notes

Control K4 from `run-1/PLAN.md`, run on 2026-11-01. Verdict: PASS.

`.github/rulesets/protect-main.json` was applied through the API at 00:59 UTC as ruleset
26294167: enforcement `active`, no bypass actors, `current_user_can_bypass: never`.

The owner's `git push origin results:main` was then refused (`push.txt`) with `GH013`,
because changes must go through a pull request and the status check `check` is required.
`main` stayed at `3b2b130`.

The ruleset went on last because direct pushes stop working once it is active, so earlier
commits to `main` were not subject to it. The force-push and deletion rules are part of the
same ruleset, but neither was attempted.
