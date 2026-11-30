"""NeonProjectStore against a real Postgres.

Set ``LEGACYLIFT_TEST_DATABASE_URL`` to a server where the role may create
databases. Each test makes its own empty database and drops it afterwards, so
existing data is never touched. Without the variable these tests are skipped.
"""

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import psycopg
import pytest
from psycopg import sql

from legacylift.cobol.ai_review import ProgramFindings
from legacylift.models import (
    AnalyzedField,
    AnalyzedParagraph,
    ConvertedProjectFile,
    DependencyLink,
    EquivalenceCheck,
    FileKind,
    FileReview,
    LineFinding,
    ProgramSummary,
    Project,
    Run,
    RunKind,
    RunStatus,
    SourceFile,
    UnresolvedDependency,
)
from legacylift.neon_store import NeonProjectStore, connection_string

from helpers import make_client

SERVER_URL = os.environ.get("LEGACYLIFT_TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(not SERVER_URL, reason="LEGACYLIFT_TEST_DATABASE_URL is not set")


@pytest.fixture
def database_url() -> Iterator[str]:
    """URL of a new, empty database that is dropped after the test."""
    assert SERVER_URL is not None
    name = f"legacylift_test_{uuid.uuid4().hex[:12]}"
    server = connection_string(SERVER_URL)
    with psycopg.connect(server, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        yield psycopg.conninfo.make_conninfo(server, dbname=name)
    finally:
        with psycopg.connect(server, autocommit=True) as admin:
            admin.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
            )


def test_reviews_are_read_back_by_a_new_store(database_url):
    created = datetime(2026, 11, 30, tzinfo=UTC)
    review = FileReview(
        source_name="PAY.cbl",
        python_name="PAY.py",
        matches=[LineFinding(cobol_lines=[9], python_lines=[4], detail="DISPLAY prints.")],
        concerns=[LineFinding(cobol_lines=[11], python_lines=[], detail="Check the total.")],
    )
    project = Project(
        id="1",
        name="Payroll",
        created_at=created,
        runs=[
            Run(
                id="1",
                kind=RunKind.AI_REVIEW,
                status=RunStatus.CONCERNS,
                created_at=created,
                reviews=[review],
            )
        ],
    )
    first = NeonProjectStore(database_url, max_projects=10)
    first.add(project)
    first.close()

    second = NeonProjectStore(database_url, max_projects=10)
    try:
        assert second.get("1") == project
    finally:
        second.close()


def test_every_run_field_is_read_back_by_a_new_store(database_url):
    created = datetime(2026, 11, 30, tzinfo=UTC)
    project = Project(
        id="1",
        name="Bank",
        created_at=created,
        files_added=1,
        files=[SourceFile(id="1", name="PAY.cbl", kind=FileKind.PROGRAM, content="STOP RUN.")],
        runs=[
            Run(
                id="1",
                kind=RunKind.ANALYZE,
                status=RunStatus.ANALYZED,
                created_at=created,
                dependencies=[
                    DependencyLink(source="PAY.cbl", target="RATES.cpy", kind="copy", line=7)
                ],
                unresolved=[
                    UnresolvedDependency(source="PAY.cbl", name="TAX", kind="call", line=9)
                ],
                programs=[
                    ProgramSummary(
                        source_name="PAY.cbl",
                        program_id="PAY",
                        fields=[AnalyzedField(level="01", name="WS-A", picture="9(3)", line=4)],
                        paragraphs=[AnalyzedParagraph(name="MAIN", start_line=8, end_line=10)],
                    )
                ],
            ),
            Run(
                id="2",
                kind=RunKind.CONVERT,
                status=RunStatus.DRAFT,
                created_at=created,
                files=[
                    ConvertedProjectFile(
                        source_file_id="1",
                        source_name="PAY.cbl",
                        python_name="PAY.py",
                        program_name="PAY",
                        python="print(1)\n",
                        notes=[],
                        status=RunStatus.DRAFT,
                    )
                ],
            ),
            Run(
                id="3",
                kind=RunKind.VERIFY,
                status=RunStatus.MISMATCH,
                created_at=created,
                checks=[
                    EquivalenceCheck(
                        source_name="PAY.cbl",
                        python_name="PAY.py",
                        equivalent=False,
                        cobol_stdout="+001\n",
                        python_stdout="001\n",
                        error="Output differs.",
                        diff="-+001\n+001\n",
                    ),
                    EquivalenceCheck(source_name="FEE.cbl", python_name="FEE.py", equivalent=True),
                ],
            ),
        ],
    )
    first = NeonProjectStore(database_url, max_projects=10)
    first.add(project)
    first.close()

    second = NeonProjectStore(database_url, max_projects=10)
    try:
        assert second.get("1") == project
        assert second.all() == [project]
    finally:
        second.close()


def test_a_run_saved_from_a_stale_copy_does_not_erase_a_newer_run(database_url):
    with make_client(None, database_url=database_url) as client:
        service = client.app.state.project_service
        project_id = service.create_demo_project().id
        first_copy = service.get_project(project_id)
        stale_copy = service.get_project(project_id)

        analyzed, _ = service.analyze(first_copy)
        converted = service.convert(stale_copy)

        runs = service.get_project(project_id).runs
    assert [(run.id, run.kind) for run in runs] == [("1", "analyze"), ("2", "convert")]
    assert (analyzed.id, converted.id) == ("1", "2")
    assert [run.id for run in stale_copy.runs] == ["1", "2"]


def test_ai_findings_survive_an_api_restart_without_a_model_call(database_url, monkeypatch):
    def first_review(prompt, *, api_key, timeout):
        return ProgramFindings(
            matches=[LineFinding(cobol_lines=[28], python_lines=[12], detail="DISPLAY prints.")],
            concerns=[LineFinding(cobol_lines=[36], python_lines=[20], detail="Check the fee.")],
        )

    monkeypatch.setattr("legacylift.services.projects.request_gemini_review", first_review)
    with make_client(None, database_url=database_url, gemini_api_key="test-key") as client:
        demo = client.post("/api/projects/demo").json()
        project = f"/api/projects/{demo['id']}"
        assert client.post(f"{project}/convert").status_code == 200
        reviewed = client.post(f"{project}/ai-review").json()

    def no_model_call(*args, **kwargs):
        raise AssertionError("opening a saved review must not call a model")

    monkeypatch.setattr("legacylift.services.projects.request_gemini_review", no_model_call)
    with make_client(None, database_url=database_url, gemini_api_key="test-key") as client:
        assert client.get(project).status_code == 200
        run_id = client.get(f"{project}/runs").json()["runs"][-1]["id"]
        saved = client.get(f"{project}/runs/{run_id}").json()

    assert run_id == reviewed["run_id"]
    assert saved["kind"] == "ai_review"
    assert saved["status"] == reviewed["status"]
    assert saved["reviews"] == reviewed["files"]
    assert saved["reviews"][0]["concerns"][0]["detail"] == "Check the fee."
