import json
import os
import sqlite3
import time
from typing import cast

from openai import OpenAI
from openai.types.chat import ChatCompletionMessageParam, ChatCompletionToolUnionParam

DB_PATH = os.environ.get("BOM_DB", "bom.db")
MODEL = os.environ.get("BOM_MODEL", "gpt-6.2-sol")
MAX_STEPS = 8
MAX_ROWS = 200
QUERY_TIMEOUT_S = 10

DATA_DICTIONARY = """
Project: 1527 Lincoln, Santa Monica CA, a new 8-story residential building over 3 levels of
underground parking. The workbook is a priced bill of materials (BOM) and cost estimate. Money is USD.

Tables:

bom_lines: every priced line of the bill, one row per takeoff line.
  line_no, item (description), size, spec (material or spec), qty, unit (EA, SF, LF, CY...),
  material_rate (USD per unit), hours_per_unit, labour_rate (USD per hour),
  unit_rate = material_rate + hours_per_unit * labour_rate, amount = qty * unit_rate,
  drawing (sheet reference such as A6.116), status ('matched', 'ambiguous', 'inferred'),
  note (takeoff note), price_basis, price_note (where the price came from),
  takeoff_line (ID that links to trade_lines.takeoff_lines).
  trade and category are often blank here. Use trade_lines for anything by trade.

trade_lines: the same lines grouped by trade. Each Excel tab is one trade, held in `trade`
  (e.g. 'Plumbing', 'Electrical', 'Concrete'). Columns as in bom_lines, plus
  material_cost = qty * material_rate, labour_hours = qty * hours_per_unit,
  labour_cost = labour_hours * labour_rate.

sources: (topic, basis) notes on where the estimate's figures come from.

Rules:
- Lines with qty NULL are listed but unpriced: amount is NULL. Say so when it matters.
- bom_lines and trade_lines describe the same lines. Never add their totals together.
- Trade names are close to each other in places (e.g. 'Lighting', 'Unit lighting',
  'Dwelling lighting'). When a question names a trade loosely, check matching names with
  LIKE first and say which trades you included.
"""

SYSTEM_PROMPT = f"""You answer questions about a construction cost estimate stored in SQLite.
Use the run_sql tool to look things up. Never guess numbers: every figure in your answer must come
from a query result. If the data can't answer the question, say so plainly.
Keep answers short. Format money as $1,234.56. Mention any assumption you made (which trades
you included, that unpriced lines were excluded, etc.).

{DATA_DICTIONARY}"""

TOOLS: list[ChatCompletionToolUnionParam] = [{"type": "function", "function": {
    "name": "run_sql",
    "description": (
        "Run one read-only SQLite SELECT query against the estimate database and get rows back as JSON. "
        f"At most {MAX_ROWS} rows are returned, so aggregate in SQL (SUM, COUNT, GROUP BY) rather "
        "than fetching raw rows to add up yourself."
    ),
    "parameters": {
        "type": "object",
        "properties": {"query": {"type": "string", "description": "A single SELECT statement."}},
        "required": ["query"],
    },
}}]


def run_sql(query: str) -> dict:
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    deadline = time.monotonic() + QUERY_TIMEOUT_S
    con.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
    try:
        cur = con.execute(query)
        cols = [d[0] for d in cur.description or []]
        rows = cur.fetchmany(MAX_ROWS + 1)
        truncated = len(rows) > MAX_ROWS
        return {"columns": cols, "rows": rows[:MAX_ROWS], "truncated": truncated}
    except sqlite3.Error as e:
        return {"error": str(e)}
    finally:
        con.close()


def ask(history: list[dict], client: OpenAI | None = None) -> dict:
    """history: [{"role": "user"|"assistant", "content": str}, ...] ending with the new question.
    Returns {"answer": str, "queries": [str, ...]}."""
    client = client or OpenAI()
    messages: list[ChatCompletionMessageParam] = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages += [cast(ChatCompletionMessageParam, {"role": m["role"], "content": m["content"]}) for m in history]
    queries = []

    for _ in range(MAX_STEPS):
        msg = client.chat.completions.create(model=MODEL, tools=TOOLS, messages=messages).choices[0].message
        if not msg.tool_calls:
            return {"answer": (msg.content or "").strip(), "queries": queries}

        messages.append(cast(ChatCompletionMessageParam, {"role": "assistant", "content": msg.content,
                         "tool_calls": [tc.model_dump() for tc in msg.tool_calls]}))
        for call in msg.tool_calls:
            if call.type != "function":
                continue
            try:
                query = json.loads(call.function.arguments).get("query", "")
            except json.JSONDecodeError:
                query = ""
            queries.append(query)
            result = run_sql(query) if query else {"error": "invalid tool arguments"}
            messages.append({"role": "tool", "tool_call_id": call.id,
                             "content": json.dumps(result, default=str)})

    return {"answer": "I couldn't finish within the step limit. Try asking a narrower question.",
            "queries": queries}
