"""Command line.

  retr-report investigate data/raw/*.csv --quarter 2026Q4   research flagged deals (needs ANTHROPIC_API_KEY)
  retr-report build       data/raw/*.csv --quarter 2026Q4   build the PDF and the audit workbook
  retr-report run         data/raw/*.csv --quarter 2026Q4   both, in order
  retr-report serve                                         the web app: upload, review outliers, build
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
import tomllib
from pathlib import Path

from . import findings as fs
from .config import load_config
from .agents import commentator, investigator
from .agents.llm import get_client
from .entities import address, town
from .ingest import load, prev_quarter, qlabel, quarter_bounds
from .metrics import quarter_stats
from .render.pdf import build_pdf
from .render.xlsx import build_xlsx
from .rules import INCLUDED, classify


def _setup(a):
    cfg = load_config(a.config)
    q = a.quarter.upper().replace("-", "").replace(" ", "")
    if not re.fullmatch(r"20\d\dQ[1-4]", q):
        sys.exit("--quarter should look like 2026Q4")
    rows = load(a.csv)
    if not any(r["q"] == q for r in rows):
        sys.exit(f"no records recorded in {q} in that data")
    return cfg, q, rows


def investigate(a) -> int:
    cfg, q, rows = _setup(a)
    classify(rows, cfg, fs.load_findings(a.findings), fs.load_reviews(a.overrides, a.decisions))
    todo = [r for r in rows if r["status"] == INCLUDED and r["flags"] and not r["override"] and (a.force or not r["finding"])]
    if not todo:
        print("Nothing new to research.")
        return 0
    client = None if a.no_agents else get_client()
    if client is None:
        print(f"{len(todo)} flagged sale(s) need research, but no ANTHROPIC_API_KEY is set (or --no-agents was given):")
        for r in todo:
            print(f"  {r['doc']}  {address(r)}, {town(r)}: " + " ".join(t for _, t in r["flags"]))
        return 0
    for r in todo:
        print(f"Researching {r['doc']} {address(r)} ...", flush=True)
        try:
            f = investigator.investigate(r, client, cfg)
        except Exception as e:  # one bad deal should not stop the batch
            print(f"  failed: {e}")
            continue
        fs.save_finding(a.findings, f)
        print(f"  related={f['related_probability']} units={f['units_estimate']} ({f['units_confidence']:.0%}): {f['summary'][:120]}")
    return 0


def build(a) -> int:
    cfg, q, rows = _setup(a)
    pulled = dt.date.fromisoformat(a.pulled) if a.pulled else dt.date.today()
    missing = classify(rows, cfg, fs.load_findings(a.findings), fs.load_reviews(a.overrides, a.decisions))
    pq = prev_quarter(q)
    cur, prev = quarter_stats(rows, q), quarter_stats(rows, pq)
    end = quarter_bounds(q)[1]
    client = None if a.no_agents else get_client()
    text, source = commentator.write(cur, prev, q, pq, min(pulled, end), pulled < end, client, cfg["agents"]["model"])
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    pdf = out / f"{cfg['report']['title']} {q}.pdf"
    xlsx = out / "Sales audit.xlsx"
    here = [(p, r) for p, r in missing if r["q"] == q]
    build_pdf(pdf, rows, q, pq, cur, prev, text, pulled, cfg, here)
    build_xlsx(xlsx, rows, pulled)
    med = f"${cur['median_ppu']:,.0f}" if cur["median_ppu"] else "n/a"
    print(f"{qlabel(q)}: {cur['n']} sales, ${cur['volume']:,.0f}, {cur['units']} units, median per unit {med}, "
          f"{cur['flagged']} flagged, commentary by {source}")
    print(f"Wrote {pdf} and {xlsx}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="retr-report", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("investigate", "build", "run"):
        p = sub.add_parser(name)
        p.add_argument("csv", nargs="+", help="RETR export CSV(s) from the Wisconsin DOR site")
        p.add_argument("--quarter", required=True, help="for example 2026Q4")
        p.add_argument("--config", default="config/dane_multifamily.toml")
        p.add_argument("--findings", default="data/findings")
        p.add_argument("--overrides", default="config/overrides.toml")
        p.add_argument("--decisions", default="data/decisions.json", help="answers saved by the web app")
        p.add_argument("--out", default="out")
        p.add_argument("--pulled", help="download date, YYYY-MM-DD (default today)")
        p.add_argument("--no-agents", action="store_true", help="run fully offline")
        p.add_argument("--force", action="store_true", help="re-research deals that already have findings")
    sv = sub.add_parser("serve", help="open the web app")
    sv.add_argument("--port", type=int, default=8765)
    sv.add_argument("--config", default="config/dane_multifamily.toml")
    sv.add_argument("--no-browser", action="store_true", help="don't open a browser tab")
    sv.add_argument("--no-agents", action="store_true", help="run without AI even if a key is set")
    a = ap.parse_args(argv)
    if a.cmd == "serve":
        from .web.server import App, serve
        app = App(config=a.config)
        if a.no_agents:
            app.client = None
        serve(app, port=a.port, open_browser=not a.no_browser)
        return 0
    if a.cmd == "investigate":
        return investigate(a)
    if a.cmd == "build":
        return build(a)
    return investigate(a) or build(a)


if __name__ == "__main__":
    raise SystemExit(main())
