import argparse
import sqlite3
import sys

import openpyxl

NON_TRADE_SHEETS = {"Estimate", "BOM", "Sources"}
HEADER_ROW = 6


def num(v):
    """Return a float for numeric cells, None for blanks/text/formulas."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", "").replace("$", "")
    if not s or s.startswith("="):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def text(v):
    if v is None:
        return None
    s = str(v).strip()
    return None if not s or s.startswith("=") else s


def price(qty, mat_rate, hours, labour_rate):
    if qty is None:
        return None, None
    unit_rate = round((mat_rate or 0) + (hours or 0) * (labour_rate or 0), 2)
    return unit_rate, round(qty * unit_rate, 2)


SCHEMA = """
DROP TABLE IF EXISTS bom_lines;
CREATE TABLE bom_lines (
    line_no INTEGER, trade TEXT, category TEXT, item TEXT, size TEXT, spec TEXT,
    qty REAL, unit TEXT, material_rate REAL, hours_per_unit REAL, labour_rate REAL,
    unit_rate REAL, amount REAL, drawing TEXT, status TEXT, note TEXT,
    price_basis TEXT, price_note TEXT, takeoff_line TEXT
);
DROP TABLE IF EXISTS trade_lines;
CREATE TABLE trade_lines (
    trade TEXT, item TEXT, size TEXT, spec TEXT,
    qty REAL, unit TEXT, material_rate REAL, hours_per_unit REAL, labour_rate REAL,
    material_cost REAL, labour_hours REAL, labour_cost REAL, unit_rate REAL, amount REAL,
    drawing TEXT, price_basis TEXT, price_note TEXT, takeoff_lines TEXT
);
DROP TABLE IF EXISTS sources;
CREATE TABLE sources (topic TEXT, basis TEXT);
"""


def load_bom(ws, max_rows):
    rows = []
    for r in ws.iter_rows(min_row=HEADER_ROW + 1, values_only=True):
        if max_rows is not None and len(rows) >= max_rows:
            break
        r = (list(r) + [None] * 19)[:19]
        item = text(r[3])
        if item is None and r[0] is None:
            continue
        qty, mat, hrs, lab = num(r[6]), num(r[8]), num(r[9]), num(r[10])
        unit_rate, amount = price(qty, mat, hrs, lab)
        rows.append((
            int(n) if (n := num(r[0])) is not None else None, text(r[1]), text(r[2]),
            item, text(r[4]), text(r[5]), qty, text(r[7]), mat, hrs, lab,
            unit_rate, amount, text(r[13]), text(r[14]), text(r[15]),
            text(r[16]), text(r[17]), text(r[18]),
        ))
    return rows


def load_trade_tab(ws, max_rows):
    rows, seen = [], 0
    for r in ws.iter_rows(min_row=HEADER_ROW + 1, values_only=True):
        if max_rows is not None and seen >= max_rows:
            break
        seen += 1
        r = (list(r) + [None] * 19)[:19]
        item = text(r[1])
        if item is None:
            continue
        qty, mat, hrs, lab = num(r[4]), num(r[6]), num(r[7]), num(r[8])
        unit_rate, amount = price(qty, mat, hrs, lab)
        material_cost = round(qty * (mat or 0), 2) if qty is not None else None
        labour_hours = qty * (hrs or 0) if qty is not None else None
        labour_cost = round(labour_hours * (lab or 0), 2) if labour_hours is not None else None
        rows.append((
            ws.title, item, text(r[2]), text(r[3]), qty, text(r[5]), mat, hrs, lab,
            material_cost, labour_hours, labour_cost, unit_rate, amount,
            text(r[15]), text(r[16]), text(r[17]), text(r[18]),
        ))
    return rows


def load_sources(ws, max_rows):
    rows = []
    for i, r in enumerate(ws.iter_rows(min_row=5, values_only=True)):
        if max_rows is not None and i >= max_rows:
            break
        if text(r[0]) or text(r[1]):
            rows.append((text(r[0]), text(r[1])))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("xlsx")
    ap.add_argument("--db", default="bom.db")
    ap.add_argument("--max-rows", type=int, default=None)
    args = ap.parse_args()

    wb = openpyxl.load_workbook(args.xlsx, read_only=True, data_only=True)
    con = sqlite3.connect(args.db)
    con.executescript(SCHEMA)

    bom = load_bom(wb["BOM"], args.max_rows)
    con.executemany(f"INSERT INTO bom_lines VALUES ({','.join('?' * 19)})", bom)

    trade_count = 0
    for ws in wb.worksheets:
        if ws.title in NON_TRADE_SHEETS:
            continue
        rows = load_trade_tab(ws, args.max_rows)
        con.executemany(f"INSERT INTO trade_lines VALUES ({','.join('?' * 18)})", rows)
        trade_count += len(rows)

    if "Sources" in wb.sheetnames:
        con.executemany("INSERT INTO sources VALUES (?,?)", load_sources(wb["Sources"], args.max_rows))

    con.execute("CREATE INDEX IF NOT EXISTS ix_trade ON trade_lines(trade)")
    con.execute("CREATE INDEX IF NOT EXISTS ix_bom_takeoff ON bom_lines(takeoff_line)")
    con.commit()
    print(f"bom_lines: {len(bom)} rows, trade_lines: {trade_count} rows -> {args.db}", file=sys.stderr)


if __name__ == "__main__":
    main()
