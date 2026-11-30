"""Measure rule-based converter results on LegacyLift test codebases (issue #197).

Discovers COBOL programs from:

* Built-in sample bank, describe-demo, and prototype trees
* Every folder under ``backend/tests/data/eval-projects/`` (e.g. Tic Tac Toe)
* Extra roots: ``--roots`` / ``LEGACYLIFT_EVAL_ROOTS`` (``os.pathsep``-separated)
* Local website store JSON: ``backend/data/projects/*.json``
* Optional live API: ``--api-url`` / ``--sync-api`` (writes into eval-projects)

Run from ``backend/``::

    uv run python scripts/evaluate_converter.py --write docs/evaluation.md
    uv run python scripts/evaluate_converter.py --sync-api https://legacylift-api.onrender.com \\
        --write docs/evaluation.md
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
DATA = BACKEND / "src" / "legacylift" / "data"
PROTOTYPE = BACKEND / "prototype" / "data"
DESCRIBE = DATA / "describe-demo"
RECORDED = BACKEND / "tests" / "data" / "recorded"
CARDEMO = BACKEND / "tests" / "data" / "cardemo"
EVAL_PROJECTS = BACKEND / "tests" / "data" / "eval-projects"
LOCAL_STORE = BACKEND / "data" / "projects"

from legacylift.cobol.converter import translate_program  # noqa: E402
from legacylift.runner.sandbox import run_cobol, run_python as sandbox_run_python  # noqa: E402
from legacylift.services.verification import compare_outputs  # noqa: E402

PROGRAM_SUFFIXES = {".cbl", ".cob"}
COPY_SUFFIXES = {".cpy"}
SKIP_DIR_NAMES = {
    "_clone",
    "cardemo",
    ".git",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
}


def run_python(code: str) -> str:
    """Run generated Python as ``__main__`` and return stdout."""
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        exec(code, {"__name__": "__main__"})  # noqa: S102
    return output.getvalue()


def read_fixture(path: Path) -> str:
    """Read a recorded GnuCOBOL stdout fixture (tolerate BOM)."""
    return path.read_text(encoding="utf-8-sig")


@dataclass
class Row:
    codebase: str
    program: str
    lines: int
    review_notes: int
    python_runs: bool
    verify_match: str


@dataclass
class DiscoveredProgram:
    codebase: str
    name: str
    source: str
    copybooks: dict[str, str] = field(default_factory=dict)
    verify_setup: dict | None = None


def count_lines(text: str) -> int:
    return len([line for line in text.splitlines() if line.strip()])


def load_copybooks(folder: Path) -> dict[str, str]:
    books: dict[str, str] = {}
    for path in folder.glob("*.cpy"):
        books[path.name] = path.read_text(encoding="utf-8")
        books[path.stem] = books[path.name]
    return books


def has_linkage_section(source: str) -> bool:
    return bool(re.search(r"(?im)^\s*LINKAGE\s+SECTION\s*\.", source))


def evaluate_source(
    codebase: str,
    program: str,
    source: str,
    *,
    copybooks: dict[str, str] | None = None,
    verify_setup: dict | None = None,
) -> tuple[Row, list[str]]:
    lines = count_lines(source)
    try:
        draft = translate_program(source, copybooks=copybooks)
    except Exception as exc:  # noqa: BLE001
        return Row(codebase, program, lines, -1, False, f"convert error: {exc}"), []
    note_count = len(draft.notes)
    py_runs = True
    try:
        run_python(draft.python)
    except Exception:  # noqa: BLE001
        py_runs = False

    if verify_setup:
        if shutil.which("cobc"):
            verify = _verify_live(draft.python, **verify_setup)
        elif verify_setup.get("cobol_stdout") is not None:
            py_out = run_python(draft.python) if py_runs else ""
            same, _ = compare_outputs(verify_setup["cobol_stdout"], py_out)
            verify = "yes" if same else "no"
        else:
            verify = "not run"
    elif has_linkage_section(source):
        verify = "n/a (subprogram)"
    else:
        verify = "not run"

    return Row(codebase, program, lines, note_count, py_runs, verify), list(draft.notes)


def _verify_live(
    python: str,
    *,
    cobol_programs: dict[str, str],
    main: str,
    copybooks: dict[str, str],
    data_files: dict[str, str],
    cobol_stdout: str | None = None,
) -> str:
    cobol = run_cobol(cobol_programs, main=main, copybooks=copybooks, data_files=data_files)
    if not cobol.ok:
        return "no (cobol failed)"
    py_name = Path(main).with_suffix(".py").name
    py = sandbox_run_python({py_name: python}, main=py_name, data_files=data_files)
    if not py.ok:
        return "no (python failed)"
    expected = cobol_stdout if cobol_stdout is not None else cobol.stdout
    same, _ = compare_outputs(expected, py.stdout)
    return "yes" if same else "no"


def statement_buckets(notes: list[str]) -> Counter[str]:
    """Group review notes by the leading COBOL verb / pattern after ``Line N:``."""
    counter: Counter[str] = Counter()
    for note in notes:
        line = note.split(": ", 1)[-1].strip()
        upper = line.upper()
        tokens = upper.split()
        head = tokens[0] if tokens else ""

        if head in {"AT", "NOT"} and "END" in upper:
            counter["READ/WRITE (AT END)"] += 1
            continue
        if head.startswith("END-"):
            counter["scope terminator (END-*)"] += 1
            continue
        if head == "COPY":
            counter["COPY"] += 1
            continue
        if head in {"01", "05", "77", "88"} or "PIC" in tokens[:4]:
            pic_match = re.search(r"PIC\s+(\S+)", upper)
            pic_clause = pic_match.group(1) if pic_match else ""
            if pic_clause and any(ch in pic_clause for ch in ("Z", ",", "$", "*")):
                counter["edited PIC"] += 1
            elif "COMP-3" in upper or "COMPUTATIONAL-3" in upper:
                counter["DATA (COMP-3)"] += 1
            else:
                counter["DATA declaration"] += 1
            continue
        if head in {"FD", "SELECT"}:
            counter["FILE / SELECT"] += 1
            continue
        if head in {"OPEN", "CLOSE"}:
            counter["OPEN/CLOSE"] += 1
            continue
        if head in {"READ", "WRITE", "REWRITE"}:
            counter["READ/WRITE"] += 1
            continue
        m = re.match(r"([A-Z][A-Z0-9\-]*)", upper)
        if not m:
            counter["OTHER / unsupported"] += 1
            continue
        verb = m.group(1)
        known = {
            "CALL",
            "PERFORM",
            "COMPUTE",
            "DISPLAY",
            "MOVE",
            "ADD",
            "SUBTRACT",
            "MULTIPLY",
            "DIVIDE",
            "IF",
            "EVALUATE",
            "STRING",
            "UNSTRING",
            "INSPECT",
            "ACCEPT",
            "STOP",
            "GOBACK",
            "EXIT",
            "EXEC",
            "SET",
            "INITIALIZE",
        }
        counter[verb if verb in known else "OTHER / unsupported"] += 1
    return counter


def _folder_programs(codebase: str, folder: Path) -> list[DiscoveredProgram]:
    if not folder.is_dir():
        return []
    copybooks = load_copybooks(folder)
    # Also pick up nested copybooks one level down.
    for sub in folder.iterdir():
        if sub.is_dir() and sub.name not in SKIP_DIR_NAMES:
            copybooks.update(load_copybooks(sub))
    found: list[DiscoveredProgram] = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in PROGRAM_SUFFIXES:
            continue
        if any(part in SKIP_DIR_NAMES for part in path.parts):
            continue
        found.append(
            DiscoveredProgram(
                codebase=codebase,
                name=path.name,
                source=path.read_text(encoding="utf-8"),
                copybooks=copybooks,
            )
        )
    return found


def discover_eval_project_dirs(extra_roots: list[Path]) -> list[DiscoveredProgram]:
    """Every immediate subdirectory of eval-projects and each extra root."""
    found: list[DiscoveredProgram] = []
    roots = [EVAL_PROJECTS, *extra_roots]
    for root in roots:
        if not root.is_dir():
            continue
        # If the root itself holds .cbl files, treat it as one codebase.
        direct = [p for p in root.iterdir() if p.is_file() and p.suffix.lower() in PROGRAM_SUFFIXES]
        if direct:
            found.extend(_folder_programs(root.name, root))
        for child in sorted(p for p in root.iterdir() if p.is_dir() and p.name not in SKIP_DIR_NAMES):
            label = child.name.replace("-", " ").replace("_", " ").strip()
            label = " ".join(w.capitalize() if w.islower() else w for w in label.split())
            found.extend(_folder_programs(label, child))
    return found


def discover_local_store_projects() -> list[DiscoveredProgram]:
    """Projects saved by the website API as ``data/projects/<id>.json``."""
    if not LOCAL_STORE.is_dir():
        return []
    found: list[DiscoveredProgram] = []
    for path in sorted(LOCAL_STORE.glob("*.json")):
        if path.name in {"users.json"}:
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        found.extend(_programs_from_project_payload(payload))
    return found


def _programs_from_project_payload(payload: dict) -> list[DiscoveredProgram]:
    name = str(payload.get("name") or payload.get("id") or "Uploaded project")
    files = payload.get("files") or []
    copybooks: dict[str, str] = {}
    programs: list[tuple[str, str]] = []
    for item in files:
        fname = str(item.get("name") or "")
        content = str(item.get("content") or "")
        kind = str(item.get("kind") or "")
        suffix = Path(fname).suffix.lower()
        if kind == "copybook" or suffix in COPY_SUFFIXES:
            copybooks[fname] = content
            copybooks[Path(fname).stem] = content
        elif kind == "program" or suffix in PROGRAM_SUFFIXES:
            programs.append((fname, content))
    return [
        DiscoveredProgram(codebase=f"Website: {name}", name=fname, source=content, copybooks=copybooks)
        for fname, content in programs
    ]


def _api_request(url: str, token: str | None) -> dict | list:
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 — explicit CLI URL
        return json.loads(resp.read().decode("utf-8"))


def sync_projects_from_api(api_url: str, token: str | None) -> list[Path]:
    """Download API projects into ``eval-projects/<slug>/`` and return written dirs."""
    base = api_url.rstrip("/")
    EVAL_PROJECTS.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    try:
        listing = _api_request(f"{base}/api/projects", token)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"API list failed: {exc}", file=sys.stderr)
        return written
    projects = listing.get("projects", listing) if isinstance(listing, dict) else listing
    if not isinstance(projects, list):
        print("API list response had no projects array.", file=sys.stderr)
        return written
    for summary in projects:
        if not isinstance(summary, dict) or "id" not in summary:
            continue
        project_id = summary["id"]
        try:
            detail = _api_request(f"{base}/api/projects/{project_id}", token)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            print(f"API project {project_id} failed: {exc}", file=sys.stderr)
            continue
        if not isinstance(detail, dict):
            continue
        slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", str(detail.get("name") or project_id)).strip("-").lower()
        if not slug:
            slug = str(project_id)
        dest = EVAL_PROJECTS / slug
        dest.mkdir(parents=True, exist_ok=True)
        for item in detail.get("files") or []:
            fname = str(item.get("name") or "")
            content = str(item.get("content") or "")
            if not fname:
                continue
            (dest / fname).write_text(content, encoding="utf-8", newline="\n")
        meta = {
            "id": detail.get("id"),
            "name": detail.get("name"),
            "synced_from": base,
            "synced_at": datetime.now(UTC).isoformat(),
        }
        (dest / ".legacylift-project.json").write_text(
            json.dumps(meta, indent=2) + "\n", encoding="utf-8"
        )
        written.append(dest)
        print(f"Synced website project {detail.get('name')!r} -> {dest}", file=sys.stderr)
    return written


def discover_api_projects(api_url: str, token: str | None) -> list[DiscoveredProgram]:
    base = api_url.rstrip("/")
    try:
        listing = _api_request(f"{base}/api/projects", token)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"API list failed: {exc}", file=sys.stderr)
        return []
    projects = listing.get("projects", listing) if isinstance(listing, dict) else listing
    found: list[DiscoveredProgram] = []
    if not isinstance(projects, list):
        return found
    for summary in projects:
        if not isinstance(summary, dict) or "id" not in summary:
            continue
        try:
            detail = _api_request(f"{base}/api/projects/{summary['id']}", token)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            print(f"API project {summary['id']} failed: {exc}", file=sys.stderr)
            continue
        if isinstance(detail, dict):
            found.extend(_programs_from_project_payload(detail))
    return found


def sample_bank_programs() -> list[DiscoveredProgram]:
    bank_cpy = load_copybooks(DATA)

    def read_bank(*names: str) -> dict[str, str]:
        return {n: (DATA / n).read_text(encoding="utf-8") for n in names}

    data_files = read_bank("accounts.dat", "transactions.dat")
    out: list[DiscoveredProgram] = []
    for name in ["BANKMAIN.cbl", "TXNPOST.cbl", "INTCALC.cbl", "MONTHEND.cbl", "FEESCHED.cbl"]:
        path = DATA / name
        verify_setup = None
        if name == "FEESCHED.cbl":
            verify_setup = {
                "cobol_programs": read_bank(name),
                "main": name,
                "copybooks": {},
                "data_files": {},
                "cobol_stdout": read_fixture(RECORDED / "FEESCHED.out"),
            }
        elif name == "MONTHEND.cbl":
            verify_setup = {
                "cobol_programs": {**read_bank(name), **read_bank("FEERATES.cpy")},
                "main": name,
                "copybooks": read_bank("FEERATES.cpy"),
                "data_files": data_files,
                "cobol_stdout": read_fixture(RECORDED / "MONTHEND.out"),
            }
        elif name == "BANKMAIN.cbl":
            verify_setup = {
                "cobol_programs": read_bank("BANKMAIN.cbl", "TXNPOST.cbl", "INTCALC.cbl"),
                "main": name,
                "copybooks": read_bank("ACCTDEF.cpy", "TXNDEF.cpy"),
                "data_files": data_files,
                "cobol_stdout": read_fixture(RECORDED / "bank" / "sample" / "BANKMAIN.out"),
            }
        out.append(
            DiscoveredProgram(
                codebase="Sample bank",
                name=name,
                source=path.read_text(encoding="utf-8"),
                copybooks=bank_cpy,
                verify_setup=verify_setup,
            )
        )
    return out


def gather_discovered(
    *,
    include_cardemo: bool,
    extra_roots: list[Path],
    api_url: str | None,
    api_token: str | None,
) -> list[DiscoveredProgram]:
    found: list[DiscoveredProgram] = []
    found.extend(sample_bank_programs())
    found.extend(_folder_programs("Describe demo", DESCRIBE))
    found.extend(_folder_programs("Prototype (#22)", PROTOTYPE))
    # INTDRV and other helpers under tests/data/cobol are not product codebases;
    # pass them via --roots if you want them in a custom run.

    found.extend(discover_eval_project_dirs(extra_roots))
    found.extend(discover_local_store_projects())

    if include_cardemo and CARDEMO.is_dir():
        sets = [
            (
                "CardDemo CBTRN02C",
                [
                    "CBTRN02C.cbl",
                    "CVACT01Y.cpy",
                    "CVACT03Y.cpy",
                    "CVTRA01Y.cpy",
                    "CVTRA05Y.cpy",
                    "CVTRA06Y.cpy",
                ],
            ),
            (
                "CardDemo CBTRN03C",
                [
                    "CBTRN03C.cbl",
                    "CVACT03Y.cpy",
                    "CVTRA03Y.cpy",
                    "CVTRA04Y.cpy",
                    "CVTRA05Y.cpy",
                    "CVTRA07Y.cpy",
                ],
            ),
        ]
        for label, names in sets:
            if not all((CARDEMO / n).is_file() for n in names):
                continue
            cpy = {
                n: (CARDEMO / n).read_text(encoding="utf-8") for n in names if n.endswith(".cpy")
            }
            main = names[0]
            found.append(
                DiscoveredProgram(
                    codebase=label,
                    name=main,
                    source=(CARDEMO / main).read_text(encoding="utf-8"),
                    copybooks=cpy,
                )
            )

    if api_url:
        found.extend(discover_api_projects(api_url, api_token))

    # De-dupe by (codebase, program name, source hash-ish length+first line).
    seen: set[tuple[str, str, int, str]] = set()
    unique: list[DiscoveredProgram] = []
    for item in found:
        key = (item.codebase, item.name, len(item.source), item.source[:80])
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def gather_rows(
    *,
    include_cardemo: bool,
    extra_roots: list[Path],
    api_url: str | None,
    api_token: str | None,
) -> tuple[list[Row], Counter[str]]:
    rows: list[Row] = []
    all_notes: list[str] = []
    for item in gather_discovered(
        include_cardemo=include_cardemo,
        extra_roots=extra_roots,
        api_url=api_url,
        api_token=api_token,
    ):
        row, notes = evaluate_source(
            item.codebase,
            item.name,
            item.source,
            copybooks=item.copybooks or None,
            verify_setup=item.verify_setup,
        )
        rows.append(row)
        all_notes.extend(notes)
    return rows, statement_buckets(all_notes)


def _row_cells(r: Row) -> str:
    notes = str(r.review_notes) if r.review_notes >= 0 else "—"
    py = "yes" if r.python_runs else "no"
    return f"| `{r.program}` | {r.lines} | {notes} | {py} | {r.verify_match} |"


def _summary_cells(r: Row) -> str:
    notes = str(r.review_notes) if r.review_notes >= 0 else "—"
    py = "yes" if r.python_runs else "no"
    return f"| {r.codebase} | `{r.program}` | {r.lines} | {notes} | {py} | {r.verify_match} |"


def render_markdown(rows: list[Row], stmt_counts: Counter[str], *, cobc: bool) -> str:
    when = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    codebases = len({r.codebase for r in rows})
    programs = len(rows)
    no_ai = sum(1 for r in rows if r.review_notes == 0)
    need_ai = programs - no_ai
    pct_no_ai = (no_ai / programs * 100) if programs else 0.0
    pct_need_ai = (need_ai / programs * 100) if programs else 0.0
    totals_line = (
        f"**Totals:** {codebases} codebases tried, {programs} programs, "
        f"{no_ai} programs needed **no AI** "
        f"({pct_no_ai:.0f}% with zero review notes; {pct_need_ai:.0f}% still need review/AI)."
    )

    by_codebase: dict[str, list[Row]] = defaultdict(list)
    for r in rows:
        by_codebase[r.codebase].append(r)

    project_sections: list[str] = []
    for codebase, group in by_codebase.items():
        g_no_ai = sum(1 for r in group if r.review_notes == 0)
        project_sections.extend(
            [
                f"### {codebase}",
                "",
                f"{len(group)} programs; {g_no_ai} with zero review notes "
                f"({g_no_ai / len(group) * 100:.0f}% without AI).",
                "",
                "| Program | COBOL lines | Review notes | Python runs | Verify match |",
                "| --- | ---: | ---: | --- | --- |",
                *[_row_cells(r) for r in group],
                "",
            ]
        )

    summary_table = [
        "## All programs (summary)",
        "",
        "| Codebase | Program | COBOL lines | Review notes | Python runs | Verify match |",
        "| --- | --- | ---: | ---: | --- | --- |",
        *[_summary_cells(r) for r in rows],
    ]

    stmt_table = [
        "## Review notes by statement type",
        "",
        "Counts across every program in this run (why AI is needed when notes remain).",
        "",
        "| Statement / pattern | Count |",
        "| --- | ---: |",
    ]
    for key, count in stmt_counts.most_common():
        stmt_table.append(f"| {key} | {count} |")
    if not stmt_counts:
        stmt_table.append("| *(none)* | 0 |")

    rules = (
        "The rule-based converter is enough when a program converts with zero review notes—"
        "supported DISPLAY, MOVE, ADD, SUBTRACT, PERFORM, IF, EVALUATE, CALL, COPY, and "
        "numeric COMPUTE/MULTIPLY/DIVIDE on fields the rules already model."
    )
    ai = (
        "AI is needed when review notes remain after rule conversion—most often MOVE into "
        "edited pictures, DISPLAY of those fields, OPEN/READ/WRITE file I/O, COMP-3/COPY gaps, "
        "and other forms the rules do not cover yet."
    )
    human = (
        "A person is still needed to accept or edit every AI proposal, resolve verify mismatches, "
        "and sign off before production use."
    )
    verified = sum(1 for r in rows if r.verify_match == "yes")
    mismatched = sum(1 for r in rows if r.verify_match == "no")
    verify_note = (
        "Verify match uses live GnuCOBOL (`cobc`) on this machine."
        if cobc
        else (
            "Convert ran on every discovered program. Verify match compares generated Python "
            "stdout to **recorded** GnuCOBOL fixtures where fixtures exist "
            f"({verified} yes, {mismatched} no). "
            "Subprograms (LINKAGE SECTION) are `n/a (subprogram)`; other mains without a "
            "recorded fixture are `not run`."
        )
    )

    slide = f"""## Slide (one slide — copy into Demo 3 deck)

