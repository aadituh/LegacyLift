"""Project routes under ``/api/projects``.

List, create, read, and delete projects; upload and remove files; analyze,
describe, convert, verify, and ask a translation provider for a second review;
read runs. Gemini remains the default provider.

Each route reads the request, calls one ``ProjectService`` method, and returns
a body from ``schemas.py``. Service errors become 4xx responses through the
handler in ``main.py``.

Route docstrings: the text before ``\\f`` appears on the /docs page; the rest is
for developers only. Every route with ``{project_id}`` gets the project through
``ProjectDep``, which answers 404 when it does not exist.
"""

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, File, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from legacylift.dependencies import ActiveUserDep, ProjectDep, ProjectServiceDep
from legacylift.models import Project, Run, RunStatus
from legacylift.providers.router import parse_model_choice
from legacylift.providers.types import GroqSnapshot
from legacylift.responses import python_attachment
from legacylift.schemas import (
    AIReviewResponse,
    AnalyzeResponse,
    ConvertResponse,
    CreateProjectRequest,
    DescribeResponse,
    FileEquivalenceResponse,
    GroqUsageResponse,
    ProjectListResponse,
    ProjectResponse,
    ProjectSummary,
    ReviewDecisionsRequest,
    RunsResponse,
    UploadResponse,
    VerifyResponse,
)
from legacylift.services.projects import file_counts
from legacylift.services.uploads import read_uploads

router = APIRouter(
    prefix="/api/projects",
    tags=["projects"],
    responses={404: {"description": "Project, file, or run not found"}},
)


# response_model=ProjectResponse sends the project without its runs.
@router.post("", response_model=ProjectResponse, status_code=201)
def create_project(
    body: CreateProjectRequest,
    service: ProjectServiceDep,
    user: ActiveUserDep,
) -> Project:
    """Create an empty project.

    \f
    Raises:
        InvalidInputError: The name is only spaces (400).
        UnauthenticatedError: Login is required and the token is missing or bad (401).
    """
    owner_id = user.id if user is not None else None
    return service.create_project(body.name, owner_id=owner_id)


@router.get("")
def list_projects(service: ProjectServiceDep, user: ActiveUserDep) -> ProjectListResponse:
    """List this account's projects, newest first, with file counts and the last run.

    Another account's projects are left out. With no token, only projects that
    have no owner are listed.
    """
    if user is None:
        projects = [project for project in service.list_projects() if project.owner_id is None]
    else:
        projects = service.list_projects(user.id)
    summaries = [
        ProjectSummary(
            id=project.id,
            name=project.name,
            created_at=project.created_at,
            last_run=project.runs[-1] if project.runs else None,
            **file_counts(project).model_dump(),
        )
        for project in projects
    ]
    return ProjectListResponse(projects=summaries)


@router.post("/demo", response_model=ProjectResponse, status_code=201)
def create_demo_project(service: ProjectServiceDep, user: ActiveUserDep) -> Project:
    """Create a new project with sample files for API exploration."""
    owner_id = user.id if user is not None else None
    return service.create_demo_project(owner_id)


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(project: ProjectDep) -> Project:
    """Return a project and the content of its files."""
    return project


@router.delete("/{project_id}", status_code=204)
def delete_project(project: ProjectDep, service: ProjectServiceDep) -> None:
    """Delete a project with its files and runs."""
    service.delete_project(project)


@router.post("/{project_id}/files")
async def upload_files(
    project: ProjectDep,
    service: ProjectServiceDep,
    files: Annotated[list[UploadFile], File()],
) -> UploadResponse:
    """Add .cbl, .cob, .cpy, or .dat files to a project.

    Send the files as multipart form data in the field `files`. If any file is
    rejected, none are added.

    \f
    Raises:
        InvalidInputError: See ``ProjectService.add_files`` (400).

    Example:
        ``curl -F files=@PAY.cbl -F files=@PAY.cpy http://127.0.0.1:8000/api/projects/<id>/files``
    """
    uploads = await read_uploads(files)
    added = await run_in_threadpool(service.add_files, project, uploads)
    return UploadResponse(project_id=project.id, files=added)


@router.delete("/{project_id}/files/{file_id}", status_code=204)
def delete_file(project: ProjectDep, service: ProjectServiceDep, file_id: str) -> None:
    """Remove one file from a project. Saved runs keep their results.

    \f
    Raises:
        NotFoundError: The project has no file with that ID (404).
    """
    service.delete_file(project, file_id)


