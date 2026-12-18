"""Turns classified rows into what a reviewer sees: one question per outlier, research, and a suggested answer.

Suggestions are only suggestions. Nothing here changes a number; only a saved decision does.
"""
from __future__ import annotations

from collections import Counter

from .entities import address, town, who
from .ingest import qlabel
from .rules import INCLUDED, REMOVED


def _question(kinds: set[str]) -> str:
    unit_doubt = bool(kinds & {"units", "price"})
    if "related" in kinds and unit_doubt:
        return "Is this an arm's-length sale, and how many units did it include?"
    if "related" in kinds:
        return "Is this an arm's-length sale between unrelated parties?"
    if "price" in kinds:
        return "Is this a full sale of the building, and how many units did it include?"
    return "How many units did this sale include?"


def suggest(r: dict, cfg: dict) -> dict | None:
    """A suggested answer from research, or None when the evidence is thin or split."""
    f = r.get("finding") or {}
    if not f:
        return None
    kinds = {k for k, _ in r["flags"]}
    rp = f.get("related_probability")
    est, conf = f.get("units_estimate"), f.get("units_confidence") or 0
    if "related" in kinds and rp is not None and rp >= 0.7:
        return {"keep": False, "units": None, "why": f"Research puts the chance the parties are related at {rp:.0%}."}
    if kinds & {"units", "price"}:
        if est and conf >= cfg["rules"]["min_unit_confidence"]:
            return {"keep": True, "units": est, "why": f"Research found {est} units ({conf:.0%} confident)."}
        if "price" in kinds:
            return {"keep": False, "units": None,
                    "why": "The unit count could not be confirmed and the price is far below a full sale."}
        return {"keep": True, "units": None,
                "why": "The unit count could not be confirmed. Keep the sale in totals without a per-unit price."}
    if "related" in kinds and rp is not None and rp < 0.4:
        return {"keep": True, "units": None, "why": f"Research puts the chance the parties are related at only {rp:.0%}."}
    return None


def card(r: dict, cfg: dict) -> dict:
    kinds = {k for k, _ in r["flags"]}
    f = r.get("finding")
    ov = r.get("override")
    return {
        "doc": r["doc"], "quarter": qlabel(r["q"]), "recorded": r["rec"].isoformat(),
        "address": address(r), "town": town(r), "units": r["units"], "price": r["price"],
        "ppu": round(r["price"] / r["units"]) if r["units"] else None,
        "seller": who(r, "Grantor"), "buyer": who(r, "Grantee"),
        "flags": [{"kind": k, "text": t} for k, t in r["flags"]],
        "question": _question(kinds), "ask_units": bool(kinds & {"units", "price"}),
        "finding": None if not f else {k: f.get(k) for k in
                                       ("summary", "sources", "related_probability", "units_estimate", "units_confidence", "method")},
        "suggestion": suggest(r, cfg),
        "answer": None if ov is None else {"keep": ov.get("keep"), "units": ov.get("units"), "note": ov.get("note", "")},
    }


def removed_item(r: dict) -> dict:
    return {"doc": r["doc"], "quarter": qlabel(r["q"]), "address": address(r), "town": town(r), "units": r["units"],
            "price": r["price"], "why": r["restored"] or r["why"], "restored": bool(r["restored"]),
            "seller": who(r, "Grantor"), "buyer": who(r, "Grantee")}


def reason_group(why: str) -> str:
    for key, label in (("Condominium", "Condominium sales"), ("Correction", "Corrections to earlier filings"),
                       ("Related parties", "Related parties (declared on the filing)"), ("No sale price", "No sale price"),
                       ("Same party", "Same party on both sides"), ("Outside", "Outside the unit range")):
        if why.startswith(key):
            return label
    return "Other"


def snapshot(rows: list[dict], cfg: dict, missing: list) -> dict:
    """Everything the review screen needs, in one JSON-friendly dict."""
    cards = [card(r, cfg) for r in rows if r["flags"]]
    rule_removed = [r for r in rows if (r["status"] == REMOVED and not r["flags"]) or r.get("restored")]
    groups = Counter(reason_group(r["restored"] or r["why"]) for r in rule_removed)
    quarters = sorted({r["q"] for r in rows if r["status"] == INCLUDED}, reverse=True)
    return {
        "records": len(rows),
        "included": sum(r["status"] == INCLUDED for r in rows),
        "quarters": [{"key": q, "label": qlabel(q)} for q in quarters],
        "cards": cards,
        "answered": sum(c["answer"] is not None for c in cards),
        "removed": [dict(removed_item(r), group=reason_group(r["restored"] or r["why"])) for r in rule_removed],
        "removed_groups": [{"label": k, "n": v} for k, v in groups.most_common()],
        "missing": [{"doc": p, "address": address(r), "town": town(r), "corrected": r["rec"].isoformat()} for p, r in missing],
    }
