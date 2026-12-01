"""Evaluate the AI review on every provider and model in the picker (issue #199).

Every model in the picker reviews the same programs the same number of times.
Each review is sent to that one provider, without the router's fallback, so a
failure is counted against the provider that failed. For each review the
script records the outcome (``ok``, ``503``, ``429``, ``timeout``, or another
error), the seconds the call took, and the tokens the provider reported.

For the program the demo fixes with AI (issue #198, ``BANKMAIN.cbl`` by
default), every concern with a suggestion is approved with the app's own
Approve code (issue #192) and verified: alone, and with all of that review's
suggestions together.

The results go to three files in the repository's ``docs`` folder:

- ``evaluation/ai-review-results.json``: every review, as recorded.
- ``evaluation/ai-review-concerns.csv``: one row per concern on the fixed
  program. A person fills in ``right`` (``right`` or ``wrong``) and ``note``.
  Those columns are kept when the script runs again.
- ``evaluation.md``: the tables between the ``ai-review`` markers are replaced.

Run it from ``backend/`` (keys come from ``backend/.env``)::

    uv run python -m legacylift.ai_review_eval
    uv run python -m legacylift.ai_review_eval --report-only

Recorded reviews are kept, so a second run continues where the first stopped
(for example after OpenRouter's free daily limit). ``--fresh`` starts over.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import shutil
import statistics
import sys
import time
import urllib.error
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, Field

from legacylift.cobol.ai_review import (
    GEMINI_MODEL,
    ProgramFindings,
    _parse_findings,
    build_prompt,
    drop_unsafe_suggestions,
    send_gemini_review,
)
from legacylift.config import Settings
from legacylift.errors import AIReviewError, InvalidInputError
from legacylift.models import (
    ConvertedProjectFile,
    LineFinding,
    Project,
    ReviewAction,
    ReviewDecision,
    RunStatus,
)
from legacylift.providers.config import (
    GROQ_MODEL_CHOICES,
    OPENROUTER_MODEL_CHOICES,
    ROUTING_RULES,
)
from legacylift.providers.estimate import estimate_total
from legacylift.providers.groq import GroqProvider
from legacylift.providers.http import HttpFailure
from legacylift.providers.openrouter import OpenRouterProvider, SlidingWindowLimiter
from legacylift.providers.types import ProviderCallError, TranslationRequest
from legacylift.runner import sandbox
from legacylift.runner.sandbox import RunResult
from legacylift.services.projects import ProjectService, _apply_decisions
from legacylift.services.uploads import RawUpload
from legacylift.services.verification import Runner, RunnerClient, verify_project
from legacylift.storage import ProjectStore

# (codebase, program). FEESCHED: no review notes and verifies. BANKMAIN: review
# notes and a mismatch (the program the demo fixes with AI). SHOPMAIN: no review
# notes but a mismatch, so only a review can point at the problem.
DEFAULT_PROGRAMS: tuple[tuple[str, str], ...] = (
    ("bank", "FEESCHED.cbl"),
    ("bank", "BANKMAIN.cbl"),
    ("shop", "SHOPMAIN.cbl"),
)
DEFAULT_RUNS = 3
DEFAULT_FIX_PROGRAM = "BANKMAIN.cbl"
RESULTS_NAME = "evaluation/ai-review-results.json"
CONCERNS_NAME = "evaluation/ai-review-concerns.csv"
REPORT_NAME = "evaluation.md"
START_MARK = "<!-- ai-review:start -->"
END_MARK = "<!-- ai-review:end -->"
ERROR_OUTCOMES = ("503", "429", "timeout")
CONCERN_COLUMNS = (
    "provider",
    "model",
    "program",
    "run",
    "concern",
    "cobol_lines",
    "python_lines",
    "detail",
    "suggestion",
    "suggestion_alone",
    "right",
    "note",
)

_DATA = Path(__file__).parent / "data"


@dataclass(frozen=True)
class Target:
    """One provider and model from the picker.

    Attributes:
        provider: ``gemini``, ``groq``, or ``openrouter``.
        model: The model id the picker sends.
    """

    provider: str
    model: str

    @property
    def label(self) -> str:
        """``provider / model``, as the report shows it."""
        return f"{self.provider} / {self.model}"


def picker_targets() -> list[Target]:
    """Return every provider and model the review picker offers, Gemini first.

    Returns:
        Gemini's one model, the Groq choices, and the OpenRouter choices.

    Example:
        >>> [target.provider for target in picker_targets()][:2]
        ['gemini', 'groq']
    """
    return [
        Target("gemini", GEMINI_MODEL),
        *(Target("groq", model) for model, _ in GROQ_MODEL_CHOICES),
        *(Target("openrouter", model) for model, _ in OPENROUTER_MODEL_CHOICES),
    ]


@dataclass(frozen=True)
class CallResult:
    """What one successful review call returned.

    Attributes:
        findings: Matches and concerns, after unsafe suggestions are dropped.
        prompt_tokens: Input tokens, if the provider reported them.
        completion_tokens: Output tokens, if reported.
        total_tokens: Total tokens, if reported.
        attempts: HTTP attempts inside the call, when the client counts them.
    """

    findings: ProgramFindings
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    attempts: int | None = None


Caller = Callable[[Target, str], CallResult]


class SuggestionCheck(BaseModel):
    """Verify after one suggestion (``concern`` >= 0) or all of them (``-1``).

    Attributes:
        concern: Index in the review's concerns, or ``-1`` for all suggestions.
        applied: How many suggestions were applied.
        skipped: Suggestions left out because their lines overlap one applied.
        verified: Verify matched. ``None`` when verify could not run.
        diff_lines: Changed output lines in the verify diff.
        error: Why verify did not match, shortened.
    """

    concern: int
    applied: int = 0
    skipped: int = 0
    verified: bool | None = None
    diff_lines: int | None = None
    error: str = ""


class Attempt(BaseModel):
    """One review of one program by one model.

    Attributes:
        provider: ``gemini``, ``groq``, or ``openrouter``.
        model: Model id.
        program: COBOL file name.
        run: 1-based run number.
        started: UTC time the call started.
        outcome: ``ok``, ``503``, ``429``, ``timeout``, ``http-<status>``,
            ``malformed``, ``unreachable``, or ``error``.
        status: HTTP status of the failure, when there was one.
        message: The error message, without keys.
        seconds: Wall time of the call, retries inside the client included.
        prompt_tokens: Input tokens, if reported.
        completion_tokens: Output tokens, if reported.
        total_tokens: Total tokens, if reported.
        attempts: HTTP attempts inside the call, when known.
        findings: The review, when the call succeeded.
        checks: Verify after each suggestion, then after all of them.
    """

    provider: str
    model: str
    program: str
    run: int
    started: str
    outcome: str
    status: int | None = None
    message: str = ""
    seconds: float
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    attempts: int | None = None
    findings: ProgramFindings | None = None
    checks: list[SuggestionCheck] = Field(default_factory=list)

    @property
    def key(self) -> tuple[str, str, str, int]:
        """The cell this attempt fills: provider, model, program, run."""
        return (self.provider, self.model, self.program, self.run)


class Baseline(BaseModel):
    """A program before any AI review.

    Attributes:
        codebase: ``bank`` or ``shop``.
        program: COBOL file name.
        cobol_lines: Lines in the COBOL file.
        python_lines: Lines in the generated Python.
        notes: Converter review notes.
        estimated_tokens: The router's estimate for the review prompt.
        verified: Verify matched before any AI change. ``None`` when not run.
        diff_lines: Changed output lines before any AI change.
    """

    codebase: str
    program: str
    cobol_lines: int
    python_lines: int
    notes: int
    estimated_tokens: int
    verified: bool | None = None
    diff_lines: int | None = None


class Results(BaseModel):
    """Everything one evaluation recorded.

    Attributes:
        runs: Reviews per program per model.
        programs: COBOL file names, in run order.
        fix_program: The program whose suggestions are verified.
        timeout_seconds: Per-call timeout, the app's Gemini timeout.
        targets: ``provider / model`` labels, in picker order.
        not_run: Targets skipped, with the reason (such as a missing key).
        baselines: One per program.
        attempts: Every review, in the order it ran.
        sessions: UTC start time of each script run that added reviews.
        daily_limit_hits: UTC times OpenRouter's free daily limit stopped the
            run. Those reviews are not recorded, so a later run sends them.
    """

    runs: int
    programs: list[str]
    fix_program: str
    timeout_seconds: float
    targets: list[str]
    not_run: dict[str, str] = Field(default_factory=dict)
    baselines: list[Baseline] = Field(default_factory=list)
    attempts: list[Attempt] = Field(default_factory=list)
    sessions: list[str] = Field(default_factory=list)
    daily_limit_hits: list[str] = Field(default_factory=list)


@dataclass
class Subject:
    """One program to review, with the project it belongs to.

    Attributes:
        codebase: ``bank`` or ``shop``.
        project: The in-memory project, for verify.
        converted: The program's convert result.
        cobol: The COBOL source.
        prompt: The review prompt, the same one the app sends.
    """

    codebase: str
    project: Project
    converted: ConvertedProjectFile
    cobol: str
    prompt: str

    @property
    def program(self) -> str:
        """The COBOL file name."""
        return self.converted.source_name


def load_subjects(programs: Sequence[tuple[str, str]]) -> list[Subject]:
    """Convert the test codebases and return the programs to review.

    Args:
        programs: ``(codebase, program)`` pairs. ``bank`` is the sample bank
            (``POST /api/projects/demo``); ``shop`` is ``data/describe-demo``.

    Returns:
        One subject per pair, in the same order.

    Raises:
        ValueError: A codebase or program name is unknown.

    Example:
        >>> [s.program for s in load_subjects([("bank", "FEESCHED.cbl")])]
        ['FEESCHED.cbl']
    """
    service = ProjectService(ProjectStore(data_dir=None, max_projects=10))
    projects: dict[str, Project] = {}
    subjects: list[Subject] = []
    for codebase, program in programs:
        if codebase not in projects:
            projects[codebase] = _make_project(service, codebase)
            service.convert(projects[codebase])
        project = projects[codebase]
        convert_run = project.runs[-1]
        converted = next((f for f in convert_run.files if f.source_name == program), None)
        source = next((f for f in project.files if f.name == program), None)
        if converted is None or source is None:
            raise ValueError(f"{program} is not a program in the {codebase} codebase.")
        prompt = build_prompt(source.content, converted.python, converted.notes)
        subjects.append(Subject(codebase, project, converted, source.content, prompt))
    return subjects


def _make_project(service: ProjectService, codebase: str) -> Project:
    """Create the in-memory project for ``bank`` or ``shop``."""
    if codebase == "bank":
        return service.create_demo_project()
    if codebase == "shop":
        folder = _DATA / "describe-demo"
        project = service.create_project("Shop orders")
        uploads = [
            RawUpload(name=path.name, data=path.read_bytes())
            for path in sorted(folder.iterdir())
            if path.is_file()
        ]
        service.add_files(project, uploads)
        return project
    raise ValueError(f"Unknown codebase {codebase!r}. Use bank or shop.")


def classify(error: BaseException) -> tuple[str, int | None]:
    """Name the kind of failure, following ``__cause__`` to the HTTP error.

    Args:
        error: What the provider call raised.

    Returns:
        The outcome and the HTTP status, if any.

    Example:
        >>> classify(ProviderCallError("groq", "x", kind="rate_limit"))
        ('429', None)
        >>> classify(AIReviewError("The AI review timed out."))
        ('timeout', None)
    """
    status: int | None = None
    kinds: set[str] = set()
    timed_out = False
    unreachable = False
    current: BaseException | None = error
    while current is not None:
        if isinstance(current, HttpFailure):
            status = status or current.status
            kinds.add(current.kind)
            unreachable = unreachable or "could not be reached" in str(current)
        elif isinstance(current, urllib.error.HTTPError):
            status = status or current.code
        elif isinstance(current, urllib.error.URLError):
            if isinstance(current.reason, TimeoutError):
                timed_out = True
            else:
                unreachable = True
        elif isinstance(current, TimeoutError):
            timed_out = True
        elif isinstance(current, ProviderCallError):
            kinds.add(current.kind)
        current = current.__cause__
    text = str(error)
    if status == 503:
        return "503", status
    if status == 429 or "rate_limit" in kinds:
        return "429", status
    if status is not None:
        return f"http-{status}", status
    if unreachable or "could not reach" in text:
        return "unreachable", None
    if timed_out or "timeout" in kinds or "timed out" in text:
        return "timeout", None
    if "malformed" in kinds or "expected JSON" in text:
        return "malformed", None
    return "error", None


class ProviderClients:
    """Send one review prompt to exactly one provider, as the app's clients do.

    Attributes:
        settings: Supplies the API keys.
        timeout: Seconds per HTTP call.
        groq: The app's Groq client, with its rate-limit tracker.
        openrouter: The app's OpenRouter client.
    """

    def __init__(
        self,
        settings: Settings,
        timeout: float,
        *,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Build the clients. Nothing is sent yet.

        Args:
            settings: Supplies the API keys.
            timeout: Seconds per HTTP call, as in the app.
            clock: Epoch seconds.
            sleep: Used by :meth:`wait_for`.
        """
        rules = ROUTING_RULES
        self.settings = settings
        self.timeout = timeout
        self.rules = rules
        self.clock = clock
        self.sleep = sleep
        self.groq = GroqProvider(settings.groq_api_key, timeout=timeout, rules=rules)
        # The app's 50-a-day cap would stop the evaluation itself. The
        # per-minute cap stays, and OpenRouter's own limits still apply.
        self.openrouter = OpenRouterProvider(
            settings.openrouter_api_key,
            timeout=timeout,
            rules=rules,
            limiter=SlidingWindowLimiter(
                per_minute=rules.openrouter_requests_per_minute, per_day=10**6
            ),
        )

    def wait_for(self, target: Target, limit: float = 65.0) -> float:
        """Wait out a short Groq or OpenRouter per-minute window before a call.

        The wait is not part of the measured call time.

        Args:
            target: The next provider and model.
            limit: Longest total wait, in seconds.

        Returns:
            Seconds waited.
        """
        waited = 0.0
        while waited < limit:
            now = self.clock()
            if target.provider == "groq":
                state = self.groq.tracker.snapshot(target.model, self.rules, now)
                until = state.rate_limited_until
                if until is None or until <= now:
                    break
                step = min(until - now + 0.5, limit - waited)
            elif target.provider == "openrouter":
                if self.openrouter.limiter.status(now) is None:
                    break
                step = min(5.0, limit - waited)
            else:
                break
            self.sleep(step)
            waited += step
        return waited

    def __call__(self, target: Target, prompt: str) -> CallResult:
        """Send ``prompt`` to ``target``; raise whatever the client raised.

        Args:
            target: Provider and model.
            prompt: Text from ``build_prompt``.

        Returns:
            The findings and the reported token counts.
        """
        if target.provider == "gemini":
            review = send_gemini_review(
                prompt, api_key=self.settings.gemini_api_key or "", timeout=self.timeout
            )
            return CallResult(
                review.findings,
                review.prompt_tokens,
                review.completion_tokens,
                review.total_tokens,
                review.attempts,
            )
        request = TranslationRequest(
            prompt=prompt,
            purpose="review",
            estimated_tokens=estimate_total(prompt, self.rules),
            groq_model=target.model if target.provider == "groq" else "",
            openrouter_model=target.model if target.provider == "openrouter" else "",
        )
        if target.provider == "groq":
            response = self.groq.translate(request)
        else:
            response = self.openrouter.translate(request)
        try:
            findings = _parse_findings(response.text)
        except AIReviewError as error:
            raise ProviderCallError(
                target.provider,
                "The model returned a review that was not the expected JSON.",
                kind="malformed",
            ) from error
        usage = response.usage
        return CallResult(
            findings,
            usage.prompt_tokens if usage else None,
            usage.completion_tokens if usage else None,
            usage.total_tokens if usage else None,
        )


