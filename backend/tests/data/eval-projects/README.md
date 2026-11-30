# Evaluation projects (issue #197)

Drop any COBOL project here as a folder of `.cbl` / `.cob` / `.cpy` / `.dat` files.
`scripts/evaluate_converter.py` discovers every subdirectory automatically and
adds rows to `docs/evaluation.md`.

```text
eval-projects/
  tic-tac-toe/TICTACTOE.cbl
  my-upload/...
```

## Sync from the LegacyLift website / API

Anonymous `GET /api/projects` only lists projects with no owner. With a token
(or when projects are ownerless on a local API), pull them into this tree:

```bash
cd backend
uv run python scripts/evaluate_converter.py \
  --sync-api https://legacylift-api.onrender.com \
  --write docs/evaluation.md
```

Optional bearer token: `--api-token $TOKEN` or `LEGACYLIFT_API_TOKEN`.

Local website store JSON files under `backend/data/projects/` are also scanned
when present (gitignored runtime data).
