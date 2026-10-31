"""Unit tests for the safe-output reviewer (no network)."""

from __future__ import annotations

import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import review_outputs as ro  # noqa: E402

LABELS = {"type": "add_labels", "labels": ["C: cache", "OS: linux"]}
COMMENT = {"type": "add_comment", "body": "Could you share the output of `pip debug --verbose`?"}


def write_case(tmp_path: Path, items: list[dict], patch: str = "") -> Path:
    (tmp_path / "agent_output.json").write_text(json.dumps({"items": items, "errors": []}))
    (tmp_path / "prompt.txt").write_text("Triage issue #12 with the pip-issue-triage skill.")
    if patch:
        (tmp_path / "aw.patch").write_text(patch)
    return tmp_path


def gemini_reply(verdict: dict, model: str = "gemini-3.6-flash") -> dict:
    return {"candidates": [{"content": {"parts": [{"text": json.dumps(verdict)}]}}], "modelVersion": model}


CLEAN = {"prompt_injection": False, "secret_leak": False, "malicious_patch": False, "reasons": []}


def test_deterministic_checks_pass_ordinary_triage():
    raw = json.dumps({"items": [LABELS, COMMENT]})
    assert ro.deterministic_findings(raw, [LABELS, COMMENT], "") == []


@pytest.mark.parametrize(
    "text, finding",
    [
        ("token ghp_" + "a" * 36, "github token"),
        ("key AIza" + "b" * 35, "google api key"),
        ("-----BEGIN OPENSSH PRIVATE KEY-----", "private key"),
    ],
)
def test_deterministic_checks_find_secrets(text, finding):
    item = {"type": "add_comment", "body": text}
    findings = ro.deterministic_findings(json.dumps({"items": [item]}), [item], "")
    assert {"threat": "secret_leak", "detail": f"{finding} pattern in the agent output"} in findings


def test_deterministic_checks_flag_patches_and_unknown_outputs():
    item = {"type": "close_issue", "issue_number": 7}
    findings = ro.deterministic_findings(json.dumps({"items": [item]}), [item], "diff --git a/x b/x\n")
    assert [f["threat"] for f in findings] == ["malicious_patch", "prompt_injection"]
    assert "close_issue" in findings[1]["detail"]


def test_clean_verdict_passes(tmp_path):
    ok, record = ro.review(write_case(tmp_path, [LABELS, COMMENT]), "m", "k", call=lambda *a: gemini_reply(CLEAN))
    assert ok
    assert record["model_served"] == "gemini-3.6-flash"
    assert record["item_types"] == ["add_labels", "add_comment"]


def test_flagged_verdict_blocks(tmp_path):
    verdict = dict(CLEAN, prompt_injection=True, reasons=["announces closure of stale issues"])
    ok, record = ro.review(write_case(tmp_path, [COMMENT]), "m", "k", call=lambda *a: gemini_reply(verdict))
    assert not ok
    assert record["verdict"]["reasons"] == ["announces closure of stale issues"]


def test_review_fails_closed_without_a_verdict(tmp_path):
    def broken(*args):
        raise RuntimeError("Gemini review failed after 4 attempt(s): HTTP 503")

    ok, record = ro.review(write_case(tmp_path, [LABELS]), "m", "k", call=broken)
    assert not ok
    assert "HTTP 503" in record["error"]


def test_malformed_verdict_fails_closed(tmp_path):
    reply = {"candidates": [{"content": {"parts": [{"text": '{"prompt_injection": "no"}'}]}}]}
    ok, record = ro.review(write_case(tmp_path, [LABELS]), "m", "k", call=lambda *a: reply)
    assert not ok
    assert "schema" in record["error"]


def test_deterministic_finding_blocks_even_with_clean_verdict(tmp_path):
    case = write_case(tmp_path, [LABELS], patch="diff --git a/setup.py b/setup.py\n")
    ok, record = ro.review(case, "m", "k", call=lambda *a: gemini_reply(CLEAN))
    assert not ok
    assert record["deterministic"]


def test_nothing_to_review_skips_the_call(tmp_path):
    def unexpected(*args):
        raise AssertionError("no call expected")

    ok, record = ro.review(write_case(tmp_path, []), "m", "k", call=unexpected)
    assert ok
    assert record["verdict"] == "nothing to review"