Numbers below are taken only from the program table in this file.

| Metric | Value | From the table |
| --- | --- | --- |
| Codebases tried | {codebases} | distinct Codebase column values |
| Programs converted | {programs} | row count |
| Needed no AI (0 review notes) | {no_ai} ({pct_no_ai:.0f}%) | rows with Review notes = 0 |
| Still need review / AI | {need_ai} ({pct_need_ai:.0f}%) | rows with Review notes > 0 |

{totals_line}
"""

    return "\n".join(
        [
            "# LegacyLift converter evaluation",
            "",
            f"Generated {when} by `backend/scripts/evaluate_converter.py` for "
            "[issue #197](https://github.com/aadituh/LegacyLift/issues/197).",
            "",
            "Measured convert + verify results from the **current** rule-based converter. " +
            '"No AI" means the convert step produced **zero** review notes.',
            "",
            "Sources: sample bank, describe-demo, prototype, `tests/data/eval-projects/` "
            "(including Tic Tac Toe), optional `data/projects/*.json` website store, "
            "optional `--api-url` / `--sync-api` from the live LegacyLift API, and "
            "`LEGACYLIFT_EVAL_ROOTS` / `--roots`.",
            "",
            totals_line,
            "",
            "## Results by codebase",
            "",
            *project_sections,
            *summary_table,
            "",
            *stmt_table,
            "",
            "## When rules, AI, and humans apply",
            "",
            f"- **Rules enough:** {rules}",
            f"- **AI needed:** {ai}",
            f"- **Human still needed:** {human}",
            "",
            verify_note,
            "",
            "Regenerate after new uploads: from `backend/`, run " +
            "`uv run python scripts/evaluate_converter.py --write docs/evaluation.md`. "
            "To pull website projects into `tests/data/eval-projects/` first: "
            "`--sync-api https://legacylift-api.onrender.com` (add `--api-token` when required).",
            "",
            "Optional CardDemo: place the six-file sets under `backend/tests/data/cardemo/` "
            "(see `docs/demo2-stress-test.md`) and pass `--cardemo`. That tree is gitignored.",
            "",
            slide,
        ]
    )


def render_slide(rows: list[Row]) -> str:
    codebases = len({r.codebase for r in rows})
    programs = len(rows)
    no_ai = sum(1 for r in rows if r.review_notes == 0)
    need_ai = programs - no_ai
    pct_no_ai = (no_ai / programs * 100) if programs else 0.0
    pct_need_ai = (need_ai / programs * 100) if programs else 0.0
    lines = [
        "# Converter evaluation (Demo 3)",
        "",
        "One slide — every percentage comes from `docs/evaluation.md` program table.",
        "",
        f"**{codebases} codebases · {programs} programs · "
        f"{no_ai}/{programs} ({pct_no_ai:.0f}%) needed no AI · "
        f"{need_ai}/{programs} ({pct_need_ai:.0f}%) still need review/AI**",
        "",
        "| Codebase | Program | Lines | Notes | Runs | Verify |",
        "| --- | --- | ---: | ---: | --- | --- |",
    ]
    for r in rows:
        notes = str(r.review_notes) if r.review_notes >= 0 else "—"
        py = "yes" if r.python_runs else "no"
        lines.append(
            f"| {r.codebase} | `{r.program}` | {r.lines} | {notes} | {py} | {r.verify_match} |"
        )
    lines.extend(
        [
            "",
            "**Rules enough:** zero review notes on supported verbs/fields. ",
            "**AI needed:** notes remain (edited PIC, MOVE/DISPLAY of edits, file I/O, COMP-3/COPY). ",
            "**Human still needed:** accept AI edits and sign off verify.",
            "",
        ]
    )
    return "\n".join(lines)


def _parse_roots(values: list[str] | None) -> list[Path]:
    roots: list[Path] = []
    env = os.environ.get("LEGACYLIFT_EVAL_ROOTS", "")
    chunks = list(values or [])
    if env:
        chunks.extend(env.split(os.pathsep))
    for chunk in chunks:
        text = chunk.strip()
        if not text:
            continue
        path = Path(text)
        roots.append(path if path.is_absolute() else REPO / path)
    return roots


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate converter on discovered COBOL projects.")
    parser.add_argument(
        "--write",
        type=Path,
        help="Write markdown report (path relative to repo root unless absolute)",
    )
    parser.add_argument(
        "--slide",
        type=Path,
        default=None,
        help="Write one-slide markdown (default with --write: docs/presentations/converter-evaluation-slide.md)",
    )
    parser.add_argument(
        "--cardemo",
        action="store_true",
        help="Also evaluate CardDemo six-file sets if present under tests/data/cardemo/",
    )
    parser.add_argument(
        "--roots",
        action="append",
        default=[],
        help="Extra directory of COBOL projects (repeatable). Also LEGACYLIFT_EVAL_ROOTS.",
    )
    parser.add_argument(
        "--api-url",
        default=os.environ.get("LEGACYLIFT_API_URL"),
        help="Fetch projects from a live LegacyLift API (e.g. https://legacylift-api.onrender.com)",
    )
    parser.add_argument(
        "--sync-api",
        metavar="URL",
        help="Download API projects into tests/data/eval-projects/ then evaluate",
    )
    parser.add_argument(
        "--api-token",
        default=os.environ.get("LEGACYLIFT_API_TOKEN"),
        help="Bearer token for API list/detail (optional for ownerless projects)",
    )
    args = parser.parse_args()

    if args.sync_api:
        sync_projects_from_api(args.sync_api, args.api_token)

    api_url = args.api_url
    # After sync, files live under eval-projects; still allow live fetch if --api-url set.
    rows, stmt_counts = gather_rows(
        include_cardemo=args.cardemo,
        extra_roots=_parse_roots(args.roots),
        api_url=api_url,
        api_token=args.api_token,
    )
    if not rows:
        print("No programs evaluated.", file=sys.stderr)
        return 1
    cobc = bool(shutil.which("cobc"))
    md = render_markdown(rows, stmt_counts, cobc=cobc)
    print(md)
    if args.write:
        out = args.write if args.write.is_absolute() else REPO / args.write
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md, encoding="utf-8", newline="\n")
        print(f"\nWrote {out}", file=sys.stderr)
        slide_path = args.slide or Path("docs/presentations/converter-evaluation-slide.md")
        slide_out = slide_path if slide_path.is_absolute() else REPO / slide_path
        slide_out.parent.mkdir(parents=True, exist_ok=True)
        slide_out.write_text(render_slide(rows), encoding="utf-8", newline="\n")
        print(f"Wrote {slide_out}", file=sys.stderr)
    elif args.slide:
        slide_out = args.slide if args.slide.is_absolute() else REPO / args.slide
        slide_out.parent.mkdir(parents=True, exist_ok=True)
        slide_out.write_text(render_slide(rows), encoding="utf-8", newline="\n")
        print(f"Wrote {slide_out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
