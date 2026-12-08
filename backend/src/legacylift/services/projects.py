"""Project workflow: ``ProjectService`` and its helpers.

Create, list, and delete projects; add and remove files; record analyze,
convert, and verify runs. Describe and AI review call the translation router.
Gemini remains the default provider. Describe does not save a run.

Every change follows the same pattern: change the ``Project``, then
``store.save(project)``. A lock makes changes happen one at a time, because
FastAPI runs routes on several threads. New files and runs get the project's
next number as their ID (``"1"``, ``"2"``, ...).

Analyze parses programs for COPY/CALL/PERFORM links and a per-program field /
paragraph inventory (``analyzed``). Verify sends each main program and its
generated Python to the runner container (``services.verification``) and
records whether stdout matches (``verified`` / ``mismatch``), or
``not_verified`` when the runner is off or unreachable.
"""

import re
import threading
from dataclasses import dataclass
from itertools import pairwise

from legacylift.cobol import describe as describe_module
from legacylift.cobol.ai_review import (
    GEMINI_MODEL,
    ProgramFindings,
    build_prompt,
    drop_noop_suggestions,
    drop_unsafe_suggestions,
    ensure_known_todo_fixes,
    request_gemini_review,
)
from legacylift.cobol.dependencies import find_dependencies
from legacylift.cobol.describe import DependencyMap, describe_map
from legacylift.cobol.parser import ParsedProgram, parse_program
from legacylift.config import Settings
from legacylift.errors import InvalidInputError, NotFoundError, ProjectStateError
from legacylift.models import (
    AnalyzedField,
    AnalyzedParagraph,
    ConvertedProjectFile,
    DependencyLink,
    EquivalenceCheck,
    FileCounts,
    FileKind,
    FileReview,
    LineFinding,
    ProgramSummary,
    Project,
    ReviewAction,
    ReviewDecision,
    Run,
    RunKind,
    RunStatus,
    SourceFile,
    UnresolvedDependency,
)
from legacylift.providers import ModelChoice, TranslationRequest, Translator
from legacylift.providers.types import GroqSnapshot, TranslationResponse
from legacylift.sample_data import DEMO_FILES, DEMO_NAME
from legacylift.schemas import ProjectSummary
from legacylift.services.conversion import conversion_status, convert_file, python_file_name
from legacylift.services.uploads import KIND_BY_SUFFIX, RawUpload, decode_upload
from legacylift.services.verification import Runner, verify_project
from legacylift.storage import ProjectRepository, ProjectStore  # noqa: F401

MAX_PROJECT_FILES = 100


@dataclass
class AIReviewOutcome:
    """A saved AI review plus the routing note for the UI.

    Attributes:
        run: The saved review run.
        model: Model id that produced the findings.
        provider: ``gemini``, ``groq``, or ``openrouter``.
        routing_note: One line per program, including any fallback.
        groq_usage: Latest Groq snapshot, if the translator recorded one.
    """

    run: Run
    model: str
    provider: str
    routing_note: str
    groq_usage: GroqSnapshot | None


def program_summaries(parsed: list[ParsedProgram]) -> list[ProgramSummary]:
    """Build per-program field and paragraph summaries for the analyze response.

    Args:
        parsed: Programs already parsed for dependency discovery.

    Returns:
        One ``ProgramSummary`` per program, in the same order as ``parsed``.
    """
    summaries: list[ProgramSummary] = []
    for program in parsed:
        summaries.append(
            ProgramSummary(
                source_name=program.name,
                program_id=program.program_id,
                fields=[
                    AnalyzedField(
                        level=field.level,
                        name=field.name,
                        picture=field.picture,
                        value=field.value,
                        occurs=field.occurs,
                        line=field.line,
                        parent=field.parent,
                        section=field.section,
                    )
                    for field in program.fields
                ],
                paragraphs=[
                    AnalyzedParagraph(
                        name=paragraph.name,
                        start_line=paragraph.start_line,
                        end_line=paragraph.end_line,
                    )
                    for paragraph in program.paragraphs
                ],
            )
        )
    return summaries


def file_counts(project: Project) -> FileCounts:
    """Count a project's files by kind.

    Args:
        project: The project.

    Returns:
        How many programs, copybooks, and data files it has.

    Example:
        >>> file_counts(Project(id="1", name="Empty"))
        FileCounts(program_count=0, copybook_count=0, data_file_count=0)
    """
    kinds = [file.kind for file in project.files]
    return FileCounts(
        program_count=kinds.count(FileKind.PROGRAM),
        copybook_count=kinds.count(FileKind.COPYBOOK),
        data_file_count=kinds.count(FileKind.DATA),
    )


