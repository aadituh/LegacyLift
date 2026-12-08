"""Ask Gemini whether generated Python preserves a COBOL program.

``build_prompt`` puts the COBOL, the Python, and the converter's review notes
in one request. ``request_gemini_review`` posts that prompt and returns
matches and concerns with the line numbers they refer to. The route and the
tests call these functions; tests replace ``request_gemini_review``.
``send_gemini_review`` is the same call that also returns the token counts
Gemini reported and how many attempts it took; the provider evaluation
(``legacylift.ai_review_eval``) uses it.

The model is Gemini 2.5 Flash: it follows a JSON schema and is fast enough
for a per-program review. The API key is passed in a header and is not written
into the prompt or the response.
"""

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import cast

from pydantic import BaseModel, ValidationError

from legacylift.errors import AIReviewError
from legacylift.models import LineFinding

GEMINI_MODEL = "gemini-3.5-flash-lite"
_GEMINI_URL = (
    f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
)


def _finding_schema() -> dict[str, object]:
    """JSON schema for one match or concern. Gemini uses these type names."""
    return {
        "type": "OBJECT",
        "properties": {
            "cobol_lines": {"type": "ARRAY", "items": {"type": "INTEGER"}},
            "python_lines": {"type": "ARRAY", "items": {"type": "INTEGER"}},
            "detail": {"type": "STRING"},
            "suggestion": {"type": "STRING"},
        },
        "required": ["cobol_lines", "python_lines", "detail"],
    }


# Field names match LineFinding. Inlined twice: Gemini's schema does not use $ref.
_RESPONSE_SCHEMA: dict[str, object] = {
    "type": "OBJECT",
    "properties": {
        "matches": {"type": "ARRAY", "items": _finding_schema()},
        "concerns": {"type": "ARRAY", "items": _finding_schema()},
    },
    "required": ["matches", "concerns"],
}


class ProgramFindings(BaseModel):
    """Matches and concerns for one program, before file names are attached."""

    matches: list[LineFinding]
    concerns: list[LineFinding]


@dataclass(frozen=True)
class GeminiReview:
    """One Gemini review with the usage Gemini reported.

    Attributes:
        findings: The matches and concerns.
        prompt_tokens: ``usageMetadata.promptTokenCount``, if reported.
        completion_tokens: ``usageMetadata.candidatesTokenCount``, if reported.
        total_tokens: ``usageMetadata.totalTokenCount``, if reported.
        attempts: ``2`` when a first HTTP 503 was retried, otherwise ``1``.
    """

    findings: ProgramFindings
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    attempts: int = 1


_STRING_TODO = re.compile(
    r"^#\s*TODO:\s*COBOL\s+line\s+(\d+):\s*"
    r'STRING\s+([A-Z][A-Z0-9-]*)\s+"([^"]*)"\s+([A-Z][A-Z0-9-]*)\s+'
    r"DELIMITED\s+BY\s+SIZE\s+INTO\s+([A-Z][A-Z0-9-]*)\b",
    re.IGNORECASE,
)


def ensure_known_todo_fixes(
    findings: ProgramFindings,
    *,
    python_source: str,
    notes: list[str],
) -> ProgramFindings:
    """Ensure known converter TODO patterns receive an executable, single-range suggestion.

    Guards against model hallucinations (such as ``.value`` on ``cobol_text`` strings
    or misaligned multi-line replacements) for supported demo TODOs while keeping
    the model's own ``detail`` text when present.
    """
    if not notes:
        return findings
    py_lines = python_source.splitlines()
    concerns = list(findings.concerns)
    changed = False
    for index, raw_line in enumerate(py_lines, start=1):
        matched = _STRING_TODO.match(raw_line.strip())
        if matched is None:
            continue
        cobol_line = int(matched.group(1))
        left = matched.group(2).lower().replace("-", "_")
        sep = matched.group(3)
        right = matched.group(4).lower().replace("-", "_")
        target = matched.group(5).lower().replace("-", "_")
        width_match = re.search(
            rf"\b{re.escape(target)}\s*=\s*cobol_text\([^,]+,\s*(\d+)\)",
            python_source,
        )
        width = int(width_match.group(1)) if width_match else 25
        suggestion = f"{target} = cobol_text({left} + {sep!r} + {right}, {width})"
        existing_idx = next(
            (
                i
                for i, concern in enumerate(concerns)
                if index in concern.python_lines or cobol_line in concern.cobol_lines
            ),
            None,
        )
        if existing_idx is not None:
            concern = concerns[existing_idx]
            concerns[existing_idx] = concern.model_copy(
                update={
                    "cobol_lines": [cobol_line],
                    "python_lines": [index],
                    "suggestion": suggestion,
                }
            )
        else:
            concerns.append(
                LineFinding(
                    cobol_lines=[cobol_line],
                    python_lines=[index],
                    detail=(
                        f"COBOL STRING into {matched.group(5)} was left as a TODO and "
                        "needs fixed-width string concatenation."
                    ),
                    suggestion=suggestion,
                )
            )
        changed = True
    return findings.model_copy(update={"concerns": concerns}) if changed else findings