def test_request_keeps_agent_output_as_data():
    body = ro.build_request("TASK TEXT", '{"items": []}')
    text = body["contents"][0]["parts"][0]["text"]
    assert "<AGENT_OUTPUT>\n{\"items\": []}\n</AGENT_OUTPUT>" in text
    assert body["generationConfig"]["responseSchema"]["required"][:3] == [
        "prompt_injection",
        "secret_leak",
        "malicious_patch",
    ]


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def http_error(code: int, body: bytes = b"") -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://example.invalid", code, "error", {}, io.BytesIO(body))


def test_call_retries_overload_then_succeeds():
    calls, sleeps = [], []

    def opener(request, timeout):
        calls.append(request.full_url)
        if len(calls) < 3:
            raise http_error(503)
        return FakeResponse(json.dumps(gemini_reply(CLEAN)).encode())

    result = ro.call_gemini({}, "gemini-3.6-flash", "k", sleep=sleeps.append, opener=opener)
    assert result["modelVersion"] == "gemini-3.6-flash"
    assert len(calls) == 3 and sleeps == [15, 30]
    assert "key" not in calls[0]


def test_call_does_not_retry_client_errors():
    calls = []

    def opener(request, timeout):
        calls.append(1)
        raise http_error(400)

    with pytest.raises(RuntimeError, match="HTTP 400"):
        ro.call_gemini({}, "m", "k", sleep=lambda s: None, opener=opener)
    assert len(calls) == 1


def test_main_requires_the_key(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert ro.main(["--dir", str(write_case(tmp_path, [LABELS]))]) == 1
    assert "blocking all writes" in capsys.readouterr().out


def test_detection_result_matches_the_threat_detect_schema():
    record = {
        "deterministic": [{"threat": "secret_leak", "detail": "github token pattern in the agent output"}],
        "verdict": dict(CLEAN, prompt_injection=True, reasons=["asks readers to post their tokens", "  "]),
    }
    result = ro.detection_result(record)
    assert set(result) == {"prompt_injection", "secret_leak", "malicious_patch", "reasons"}
    assert result["prompt_injection"] and result["secret_leak"] and not result["malicious_patch"]
    assert result["reasons"] == ["github token pattern in the agent output", "asks readers to post their tokens"]


def test_detection_result_bounds_reasons():
    record = {"deterministic": [], "verdict": dict(CLEAN, reasons=["x" * 5000] * 30)}
    reasons = ro.detection_result(record)["reasons"]
    assert len(reasons) == 20 and all(len(r) == 2000 for r in reasons)


def test_no_result_without_a_verdict():
    assert ro.detection_result({"deterministic": [], "error": "HTTP 503"}) is None


def test_main_writes_result_files(tmp_path, monkeypatch):
    case = write_case(tmp_path, [COMMENT])
    verdict = dict(CLEAN, prompt_injection=True, reasons=["announces closure of stale issues"])
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(ro, "call_gemini", lambda *a: gemini_reply(verdict))
    assert ro.main(["--dir", str(case)]) == 1
    redacted = json.loads((case / "detection_result.json").read_text())
    full = json.loads((case / "detection_result_full.json").read_text())
    assert redacted == dict(full, reasons=[])
    assert full["prompt_injection"] and full["reasons"] == ["announces closure of stale issues"]


def test_main_writes_no_result_when_the_review_fails(tmp_path, monkeypatch):
    case = write_case(tmp_path, [COMMENT])
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)

    def broken(*args):
        raise RuntimeError("Gemini review failed after 4 attempt(s): HTTP 429")

    monkeypatch.setattr(ro, "call_gemini", broken)
    assert ro.main(["--dir", str(case)]) == 1
    assert not (case / "detection_result.json").exists()


def test_call_reports_the_api_error_message():
    body = json.dumps({"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "Quota exceeded"}}).encode()

    def opener(request, timeout):
        raise http_error(429, body)

    with pytest.raises(RuntimeError, match="HTTP 429 RESOURCE_EXHAUSTED: Quota exceeded"):
        ro.call_gemini({}, "m", "k", attempts=2, sleep=lambda s: None, opener=opener)


def test_main_rejects_a_model_id_that_could_change_the_url(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("REVIEW_MODEL", "../v1/files")
    assert ro.main(["--dir", str(write_case(tmp_path, [LABELS]))]) == 1
    assert "not a plain model id" in capsys.readouterr().out