def _settings_for(gemini_api_key: str | None, timeout: float) -> Settings:
    """Build settings for a service that was not given a translator.

    Explicit ``None`` keys keep a developer machine's Groq or OpenRouter key
    from changing docstring examples and direct ``ProjectService`` calls.

    Args:
        gemini_api_key: Gemini key, or ``None``.
        timeout: Seconds one Gemini request may wait.

    Returns:
        Settings that do not read ``.env``.
    """
    return Settings(
        _env_file=None,
        database_url=None,
        gemini_api_key=gemini_api_key,
        gemini_timeout_seconds=timeout,
        groq_api_key=None,
        openrouter_api_key=None,
    )


class ProjectService:
    """The project workflow: create, list, upload, analyze, describe, convert, verify, review, delete.

    Routes call these methods. Each step is saved as a ``Run`` on the project;
    a convert run also keeps the generated Python.

    Example:
        >>> service = ProjectService(ProjectStore(data_dir=None, max_projects=10))
        >>> project = service.create_demo_project()
        >>> run = service.convert(project)
        >>> run.kind, run.status, run.files[0].python_name
        (<RunKind.CONVERT: 'convert'>, <RunStatus.REVIEW_REQUIRED: 'review_required'>, 'BANKMAIN.py')
        >>> service.get_run(project, run.id) is run
        True
    """

    def __init__(
        self,
        store: ProjectRepository,
        *,
        runner: Runner | None = None,
        gemini_api_key: str | None = None,
        gemini_timeout_seconds: float = 30,
        translator: Translator | None = None,
    ) -> None:
        """Create the service.

        Args:
            store: Where projects are kept and saved.
            runner: Where verify runs COBOL and Python; ``None`` turns verify off.
            gemini_api_key: Key for the dependency description and AI review.
                ``None`` rejects those routes.
            gemini_timeout_seconds: How long one Gemini request may wait.
            translator: Shared router. ``None`` builds one with only the Gemini
                key, which is what the docstring examples use.
        """
        self.store = store
        self.runner = runner
        self.gemini_api_key = gemini_api_key
        self.gemini_timeout_seconds = gemini_timeout_seconds
        self.translator = translator or Translator.from_settings(
            _settings_for(gemini_api_key, gemini_timeout_seconds)
        )
        self._lock = threading.Lock()

    def create_project(self, name: str, owner_id: str | None = None) -> Project:
        """Create and save an empty project.

        Args:
            name: The project name. Spaces at either end are removed.
            owner_id: Neon Auth user id that owns the project, when the request had a token.

        Returns:
            The new project.

        Raises:
            InvalidInputError: If the name is blank.

        Example:
            >>> service = ProjectService(ProjectStore(data_dir=None, max_projects=10))
            >>> project = service.create_project("  Payroll ")
            >>> project.id, project.name
            ('1', 'Payroll')
        """
        name = name.strip()
        if not name:
            raise InvalidInputError("Project name cannot be blank.")
        with self._lock:
            project = Project(id=self.store.next_id(), name=name, owner_id=owner_id)
            self.store.add(project)
        return project

    def create_demo_project(self, owner_id: str | None = None) -> Project:
        """Create and save a project holding the files in ``sample_data.DEMO_FILES``.

        Args:
            owner_id: Neon Auth user id that owns the project, when the request had a token.

        Returns:
            A project named ``October close`` with the 10 sample bank files
            (file IDs ``"1"`` to ``"10"``).
        """
        with self._lock:
            project = Project(id=self.store.next_id(), name=DEMO_NAME, owner_id=owner_id)
            for name, kind, content in DEMO_FILES:
                self._attach_file(project, name, kind, content)
            self.store.add(project)
        return project

    def get_project(self, project_id: str) -> Project:
        """Look up a project.

        Args:
            project_id: The ID returned when the project was created.

        Returns:
            The project.

        Raises:
            NotFoundError: If no project has that ID. Routes return 404.

        Example:
            >>> service = ProjectService(ProjectStore(data_dir=None, max_projects=10))
            >>> service.get_project(service.create_project("Payroll").id).name
            'Payroll'
        """
        project = self.store.get(project_id)
        if project is None:
            raise NotFoundError("Project not found.")
        return project

    def list_projects(self, owner_id: str | None = None) -> list[Project]:
        """Return every project, newest first.

        Args:
            owner_id: When set, only that Neon Auth account's projects. ``None`` returns all.

        Returns:
            The projects, most recently created first.

        Example:
            >>> service = ProjectService(ProjectStore(data_dir=None, max_projects=10))
            >>> _ = service.create_project("Old"), service.create_project("New")
            >>> [project.name for project in service.list_projects()]
            ['New', 'Old']
        """
        with self._lock:
            projects = self.store.all()[::-1]
        if owner_id is None:
            return projects
        return [project for project in projects if project.owner_id == owner_id]

    def list_project_summaries(
        self, owner_id: str | None = None, *, match_unowned: bool = False
    ) -> list[ProjectSummary]:
        """Return newest-first project summaries without loading file or run blobs."""
        with self._lock:
            return self.store.list_summaries(owner_id, match_unowned=match_unowned)

    def delete_project(self, project: Project) -> None:
        """Delete a project, its files, and its runs.

        Args:
            project: The project to delete.
        """
        with self._lock:
            self.store.delete(project.id)

    def delete_file(self, project: Project, file_id: str) -> None:
        """Remove one file from a project. Earlier runs keep their results.

        Args:
            project: The project.
            file_id: The ID returned when the file was uploaded.

        Raises:
            NotFoundError: If the project has no file with that ID.

        Example:
            >>> service = ProjectService(ProjectStore(data_dir=None, max_projects=10))
            >>> project = service.create_demo_project()
            >>> service.delete_file(project, project.files[2].id)
            >>> [file.name for file in project.files][:3]
            ['BANKMAIN.cbl', 'TXNPOST.cbl', 'FEESCHED.cbl']
        """
        with self._lock:
            self._refresh(project)
            for file in project.files:
                if file.id == file_id:
                    project.files.remove(file)
                    self.store.save(project)
                    return
        raise NotFoundError("File not found.")

    def get_run(self, project: Project, run_id: str) -> Run:
        """Look up one of a project's runs, including any generated Python.

        Args:
            project: The project.
            run_id: The ID returned when the step ran.

        Returns:
            The run.

        Raises:
            NotFoundError: If the project has no run with that ID.
        """
        for run in project.runs:
            if run.id == run_id:
                return run
        raise NotFoundError("Run not found.")

    def python_file(self, project: Project, run_id: str, python_name: str) -> ConvertedProjectFile:
        """Return one generated Python file from a convert run.

        Args:
            project: The project.
            run_id: The convert run's ID.
            python_name: The generated file name, such as ``PAY.py``.

        Returns:
            The saved conversion for that file.

        Raises:
            NotFoundError: The run does not exist, is not a convert run, or has
                no file with that name.

        Example:
            >>> service = ProjectService(ProjectStore(data_dir=None, max_projects=10))
            >>> project = service.create_demo_project()
            >>> analyze_run, _counts = service.analyze(project)
            >>> service.python_file(project, analyze_run.id, "BANKMAIN.py")
            Traceback (most recent call last):
                ...
            legacylift.errors.NotFoundError: That run has no generated Python.
            >>> run = service.convert(project)
            >>> service.python_file(project, run.id, "BANKMAIN.py").program_name
            'BANKMAIN'
        """
        run = self.get_run(project, run_id)
        for converted in run.files:
            if converted.python_name == python_name:
                return converted
        if run.kind not in {RunKind.CONVERT, RunKind.HUMAN_REVIEW}:
            raise NotFoundError("That run has no generated Python.")
        raise NotFoundError("Python file not found.")

    def add_files(self, project: Project, uploads: list[RawUpload]) -> list[SourceFile]:
        """Check uploaded files, then add and save all of them, or none.

        Args:
            project: The project to add to.
            uploads: The uploaded files.

        Returns:
            The new files, in upload order.

        Raises:
            InvalidInputError: If the project would have more than 100 files, a
                type is not ``.cbl``/``.cob``/``.cpy``/``.dat``, a name is already
                used (ignoring case), two programs would make the same ``.py``
                name, or a file fails ``decode_upload``.

        Example:
            >>> service = ProjectService(ProjectStore(data_dir=None, max_projects=10))
            >>> project = service.create_project("Payroll")
            >>> upload = RawUpload(name="PAY.cpy", data=b"01 PAY PIC 9.")
            >>> service.add_files(project, [upload])[0].kind
            <FileKind.COPYBOOK: 'copybook'>
            >>> service.add_files(project, [RawUpload(name="notes.txt", data=b"hi")])
            Traceback (most recent call last):
                ...
            legacylift.errors.InvalidInputError: notes.txt must be .cbl, .cob, .cpy, or .dat.
        """
        with self._lock:
            self._refresh(project)
            if not uploads or len(project.files) + len(uploads) > MAX_PROJECT_FILES:
                raise InvalidInputError(f"A project needs 1 to {MAX_PROJECT_FILES} files.")

            # Names are compared in lowercase, so PAY.cbl and pay.CBL clash.
            taken_names = {file.name.casefold() for file in project.files}
            taken_python_names = {
                python_file_name(file.name).casefold()
                for file in project.files
                if file.kind == FileKind.PROGRAM
            }
            checked: list[tuple[str, FileKind, str]] = []  # (name, kind, text)
            for upload in uploads:
                kind = KIND_BY_SUFFIX.get(upload.suffix)
                if kind is None:
                    raise InvalidInputError(
                        f"{upload.name or 'File'} must be .cbl, .cob, .cpy, or .dat."
                    )
                if upload.name.casefold() in taken_names:
                    raise InvalidInputError(f"{upload.name} is already in this project.")
                taken_names.add(upload.name.casefold())
                if kind == FileKind.PROGRAM:
                    python_name = python_file_name(upload.name).casefold()
                    if python_name in taken_python_names:
                        raise InvalidInputError(
                            "COBOL program names must produce unique Python file names."
                        )
                    taken_python_names.add(python_name)
                checked.append((upload.name, kind, decode_upload(upload)))

            new_files = [self._attach_file(project, *file) for file in checked]
            self.store.save(project)
        return new_files

    def analyze(self, project: Project) -> tuple[Run, FileCounts]:
        """Parse programs for COPY/CALL/PERFORM links and field/paragraph summaries.

        Matches reference names to project files ignoring case and extension.
        Unmatched names are stored on the run as ``unresolved``. Each program
        also gets a ``ProgramSummary`` (fields + paragraphs) so clients know
        what to convert together.

        Args:
            project: The project to analyze.

        Returns:
            The saved run (status ``ANALYZED``), and the file counts.

        Raises:
            ProjectStateError: If the project has no files.

        Example:
            >>> service = ProjectService(ProjectStore(data_dir=None, max_projects=10))
            >>> run, counts = service.analyze(service.create_demo_project())
            >>> run.status, counts.program_count, counts.copybook_count, counts.data_file_count
            (<RunStatus.ANALYZED: 'analyzed'>, 6, 3, 2)
            >>> run.programs[0].program_id
            'BANKMAIN'
        """
        with self._lock:
            self._refresh(project)
        if not project.files:
            raise ProjectStateError("Upload files before analyzing.")

        parsed = [
            parse_program(file.name, file.content)
            for file in project.files
            if file.kind == FileKind.PROGRAM
        ]
        catalog = [file.name for file in project.files]
        deps, unresolved = find_dependencies(parsed, catalog)
        run = self._save_run(
            project,
            RunKind.ANALYZE,
            RunStatus.ANALYZED,
            dependencies=[
                DependencyLink(
                    source=d.source,
                    target=d.target,
                    kind=d.kind.value,
                    line=d.line,
                )
                for d in deps
            ],
            unresolved=[
                UnresolvedDependency(
                    source=u.source,
                    name=u.name,
                    kind=u.kind.value,
                    line=u.line,
                )
                for u in unresolved
            ],
            programs=program_summaries(parsed),
        )
        return run, file_counts(project)

    def describe(self, project: Project, choice: ModelChoice | None = None) -> DependencyMap:
        """Describe each program and the data they share.

        Args:
            project: The project to describe.
            choice: Auto, or a provider the user selected. ``None`` is auto.
                Large prompts still use the existing Gemini description client.

        Returns:
            The plain-language map.

        Raises:
            ProjectStateError: The project has no files or no programs, or the
                Gemini key is unset.
        """
        with self._lock:
            self._refresh(project)
        if not project.files:
            raise ProjectStateError("Upload files before analyzing.")
        programs = [file for file in project.files if file.kind == FileKind.PROGRAM]
        if not programs:
            raise ProjectStateError("Upload a .cbl or .cob program before describing it.")
        if not project.owner_id:
            raise ProjectStateError("Sign in and use an owned project before describing it.")
        selected = choice or ModelChoice()
        self._require_provider_key(selected)
        parsed = [parse_program(file.name, file.content) for file in programs]
        catalog = [file.name for file in project.files]

        def send(prompt: str, api_key: str) -> str:
            response = self.translator.translate(
                TranslationRequest(prompt=prompt, purpose="text"),
                selected,
                gemini=lambda request: TranslationResponse(
                    text=describe_module.complete(request.prompt, api_key),
                    provider="gemini",
                    model=describe_module.GEMINI_MODEL,
                ),
            )
            return response.text

        return describe_map(
            parsed,
            catalog,
            api_key=self.gemini_api_key or "__provider_routed__",
            complete_prompt=send,
        )

    def convert(self, project: Project) -> Run:
        """Convert every program in a project and save the results in a convert run.

        Copybooks and data files are skipped.

        Args:
            project: The project to convert.

        Returns:
            The saved run. ``run.files`` holds one result per program. The run's
            status is ``REVIEW_REQUIRED`` if any file has notes, otherwise ``DRAFT``.

        Raises:
            ProjectStateError: If the project has no ``.cbl`` or ``.cob`` files.
            ConversionError: If a program cannot be converted.
        """
        with self._lock:
            self._refresh(project)
        programs = [file for file in project.files if file.kind == FileKind.PROGRAM]
        if not programs:
            raise ProjectStateError("Upload a .cbl or .cob program before converting.")

        copybooks = {
            file.name: file.content for file in project.files if file.kind == FileKind.COPYBOOK
        }
        converted_files = []
        for program in programs:
            converted = convert_file(program.name, program.content, copybooks=copybooks)
            converted_files.append(
                ConvertedProjectFile(
                    **converted.model_dump(),
                    source_file_id=program.id,
                    status=conversion_status(converted.notes),
                )
            )
        all_notes = [note for converted in converted_files for note in converted.notes]
        return self._save_run(
            project, RunKind.CONVERT, conversion_status(all_notes), converted_files
        )

    def verify(self, project: Project) -> Run:
        """Run each main program as COBOL and as its generated Python, and compare stdout.

        Uses the latest human-review Python when that run is newer than the
        convert run, and otherwise the latest convert run's drafts. Both runs
        get the project's ``.dat`` files; the COBOL compiles with the programs
        it calls and the copybooks.
        Programs that another program calls get no check of their own. Status is
        ``verified`` when every check matches, ``mismatch`` when any differs or
        fails, and ``not_verified`` when the runner is off or unreachable.

        Args:
            project: The project to verify.

        Returns:
            The saved verify run (with ``checks`` filled in).

        Raises:
            ProjectStateError: If the project has never been converted.

        Example:
            >>> service = ProjectService(ProjectStore(data_dir=None, max_projects=10))
            >>> project = service.create_demo_project()
            >>> service.verify(project)
            Traceback (most recent call last):
                ...
            legacylift.errors.ProjectStateError: Convert the project before requesting verification.
        """
        with self._lock:
            self._refresh(project)
        latest = self._python_to_verify(project)
        status, checks = verify_project(self.runner, project, latest.files)
        return self._save_run(project, RunKind.VERIFY, status, checks=checks)

    def decide(self, project: Project, choices: list[ReviewDecision]) -> Run:
        """Save approve and decline choices on a copy of the rule-based Python.

        Each choice names a concern from the latest AI review. Approve replaces
        that concern's Python lines with the review's suggestion. Decline leaves
        those lines as the converter wrote them. The convert run is not changed.

        Args:
            project: The project. It must already have a convert run and an AI review.
            choices: The full set of decisions to record. A later call starts again
                from the convert draft.

        Returns:
            The saved human-review run. ``files`` is the reviewed Python.
            ``decisions`` is the recorded choices.

        Raises:
            ProjectStateError: The project has not been converted or reviewed.
            InvalidInputError: A choice does not match a concern, approves a
                concern with no safe suggestion, or names lines the file does
                not have.
        """
        with self._lock:
            self._refresh(project)
        draft = self._latest_convert(project)
        review_run = self._ai_review_after(project, draft)
        prior = self._prior_human_review_decisions(project, draft)
        combined = _merge_review_choices(review_run.reviews, prior, choices)
        recorded = _recorded_decisions(review_run.reviews, combined)
        files: list[ConvertedProjectFile] = []
        for converted in draft.files:
            file_decisions = [
                decision for decision in recorded if decision.python_name == converted.python_name
            ]
            updated_python = _apply_decisions(converted.python, file_decisions)
            updated_notes = _remaining_notes(converted.python, updated_python, converted.notes)
            files.append(
                converted.model_copy(
                    update={
                        "python": updated_python,
                        "notes": updated_notes,
                        "status": conversion_status(updated_notes),
                    }
                )
            )
        needs_review = any(f.notes for f in files) or _suggestion_left_unapproved(
            review_run.reviews, recorded
        )
        status = RunStatus.REVIEW_REQUIRED if needs_review else RunStatus.DRAFT
        return self._save_run(project, RunKind.HUMAN_REVIEW, status, files, decisions=recorded)

    def restore(self, project: Project) -> Run:
        """Save the rule-based draft again, with no approve or decline choices.

        Args:
            project: The project. It must already have a convert run.

        Returns:
            A human-review run whose Python matches the latest convert run.

        Raises:
            ProjectStateError: The project has not been converted.
        """
        with self._lock:
            self._refresh(project)
        draft = self._latest_convert(project)
        files = [converted.model_copy(deep=True) for converted in draft.files]
        return self._save_run(project, RunKind.HUMAN_REVIEW, draft.status, files, decisions=[])

    def _latest_convert(self, project: Project) -> Run:
        """Return the latest convert run that has generated Python.

        Raises:
            ProjectStateError: There is no convert run, or it has no Python.
        """
        convert_runs = [run for run in project.runs if run.kind == RunKind.CONVERT]
        if not convert_runs:
            raise ProjectStateError("Convert the project before reviewing its Python.")
        latest = convert_runs[-1]
        if not latest.files:
            raise ProjectStateError("The last convert run has no generated Python.")
        return latest

    def _python_to_verify(self, project: Project) -> Run:
        """Return the Python verify should run.

        A human review saved after the latest convert run wins. Restore is one
        of those runs, so it sends verify back to the rule-based draft.

        Raises:
            ProjectStateError: The project has not been converted.
        """
        convert_runs = [run for run in project.runs if run.kind == RunKind.CONVERT]
        if not convert_runs:
            raise ProjectStateError("Convert the project before requesting verification.")
        latest = convert_runs[-1]
        if not latest.files:
            raise ProjectStateError("The last convert run has no generated Python to verify.")
        index = project.runs.index(latest)
        reviewed = [
            run
            for run in project.runs[index + 1 :]
            if run.kind == RunKind.HUMAN_REVIEW and run.files
        ]
        return reviewed[-1] if reviewed else latest

    def _prior_human_review_decisions(self, project: Project, draft: Run) -> list[ReviewDecision]:
        """Return decisions from the latest human review saved after ``draft``."""
        index = project.runs.index(draft)
        reviews = [run for run in project.runs[index + 1 :] if run.kind == RunKind.HUMAN_REVIEW]
        return list(reviews[-1].decisions) if reviews else []

    def _ai_review_after(self, project: Project, draft: Run) -> Run:
        """Return the latest AI review saved after ``draft``.

        Raises:
            ProjectStateError: No AI review follows the convert run.
        """
        index = project.runs.index(draft)
        reviews = [
            run
            for run in project.runs[index + 1 :]
            if run.kind == RunKind.AI_REVIEW and run.reviews
        ]
        if not reviews:
            raise ProjectStateError(
                "Review the project before approving or declining a suggestion."
            )
        return reviews[-1]

    def ai_review(self, project: Project, choice: ModelChoice | None = None) -> AIReviewOutcome:
        """Compare each converted program with its Python draft.

        Auto mode sends a small prompt to Groq when Groq has budget, and
        otherwise uses OpenRouter or Gemini. Gemini still goes through
        ``request_gemini_review``. Status is ``clear`` when no file has
        concerns, otherwise ``concerns``.

        Args:
            project: The project to review. It must already have a convert run.
            choice: Auto, or a provider the user selected. ``None`` is auto.

        Returns:
            The saved run and the routing note. ``run.reviews`` holds one result
            per program.

        Raises:
            ProjectStateError: The project has not been converted, or the API key is unset.
            AIReviewError: Every selected provider failed, or Gemini timed out.
        """
        with self._lock:
            self._refresh(project)
        convert_runs = [run for run in project.runs if run.kind == RunKind.CONVERT]
        if not convert_runs:
            raise ProjectStateError("Convert the project before requesting an AI review.")
        selected = choice or ModelChoice()
        self._require_provider_key(selected)

        latest = convert_runs[-1]
        if not latest.files:
            raise ProjectStateError("The last convert run has no generated Python to review.")

        by_id = {file.id: file for file in project.files}
        reviews: list[FileReview] = []
        notes: list[str] = []
        models: list[str] = []
        providers: list[str] = []
        usage: GroqSnapshot | None = None
        for converted in latest.files:
            source = by_id.get(converted.source_file_id)
            if source is None or source.kind != FileKind.PROGRAM:
                raise ProjectStateError(
                    f"Source program {converted.source_name!r} is missing from the project."
                )
            response = self.translator.translate(
                TranslationRequest(
                    prompt=build_prompt(source.content, converted.python, converted.notes),
                    purpose="review",
                ),
                selected,
                gemini=self._gemini_review,
            )
            findings = drop_unsafe_suggestions(
                ProgramFindings.model_validate_json(response.text),
                converted.python,
            )
            findings = ensure_known_todo_fixes(
                findings,
                python_source=converted.python,
                notes=converted.notes,
            )
            findings = drop_noop_suggestions(findings, converted.python)
            reviews.append(
                FileReview(
                    source_name=converted.source_name,
                    python_name=converted.python_name,
                    matches=findings.matches,
                    concerns=findings.concerns,
                )
            )
            notes.append(f"{converted.source_name}: {response.routing_note}")
            models.append(response.model)
            providers.append(response.provider)
            usage = response.rate_limit_state or usage

        has_concerns = any(review.concerns for review in reviews)
        status = RunStatus.CONCERNS if has_concerns else RunStatus.CLEAR
        run = self._save_run(project, RunKind.AI_REVIEW, status, reviews=reviews)
        unique_models = list(dict.fromkeys(models))
        unique_providers = list(dict.fromkeys(providers))
        return AIReviewOutcome(
            run=run,
            model=unique_models[0] if len(unique_models) == 1 else ", ".join(unique_models),
            provider=unique_providers[0]
            if len(unique_providers) == 1
            else ", ".join(unique_providers),
            routing_note="\n".join(notes),
            groq_usage=usage,
        )

    def _require_provider_key(self, choice: ModelChoice) -> None:
        """Reject a review when the selected provider has no key.

        Auto still accepts Groq or OpenRouter when Gemini is unset. Gemini is
        required for an explicit Gemini choice, and for auto when it is the
        only configured provider.

        Raises:
            ProjectStateError: The provider that would run has no API key.
        """
        groq_key = self.translator.groq.api_key
        openrouter_key = self.translator.openrouter.api_key
        if choice.mode == "groq" and groq_key is None:
            raise ProjectStateError("Set LEGACYLIFT_GROQ_API_KEY before requesting an AI review.")
        if choice.mode == "openrouter" and openrouter_key is None:
            raise ProjectStateError(
                "Set LEGACYLIFT_OPENROUTER_API_KEY before requesting an AI review."
            )
        gemini_needed = choice.mode == "gemini" or (
            choice.mode == "auto" and groq_key is None and openrouter_key is None
        )
        if gemini_needed and self.gemini_api_key is None:
            raise ProjectStateError("Set LEGACYLIFT_GEMINI_API_KEY before requesting an AI review.")

    def _gemini_review(self, request: TranslationRequest) -> TranslationResponse:
        """Call the existing Gemini review client.

        The name ``request_gemini_review`` is looked up on this module so tests
        can replace it.
        """
        findings = request_gemini_review(
            request.prompt,
            api_key=self.gemini_api_key or "",
            timeout=self.gemini_timeout_seconds,
        )
        return TranslationResponse(
            text=findings.model_dump_json(),
            provider="gemini",
            model=GEMINI_MODEL,
        )

    def _refresh(self, project: Project) -> None:
        """Copy the latest saved state onto ``project``. The caller holds the lock.

        Args:
            project: The caller's copy. Left as is when the project was deleted
                or the store returned this same object.
        """
        saved = self.store.get(project.id)
        if saved is None or saved is project:
            return
        for name in Project.model_fields:
            setattr(project, name, getattr(saved, name))

    def _attach_file(self, project: Project, name: str, kind: FileKind, content: str) -> SourceFile:
        """Add a file with the project's next file ID. The caller holds the lock and saves.

        Returns:
            The new file.
        """
        project.files_added += 1
        file = SourceFile(id=str(project.files_added), name=name, kind=kind, content=content)
        project.files.append(file)
        return file

    def _save_run(
        self,
        project: Project,
        kind: RunKind,
        status: RunStatus,
        files: list[ConvertedProjectFile] | None = None,
        checks: list[EquivalenceCheck] | None = None,
        dependencies: list[DependencyLink] | None = None,
        unresolved: list[UnresolvedDependency] | None = None,
        programs: list[ProgramSummary] | None = None,
        reviews: list[FileReview] | None = None,
        decisions: list[ReviewDecision] | None = None,
    ) -> Run:
        """Record a step as the project's next run (IDs ``"1"``, ``"2"``, ...) and save.

        Returns:
            The new run.
        """
        with self._lock:
            self._refresh(project)
            run = Run(
                id=str(len(project.runs) + 1),
                kind=kind,
                status=status,
                files=files or [],
                checks=checks or [],
                dependencies=dependencies or [],
                unresolved=unresolved or [],
                programs=programs or [],
                reviews=reviews or [],
                decisions=decisions or [],
            )
            project.runs.append(run)
            self.store.save(project)
        return run


