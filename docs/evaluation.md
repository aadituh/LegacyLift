# LegacyLift converter evaluation

Generated 2026-11-30 22:59 UTC by `backend/scripts/evaluate_converter.py` for [issue #197](https://github.com/aadituh/LegacyLift/issues/197).

Measured convert + verify results from the **current** rule-based converter. "No AI" means the convert step produced **zero** review notes.

**Totals:** 3 codebases tried, 11 programs, 8 programs needed **no AI** (73% with zero review notes; 27% still need review/AI).

## Results by codebase

### Sample bank

5 programs; 4 with zero review notes (80% without AI).

| Program | COBOL lines | Review notes | Python runs | Verify match |
| --- | ---: | ---: | --- | --- |
| `BANKMAIN.cbl` | 159 | 31 | yes | no |
| `TXNPOST.cbl` | 37 | 0 | yes | n/a (subprogram) |
| `INTCALC.cbl` | 25 | 0 | yes | n/a (subprogram) |
| `MONTHEND.cbl` | 61 | 0 | yes | yes |
| `FEESCHED.cbl` | 23 | 0 | yes | yes |

### Describe demo

2 programs; 2 with zero review notes (100% without AI).

| Program | COBOL lines | Review notes | Python runs | Verify match |
| --- | ---: | ---: | --- | --- |
| `SHOPMAIN.cbl` | 38 | 0 | yes | not run |
| `STOCKCHK.cbl` | 21 | 0 | yes | n/a (subprogram) |

### Prototype (#22)

4 programs; 2 with zero review notes (50% without AI).

| Program | COBOL lines | Review notes | Python runs | Verify match |
| --- | ---: | ---: | --- | --- |
| `BANKMAIN.cbl` | 70 | 30 | yes | not run |
| `employee_payroll.cbl` | 19 | 0 | yes | not run |
| `INTCALC.cbl` | 25 | 5 | yes | n/a (subprogram) |
| `simple_account.cbl` | 23 | 0 | yes | not run |

## All programs (summary)

| Codebase | Program | COBOL lines | Review notes | Python runs | Verify match |
| --- | --- | ---: | ---: | --- | --- |
| Sample bank | `BANKMAIN.cbl` | 159 | 31 | yes | no |
| Sample bank | `TXNPOST.cbl` | 37 | 0 | yes | n/a (subprogram) |
| Sample bank | `INTCALC.cbl` | 25 | 0 | yes | n/a (subprogram) |
| Sample bank | `MONTHEND.cbl` | 61 | 0 | yes | yes |
| Sample bank | `FEESCHED.cbl` | 23 | 0 | yes | yes |
| Describe demo | `SHOPMAIN.cbl` | 38 | 0 | yes | not run |
| Describe demo | `STOCKCHK.cbl` | 21 | 0 | yes | n/a (subprogram) |
| Prototype (#22) | `BANKMAIN.cbl` | 70 | 30 | yes | not run |
| Prototype (#22) | `employee_payroll.cbl` | 19 | 0 | yes | not run |
| Prototype (#22) | `INTCALC.cbl` | 25 | 5 | yes | n/a (subprogram) |
| Prototype (#22) | `simple_account.cbl` | 23 | 0 | yes | not run |

## Review notes by statement type

Counts across every program in this run (why AI is needed when notes remain).

| Statement / pattern | Count |
| --- | ---: |
| MOVE | 31 |
| DISPLAY | 9 |
| edited PIC | 6 |
| OPEN/CLOSE | 4 |
| READ/WRITE (AT END) | 4 |
| READ/WRITE | 2 |
| scope terminator (END-*) | 2 |
| DATA (COMP-3) | 2 |
| COPY | 2 |
| ADD | 2 |
| COMPUTE | 1 |
| IF | 1 |

## When rules, AI, and humans apply

- **Rules enough:** The rule-based converter is enough when a program converts with zero review notes—supported DISPLAY, MOVE, ADD, SUBTRACT, PERFORM, IF, EVALUATE, CALL, COPY, and numeric COMPUTE/MULTIPLY/DIVIDE on fields the rules already model.
- **AI needed:** AI is needed when review notes remain after rule conversion—most often MOVE into edited pictures, DISPLAY of those fields, OPEN/READ/WRITE file I/O, COMP-3/COPY gaps, and other forms the rules do not cover yet.
- **Human still needed:** A person is still needed to accept or edit every AI proposal, resolve verify mismatches, and sign off before production use.

Convert ran on every program above. Verify match compares generated Python stdout to **recorded** GnuCOBOL fixtures where fixtures exist (2 yes, 1 no). Subprograms are `n/a (subprogram)`; mains without a recorded fixture are `not run`.

Regenerate: from `backend/`, run `uv run python scripts/evaluate_converter.py --write docs/evaluation.md`.

Optional CardDemo: place the six-file sets under `backend/tests/data/cardemo/` (see `docs/demo2-stress-test.md`) and pass `--cardemo`. That tree is gitignored.

## Slide (one slide — copy into Demo 3 deck)

Numbers below are taken only from the program table in this file.

| Metric | Value | From the table |
| --- | --- | --- |
| Codebases tried | 3 | distinct Codebase column values |
| Programs converted | 11 | row count |
| Needed no AI (0 review notes) | 8 (73%) | rows with Review notes = 0 |
| Still need review / AI | 3 (27%) | rows with Review notes > 0 |

**Totals:** 3 codebases tried, 11 programs, 8 programs needed **no AI** (73% with zero review notes; 27% still need review/AI).
