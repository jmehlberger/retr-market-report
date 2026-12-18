"""Commentary agent with a numeric guardrail.

The model only sees a facts sheet built from metrics.py. Every number in what it writes must appear
verbatim in that sheet, otherwise the draft is rejected and retried once, then replaced by a
deterministic template. So the commentary can be worded by a model but never invents a figure.
"""
from __future__ import annotations

import datetime as dt
import re

from ..entities import address, town
from ..ingest import qlabel
from ..metrics import bands, mm, pct_change

SYSTEM = """You write the short market commentary that opens a broker's quarterly apartment sales report.
Use only the facts given. Every number you write must appear exactly as written in the facts.
Two or three sentences, under 70 words. Plain and specific: what moved, where, and what drove it.
No forecasts, no advice, no hype words, no mention of data sources or methodology."""


def _pct(x: float) -> str:
    return f"{abs(x):.0%}"


def facts(cur: dict, prev: dict, q: str, pq: str, thru: dt.date, partial: bool) -> list[str]:
    lab = qlabel(q) + (f" through {thru:%B} {thru.day}" if partial else "")
    out = [f"{lab}: {cur['n']} sales, {mm(cur['volume'])} total volume, {cur['units']} units"
           + (f", median price per unit ${cur['median_ppu']:,.0f}." if cur["median_ppu"] else ".")]
    if prev["n"]:
        out.append(f"{qlabel(pq)}: {prev['n']} sales, {mm(prev['volume'])} total volume, {prev['units']} units"
                   + (f", median price per unit ${prev['median_ppu']:,.0f}." if prev["median_ppu"] else "."))
        if (v := pct_change(cur["volume"], prev["volume"])) is not None:
            out.append(f"Volume {'up' if v >= 0 else 'down'} {_pct(v)} from {qlabel(pq)}.")
        if (m := pct_change(cur["median_ppu"], prev["median_ppu"])) is not None:
            out.append(f"Median price per unit {'up' if m >= 0 else 'down'} {_pct(m)} from {qlabel(pq)}.")
    if partial:
        out.append(f"The quarter is not over; figures are through {thru:%B} {thru.day}.")
    if top := cur["top"]:
        out.append(f"Largest single sale: {address(top)} in {town(top)}, {mm(top['price'])}, "
                   f"{_pct(top['price'] / cur['volume'])} of volume.")
    for g in cur["portfolios"]:
        v = sum(r["price"] for r in g)
        out.append(f"Portfolio trade: {' and '.join(address(r) for r in g)} sold by one seller to one buyer on the same day, "
                   f"{sum(r['units_final'] for r in g)} units for {mm(v)}, {_pct(v / cur['volume'])} of volume.")
    if cur["by_town"]:
        t, rs = next(iter(cur["by_town"].items()))
        v = sum(r["price"] for r in rs)
        out.append(f"{t} had {len(rs)} of the {cur['n']} sales and {_pct(v / cur['volume'])} of volume.")
    if b := bands(cur):
        name, c = max(b, key=lambda x: x[1]["volume"])
        out.append(f"Buildings of {name} made up {_pct(c['volume'] / cur['volume'])} of volume.")
        small = [c for n, c in b if n.startswith("5 ")]
        if small and small[0]["median_ppu"]:
            out.append(f"Buildings of 5 to 9 units had a median of ${small[0]['median_ppu']:,.0f} per unit.")
    return out


def numbers(text: str) -> set[str]:
    return {t.replace(",", "") for t in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def unsupported(text: str, facts_text: str) -> set[str]:
    return numbers(text) - numbers(facts_text)


def template(cur: dict, prev: dict, q: str, pq: str, thru: dt.date, partial: bool) -> str:
    v = pct_change(cur["volume"], prev["volume"]) if prev["n"] else None
    if partial:
        s1 = f"{qlabel(q)} has recorded {cur['n']} apartment sales totaling {mm(cur['volume'])} so far"
        s1 += f", {_pct(v)} {'more' if v >= 0 else 'less'} volume than all of {qlabel(pq)}." if v is not None else "."
    else:
        s1 = f"{qlabel(q)} saw {cur['n']} apartment sales totaling {mm(cur['volume'])}"
        s1 += f", {'up' if v >= 0 else 'down'} {_pct(v)} in volume from {qlabel(pq)}." if v is not None else "."
    parts = [s1]
    if cur["portfolios"]:
        g = max(cur["portfolios"], key=lambda g: sum(r["price"] for r in g))
        val = sum(r["price"] for r in g)
        parts.append(f"One portfolio trade, {' and '.join(address(r) for r in g)}, accounted for {_pct(val / cur['volume'])} of that.")
    elif cur["top"] and cur["top"]["price"] / cur["volume"] >= 0.25:
        parts.append(f"The largest sale, {address(cur['top'])}, was {_pct(cur['top']['price'] / cur['volume'])} of it.")
    m = pct_change(cur["median_ppu"], prev["median_ppu"]) if prev["n"] else None
    if m is not None:
        parts.append(f"The median price per unit {'rose' if m >= 0 else 'fell'} {_pct(m)} to ${cur['median_ppu']:,.0f}.")
    elif cur["median_ppu"]:
        parts.append(f"The median price per unit was ${cur['median_ppu']:,.0f}.")
    return " ".join(parts)


def write(cur: dict, prev: dict, q: str, pq: str, thru: dt.date, partial: bool, client=None, model: str = "") -> tuple[str, str]:
    """Returns (text, source) where source is 'agent' or 'template'."""
    sheet = "\n".join(facts(cur, prev, q, pq, thru, partial))
    fallback = template(cur, prev, q, pq, thru, partial)
    assert not unsupported(fallback, sheet), "template used a number missing from the facts sheet"
    if client is None or not cur["n"]:
        return fallback, "template"
    messages = [{"role": "user", "content": f"Facts:\n{sheet}\n\nWrite the commentary."}]
    for _ in range(2):
        resp = client.messages.create(model=model, max_tokens=300, system=SYSTEM, messages=messages)
        text = "".join(getattr(b, "text", "") for b in resp.content).strip()
        bad = unsupported(text, sheet)
        if text and not bad and len(text.split()) <= 90:
            return text, "agent"
        messages += [{"role": "assistant", "content": text},
                     {"role": "user", "content": f"These numbers are not in the facts: {', '.join(sorted(bad)) or 'none'}. "
                                                 "Rewrite using only numbers from the facts, under 70 words."}]
    return fallback, "template"
