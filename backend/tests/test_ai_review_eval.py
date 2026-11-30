"""The provider evaluation (issue #199): outcomes, suggestions, resume, and the report."""

import csv
import json
import urllib.error
from pathlib import Path

import pytest

from legacylift import ai_review_eval as ev
from legacylift.cobol.ai_review import ProgramFindings
from legacylift.config import Settings
from legacylift.errors import AIReviewError
from legacylift.models import LineFinding
from legacylift.providers.http import HttpFailure
from legacylift.providers.types import ProviderCallError

SHOP_FIX = (
    "def stockchk(ls_item, ls_qty, ls_in_stock):\n"
    "    return cobol_text('Y' if ls_qty <= ls_item['item_on_hand'] else 'N', 1)"
)


def provider_error(kind: str, status: int | None, provider: str = "groq") -> ProviderCallError:
    error = ProviderCallError(provider, f"failed {status}", kind=kind)
    error.__cause__ = HttpFailure("http", kind=kind, status=status)
    return error


@pytest.mark.parametrize(
    ("error", "outcome", "status"),
    [
        (provider_error("server", 503), "503", 503),
        (provider_error("rate_limit", 429), "429", 429),
        (ProviderCallError("groq", "Groq is rate-limited.", kind="rate_limit"), "429", None),
        (provider_error("http", 413), "http-413", 413),
        (provider_error("timeout", None), "timeout", None),
        (ProviderCallError("openrouter", "bad", kind="malformed"), "malformed", None),
        (AIReviewError("The AI review timed out."), "timeout", None),
        (AIReviewError("The AI review could not reach Gemini."), "unreachable", None),
        (RuntimeError("boom"), "error", None),
    ],
)
def test_classify_names_each_failure(error, outcome, status):
    assert ev.classify(error) == (outcome, status)


def test_classify_reads_the_gemini_http_status_from_the_cause():
    error = AIReviewError("Gemini rejected the AI review request.")
    error.__cause__ = urllib.error.HTTPError("https://x", 503, "busy", None, None)  # type: ignore[arg-type]
    assert ev.classify(error) == ("503", 503)


def test_picker_targets_cover_every_model_in_the_picker():
    targets = ev.picker_targets()
    assert targets[0].provider == "gemini"
    assert {t.provider for t in targets} == {"gemini", "groq", "openrouter"}
    assert len(targets) == len({t.label for t in targets}) == 8


def test_configured_targets_skip_providers_without_a_key():
    settings = Settings(_env_file=None, gemini_api_key="k", groq_api_key=" ")
    ready, skipped = ev.configured_targets(ev.picker_targets(), settings)
    assert [t.provider for t in ready] == ["gemini"]
    assert all("is not set" in reason for reason in skipped.values())
    assert len(skipped) == 7


def test_apply_suggestion_reindents_and_rejects_bad_lines():
    code = "def f():\n    a = 1\n    b = 2\n"
    fix = LineFinding(python_lines=[3, 2], detail="x", suggestion="if True:\n    a = 3")
    assert ev.apply_suggestion(code, fix) == "def f():\n    if True:\n        a = 3\n"
    assert (
        ev.apply_suggestion(code, LineFinding(python_lines=[9], detail="x", suggestion="a")) is None
    )
    assert ev.apply_suggestion(code, LineFinding(python_lines=[2], detail="no fix")) is None
    # The app's Approve refuses lines that are not one range, so the evaluation does too.
    gap = LineFinding(python_lines=[1, 3], detail="x", suggestion="pass")
    assert ev.apply_suggestion(code, gap) is None


def test_apply_all_skips_overlapping_suggestions():
    code = "a = 1\nb = 2\nc = 3\n"
    fixes = [
        LineFinding(python_lines=[1], detail="x", suggestion="a = 9"),
        LineFinding(python_lines=[3], detail="y", suggestion="c = 9"),
        LineFinding(python_lines=[2, 3], detail="z", suggestion="bc = 9"),
    ]
    assert ev.apply_all(code, fixes) == ("a = 9\nb = 2\nc = 9\n", 2, 1)


class FakeVerifier(ev.Verifier):
    """Passes when the Python contains the SHOPMAIN fix."""

    def __init__(self) -> None:
        super().__init__(None)

    def check(self, subject, python):
        if "ls_item['item_on_hand']" in python:
            return True, 0, ""
        return False, 4, "The outputs differ."


