"""Load Wisconsin DOR Real Estate Transfer Return (RETR) CSV exports."""
from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path


def money(s: str | None) -> float:
    s = (s or "").replace("$", "").replace(",", "").strip()
    return float(s) if s else 0.0


def parse_date(s: str) -> dt.date:
    s = s.strip().split(" ")[0]
    for fmt in ("%m-%d-%Y", "%m/%d/%Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"unrecognized date: {s!r}")


def quarter_of(d: dt.date) -> str:
    return f"{d.year}Q{(d.month - 1) // 3 + 1}"


def quarter_bounds(q: str) -> tuple[dt.date, dt.date]:
    y, n = int(q[:4]), int(q[-1])
    start = dt.date(y, 3 * n - 2, 1)
    nxt = dt.date(y + 1, 1, 1) if n == 4 else dt.date(y, 3 * n + 1, 1)
    return start, nxt - dt.timedelta(days=1)


def prev_quarter(q: str) -> str:
    return quarter_of(quarter_bounds(q)[0] - dt.timedelta(days=1))


def qlabel(q: str) -> str:
    return f"Q{q[-1]} {q[:4]}"


def _cell(v) -> str:
    """Excel cells arrive as dates and floats; turn them back into the CSV's text form."""
    if v is None:
        return ""
    if isinstance(v, (dt.datetime, dt.date)):
        return v.strftime("%m-%d-%Y")
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def read_records(path: str | Path) -> list[dict]:
    """Raw records from a RETR export saved as .csv or .xlsx."""
    path = Path(path)
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        ws = load_workbook(path, read_only=True, data_only=True).active
        it = ws.iter_rows(values_only=True)
        for head in it:
            if head and "Document Number" in head:
                break
        else:
            raise ValueError(f"{path.name}: no 'Document Number' column found")
        head = [_cell(h).strip() for h in head]
        return [dict(zip(head, map(_cell, row))) for row in it]
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def load(paths: list[str | Path]) -> list[dict]:
    """Read one or more exports (.csv or .xlsx). Rows are de-duplicated on county + document + parcel."""
    rows: dict[tuple, dict] = {}
    for p in paths:
        for raw in read_records(p):
            r = {k: (v or "").strip() for k, v in raw.items() if k}
            if not r.get("Document Number"):
                continue
            r["doc"] = r["Document Number"]
            r["rec"] = parse_date(r["Recorded Date"])
            r["q"] = quarter_of(r["rec"])
            r["price"] = money(r["Sale Price"])
            r["units"] = int(money(r["Number of Units"]))
            rows[(r["County"], r["doc"], r["Parcel Number"])] = r
    return sorted(rows.values(), key=lambda r: (r["rec"], r["doc"]))
