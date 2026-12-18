from retr_report.entities import norm_addr, tidy
from retr_report.ingest import load
from retr_report.rules import HELD, INCLUDED, REMOVED, classify, markers

from conftest import FIX


def test_address_variants_match():
    assert norm_addr("3801 REGENT ST UPPR MADISON WI 53705-5202") == norm_addr("3801 REGENT STREET, UPPER MADISON WI 53705")
    assert norm_addr("PO BOX 168 DEERFIELD WI 53531-0168") == "PO BOX 168 53531"


def test_display_names():
    assert tidy("ELKA LANE APTS LLC") == "Elka Lane Apts LLC"
    assert tidy("O'DONNELL, JOHN") == "O'Donnell, John"


def test_hard_rules_remove(by_doc):
    assert by_doc["7000210"]["why"] == "Condominium"
    assert by_doc["7000211"]["why"].startswith("Related parties")
    assert by_doc["7000212"]["why"].startswith("Correction")
    assert by_doc["7000213"]["why"].startswith("Same party on both sides")
    assert all(by_doc[d]["status"] == REMOVED for d in ("7000210", "7000211", "7000212", "7000213"))


def test_soft_flags_keep_with_footnote(by_doc):
    fam = by_doc["7000220"]
    assert fam["status"] == INCLUDED and fam["flags"][0][0] == "related" and markers(fam) == "†"
    cheap = by_doc["7000222"]
    assert cheap["status"] == INCLUDED and not cheap["units_confident"] and cheap["ppu"] is None and markers(cheap) == "*"


def test_confident_research_fixes_units(by_doc):
    r = by_doc["7000221"]
    assert (r["units_final"], r["units_source"], markers(r)) == (48, "research", "‡")
    assert r["ppu"] == r["price"] / 48


def test_clean_sales_are_unflagged(rows):
    clean = [r for r in rows if r["status"] == INCLUDED and not r["flags"]]
    assert len(clean) >= 18 and all(r["ppu"] for r in clean)


def test_missing_original_is_reported(cfg):
    rs = load([FIX / "sample_retr.csv"])
    missing = classify(rs, cfg)
    assert [p for p, _ in missing] == ["7000150"]


def test_overrides_win(cfg):
    rs = load([FIX / "sample_retr.csv"])
    classify(rs, cfg, overrides={"7000222": {"keep": False, "note": "partial interest"}, "7000220": {"units": 7}})
    d = {r["doc"]: r for r in rs}
    assert d["7000222"]["status"] == REMOVED and "partial interest" in d["7000222"]["why"]
    assert d["7000220"]["units_final"] == 7


def test_hold_policy(cfg):
    cfg["rules"]["flagged_policy"] = "hold"
    rs = load([FIX / "sample_retr.csv"])
    classify(rs, cfg)
    assert {r["doc"] for r in rs if r["status"] == HELD} == {"7000220", "7000221", "7000222"}
