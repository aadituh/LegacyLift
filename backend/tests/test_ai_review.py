"""AI review: the prompt, a mocked Gemini call, and the project route."""

import json
import urllib.error
import urllib.request
from unittest.mock import patch

from legacylift.cobol.ai_review import (
    GEMINI_MODEL,
    ProgramFindings,
    _parse_findings,
    build_prompt,
    drop_unsafe_suggestions,
    request_gemini_review,
    send_gemini_review,
)
from legacylift.errors import AIReviewError
from legacylift.models import LineFinding

from helpers import HELLO, make_client


def test_prompt_includes_cobol_python_and_review_notes():
    prompt = build_prompt("DISPLAY 1.", "print(1)\n", ["Line 1: DISPLAY 1"])
    assert "1|DISPLAY 1." in prompt
    assert "1|print(1)" in prompt
    assert "- Line 1: DISPLAY 1" in prompt
    assert "Review notes:" in prompt
    assert "suggestion is the Python that should replace python_lines" in prompt
    assert "omit suggestion" in prompt


def test_request_parses_mocked_gemini_json():
    review = {
        "matches": [{"cobol_lines": [9], "python_lines": [4], "detail": "DISPLAY prints."}],
        "concerns": [
            {"cobol_lines": [11], "python_lines": [], "detail": "PERFORM was not proven."}
        ],
    }
    body = json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps(review)}]}}]})

    class FakeResponse:
        def read(self):
            return body.encode()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout):
        assert request.full_url.endswith(f"{GEMINI_MODEL}:generateContent")
        assert "secret-key" not in request.full_url
        assert request.get_header("X-goog-api-key") == "secret-key"
        sent = json.loads(request.data.decode())
        assert "COBOL" in sent["contents"][0]["parts"][0]["text"]
        concern = sent["generationConfig"]["responseSchema"]["properties"]["concerns"]["items"]
        assert concern["properties"]["suggestion"] == {"type": "STRING"}
        assert "suggestion" not in concern["required"]
        assert timeout == 5
        return FakeResponse()

    with patch.object(urllib.request, "urlopen", fake_urlopen):
        parsed = request_gemini_review("COBOL:\n1|DISPLAY 1.", api_key="secret-key", timeout=5)

    assert parsed.matches[0].cobol_lines == [9]
    assert parsed.concerns[0].python_lines == []
    assert parsed.concerns[0].detail == "PERFORM was not proven."


def test_send_reports_gemini_usage_and_a_retried_503(monkeypatch):
    review = {"matches": [], "concerns": []}
    body = json.dumps(
        {
            "candidates": [{"content": {"parts": [{"text": json.dumps(review)}]}}],
            "usageMetadata": {
                "promptTokenCount": 1200,
                "candidatesTokenCount": 80,
                "totalTokenCount": 1310,
                "trafficType": "ON_DEMAND",
            },
        }
    )
    calls = []

    class FakeResponse:
        def read(self):
            return body.encode()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout):
        calls.append(request)
        if len(calls) == 1:
            raise urllib.error.HTTPError(request.full_url, 503, "busy", {}, None)
        return FakeResponse()

    monkeypatch.setattr("legacylift.cobol.ai_review.time.sleep", lambda seconds: None)
    with patch.object(urllib.request, "urlopen", fake_urlopen):
        sent = send_gemini_review("prompt", api_key="secret-key", timeout=5)

    assert (sent.prompt_tokens, sent.completion_tokens, sent.total_tokens) == (1200, 80, 1310)
    assert sent.attempts == 2
    assert sent.findings.concerns == []


def test_parse_findings_accepts_a_wrapped_review_and_string_items():
    text = '{"result": {"concerns": ["The interest math is missing."], "matches": []}}'
    parsed = _parse_findings(text)
    assert parsed.concerns[0].detail == "The interest math is missing."
    assert parsed.concerns[0].cobol_lines == []
    assert parsed.concerns[0].suggestion is None


def test_parse_findings_keeps_a_suggestion_and_leaves_one_off():
    text = (
        '{"matches":[],"concerns":['
        '{"cobol_lines":[11],"python_lines":[4],"detail":"Add the fee.",'
        '"suggestion":" total += fee "},'
        '{"cobol_lines":[12],"python_lines":[5],"detail":"No safe fix."},'
        '{"cobol_lines":[13],"python_lines":[6],"detail":"Blank replacement.",'
        '"replacement":"   "}'
        "]}"
    )
    parsed = _parse_findings(text)
    with_fix, without_fix, blank = parsed.concerns
    assert (with_fix.cobol_lines, with_fix.python_lines, with_fix.detail) == (
        [11],
        [4],
        "Add the fee.",
    )
    assert with_fix.suggestion == "total += fee"
    assert without_fix.detail == "No safe fix."
    assert without_fix.suggestion is None
    assert blank.suggestion is None


