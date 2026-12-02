"""Neon rows match the project models, and the schema file is the one the API runs."""

from datetime import UTC, datetime
from pathlib import Path

from legacylift.models import (
    ConvertedProjectFile,
    FileKind,
    FileReview,
    LineFinding,
    Project,
    Run,
    RunKind,
    RunStatus,
    SourceFile,
)
from legacylift.neon_store import RUN_DETAILS, SCHEMA_PATH, project_from_parts

REPO_SCHEMA = Path(__file__).parents[2] / "database" / "schema.sql"


def test_rows_round_trip_to_the_project_model():
    created = datetime(2026, 10, 3, tzinfo=UTC)
    project = Project(
        id="1",
        name="Payroll",
        created_at=created,
        files_added=1,
        owner_id="11111111-1111-1111-1111-111111111111",
        files=[SourceFile(id="1", name="PAY.cbl", kind=FileKind.PROGRAM, content="STOP RUN.")],
        runs=[
            Run(
                id="1",
                kind=RunKind.CONVERT,
                status=RunStatus.REVIEW_REQUIRED,
                created_at=created,
                files=[
                    ConvertedProjectFile(
                        source_file_id="1",
                        source_name="PAY.cbl",
                        python_name="PAY.py",
                        program_name="PAY",
                        python="print(1)\n",
                        notes=["Line 9: STOP RUN"],
                        status=RunStatus.REVIEW_REQUIRED,
                    )
                ],
            )
        ],
    )
    restored = project_from_parts(
        {
            "id": project.id,
            "name": project.name,
            "created_at": project.created_at,
            "files_added": project.files_added,
            "owner_id": project.owner_id,
        },
        [{"id": "1", "name": "PAY.cbl", "kind": "program", "content": "STOP RUN."}],
        [{"id": "1", "kind": "convert", "status": "review_required", "created_at": created}],
        {
            "converted_files": [
                {
                    "run_id": "1",
                    "source_file_id": "1",
                    "source_name": "PAY.cbl",
                    "python_name": "PAY.py",
                    "program_name": "PAY",
                    "python": "print(1)\n",
                    "notes": ["Line 9: STOP RUN"],
                    "status": "review_required",
                }
            ]
        },
    )
    assert restored == project


def test_review_rows_round_trip_to_the_ai_review_run():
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
            Run(id="1", kind=RunKind.CONVERT, status=RunStatus.DRAFT, created_at=created),
            Run(
                id="2",
                kind=RunKind.AI_REVIEW,
                status=RunStatus.CONCERNS,
                created_at=created,
                reviews=[review],
            ),
        ],
    )
    restored = project_from_parts(
        {"id": "1", "name": "Payroll", "created_at": created, "files_added": 0, "owner_id": None},
        [],
        [
            {"id": "1", "kind": "convert", "status": "draft", "created_at": created},
            {"id": "2", "kind": "ai_review", "status": "concerns", "created_at": created},
        ],
        {"file_reviews": [{"run_id": "2", **review.model_dump(mode="json")}]},
    )
    assert restored == project


def test_schema_has_a_table_for_each_run_list():
    schema = REPO_SCHEMA.read_text(encoding="utf-8")
    for table, _, _ in RUN_DETAILS:
        assert f"CREATE TABLE IF NOT EXISTS {table} (" in schema


def test_api_reads_the_database_folder_schema():
    assert REPO_SCHEMA.resolve() == SCHEMA_PATH
    schema = REPO_SCHEMA.read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS users" not in schema
    assert 'FOREIGN KEY (owner_id) REFERENCES neon_auth."user" (id)' in schema


def test_schema_comments_have_no_semicolon_because_statements_are_split_on_it():
    for line in REPO_SCHEMA.read_text(encoding="utf-8").splitlines():
        assert ";" not in line.partition("--")[2]
