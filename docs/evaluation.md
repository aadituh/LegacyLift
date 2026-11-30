# Evaluation

This page records how LegacyLift performs on the test codebases: the rule-based converter (issue #197) and the AI review with each provider (issue #199).

## Converter results on the test codebases (#197)

Generated 2026-11-30 23:17 UTC by `backend/scripts/evaluate_converter.py` for [issue #197](https://github.com/aadituh/LegacyLift/issues/197).

Measured convert + verify results from the **current** rule-based converter. "No AI" means the convert step produced **zero** review notes.

Sources: sample bank, describe-demo, prototype, `tests/data/eval-projects/` (including Tic Tac Toe), optional `data/projects/*.json` website store, optional `--api-url` / `--sync-api` from the live LegacyLift API, and `LEGACYLIFT_EVAL_ROOTS` / `--roots`.

**Totals:** 4 codebases tried, 12 programs, 9 programs needed **no AI** (75% with zero review notes; 25% still need review/AI).

### Results by codebase

#### Sample bank

5 programs; 4 with zero review notes (80% without AI).

| Program | COBOL lines | Review notes | Python runs | Verify match |
| --- | ---: | ---: | --- | --- |
| `BANKMAIN.cbl` | 159 | 31 | yes | no |
| `TXNPOST.cbl` | 37 | 0 | yes | n/a (subprogram) |
| `INTCALC.cbl` | 25 | 0 | yes | n/a (subprogram) |
| `MONTHEND.cbl` | 61 | 0 | yes | yes |
| `FEESCHED.cbl` | 23 | 0 | yes | yes |

#### Describe demo

2 programs; 2 with zero review notes (100% without AI).

| Program | COBOL lines | Review notes | Python runs | Verify match |
| --- | ---: | ---: | --- | --- |
| `SHOPMAIN.cbl` | 38 | 0 | yes | not run |
| `STOCKCHK.cbl` | 21 | 0 | yes | n/a (subprogram) |

#### Prototype (#22)

4 programs; 2 with zero review notes (50% without AI).

| Program | COBOL lines | Review notes | Python runs | Verify match |
| --- | ---: | ---: | --- | --- |
| `BANKMAIN.cbl` | 70 | 31 | yes | not run |
| `employee_payroll.cbl` | 19 | 0 | yes | not run |
| `INTCALC.cbl` | 25 | 6 | yes | n/a (subprogram) |
| `simple_account.cbl` | 23 | 0 | yes | not run |

#### Tic Tac Toe

1 programs; 1 with zero review notes (100% without AI).

| Program | COBOL lines | Review notes | Python runs | Verify match |
| --- | ---: | ---: | --- | --- |
| `TICTACTOE.cbl` | 28 | 0 | yes | not run |

### All programs (summary)

| Codebase | Program | COBOL lines | Review notes | Python runs | Verify match |
| --- | --- | ---: | ---: | --- | --- |
| Sample bank | `BANKMAIN.cbl` | 159 | 31 | yes | no |
| Sample bank | `TXNPOST.cbl` | 37 | 0 | yes | n/a (subprogram) |
| Sample bank | `INTCALC.cbl` | 25 | 0 | yes | n/a (subprogram) |
| Sample bank | `MONTHEND.cbl` | 61 | 0 | yes | yes |
| Sample bank | `FEESCHED.cbl` | 23 | 0 | yes | yes |
| Describe demo | `SHOPMAIN.cbl` | 38 | 0 | yes | not run |
| Describe demo | `STOCKCHK.cbl` | 21 | 0 | yes | n/a (subprogram) |
| Prototype (#22) | `BANKMAIN.cbl` | 70 | 31 | yes | not run |
| Prototype (#22) | `employee_payroll.cbl` | 19 | 0 | yes | not run |
| Prototype (#22) | `INTCALC.cbl` | 25 | 6 | yes | n/a (subprogram) |
| Prototype (#22) | `simple_account.cbl` | 23 | 0 | yes | not run |
| Tic Tac Toe | `TICTACTOE.cbl` | 28 | 0 | yes | not run |

### Review notes by statement type

Counts across every program in this run (why AI is needed when notes remain).

| Statement / pattern | Count |
| --- | ---: |
| MOVE | 31 |
| DISPLAY | 9 |
| edited PIC | 6 |
| DATA (COMP-3) | 6 |
| OPEN/CLOSE | 4 |
| READ/WRITE (AT END) | 4 |
| READ/WRITE | 2 |
| scope terminator (END-*) | 2 |
| ADD | 2 |
| COMPUTE | 1 |
| IF | 1 |

### When rules, AI, and humans apply

- **Rules enough:** The rule-based converter is enough when a program converts with zero review notes—supported DISPLAY, MOVE, ADD, SUBTRACT, PERFORM, IF, EVALUATE, CALL, COPY, and numeric COMPUTE/MULTIPLY/DIVIDE on fields the rules already model.
- **AI needed:** AI is needed when review notes remain after rule conversion—most often MOVE into edited pictures, DISPLAY of those fields, OPEN/READ/WRITE file I/O, COMP-3/COPY gaps, and other forms the rules do not cover yet.
- **Human still needed:** A person is still needed to accept or edit every AI proposal, resolve verify mismatches, and sign off before production use.

Convert ran on every discovered program. Verify match compares generated Python stdout to **recorded** GnuCOBOL fixtures where fixtures exist (2 yes, 1 no). Subprograms (LINKAGE SECTION) are `n/a (subprogram)`; other mains without a recorded fixture are `not run`.

Regenerate after new uploads: from `backend/`, run `uv run python scripts/evaluate_converter.py --write docs/evaluation.md`. To pull website projects into `tests/data/eval-projects/` first: `--sync-api https://legacylift-api.onrender.com` (add `--api-token` when required).

### Slide (one slide — copy into Demo 3 deck)

Numbers below are taken only from the program table in this file.

| Metric | Value | From the table |
| --- | --- | --- |
| Codebases tried | 4 | distinct Codebase column values |
| Programs converted | 12 | row count |
| Needed no AI (0 review notes) | 9 (75%) | rows with Review notes = 0 |
| Still need review / AI | 3 (25%) | rows with Review notes > 0 |

**Totals:** 4 codebases tried, 12 programs, 9 programs needed **no AI** (75% with zero review notes; 25% still need review/AI).

## AI review by provider (#199)

In the Demo 3 review the AI review hit a 503 during the live demo. The reviewer asked how often the AI review works, when it fails, when a person is still needed, and what differences the team saw between providers. This section answers those questions with one test: every model in the review picker reviews the same programs the same number of times.

### Summary

> **Finish after the run.** Two or three sentences, using the tables below:
>
> 1. Which provider is the default and why. Today the picker's default is **Auto** ([`providers/router.py`](../backend/src/legacylift/providers/router.py)). Auto sends a review to Groq (`qwen/qwen3.8-27b`) when the prompt is estimated at 6,000 tokens or less and Groq has budget left; otherwise it uses OpenRouter or Gemini (`gemini-3.5-flash-lite`). `BANKMAIN.cbl` is estimated at about 10,400 tokens, so Auto always sends it to Gemini. Say whether the success rate and time in the table support keeping that default.
> 2. When a person still had to fix the code: the concerns marked `wrong`, and the `BANKMAIN.cbl` reviews whose suggestions did not make verify match.

### What was run

| Setting | Value |
| --- | --- |
| Models | Every model in the review picker: Gemini `gemini-3.5-flash-lite`; Groq `qwen/qwen3.8-27b` and `openai/gpt-oss-120b`; the five free OpenRouter models in [`providers/config.py`](../backend/src/legacylift/providers/config.py). |
| Programs | `FEESCHED.cbl` and `BANKMAIN.cbl` from the sample bank (the demo project), and `SHOPMAIN.cbl` from [`data/describe-demo`](../backend/src/legacylift/data/describe-demo). |
| Runs | 3 reviews of each program by each model: 8 models × 3 programs × 3 runs = 72 reviews. |
| Order | Run 1 of every program on every model, then run 2, then run 3. If the script stops early, every model has the same number of finished runs. |
| Prompt | The prompt the app sends (`build_prompt`): the COBOL, the generated Python, and the converter's review notes. |
| Fallback | None. Each review goes to one provider only, so a failure counts against the provider that failed. In the app, Auto would fall back to the next provider. |
| Timeout | 30 seconds per call (`LEGACYLIFT_GEMINI_TIMEOUT_SECONDS`, the app's setting for all three providers). |
| Time taken | Wall time of the call, including the clients' own retries: Gemini retries one 503 after 2 seconds, and Groq retries one 429 that asks for a wait of 1 second or less. Waiting for a Groq or OpenRouter rate-limit window *before* a call is not counted. |
| Tokens | As each provider reported them: Gemini `usageMetadata`, Groq and OpenRouter `usage`. When OpenRouter needs a second call to turn a reasoning trace into JSON, only the second call's tokens are reported. |
| Errors | `503`, `429`, and `timeout` have their own columns. _Other errors_ are any other HTTP status (`http-413` and so on), a reply that was not the review JSON (`malformed`), or a provider that could not be reached. |

**Why these programs.** The three programs test three different situations:

- `FEESCHED.cbl` converts with no review notes and verify already matches. Every concern on it is a false alarm, so it shows how often a model flags problems that are not there.
- `BANKMAIN.cbl` has 31 review notes and verify does not match: the Python leaves out the file reading and the edited number formats. It is the only bank program with review notes and a mismatch, so it is the program the demo fixes with AI (Program B in #198). Its prompt is also the largest, above Groq's 8,000-token per-request limit.
- `SHOPMAIN.cbl` converts with **no** review notes, but verify does not match: COBOL prints `In stock: Y`, the Python prints `In stock: N`, because the generated `stockchk` is a stub. The rules do not flag this program, so only a review can point at the problem.

**Concerns and suggestions on `BANKMAIN.cbl`.** For each successful review, the script approves every suggestion with the app's own **Approve** code (`POST /api/projects/{id}/review-decisions`, #192) and runs verify (GnuCOBOL output against Python output): each suggestion alone, then all of the review's suggestions together. Like the app, it refuses a suggestion whose Python lines are not one range (`cannot approve`), and leaves out suggestions that overlap one already approved. A suggestion `pass`es when verify matches. The same check runs on `SHOPMAIN.cbl`. Whether a concern is right is a judgment, so a person marks each one in [`evaluation/ai-review-concerns.csv`](evaluation/ai-review-concerns.csv):

- `right`: the concern names a real difference, or a line whose Python is missing or wrong.
- `wrong`: the Python already does what the COBOL does, or the line numbers point at unrelated code.

### How to run

Put the three keys in the root `.env` (`LEGACYLIFT_GEMINI_API_KEY`, `LEGACYLIFT_GROQ_API_KEY`, `LEGACYLIFT_OPENROUTER_API_KEY`). A model whose key is missing is listed as not run. From the repository root:

```bash
docker compose build api runner
docker compose run --rm -v ./docs:/app/docs api python -m legacylift.ai_review_eval
```

This uses the runner container for verify, as the app does. Without Docker, run it from `backend/` with the keys in `backend/.env`. Verify then needs `cobc` (GnuCOBOL) on the `PATH`; add `--runner off` to skip it.

```bash
cd backend
uv run python -m legacylift.ai_review_eval
```

The script writes:

- [`evaluation/ai-review-results.json`](evaluation/ai-review-results.json): every review, as recorded.
- [`evaluation/ai-review-concerns.csv`](evaluation/ai-review-concerns.csv): one row per concern on `BANKMAIN.cbl`.
- The tables below, between the `ai-review` markers. Text outside the markers is not changed.

OpenRouter's free models share a limit of 50 requests a day per account, and this test sends about 45 OpenRouter reviews, plus a second call when a model answers with a reasoning trace instead of JSON. After a 429 that names the daily limit, the script stops calling OpenRouter. Run the same command the next day: reviews already recorded are kept, and only the missing ones are sent. `--fresh` starts over.

After the run, fill in the `right` column of the CSV (and `note` if useful), then rebuild the tables without calling any model:

```bash
uv run python -m legacylift.ai_review_eval --report-only
```

### Results

<!-- ai-review:start -->
_Generated by `python -m legacylift.ai_review_eval`. Runs (UTC): 2026-11-30 23:42, 2026-11-30 23:47, 2026-11-30 23:48. 3 reviews per program per model; timeout 30 s per call; no fallback between providers._

### Programs

| Program | Codebase | COBOL lines | Python lines | Review notes | Estimated prompt tokens | Verify before AI |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| `FEESCHED.cbl` | bank | 24 | 22 | 0 | 1,922 | match |
| `BANKMAIN.cbl` | bank | 172 | 129 | 31 | 10,494 | mismatch (16 output lines differ) |
| `SHOPMAIN.cbl` | shop | 41 | 29 | 0 | 2,164 | mismatch (2 output lines differ) |

### Results by provider and model

| Provider / model | Reviews | OK | 503 | 429 | Timeout | Other errors | Median s (OK) | Max s (all) | Avg tokens in / out (OK) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| gemini / gemini-3.5-flash-lite | 9 | 9 | 0 | 0 | 0 | 0 | 1.5 | 3.3 | 2,954 / 645 |
| groq / qwen/qwen3.8-27b | 9 | 4 | 0 | 5 | 0 | 0 | 3.7 | 5.0 | 3,722 / 1,578 |
| groq / openai/gpt-oss-120b | 9 | 9 | 0 | 0 | 0 | 0 | 1.5 | 4.3 | 2,580 / 727 |
| openrouter / baidu/ernie-5.5-flash-preview-20261110:free | 1 | 0 | 0 | 1 | 0 | 0 | - | 0.2 | - |
| openrouter / nvidia/nemotron-3.5-lightning-20260807:free | 1 | 0 | 0 | 1 | 0 | 0 | - | 0.2 | - |
| openrouter / cohere/north-mini-code-20260617:free | 1 | 0 | 0 | 0 | 0 | 1 | - | 0.2 | - |
| openrouter / nvidia/nemotron-3-ultra-550b-a55b-20260604:free | 1 | 0 | 0 | 1 | 0 | 0 | - | 0.1 | - |
| openrouter / google/gemma-4-31b-it-20260402:free | not run: not selected |||||||||

### Successful reviews and concerns per review, by program

Each cell is `successful/attempted (average concerns)`.

| Provider / model | `FEESCHED.cbl` | `BANKMAIN.cbl` | `SHOPMAIN.cbl` |
| --- | --- | --- | --- |
| gemini / gemini-3.5-flash-lite | 3/3 (0.0) | 3/3 (6.0) | 3/3 (2.0) |
| groq / qwen/qwen3.8-27b | 0/3 | 2/3 (0.0) | 2/3 (1.5) |
| groq / openai/gpt-oss-120b | 3/3 (1.0) | 3/3 (22.3) | 3/3 (0.0) |
| openrouter / baidu/ernie-5.5-flash-preview-20261110:free | 0/1 | - | - |
| openrouter / nvidia/nemotron-3.5-lightning-20260807:free | 0/1 | - | - |
| openrouter / cohere/north-mini-code-20260617:free | 0/1 | - | - |
| openrouter / nvidia/nemotron-3-ultra-550b-a55b-20260604:free | 0/1 | - | - |
| openrouter / google/gemma-4-31b-it-20260402:free | - | - | - |

### Errors

| Provider / model | Outcome | Times | Message |
| --- | --- | ---: | --- |
| groq / qwen/qwen3.8-27b | 429 | 5 | Groq rate limit reached. |
| openrouter / baidu/ernie-5.5-flash-preview-20261110:free | 429 | 1 | The provider returned HTTP 429: Rate limit exceeded: free-models-per-day. Add 10 credits to unlock 1000 free model requests per day: https://openrouter.ai/se... |
| openrouter / nvidia/nemotron-3.5-lightning-20260807:free | 429 | 1 | The provider returned HTTP 429: Rate limit exceeded: free-models-per-day. Add 10 credits to unlock 1000 free model requests per day: https://openrouter.ai/se... |
| openrouter / cohere/north-mini-code-20260617:free | http-404 | 1 | The provider returned HTTP 404: cohere/north-mini-code-20260617:free is no longer available on OpenRouter: no provider serves this model anymore. See availab... |
| openrouter / nvidia/nemotron-3-ultra-550b-a55b-20260604:free | 429 | 1 | The provider returned HTTP 429: Rate limit exceeded: free-models-per-day. Add 10 credits to unlock 1000 free model requests per day: https://openrouter.ai/se... |

### `BANKMAIN.cbl`: concerns and suggestions

A person marks each concern `right` or `wrong` in [`evaluation/ai-review-concerns.csv`](evaluation/ai-review-concerns.csv). Suggestions are applied with the app's Approve code; it refuses one whose Python lines are not one range (`cannot approve`). A suggestion counts as `pass` when approving it alone makes verify match. _All together_ approves every suggestion of that review that the app accepts, leaving out overlaps.

| Provider / model | Run | Concerns | Right | Wrong | Not marked | Suggestions | Can approve | Pass alone | All together |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| gemini / gemini-3.5-flash-lite | 1 | 5 | 0 | 0 | 5 | 5 | 5 | 0 | mismatch (20 output lines differ) |
| gemini / gemini-3.5-flash-lite | 2 | 6 | 0 | 0 | 6 | 6 | 6 | 0 | mismatch (32 output lines differ) |
| gemini / gemini-3.5-flash-lite | 3 | 7 | 0 | 0 | 7 | 0 | 0 | 0 | no suggestions |
| groq / qwen/qwen3.8-27b | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | no suggestions |
| groq / qwen/qwen3.8-27b | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | no suggestions |
| groq / openai/gpt-oss-120b | 1 | 29 | 0 | 0 | 29 | 0 | 0 | 0 | no suggestions |
| groq / openai/gpt-oss-120b | 2 | 29 | 0 | 0 | 29 | 0 | 0 | 0 | no suggestions |
| groq / openai/gpt-oss-120b | 3 | 9 | 0 | 0 | 9 | 9 | 7 | 0 | mismatch (20 output lines differ) |

<details><summary>Every concern</summary>

| Provider / model | Run | # | COBOL lines | Python lines | Concern | Right? | Suggestion |
| --- | ---: | ---: | --- | --- | --- | --- | --- |
| gemini / gemini-3.5-flash-lite | 1 | 1 | 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91 | 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52 | File reading and table loading logic for accounts is unimplemented in the Python draft. | not marked | fail |
| gemini / gemini-3.5-flash-lite | 1 | 2 | 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106, 107, 108, 109 | 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69 | Transaction file reading and posting summary display are missing. | not marked | fail |
| gemini / gemini-3.5-flash-lite | 1 | 3 | 140 | 95 | Displaying the transaction line is missing in the Python code. | not marked | fail |
| gemini / gemini-3.5-flash-lite | 1 | 4 | 167 | 119 | Displaying the statement line inside the loop is not implemented. | not marked | fail |
| gemini / gemini-3.5-flash-lite | 1 | 5 | 169, 170, 171, 172 | 121, 122, 123, 124 | Printing total balance and total interest at the end of the statement is missing. | not marked | fail |
| gemini / gemini-3.5-flash-lite | 2 | 1 | 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91 | 43, 44, 45, 46, 47, 48, 49, 50, 51, 52 | The account file reading loop is incomplete and does not parse or populate the account table entries from the file. | not marked | fail |
| gemini / gemini-3.5-flash-lite | 2 | 2 | 96, 97, 98, 99, 100, 101, 102, 103, 104, 105 | 57, 58, 59, 60, 61, 62, 63, 64, 65 | The transaction file reading loop is unprobed and does not read lines from transactions.dat or unpack them into ws_transaction. | not marked | fail |
| gemini / gemini-3.5-flash-lite | 2 | 3 | 106, 107, 108, 109 | 66, 67, 68, 69 | Displaying posted and rejected counts using formatted output is missing. | not marked | fail |
| gemini / gemini-3.5-flash-lite | 2 | 4 | 140 | 95 | Displaying the composite transaction result line is not implemented. | not marked | fail |
| gemini / gemini-3.5-flash-lite | 2 | 5 | 167 | 119 | Printing the statement detail line for each account is missing. | not marked | fail |
| gemini / gemini-3.5-flash-lite | 2 | 6 | 169, 170, 171, 172 | 121, 122, 123, 124 | Printing total balance and total interest summary lines at the end of the statement is missing. | not marked | fail |
| gemini / gemini-3.5-flash-lite | 3 | 1 | 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91 | 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52 | File opening, reading lines, and parsing into structured table entries for accounts are unimplemented TODOs. | not marked | no suggestion |
| gemini / gemini-3.5-flash-lite | 3 | 2 | 96, 97, 98, 99, 100, 101, 102, 103, 104, 105 | 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65 | Transaction file reading and looping are unimplemented TODOs. | not marked | no suggestion |
| gemini / gemini-3.5-flash-lite | 3 | 3 | 106, 107, 108, 109 | 66, 67, 68, 69 | Post and reject count outputs are unimplemented TODOs. | not marked | no suggestion |
| gemini / gemini-3.5-flash-lite | 3 | 4 | 120, 121, 122 | 77, 78, 79 | Amount field move and formatting is missing a TODO implementation. | not marked | no suggestion |
| gemini / gemini-3.5-flash-lite | 3 | 5 | 140 | 95 | Displaying the transaction line is an unimplemented TODO. | not marked | no suggestion |
| gemini / gemini-3.5-flash-lite | 3 | 6 | 165, 166, 167 | 117, 118, 119 | Statement line formatting and display are unimplemented TODOs. | not marked | no suggestion |
| gemini / gemini-3.5-flash-lite | 3 | 7 | 169, 170, 171, 172 | 121, 122, 123, 124 | Total money formatting and final summary displays are unimplemented TODOs. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 1 | 73 | 26 | TL-AMOUNT field with picture Z,ZZZ,ZZ9.99 is not represented in ws_txn_line. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 2 | 87, 88 | 29, 30 | SL-BALANCE and SL-INTEREST picture clauses are missing from ws_statement_line. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 3 | 90, 91 | 31, 32 | WS-MONEY and WS-COUNT-OUT picture clauses are not implemented; related displays are missing. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 4 | 102 | 43 | OPEN INPUT ACCOUNT-FILE is not performed; file handling is omitted. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 5 | 104 | 45 | READ ACCOUNT-FILE loop body is missing actual file read logic. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 6 | 105 | 46 | AT END handling for ACCOUNT-FILE is not correctly implemented; loop never exits correctly. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 7 | 107 | 48 | NOT AT END processing for ACCOUNT-FILE does not move ACCOUNT-LINE into WS-ACCOUNT. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 8 | 109 | 50 | MOVE ACCOUNT-LINE TO WS-ACCOUNT is not implemented; account data never populated. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 9 | 111 | 51 | END-READ for ACCOUNT-FILE is missing; loop termination may be incorrect. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 10 | 113 | 52 | CLOSE ACCOUNT-FILE is not performed. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 11 | 118 | 57 | OPEN INPUT TXN-FILE is not performed. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 12 | 120 | 59 | READ TXN-FILE INTO WS-TRANSACTION is not implemented; transaction data never populated. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 13 | 121 | 60 | AT END handling for TXN-FILE is not correctly implemented. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 14 | 123 | 62 | NOT AT END processing for TXN-FILE does not move data into WS-TRANSACTION. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 15 | 125 | 64 | END-READ for TXN-FILE is missing. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 16 | 127 | 65 | CLOSE TXN-FILE is not performed. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 17 | 128 | 66 | MOVE WS-POSTED TO WS-COUNT-OUT is not implemented; count output variable missing. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 18 | 129 | 67 | DISPLAY of posted count is missing. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 19 | 130 | 68 | MOVE WS-REJECTED TO WS-COUNT-OUT is not implemented. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 20 | 131 | 69 | DISPLAY of rejected count is missing. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 21 | 144 | 79 | MOVE TXN-AMOUNT TO TL-AMOUNT is not implemented; transaction amount not stored. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 22 | 162 | 95 | DISPLAY WS-TXN-LINE is not implemented. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 23 | 187 | 117 | MOVE ACCT-BALANCE to SL-BALANCE is missing; statement line balance not set. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 24 | 188 | 118 | MOVE WS-INTEREST to SL-INTEREST is missing; interest not set in statement line. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 25 | 189 | 119 | DISPLAY WS-STATEMENT-LINE is not implemented. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 26 | 191 | 121 | MOVE WS-TOTAL-BALANCE TO WS-MONEY is missing; total balance not formatted for display. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 27 | 192 | 122 | DISPLAY of total balance is missing. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 28 | 193 | 123 | MOVE WS-TOTAL-INTEREST TO WS-MONEY is missing; total interest not formatted. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 1 | 29 | 194 | 124 | DISPLAY of total interest is missing. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 1 | 73 | 26 | TL-AMOUNT field with picture Z,ZZZ,ZZ9.99 is not represented in ws_txn_line. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 2 | 87, 88 | 29, 30 | SL-BALANCE and SL-INTEREST picture clauses are missing from ws_statement_line. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 3 | 90, 91 | 31, 32 | WS-MONEY and WS-COUNT-OUT picture clauses are not implemented; related displays are missing. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 4 | 102 | 43 | OPEN INPUT ACCOUNT-FILE is not performed; file handling is omitted. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 5 | 104 | 45 | READ ACCOUNT-FILE loop body is missing actual file read logic. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 6 | 105 | 46 | AT END handling for ACCOUNT-FILE is not correctly implemented; loop never exits correctly. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 7 | 107 | 48 | NOT AT END processing for ACCOUNT-FILE does not move ACCOUNT-LINE into WS-ACCOUNT. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 8 | 109 | 50 | MOVE ACCOUNT-LINE TO WS-ACCOUNT is not implemented; account data never populated. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 9 | 111 | 51 | END-READ for ACCOUNT-FILE is missing; loop termination may be incorrect. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 10 | 113 | 52 | CLOSE ACCOUNT-FILE is not performed. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 11 | 118 | 57 | OPEN INPUT TXN-FILE is not performed. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 12 | 120 | 59 | READ TXN-FILE INTO WS-TRANSACTION is not implemented; transaction data never populated. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 13 | 121 | 60 | AT END handling for TXN-FILE is not correctly implemented. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 14 | 123 | 62 | NOT AT END processing for TXN-FILE does not move data into WS-TRANSACTION. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 15 | 125 | 64 | END-READ for TXN-FILE is missing. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 16 | 127 | 65 | CLOSE TXN-FILE is not performed. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 17 | 128 | 66 | MOVE WS-POSTED TO WS-COUNT-OUT is not implemented; count output variable missing. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 18 | 129 | 67 | DISPLAY of posted count is missing. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 19 | 130 | 68 | MOVE WS-REJECTED TO WS-COUNT-OUT is not implemented. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 20 | 131 | 69 | DISPLAY of rejected count is missing. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 21 | 144 | 79 | MOVE TXN-AMOUNT TO TL-AMOUNT is not implemented; transaction amount not stored. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 22 | 162 | 95 | DISPLAY WS-TXN-LINE is not implemented. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 23 | 187 | 117 | MOVE ACCT-BALANCE to SL-BALANCE is missing; statement line balance not set. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 24 | 188 | 118 | MOVE WS-INTEREST to SL-INTEREST is missing; interest not set in statement line. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 25 | 189 | 119 | DISPLAY WS-STATEMENT-LINE is not implemented. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 26 | 191 | 121 | MOVE WS-TOTAL-BALANCE TO WS-MONEY is missing; total balance not formatted for display. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 27 | 192 | 122 | DISPLAY of total balance is missing. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 28 | 193 | 123 | MOVE WS-TOTAL-INTEREST TO WS-MONEY is missing; total interest not formatted. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 2 | 29 | 194 | 124 | DISPLAY of total interest is missing. | not marked | no suggestion |
| groq / openai/gpt-oss-120b | 3 | 1 | 102, 104, 105, 107, 109, 111, 113 | 43, 44, 45, 46, 48, 49, 52 | File handling for ACCOUNT-FILE is not implemented; the loop never reads actual data. | not marked | cannot approve |
| groq / openai/gpt-oss-120b | 3 | 2 | 118, 120, 121, 123, 125, 127 | 57, 58, 60, 61, 63, 65 | File handling for TXN-FILE is missing; the loop never reads actual transaction records. | not marked | cannot approve |
| groq / openai/gpt-oss-120b | 3 | 3 | 73 | 26 | TL-AMOUNT field formatting is not represented; TL-AMOUNT is missing from ws_txn_line. | not marked | fail |
| groq / openai/gpt-oss-120b | 3 | 4 | 87, 88 | 29, 30 | SL-BALANCE and SL-INTEREST fields are omitted from ws_statement_line. | not marked | fail |
| groq / openai/gpt-oss-120b | 3 | 5 | 90, 91 | 31, 32 | WS-MONEY and WS-COUNT-OUT variables are not defined; totals and counts are never displayed. | not marked | fail |
| groq / openai/gpt-oss-120b | 3 | 6 | 144 | 79 | TL-AMOUNT is never moved from TXN-AMOUNT; the transaction amount is not stored in the output line. | not marked | fail |
| groq / openai/gpt-oss-120b | 3 | 7 | 162 | 95 | The transaction line is never displayed. | not marked | fail |
| groq / openai/gpt-oss-120b | 3 | 8 | 187, 188, 189 | 117, 118, 119 | Statement line fields for balance, interest and the display of the line are missing. | not marked | fail |
| groq / openai/gpt-oss-120b | 3 | 9 | 191, 192, 193, 194 | 121, 122, 123, 124 | Totals are never moved to WS-MONEY and displayed. | not marked | fail |

</details>

### Other programs that fail verify before AI

Reviews where one suggestion alone, or all suggestions together, made verify match.

| Provider / model | Program | Successful reviews | One suggestion passed | All together passed |
| --- | --- | ---: | ---: | ---: |
| gemini / gemini-3.5-flash-lite | `SHOPMAIN.cbl` | 3 | 0 | 0 |
| groq / qwen/qwen3.8-27b | `SHOPMAIN.cbl` | 2 | 0 | 0 |
| groq / openai/gpt-oss-120b | `SHOPMAIN.cbl` | 3 | 0 | 0 |
<!-- ai-review:end -->
