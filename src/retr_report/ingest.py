"""Load Wisconsin DOR Real Estate Transfer Return (RETR) CSV exports."""
from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path


def money(s: str | None) -> float:
    s = (s or "").replace("$", "").replace(",", "").strip()
    return float(s) if s else 0.0


def parse_date(s: str) -> dt.date:
    return dt.datetime.strptime(s.strip(), "%m-%d-%Y").date()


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


def load(paths: list[str | Path]) -> list[dict]:
    """Read one or more exports. Rows are de-duplicated on county + document + parcel."""
    rows: dict[tuple, dict] = {}
    for p in paths:
        with open(p, newline="", encoding="utf-8-sig") as f:
            for raw in csv.DictReader(f):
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
