"""Client-facing PDF report."""
from __future__ import annotations

import datetime as dt

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (BaseDocTemplate, Flowable, Frame, KeepTogether, PageTemplate, Paragraph, Spacer,
                                Table, TableStyle)

from ..entities import address, town, who
from ..ingest import qlabel, quarter_bounds
from ..metrics import bands, cut, mm
from ..rules import markers

INK, MUTE, RULE, ACC, SOFT = map(HexColor, ("#1C2733", "#5B6875", "#D5DBE1", "#1F5673", "#EEF3F6"))


def _p(t, size=9.5, lead=None, col=INK, font="Helvetica", al=0):
    return Paragraph(t, ParagraphStyle("x", fontName=font, fontSize=size, leading=lead or size * 1.35, textColor=col, alignment=al))


def _esc(t: str) -> str:
    return t.replace("&", "&amp;").replace("<", "&lt;")


def _day(d: dt.date, year=True) -> str:
    return f"{d:%B} {d.day}" + (f", {d.year}" if year else "")


def build_pdf(path, rows, q, pq, cur, prev, commentary, pulled, cfg, missing=()):
    rep = cfg["report"]
    start, end = quarter_bounds(q)
    partial, thru = pulled < end, min(pulled, end)
    W = letter[0] - 108
    H = lambda t: _p(t, 13, 17, INK, "Helvetica-Bold")

    def deco(c, d):
        c.saveState()
        c.setFillColor(ACC); c.rect(0, letter[1] - 10, letter[0], 10, stroke=0, fill=1)
        c.setFont("Helvetica", 8); c.setFillColor(MUTE)
        c.drawString(54, 30, f"{rep['title']}, {qlabel(q)}" + (" (preliminary)" if partial else ""))
        c.drawRightString(letter[0] - 54, 30, f"Page {d.page}")
        c.restoreState()

    doc = BaseDocTemplate(str(path), pagesize=letter, leftMargin=54, rightMargin=54, topMargin=44, bottomMargin=50,
                          title=f"{rep['title']}, {qlabel(q)}", author=rep.get("prepared_by", ""))
    doc.addPageTemplates(PageTemplate(frames=[Frame(54, 50, W, letter[1] - 96, 0, 0, 0, 0)], onPage=deco))
    st = [_p(rep["title"], 22, 27, INK, "Helvetica-Bold"),
          _p(f"{qlabel(q)}: apartment sales of {rep['min_units']} to {rep['max_units']} units, recorded "
             f"{_day(start, False)} to {_day(thru)}", 11, 16, MUTE)]
    if rep.get("prepared_by"):
        st.append(_p("Prepared by " + _esc(rep["prepared_by"]) + (f" | {_esc(rep['contact'])}" if rep.get("contact") else ""), 9.5, 14, MUTE))
    if partial:
        st += [Spacer(1, 6), _p(f"<b>Preliminary.</b> The quarter closes {_day(end)}. Sales recorded after {_day(pulled)} are not included.", 9.5, 13, ACC)]
    st.append(Spacer(1, 12))

    if commentary:
        box = Table([[_p("Market commentary", 8.5, 11, ACC, "Helvetica-Bold")], [_p(_esc(commentary), 10.5, 15)]], colWidths=[W])
        box.setStyle(TableStyle([("LINEBEFORE", (0, 0), (0, -1), 3, ACC), ("LEFTPADDING", (0, 0), (-1, -1), 12),
                                 ("TOPPADDING", (0, 0), (-1, 0), 2), ("BOTTOMPADDING", (0, -1), (-1, -1), 4)]))
        st += [box, Spacer(1, 14)]

    cmp_ok = prev["n"] > 0
    cells = [("Sales", str(cur["n"]), str(prev["n"])), ("Total volume", mm(cur["volume"]), mm(prev["volume"])),
             ("Units sold", f"{cur['units']:,}", f"{prev['units']:,}"),
             ("Median price per unit", f"${cur['median_ppu']:,.0f}" if cur["median_ppu"] else "n/a",
              f"${prev['median_ppu']:,.0f}" if prev["median_ppu"] else "n/a")]
    t = Table([[_p(a, 8.5, 11, MUTE) for a, _, _ in cells], [_p(b, 20, 24, INK, "Helvetica-Bold") for _, b, _ in cells],
               [_p(f"{qlabel(pq)}: {c}" if cmp_ok else "", 8.5, 11, MUTE) for _, _, c in cells]], colWidths=[W / 4] * 4)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), SOFT), ("LEFTPADDING", (0, 0), (-1, -1), 11),
                           ("TOPPADDING", (0, 0), (-1, 0), 10), ("BOTTOMPADDING", (0, 2), (-1, 2), 10),
                           ("TOPPADDING", (0, 1), (-1, 2), 1), ("BOTTOMPADDING", (0, 0), (-1, 1), 2)]))
    st += [t, Spacer(1, 16)]
    if not cur["n"]:
        st.append(_p("No qualifying sales were recorded in this period."))
        doc.build(st)
        return

    def grid(head, body, widths, right, size=9):
        data = [[_p(h, 8, 10, MUTE, "Helvetica-Bold", 2 if i in right else 0) for i, h in enumerate(head)]]
        data += [[_p(_esc(str(v)), size, size * 1.25, INK, "Helvetica", 2 if i in right else 0) for i, v in enumerate(b)] for b in body]
        g = Table(data, colWidths=widths, repeatRows=1)
        g.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), 1, ACC), ("LINEBELOW", (0, 1), (-1, -1), .5, RULE),
                               ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 4),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 4),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        return g

    row = lambda c: [c["n"], c["units"], mm(c["volume"]), f"${c['median_ppu']:,.0f}" if c["median_ppu"] else "n/a"]
    cols, cw = ["Sales", "Units", "Volume", "Median per unit"], [W - 300, 55, 55, 85, 105]
    st += [KeepTogether([H("By building size"), Spacer(1, 4), grid(["Size"] + cols, [[n] + row(c) for n, c in bands(cur)], cw, {1, 2, 3, 4})]),
           Spacer(1, 14),
           KeepTogether([H("By municipality"), Spacer(1, 4),
                         grid(["Municipality"] + cols, [[k] + row(cut(v)) for k, v in cur["by_town"].items()], cw, {1, 2, 3, 4})]),
           Spacer(1, 16)]

    class Bars(Flowable):
        def __init__(self, rs):
            super().__init__(); self.rs = rs; self.width, self.height = W, 17 * len(rs) + 4

        def draw(self):
            c, x0, full = self.canv, 168, W - 168 - 62
            top = max(r["ppu"] for r in self.rs)
            for i, r in enumerate(self.rs):
                y = self.height - 17 * (i + 1) + 2
                c.setFont("Helvetica", 8.5); c.setFillColor(INK); c.drawRightString(x0 - 7, y + 3, address(r))
                w = full * r["ppu"] / top
                c.setFillColor(ACC); c.rect(x0, y, w, 11, stroke=0, fill=1)
                c.setFillColor(INK); c.drawString(x0 + w + 5, y + 3, f"${r['ppu']:,.0f}")

    ranked = sorted([r for r in cur["sales"] if r["ppu"]], key=lambda r: -r["ppu"])
    if len(ranked) > 1:
        st += [KeepTogether([H("Price per unit by property"), Spacer(1, 5), Bars(ranked[:25])]), Spacer(1, 16)]

    body, used = [], set()
    for r in sorted(cur["sales"], key=lambda r: -r["price"]):
        m = markers(r)
        used |= set(m)
        body.append([f"{r['rec']:%b} {r['rec'].day}", address(r) + (f" {m}" if m else ""), town(r), r["units_final"],
                     f"${r['price']:,.0f}", f"${r['ppu']:,.0f}" if r["ppu"] else "n/a", who(r, "Grantee"), who(r, "Grantor")])
    rest = (W - 42 - 98 - 58 - 32 - 66 - 52) / 2
    st += [H("Recorded sales"), Spacer(1, 4),
           grid(["Date", "Property", "Municipality", "Units", "Price", "Per unit", "Buyer", "Seller"], body,
                [42, 98, 58, 32, 66, 52, rest, rest], {3, 4, 5}, 7.5)]
    notes = {"†": "† Buyer and seller may be related (shared names or contacts in public filings). The price is in line with "
                  "the market, so the sale is counted.",
             "‡": "‡ Unit count corrected from public listings; the state filing undercounts the units included in the sale.",
             "*": "* Unit count could not be confirmed for the full sale price, so no per-unit price is shown and the sale is "
                  "left out of the per-unit figures. Unit totals use the filed count."}
    for k in "†‡*":
        if k in used:
            st += [Spacer(1, 3), _p(notes[k], 8, 11, MUTE)]
    for p, r in missing:
        st += [Spacer(1, 3), _p(f"Not shown: a sale at {_esc(address(r))}, {town(r)} was corrected on {r['rec']:%B} {r['rec'].day}, "
                                f"but the original filing (document {p}) is not in the state export yet.", 8, 11, MUTE)]
    st += [Spacer(1, 14), KeepTogether([H("About this report"), Spacer(1, 3), _p(
        f"Source: Wisconsin Department of Revenue, Real Estate Transfer Return data, {rep['county']} County, accessed {_day(pulled)}. "
        "Sales are counted by the date recorded with the county. Condominium sales, transfers between related parties, corrections "
        "and transfers with no sale price are excluded. Median price per unit is the midpoint of individual sales, so one large deal "
        "does not skew it. The data is informational, is not guaranteed by the State of Wisconsin to be accurate or current, and is "
        "not a substitute for property-specific analysis or an appraisal.", 8.5, 12, MUTE)])]
    doc.build(st)
