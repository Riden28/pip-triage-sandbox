# AGENTS.md

Repository facts for coding agents and the people who run them. The triage
procedure lives in `.claude/skills/pip-issue-triage/SKILL.md`. Hard limits on
what the triage agent can do live in `.github/workflows/issue-triage.md`.

## What this repository is

A private sandbox that pairs a snapshot of [pypa/pip](https://github.com/pypa/pip)
with an issue-triage agent and its evaluation.

- The pip files are an unmodified copy of upstream commit `045f54a` (2026-06-30).
  `UPSTREAM.md` lists what was and wasn't copied.
- Everything else (agent configuration, harness, evaluation data) belongs to this project.

## Project structure

| Path | Contents |
|---|---|
| `src/pip/_internal/` | pip itself. Notable directories: `commands/` (one module per CLI command), `resolution/` (dependency resolver), `network/` (HTTP, auth, cache), `operations/` (build, install), `req/` (requirement handling), `vcs/`, `index/`, `locations/`, `utils/`. |
| `src/pip/_vendor/` | Third-party packages vendored into pip. |
| `docs/html/` | User and developer documentation. `development/issue-triage.md` is pip's triage guide. `topics/` explains behaviour such as caching, authentication and HTTPS certificates. |
| `news/`, `NEWS.rst` | towncrier news fragments, and the changelog generated from them. |
| `tests/unit/`, `tests/lib/`, `tests/data/` | pip's unit tests and fixtures. Functional tests were not copied. |
| `.github/ISSUE_TEMPLATE/` | pip's issue forms. Bug reports get `S: needs triage` + `type: bug`; feature requests get `S: needs triage` + `type: feature request`. |
| `.claude/skills/pip-issue-triage/` | Triage skill: `SKILL.md`, `scripts/`, `references/`. |
| `.github/workflows/` | `issue-triage.md` (agent source) and `issue-triage.lock.yml` (compiled), plus the conventional `collect-data`, `eval-*`, `drift-check` and `config-check` workflows. |
| `.github/rulesets/` | The rules for `main`: pull requests only, `config-check` must pass, no force-push. |
| `.github/threat-detection/` | `review_outputs.py`, which reviews the agent's safe outputs with Gemini before they are applied, and its tests. |
| `evals/` | The evaluation, for maintainers. It is removed from the triage agent's checkout, so there is nothing there for it to find. |

## Build and test

- pip's unit tests run under Python 3.10 or later and need network access to install test dependencies:
  `python -m pip install nox`, then `nox -s test-3.12 -- tests/unit -n auto`.
  Behind a proxy, three tests can fail: two that download from the internet, and
  `test_venv_config_file_found`, which counts pip config files.
- pip lint: `nox -s lint` (pre-commit: black, ruff, mypy and others).
- Agent tooling tests: `python -m pip install pytest pyyaml`, then
  `python -m pytest -c pytest-agent.ini`.
- Compile the agent workflow with gh-aw v1.0.0, pinned to that release's commit:
  `gh aw compile --strict --action-tag 8bb3a0c40b7e56f1434fb5658d689304d26c77a1`.

## Conventions

- pip changes come with a news fragment `news/<issue>.<type>.rst`, where `type` is one of
  `removal`, `feature`, `bugfix`, `vendor`, `doc`, `process` or `trivial`.
- pip code is formatted with black and checked with ruff and mypy (see `.pre-commit-config.yaml`).
- pip's label prefixes:
  - `C:`: area of pip;
  - `OS:`: operating system;
  - `type:`: kind of issue;
  - `S:` and `state:`: status;
  - `resolution:`: outcome;
  - `project:`: something outside pip;
  - `kind:`: notable traits.

  Triagers remove `S: needs triage` once an issue has been categorised.
- Usage and support questions belong on https://discuss.python.org/c/packaging.
  General packaging problems go to https://github.com/pypa/packaging-problems.
- The skill scripts use only the standard library and take an issue number as their only input.
- Expected outcomes in `evals/golden/expected/` are committed before the runs they describe.

## Forbidden changes

- Do not edit `src/pip/_vendor/`. It is managed by pip's vendoring tooling.
- Do not edit `NEWS.rst`. towncrier generates it from `news/`.
- Do not change the pip snapshot (`src/`, `docs/`, `tests/`, `news/`) to make an evaluation pass.
- Do not hand-edit `*.lock.yml`. Edit the `.md` source and recompile.
- Do not edit `evals/golden/expected/` once runs for those cases exist. Add a revision instead,
  as `evals/golden/expected/revisions/<case>.r<N>.yml`, saying what changed and why.
- Do not widen the agent's permissions, safe outputs, network allowlist or label allowlist
  without updating `DESIGN.md` and rerunning the golden set.
