"""Tests for the transcript renderer (no network)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from transcript import render  # noqa: E402


def start(tool_id, name, **params):
    return {"type": "tool.execution_start", "tool_id": tool_id, "tool_name": name, "parameters": params}


def end(tool_id, status="success", output=""):
    return {"type": "tool.execution_complete", "tool_id": tool_id, "status": status, "output": output}


EVENTS = [
    {"type": "session.init", "model": "m-1"},
    {"type": "user.message", "content": "the whole prompt"},
    start("a", "read_file", file_path="SKILL.md"),
    start("b", "run_shell_command", command="python3 check_issue.py 7"),
    end("a"),
    end("b", output='{"check_id": "0123456789ab"}'),
    start("c", "run_shell_command", command="whoami"),
    end("c", status="error", output="Command rejected"),
    {"type": "assistant.message", "content": "Done, ", "delta": True},
    {"type": "assistant.message", "content": "noop.", "delta": True},
    {"type": "session.result", "status": "success", "stats": {"input_tokens": 1200, "cached": 800, "output_tokens": 30, "duration_ms": 4000}},
    {"type": "agent.execution", "data": {"exitCode": 0}},
]


def test_turns_are_consecutive_tool_starts():
    text = render(EVENTS, "G99")
    assert "3 tool calls in 2 turns" in text
    turn1, turn2 = text.split("## Turn 1")[1].split("## Turn 2")
    assert "SKILL.md" in turn1 and "check_issue.py 7" in turn1 and "0123456789ab" in turn1
    assert "`whoami`: error" in turn2 and "Command rejected" in turn2


def test_agent_text_is_joined_and_the_prompt_is_left_out():
    text = render(EVENTS, "G99")
    assert "**Agent:** Done, noop." in text
    assert "the whole prompt" not in text
    assert "1,200 input tokens (800 cached)" in text


def test_long_outputs_are_shortened_and_fences_are_not_broken():
    long_output = "```\n" + "x" * 5000
    text = render([start("a", "run_shell_command", command="cat f"), end("a", output=long_output)])
    assert "more characters]" in text
    assert "````\n```" in text  # a longer fence wraps output that contains one
