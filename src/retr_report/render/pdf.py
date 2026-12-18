"""Client-facing PDF report.

Editorial print style: a cover page with one large tracked word over an inset panel and an accent bar,
then quiet pages of black, white and gray with a single accent colour. Section titles hang off an accent
bar, labels are small tracked capitals, figures are large and light. One type family throughout (Jost,
SIL Open Font License, bundled in render/fonts with tabular digits so number columns line up); if the
fonts are missing the report falls back to Helvetica.

Colours, the cover word, an optional cover photo, logo and disclaimer come from cfg["theme"].
"""
from __future__ import annotations

import datetime as dt
import math
import statistics
from pathlib import Path

from reportlab.lib.colors import Color, HexColor
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Flowable, Frame, KeepTogether, NextPageTemplate, PageBreak,
                                PageTemplate, Paragraph, Spacer, Table, TableStyle)

from ..entities import address, town, who
from ..ingest import qlabel, quarter_bounds
from ..metrics import bands, cut, mm, pct_change
from ..rules import INCLUDED, markers

FONTS = Path(__file__).with_name("fonts")
F = {"light": "Helvetica", "body": "Helvetica", "medium": "Helvetica", "semi": "Helvetica-Bold"}
INK, BODY, MUTE, FAINT, LINE, PREV, PANEL = map(HexColor, ("#111111", "#333333", "#6E6E6E", "#9C9C9C", "#E2E2E2", "#D4D4D4", "#101418"))
DOWN = HexColor("#B0433A")
PAGE_W, PAGE_H = letter
M = 54                      # page margin
W = PAGE_W - 2 * M          # text width


def _register() -> None:
    files = {"Jost-Light": "Jost-Light.ttf", "Jost": "Jost-Regular.ttf", "Jost-Medium": "Jost-Medium.ttf", "Jost-SemiBold": "Jost-SemiBold.ttf"}
    try:
        for name, fn in files.items():
            if name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(name, str(FONTS / fn)))
        F.update(light="Jost-Light", body="Jost", medium="Jost-Medium", semi="Jost-SemiBold")
    except Exception:  # fonts missing or unreadable: fall back to the PDF core fonts
        pass


def _mix(c: Color, other: Color, t: float) -> Color:
    return Color(c.red + (other.red - c.red) * t, c.green + (other.green - c.green) * t, c.blue + (other.blue - c.blue) * t)


def _hex(c: Color) -> str:
    return "#%02X%02X%02X" % tuple(round(v * 255) for v in (c.red, c.green, c.blue))


def _p(text, size=9, lead=None, color=BODY, font=None, align=0, space_after=0):
    return Paragraph(text, ParagraphStyle("p", fontName=font or F["body"], fontSize=size, leading=lead or size * 1.45,
                                          textColor=color, alignment=align, spaceAfter=space_after))


def _esc(t) -> str:
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _marks(m: str) -> str:
    """Footnote symbols in Helvetica: the bundled font subset has no daggers."""
    return "".join(f'<font name="Helvetica" size="7" color="#9C9C9C">{c}</font>' for c in m)


def _day(d: dt.date, year=True) -> str:
    return f"{d:%B} {d.day}" + (f", {d.year}" if year else "")


def _usd(x) -> str:
    return "n/a" if x is None else f"${x:,.0f}"


def tracked(c, x, y, text, font, size, space, color, align="left"):
    """Letter-spaced text. Returns its width."""
    w = c.stringWidth(text, font, size) + space * max(len(text) - 1, 0)
    if align == "center":
        x -= w / 2
    elif align == "right":
        x -= w
    c.setFont(font, size); c.setFillColor(color)
    t = c.beginText(x, y); t.setCharSpace(space); t.textOut(text); t.setCharSpace(0); c.drawText(t)
    return w


class Eyebrow(Flowable):
    """Small tracked capitals, e.g. a table header or a stat label."""

    def __init__(self, text, color=INK, font=None, size=6.6, space=1.5, align="left", width=0, pad=0):
        super().__init__()
        self.text, self.color, self.font, self.size, self.space, self.align, self.w, self.pad = \
            text.upper(), color, font, size, space, align, width, pad
        self.height = size + 2 + pad

    def wrap(self, aw, ah):
        self.w = self.w or aw
        return self.w, self.height

    def draw(self):
        x = {"left": 0, "center": self.w / 2, "right": self.w}[self.align]
        tracked(self.canv, x, self.pad, self.text, self.font or F["semi"], self.size, self.space, self.color, self.align)


