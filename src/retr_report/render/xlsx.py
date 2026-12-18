"""Audit workbook: every record, what happened to it and why. The summary tab is live formulas."""
from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L
from openpyxl.worksheet.formula import ArrayFormula

from ..entities import address, town, who
from ..ingest import money, qlabel
from ..rules import INCLUDED, REMOVED

F = lambda **k: Font(name="Arial", size=k.pop("size", 10), **k)
HEAD = PatternFill("solid", fgColor="1F5673")
LINE = Border(bottom=Side(style="thin", color="D5DBE1"))
D, M = "mm/dd/yyyy", "$#,##0"


def _sheet(wb, title, intro, cols, data):
    ws = wb.create_sheet(title)
    ws["A1"] = title; ws["A1"].font = F(bold=True, size=14)
    ws["A2"] = intro; ws["A2"].font = F(color="5B6875")
    for j, (h, w, _) in enumerate(cols, 1):
        c = ws.cell(4, j, h); c.font = F(bold=True, color="FFFFFF"); c.fill = HEAD
        c.alignment = Alignment(wrap_text=True, vertical="center"); ws.column_dimensions[L(j)].width = w
    for i, row in enumerate(data, 5):
        for j, v in enumerate(row, 1):
            c = ws.cell(i, j, v); c.font = F(); c.border = LINE; c.alignment = Alignment(wrap_text=True, vertical="top")
            if cols[j - 1][2]:
                c.number_format = cols[j - 1][2]
    ws.freeze_panes = "A5"
    if data:
        ws.auto_filter.ref = f"A4:{L(len(cols))}{4 + len(data)}"
    ws.sheet_view.showGridLines = False
    return ws


def build_xlsx(path, rows, pulled):
    wb = Workbook()
    base = [("Quarter", 10, None), ("Document no.", 13, None), ("Recorded", 12, D), ("Property", 27, None), ("Municipality", 15, None)]
    b = lambda r: [qlabel(r["q"]), r["doc"], r["rec"], address(r), town(r)]
    kept = [r for r in rows if r["status"] == INCLUDED]
    gone = [r for r in rows if r["status"] != INCLUDED]

    ws = _sheet(wb, "Sales in report", "Per-unit price is blank where the unit count is not confirmed. Flags explain why a sale was questioned.",
                base + [("Units filed", 8, "0"), ("Units used", 8, "0"), ("Unit source", 10, None), ("Price", 14, M),
                        ("Per unit", 12, M), ("Seller", 30, None), ("Buyer", 30, None), ("Flags", 50, None),
                        ("Research summary", 60, None), ("Related probability", 11, "0%"), ("Units confirmed", 10, None)],
                [b(r) + [r["units"], r["units_final"], r["units_source"], r["price"], None, who(r, "Grantor"), who(r, "Grantee"),
                         " ".join(t for _, t in r["flags"]), (r["finding"] or {}).get("summary", ""),
                         (r["finding"] or {}).get("related_probability"), "Yes" if r["units_confident"] else "No"] for r in kept])
    for i in range(5, 5 + len(kept)):
        ws.cell(i, 10, f'=IF(P{i}="Yes",I{i}/G{i},"")').number_format = M
    end = 4 + max(len(kept), 1)

    _sheet(wb, "Removed", "Records left out of the report, and why.",
           base + [("Units filed", 8, "0"), ("Price", 14, M), ("Value stated", 14, M), ("Seller", 30, None), ("Buyer", 30, None),
                   ("Why", 60, None)],
           [b(r) + [r["units"], r["price"], money(r["Estimated Value"]), who(r, "Grantor"), who(r, "Grantee"), r["why"]] for r in gone])

    research = [r for r in rows if r["finding"]]
    _sheet(wb, "Research", "Findings from the investigator agent or manual research. Low-confidence findings never change a number.",
           base + [("Method", 10, None), ("Related probability", 11, "0%"), ("Units estimate", 10, "0"), ("Units confidence", 11, "0%"),
                   ("Summary", 70, None), ("Sources", 60, None)],
           [b(r) + [r["finding"]["method"], r["finding"]["related_probability"], r["finding"]["units_estimate"],
                    r["finding"]["units_confidence"], r["finding"]["summary"],
                    "\n".join(s["url"] for s in r["finding"]["sources"])] for r in research])

    ws = wb["Sheet"]; ws.title = "Summary"; ws.sheet_view.showGridLines = False
    ws["A1"] = "Quarterly summary"; ws["A1"].font = F(bold=True, size=14)
    ws["A2"] = f"Downloaded {pulled:%m/%d/%Y}. A quarter ending after that date is incomplete."; ws["A2"].font = F(color="5B6875")
    for j, h in enumerate(["Quarter", "Sales", "Volume", "Units", "Median per unit", "Removed", "Total records"], 1):
        c = ws.cell(4, j, h); c.font = F(bold=True, color="FFFFFF"); c.fill = HEAD; ws.column_dimensions[L(j)].width = 17
    R = lambda c: f"'Sales in report'!${c}$5:${c}${end}"
    for i, q in enumerate(sorted({r["q"] for r in rows}), 5):
        ws.cell(i, 1, qlabel(q))
        ws.cell(i, 2, f"=COUNTIF({R('A')},A{i})")
        ws.cell(i, 3, f"=SUMIFS({R('I')},{R('A')},A{i})").number_format = M
        ws.cell(i, 4, f"=SUMIFS({R('G')},{R('A')},A{i})")
        ws.cell(i, 5).value = ArrayFormula(f"E{i}", f'=MEDIAN(IF(({R("A")}=A{i})*({R("P")}="Yes"),{R("J")}))')
        ws.cell(i, 5).number_format = M
        ws.cell(i, 6, f"=COUNTIF(Removed!$A$5:$A${4 + max(len(gone), 1)},A{i})")
        ws.cell(i, 7, f"=B{i}+F{i}")
        for j in range(1, 8):
            ws.cell(i, j).font = F(); ws.cell(i, j).border = LINE
    wb.save(path)
