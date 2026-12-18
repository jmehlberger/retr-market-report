"""Name and address matching, so the same owner is recognized across filings."""
from __future__ import annotations

import re
from collections import defaultdict, deque

SUFFIX = {"LLC", "LLP", "LP", "INC", "CORP", "LTD", "CO", "THE", "TRUST", "PARTNERSHIP", "LIMITED"}
NOT_A_PERSON = {"REALTY", "ENTERPRISES", "PROPERTIES", "GROUP", "REMAX", "PREFERRED", "MANAGEMENT", "TITLE", "BANK"}


def norm_name(s: str) -> str:
    w = re.sub(r"[^A-Z0-9 ]", " ", s.upper().replace(",", " ").replace("'", "")).split()
    return " ".join(x for x in w if x not in SUFFIX)


def norm_addr(s: str) -> str:
    """House number + street word + ZIP: '3801 REGENT ST UPPR' == '3801 REGENT STREET, UPPER'."""
    s = s.upper()
    z = re.findall(r"\b\d{5}\b(?:-\d{4})?", s)
    z = z[-1][:5] if z else ""
    m = re.search(r"P\.?\s?O\.?\s*BOX\s*(\w+)", s)
    if m:
        return f"PO BOX {m.group(1)} {z}"
    w = [x for x in re.sub(r"[^A-Z0-9 ]", " ", s).split()
         if x not in ("N", "S", "E", "W", "NORTH", "SOUTH", "EAST", "WEST")]
    return f"{w[0]} {w[1]} {z}" if len(w) > 1 else ""


def party(r: dict, side: str) -> set[tuple[str, str]]:
    """Identifiers for one side of a filing: its name, its contact's name, its mailing address."""
    ids = set()
    for key in (f"{side} Name", f"{side} Agent Name"):
        if r.get(key):
            ids.add(("name", norm_name(r[key])))
    if r.get(f"{side} Address"):
        ids.add(("addr", norm_addr(r[f"{side} Address"])))
    return {i for i in ids if i[1]}


def build_links(rows: list[dict]) -> dict:
    """Graph joining every name and address that appear together on one side of a filing."""
    g: dict = defaultdict(dict)
    for r in rows:
        for side in ("Grantor", "Grantee"):
            ids = sorted(party(r, side))
            for a in ids:
                for b in ids:
                    if a != b:
                        g[a].setdefault(b, r["doc"])
    return g


def find_link(g: dict, r: dict) -> list | None:
    """Shortest chain of shared names/addresses from seller to buyer through other filings."""
    start, goal = party(r, "Grantor"), party(r, "Grantee")
    seen, todo = {s: None for s in start}, deque(sorted(start))
    while todo:
        n = todo.popleft()
        if n in goal:
            path = []
            while n:
                path.append(n)
                n = seen[n]
            return path[::-1]
        for m in g[n]:
            if m not in seen:
                seen[m] = n
                todo.append(m)
    return None


def surnames(r: dict, side: str) -> set[str]:
    out = set()
    nm = r.get(f"{side} Name", "")
    if r.get(f"{side} Type") in ("Individual", "Decedent") and "," in nm:
        out.add(nm.split(",")[0].strip().upper())
    w = re.sub(r"[^A-Z ]", "", r.get(f"{side} Agent Name", "").upper()).split()
    if 2 <= len(w) <= 5 and not set(w) & NOT_A_PERSON:
        out.add(w[-1])
    return out


# ---------------------------------------------------------------- display text
UPPER = {"LLC", "LLP", "LP", "II", "III", "IV", "CSM", "USA", "WI", "UW", "HH", "ABL"}
SMALL = {"of", "and", "the", "at", "dated", "any"}
STREET = {"STREET": "St", "ROAD": "Rd", "AVENUE": "Ave", "DRIVE": "Dr", "LANE": "Ln", "COURT": "Ct",
          "CIRCLE": "Cir", "PARKWAY": "Pkwy", "CROSSING": "Xing", "NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W"}
SPELLING = {"CRESECENT": "CRESCENT"}
TOWN_FIX = {"Deforest": "DeForest"}


def tidy(s: str) -> str:
    out = []
    for i, w in enumerate(re.split(r"(\s+|-)", s.replace("APTS.", "Apts").strip())):
        core = re.sub(r"[^A-Za-z0-9']", "", w)
        acronym = core.isalpha() and len(core) > 2 and not re.search("[AEIOUY]", core.upper()) and core.upper() != "ST"
        if core.upper() in UPPER or acronym:
            out.append(w.upper())
        elif i and core.lower() in SMALL:
            out.append(w.lower())
        else:
            out.append(w[:1].upper() + w[1:].lower() if w else w)
    return re.sub(r"\bO'([a-z])", lambda m: "O'" + m.group(1).upper(), "".join(out))


def who(r: dict, side: str) -> str:
    n = re.sub(r",? AND ANY AMENDMENTS THERETO", "", r[f"{side} Name"], flags=re.I)
    if r[f"{side} Type"] in ("Individual", "Decedent") and "," in n:
        last, first = n.split(",", 1)
        return tidy(f"{first.strip()} {last.strip()}")
    return tidy(n)


def address(r: dict) -> str:
    out = []
    for w in r["Physical Address"].split(";")[0].strip().upper().split():
        w = SPELLING.get(w, w).rstrip(".")
        out.append(STREET.get(w, w if w[0].isdigit() else w.title()))
    return " ".join(out) + (" & others" if ";" in r["Physical Address"] else "")


def town(r: dict) -> str:
    t = r["Municipality"].split(",")[0]
    return TOWN_FIX.get(t, t)