@router.post(
    "/{project_id}/analyze",
    response_model=AnalyzeResponse,
    responses={
        200: {
            "description": (
                "File counts, COPY/CALL/PERFORM links, unresolved names, "
                "and per-program fields/paragraphs."
            ),
            "content": {
                "application/json": {
                    "example": {
                        "project_id": "1",
                        "run_id": "1",
                        "status": "analyzed",
                        "program_count": 3,
                        "copybook_count": 2,
                        "data_file_count": 0,
                        "dependencies": [
                            {
                                "source": "BANKMAIN.cbl",
                                "target": "ACCTDEF.cpy",
                                "kind": "copy",
                                "line": 41,
                            },
                            {
                                "source": "BANKMAIN.cbl",
                                "target": "TXNPOST.cbl",
                                "kind": "call",
                                "line": 116,
                            },
                            {
                                "source": "BANKMAIN.cbl:MAIN-LOGIC",
                                "target": "LOAD-ACCOUNTS",
                                "kind": "perform",
                                "line": 74,
                            },
                        ],
                        "unresolved": [],
                        "programs": [
                            {
                                "source_name": "BANKMAIN.cbl",
                                "program_id": "BANKMAIN",
                                "fields": [
                                    {
                                        "level": "01",
                                        "name": "WS-ACCOUNT-COUNT",
                                        "picture": "9(3)",
                                        "value": "0",
                                        "occurs": None,
                                        "line": 48,
                                        "parent": None,
                                        "section": "WORKING-STORAGE",
                                    }
                                ],
                                "paragraphs": [
                                    {
                                        "name": "MAIN-LOGIC",
                                        "start_line": 72,
                                        "end_line": 78,
                                    }
                                ],
                            }
                        ],
                    }
                }
            },
        }
    },
)
def analyze_project(project: ProjectDep, service: ProjectServiceDep) -> AnalyzeResponse:
    """Count files, resolve COPY/CALL/PERFORM links, and list fields/paragraphs.

    Use the result to see which copybooks and callees belong with a program before
    convert. OpenAPI example is in ``/docs`` under this route.

    \f
    Raises:
        ProjectStateError: The project has no files (400).
    """
    run, counts = service.analyze(project)
    return AnalyzeResponse(
        project_id=project.id,
        run_id=run.id,
        status=run.status,
        **counts.model_dump(),
        dependencies=run.dependencies,
        unresolved=run.unresolved,
        programs=run.programs,
    )


@router.post("/{project_id}/describe")
def describe_project(
    project: ProjectDep,
    service: ProjectServiceDep,
    mode: str = "auto",
    groq_model: str | None = None,
    openrouter_model: str | None = None,
) -> DescribeResponse:
    """Describe how the project's programs fit together.

    ``mode`` chooses auto routing or one provider. Large descriptions stay on Gemini.

    \f
    Raises:
        ProjectStateError: The project has no programs, or the API key is unset (400).
        InvalidInputError: ``mode`` or a model id is not usable (400).
    """
    described = service.describe(project, parse_model_choice(mode, groq_model, openrouter_model))
    return DescribeResponse(project_id=project.id, **described.model_dump())


@router.post("/{project_id}/convert")
def convert_project(project: ProjectDep, service: ProjectServiceDep) -> ConvertResponse:
    """Convert every .cbl and .cob file in the project to Python.

    The result is saved; `GET /api/projects/{project_id}/runs/{run_id}` returns it again.

    \f
    Raises:
        ProjectStateError: The project has no programs (400).
        ConversionError: A program cannot be converted (400).
    """
    run = service.convert(project)
    return ConvertResponse(project_id=project.id, run_id=run.id, status=run.status, files=run.files)


