"""Quarter-level figures. Everything the report and the commentary say comes from here."""
from __future__ import annotations

import statistics
from collections import defaultdict

from .entities import norm_addr, town
from .rules import HELD, INCLUDED

BANDS = [("5 to 9 units", 5, 9), ("10 to 24 units", 10, 24), ("25 to 200 units", 25, 200)]


def quarter_stats(rows: list[dict], q: str) -> dict:
    sales = [r for r in rows if r["q"] == q and r["status"] == INCLUDED]
    ppu = sorted(r["ppu"] for r in sales if r["ppu"])
    by_town = defaultdict(list)
    for r in sales:
        by_town[town(r)].append(r)
    groups = defaultdict(list)
    for r in sales:
        groups[(norm_addr(r["Grantor Address"]), norm_addr(r["Grantee Address"]), r["rec"])].append(r)
    return dict(
        sales=sales, n=len(sales), volume=sum(r["price"] for r in sales),
        units=sum(r["units_final"] for r in sales), median_ppu=statistics.median(ppu) if ppu else None,
        ppu_range=(ppu[0], ppu[-1]) if ppu else None, n_ppu=len(ppu),
        held=sum(r["q"] == q and r["status"] == HELD for r in rows),
        flagged=sum(bool(r["flags"]) for r in sales),
        by_town=dict(sorted(by_town.items(), key=lambda kv: -sum(x["price"] for x in kv[1]))),
        portfolios=[g for g in groups.values() if len(g) > 1],
        top=max(sales, key=lambda r: r["price"]) if sales else None,
    )


def cut(rs: list[dict]) -> dict:
    p = [r["ppu"] for r in rs if r["ppu"]]
    return dict(n=len(rs), units=sum(r["units_final"] for r in rs), volume=sum(r["price"] for r in rs),
                median_ppu=statistics.median(p) if p else None)


def bands(stats: dict) -> list[tuple[str, dict]]:
    out = []
    for name, lo, hi in BANDS:
        rs = [r for r in stats["sales"] if lo <= r["units_final"] <= hi]
        if rs:
            out.append((name, cut(rs)))
    return out


def mm(x: float | None) -> str:
    if x is None:
        return "n/a"
    return f"${x / 1e6:,.1f}M" if x >= 1e6 else f"${x:,.0f}"


def pct_change(a: float | None, b: float | None) -> float | None:
    return None if not a or not b else (a - b) / b
