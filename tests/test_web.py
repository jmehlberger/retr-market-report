"""Drives the web app's HTTP API the way the page does, against synthetic data."""
import base64
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest
from openpyxl import Workbook

from retr_report.ingest import load, read_records
from retr_report.web.server import App, make_handler

from conftest import FIX, ROOT


@pytest.fixture
def server(tmp_path):
    app = App(config=ROOT / "config" / "dane_multifamily.toml", findings=FIX / "findings", overrides=tmp_path / "none.toml",
              decisions=tmp_path / "decisions.json", raw=tmp_path / "raw", out=tmp_path / "out",
              settings=tmp_path / "settings.json", client=None)
    app.client = None
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def call(path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, (json.loads(r.read()) if "json" in r.headers["Content-Type"] else r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    yield call, app
    httpd.shutdown()


def upload_body(path):
    return {"files": [{"name": path.name, "data": "data:text/csv;base64," + base64.b64encode(path.read_bytes()).decode()}]}


def test_full_flow(server):
    call, app = server
    code, page = call("/")
    assert code == 200 and b"RETR Market Report" in page
    assert call("/api/status")[1]["agents"] is False

    code, st = call("/api/upload", upload_body(FIX / "sample_retr.csv"))
    assert code == 200 and st["records"] == 31
    docs = {c["doc"] for c in st["cards"]}
    assert docs == {"7000220", "7000221", "7000222"} and st["answered"] == 0
    assert [m["doc"] for m in st["missing"]] == ["7000150"]
    cheap = next(c for c in st["cards"] if c["doc"] == "7000222")
    assert cheap["ask_units"] and "full sale" in cheap["question"]
    marked = next(c for c in st["cards"] if c["doc"] == "7000221")
    assert marked["suggestion"] == {"keep": True, "units": 48, "why": "Research found 48 units (90% confident)."}

    code, err = call("/api/build", {"quarter": "2026Q4", "pulled": "2026-12-31", "title": "XYZ Report"})
    assert code == 400 and "still need an answer" in err["error"]

    call("/api/decide", {"doc": "7000220", "keep": True, "note": "Confirmed arm's length"})
    call("/api/decide", {"doc": "7000221", "keep": True, "units": 48})
    code, st = call("/api/decide", {"doc": "7000222", "keep": False})
    assert st["answered"] == 3

    condo = next(r for r in st["removed"] if r["why"] == "Condominium")
    code, st = call("/api/decide", {"doc": condo["doc"], "keep": True})
    assert any(r["doc"] == condo["doc"] and r["restored"] for r in st["removed"])

    code, d = call("/api/describe", {"quarter": "2026Q4", "pulled": "2026-12-31"})
    assert code == 200 and d["source"] == "template" and "2026" in d["text"]

    code, out = call("/api/build", {"quarter": "2026Q4", "pulled": "2026-12-31", "title": "XYZ Report", "prepared_by": "XYZ Real Estate",
                                    "description": d["text"]})
    assert code == 200, out
    dash = [x for x in out["dashboard"]["sales"] if x["q"] == "2026Q4"]
    assert len(dash) == out["kpi"]["n"] and sum(x["price"] for x in dash) == out["kpi"]["volume"]
    import statistics
    assert statistics.median(x["ppu"] for x in dash if x["ppu"]) == out["kpi"]["median_ppu"]
    assert out["dashboard"]["months"] == ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"]
    code, pdf = call(out["pdf"])
    assert code == 200 and pdf[:4] == b"%PDF"
    saved = json.loads(app.decisions.read_text())
    assert saved["7000222"]["keep"] is False and saved["7000221"]["units"] == 48
    assert call("/api/status")[1]["defaults"]["title"] == "XYZ Report"


def test_rejects_other_file_types(server):
    call, _ = server
    code, err = call("/api/upload", {"files": [{"name": "notes.txt", "data": "aGk="}]})
    assert code == 400 and ".csv or .xlsx" in err["error"]


def test_files_route_cannot_escape_out_folder(server):
    call, _ = server
    assert call("/files/..%2F..%2Fpyproject.toml")[0] == 404


def test_xlsx_export_reads_like_csv(tmp_path):
    rows = read_records(FIX / "sample_retr.csv")
    wb = Workbook(); ws = wb.active
    ws.append(["Real Estate Transfer Return report"])          # junk title row, as Excel exports often have
    ws.append(list(rows[0]))
    import datetime as dt
    for r in rows:
        vals = []
        for k, v in r.items():
            if k == "Recorded Date":
                vals.append(dt.datetime.strptime(v, "%m-%d-%Y"))
            elif k in ("Document Number", "Number of Units"):
                vals.append(float(v) if v else None)
            else:
                vals.append(v)
        ws.append(vals)
    wb.save(tmp_path / "export.xlsx")
    a, b = load([FIX / "sample_retr.csv"]), load([tmp_path / "export.xlsx"])
    assert [(r["doc"], r["rec"], r["price"], r["units"]) for r in a] == [(r["doc"], r["rec"], r["price"], r["units"]) for r in b]