class SectionHead(Flowable):
    """Accent bar, a light tracked title and a bold tracked caption underneath."""

    def __init__(self, title, caption, accent, width=W):
        super().__init__(); self.title, self.caption, self.accent, self.width = title, caption.upper(), accent, width
        self.height = 40

    def draw(self):
        c = self.canv
        c.setFillColor(self.accent); c.rect(0, 0, 3.2, self.height, stroke=0, fill=1)
        tracked(c, 14, 17, self.title, F["light"], 18, 1.1, INK)
        tracked(c, 14.5, 3, self.caption, F["semi"], 6.6, 1.6, INK)


class MonthBars(Flowable):
    """Monthly volume: previous quarter in gray, this quarter in the accent, figures above each bar."""

    def __init__(self, months, values, split, labels, accent, width=W, height=150):
        super().__init__()
        self.months, self.values, self.split, self.labels, self.accent = months, values, split, labels, accent
        self.width, self.height = width, height

    def draw(self):
        c, Wd, H = self.canv, self.width, self.height
        top = max(self.values) or 1
        base, plot_h = 34, H - 52
        n = len(self.values); slot = Wd / n; bw = min(40, slot * 0.42)
        c.setStrokeColor(LINE); c.setLineWidth(0.5)
        c.line(0, base, Wd, base)
        for i, (m, v) in enumerate(zip(self.months, self.values)):
            cx = slot * (i + 0.5); h = plot_h * v / top; cur = i >= self.split
            if h > 0:
                c.setFillColor(self.accent if cur else PREV); c.rect(cx - bw / 2, base, bw, h, stroke=0, fill=1)
            c.setFont(F["body"], 8); c.setFillColor(INK if cur else MUTE)
            c.drawCentredString(cx, base + h + 5, mm(v) if v else "$0")
            tracked(c, cx, base - 13, m.upper(), F["medium"], 6.6, 1.4, MUTE, "center")
        c.setStrokeColor(LINE); c.line(slot * self.split, 4, slot * self.split, base - 20)
        for lo, hi, lab in ((0, self.split, self.labels[0]), (self.split, n, self.labels[1])):
            tracked(c, slot * (lo + hi) / 2, 2, lab.upper(), F["semi"], 6.4, 1.5, INK if lo else FAINT, "center")


class PpuBars(Flowable):
    """Price per unit by property, thin flat bars; median marked with a dashed rule."""

    def __init__(self, rows, accent, width=W):
        super().__init__(); self.rows, self.accent, self.width = rows, accent, width
        self.height = 18 * len(rows) + 18

    def draw(self):
        c = self.canv
        lab_w, val_w = 200, 62
        x0, full = lab_w + 12, self.width - lab_w - 12 - val_w
        top = max(r["ppu"] for r in self.rows)
        med = statistics.median(r["ppu"] for r in self.rows)
        mx = x0 + full * med / top
        c.setStrokeColor(FAINT); c.setLineWidth(0.6); c.setDash(1.5, 2.5)
        c.line(mx, 13, mx, self.height - 6); c.setDash()
        tracked(c, mx + 5, 2, f"MEDIAN {_usd(med)}", F["semi"], 6.3, 1.2, MUTE)
        light = _mix(self.accent, HexColor("#FFFFFF"), 0.58)
        for i, r in enumerate(self.rows):
            y = self.height - 18 - 18 * i
            name = address(r)
            while c.stringWidth(name, F["body"], 8.6) > lab_w - 78 and len(name) > 8:
                name = name[:-2].rstrip() + "…"
            c.setFont(F["body"], 8.6); c.setFillColor(INK); c.drawString(0, y, name)
            c.setFont(F["body"], 8); c.setFillColor(FAINT); c.drawRightString(lab_w, y, town(r))
            w = full * r["ppu"] / top
            c.setFillColor(self.accent if r["ppu"] >= med else light); c.rect(x0, y - 1, w, 7, stroke=0, fill=1)
            label = _usd(r["ppu"]); lw = c.stringWidth(label, F["body"], 8.2)
            c.setFillColor(HexColor("#FFFFFF")); c.rect(x0 + w + 3, y - 2.5, lw + 6, 11, stroke=0, fill=1)
            c.setFont(F["body"], 8.2); c.setFillColor(INK); c.drawString(x0 + w + 6, y, label)