def _recorded_decisions(
    reviews: list[FileReview], choices: list[ReviewDecision]
) -> list[ReviewDecision]:
    """Match each choice to one AI concern and copy that concern's suggestion.

    Raises:
        InvalidInputError: A choice is repeated, names an unknown file or
            concern, or approves a concern that has no safe suggestion.
    """
    by_python = {review.python_name: review for review in reviews}
    seen: set[tuple[str, tuple[int, ...]]] = set()
    recorded: list[ReviewDecision] = []
    for choice in choices:
        key = (choice.python_name, tuple(sorted(choice.python_lines)))
        if key in seen:
            raise InvalidInputError("Each concern can be approved or declined once.")
        review = by_python.get(choice.python_name)
        if review is None:
            raise InvalidInputError(f"No AI review for {choice.python_name}.")
        concern = _matching_concern(review, choice.python_lines)
        if concern is None:
            raise InvalidInputError("That concern is not in the AI review.")
        suggestion = (concern.suggestion or "").strip() or None
        if choice.decision == ReviewAction.APPROVE and suggestion is None:
            raise InvalidInputError("That concern has no safe replacement.")
        seen.add(key)
        recorded.append(
            ReviewDecision(
                python_name=choice.python_name,
                python_lines=list(concern.python_lines),
                decision=choice.decision,
                suggestion=suggestion if choice.decision == ReviewAction.APPROVE else None,
            )
        )
    return recorded