def fake_call(target, prompt):
    if target.provider == "groq" and "BANKMAIN" in prompt:
        raise provider_error("http", 413)
    fix = SHOP_FIX if "SHOPMAIN" in prompt else "pass"
    concerns = [
        LineFinding(cobol_lines=[30], python_lines=[4, 5, 6], detail="Stub.", suggestion=fix),
        LineFinding(cobol_lines=[31], python_lines=[], detail="No safe fix."),
    ]
    return ev.CallResult(ProgramFindings(matches=[], concerns=concerns), 900, 100, 1000)


def new_results(subjects, runs=2):
    targets = ev.picker_targets()
    results = ev.Results(
        runs=runs,
        programs=[s.program for s in subjects],
        fix_program="BANKMAIN.cbl",
        timeout_seconds=30,
        targets=[t.label for t in targets],
    )
    verifier = FakeVerifier()
    results.baselines = [
        ev.Baseline(
            codebase=s.codebase,
            program=s.program,
            cobol_lines=1,
            python_lines=1,
            notes=len(s.converted.notes),
            estimated_tokens=1,
            verified=s.program == "FEESCHED.cbl",
            diff_lines=0 if s.program == "FEESCHED.cbl" else 4,
        )
        for s in subjects
    ]
    return results, verifier


def test_every_model_reviews_every_program_the_same_number_of_times():
    subjects = ev.load_subjects(ev.DEFAULT_PROGRAMS)
    results, verifier = new_results(subjects)
    targets = ev.picker_targets()
    waited = []
    ev.evaluate(
        subjects,
        targets,
        runs=2,
        fix_program="BANKMAIN.cbl",
        call=fake_call,
        verifier=verifier,
        results=results,
        before=waited.append,
        log=lambda _: None,
    )
    assert len(results.attempts) == 2 * 3 * len(targets) == len(waited)
    cells = {}
    for attempt in results.attempts:
        cells.setdefault((attempt.provider, attempt.model), []).append(attempt.program)
    assert all(sorted(programs) == sorted(results.programs * 2) for programs in cells.values())
    # Run 1 finishes for every model before run 2 starts.
    assert [a.run for a in results.attempts] == [1] * 24 + [2] * 24
    groq_bank = [
        a for a in results.attempts if a.provider == "groq" and a.program == "BANKMAIN.cbl"
    ]
    assert {a.outcome for a in groq_bank} == {"http-413"}

    shop = next(a for a in results.attempts if a.program == "SHOPMAIN.cbl" and a.outcome == "ok")
    assert [c.verified for c in shop.checks] == [True, True]  # alone, then all together
    bank = next(a for a in results.attempts if a.program == "BANKMAIN.cbl" and a.outcome == "ok")
    assert [c.verified for c in bank.checks] == [False, False]
    fee = next(a for a in results.attempts if a.program == "FEESCHED.cbl")
    assert fee.checks == []  # FEESCHED already matches; nothing to verify


def test_a_second_run_continues_instead_of_repeating_cells():
    subjects = ev.load_subjects([("bank", "FEESCHED.cbl")])
    results, verifier = new_results(subjects, runs=1)
    calls = []

    def counting(target, prompt):
        calls.append(target)
        return fake_call(target, prompt)

    targets = ev.picker_targets()[:2]
    for _ in range(2):
        ev.evaluate(
            subjects,
            targets,
            runs=1,
            fix_program="BANKMAIN.cbl",
            call=counting,
            verifier=verifier,
            results=results,
            log=lambda _: None,
        )
    assert len(calls) == 2
    assert len(results.attempts) == 2


def test_openrouter_daily_limit_leaves_the_rest_for_tomorrow():
    subjects = ev.load_subjects([("bank", "FEESCHED.cbl")])
    results, verifier = new_results(subjects, runs=2)

    def limited(target, prompt):
        if target.provider == "openrouter":
            raise ProviderCallError(
                "openrouter", "Rate limit exceeded: free-models-per-day.", kind="rate_limit"
            )
        return fake_call(target, prompt)

    ev.evaluate(
        subjects,
        ev.picker_targets(),
        runs=2,
        fix_program="BANKMAIN.cbl",
        call=limited,
        verifier=verifier,
        results=results,
        log=lambda _: None,
    )
    # The quota is not a model failure: nothing is recorded for OpenRouter, so
    # the next day's run sends all of its reviews.
    assert [a for a in results.attempts if a.provider == "openrouter"] == []
    assert len(results.attempts) == 2 * 3
    assert len(results.daily_limit_hits) == 1