def test_parse_findings_drops_non_numeric_line_labels():
    text = (
        '{"matches":[{"cobol_lines":["DISPLAY"],"python_lines":["12"],'
        '"detail":"DISPLAY prints."}],"concerns":[]}'
    )
    parsed = _parse_findings(text)
    assert parsed.matches[0].cobol_lines == []
    assert parsed.matches[0].python_lines == [12]
    assert parsed.matches[0].detail == "DISPLAY prints."


def test_request_turns_a_timeout_into_an_api_error():
    def fake_urlopen(request, timeout):
        raise TimeoutError

    with patch.object(urllib.request, "urlopen", fake_urlopen):
        try:
            request_gemini_review("prompt", api_key="secret-key", timeout=1)
        except AIReviewError as error:
            assert error.status_code == 502
            assert str(error) == "The AI review timed out."
        else:
            raise AssertionError("expected AIReviewError")


def test_request_rejects_a_non_json_review():
    body = json.dumps({"candidates": [{"content": {"parts": [{"text": "not json"}]}}]})

    class FakeResponse:
        def read(self):
            return body.encode()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    with patch.object(urllib.request, "urlopen", lambda *args, **kwargs: FakeResponse()):
        try:
            request_gemini_review("prompt", api_key="secret-key", timeout=1)
        except AIReviewError as error:
            assert "expected JSON" in str(error)
        else:
            raise AssertionError("expected AIReviewError")


def test_sample_program_route_returns_matches_concerns_and_lines(tmp_path, monkeypatch):
    client = make_client(tmp_path, gemini_api_key="test-key", gemini_timeout_seconds=5)
    demo = client.post("/api/projects/demo").json()
    project = f"/api/projects/{demo['id']}"
    assert client.post(f"{project}/convert").status_code == 200

    def fake(prompt, *, api_key, timeout):
        assert "PROGRAM-ID." in prompt
        assert "Review notes:" in prompt
        assert "Python:" in prompt
        assert api_key == "test-key"
        assert timeout == 5
        return ProgramFindings(
            matches=[
                LineFinding(cobol_lines=[28], python_lines=[12], detail="DISPLAY maps to print.")
            ],
            concerns=[
                LineFinding(cobol_lines=[36], python_lines=[20], detail="Check the amount due.")
            ],
        )

    monkeypatch.setattr("legacylift.services.projects.request_gemini_review", fake)
    response = client.post(f"{project}/ai-review")
    assert response.status_code == 200
    body = response.json()
    assert body["model"] == GEMINI_MODEL
    assert body["status"] == "concerns"
    assert "test-key" not in response.text
    file_review = body["files"][0]
    assert (file_review["source_name"], file_review["python_name"]) == (
        "BANKMAIN.cbl",
        "BANKMAIN.py",
    )
    assert file_review["matches"] == [
        {
            "cobol_lines": [28],
            "python_lines": [12],
            "detail": "DISPLAY maps to print.",
            "suggestion": None,
        }
    ]
    assert file_review["concerns"] == [
        {
            "cobol_lines": [36],
            "python_lines": [20],
            "detail": "Check the amount due.",
            "suggestion": None,
        }
    ]
    saved = client.get(f"{project}/runs/{body['run_id']}").json()
    assert saved["kind"] == "ai_review"
    assert saved["reviews"] == body["files"]


def test_drop_unsafe_suggestions_keeps_an_in_range_fix():
    findings = ProgramFindings(
        matches=[],
        concerns=[
            LineFinding(
                cobol_lines=[1],
                python_lines=[1],
                detail="Print it.",
                suggestion="print(1)",
            ),
            LineFinding(
                cobol_lines=[2],
                python_lines=[9],
                detail="Past the end.",
                suggestion="print(9)",
            ),
            LineFinding(
                cobol_lines=[3],
                python_lines=[],
                detail="No line.",
                suggestion="print(0)",
            ),
        ],
    )
    kept = drop_unsafe_suggestions(findings, "print(1)\nprint(2)\n")
    assert kept.concerns[0].suggestion == "print(1)"
    assert kept.concerns[1].suggestion is None
    assert kept.concerns[1].detail == "Past the end."
    assert kept.concerns[2].suggestion is None
    assert findings.concerns[1].suggestion == "print(9)"