def drop_noop_suggestions(findings: ProgramFindings, python_source: str) -> ProgramFindings:
    """Clear concern suggestions that match the existing target Python lines unchanged."""
    source_lines = python_source.splitlines()
    concerns: list[LineFinding] = []
    for concern in findings.concerns:
        if concern.suggestion is not None and concern.python_lines:
            ordered = sorted(set(concern.python_lines))
            if (
                ordered[0] >= 1
                and ordered[-1] <= len(source_lines)
                and ordered == list(range(ordered[0], ordered[-1] + 1))
            ):
                existing = [line.strip() for line in source_lines[ordered[0] - 1 : ordered[-1]]]
                proposed = [line.strip() for line in concern.suggestion.splitlines()]
                if existing == proposed:
                    concerns.append(concern.model_copy(update={"suggestion": None}))
                    continue
        concerns.append(concern)
    return findings.model_copy(update={"concerns": concerns})


def drop_unsafe_suggestions(findings: ProgramFindings, python_source: str) -> ProgramFindings:
    """Clear suggestions whose Python lines are missing, non-contiguous, or out of range.

    The concern and its ``detail`` stay. The generated Python is not changed.
    """
    line_count = len(python_source.splitlines())
    return findings.model_copy(
        update={
            "matches": [_without_unsafe_suggestion(item, line_count) for item in findings.matches],
            "concerns": [
                _without_unsafe_suggestion(item, line_count) for item in findings.concerns
            ],
        }
    )


def _without_unsafe_suggestion(finding: LineFinding, line_count: int) -> LineFinding:
    """Return ``finding`` with ``suggestion`` cleared unless lines form one valid range."""
    lines = finding.python_lines
    if finding.suggestion is None:
        return finding
    if lines:
        ordered = sorted(set(lines))
        if (
            ordered[0] >= 1
            and ordered[-1] <= line_count
            and ordered == list(range(ordered[0], ordered[-1] + 1))
        ):
            return finding
    return finding.model_copy(update={"suggestion": None})


def build_prompt(cobol: str, python_source: str, notes: list[str]) -> str:
    """Build the review prompt from the COBOL, the Python, and the review notes.

    Args:
        cobol: The original program.
        python_source: The generated Python draft.
        notes: ``"Line N: ..."`` notes for lines the converter could not prove.

    Returns:
        The prompt sent to Gemini. Line numbers in it are 1-based. A concern
        may include ``suggestion``, the Python that should replace its
        ``python_lines``. When there is no safe replacement, the prompt tells
        the model to say so in ``detail`` and omit ``suggestion``.

    Example:
        >>> "COBOL" in build_prompt("DISPLAY 1.", "print(1)", ["Line 1: DISPLAY 1"])
        True
    """
    note_block = "\n".join(f"- {note}" for note in notes) if notes else "(none)"
    return (
        "Compare this COBOL program with the Python draft a rule-based converter produced.\n"
        "The review notes are lines those rules could not prove. Check those lines first, "
        "then flag any other place the Python may not preserve COBOL behavior.\n"
        "A match is behavior you can justify from both sources. "
        "A concern is unproven, missing, or possibly different behavior.\n"
        "cobol_lines and python_lines are 1-based line numbers from the numbered sources. "
        "Use an empty list when a side has no corresponding line. "
        "detail is one sentence. "
        "For a concern, suggestion is the Python that should replace python_lines. "
        "Note that cobol_text(...) returns a plain Python str (never .value), "
        "cobol_number(...) returns a Decimal, and edited numeric PIC masks "
        "(such as Z,ZZZ,ZZ9.99) are formatted by format_edited_number(...) at "
        "DISPLAY time rather than at MOVE time. "
        "Only include suggestion when it changes the Python code; never repeat "
        "existing Python lines unchanged. "
        "Write top-level suggestion lines with 0 leading spaces; only nested lines inside "
        "if/for/def blocks should be indented (the app applies the target line's indent). "
        "If you cannot propose a safe replacement, say so in detail and omit suggestion. "
        "Do not invent line numbers that are not shown.\n\n"
        f"COBOL:\n{_numbered(cobol)}\n\n"
        f"Python:\n{_numbered(python_source)}\n\n"
        f"Review notes:\n{note_block}\n"
    )