def configured_targets(
    targets: Iterable[Target], settings: Settings
) -> tuple[list[Target], dict[str, str]]:
    """Split targets into those with a key and those without.

    Args:
        targets: Picker targets.
        settings: Supplies the keys.

    Returns:
        Targets to run, and ``label -> reason`` for the others.
    """
    keys = {
        "gemini": ("LEGACYLIFT_GEMINI_API_KEY", settings.gemini_api_key),
        "groq": ("LEGACYLIFT_GROQ_API_KEY", settings.groq_api_key),
        "openrouter": ("LEGACYLIFT_OPENROUTER_API_KEY", settings.openrouter_api_key),
    }
    ready: list[Target] = []
    skipped: dict[str, str] = {}
    for target in targets:
        name, value = keys[target.provider]
        if value and value.strip():
            ready.append(target)
        else:
            skipped[target.label] = f"{name} is not set"
    return ready, skipped


def review_once(subject: Subject, target: Target, run: int, call: Caller) -> Attempt:
    """Send one review and record what happened. Never raises for provider errors.

    Args:
        subject: The program.
        target: The provider and model.
        run: 1-based run number.
        call: Sends the prompt; see :class:`ProviderClients`.

    Returns:
        The attempt, with findings when the call succeeded.
    """
    started = datetime.now(UTC).isoformat(timespec="seconds")
    clock = time.perf_counter()
    try:
        result = call(target, subject.prompt)
    except Exception as error:  # noqa: BLE001 - every failure is a result here
        outcome, status = classify(error)
        return Attempt(
            provider=target.provider,
            model=target.model,
            program=subject.program,
            run=run,
            started=started,
            outcome=outcome,
            status=status,
            message=_short(str(error) or error.__class__.__name__, 240),
            seconds=round(time.perf_counter() - clock, 2),
        )
    seconds = round(time.perf_counter() - clock, 2)
    findings = drop_unsafe_suggestions(result.findings, subject.converted.python)
    return Attempt(
        provider=target.provider,
        model=target.model,
        program=subject.program,
        run=run,
        started=started,
        outcome="ok",
        seconds=seconds,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        total_tokens=result.total_tokens,
        attempts=result.attempts,
        findings=findings,
    )