def test_review_drops_a_suggestion_outside_the_python_file(tmp_path, monkeypatch):
    client = make_client(tmp_path, gemini_api_key="test-key")
    created = client.post("/api/projects", json={"name": "Hello"}).json()
    project = f"/api/projects/{created['id']}"
    client.post(f"{project}/files", files=[("files", ("hello.cbl", HELLO))])
    converted = client.post(f"{project}/convert").json()
    original = converted["files"][0]["python"]

    monkeypatch.setattr(
        "legacylift.services.projects.request_gemini_review",
        lambda *args, **kwargs: ProgramFindings(
            matches=[],
            concerns=[
                LineFinding(
                    cobol_lines=[9],
                    python_lines=[1],
                    detail="Use the first line.",
                    suggestion="print('kept')",
                ),
                LineFinding(
                    cobol_lines=[10],
                    python_lines=[10_000],
                    detail="That line is not in the file.",
                    suggestion="print('dropped')",
                ),
            ],
        ),
    )
    concerns = client.post(f"{project}/ai-review").json()["files"][0]["concerns"]
    assert concerns[0]["suggestion"] == "print('kept')"
    assert concerns[1]["suggestion"] is None
    assert concerns[1]["detail"] == "That line is not in the file."
    saved = client.get(f"{project}/runs/{converted['run_id']}").json()
    assert saved["files"][0]["python"] == original


def test_review_drops_non_contiguous_line_suggestion(tmp_path, monkeypatch):
    client = make_client(tmp_path, gemini_api_key="test-key")
    created = client.post("/api/projects", json={"name": "Hello"}).json()
    project = f"/api/projects/{created['id']}"
    client.post(f"{project}/files", files=[("files", ("hello.cbl", HELLO))])
    client.post(f"{project}/convert")

    monkeypatch.setattr(
        "legacylift.services.projects.request_gemini_review",
        lambda *args, **kwargs: ProgramFindings(
            matches=[],
            concerns=[
                LineFinding(
                    cobol_lines=[9],
                    python_lines=[1, 3],
                    detail="Spans a gap.",
                    suggestion="print('nope')",
                )
            ],
        ),
    )
    concerns = client.post(f"{project}/ai-review").json()["files"][0]["concerns"]
    assert concerns[0]["suggestion"] is None
    assert concerns[0]["detail"] == "Spans a gap."


def test_clear_review_when_the_model_reports_no_concerns(tmp_path, monkeypatch):
    client = make_client(tmp_path, gemini_api_key="test-key")
    created = client.post("/api/projects", json={"name": "Hello"}).json()
    project = f"/api/projects/{created['id']}"
    client.post(f"{project}/files", files=[("files", ("hello.cbl", HELLO))])
    client.post(f"{project}/convert")
    monkeypatch.setattr(
        "legacylift.services.projects.request_gemini_review",
        lambda *args, **kwargs: ProgramFindings(
            matches=[LineFinding(cobol_lines=[9], python_lines=[3], detail="DISPLAY prints.")],
            concerns=[],
        ),
    )
    assert client.post(f"{project}/ai-review").json()["status"] == "clear"


def test_missing_api_key_does_not_call_the_model(tmp_path, monkeypatch):
    client = make_client(tmp_path)
    created = client.post("/api/projects", json={"name": "Hello"}).json()
    project = f"/api/projects/{created['id']}"
    client.post(f"{project}/files", files=[("files", ("hello.cbl", HELLO))])
    client.post(f"{project}/convert")

    def fail(*args, **kwargs):
        raise AssertionError("the model must not be called without an API key")

    monkeypatch.setattr("legacylift.services.projects.request_gemini_review", fail)
    response = client.post(f"{project}/ai-review")
    assert (response.status_code, response.json()["detail"]) == (
        400,
        "Set LEGACYLIFT_GEMINI_API_KEY before requesting an AI review.",
    )


def test_groq_and_openrouter_do_not_ask_for_the_gemini_key(tmp_path, monkeypatch):
    client = make_client(tmp_path)
    created = client.post("/api/projects", json={"name": "Hello"}).json()
    project = f"/api/projects/{created['id']}"
    client.post(f"{project}/files", files=[("files", ("hello.cbl", HELLO))])
    client.post(f"{project}/convert")

    def fail(*args, **kwargs):
        raise AssertionError("the model must not be called without an API key")

    monkeypatch.setattr("legacylift.services.projects.request_gemini_review", fail)
    groq = client.post(f"{project}/ai-review?mode=groq")
    openrouter = client.post(f"{project}/ai-review?mode=openrouter")
    assert groq.status_code == 400
    assert groq.json()["detail"] == "Set LEGACYLIFT_GROQ_API_KEY before requesting an AI review."
    assert openrouter.status_code == 400
    assert (
        openrouter.json()["detail"]
        == "Set LEGACYLIFT_OPENROUTER_API_KEY before requesting an AI review."
    )