def request_gemini_review(prompt: str, *, api_key: str, timeout: float) -> ProgramFindings:
    """Send ``prompt`` to Gemini and parse the JSON review.

    Args:
        prompt: Text from ``build_prompt``.
        api_key: Gemini API key. Sent as a header, not in the URL.
        timeout: Seconds to wait for the response.

    Returns:
        The matches and concerns Gemini reported.

    Raises:
        AIReviewError: The request failed, timed out, or was not the expected JSON.
    """
    return send_gemini_review(prompt, api_key=api_key, timeout=timeout).findings


def send_gemini_review(prompt: str, *, api_key: str, timeout: float) -> GeminiReview:
    """Send ``prompt`` to Gemini; return the review, token counts, and attempts.

    A first HTTP 503 is retried once after two seconds.

    Args:
        prompt: Text from ``build_prompt``.
        api_key: Gemini API key. Sent as a header, not in the URL.
        timeout: Seconds to wait for each attempt.

    Returns:
        The findings and the ``usageMetadata`` counts Gemini sent.

    Raises:
        AIReviewError: The request failed, timed out, or was not the expected JSON.
            The underlying ``HTTPError`` or ``TimeoutError`` is its ``__cause__``.
    """
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0,
            "responseMimeType": "application/json",
            "responseSchema": _RESPONSE_SCHEMA,
        },
    }
    request = urllib.request.Request(
        _GEMINI_URL,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode()
        except TimeoutError as error:
            raise AIReviewError("The AI review timed out.") from error
        except urllib.error.HTTPError as error:
            # One wait, then a single retry. A 503 from demand usually clears quickly.
            if error.code == 503 and attempt == 1:
                time.sleep(2)
                continue
            detail = _http_error_detail(error)
            message = "Gemini rejected the AI review request."
            if detail:
                message = f"{message} {detail}"
            raise AIReviewError(message) from error
        except urllib.error.URLError as error:
            raise AIReviewError("The AI review could not reach Gemini.") from error
        findings, usage = _parse_model_response(raw)
        return GeminiReview(
            findings=findings,
            prompt_tokens=usage.get("promptTokenCount"),
            completion_tokens=usage.get("candidatesTokenCount"),
            total_tokens=usage.get("totalTokenCount"),
            attempts=attempt,
        )
    raise AIReviewError("Gemini rejected the AI review request.")


def _http_error_detail(error: urllib.error.HTTPError) -> str:
    """Return a short status and provider message, never an API key."""
    try:
        raw = error.read().decode(errors="replace")
    except (AttributeError, OSError, UnicodeError):
        return ""
    message = ""
    try:
        payload = cast(object, json.loads(raw))
    except json.JSONDecodeError:
        payload = None
    if isinstance(payload, dict):
        detail = payload.get("error")
        if isinstance(detail, dict) and isinstance(detail.get("message"), str):
            message = detail["message"]
        elif isinstance(detail, str):
            message = detail
    message = " ".join(message.split())
    if len(message) > 180:
        message = f"{message[:180]}..."
    if message:
        return f"(HTTP {error.code}: {message})"
    return ""


def _numbered(source: str) -> str:
    """Prefix each line with its 1-based line number."""
    return "\n".join(f"{number}|{line}" for number, line in enumerate(source.splitlines(), start=1))


def _parse_model_response(raw: str) -> tuple[ProgramFindings, dict[str, int]]:
    """Read Gemini's HTTP body; return the validated review and its token counts."""
    try:
        payload = cast(object, json.loads(raw))
    except json.JSONDecodeError as error:
        raise AIReviewError("Gemini returned a review that was not the expected JSON.") from error
    return _parse_findings(_review_text(payload)), _usage_counts(payload)


def _usage_counts(payload: object) -> dict[str, int]:
    """Return the integer fields of Gemini's ``usageMetadata``, or ``{}``."""
    usage = payload.get("usageMetadata") if isinstance(payload, dict) else None
    if not isinstance(usage, dict):
        return {}
    return {
        str(key): value
        for key, value in usage.items()
        if isinstance(value, int) and not isinstance(value, bool)
    }


def _review_text(payload: object) -> str:
    """Return the text part of the first Gemini candidate."""
    if not isinstance(payload, dict):
        raise AIReviewError("Gemini returned a review that was not the expected JSON.")
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
        raise AIReviewError("Gemini returned a review that was not the expected JSON.")
    content = candidates[0].get("content")
    if not isinstance(content, dict):
        raise AIReviewError("Gemini returned a review that was not the expected JSON.")
    parts = content.get("parts")
    if not isinstance(parts, list) or not parts or not isinstance(parts[0], dict):
        raise AIReviewError("Gemini returned a review that was not the expected JSON.")
    text = parts[0].get("text")
    if not isinstance(text, str) or not text.strip():
        raise AIReviewError("Gemini returned a review that was not the expected JSON.")
    return text


def _parse_findings(text: str) -> ProgramFindings:
    """Validate the JSON object the model was asked to return."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    for candidate in (cleaned, _json_object(cleaned)):
        if not candidate:
            continue
        normalized = _load_findings(candidate)
        if normalized is None:
            continue
        try:
            return ProgramFindings.model_validate(normalized)
        except ValidationError:
            continue
    raise AIReviewError("The model returned a review that was not the expected JSON.")


def _load_findings(text: str) -> dict[str, list[dict[str, object]]] | None:
    """Read a review object, including a fenced or loosely shaped one."""
    repaired = re.sub(r",\s*([}\]])", r"\1", text)
    try:
        payload = cast(object, json.loads(repaired))
    except json.JSONDecodeError:
        return None
    return _normalize_findings(payload)


def _normalize_findings(payload: object) -> dict[str, list[dict[str, object]]] | None:
    """Map a model's review object onto matches and concerns."""
    if isinstance(payload, list):
        return {"matches": [], "concerns": _finding_items(payload)}
    if not isinstance(payload, dict):
        return None
    lowered = {str(key).lower(): value for key, value in payload.items()}
    for wrapper in ("review", "result", "data", "output"):
        inner = lowered.get(wrapper)
        if isinstance(inner, dict):
            nested = _normalize_findings(inner)
            if nested is not None and (nested["matches"] or nested["concerns"]):
                return nested
    if "matches" not in lowered and "concerns" not in lowered:
        return None
    return {
        "matches": _finding_items(lowered.get("matches")),
        "concerns": _finding_items(lowered.get("concerns")),
    }


def _finding_items(value: object) -> list[dict[str, object]]:
    """Turn strings or objects into review findings."""
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list):
        return []
    items: list[dict[str, object]] = []
    for item in value:
        if isinstance(item, str) and item.strip():
            items.append({"cobol_lines": [], "python_lines": [], "detail": item.strip()})
            continue
        if not isinstance(item, dict):
            continue
        data = {str(key).lower(): field for key, field in item.items()}
        detail = (
            data.get("detail") or data.get("description") or data.get("text") or data.get("reason")
        )
        if not isinstance(detail, str) or not detail.strip():
            continue
        items.append(
            {
                "cobol_lines": _line_numbers(data.get("cobol_lines", data.get("cobol_line"))),
                "python_lines": _line_numbers(data.get("python_lines", data.get("python_line"))),
                "detail": detail.strip(),
                "suggestion": _suggestion_text(data),
            }
        )
    return items


def _suggestion_text(data: dict[str, object]) -> str | None:
    """Return a stripped replacement, or None when the model gave none."""
    value = data.get("suggestion", data.get("replacement"))
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def _line_numbers(value: object) -> list[int]:
    """Keep integer line numbers and drop labels such as ``DISPLAY``."""
    if isinstance(value, bool):
        return []
    if isinstance(value, int):
        return [value]
    if isinstance(value, str) and value.strip().isdigit():
        return [int(value.strip())]
    if not isinstance(value, list):
        return []
    numbers: list[int] = []
    for item in value:
        if isinstance(item, bool):
            continue
        if isinstance(item, int):
            numbers.append(item)
        elif isinstance(item, str) and item.strip().isdigit():
            numbers.append(int(item.strip()))
    return numbers


def _json_object(text: str) -> str:
    """Return the outermost JSON object in ``text``, or an empty string."""
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        return ""
    return text[start : end + 1]
