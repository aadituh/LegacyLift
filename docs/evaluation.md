# Evaluation

This page records how LegacyLift performs on the test codebases: the rule-based converter (issue #197) and the AI review with each provider (issue #199).

## Converter results on the test codebases (#197)

_Issue #197 adds the converter results here._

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
_Generated by `python -m legacylift.ai_review_eval`. Runs (UTC): 2026-11-30 23:36. 1 reviews per program per model; timeout 30 s per call; no fallback between providers._

### Programs

| Program | Codebase | COBOL lines | Python lines | Review notes | Estimated prompt tokens | Verify before AI |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| `FEESCHED.cbl` | bank | 24 | 22 | 0 | 1,922 | match |
| `BANKMAIN.cbl` | bank | 172 | 129 | 31 | 10,494 | mismatch (16 output lines differ) |
| `SHOPMAIN.cbl` | shop | 41 | 29 | 0 | 2,164 | mismatch (2 output lines differ) |

### Results by provider and model

| Provider / model | Reviews | OK | 503 | 429 | Timeout | Other errors | Median s (OK) | Max s (all) | Avg tokens in / out (OK) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| gemini / gemini-3.5-flash-lite | 3 | 3 | 0 | 0 | 0 | 0 | 1.5 | 3.9 | 2,954 / 805 |
| groq / qwen/qwen3.8-27b | 0 | 0 | 0 | 0 | 0 | 0 | - | - | - |
| groq / openai/gpt-oss-120b | 0 | 0 | 0 | 0 | 0 | 0 | - | - | - |
| openrouter / baidu/ernie-5.5-flash-preview-20261110:free | 0 | 0 | 0 | 0 | 0 | 0 | - | - | - |
| openrouter / nvidia/nemotron-3.5-lightning-20260807:free | 0 | 0 | 0 | 0 | 0 | 0 | - | - | - |
| openrouter / cohere/north-mini-code-20260617:free | 0 | 0 | 0 | 0 | 0 | 0 | - | - | - |
| openrouter / nvidia/nemotron-3-ultra-550b-a55b-20260604:free | 0 | 0 | 0 | 0 | 0 | 0 | - | - | - |
| openrouter / google/gemma-4-31b-it-20260402:free | 0 | 0 | 0 | 0 | 0 | 0 | - | - | - |

### Successful reviews and concerns per review, by program

Each cell is `successful/attempted (average concerns)`.

| Provider / model | `FEESCHED.cbl` | `BANKMAIN.cbl` | `SHOPMAIN.cbl` |
| --- | --- | --- | --- |
| gemini / gemini-3.5-flash-lite | 1/1 (0.0) | 1/1 (7.0) | 1/1 (2.0) |
| groq / qwen/qwen3.8-27b | - | - | - |
| groq / openai/gpt-oss-120b | - | - | - |
| openrouter / baidu/ernie-5.5-flash-preview-20261110:free | - | - | - |
| openrouter / nvidia/nemotron-3.5-lightning-20260807:free | - | - | - |
| openrouter / cohere/north-mini-code-20260617:free | - | - | - |
| openrouter / nvidia/nemotron-3-ultra-550b-a55b-20260604:free | - | - | - |
| openrouter / google/gemma-4-31b-it-20260402:free | - | - | - |

### `BANKMAIN.cbl`: concerns and suggestions

A person marks each concern `right` or `wrong` in [`evaluation/ai-review-concerns.csv`](evaluation/ai-review-concerns.csv). A suggestion counts as `pass` when applying it alone makes verify match. _All together_ applies every suggestion of that review whose lines do not overlap.

| Provider / model | Run | Concerns | Right | Wrong | Not marked | Suggestions | Pass alone | All together |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| gemini / gemini-3.5-flash-lite | 1 | 7 | 0 | 0 | 7 | 7 | 0 | mismatch (20 output lines differ) |

<details><summary>Every concern</summary>

| Provider / model | Run | # | COBOL lines | Python lines | Concern | Right? | Suggestion |
| --- | ---: | ---: | --- | --- | --- | --- | --- |
| gemini / gemini-3.5-flash-lite | 1 | 1 | 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91 | 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52 | File opening, line-sequential reading, and structure parsing for accounts.dat are unimplemented stubs. | not marked | fail |
| gemini / gemini-3.5-flash-lite | 1 | 2 | 96, 97, 98, 99, 100, 101, 102, 103, 104, 105 | 57, 58, 59, 60, 61, 62, 63, 64, 65 | File opening and reading logic for transactions.dat is left as a TODO stub. | not marked | fail |
| gemini / gemini-3.5-flash-lite | 1 | 3 | 106, 107, 108, 109 | 66, 67, 68, 69 | Displaying formatted post and reject counts is missing. | not marked | fail |
| gemini / gemini-3.5-flash-lite | 1 | 4 | 120, 121, 122 | 77, 78, 79 | Transaction line fields and formatted amount mapping are incomplete. | not marked | fail |
| gemini / gemini-3.5-flash-lite | 1 | 5 | 140 | 95 | Displaying the constructed transaction line is omitted. | not marked | fail |
| gemini / gemini-3.5-flash-lite | 1 | 6 | 165, 166, 167 | 117, 118, 119 | Formatting statement line balances and interest with display pictures, plus displaying the statement line, are missing. | not marked | fail |
| gemini / gemini-3.5-flash-lite | 1 | 7 | 169, 170, 171, 172 | 121, 122, 123, 124 | Displaying the final total balance and total interest totals using WS-MONEY pictures is unimplemented. | not marked | fail |

</details>

### Other programs that fail verify before AI

Reviews where one suggestion alone, or all suggestions together, made verify match.

| Provider / model | Program | Successful reviews | One suggestion passed | All together passed |
| --- | --- | ---: | ---: | ---: |
| gemini / gemini-3.5-flash-lite | `SHOPMAIN.cbl` | 1 | 0 | 0 |
<!-- ai-review:end -->
