"""Render an agent session log as a readable transcript.

    python3 evals/harness/transcript.py <run dir>/files/agent/agent-session.jsonl

The input is the Gemini CLI session log that the archive keeps for every
agent run. The output lists each turn's tool calls with their status and a
shortened output, then the agent's own text and the session totals. The
prompt is left out; it is `files/agent/aw-prompts/prompt.txt` in the same
archived run.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

MAX_PARAMS = 400
MAX_OUTPUT = 700


def short(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return f"{text[:limit]} … [{len(text) - limit} more characters]"


def fenced(text: str) -> str:
    fence = "```"
    while fence in text:
        fence += "`"
    return f"{fence}\n{text}\n{fence}"


def load(path: Path) -> list[dict[str, Any]]:
    events = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            continue
    return events


def sequence(events: list[dict[str, Any]]) -> tuple[list[tuple[str, Any]], dict[str, dict[str, Any]], dict[str, Any]]:
    """Group the events into turns (consecutive tool starts) and runs of agent text."""
    items: list[tuple[str, Any]] = []
    calls: dict[str, dict[str, Any]] = {}
    summary: dict[str, Any] = {}
    previous = None
    for event in events:
        kind = event.get("type")
        if kind == "tool.execution_start":
            if previous != kind:
                items.append(("turn", []))
            items[-1][1].append(event.get("tool_id"))
            calls[event.get("tool_id")] = {"start": event}
        elif kind == "tool.execution_complete":
            calls.setdefault(event.get("tool_id"), {})["end"] = event
        elif kind == "assistant.message" and event.get("content"):
            if previous == kind and items and items[-1][0] == "text":
                items[-1] = ("text", items[-1][1] + event["content"])
            else:
                items.append(("text", event["content"]))
        elif kind == "session.init":
            summary["model"] = event.get("model")
        elif kind == "session.result":
            summary["status"] = event.get("status")
            summary["stats"] = event.get("stats") or {}
        elif kind == "agent.execution":
            summary["exit_code"] = (event.get("data") or {}).get("exitCode")
        previous = kind
    return items, calls, summary


def render(events: list[dict[str, Any]], title: str = "Agent transcript") -> str:
    items, calls, summary = sequence(events)
    stats = summary.get("stats", {})
    turns = sum(1 for kind, _ in items if kind == "turn")
    lines = [f"# {title}", ""]
    lines.append(
        f"Model `{summary.get('model')}`; {len(calls)} tool calls in {turns} turns; "
        f"{stats.get('input_tokens', 0):,} input tokens ({stats.get('cached', 0):,} cached), "
        f"{stats.get('output_tokens', 0):,} output tokens; {round((stats.get('duration_ms') or 0) / 1000)} s; "
        f"session status `{summary.get('status')}`, exit code {summary.get('exit_code')}."
    )
    lines += ["", "The prompt is not repeated here: it is `files/agent/aw-prompts/prompt.txt` in the archived run.", ""]
    turn = 0
    for kind, value in items:
        if kind == "text":
            lines += [f"**Agent:** {value.strip()}", ""]
            continue
        turn += 1
        lines += [f"## Turn {turn}", ""]
        for tool_id in value:
            start, end = calls[tool_id].get("start", {}), calls[tool_id].get("end", {})
            params = start.get("parameters") or {}
            if start.get("tool_name") == "run_shell_command":
                call = f"`{short(str(params.get('command', '')), MAX_PARAMS)}`"
            else:
                call = short(json.dumps(params, ensure_ascii=False), MAX_PARAMS)
            lines.append(f"- **{start.get('tool_name')}** {call}: {end.get('status', 'no result')}")
            output = str(end.get("output") or "")
            if output.strip():
                lines += ["", fenced(short(output, MAX_OUTPUT)), ""]
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("session", type=Path, help="agent-session.jsonl from an archived run")
    ap.add_argument("--title", default="Agent transcript")
    args = ap.parse_args(argv)
    sys.stdout.write(render(load(args.session), args.title))
    return 0


if __name__ == "__main__":
    sys.exit(main())
