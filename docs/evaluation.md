# LegacyLift converter evaluation

Generated 2026-11-30 22:24 UTC by `backend/scripts/evaluate_converter.py` for [issue #197](https://github.com/aadituh/LegacyLift/issues/197).

Measured results from the current rule-based converter on in-repo test codebases.

**Totals:** 3 codebases, 11 programs, 8 programs with **zero** review notes (73% can run without AI).

## Programs

| Codebase | Program | COBOL lines | Review notes | Python runs | Verify match |
| --- | --- | ---: | ---: | --- | --- |
| Sample bank | `BANKMAIN.cbl` | 159 | 31 | yes | no |
| Sample bank | `TXNPOST.cbl` | 37 | 0 | yes | n/a |
| Sample bank | `INTCALC.cbl` | 25 | 0 | yes | n/a |
| Sample bank | `MONTHEND.cbl` | 61 | 0 | yes | yes |
| Sample bank | `FEESCHED.cbl` | 23 | 0 | yes | yes |
| Describe demo | `SHOPMAIN.cbl` | 38 | 0 | yes | n/a |
| Describe demo | `STOCKCHK.cbl` | 21 | 0 | yes | n/a |
| Prototype (#22) | `BANKMAIN.cbl` | 70 | 30 | yes | n/a |
| Prototype (#22) | `employee_payroll.cbl` | 19 | 0 | yes | n/a |
| Prototype (#22) | `INTCALC.cbl` | 25 | 5 | yes | n/a |
| Prototype (#22) | `simple_account.cbl` | 23 | 0 | yes | n/a |

## Review notes by statement type

| Statement / pattern | Count |
| --- | ---: |
| MOVE | 31 |
| DISPLAY | 9 |
| edited PIC | 8 |
| OTHER / unsupported | 8 |
| OPEN/CLOSE | 4 |
| READ/WRITE | 2 |
| ADD | 2 |
| COMPUTE | 1 |
| IF | 1 |

## When rules, AI, and humans apply

- **Rules enough:** The rule-based converter is enough when a program uses supported DISPLAY, MOVE, ADD, SUBTRACT, PERFORM, IF, EVALUATE, CALL, COPY, and numeric COMPUTE/MULTIPLY/DIVIDE on fields the rules already model.
- **AI needed:** AI is needed when review notes remain after rule conversion—especially OPEN/READ/WRITE, edited pictures, FILE/SELECT, and statement forms the rules do not cover yet.
- **Human still needed:** A person is still needed to accept or edit every AI proposal, resolve verify mismatches, and sign off before production use.

Verify match compares generated Python stdout to **recorded** GnuCOBOL fixtures where available (2 yes, 1 no; other programs are n/a).

Regenerate: from `backend/`, run `uv run python scripts/evaluate_converter.py --write docs/evaluation.md`.

Optional CardDemo rows: add the six-file sets under `backend/tests/data/cardemo/` (see `docs/demo2-stress-test.md`) and pass `--cardemo`. That tree is not committed.

## Slide (copy into Demo 3 deck)

| Metric | Value |
| --- | --- |
| Codebases tried | 3 |
| Programs converted | 11 |
| Zero review notes (no AI) | 8 (73%) |
| Programs that still need review / AI | 3 |

**Totals:** 3 codebases, 11 programs, 8 programs with **zero** review notes (73% can run without AI).
