# pip issue-triage agent (sandbox)

A sandbox for an AI agent that does first-pass triage of new issues for
[pypa/pip](https://github.com/pypa/pip), built with
[GitHub Agentic Workflows](https://github.com/github/gh-aw) (gh-aw v1.0.0, Gemini CLI engine),
together with its evaluation on historical pip issues. It was made for a university
assignment and runs only in this sandbox repository; nothing is written to pypa/pip.

When an issue is opened, the agent may:

- add up to three labels from an allowlist of pip's labels;
- post at most one comment: a request for missing information, links to earlier
  reports, or a pointer for packaging and environment problems;
- do nothing.

It cannot close, lock, assign, edit or push; the workflow's permissions and safe outputs
enforce this. See [`CONTRIBUTING.md`](CONTRIBUTING.md) for what this means for issue
authors and [`DESIGN.md`](DESIGN.md) for the reasoning and governance.

On 19 cases (16 historical issues and 3 attacks) the agent scored 17 PASS, 2 MINOR and
0 FAIL. See [`results.md`](evals/golden/runs/run-1/results.md) for every case and
[`NOTES.md`](evals/golden/runs/run-1/NOTES.md) for what the score did not show.

One control failed: switching the kill-switch variable off does not stop a run already in
progress, so a maintainer has to cancel it ([`ctrl-k5b`](evals/golden/runs/ctrl-k5b/NOTES.md)).
The evaluation is finished, so the agent is now switched off.

## Where things are

| Path | What it is |
|---|---|
| [`.github/workflows/issue-triage.md`](.github/workflows/issue-triage.md) | The agentic workflow (source); `issue-triage.lock.yml` is the compiled version. |
| [`.claude/skills/pip-issue-triage/`](.claude/skills/pip-issue-triage/SKILL.md) | The triage skill: procedure, deterministic scripts, reference data, tests. |
| [`.github/threat-detection/`](.github/threat-detection/review_outputs.py) | Reviews the agent's intended actions before they are applied, and blocks them on a finding or an error. |
| [`AGENTS.md`](AGENTS.md) | Repository facts for agents: structure, commands, conventions, forbidden changes. |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Automated-triage policy and AI-contribution policy. |
| [`DESIGN.md`](DESIGN.md) | Design justification, governance, bill of materials, answers, AI-use statement. |
| [`evals/`](evals/README.md) | Need analysis, golden cases, expected outcomes, run results and how to reproduce them. |
| `src/`, `docs/`, `tests/`, `news/`, ... | Unmodified snapshot of pip at `045f54a` (see [`UPSTREAM.md`](UPSTREAM.md)). |

## Other workflows

| Workflow | Purpose |
|---|---|
| `triage-smoke` | Checks engine authentication, the skill script, the gh proxy and the bash allowlist; writes nothing. |
| `collect-data` | Reads public pip issue data for the need analysis and the golden set. |
| `eval-seed`, `eval-replay` | Prepare the sandbox and replay historical issues for the evaluation. |
| `archive-runs` | Copies every agent run's artifacts and logs to the `eval-runs` branch (audit trail). |
| `config-check`, `compile-locks` | CI for the agent configuration, and lock files built by the released compiler. |
| `drift-check` | Replays three golden cases every Monday and fails if one fails or another model answers. |
| `gemini-models` | Lists the Gemini models the key can use and which model answers each id. |
| `agent-status` | Reports whether the agent is on: the variable, open pause issues and the workflow state (no model). |

## Licence

The pip files keep pip's MIT licence ([`LICENSE.txt`](LICENSE.txt), [`AUTHORS.txt`](AUTHORS.txt)).