def apply_suggestion(python: str, finding: LineFinding) -> str | None:
    r"""Apply one concern's suggestion the way the app's Approve does.

    Uses the same code as ``POST /api/projects/{id}/review-decisions``: the
    suggestion replaces its Python lines, which must be one range inside the
    file, and is re-indented to the first replaced line.

    Args:
        python: The generated Python.
        finding: A concern.

    Returns:
        The new Python, or ``None`` when there is no suggestion or the app
        would not let a reviewer approve it.

    Example:
        >>> code = "def f():\n    return 1\n"
        >>> finding = LineFinding(python_lines=[2], detail="x", suggestion="return 2")
        >>> print(apply_suggestion(code, finding), end="")
        def f():
            return 2
        >>> apply_suggestion("a\nb\nc\n", LineFinding(python_lines=[1, 3], detail="x",
        ...     suggestion="d")) is None
        True
    """
    if finding.suggestion is None or not finding.suggestion.strip():
        return None
    try:
        return _apply_decisions(python, [_approve(finding)])
    except InvalidInputError:
        return None


def apply_all(python: str, concerns: Sequence[LineFinding]) -> tuple[str, int, int]:
    r"""Approve every suggestion the app would accept together.

    Suggestions the app would refuse on their own are left out. Of those that
    overlap, the one lower in the file is kept, because the app refuses
    overlapping approvals.

    Args:
        python: The generated Python.
        concerns: The review's concerns.

    Returns:
        The new Python, how many suggestions were applied, and how many were
        skipped because they overlap one applied.

    Example:
        >>> code = "a = 1\nb = 2\n"
        >>> fixes = [LineFinding(python_lines=[1], detail="x", suggestion="a = 3"),
        ...          LineFinding(python_lines=[1, 2], detail="y", suggestion="c = 4")]
        >>> apply_all(code, fixes)
        ('c = 4\n', 1, 1)
    """
    usable = [finding for finding in concerns if apply_suggestion(python, finding) is not None]
    usable.sort(key=lambda finding: (max(finding.python_lines), min(finding.python_lines)))
    taken: list[tuple[int, int]] = []
    chosen: list[LineFinding] = []
    skipped = 0
    for finding in reversed(usable):
        span = (min(finding.python_lines), max(finding.python_lines))
        if any(span[0] <= end and start <= span[1] for start, end in taken):
            skipped += 1
            continue
        taken.append(span)
        chosen.append(finding)
    if not chosen:
        return python, 0, skipped
    return _apply_decisions(python, [_approve(f) for f in chosen]), len(chosen), skipped