def test_gemini_http_error_is_502(tmp_path, monkeypatch):
    client = make_client(tmp_path, gemini_api_key="test-key")
    created = client.post("/api/projects", json={"name": "Hello"}).json()
    project = f"/api/projects/{created['id']}"
    client.post(f"{project}/files", files=[("files", ("hello.cbl", HELLO))])
    client.post(f"{project}/convert")

    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 400, "bad", hdrs=None, fp=None)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    response = client.post(f"{project}/ai-review")
    assert (response.status_code, response.json()["detail"]) == (
        502,
        "Gemini rejected the AI review request.",
    )


def test_auditrpt_string_todo_gets_executable_suggestion(tmp_path, monkeypatch):
    from pathlib import Path

    from legacylift.cobol.converter import run_and_verify_python

    client = make_client(tmp_path, gemini_api_key="test-key")
    created = client.post("/api/projects/demo").json()
    project = f"/api/projects/{created['id']}"
    converted = client.post(f"{project}/convert").json()
    auditrpt = next(f for f in converted["files"] if f["source_name"] == "AUDITRPT.cbl")
    assert len(auditrpt["notes"]) == 1

    # Simulate a model returning a broken `.value` suggestion on AUDITRPT and clean elsewhere.
    def fake_review(prompt, *, api_key, timeout):
        if "AUDITRPT" in prompt:
            return ProgramFindings(
                matches=[],
                concerns=[
                    LineFinding(
                        cobol_lines=[18],
                        python_lines=[14, 15],
                        detail="STRING statement was left as a TODO.",
                        suggestion='ws_title = cobol_text(ws_a.value + " - " + ws_b.value, 25)\n    print(ws_title)',
                    )
                ],
            )
        return ProgramFindings(matches=[], concerns=[])

    monkeypatch.setattr("legacylift.services.projects.request_gemini_review", fake_review)
    reviewed = client.post(f"{project}/ai-review").json()
    auditrpt_review = next(f for f in reviewed["files"] if f["source_name"] == "AUDITRPT.cbl")
    concern = auditrpt_review["concerns"][0]
    assert concern["python_lines"] == [14]
    assert concern["suggestion"] == "ws_title = cobol_text(ws_a + ' - ' + ws_b, 25)"

    approved = client.post(
        f"{project}/review-decisions",
        json={
            "decisions": [
                {
                    "python_name": "AUDITRPT.py",
                    "python_lines": concern["python_lines"],
                    "decision": "approve",
                }
            ]
        },
    ).json()
    updated = next(f for f in approved["files"] if f["python_name"] == "AUDITRPT.py")
    assert updated["notes"] == []
    assert updated["status"] == "draft"
    expected_out = (
        Path(__file__).resolve().parent / "data" / "recorded" / "AUDITRPT.out"
    ).read_text(encoding="utf-8")
    result = run_and_verify_python(updated["python"], expected_out)
    assert result.passed is True, result.error


def test_review_drops_noop_identical_suggestions(tmp_path, monkeypatch):
    client = make_client(tmp_path, gemini_api_key="test-key")
    created = client.post("/api/projects", json={"name": "Noop"}).json()
    project = f"/api/projects/{created['id']}"
    client.post(f"{project}/files", files=[("files", ("hello.cbl", HELLO))])
    converted = client.post(f"{project}/convert").json()
    lines = converted["files"][0]["python"].splitlines()
    target_idx = next(i + 1 for i, line in enumerate(lines) if "print(" in line)
    unchanged = lines[target_idx - 1].strip()

    monkeypatch.setattr(
        "legacylift.services.projects.request_gemini_review",
        lambda *args, **kwargs: ProgramFindings(
            matches=[],
            concerns=[
                LineFinding(
                    cobol_lines=[9],
                    python_lines=[target_idx],
                    detail="Already identical.",
                    suggestion=unchanged,
                )
            ],
        ),
    )
    concerns = client.post(f"{project}/ai-review").json()["files"][0]["concerns"]
    assert concerns[0]["detail"] == "Already identical."
    assert concerns[0]["suggestion"] is None
