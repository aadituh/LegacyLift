# Converter evaluation (Demo 3)

One slide — every percentage comes from `docs/evaluation.md` program table.

**3 codebases · 11 programs · 8/11 (73%) needed no AI · 3/11 (27%) still need review/AI**

| Codebase | Program | Lines | Notes | Runs | Verify |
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

**Rules enough:** zero review notes on supported verbs/fields. **AI needed:** notes remain (edited PIC, MOVE/DISPLAY of edits, file I/O, COMP-3/COPY). **Human still needed:** accept AI edits and sign off verify.