def _approve(finding: LineFinding) -> ReviewDecision:
    """An Approve decision for ``finding``, as the review-decisions route builds it."""
    return ReviewDecision(
        python_name="draft.py",
        python_lines=finding.python_lines,
        decision=ReviewAction.APPROVE,
        suggestion=(finding.suggestion or "").strip() or None,
    )


class LocalRunner:
    """A verify ``Runner`` that uses this machine's ``cobc`` and Python."""

    def run_cobol(
        self,
        programs: Mapping[str, str],
        *,
        main: str,
        copybooks: Mapping[str, str],
        data_files: Mapping[str, str],
    ) -> RunResult:
        """Compile and run the COBOL with the sandbox."""
        return sandbox.run_cobol(programs, main=main, copybooks=copybooks, data_files=data_files)

    def run_python(
        self, scripts: Mapping[str, str], *, main: str, data_files: Mapping[str, str]
    ) -> RunResult:
        """Run the Python with the sandbox."""
        return sandbox.run_python(scripts, main=main, data_files=data_files)


class Verifier:
    """Verify a program's Python, caching results by the Python text."""

    def __init__(self, runner: Runner | None) -> None:
        """Store the runner. ``None`` means verify is skipped."""
        self.runner = runner
        self._cache: dict[tuple[str, str], tuple[bool | None, int | None, str]] = {}

    def check(self, subject: Subject, python: str) -> tuple[bool | None, int | None, str]:
        """Return ``(verified, diff_lines, error)`` for ``python``.

        Args:
            subject: The program and its project.
            python: The Python to verify in place of the generated draft.

        Returns:
            ``verified`` is ``None`` when there is no runner.
        """
        if self.runner is None:
            return None, None, "Verify did not run: no runner."
        digest = hashlib.sha256(python.encode()).hexdigest()
        key = (subject.program, digest)
        if key not in self._cache:
            draft = subject.converted.model_copy(update={"python": python})
            status, checks = verify_project(self.runner, subject.project, [draft])
            found = next((c for c in checks if c.source_name == subject.program), None)
            if status == RunStatus.NOT_VERIFIED or found is None:
                error = found.error if found and found.error else "Verify did not run."
                self._cache[key] = (None, None, _short(error, 200))
            else:
                self._cache[key] = (
                    found.equivalent,
                    _diff_lines(found.diff),
                    "" if found.equivalent else _short(found.error or "", 200),
                )
        return self._cache[key]


def check_suggestions(attempt: Attempt, subject: Subject, verifier: Verifier) -> None:
    """Fill ``attempt.checks``: each suggestion alone, then all together.

    Args:
        attempt: A successful review of ``subject``.
        subject: The program.
        verifier: Runs verify.
    """
    if attempt.findings is None:
        return
    base = subject.converted.python
    checks: list[SuggestionCheck] = []
    for index, concern in enumerate(attempt.findings.concerns):
        changed = apply_suggestion(base, concern)
        if changed is None:
            continue
        verified, diff, error = verifier.check(subject, changed)
        checks.append(
            SuggestionCheck(
                concern=index, applied=1, verified=verified, diff_lines=diff, error=error
            )
        )
    if checks:
        combined, applied, skipped = apply_all(base, attempt.findings.concerns)
        verified, diff, error = verifier.check(subject, combined)
        checks.append(
            SuggestionCheck(
                concern=-1,
                applied=applied,
                skipped=skipped,
                verified=verified,
                diff_lines=diff,
                error=error,
            )
        )
    attempt.checks = checks


