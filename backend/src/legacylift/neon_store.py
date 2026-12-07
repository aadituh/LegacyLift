"""Save projects in Neon Postgres.

Used when ``DATABASE_URL`` is set. The tables match ``models.py``: a project,
its source files, its runs, and what each run produced (one table per ``Run``
list, see ``RUN_DETAILS``). ``ProjectService`` calls the same methods as
``ProjectStore``.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from psycopg import Connection, Cursor, sql
from psycopg.rows import dict_row
from psycopg.types.json import Json
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

from legacylift.models import (
    ConvertedProjectFile,
    DependencyLink,
    EquivalenceCheck,
    FileKind,
    FileReview,
    ProgramSummary,
    Project,
    ReviewDecision,
    Run,
    RunKind,
    RunStatus,
    RunSummary,
    SourceFile,
    UnresolvedDependency,
)
from legacylift.schemas import ProjectSummary


def find_schema() -> Path:
    """Return ``database/schema.sql`` from the repository that contains this file.

    Returns:
        The schema file.

    Raises:
        FileNotFoundError: If this checkout has no ``database/schema.sql``.
    """
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "database" / "schema.sql"
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("database/schema.sql")


SCHEMA_PATH = find_schema()
ProjectConnection = Connection[dict[str, Any]]


def _datetime(value: object) -> datetime:
    """Return ``value`` when Postgres sent a datetime."""
    if isinstance(value, datetime):
        return value
    raise TypeError("expected a datetime from Postgres")


def _int(value: object) -> int:
    """Return ``value`` when Postgres sent an int."""
    if isinstance(value, int):
        return value
    raise TypeError("expected an int from Postgres")


# Table, ``Run`` attribute, and model for each list a run keeps. Each table has
# project_id, run_id, position, and one column per model field.
RUN_DETAILS: tuple[tuple[str, str, type[BaseModel]], ...] = (
    ("converted_files", "files", ConvertedProjectFile),
    ("review_decisions", "decisions", ReviewDecision),
    ("file_reviews", "reviews", FileReview),
    ("equivalence_checks", "checks", EquivalenceCheck),
    ("dependency_links", "dependencies", DependencyLink),
    ("unresolved_dependencies", "unresolved", UnresolvedDependency),
    ("program_summaries", "programs", ProgramSummary),
)


def detail_values(item: BaseModel) -> list[Any]:
    """Return one detail row's column values, in model field order.

    Args:
        item: One entry of a run list, such as a ``FileReview``.

    Returns:
        The field values; lists and objects are wrapped as JSON.

    Example:
        >>> detail_values(DependencyLink(source="A.cbl", target="B.cpy", kind="copy", line=3))
        ['A.cbl', 'B.cpy', 'copy', 3]
    """
    values = item.model_dump(mode="json")
    return [
        Json(value) if isinstance(value, list | dict) else value
        for value in (values[name] for name in type(item).model_fields)
    ]


def connection_string(database_url: str) -> str:
    """Turn a Neon or SQLAlchemy URL into a psycopg connection string.

    Args:
        database_url: A ``postgresql://`` URL, or ``postgresql+psycopg://``.

    Returns:
        A URL psycopg can open.
    """
    url = database_url.strip()
    if url.startswith("postgresql+psycopg://"):
        return "postgresql://" + url.removeprefix("postgresql+psycopg://")
    if url.startswith("postgres://"):
        return "postgresql://" + url.removeprefix("postgres://")
    return url


def project_from_parts(
    project_row: dict[str, Any],
    file_rows: list[dict[str, Any]],
    run_rows: list[dict[str, Any]],
    detail_rows: dict[str, list[dict[str, Any]]],
) -> Project:
    """Build a ``Project`` from the rows stored for it.

    Args:
        project_row: The ``projects`` row.
        file_rows: Its ``source_files`` rows, in upload order.
        run_rows: Its ``runs`` rows, oldest first.
        detail_rows: Rows of each ``RUN_DETAILS`` table, by table name, in
            position order. A missing table means no rows.

    Returns:
        The project those rows describe.
    """
    details: dict[tuple[str, str], list[BaseModel]] = {}
    for table, attribute, model in RUN_DETAILS:
        for row in detail_rows.get(table, []):
            details.setdefault((str(row["run_id"]), attribute), []).append(
                model.model_validate({name: row[name] for name in model.model_fields})
            )
    owner = project_row.get("owner_id")
    return Project(
        id=str(project_row["id"]),
        name=str(project_row["name"]),
        created_at=_datetime(project_row["created_at"]),
        files_added=_int(project_row["files_added"]),
        owner_id=None if owner is None else str(owner),
        files=[
            SourceFile(
                id=str(row["id"]),
                name=str(row["name"]),
                kind=FileKind(str(row["kind"])),
                content=str(row["content"]),
            )
            for row in file_rows
        ],
        runs=[
            Run.model_validate(
                {
                    "id": str(row["id"]),
                    "kind": RunKind(str(row["kind"])),
                    "status": RunStatus(str(row["status"])),
                    "created_at": _datetime(row["created_at"]),
                    **{
                        attribute: details.get((str(row["id"]), attribute), [])
                        for _, attribute, _ in RUN_DETAILS
                    },
                }
            )
            for row in run_rows
        ],
    )


class NeonProjectStore:
    """Projects, files, and runs in Neon Postgres.

    ``database/schema.sql`` is applied on startup. IDs come from ``project_id_counter``
    and are never reused. Not thread-safe on its own: ``ProjectService`` makes
    one change at a time.
    """

    def __init__(self, database_url: str, max_projects: int) -> None:
        """Connect and make sure the tables exist.

        Args:
            database_url: Neon connection string.
            max_projects: How many projects to keep.
        """
        self.max_projects = max_projects
        self._owner_table_is_stub: bool | None = None
        self._pool = ConnectionPool(
            connection_string(database_url),
            min_size=1,
            max_size=4,
            kwargs={"row_factory": dict_row},
            open=True,
        )
        with self._rows() as connection:
            self._apply_schema(connection)
            connection.commit()

    def close(self) -> None:
        """Close the connection pool."""
        self._pool.close()

    def next_id(self) -> str:
        """Hand out the next project ID, one higher than any ID given before.

        Returns:
            ``"1"`` for the first project, then ``"2"``, ``"3"``, ...
        """
        with self._rows() as connection:
            row = connection.execute(
                """
                UPDATE project_id_counter
                SET last_number = last_number + 1
                WHERE singleton
                RETURNING last_number
                """
            ).fetchone()
            connection.commit()
        if row is None:
            raise RuntimeError("project_id_counter is missing")
        return str(row["last_number"])

    def get(self, project_id: str) -> Project | None:
        """Find a project by ID.

        Args:
            project_id: The project's ID.

        Returns:
            The project, or ``None`` if there is none with that ID.
        """
        with self._rows() as connection:
            found = self._load_projects(connection, project_id)
        return found[0] if found else None

    def all(self) -> list[Project]:
        """Return every stored project, oldest first.

        Returns:
            The projects in the order they were created.
        """
        with self._rows() as connection:
            return self._load_projects(connection, None)

    def list_summaries(
        self, owner_id: str | None = None, *, match_unowned: bool = False
    ) -> list[ProjectSummary]:
        """Return metadata-only project summaries newest first without loading blobs."""
        if match_unowned:
            where = sql.SQL("WHERE owner_id IS NULL")
            params: tuple[object, ...] = ()
        elif owner_id is not None:
            where = sql.SQL("WHERE owner_id = %s")
            params = (owner_id,)
        else:
            where = sql.SQL("")
            params = ()

        with self._rows() as connection:
            project_rows = connection.execute(
                sql.SQL(
                    "SELECT id, name, created_at FROM projects {} ORDER BY created_at, id"
                ).format(where),
                params,
            ).fetchall()
            if not project_rows:
                return []
            ids = [str(row["id"]) for row in project_rows]
            with connection.pipeline():
                counts_cur = connection.execute(
                    """
                    SELECT project_id, kind, count(*) AS total
                    FROM source_files
                    WHERE project_id = ANY(%s)
                    GROUP BY project_id, kind
                    """,
                    (ids,),
                )
                runs_cur = connection.execute(
                    """
                    SELECT DISTINCT ON (project_id)
                        project_id, id, kind, status, created_at
                    FROM runs
                    WHERE project_id = ANY(%s)
                    ORDER BY project_id, position DESC
                    """,
                    (ids,),
                )
            counts_by_project: dict[str, dict[str, int]] = {}
            for row in counts_cur.fetchall():
                pid = str(row["project_id"])
                counts_by_project.setdefault(pid, {})[str(row["kind"])] = _int(row["total"])
            last_run_by_project: dict[str, RunSummary] = {}
            for row in runs_cur.fetchall():
                pid = str(row["project_id"])
                last_run_by_project[pid] = RunSummary(
                    id=str(row["id"]),
                    kind=RunKind(str(row["kind"])),
                    status=RunStatus(str(row["status"])),
                    created_at=_datetime(row["created_at"]),
                )

        ordered = sorted(
            project_rows,
            key=lambda row: (
                _datetime(row["created_at"]),
                int(str(row["id"])) if str(row["id"]).isdigit() else 0,
                str(row["id"]),
            ),
            reverse=True,
        )
        summaries: list[ProjectSummary] = []
        for row in ordered:
            pid = str(row["id"])
            counts = counts_by_project.get(pid, {})
            summaries.append(
                ProjectSummary(
                    id=pid,
                    name=str(row["name"]),
                    created_at=_datetime(row["created_at"]),
                    program_count=counts.get(FileKind.PROGRAM.value, 0),
                    copybook_count=counts.get(FileKind.COPYBOOK.value, 0),
                    data_file_count=counts.get(FileKind.DATA.value, 0),
                    last_run=last_run_by_project.get(pid),
                )
            )
        return summaries

    def delete(self, project_id: str) -> None:
        """Remove a project, its files, and its runs.

        Args:
            project_id: The project's ID.
        """
        with self._rows() as connection:
            connection.execute("DELETE FROM projects WHERE id = %s", (project_id,))
            connection.commit()

    def add(self, project: Project) -> None:
        """Insert a project, then drop the oldest projects past the limit.

        Args:
            project: The new project.
        """
        with self._rows() as connection:
            self._ensure_owner(connection, project.owner_id)
            connection.execute(
                """
                INSERT INTO projects (id, name, created_at, files_added, owner_id)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    project.id,
                    project.name,
                    project.created_at,
                    project.files_added,
                    project.owner_id,
                ),
            )
            self._replace_children(connection, project)
            self._trim(connection)
            connection.commit()

    def save(self, project: Project) -> None:
        """Write a changed project. Does nothing if it was already deleted.

        Args:
            project: The changed project.
        """
        with self._rows() as connection:
            updated = connection.execute(
                """
                UPDATE projects
                SET name = %s, created_at = %s, files_added = %s
                WHERE id = %s
                """,
                (project.name, project.created_at, project.files_added, project.id),
            )
            if updated.rowcount == 0:
                connection.rollback()
                return
            self._replace_children(connection, project)
            connection.commit()

    @contextmanager
    def _rows(self) -> Iterator[ProjectConnection]:
        """Lend a connection whose rows are dictionaries."""
        with self._pool.connection() as connection:
            yield cast(ProjectConnection, connection)

    def _ensure_owner(self, connection: ProjectConnection, owner_id: str | None) -> None:
        """Record a Neon Auth id on the local id-only ``neon_auth.user`` table.

        Neon's own ``neon_auth.user`` already has the account and requires a name
        and email, so this insert runs only for the id-only table a local
        PostgreSQL has.

        Args:
            connection: The open transaction that will insert the project.
            owner_id: Neon Auth user id, or ``None`` for a project with no owner.
        """
        if owner_id is None:
            return
        found = connection.execute(
            'SELECT 1 FROM neon_auth."user" WHERE id = %s',
            (owner_id,),
        ).fetchone()
        if found is not None or not self._owner_table_is_local_stub(connection):
            return
        connection.execute(
            'INSERT INTO neon_auth."user" (id) VALUES (%s) ON CONFLICT (id) DO NOTHING',
            (owner_id,),
        )

    def _owner_table_is_local_stub(self, connection: ProjectConnection) -> bool:
        """Return whether ``neon_auth.user`` is the id-only table from Compose."""
        if self._owner_table_is_stub is not None:
            return self._owner_table_is_stub
        rows = connection.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'neon_auth'
              AND table_name = 'user'
              AND is_nullable = 'NO'
              AND column_default IS NULL
            """
        ).fetchall()
        required = {str(row["column_name"]) for row in rows}
        self._owner_table_is_stub = required <= {"id"}
        return self._owner_table_is_stub

    def _apply_schema(self, connection: ProjectConnection) -> None:
        """Create the tables and the ID counter if they are not there yet."""
        schema = SCHEMA_PATH.read_text(encoding="utf-8")
        for statement in schema.split(";"):
            sql = statement.strip()
            if sql:
                connection.execute(sql)
        connection.execute(
            """
            INSERT INTO project_id_counter (singleton, last_number)
            VALUES (TRUE, 0)
            ON CONFLICT (singleton) DO NOTHING
            """
        )
        connection.execute(
            """
            UPDATE project_id_counter
            SET last_number = GREATEST(
                last_number,
                COALESCE(
                    (SELECT MAX(id::integer) FROM projects WHERE id ~ '^[0-9]+$'),
                    0
                )
            )
            WHERE singleton
            """
        )

    def _load_projects(
        self, connection: ProjectConnection, project_id: str | None
    ) -> list[Project]:
        """Read one project (or all when ``project_id`` is ``None``) in one round trip.

        Every table is queried once, whatever the number of projects or runs.
        """
        only = sql.SQL("WHERE project_id = %s" if project_id is not None else "")
        params = (project_id,) if project_id is not None else ()
        with connection.pipeline():
            projects = connection.execute(
                sql.SQL(
                    "SELECT id, name, created_at, files_added, owner_id FROM projects {} "
                    "ORDER BY created_at, id"
                ).format(sql.SQL("WHERE id = %s" if project_id is not None else "")),
                params,
            )
            files = connection.execute(
                sql.SQL(
                    "SELECT project_id, id, name, kind, content FROM source_files {} "
                    "ORDER BY project_id, position"
                ).format(only),
                params,
            )
            runs = connection.execute(
                sql.SQL(
                    "SELECT project_id, id, kind, status, created_at FROM runs {} "
                    "ORDER BY project_id, position"
                ).format(only),
                params,
            )
            details = {
                table: connection.execute(
                    sql.SQL(
                        "SELECT project_id, run_id, {} FROM {} {} "
                        "ORDER BY project_id, run_id, position"
                    ).format(
                        sql.SQL(", ").join(map(sql.Identifier, model.model_fields)),
                        sql.Identifier(table),
                        only,
                    ),
                    params,
                )
                for table, _, model in RUN_DETAILS
            }
        file_rows = _by_project(files)
        run_rows = _by_project(runs)
        detail_rows = {table: _by_project(cursor) for table, cursor in details.items()}
        return [
            project_from_parts(
                row,
                file_rows.get(str(row["id"]), []),
                run_rows.get(str(row["id"]), []),
                {table: rows.get(str(row["id"]), []) for table, rows in detail_rows.items()},
            )
            for row in projects.fetchall()
        ]

    def _replace_children(self, connection: ProjectConnection, project: Project) -> None:
        """Replace a project's files and runs with what it holds now.

        One batched statement per table (``executemany`` pipelines the rows).
        Deleting the runs cascades to every ``RUN_DETAILS`` table.
        """
        connection.execute("DELETE FROM source_files WHERE project_id = %s", (project.id,))
        connection.execute("DELETE FROM runs WHERE project_id = %s", (project.id,))
        with connection.cursor() as cursor:
            _insert(
                cursor,
                "source_files",
                ("project_id", "id", "name", "kind", "content", "position"),
                [
                    (project.id, file.id, file.name, file.kind.value, file.content, position)
                    for position, file in enumerate(project.files)
                ],
            )
            _insert(
                cursor,
                "runs",
                ("project_id", "id", "kind", "status", "created_at", "position"),
                [
                    (project.id, run.id, run.kind.value, run.status.value, run.created_at, position)
                    for position, run in enumerate(project.runs)
                ],
            )
            for table, attribute, model in RUN_DETAILS:
                _insert(
                    cursor,
                    table,
                    ("project_id", "run_id", "position", *model.model_fields),
                    [
                        (project.id, run.id, position, *detail_values(item))
                        for run in project.runs
                        for position, item in enumerate(getattr(run, attribute))
                    ],
                )

    def _trim(self, connection: ProjectConnection) -> None:
        """Delete the oldest projects until at most ``max_projects`` remain."""
        connection.execute(
            """
            DELETE FROM projects
            WHERE id IN (
                SELECT id FROM projects
                ORDER BY created_at, id
                LIMIT GREATEST((SELECT count(*) FROM projects) - %s, 0)
            )
            """,
            (self.max_projects,),
        )


def _by_project(cursor: Cursor[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Group fetched rows by their ``project_id``, keeping their order."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in cursor.fetchall():
        grouped.setdefault(str(row["project_id"]), []).append(row)
    return grouped


def _insert(
    cursor: Cursor[Any], table: str, columns: tuple[str, ...], rows: list[tuple[Any, ...]]
) -> None:
    """Insert ``rows`` into ``table`` with one batched ``executemany``."""
    if not rows:
        return
    statement = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql.Identifier(table),
        sql.SQL(", ").join(map(sql.Identifier, columns)),
        sql.SQL(", ").join(sql.Placeholder() * len(columns)),
    )
    cursor.executemany(statement, rows)
