"""NeonProjectStore against a real Postgres.

Set ``LEGACYLIFT_TEST_DATABASE_URL`` to a server where the role may create
databases. Each test makes its own empty database and drops it afterwards, so
existing data is never touched. Without the variable these tests are skipped.
"""

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import jwt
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


ACCOUNT_ID = "22222222-2222-4222-8222-222222222222"
OLD_API_ACCOUNT_ID = "11111111-1111-4111-8111-111111111111"


def open_store(database_url: str) -> NeonProjectStore:
    return NeonProjectStore(database_url, max_projects=10)


def rows(database_url: str, query: str) -> list[tuple]:
    with psycopg.connect(database_url) as connection:
        return connection.execute(query).fetchall()


def make_neon_auth_table(database_url: str, *account_ids: str) -> None:
    """Create ``neon_auth.user`` with required columns, as Neon Auth does."""
    with psycopg.connect(database_url) as connection:
        connection.execute("CREATE SCHEMA neon_auth")
        connection.execute(
            'CREATE TABLE neon_auth."user" '
            "(id uuid PRIMARY KEY, name text NOT NULL, email text NOT NULL)"
        )
        for account_id in account_ids:
            connection.execute(
                "INSERT INTO neon_auth.\"user\" VALUES (%s, 'Ada', 'ada@example.com')",
                (account_id,),
            )


def test_every_table_but_the_id_counter_is_linked_and_neon_auth_owns_projects(database_url):
    open_store(database_url).close()
    tables = rows(database_url, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    linked = rows(
        database_url,
        """
        SELECT conrelid::regclass::text, confrelid::regclass::text
        FROM pg_constraint
        WHERE contype = 'f'
        """,
    )
    names = {name for (name,) in tables}
    assert names - {name for pair in linked for name in pair} == {"project_id_counter"}
    assert "users" not in names
    assert ("projects", 'neon_auth."user"') in linked


def test_a_neon_account_owns_its_project(database_url):
    make_neon_auth_table(database_url, ACCOUNT_ID)
    store = open_store(database_url)
    try:
        store.add(Project(id="1", name="Payroll", owner_id=ACCOUNT_ID))
        store.add(Project(id="2", name="Open"))
        assert [project.owner_id for project in store.all()] == [ACCOUNT_ID, None]
    finally:
        store.close()


def test_an_owner_that_is_not_a_neon_account_is_rejected(database_url):
    make_neon_auth_table(database_url)
    store = open_store(database_url)
    try:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            store.add(Project(id="1", name="Payroll", owner_id=ACCOUNT_ID))
    finally:
        store.close()


def test_local_postgres_records_the_neon_account_that_signed_in(database_url):
    store = open_store(database_url)
    try:
        store.add(Project(id="1", name="Payroll", owner_id=ACCOUNT_ID))
        assert store.get("1").owner_id == ACCOUNT_ID
    finally:
        store.close()


def test_an_older_database_keeps_every_owner_after_the_key_is_added(database_url):
    make_neon_auth_table(database_url, ACCOUNT_ID)
    with psycopg.connect(database_url) as connection:
        connection.execute(
            """
            CREATE TABLE projects (
                id text PRIMARY KEY,
                name text NOT NULL,
                created_at timestamptz NOT NULL,
                files_added integer NOT NULL,
                owner_id uuid
            )
            """
        )
        for project_id, owner_id in (("7", OLD_API_ACCOUNT_ID), ("8", ACCOUNT_ID), ("9", None)):
            connection.execute(
                "INSERT INTO projects VALUES (%s, 'Payroll', now(), 0, %s)",
                (project_id, owner_id),
            )

    open_store(database_url).close()
    store = open_store(database_url)
    try:
        saved = {project.id: project for project in store.all()}
        assert {key: project.owner_id for key, project in saved.items()} == {
            "7": OLD_API_ACCOUNT_ID,
            "8": ACCOUNT_ID,
            "9": None,
        }
        saved["7"].name = "Renamed"
        store.save(saved["7"])
        assert store.get("7").name == "Renamed"
        assert store.next_id() == "10"
    finally:
        store.close()


def test_a_database_has_no_api_accounts(database_url):
    with make_client(None, database_url=database_url, token_secret="x" * 40) as client:
        registered = client.post(
            "/api/auth/register",
            json={"email": "a@example.com", "password": "correct horse 1", "display_name": "A"},
        )
        logged_in = client.post(
            "/api/auth/login", json={"email": "a@example.com", "password": "correct horse 1"}
        )
        token = jwt.encode({"sub": ACCOUNT_ID}, "x" * 40, algorithm="HS256")
        me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert registered.status_code == 400
    assert registered.json()["detail"] == "Create an account through Neon Auth."
    assert logged_in.status_code == 401
    assert logged_in.json()["detail"] == "Invalid email or password."
    assert (me.status_code, me.json()["detail"]) == (401, "Invalid login token.")