def baseline(subject: Subject, verifier: Verifier) -> Baseline:
    """Describe ``subject`` before any AI change.

    Args:
        subject: The program.
        verifier: Runs verify.

    Returns:
        Sizes, notes, the token estimate, and verify before AI.
    """
    verified, diff, _ = verifier.check(subject, subject.converted.python)
    return Baseline(
        codebase=subject.codebase,
        program=subject.program,
        cobol_lines=len(subject.cobol.splitlines()),
        python_lines=len(subject.converted.python.splitlines()),
        notes=len(subject.converted.notes),
        estimated_tokens=estimate_total(subject.prompt, ROUTING_RULES),
        verified=verified,
        diff_lines=diff,
    )


def evaluate(
    subjects: Sequence[Subject],
    targets: Sequence[Target],
    *,
    runs: int,
    fix_program: str,
    call: Caller,
    verifier: Verifier,
    results: Results,
    save: Callable[[Results], None] = lambda _: None,
    before: Callable[[Target], object] = lambda _: None,
    pause: float = 0.0,
    log: Callable[[str], None] = print,
    sleep: Callable[[float], None] = time.sleep,
) -> Results:
    """Run every target on every subject ``runs`` times; fill ``results``.

    The order is run, then program, then target, so an early stop leaves every
    model with the same number of finished runs. Cells already in ``results``
    are skipped. A daily-limit 429 from OpenRouter is not recorded: that cell
    and the remaining OpenRouter cells are left for the next run of the script.

    Args:
        subjects: Programs to review.
        targets: Providers and models.
        runs: Reviews per program per model.
        fix_program: Program whose suggestions are verified. Suggestions on
            any program whose draft fails verify are verified too.
        call: Sends one prompt to one provider.
        verifier: Runs verify for the suggestions.
        results: Recorded so far; updated in place.
        save: Called after each review, so a stop loses nothing.
        before: Called before each review, outside the measured time; waits
            out a short rate-limit window.
        pause: Seconds between calls.
        log: Progress output.
        sleep: Used for ``pause``.

    Returns:
        ``results``.
    """
    done = {attempt.key for attempt in results.attempts}
    failing = {b.program for b in results.baselines if b.verified is False}
    paused: set[str] = set()
    first_call = True
    for run in range(1, runs + 1):
        for subject in subjects:
            for target in targets:
                key = (target.provider, target.model, subject.program, run)
                if key in done or target.provider in paused:
                    continue
                if not first_call and pause > 0:
                    sleep(pause)
                first_call = False
                before(target)
                attempt = review_once(subject, target, run, call)
                if attempt.outcome == "ok" and (
                    subject.program == fix_program or subject.program in failing
                ):
                    check_suggestions(attempt, subject, verifier)
                if target.provider == "openrouter" and _daily_limit(attempt):
                    # An account quota, not a failure of the model: leave the
                    # cell empty so the next day's run sends this review.
                    paused.add("openrouter")
                    results.daily_limit_hits.append(attempt.started)
                    save(results)
                    log("OpenRouter's daily limit was reached; run the script again tomorrow.")
                    continue
                results.attempts.append(attempt)
                done.add(key)
                save(results)
                log(
                    f"run {run} {subject.program:<13} {target.label:<60} "
                    f"{attempt.outcome:<10} {attempt.seconds:6.1f}s"
                )
    return results


def forget_daily_limits(results: Results) -> int:
    """Remove recorded OpenRouter daily-limit 429s so they are sent again.

    Args:
        results: Loaded results; changed in place.

    Returns:
        How many reviews were removed.
    """
    stopped = [a for a in results.attempts if a.provider == "openrouter" and _daily_limit(a)]
    for attempt in stopped:
        results.attempts.remove(attempt)
        results.daily_limit_hits.append(attempt.started)
    return len(stopped)


def _daily_limit(attempt: Attempt) -> bool:
    """True for a 429 that names a per-day limit."""
    text = attempt.message.lower()
    return attempt.outcome == "429" and ("per-day" in text or "per day" in text)


# ---------------------------------------------------------------- report


def load_marks(path: Path) -> dict[tuple[str, ...], tuple[str, str]]:
    """Read ``right`` and ``note`` from the concerns CSV, keyed by concern.

    Args:
        path: The CSV. A missing file gives ``{}``.

    Returns:
        ``(provider, model, program, run, concern) -> (right, note)``.
    """
    if not path.is_file():
        return {}
    marks: dict[tuple[str, ...], tuple[str, str]] = {}
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            key = tuple(row.get(name, "") for name in CONCERN_COLUMNS[:5])
            marks[key] = (row.get("right", "").strip().lower(), row.get("note", ""))
    return marks


