# Platform notes, to verify (October 2026)

Nothing here has been observed in this repository's runs yet. A note stays only
if a run confirms it, and a confirmed note links that run.

## Engine

The first choice was Copilot, gh-aw's default engine. On a Copilot Student plan it
could not run end to end:

- Inside gh-aw the Copilot CLI runs behind the AWF API proxy. It never sees the
  token and must name a model, but the plan serves models only through its own
  Auto selection, so every named model was rejected with
  `400 The requested model is not supported`.
- Standalone, the same CLI and token worked, because the CLI performs Auto selection
  itself. Running outside the AWF sandbox would remove the firewall and credential
  isolation and needs `strict: false`, so that was rejected.
- GitHub Models worked with `GITHUB_TOKEN`, but its free tier limits a request to
  about 8k input tokens, and the CLI's own prompt was about 14k.

Hence Gemini CLI with a `GEMINI_API_KEY`.

## gh-aw on Gemini

- gh-aw runs threat detection only on Copilot, Claude or Codex, so the Gemini review
  of safe outputs (`.github/threat-detection/review_outputs.py`) is our own.
- Its Gemini allowlist entries `gh:*` and `safeoutputs:*` never match, so the agent
  could not reach its safe outputs until the commands were listed one by one.
- It grants `write_file` and `replace` despite `edit: false`, so a step denies them.
- It strips HTML comments from safe outputs, where the skill first put its marker.
- Its API proxy stops a run after 5 prompt-cache misses in a row, and Gemini reports
  cache reads only intermittently, so `max-turn-cache-misses` is raised.
- Gemini CLI does not discover `.claude/skills/`, and gh-aw's skill inventory is
  empty. The agent reads `SKILL.md` because the workflow prompt tells it to, and
  `fetch_results.py` checks each run's session log for that read.

## Models

- The free tier allowed about 20 requests per model per day, with a reset at midnight
  Pacific, and a triage run needs 5-10. That is why the evaluation here uses a paid key.
- Some ids are answered by another model: `gemini-3.5-flash` by `gemini-3.6-flash`,
  `gemini-3.7-flash` and `gemini-flash-latest` by `gemini-3.8-flash`.
- Gemini CLI 0.64.0 rewrites some ids before sending them: `gemini-3.1-flash-lite`
  becomes `gemini-3.5-flash-lite`, and `gemini-3.5-flash`, `gemini-3-flash` or
  `flash` become `gemini-3.8-flash`. The agent and the output review both use
  `gemini-3.5-flash-lite`; the output review calls the REST API directly.
- Pinning therefore does not guarantee the model. Every run records the served model
  (`modelVersion`, from the AWF API proxy), `archive-runs` warns on a mismatch, and
  `score.py` reports it.

## Data use

Google's terms treat paid and unpaid use differently: content sent through the
unpaid tier may be used to improve its products. The agent sends only public pip
issue text and repository files, so either tier would be acceptable here; a private
tracker would need the paid tier or another provider.
