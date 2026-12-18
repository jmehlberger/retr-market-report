"""Deterministic screening: what counts as an arm's-length multifamily sale, and what looks off.

Order of operations
  1. Hard rules remove condos, corrections, related-party filings, $0 transfers and out-of-range sizes.
  2. Soft checks flag sales that might be related parties or might have a wrong unit count.
  3. Research findings (agent or manual) and reviewer decisions resolve those flags.
     A reviewer can also restore a record the hard rules removed (keep = true).
"""
from __future__ import annotations

import re
import statistics

from .entities import build_links, find_link, party, surnames

INCLUDED, HELD, REMOVED = "included", "held", "removed"


def _removal_reason(r: dict, lo: int, hi: int) -> str:
    seller, buyer = party(r, "Grantor"), party(r, "Grantee")
    rel, conv = r["Grantor/Grantee Relationship"], r["Conveyance Type"]
    if r["Property Type"] == "Condominium" or r["Condominium Name"] or r["Document Type"] == "Condominium deed":
        return "Condominium"
    if "correction" in conv.lower() or r["Fee Exemption"].startswith("3 "):
        return "Correction to an earlier filing, not a new sale"
    if rel != "No relationship":
        return f"Related parties ({rel.lower()}): {r['Grantor/Grantee Explain'] or conv}"
    if r["price"] <= 0:
        return f"No sale price ({conv.lower()})"
    if shared := seller & buyer:
        return "Same party on both sides: " + "; ".join(sorted(v for _, v in shared))
    if not lo <= r["units"] <= hi:
        return f"Outside {lo}-{hi} units ({r['units']} listed)"
    return ""


def _size_flags(r: dict, median_ppu: float, rc: dict) -> list[tuple[str, str]]:
    flags = []
    ppu = r["price"] / r["units"]
    legal = r["Legal Description"]
    here = r["Municipality"].split(",")[0].lower()
    towns = {t.strip().lower() for t in re.findall(r"(?:City|Village|Town) of ([A-Z][A-Za-z]+(?: [A-Z][a-z]+)?)", legal)}
    others = {t for t in towns if t.split()[0] != here.split()[0]}
    addrs = sorted(set(re.findall(r"Property Address:\s*([^,]+),", legal)))
    if len(addrs) > 1:
        flags.append(("units", f"Price covers {len(addrs)} addresses ({' and '.join(addrs)}), but only {r['units']} units are listed."))
    elif others:
        flags.append(("units", f"Price also covers land in {', '.join(sorted(others)).title()}; "
                               f"the {r['units']} units listed may cover only the {here.title()} property."))
    elif median_ppu and ppu > median_ppu * rc["high_ppu_ratio"]:
        flags.append(("units", f"${ppu:,.0f} per unit is {ppu / median_ppu:.1f}x the typical sale in this data; "
                               "the unit count may be low or other space may be included."))
    if median_ppu and ppu < median_ppu * rc["low_ppu_ratio"]:
        flags.append(("price", f"${ppu:,.0f} per unit is far below the typical sale; "
                               "either the unit count is wrong or it is not a full-price sale."))
    return flags


def classify(rows: list[dict], cfg: dict, findings: dict | None = None, overrides: dict | None = None) -> list:
    """Annotate rows in place. Returns corrections whose original filing is missing from the data."""
    findings, overrides = findings or {}, overrides or {}
    lo, hi, rc = cfg["report"]["min_units"], cfg["report"]["max_units"], cfg["rules"]
    graph = build_links(rows)

    for r in rows:
        r.update(status=INCLUDED, why="", flags=[], restored="", finding=findings.get(r["doc"]),
                 override=overrides.get(r["doc"]), units_final=r["units"], units_confident=True, units_source="filing")
        if why := _removal_reason(r, lo, hi):
            if (r["override"] or {}).get("keep") is True and r["price"] > 0:
                r["restored"] = why          # a reviewer overruled the rule
            else:
                r["status"], r["why"] = REMOVED, why
                continue
        if names := surnames(r, "Grantor") & surnames(r, "Grantee"):
            r["flags"].append(("related", f"Seller and buyer contacts share the surname {', '.join(sorted(names)).title()}, "
                                          "but the filing says no relationship."))
        elif path := find_link(graph, r):
            r["flags"].append(("related", "Seller and buyer connect through other filings: " + " > ".join(v for _, v in path)))

    clean = [r["price"] / r["units"] for r in rows if r["status"] == INCLUDED and not r["flags"]]
    median_ppu = statistics.median(clean) if clean else 0
    for r in rows:
        if r["status"] == INCLUDED:
            r["flags"] += _size_flags(r, median_ppu, rc)

    for r in rows:
        if r["status"] != INCLUDED:
            continue
        ov, f = r["override"] or {}, r["finding"] or {}
        if ov.get("keep") is False:
            r["status"], r["why"] = REMOVED, "Removed on review" + (f": {ov['note']}" if ov.get("note") else "")
            continue
        unit_doubt = any(k in ("units", "price") for k, _ in r["flags"])
        if ov.get("units"):
            r.update(units_final=int(ov["units"]), units_confident=True, units_source="reviewer")
        elif unit_doubt and f.get("units_estimate") and f.get("units_confidence", 0) >= rc["min_unit_confidence"]:
            r.update(units_final=int(f["units_estimate"]), units_confident=True, units_source="research")
        elif unit_doubt:
            r["units_confident"] = False
        r["reviewed"] = ov.get("keep") is True
        if r["flags"] and rc.get("flagged_policy", "keep") == "hold" and not r["reviewed"]:
            r["status"], r["why"] = HELD, " ".join(t for _, t in r["flags"])

    for r in rows:
        r["ppu"] = r["price"] / r["units_final"] if r["status"] == INCLUDED and r["units_confident"] else None

    docs = {r["doc"] for r in rows}
    lo_doc, hi_doc = min(int(d) for d in docs), max(int(d) for d in docs)
    return [(p, r) for r in rows
            if "correction" in r["Conveyance Type"].lower()
            and (p := r["Previous Document Number"]).isdigit() and lo_doc <= int(p) <= hi_doc and p not in docs]


def markers(r: dict) -> str:
    """Footnote symbols for the sales table."""
    m = ""
    if any(k == "related" for k, _ in r["flags"]) and not r.get("reviewed"):
        m += "†"
    if r["units_source"] in ("research", "reviewer") and r["units_final"] != r["units"]:
        m += "‡"
    if not r["units_confident"]:
        m += "*"
    return m