def write_concerns(results: Results, path: Path) -> None:
    """Write one row per concern on the fixed program, keeping people's marks.

    Args:
        results: The evaluation.
        path: The CSV to write.
    """
    marks = load_marks(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(CONCERN_COLUMNS)
        for attempt in _fix_attempts(results):
            assert attempt.findings is not None
            alone = {check.concern: check for check in attempt.checks}
            for index, concern in enumerate(attempt.findings.concerns, start=1):
                key = (attempt.provider, attempt.model, attempt.program, str(attempt.run))
                right, note = marks.get((*key, str(index)), ("", ""))
                writer.writerow(
                    [
                        *key,
                        index,
                        _line_list(concern.cobol_lines),
                        _line_list(concern.python_lines),
                        concern.detail,
                        concern.suggestion or "",
                        _check_word(alone.get(index - 1), concern),
                        right,
                        note,
                    ]
                )


def _fix_attempts(results: Results) -> list[Attempt]:
    """Successful reviews of the fixed program, in picker and run order."""
    order = {label: index for index, label in enumerate(results.targets)}
    chosen = [
        a for a in results.attempts if a.program == results.fix_program and a.findings is not None
    ]
    return sorted(chosen, key=lambda a: (order.get(f"{a.provider} / {a.model}", 99), a.run))


def _check_word(check: SuggestionCheck | None, concern: LineFinding) -> str:
    """``pass``, ``fail``, ``no suggestion``, ``cannot approve``, or ``not run``."""
    if concern.suggestion is None:
        return "no suggestion"
    if check is None:
        return "cannot approve"
    if check.verified is None:
        return "not run"
    return "pass" if check.verified else "fail"


def render(results: Results, marks: dict[tuple[str, ...], tuple[str, str]]) -> str:
    """Return the markdown that goes between the ``ai-review`` markers.

    Args:
        results: The evaluation.
        marks: People's ``right`` / ``wrong`` marks from the concerns CSV.

    Returns:
        Markdown tables. Nothing in it is a judgment the script cannot make.
    """
    out: list[str] = []
    sessions = ", ".join(s[:16].replace("T", " ") for s in results.sessions) or "not run yet"
    out.append(
        f"_Generated by `python -m legacylift.ai_review_eval`. Runs (UTC): {sessions}. "
        f"{results.runs} review{'s' if results.runs != 1 else ''} per program per model; timeout {results.timeout_seconds:g} s "
        "per call; no fallback between providers._"
    )
    out.append("")
    out.append("### Programs")
    out.append("")
    out.append(
        "| Program | Codebase | COBOL lines | Python lines | Review notes "
        "| Estimated prompt tokens | Verify before AI |"
    )
    out.append("| --- | --- | ---: | ---: | ---: | ---: | --- |")
    for b in results.baselines:
        out.append(
            f"| `{b.program}` | {b.codebase} | {b.cobol_lines} | {b.python_lines} | {b.notes} "
            f"| {b.estimated_tokens:,} | {_verify_word(b.verified, b.diff_lines)} |"
        )
    out.append("")
    if not results.attempts:
        out.append("_No reviews recorded yet: run the script with the API keys set._")
        if results.not_run:
            out.append("")
        for label, reason in results.not_run.items():
            out.append(f"- {label}: not run, {reason}.")
        return "\n".join(out).rstrip() + "\n"
    out.extend(_provider_table(results))
    out.extend(_program_table(results))
    out.extend(_error_list(results))
    if results.daily_limit_hits:
        out.append(
            f"OpenRouter's free daily limit (50 requests a day) stopped the run "
            f"{len(results.daily_limit_hits)} time(s). Those reviews are not counted above; "
            "they were sent again on a later day."
        )
        out.append("")
    out.extend(_fix_section(results, marks))
    out.extend(_other_fixes(results))
    return "\n".join(out).rstrip() + "\n"


def _provider_table(results: Results) -> list[str]:
    """Successes, errors, time, and tokens per provider and model."""
    lines = [
        "### Results by provider and model",
        "",
        (
            "| Provider / model | Reviews | OK | 503 | 429 | Timeout | Other errors "
            "| Median s (OK) | Max s (all) | Avg tokens in / out (OK) |"
        ),
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for label in results.targets:
        attempts = _for_label(results, label)
        if not attempts:
            reason = results.not_run.get(label, "not selected")
            lines.append(f"| {label} | not run: {reason} |||||||||")
            continue
        ok = [a for a in attempts if a.outcome == "ok"]
        counts = {name: sum(a.outcome == name for a in attempts) for name in ERROR_OUTCOMES}
        other = len(attempts) - len(ok) - sum(counts.values())
        median = f"{statistics.median(a.seconds for a in ok):.1f}" if ok else "-"
        longest = f"{max(a.seconds for a in attempts):.1f}" if attempts else "-"
        lines.append(
            f"| {label} | {len(attempts)} | {len(ok)} | {counts['503']} | {counts['429']} "
            f"| {counts['timeout']} | {other} | {median} | {longest} | {_tokens(ok)} |"
        )
    lines.append("")
    return lines


def _program_table(results: Results) -> list[str]:
    """Successful reviews and average concerns per model and program."""
    header = " | ".join(f"`{p}`" for p in results.programs)
    lines = [
        "### Successful reviews and concerns per review, by program",
        "",
        "Each cell is `successful/attempted (average concerns)`.",
        "",
        f"| Provider / model | {header} |",
        "| --- |" + " --- |" * len(results.programs),
    ]
    for label in results.targets:
        cells = []
        for program in results.programs:
            attempts = [a for a in _for_label(results, label) if a.program == program]
            ok = [a for a in attempts if a.findings is not None]
            if not attempts:
                cells.append("-")
                continue
            concerns = [len(a.findings.concerns) for a in ok if a.findings is not None]
            average = f" ({statistics.mean(concerns):.1f})" if concerns else ""
            cells.append(f"{len(ok)}/{len(attempts)}{average}")
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    lines.append("")
    return lines


def _error_list(results: Results) -> list[str]:
    """Each distinct error message, with how often it happened."""
    errors: dict[tuple[str, str, str], int] = {}
    for attempt in results.attempts:
        if attempt.outcome != "ok":
            key = (f"{attempt.provider} / {attempt.model}", attempt.outcome, attempt.message)
            errors[key] = errors.get(key, 0) + 1
    if not errors:
        return []
    order = {label: index for index, label in enumerate(results.targets)}
    lines = ["### Errors", "", "| Provider / model | Outcome | Times | Message |"]
    lines.append("| --- | --- | ---: | --- |")
    ranked = sorted(errors.items(), key=lambda item: (order.get(item[0][0], 99), item[0][1]))
    for (label, outcome, message), count in ranked:
        lines.append(f"| {label} | {outcome} | {count} | {_cell(message, 160)} |")
    lines.append("")
    return lines


def _fix_section(results: Results, marks: dict[tuple[str, ...], tuple[str, str]]) -> list[str]:
    """Concerns marked right or wrong, and suggestions that made verify pass."""
    fix = results.fix_program
    lines = [f"### `{fix}`: concerns and suggestions", ""]
    attempts = _fix_attempts(results)
    if not attempts:
        lines.append(f"No successful review of `{fix}` yet.")
        lines.append("")
        return lines
    lines.extend(
        [
            (
                "A person marks each concern `right` or `wrong` in "
                f"[`{CONCERNS_NAME}`]({CONCERNS_NAME}). Suggestions are applied with "
                "the app's Approve code; it refuses one whose Python lines are not one "
                "range (`cannot approve`). A suggestion counts as `pass` when approving "
                "it alone makes verify match. _All together_ approves every suggestion "
                "of that review that the app accepts, leaving out overlaps."
            ),
            "",
            (
                "| Provider / model | Run | Concerns | Right | Wrong | Not marked "
                "| Suggestions | Can approve | Pass alone | All together |"
            ),
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    detail = [
        (
            "| Provider / model | Run | # | COBOL lines | Python lines | Concern | Right? "
            "| Suggestion |"
        ),
        "| --- | ---: | ---: | --- | --- | --- | --- | --- |",
    ]
    for attempt in attempts:
        assert attempt.findings is not None
        key = (attempt.provider, attempt.model, attempt.program, str(attempt.run))
        alone = {c.concern: c for c in attempt.checks if c.concern >= 0}
        together = next((c for c in attempt.checks if c.concern < 0), None)
        right = wrong = 0
        for index, concern in enumerate(attempt.findings.concerns, start=1):
            mark = marks.get((*key, str(index)), ("", ""))[0]
            right += mark == "right"
            wrong += mark == "wrong"
            detail.append(
                f"| {attempt.provider} / {attempt.model} | {attempt.run} | {index} "
                f"| {_line_list(concern.cobol_lines)} | {_line_list(concern.python_lines)} "
                f"| {_cell(concern.detail, 140)} | {mark or 'not marked'} "
                f"| {_check_word(alone.get(index - 1), concern)} |"
            )
        total = len(attempt.findings.concerns)
        suggested = sum(c.suggestion is not None for c in attempt.findings.concerns)
        passed = sum(c.verified is True for c in alone.values())
        combined = (
            _verify_word(together.verified, together.diff_lines) if together else "no suggestions"
        )
        lines.append(
            f"| {attempt.provider} / {attempt.model} | {attempt.run} | {total} | {right} "
            f"| {wrong} | {total - right - wrong} | {suggested} | {len(alone)} | {passed} "
            f"| {combined} |"
        )
    lines.append("")
    lines.append("<details><summary>Every concern</summary>")
    lines.append("")
    lines.extend(detail)
    lines.append("")
    lines.append("</details>")
    lines.append("")
    return lines


def _other_fixes(results: Results) -> list[str]:
    """For other programs that fail verify: reviews whose suggestions fixed them."""
    failing = [
        b.program
        for b in results.baselines
        if b.verified is False and b.program != results.fix_program
    ]
    if not failing:
        return []
    lines = [
        "### Other programs that fail verify before AI",
        "",
        "Reviews where one suggestion alone, or all suggestions together, made verify match.",
        "",
        (
            "| Provider / model | Program | Successful reviews | One suggestion passed "
            "| All together passed |"
        ),
        "| --- | --- | ---: | ---: | ---: |",
    ]
    for label in results.targets:
        for program in failing:
            ok = [a for a in _for_label(results, label) if a.program == program and a.findings]
            if not ok:
                continue
            alone = sum(any(c.verified for c in a.checks if c.concern >= 0) for a in ok)
            together = sum(any(c.verified for c in a.checks if c.concern < 0) for a in ok)
            lines.append(f"| {label} | `{program}` | {len(ok)} | {alone} | {together} |")
    lines.append("")
    return lines


def _for_label(results: Results, label: str) -> list[Attempt]:
    """Attempts for one ``provider / model``."""
    return [a for a in results.attempts if f"{a.provider} / {a.model}" == label]


def _tokens(attempts: Sequence[Attempt]) -> str:
    """Average reported input and output tokens, or ``not reported``."""
    prompt = [a.prompt_tokens for a in attempts if a.prompt_tokens is not None]
    output = [a.completion_tokens for a in attempts if a.completion_tokens is not None]
    if not prompt and not output:
        return "not reported" if attempts else "-"
    left = f"{statistics.mean(prompt):,.0f}" if prompt else "?"
    right = f"{statistics.mean(output):,.0f}" if output else "?"
    return f"{left} / {right}"


def _verify_word(verified: bool | None, diff_lines: int | None) -> str:
    """``match``, ``mismatch (N output lines differ)``, or ``not run``."""
    if verified is None:
        return "not run"
    if verified:
        return "match"
    if diff_lines:
        return f"mismatch ({diff_lines} output lines differ)"
    return "mismatch"


def _diff_lines(diff: str) -> int:
    """Count ``+`` and ``-`` lines in a unified diff, headers excluded."""
    return sum(
        1 for line in diff.splitlines() if line[:1] in "+-" and not line.startswith(("+++", "---"))
    )


def _line_list(numbers: Sequence[int]) -> str:
    """``3-5, 9`` style list, or ``-``."""
    return ", ".join(str(n) for n in numbers) if numbers else "-"


def _cell(text: str, limit: int) -> str:
    """One table cell: one line, pipes escaped, shortened."""
    return _short(" ".join(text.split()), limit).replace("|", "\\|")


def _short(text: str, limit: int) -> str:
    """``text`` cut to ``limit`` characters with an ellipsis."""
    return text if len(text) <= limit else f"{text[: limit - 3]}..."


def write_report(results: Results, report: Path, concerns: Path) -> None:
    """Replace the generated part of ``evaluation.md``.

    Args:
        results: The evaluation.
        report: ``docs/evaluation.md``. It must contain both markers.
        concerns: The concerns CSV, for people's marks.

    Raises:
        ValueError: The report has no ``ai-review`` markers.
    """
    text = report.read_text(encoding="utf-8")
    start, end = text.find(START_MARK), text.find(END_MARK)
    if start == -1 or end < start:
        raise ValueError(f"{report} needs the lines {START_MARK} and {END_MARK}.")
    body = render(results, load_marks(concerns))
    updated = f"{text[: start + len(START_MARK)]}\n{body}{text[end:]}"
    report.write_text(updated, encoding="utf-8")


def pick_runner(choice: str, settings: Settings) -> Runner | None:
    """Return the verify runner: the runner container, local ``cobc``, or none.

    Args:
        choice: ``auto``, ``remote``, ``local``, or ``off``.
        settings: ``LEGACYLIFT_ENABLE_RUNNER`` and the runner URL and token.

    Returns:
        A runner, or ``None`` when verify should be skipped.
    """
    remote = RunnerClient(settings.runner_url, token=settings.runner_token)
    if choice == "remote":
        return remote
    if choice == "local":
        return LocalRunner()
    if choice == "off":
        return None
    if settings.enable_runner:
        return remote
    return LocalRunner() if shutil.which("cobc") else None


def default_docs() -> Path:
    """The repository's ``docs`` folder, from a checkout or ``/app`` in Docker."""
    candidates = [
        Path(__file__).resolve().parents[3] / "docs",
        Path.cwd() / "docs",
        Path.cwd().parent / "docs",
    ]
    return next((path for path in candidates if path.is_dir()), candidates[0])


def main(argv: Sequence[str] | None = None) -> int:
    """Run the evaluation from the command line.

    Args:
        argv: Arguments without the program name.

    Returns:
        The exit code.
    """
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("--runs", type=int, default=DEFAULT_RUNS)
    parser.add_argument(
        "--programs",
        nargs="+",
        default=[f"{c}:{p}" for c, p in DEFAULT_PROGRAMS],
        help="codebase:PROGRAM.cbl pairs (codebases: bank, shop)",
    )
    parser.add_argument("--fix-program", default=DEFAULT_FIX_PROGRAM)
    parser.add_argument(
        "--providers", nargs="+", choices=["gemini", "groq", "openrouter"], default=None
    )
    parser.add_argument("--runner", choices=["auto", "remote", "local", "off"], default="auto")
    parser.add_argument("--timeout", type=float, default=None, help="seconds per call")
    parser.add_argument("--pause", type=float, default=2.0, help="seconds between calls")
    parser.add_argument("--docs", type=Path, default=None, help="the repository's docs folder")
    parser.add_argument("--fresh", action="store_true", help="discard recorded reviews")
    parser.add_argument("--report-only", action="store_true", help="only rewrite the report")
    args = parser.parse_args(argv)

    docs = args.docs or default_docs()
    results_path = docs / RESULTS_NAME
    concerns_path = docs / CONCERNS_NAME
    report_path = docs / REPORT_NAME

    if args.report_only:
        results = Results.model_validate_json(results_path.read_text(encoding="utf-8"))
        forget_daily_limits(results)
        write_concerns(results, concerns_path)
        write_report(results, report_path, concerns_path)
        print(f"Rewrote {report_path} and {concerns_path}.")
        return 0

    settings = Settings()
    timeout = args.timeout or settings.gemini_timeout_seconds
    pairs = [tuple(item.split(":", 1)) for item in args.programs]
    if any(len(pair) != 2 for pair in pairs):
        parser.error("--programs takes codebase:PROGRAM.cbl pairs")
    programs = [(pair[0], pair[1]) for pair in pairs]
    subjects = load_subjects(programs)
    targets = picker_targets()
    if args.providers:
        targets = [t for t in targets if t.provider in args.providers]
    ready, not_run = configured_targets(targets, settings)

    if results_path.is_file() and not args.fresh:
        results = Results.model_validate_json(results_path.read_text(encoding="utf-8"))
        forgotten = forget_daily_limits(results)
        if forgotten:
            print(f"Will send again {forgotten} OpenRouter reviews stopped by the daily limit.")
        if results.runs != args.runs or results.programs != [p for _, p in programs]:
            parser.error(
                f"{results_path} was recorded with other --runs or --programs; "
                "pass the same values or --fresh."
            )
    else:
        results = Results(
            runs=args.runs,
            programs=[p for _, p in programs],
            fix_program=args.fix_program,
            timeout_seconds=timeout,
            targets=[t.label for t in picker_targets()],
        )
    for target in ready:
        results.not_run.pop(target.label, None)
    results.not_run.update(not_run)
    for label, reason in not_run.items():
        print(f"Skipping {label}: {reason}.")

    verifier = Verifier(pick_runner(args.runner, settings))
    results.baselines = [baseline(subject, verifier) for subject in subjects]
    for b in results.baselines:
        print(
            f"{b.program}: {b.notes} review notes, ~{b.estimated_tokens:,} tokens, "
            f"verify before AI: {_verify_word(b.verified, b.diff_lines)}"
        )
    session = datetime.now(UTC).isoformat(timespec="seconds")
    before_count = len(results.attempts)

    def save(current: Results) -> None:
        results_path.parent.mkdir(parents=True, exist_ok=True)
        results_path.write_text(current.model_dump_json(indent=2) + "\n", encoding="utf-8")

    save(results)
    clients = ProviderClients(settings, timeout)
    evaluate(
        subjects,
        ready,
        runs=args.runs,
        fix_program=results.fix_program,
        call=clients,
        verifier=verifier,
        results=results,
        save=save,
        before=clients.wait_for,
        pause=args.pause,
    )
    if len(results.attempts) > before_count:
        results.sessions.append(session)
        save(results)
    write_concerns(results, concerns_path)
    write_report(results, report_path, concerns_path)
    print(f"Wrote {results_path}, {concerns_path}, and {report_path}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