@router.post("/{project_id}/verify")
def verify_project(project: ProjectDep, service: ProjectServiceDep) -> VerifyResponse:
    """Run each main program as COBOL and as Python in the runner, and compare stdout.

    Status is ``verified`` when every program matches, ``mismatch`` when any
    differ, and ``not_verified`` when the runner is off or unreachable. Each
    file has both outputs and a ``diff``.

    \f
    Raises:
        ProjectStateError: The project has never been converted (400).
    """
    run = service.verify(project)
    if run.status == RunStatus.VERIFIED:
        passed: bool | None = True
        note = "COBOL and Python outputs matched for every program."
    elif run.status == RunStatus.MISMATCH:
        passed = False
        note = "COBOL and Python outputs differed, or a program failed to run."
    else:
        passed = None
        reason = run.checks[0].error if run.checks else None
        note = f"Outputs were not compared. {reason or ''}".strip()
    return VerifyResponse(
        project_id=project.id,
        run_id=run.id,
        status=run.status,
        passed=passed,
        note=note,
        files=[
            FileEquivalenceResponse(
                source_name=check.source_name,
                python_name=check.python_name,
                equivalent=check.equivalent,
                cobol_stdout=check.cobol_stdout,
                python_stdout=check.python_stdout,
                error=check.error,
                diff=check.diff,
            )
            for check in run.checks
        ],
    )


@router.post("/{project_id}/ai-review")
def review_project(
    project: ProjectDep,
    service: ProjectServiceDep,
    mode: str = "auto",
    groq_model: str | None = None,
    openrouter_model: str | None = None,
) -> AIReviewResponse:
    """Compare each program with its Python.

    ``mode=auto`` is the default: small prompts can use Groq, and Gemini remains
    the fallback. Returns matches and concerns. Status is `clear` or `concerns`.
    ``routing_note`` says which provider was chosen.

    \f
    Raises:
        ProjectStateError: The API key is unset, or the project has not been converted (400).
        InvalidInputError: ``mode`` or a model id is not usable (400).
        ProviderLimitError: OpenRouter was selected and the local cap is already spent (429).
        AIReviewError: Every provider in the order failed (502).
    """
    outcome = service.ai_review(project, parse_model_choice(mode, groq_model, openrouter_model))
    return AIReviewResponse(
        project_id=project.id,
        run_id=outcome.run.id,
        status=outcome.run.status,
        model=outcome.model,
        files=outcome.run.reviews,
        provider=outcome.provider,
        routing_note=outcome.routing_note,
        groq_usage=_groq_usage(outcome.groq_usage),
    )


def _groq_usage(snapshot: GroqSnapshot | None) -> GroqUsageResponse | None:
    """Copy a Groq snapshot into the response model."""
    if snapshot is None:
        return None
    return GroqUsageResponse.model_validate(asdict(snapshot))


@router.post("/{project_id}/review-decisions")
def save_review_decisions(
    project: ProjectDep,
    service: ProjectServiceDep,
    body: ReviewDecisionsRequest,
) -> Run:
    """Approve or decline AI suggestions and save the reviewed Python.

    The convert run stays unchanged. Each decision names a concern by its
    Python file and line numbers. Approve replaces those lines with the
    suggestion from the AI review. Decline keeps the rule-based lines.

    \f
    Raises:
        ProjectStateError: The project has not been converted or reviewed (400).
        InvalidInputError: A decision does not match a concern, or an approval
            has no safe suggestion or names lines outside the file (400).
    """
    return service.decide(project, body.decisions)


@router.post("/{project_id}/review-decisions/restore")
def restore_reviewed_python(project: ProjectDep, service: ProjectServiceDep) -> Run:
    """Save the rule-based Python again, with no approve or decline choices.

    \f
    Raises:
        ProjectStateError: The project has not been converted (400).
    """
    return service.restore(project)


@router.get("/{project_id}/runs")
def list_runs(project: ProjectDep) -> RunsResponse:
    """List the project's runs, oldest first, without generated files."""
    return RunsResponse(project_id=project.id, runs=list(project.runs))


@router.get("/{project_id}/runs/{run_id}")
def get_run(project: ProjectDep, service: ProjectServiceDep, run_id: str) -> Run:
    """Return one run. For a convert run, this includes the generated Python."""
    return service.get_run(project, run_id)


@router.get("/{project_id}/runs/{run_id}/files/{python_name}")
def download_run_file(
    project: ProjectDep,
    service: ProjectServiceDep,
    run_id: str,
    python_name: str,
) -> Response:
    """Download one Python file saved on a convert or human-review run.

    \f
    Args:
        project: The project from the URL.
        service: The project workflow.
        run_id: The convert run's ID.
        python_name: The generated file name, such as ``PAY.py``.

    Returns:
        The ``.py`` file as an attachment.

    Raises:
        NotFoundError: Unknown run, a run with no Python, or an unknown file (404).
    """
    converted = service.python_file(project, run_id, python_name)
    return python_attachment(converted.python_name, converted.python)
