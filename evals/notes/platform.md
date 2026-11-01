# Platform notes (October 2026)

What the first runs in this repository showed about gh-aw v1.0.0 and Gemini CLI
0.64.0, and what is still unverified.

## Confirmed by a run

Evidence: smoke test [41198975805](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41198975805)
and pilot [41200051897](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41200051897),
both archived on the `eval-runs` branch.

- **Served model.** `gemini-3.5-flash-lite` was requested and answered in both runs
  (`model_check` in `record.json`).
- **Cost.** 1 AI credit is US$0.01. The smoke test's 1.227 credits (108,003 input
  tokens, 77,466 of them cached, and 315 output) equal Google's listed price exactly.
  gh-aw priced the model without a fallback (`ai_credits_pricing_source` was `models.dev`).
- **Output review.** Its Gemini call is not counted in AI credits: `detection_usage.json`
  shows 0. It used about 400 tokens in each run.
- **Skills.** gh-aw's skill inventory is empty (`skill_inventory.json`), so the agent
  reads `SKILL.md` because the workflow prompt names it. The pilot's log shows that
  read, and `fetch_results.py` checks each run for it.
- **File-write tools.** gh-aw lists `write_file` and `replace` in Gemini's `tools.core`
  despite `edit: false` (`issue-triage.lock.yml`), so a step denies them. In a second
  smoke test ([41202120570](https://github.com/Riden28/pip-triage-sandbox/actions/runs/41202120570))
  the model tried `write_file`, and the call failed with `Tool "write_file" not found`.
  Gemini CLI warns that `tools.exclude` will be removed in 1.0; the pinned CLI version
  keeps it working.
- **Bash allowlist.** `whoami` and a shell redirect were denied by policy. A chain of
  allowlisted scripts joined with `&&` was allowed.
- **Firewall.** Gemini CLI tried `play.googleapis.com:443` twice in each run and
  was denied (`access.log`).
- **Unknown tool.** The model called `update_topic`, which does not exist, in the pilot
  and in 7 of the 19 `run-1` runs. Each call failed and the run continued.

- **Label sanitising.** Safe-output text is sanitised before the allowlist check: in `run-1` G03,
  `project: <downstream>` arrived as `project: (downstream)` and was dropped with no warning.
- **Link allowlist.** `allowed-domains` names 5 domains, but the compiled `GH_AW_ALLOWED_DOMAINS` has 43:
  those 5, `github.com`, `localhost` and the 36 firewall domains (`issue-triage.lock.yml`).
- **Variables in a run.** A job's `if` kept the earlier value of `vars`: in `ctrl-k5b` the kill switch went to `false`
  at 03:54:36 UTC, and `safe_outputs`, which requires `true`, still started at 03:57:38.

## What the logs showed that the outcome did not

The first smoke test was green and its message was the one expected, but its session
log had no file-write call behind `write=refused`, and `SKILL.md` was never opened
behind `skill=pip-issue-triage`. The prompt was changed to ask the model to read the
skill and to let it answer `write=unavailable`. In the second smoke test it did try
the write, but it again named the skill without opening `SKILL.md`. Skill use is
therefore judged only from the session logs of real triage runs, where
`fetch_results.py` looks for the read. A model's report of a test is not the test.

## Not verified

These came from reading gh-aw's behaviour or from early drafts, and no run here
confirms them:

- gh-aw runs AI threat detection only with Copilot, Claude or Codex, which is why
  `.github/threat-detection/review_outputs.py` exists.
- gh-aw's `gh:*` and `safeoutputs:*` entries do not match under Gemini.
- gh-aw strips HTML comments from safe outputs.
- What gh-aw's automatic `min-integrity` does on a public repository. On this private one the agent log
  says `min-integrity not configured - automatically setting to 'none' for private repository`.
- Gemini CLI rewrites some model ids, and Google answers some ids with another model.
  `archive-runs` warns on a mismatch and `score.py` reports it.

## Choice of engine and model

Gemini CLI, because a paid Gemini key was available. The budget was S$20, so one
inexpensive stable model, `gemini-3.5-flash-lite`, serves both the agent and the
output review.

## Data use

Google's terms treat paid and unpaid use differently: content sent through the
unpaid tier may be used to improve its products. The agent sends only public pip
issue text and repository files, so either tier would be acceptable here; a private
tracker would need the paid tier or another provider.