def test_daily_limit_429s_recorded_earlier_are_sent_again():
    results, _ = new_results(ev.load_subjects([("bank", "FEESCHED.cbl")]), runs=1)
    quota = ev.Attempt(
        provider="openrouter",
        model="m",
        program="FEESCHED.cbl",
        run=1,
        started="t",
        outcome="429",
        message="Rate limit exceeded: free-models-per-day.",
        seconds=0.1,
    )
    other = quota.model_copy(update={"message": "Rate limit exceeded.", "model": "n"})
    results.attempts = [quota, other]
    assert ev.forget_daily_limits(results) == 1
    assert results.attempts == [other]
    assert results.daily_limit_hits == ["t"]


def test_report_counts_marks_and_keeps_them_when_rewritten(tmp_path: Path):
    subjects = ev.load_subjects(ev.DEFAULT_PROGRAMS)
    results, verifier = new_results(subjects, runs=1)
    ev.evaluate(
        subjects,
        ev.picker_targets(),
        runs=1,
        fix_program="BANKMAIN.cbl",
        call=fake_call,
        verifier=verifier,
        results=results,
        log=lambda _: None,
    )
    report = tmp_path / "evaluation.md"
    report.write_text(f"# Evaluation\n\nKept.\n\n{ev.START_MARK}\nold\n{ev.END_MARK}\n\nAfter.\n")
    concerns = tmp_path / ev.CONCERNS_NAME
    ev.write_concerns(results, concerns)

    rows = list(csv.DictReader(concerns.open(encoding="utf-8")))
    assert {row["program"] for row in rows} == {"BANKMAIN.cbl"}
    assert rows[0]["suggestion_alone"] == "fail"
    assert rows[1]["suggestion_alone"] == "no suggestion"
    rows[0]["right"], rows[1]["right"] = "right", "wrong"
    with concerns.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=ev.CONCERN_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    ev.write_concerns(results, concerns)  # a later run keeps the marks
    ev.write_report(results, report, concerns)
    text = report.read_text(encoding="utf-8")
    assert text.startswith("# Evaluation\n\nKept.\n")
    assert text.rstrip().endswith("After.")
    assert "old" not in text
    assert "| gemini / gemini-3.5-flash-lite | 1 | 2 | 1 | 1 | 0 | 1 | 1 | 0 |" in text
    assert "| groq / qwen/qwen3.8-27b | 3 | 2 | 0 | 0 | 0 | 1 |" in text
    assert "http-413" in text
    assert "| gemini / gemini-3.5-flash-lite | `SHOPMAIN.cbl` | 1 | 1 | 1 |" in text


def test_main_report_only_rewrites_from_saved_results(tmp_path: Path):
    results = ev.Results(
        runs=1,
        programs=["BANKMAIN.cbl"],
        fix_program="BANKMAIN.cbl",
        timeout_seconds=30,
        targets=[t.label for t in ev.picker_targets()],
        not_run={"groq / openai/gpt-oss-120b": "LEGACYLIFT_GROQ_API_KEY is not set"},
    )
    (tmp_path / "evaluation").mkdir()
    (tmp_path / ev.RESULTS_NAME).write_text(results.model_dump_json(), encoding="utf-8")
    (tmp_path / ev.REPORT_NAME).write_text(f"{ev.START_MARK}\n{ev.END_MARK}\n", encoding="utf-8")
    assert ev.main(["--report-only", "--docs", str(tmp_path)]) == 0
    text = (tmp_path / ev.REPORT_NAME).read_text(encoding="utf-8")
    assert "No reviews recorded yet" in text
    assert "groq / openai/gpt-oss-120b: not run, LEGACYLIFT_GROQ_API_KEY is not set." in text
    assert json.loads((tmp_path / ev.RESULTS_NAME).read_text())["runs"] == 1