def _matching_concern(review: FileReview, python_lines: list[int]) -> LineFinding | None:
    """Return the concern whose Python lines match ``python_lines``."""
    if not python_lines:
        return None
    wanted = sorted(python_lines)
    for concern in review.concerns:
        if sorted(concern.python_lines) == wanted:
            return concern
    for concern in review.concerns:
        span = sorted(concern.python_lines)
        if span and all(line in span for line in wanted):
            return concern
    return None


def _merge_review_choices(
    reviews: list[FileReview],
    prior: list[ReviewDecision],
    incoming: list[ReviewDecision],
) -> list[ReviewDecision]:
    """Overlay new choices on prior ones, keyed by the matching AI concern."""
    by_python = {review.python_name: review for review in reviews}
    merged: dict[tuple[str, tuple[int, ...]], ReviewDecision] = {}
    for decision in prior:
        review = by_python.get(decision.python_name)
        if review is None:
            continue
        concern = _matching_concern(review, decision.python_lines)
        if concern is None:
            continue
        key = (decision.python_name, tuple(sorted(concern.python_lines)))
        merged[key] = decision
    for choice in incoming:
        review = by_python.get(choice.python_name)
        if review is None:
            continue
        concern = _matching_concern(review, choice.python_lines)
        if concern is None:
            continue
        key = (choice.python_name, tuple(sorted(concern.python_lines)))
        merged[key] = choice
    return list(merged.values())


