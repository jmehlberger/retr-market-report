"""Local web app: upload an export, answer the outlier questions, name the report, download it.

    retr-report serve            then open http://127.0.0.1:8765

Standard library only. It binds to localhost, so nothing is exposed to your network, and the API key
(if set) stays on the server side and never reaches the page.
"""
from __future__ import annotations

import base64
import copy
import datetime as dt
import json
import re
import threading
import tomllib
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote

from .. import findings as fs
from ..config import load_config
from ..agents import commentator, investigator
from ..agents.llm import get_client
from ..ingest import load, prev_quarter, qlabel, quarter_bounds
from ..entities import address, town, who
from ..metrics import BANDS, mm, quarter_stats
from ..render.pdf import build_pdf
from ..render.xlsx import build_xlsx
from ..review import snapshot
from ..rules import INCLUDED, classify, markers

STATIC = Path(__file__).with_name("index.html")
SAFE_NAME = re.compile(r"[^A-Za-z0-9 ._-]")


class App:
    def __init__(self, config="config/dane_multifamily.toml", findings="data/findings", overrides="config/overrides.toml",
                 decisions="data/decisions.json", raw="data/raw", out="out", settings="data/report_settings.json", client=None):
        self.config, self.findings, self.overrides = Path(config), Path(findings), Path(overrides)
        self.decisions, self.raw, self.out, self.settings = Path(decisions), Path(raw), Path(out), Path(settings)
        self.client = client if client is not None else get_client()
        self.files: list[Path] = []
        self.rows: list[dict] = []
        self.missing: list = []
        self.lock = threading.Lock()

    # ------------------------------------------------------------ state
    def cfg(self) -> dict:
        return load_config(self.config)

    def reload(self) -> None:
        self.rows = load(self.files) if self.files else []
        self.missing = classify(self.rows, self.cfg(), fs.load_findings(self.findings),
                                fs.load_reviews(self.overrides, self.decisions)) if self.rows else []

    def row(self, doc: str) -> dict:
        for r in self.rows:
            if r["doc"] == str(doc):
                return r
        raise KeyError(f"document {doc} is not in the loaded data")

    def state(self) -> dict:
        if not self.rows:
            return {"loaded": False}
        return {"loaded": True, "files": [p.name for p in self.files], **snapshot(self.rows, self.cfg(), self.missing)}

    def defaults(self) -> dict:
        rep = self.cfg()["report"]
        saved = json.loads(self.settings.read_text()) if self.settings.exists() else {}
        return {"title": saved.get("title", rep["title"]), "prepared_by": saved.get("prepared_by", rep.get("prepared_by", "")),
                "contact": saved.get("contact", rep.get("contact", ""))}

    # ------------------------------------------------------------ actions
    def status(self) -> dict:
        raw = sorted(p.name for p in self.raw.glob("*") if p.suffix.lower() in (".csv", ".xlsx")) if self.raw.exists() else []
        th = self.cfg()["theme"]
        return {"agents": self.client is not None, "raw_files": raw, "defaults": self.defaults(), "today": dt.date.today().isoformat(),
                "theme": {"accent": th["accent"], "accent_text": th["accent_text"]}}

    def upload(self, files: list[dict]) -> dict:
        if not files:
            raise ValueError("no files received")
        self.raw.mkdir(parents=True, exist_ok=True)
        saved = []
        for f in files:
            name = SAFE_NAME.sub("_", Path(f["name"]).name)
            if Path(name).suffix.lower() not in (".csv", ".xlsx"):
                raise ValueError(f"{name}: upload the RETR export as .csv or .xlsx")
            path = self.raw / name
            path.write_bytes(base64.b64decode(f["data"].split(",")[-1]))
            saved.append(path)
        return self.use(saved)

    def use(self, paths: list[Path]) -> dict:
        previous = self.files
        self.files = paths
        try:
            self.reload()
        except Exception:
            self.files = previous
            self.reload()
            raise
        return self.state()

    def use_raw(self) -> dict:
        return self.use(sorted(p for p in self.raw.glob("*") if p.suffix.lower() in (".csv", ".xlsx")))

    def decide(self, doc: str, keep: bool | None, units=None, note: str = "") -> dict:
        self.row(doc)
        fs.save_decision(self.decisions, doc, keep, int(units) if units not in (None, "") else None, note or "")
        self.reload()
        return self.state()

    def investigate(self, doc: str) -> dict:
        if self.client is None:
            raise ValueError("AI research needs ANTHROPIC_API_KEY set before starting the app")
        r = self.row(doc)
        fs.save_finding(self.findings, investigator.investigate(r, self.client, self.cfg()))
        self.reload()
        return self.state()

    def _stats(self, quarter: str, pulled: dt.date):
        pq = prev_quarter(quarter)
        end = quarter_bounds(quarter)[1]
        return pq, quarter_stats(self.rows, quarter), quarter_stats(self.rows, pq), min(pulled, end), pulled < end

    def describe(self, quarter: str, pulled: str) -> dict:
        pulled_d = dt.date.fromisoformat(pulled)
        pq, cur, prev, thru, partial = self._stats(quarter, pulled_d)
        text, source = commentator.write(cur, prev, quarter, pq, thru, partial, self.client, self.cfg()["agents"]["model"])
        return {"text": text, "source": source}

    def build(self, quarter: str, pulled: str, title: str, prepared_by: str = "", contact: str = "", description: str = "") -> dict:
        pending = [c["doc"] for c in snapshot(self.rows, self.cfg(), self.missing)["cards"] if c["answer"] is None]
        if pending:
            raise ValueError(f"{len(pending)} outlier question(s) still need an answer")
        title = (title or "").strip() or self.cfg()["report"]["title"]
        cfg = copy.deepcopy(self.cfg())
        cfg["report"].update(title=title, prepared_by=prepared_by.strip(), contact=contact.strip())
        pulled_d = dt.date.fromisoformat(pulled)
        pq, cur, prev, thru, partial = self._stats(quarter, pulled_d)
        if not cur["n"]:
            raise ValueError(f"no qualifying sales in {qlabel(quarter)}")
        self.out.mkdir(parents=True, exist_ok=True)
        stem = SAFE_NAME.sub("", f"{title} {quarter}").strip()
        pdf, xlsx = self.out / f"{stem}.pdf", self.out / f"{stem} audit.xlsx"
        here = [(p, r) for p, r in self.missing if r["q"] == quarter]
        build_pdf(pdf, self.rows, quarter, pq, cur, prev, description.strip(), pulled_d, cfg, here)
        build_xlsx(xlsx, self.rows, pulled_d)
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        self.settings.write_text(json.dumps({"title": title, "prepared_by": prepared_by, "contact": contact}, indent=2))
        tiles = {"sales": cur["n"], "volume": mm(cur["volume"]), "units": cur["units"],
                 "median_ppu": f"${cur['median_ppu']:,.0f}" if cur["median_ppu"] else "n/a",
                 "prev_label": qlabel(pq), "prev_sales": prev["n"], "prev_units": prev["units"], "prev_volume": mm(prev["volume"]),
                 "prev_median_ppu": f"${prev['median_ppu']:,.0f}" if prev["median_ppu"] else "n/a"}
        return {"pdf": "/files/" + quote(pdf.name), "xlsx": "/files/" + quote(xlsx.name), "label": qlabel(quarter), "partial": partial,
                "tiles": tiles, "included": sum(r["status"] == INCLUDED for r in self.rows),
                "kpi": {"n": cur["n"], "volume": cur["volume"], "units": cur["units"], "median_ppu": cur["median_ppu"]},
                "dashboard": self.dashboard(quarter, pq, thru)}

    def dashboard(self, quarter: str, pq: str, thru: dt.date) -> dict:
        """Per-sale rows for this quarter and the one before, so the page can filter and chart them itself."""
        start, end = quarter_bounds(pq)[0], quarter_bounds(quarter)[1]
        months, d = [], start
        while d <= end:
            months.append(f"{d.year}-{d.month:02d}")
            d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        sales = []
        for r in self.rows:
            if r["status"] != INCLUDED or r["q"] not in (quarter, pq):
                continue
            band = next((f"{lo}-{hi}" for _, lo, hi in BANDS if lo <= r["units_final"] <= hi), "other")
            sales.append({"doc": r["doc"], "q": r["q"], "date": r["rec"].isoformat(), "month": r["rec"].strftime("%Y-%m"),
                          "address": address(r), "town": town(r), "units": r["units_final"], "price": r["price"],
                          "ppu": r["ppu"], "band": band, "markers": markers(r),
                          "buyer": who(r, "Grantee"), "seller": who(r, "Grantor")})
        return {"quarter": quarter, "label": qlabel(quarter), "prev": pq, "prev_label": qlabel(pq), "months": months,
                "through": thru.isoformat(), "bands": [{"key": f"{lo}-{hi}", "label": n} for n, lo, hi in BANDS], "sales": sales}


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # keep the terminal quiet
            pass

        def _send(self, code, body: bytes, ctype: str, extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj, default=str).encode(), "application/json")

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/":
                return self._send(200, STATIC.read_bytes(), "text/html; charset=utf-8")
            if path == "/api/status":
                return self._json(app.status())
            if path == "/api/state":
                with app.lock:
                    return self._json(app.state())
            if path.startswith("/files/"):
                name = Path(unquote(path[len("/files/"):])).name
                f = app.out / name
                if not f.is_file():
                    return self._json({"error": "not found"}, 404)
                ctype = "application/pdf" if f.suffix == ".pdf" else \
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                disp = "inline" if f.suffix == ".pdf" else "attachment"
                return self._send(200, f.read_bytes(), ctype, {"Content-Disposition": f'{disp}; filename="{name}"'})
            self._json({"error": "not found"}, 404)

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except json.JSONDecodeError:
                return self._json({"error": "bad JSON"}, 400)
            routes = {
                "/api/upload": lambda: app.upload(body.get("files", [])),
                "/api/use-raw": app.use_raw,
                "/api/decide": lambda: app.decide(body["doc"], body.get("keep"), body.get("units"), body.get("note", "")),
                "/api/investigate": lambda: app.investigate(body["doc"]),
                "/api/describe": lambda: app.describe(body["quarter"], body["pulled"]),
                "/api/build": lambda: app.build(body["quarter"], body["pulled"], body.get("title", ""), body.get("prepared_by", ""),
                                                body.get("contact", ""), body.get("description", "")),
            }
            fn = routes.get(self.path)
            if fn is None:
                return self._json({"error": "not found"}, 404)
            try:
                with app.lock:
                    return self._json(fn())
            except (ValueError, KeyError) as e:
                return self._json({"error": str(e).strip("'\"")}, HTTPStatus.BAD_REQUEST)
            except Exception as e:  # surface anything else to the page instead of a dead request
                return self._json({"error": f"{type(e).__name__}: {e}"}, 500)

    return Handler


def serve(app: App, host="127.0.0.1", port=8765, open_browser=True) -> None:
    httpd = ThreadingHTTPServer((host, port), make_handler(app))
    url = f"http://{host}:{httpd.server_address[1]}"
    print(f"RETR Market Report running at {url}  (Ctrl+C to stop)")
    print("AI agents: " + ("on" if app.client else "off (set ANTHROPIC_API_KEY to turn on research and AI descriptions)"))
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