def _numbered_canvas(stamp):
    class NumberedCanvas(rl_canvas.Canvas):
        def __init__(self, *a, **k):
            super().__init__(*a, **k); self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__)); self._startPage()

        def save(self):
            n = len(self._pages)
            for state in self._pages:
                self.__dict__.update(state)
                stamp(self, n)
                super().showPage()
            super().save()
    return NumberedCanvas


def build_pdf(path, rows, q, pq, cur, prev, commentary, pulled, cfg, missing=()):
    _register()
    rep, th = cfg["report"], cfg.get("theme", {})
    ACC = HexColor(th.get("accent", "#00ACD8"))
    ACC_T = th.get("accent_text", "#007FA3")
    start, end = quarter_bounds(q)
    partial, thru = pulled < end, min(pulled, end)
    brand = (rep.get("prepared_by") or "").strip()
    title = rep["title"]
    cover_word = (th.get("cover_title") or "Market Report").upper()
    both = [r for r in rows if r["status"] == INCLUDED and r["q"] in (q, pq)]

    # ------------------------------------------------------------ cover
    def cover(c, d):
        c.saveState()
        px, py, pw, ph = 40, 214, PAGE_W - 80, PAGE_H - 40 - 214
        c.setFillColor(PANEL); c.rect(px, py, pw, ph, stroke=0, fill=1)
        img = th.get("cover_image")
        if img and Path(img).exists():
            ir = ImageReader(img); iw, ih = ir.getSize(); s = max(pw / iw, ph / ih)
            p = c.beginPath(); p.rect(px, py, pw, ph); c.clipPath(p, stroke=0, fill=0)
            c.drawImage(ir, px + (pw - iw * s) / 2, py + (ph - ih * s) / 2, iw * s, ih * s)
            c.setFillColor(Color(0, 0, 0, alpha=0.38)); c.rect(px, py, pw, 150, stroke=0, fill=1)
        else:
            # Artwork from the data itself: one bar per recorded sale, in date order. Last quarter gray, this one in the accent.
            sales = sorted(both, key=lambda r: (r["rec"], r["doc"]))
            if sales:
                x0, x1, base, hmax = px + 40, px + pw - 40, py + 150, ph - 250
                slot = (x1 - x0) / len(sales); bw = max(2.0, slot * 0.58)
                top = math.sqrt(max(r["price"] for r in sales))
                c.setStrokeColor(HexColor("#2A3036")); c.setLineWidth(0.6); c.line(x0, base, x1, base)
                for i, r in enumerate(sales):
                    h = max(4, hmax * math.sqrt(r["price"]) / top)
                    c.setFillColor(ACC if r["q"] == q else HexColor("#3A4148"))
                    c.rect(x0 + slot * i + (slot - bw) / 2, base, bw, h, stroke=0, fill=1)
                tracked(c, x1, base - 16, f"EACH BAR IS ONE RECORDED SALE · {qlabel(pq)} – {qlabel(q)}".upper(), F["medium"], 5.8, 1.3,
                        HexColor("#7D868F"), "right")
        tracked(c, px + 28, py + ph - 34, f"{rep['county']} County".upper(), F["semi"], 7, 2, HexColor("#FFFFFF"))
        tracked(c, px + pw - 28, py + ph - 34, f"{qlabel(q)}".upper(), F["semi"], 7, 2, HexColor("#FFFFFF"), "right")
        size = 46
        while size > 20 and c.stringWidth(cover_word, F["body"], size) + 0.16 * size * (len(cover_word) - 1) > pw - 70:
            size -= 1
        ww = tracked(c, PAGE_W / 2, py + 52, cover_word, F["body"], size, 0.16 * size, HexColor("#FFFFFF"), "center")
        c.setFillColor(ACC); c.rect(PAGE_W / 2 - ww * 0.32, py - 3, ww * 0.64, 6, stroke=0, fill=1)
        tracked(c, PAGE_W / 2, 158, title, F["light"], 19, 1.0, INK, "center")
        sub = f"{qlabel(q)} · Apartment sales of {rep['min_units']}–{rep['max_units']} units · Recorded {_day(start, False)} – {_day(thru)}"
        c.setFont(F["body"], 9); c.setFillColor(MUTE); c.drawCentredString(PAGE_W / 2, 140, sub)
        if partial:
            tracked(c, PAGE_W / 2, 122, "PRELIMINARY", F["semi"], 6.6, 1.8, HexColor(ACC_T), "center")
        logo = th.get("logo")
        if logo and Path(logo).exists():
            ir = ImageReader(logo); iw, ih = ir.getSize(); h = 34; w = iw * h / ih
            c.drawImage(ir, PAGE_W / 2 - w / 2, 54, w, h, mask="auto")
        elif brand:
            tracked(c, PAGE_W / 2, 72, brand.upper(), F["semi"], 7.5, 2.2, INK, "center")
            if rep.get("contact"):
                c.setFont(F["body"], 7.8); c.setFillColor(FAINT); c.drawCentredString(PAGE_W / 2, 58, rep["contact"])
        c.restoreState()

    # ------------------------------------------------------------ body pages
    def masthead(c, d):
        c.saveState()
        tracked(c, M, PAGE_H - 38, (brand or title).upper(), F["semi"], 6.6, 1.8, INK)
        tracked(c, PAGE_W - M, PAGE_H - 38, f"{qlabel(q)} {th.get('cover_title') or 'Market Report'}".upper() + (" · PRELIMINARY" if partial else ""),
                F["medium"], 6.6, 1.6, FAINT, "right")
        c.setStrokeColor(LINE); c.setLineWidth(0.5)
        c.line(M, PAGE_H - 46, PAGE_W - M, PAGE_H - 46); c.line(M, 46, PAGE_W - M, 46)
        c.setFont(F["body"], 7.5); c.setFillColor(FAINT)
        c.drawString(M, 33, rep.get("contact") or "Source: Wisconsin Department of Revenue transfer returns")
        c.restoreState()

    def page_numbers(c, n):
        if c.getPageNumber() > 1:
            c.saveState(); c.setFont(F["body"], 7.5); c.setFillColor(FAINT)
            c.drawRightString(PAGE_W - M, 33, f"{c.getPageNumber()} / {n}"); c.restoreState()

    doc = BaseDocTemplate(str(path), pagesize=letter, leftMargin=M, rightMargin=M, topMargin=70, bottomMargin=60,
                          title=f"{title}, {qlabel(q)}", author=brand, subject=f"Apartment sales, {qlabel(q)}")
    doc.addPageTemplates([PageTemplate(id="cover", frames=[Frame(M, 60, W, PAGE_H - 130, id="c")], onPage=cover),
                          PageTemplate(id="body", frames=[Frame(M, 60, W, PAGE_H - 130, 0, 0, 0, 0, id="b")], onPage=masthead)])
    st = [NextPageTemplate("body"), Spacer(1, 1), PageBreak()]

    # ---- the quarter at a glance
    st += [SectionHead("The Quarter", f"{qlabel(q)} at a glance", ACC), Spacer(1, 16)]
    if commentary:
        t = Table([[_p(_esc(commentary), 12.5, 19.5, INK, F["light"])]], colWidths=[W - 14])
        t.setStyle(TableStyle([("LINEBEFORE", (0, 0), (0, 0), 0.6, LINE), ("LEFTPADDING", (0, 0), (-1, -1), 13),
                               ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        wrap = Table([[t]], colWidths=[W]); wrap.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 14), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                                                      ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
        st += [wrap, Spacer(1, 10)]
    if partial:
        st += [_p(f'<font name="{F["semi"]}" color="{ACC_T}">Preliminary.</font> The quarter closes {_day(end)}; sales recorded after '
                  f"{_day(pulled)} are not yet included.", 8.2, 12, MUTE), Spacer(1, 4)]
    st.append(Spacer(1, 14))

    cmp_ok = prev["n"] > 0

    def stat(metric, value, a, b, prev_txt):
        ch = pct_change(a, b) if cmp_ok else None
        if ch is None:
            line = _p("", 8)
        else:
            col = ACC_T if ch >= 0 else _hex(DOWN)
            sign = "+" if ch >= 0 else "−"
            line = _p(f'<font name="{F["medium"]}" color="{col}">{sign}{abs(ch):.1%}</font>&nbsp; '
                      f'<font color="#9C9C9C">vs. {qlabel(pq)} · {prev_txt}</font>', 8.2, 11, MUTE)
        return [Eyebrow(qlabel(q), FAINT, F["body"], 6.6, 1.5, pad=2), Eyebrow(metric, INK, size=6.6, pad=1), Spacer(1, 6),
                _p(value, 28, 31, INK, F["light"]), Spacer(1, 2), line]
    cells = [stat("Recorded sales", str(cur["n"]), cur["n"], prev["n"], str(prev["n"])),
             stat("Total sales volume", mm(cur["volume"]), cur["volume"], prev["volume"], mm(prev["volume"])),
             stat("Units sold", f"{cur['units']:,}", cur["units"], prev["units"], f"{prev['units']:,}"),
             stat("Median price per unit", _usd(cur["median_ppu"]), cur["median_ppu"], prev["median_ppu"], _usd(prev["median_ppu"]))]
    grid = Table([[cells[0], cells[1]], [cells[2], cells[3]]], colWidths=[W / 2, W / 2])
    grid.setStyle(TableStyle([("LINEABOVE", (0, 0), (-1, 0), 0.6, LINE), ("LINEABOVE", (0, 1), (-1, 1), 0.6, LINE),
                              ("LINEBELOW", (0, 1), (-1, 1), 0.6, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                              ("LEFTPADDING", (0, 0), (-1, -1), 0), ("LEFTPADDING", (1, 0), (1, -1), 20), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                              ("TOPPADDING", (0, 0), (-1, -1), 14), ("BOTTOMPADDING", (0, 0), (-1, -1), 16)]))
    st += [grid, Spacer(1, 30)]
    if not cur["n"]:
        st.append(_p("No qualifying sales were recorded in this period."))
        doc.build(st, canvasmaker=_numbered_canvas(page_numbers))
        return

    # ---- monthly volume
    months, d = [], quarter_bounds(pq)[0]
    while d <= end:
        months.append(d); d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    vals = [sum(r["price"] for r in both if (r["rec"].year, r["rec"].month) == (m.year, m.month)) for m in months]
    chart = MonthBars([f"{m:%b}" for m in months], vals, 3, (qlabel(pq), qlabel(q)), ACC)
    cap = [Spacer(1, 4), _p(f"{thru:%B} covers sales recorded through {_day(thru, False)}.", 7.5, 10, FAINT)] if partial else []
    st += [KeepTogether([SectionHead("Monthly Volume", "Sales volume by month recorded", ACC), Spacer(1, 16), chart] + cap)]

    # ---- where it traded
    half = (W - 28) / 2

    def mini(head, body):
        data = [[Eyebrow(h, FAINT, size=6, space=1.3, align="right" if i else "left") for i, h in enumerate(head)]]
        data += [[_p(_esc(v), 8.8, 11, INK, F["body"], 2 if i else 0) for i, v in enumerate(b)] for b in body]
        t = Table(data, colWidths=[half - 150, 34, 54, 62])
        t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), 0.6, INK), ("LINEBELOW", (0, 1), (-1, -1), 0.5, LINE),
                               ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                               ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
        return t
    row = lambda name, c: [name, c["n"], mm(c["volume"]), _usd(c["median_ppu"])]
    size_t = mini(["Building size", "Sales", "Volume", "Per unit"], [row(n.replace(" to ", "–"), c) for n, c in bands(cur)])
    town_t = mini(["Municipality", "Sales", "Volume", "Per unit"], [row(k, cut(v)) for k, v in cur["by_town"].items()])
    pair = Table([[size_t, town_t]], colWidths=[half + 28, half])
    pair.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (0, 0), 28),
                              ("RIGHTPADDING", (1, 0), (1, 0), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    st += [PageBreak(), SectionHead("Where It Traded", "By building size and municipality", ACC), Spacer(1, 16), pair, Spacer(1, 34)]

    # ---- price per unit
    ranked = sorted([r for r in cur["sales"] if r["ppu"]], key=lambda r: -r["ppu"])[:22]
    if len(ranked) > 1:
        st += [CondPageBreak(18 * len(ranked) + 90),
               KeepTogether([SectionHead("Price Per Unit", "Sales with a confirmed unit count", ACC), Spacer(1, 16), PpuBars(ranked, ACC),
                             Spacer(1, 6), _p("Accent bars are at or above the median; lighter bars are below it.", 7.5, 10, FAINT)]),
               Spacer(1, 34)]

    # ---- every sale
    body, used = [], set()
    for r in sorted(cur["sales"], key=lambda r: -r["price"]):
        m = markers(r); used |= set(m)
        body.append([
            _p(f"{r['rec']:%b} {r['rec'].day}", 8.4, 11, MUTE),
            _p(f'{_esc(address(r))}{" " + _marks(m) if m else ""}<br/><font color="#9C9C9C" size="7.6">{_esc(town(r))}</font>', 8.8, 11.5, INK),
            _p(str(r["units_final"]), 8.8, 11.5, INK, align=2),
            _p(_usd(r["price"]), 8.8, 11.5, INK, align=2),
            _p(_usd(r["ppu"]) if r["ppu"] else '<font color="#9C9C9C">n/a</font>', 8.8, 11.5, INK, align=2),
            _p(f'{_esc(who(r, "Grantee"))}<br/><font color="#9C9C9C" size="7.6">from {_esc(who(r, "Grantor"))}</font>', 8.4, 11, INK)])
    tw = [40, 150, 34, 70, 62]
    head = [Eyebrow(h, FAINT, size=6, space=1.3, align="right" if i in (2, 3, 4) else "left") for i, h in
            enumerate(["Date", "Property", "Units", "Price", "Per unit", "Buyer"])]
    sales_t = Table([head] + body, colWidths=tw + [W - sum(tw)], repeatRows=1)
    sales_t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), 0.6, INK), ("LINEBELOW", (0, 1), (-1, -1), 0.5, LINE),
                                 ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                                 ("RIGHTPADDING", (-1, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    st += [CondPageBreak(200), SectionHead("Recorded Sales", f"{cur['n']} sales · {qlabel(q)} · largest first", ACC), Spacer(1, 14), sales_t]

    notes = {"†": "Buyer and seller may be related (shared names or contacts in public filings); not confirmed either way.",
             "‡": "Unit count corrected on review; the state filing undercounts the units included in the sale.",
             "*": "Unit count could not be confirmed for the full sale price, so no per-unit price is shown and the sale is left out "
                  "of per-unit figures. Unit totals use the filed count."}
    foot = [_p(f"{_marks(k)}&nbsp; {v}", 7.6, 10.5, MUTE, space_after=2) for k, v in notes.items() if k in used]
    foot += [_p(f"Not shown: a sale at {_esc(address(r))}, {_esc(town(r))} was corrected on {_day(r['rec'], False)}, but the original "
                f"filing (document {p}) is not yet in the state data.", 7.6, 10.5, MUTE, space_after=2) for p, r in missing]
    if foot:
        st += [Spacer(1, 10)] + foot

    about = [Spacer(1, 26), Eyebrow("About this report", INK, size=6.6, pad=2), Spacer(1, 8), _p(
        f"Source: Wisconsin Department of Revenue, Real Estate Transfer Return data for {_esc(rep['county'])} County, accessed {_day(pulled)}. "
        "Sales are counted by the date recorded with the county. Condominium sales, transfers between related parties, corrections and "
        "transfers without a sale price are excluded, and each questionable filing was reviewed before inclusion. Median price per unit is the "
        "midpoint of individual sales, so a single large transaction does not skew it. The data is informational, is not guaranteed by the "
        "State of Wisconsin to be accurate or current, and is not a substitute for property-specific analysis or an appraisal.", 7.6, 11, MUTE)]
    if th.get("disclaimer"):
        about += [Spacer(1, 6), _p(_esc(th["disclaimer"]), 7.6, 11, MUTE)]
    if brand:
        about += [Spacer(1, 18), Eyebrow(f"Prepared by {brand}", INK, size=6.8, space=1.8, pad=2)]
        if rep.get("contact"):
            about += [Spacer(1, 3), _p(_esc(rep["contact"]), 8, 11, FAINT)]
    st += [KeepTogether(about)]
    doc.build(st, canvasmaker=_numbered_canvas(page_numbers))
