# Estimate Q&A agent

Ask plain-English questions about the 1527 Lincoln priced BOM workbook.

## How it works

```
Excel ──load_excel.py──▶ bom.db (SQLite) ◀──run_sql (read-only)── agent.py ◀── server.py ◀── browser
```

- **One agent, one tool.** The model writes SQL, the database does the arithmetic, and the model explains the result.
- **Formulas are recomputed.** The workbook's amount and total cells are formulas with no saved values. The loader recalculates them: `unit_rate = material_rate + hours_per_unit × labour_rate` and `amount = qty × unit_rate`.
- **Safety.** The database is opened read-only. Each query has a 10 s timeout and returns at most 200 rows. Each question gets at most 8 model calls.
- **Short memory.** The page sends the last 3 question/answer pairs, so follow-ups like "and for Electrical?" work. "New chat" clears it.

## Run

```bash
pip install -r requirements.txt
export OPENAI_API_KEY=...
python load_excel.py "Pamela__Lincoln__-_CMC_-_Priced_BOM_and_Estimate.xlsx" --db bom.db
python server.py            # open http://localhost:8000
```

Optional environment variables: `BOM_DB` (default `bom.db`), `BOM_MODEL` (default `gpt-6.2-sol`), `PORT`, `HOST` (default `127.0.0.1`).
Rerun `load_excel.py` whenever the workbook changes.

## Docker

```bash
echo "OPENAI_API_KEY=..." > .env
make run                           # open http://localhost:8000
```

`make run` builds the image, builds `data/bom.db` from the workbook when it's missing or older than the workbook, then starts the server.

## Files

| File | What it does |
|---|---|
| `load_excel.py` | Builds `bom.db`: `bom_lines` (BOM tab), `trade_lines` (one row per line across all trade tabs, with a `trade` column) and `sources` |
| `agent.py` | System prompt and data dictionary, the `run_sql` tool, and the agent loop |
| `server.py` | One-page UI |