_TODO_NOTE_LINE = re.compile(r"^Line\s+(\d+):")


def _remaining_notes(original_python: str, updated_python: str, notes: list[str]) -> list[str]:
    """Drop resolved converter notes whose ``# TODO: COBOL line N:`` marker disappeared."""
    remaining: list[str] = []
    for note in notes:
        matched = _TODO_NOTE_LINE.match(note)
        if matched is not None:
            marker = f"# TODO: COBOL line {matched.group(1)}:"
            if marker in original_python and marker not in updated_python:
                continue
        remaining.append(note)
    return remaining


def _suggestion_left_unapproved(reviews: list[FileReview], recorded: list[ReviewDecision]) -> bool:
    """Return whether a concern still has a suggestion the reviewer did not approve."""
    approved = {
        (decision.python_name, tuple(sorted(decision.python_lines)))
        for decision in recorded
        if decision.decision == ReviewAction.APPROVE
    }
    for review in reviews:
        for concern in review.concerns:
            if not (concern.suggestion or "").strip():
                continue
            key = (review.python_name, tuple(sorted(concern.python_lines)))
            if key not in approved:
                return True
    return False


def _apply_decisions(python_source: str, decisions: list[ReviewDecision]) -> str:
    """Replace approved line ranges, starting at the bottom of the file.

    Raises:
        InvalidInputError: An approved range is empty, not contiguous, outside
            the file, or overlaps another approved range.
    """
    approved = [decision for decision in decisions if decision.decision == ReviewAction.APPROVE]
    spans = []
    line_count = len(python_source.splitlines())
    for decision in approved:
        start, end = _line_span(decision.python_lines, line_count)
        spans.append((start, end, decision.suggestion or ""))
    spans.sort()
    for previous, current in pairwise(spans):
        if current[0] <= previous[1]:
            raise InvalidInputError("Approved suggestions overlap.")
    lines = python_source.splitlines()
    for start, end, suggestion in reversed(spans):
        anchor = lines[start - 1] if start <= len(lines) else ""
        lines[start - 1 : end] = _reindent_suggestion(suggestion, anchor)
    text = "\n".join(lines)
    if python_source.endswith("\n"):
        text += "\n"
    return text


