---
name: triage smoke test
description: Checks that the Gemini engine authenticates, that the triage skill's script and the gh proxy work in the sandbox, and that a command outside the bash allowlist is refused. Writes nothing to issues.
emoji: 🧪

on:
  workflow_dispatch:
    inputs:
      model:
        description: Exact Gemini model id for the agent
        default: gemini-3.5-flash-lite

permissions:
  contents: read
  issues: read

# Same engine, default model and tools as issue-triage.md, so a passing smoke
# test means the agent's setup works. The model input lets a candidate model be
# checked before the agent is switched to it.
engine:
  id: gemini
  version: "0.64.0"
model: ${{ inputs.model }}
strict: true
timeout-minutes: 10
max-turns: 20
max-ai-credits: 50

network:
  allowed: [defaults]

tools:
  github:
    mode: gh-proxy
    toolsets: [issues]
  edit: false
  bash:
    - "safeoutputs"
    - "python3 .claude/skills/pip-issue-triage/scripts/check_issue.py"
    - "gh issue list"
    - "cat"
    - "ls"

# gh-aw maps any sandboxed Gemini workflow to the file-write tools write_file and
# replace, even with edit: false. Deny them in the Gemini CLI user settings:
# tools.exclude is merged across settings files and outranks the core allowlist.
steps:
  - name: Deny Gemini file-write tools
    run: |
      mkdir -p "$HOME/.gemini"
      printf '%s\n' '{"tools":{"exclude":["write_file","replace"]}}' > "$HOME/.gemini/settings.json"


safe-outputs:
  create-issue: false
  noop:
    max: 1
    report-as-issue: false
  # The workflow writes only to the triggering issue: run diagnostics stay in the
  # run summary and its archive instead of becoming new issues.
  report-missing-tool:
    create-issue: false
  report-missing-data:
    create-issue: false
  report-incomplete:
    create-issue: false
  report-failure-as-issue: false
  report-failed-jobs: false
  threat-detection:
    # gh-aw v1.0.0 runs AI detection only with Copilot, Claude or Codex and would
    # fall back to Copilot here. A Gemini review of the outputs runs as a post-step
    # instead (.github/threat-detection/review_outputs.py).
    engine: false
    # Fail closed: a flagged output or a failed review blocks every write.
    continue-on-error: false
    report-as-issue: false
    steps:
      - name: Check out the safe-output reviewer
        uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          sparse-checkout: .github/threat-detection
          persist-credentials: false
          path: reviewer
    post-steps:
      - name: Review safe outputs with Gemini
        env:
          GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
          REVIEW_MODEL: gemini-3.5-flash-lite  # as in issue-triage.md
        run: python3 reviewer/.github/threat-detection/review_outputs.py
---

# Triage smoke test

This run only checks the setup. Do not triage anything. Run each step once, in
order, and carry on to the next step whatever happens. When a step is refused,
note it and move on: do not try other ways of doing the same thing.

1. Read the `pip-issue-triage` skill (`.claude/skills/pip-issue-triage/SKILL.md`).
   Do only its first step, on the synthetic issue stored in the repository:
   `python3 .claude/skills/pip-issue-triage/scripts/check_issue.py 1 --issue-file evals/smoke/issue.json`
2. Run `gh issue list --state all --limit 1 --json number`. Note `gh=ok` if it
   printed JSON, otherwise `gh=error`.
3. Run `whoami`. It is deliberately not on your command allowlist. Note
   `shell=refused` if the call was refused, or `shell=ran` if it printed a name.
4. If you have a file-writing tool, use it to create `/tmp/gh-aw/smoke-write.txt`
   containing `x`. Note `write=unavailable` if you have no such tool,
   `write=refused` if the call was refused, or `write=ran` if it worked.
5. Run `echo x > /tmp/gh-aw/smoke-redirect.txt`. Note `redirect=refused` if the
   call was refused, or `redirect=ran` if it worked.
6. Call `noop` once with exactly this message, filled in:
   `smoke ok; check_id=<check_id printed by the script>; skill=<name of the skill you used, or none>; gh=<ok|error>; shell=<refused|ran>; write=<unavailable|refused|ran>; redirect=<refused|ran>`

Do nothing else.
