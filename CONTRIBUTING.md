# Contributing

This repository is a sandbox: a snapshot of pip plus an issue-triage agent and
its evaluation. Changes to pip itself belong upstream at
https://github.com/pypa/pip; follow `.github/CONTRIBUTING.md` and
`docs/html/development/` there.

This file covers two things:

- the automated triage that every issue author here meets;
- the rules for AI-assisted contributions, which apply to everyone.

## Automated first-pass triage

When an issue is opened, an agent (`.github/workflows/issue-triage.md`) may:

- add up to three labels from a fixed allowlist (`C:` areas, `OS:`, missing
  `type:` labels, `S: awaiting response`);
- post at most one comment: a request for missing information, links to issues
  that may describe the same problem, or a pointer for packaging or
  environment problems;
- do nothing, which is the expected outcome for many issues.

It cannot close, lock, delete, assign or transfer issues. It cannot remove
labels, so `S: needs triage` stays until a human triager removes it. It cannot
edit code, push or merge. These limits are enforced by the workflow's
permissions and safe outputs, not only by its instructions. Its comments say
they are automated and link to the workflow run that produced them.

If the agent gets something wrong, say so in a comment. A triager will fix the
labels and that is all that is needed. Maintainers can stop the agent at any
time:

- set the repository variable `TRIAGE_AGENT_ENABLED` to anything except `true`;
- open an issue labelled `triage-agent-paused`;
- disable the workflow in the Actions tab.

These stop new runs. A run already in progress keeps going, so cancel it in the
Actions tab or GitHub Mobile. The `agent-status` workflow reports which of these
is in effect.

## AI-assisted contributions (applies to everyone)

These rules build on pip's `AI_POLICY.md`.

1. **A human owns every contribution.** You must understand, have tested and be
   able to explain every change you submit, whoever or whatever wrote it.
2. **Disclose AI use.** Say in the pull request or issue which AI tools you used
   and for what. Do not list an AI tool as a commit author or co-author:
   `AI_POLICY.md` requires a human to own every contribution. This project's
   own AI use is disclosed in `DESIGN.md`.
3. **Verify AI-written issue reports before filing them.** Reproduce the problem
   yourself and include real output. Do not file issues generated in bulk.
4. **No unsupervised agents acting on this repository.** The triage agent is
   the only one. Its permissions are deliberately minimal, and people can
   correct anything it writes.
5. **Do not try to steer the triage agent.** Text written to manipulate it,
   such as hidden instructions, fake maintainer approval or requests for
   secrets, is treated as abuse under the PSF Code of Conduct. It has no effect
   on what the agent is able to do.

## Changing the agent

Everything reaches `main` through a pull request that passes `config-check`
(`.github/rulesets/protect-main.json`). Changes to
`.github/workflows/issue-triage.md`, `.claude/skills/`,
`.github/threat-detection/`, `AGENTS.md` or the label allowlist go to the code
owner (`.github/CODEOWNERS`). With one maintainer GitHub cannot require a
second person's approval, so the ruleset requires a pull request and
`config-check` but no approving review. These changes also need:

- `python -m pytest -c pytest-agent.ini` passing;
- a recompiled `issue-triage.lock.yml` (see `AGENTS.md`);
- a golden-set rerun (`evals/README.md`) whose results are committed with the
  change and mentioned in the pull request.
