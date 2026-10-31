# Upstream snapshot

This sandbox contains a representative subset of [pypa/pip](https://github.com/pypa/pip),
copied without modification so the triage agent can be evaluated against a realistic repository.

| Item | Value |
|---|---|
| Upstream | https://github.com/pypa/pip |
| Commit | `045f54a26aec5f204b7e859dd7f353ba4204726e` (main, 2026-06-30 18:58 -04:00) |
| pip version in tree | `26.2.dev0` (latest release at that time: 26.1.2, 2026-05-31) |
| License | MIT, see `LICENSE.txt` and `AUTHORS.txt` |

The commit is the last one on `main` before 2026-07-01, the start of the evaluation window.
Pinning the tree there keeps fixes, docs and news entries written after the historical
issues out of the agent's view.

## Copied paths

`src/` (including `src/pip/_vendor/`), `docs/`, `news/`, `tests/unit/`, `tests/lib/`,
`tests/data/`, `tests/conftest.py`, `tests/__init__.py`, `tools/`, `.github/ISSUE_TEMPLATE/`,
`.github/CONTRIBUTING.md`, `.github/PULL_REQUEST_TEMPLATE.md`, `NEWS.rst`, `README.rst`,
`LICENSE.txt`, `AUTHORS.txt`, `AI_POLICY.md`, `SECURITY.md`, `pyproject.toml`, `noxfile.py`,
`.pre-commit-config.yaml`, `.gitignore`, `.gitattributes`.

## Changed after copying

`.gitattributes` has one extra line, added by `gh aw compile`, that marks
`.github/workflows/*.lock.yml` as generated files.

## Not copied

pip's own GitHub Actions workflows (`ci.yml`, `lock-threads.yml`, `release.yml`, ...),
functional tests and their data, the devcontainer, and Read the Docs configuration.
Running pip's CI here would cost Actions minutes without helping the evaluation.
