"""Measure rule-based converter results on LegacyLift test codebases (issue #197).

Run from ``backend/``::

    uv run python scripts/evaluate_converter.py
    uv run python scripts/evaluate_converter.py --write docs/evaluation.md

Optional CardDemo (local clone under ``tests/data/cardemo/``, not committed)::

    uv run python scripts/evaluate_converter.py --cardemo --write docs/evaluation.md
"""

from __future__ import annotations

import argparse
import contextlib
import io
import re
import shutil
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
DATA = BACKEND / "src" / "legacylift" / "data"
PROTOTYPE = BACKEND / "prototype" / "data"
DESCRIBE = DATA / "describe-demo"
RECORDED = BACKEND / "tests" / "data" / "recorded"
CARDEMO = BACKEND / "tests" / "data" / "cardemo"

from legacylift.cobol.converter import translate_program  # noqa: E402
from legacylift.runner.sandbox import run_cobol, run_python as sandbox_run_python  # noqa: E402
from legacylift.services.verification import compare_outputs  # noqa: E402

# Subprograms that are only meaningful under a driver (no standalone verify).
SUBPROGRAMS = frozenset({"TXNPOST.cbl", "INTCALC.cbl", "STOCKCHK.cbl"})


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
    verify_match: str  # yes | no | n/a (subprogram) | not run | convert error: ...


def count_lines(text: str) -> int:
    return len([line for line in text.splitlines() if line.strip()])


def load_copybooks(folder: Path) -> dict[str, str]:
    books: dict[str, str] = {}
    for path in folder.glob("*.cpy"):
        books[path.name] = path.read_text(encoding="utf-8")
        books[path.stem] = books[path.name]
    return books


def evaluate_file(
    codebase: str,
    path: Path,
    *,
    copybooks: dict[str, str] | None = None,
    verify_setup: dict | None = None,
) -> tuple[Row, list[str]]:
    try:
        source = path.read_text(encoding="utf-8")
    except OSError as exc:
        return Row(codebase, path.name, 0, -1, False, f"read error: {exc}"), []
    lines = count_lines(source)
    try:
        draft = translate_program(source, copybooks=copybooks)
    except Exception as exc:  # noqa: BLE001 — evaluation row still records failure
        return Row(codebase, path.name, lines, -1, False, f"convert error: {exc}"), []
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
    elif path.name in SUBPROGRAMS:
        verify = "n/a (subprogram)"
    else:
        verify = "not run"

    return Row(codebase, path.name, lines, note_count, py_runs, verify), list(draft.notes)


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
    py = sandbox_run_python(
        {main.replace(".cbl", ".py"): python},
        main=main.replace(".cbl", ".py"),
        data_files=data_files,
    )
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
        if verb in known:
            counter[verb] += 1
        else:
            counter["OTHER / unsupported"] += 1
    return counter


def gather_rows(*, include_cardemo: bool) -> tuple[list[Row], Counter[str]]:
    rows: list[Row] = []
    all_notes: list[str] = []
    bank_cpy = load_copybooks(DATA)

    def read_bank(*names: str) -> dict[str, str]:
        return {n: (DATA / n).read_text(encoding="utf-8") for n in names}

    data_files = read_bank("accounts.dat", "transactions.dat")
    bank_programs = ["BANKMAIN.cbl", "TXNPOST.cbl", "INTCALC.cbl", "MONTHEND.cbl", "FEESCHED.cbl"]
    for name in bank_programs:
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
        row, notes = evaluate_file(
            "Sample bank", path, copybooks=bank_cpy, verify_setup=verify_setup
        )
        rows.append(row)
        all_notes.extend(notes)

    describe_cpy = load_copybooks(DESCRIBE)
    for path in sorted(DESCRIBE.glob("*.cbl")):
        row, notes = evaluate_file("Describe demo", path, copybooks=describe_cpy)
        rows.append(row)
        all_notes.extend(notes)

    for path in sorted(PROTOTYPE.glob("*.cbl")):
        row, notes = evaluate_file("Prototype (#22)", path)
        rows.append(row)
        all_notes.extend(notes)

    if include_cardemo:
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
                print(f"Skipping {label}: missing files under {CARDEMO}", file=sys.stderr)
                continue
            cpy = {n: (CARDEMO / n).read_text(encoding="utf-8") for n in names if n.endswith(".cpy")}
            row, notes = evaluate_file(label, CARDEMO / names[0], copybooks=cpy)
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
            "Convert ran on every program above. Verify match compares generated Python stdout "
            "to **recorded** GnuCOBOL fixtures where fixtures exist "
            f"({verified} yes, {mismatched} no). "
            "Subprograms are `n/a (subprogram)`; mains without a recorded fixture are `not run`."
        )
    )

    # Percentages on the slide MUST come only from the table (same totals_line math).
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
            "Regenerate: from `backend/`, run "
            "`uv run python scripts/evaluate_converter.py --write docs/evaluation.md`.",
            "",
            "Optional CardDemo: place the six-file sets under `backend/tests/data/cardemo/` " +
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate converter on test codebases.")
    parser.add_argument(
        "--write",
        type=Path,
        help="Write markdown report (path relative to repo root unless absolute)",
    )
    parser.add_argument(
        "--slide",
        type=Path,
        default=None,
        help="Write one-slide markdown (default: docs/presentations/converter-evaluation-slide.md when --write)",
    )
    parser.add_argument(
        "--cardemo",
        action="store_true",
        help="Also evaluate CardDemo six-file sets if present under tests/data/cardemo/",
    )
    args = parser.parse_args()
    rows, stmt_counts = gather_rows(include_cardemo=args.cardemo)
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
        slide_path = args.slide
        if slide_path is None:
            slide_path = Path("docs/presentations/converter-evaluation-slide.md")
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