def _reindent_suggestion(suggestion: str, anchor_line: str) -> list[str]:
    """Shift ``suggestion`` so its outer block lines up with ``anchor_line``."""
    base = anchor_line[: len(anchor_line) - len(anchor_line.lstrip())]
    parts = suggestion.splitlines()
    if not parts:
        return [""]
    indents = [len(line) - len(line.lstrip()) for line in parts if line.strip()]
    reference = min(indents) if indents else 0
    out: list[str] = []
    for line in parts:
        if not line.strip():
            out.append("")
            continue
        depth = len(line) - len(line.lstrip()) - reference
        out.append(base + (" " * depth if depth > 0 else "") + line.lstrip())
    return out


def _line_span(python_lines: list[int], line_count: int) -> tuple[int, int]:
    """Return the inclusive 1-based span of one contiguous line range.

    Raises:
        InvalidInputError: The lines are empty, have a gap, or fall outside the file.
    """
    if not python_lines:
        raise InvalidInputError("Approve a suggestion only when it names Python lines.")
    ordered = sorted(set(python_lines))
    if ordered != list(range(ordered[0], ordered[-1] + 1)):
        raise InvalidInputError("Approve a suggestion only when its Python lines are one range.")
    if ordered[0] < 1 or ordered[-1] > line_count:
        raise InvalidInputError("That suggestion's Python lines fall outside the file.")
    return ordered[0], ordered[-1]
