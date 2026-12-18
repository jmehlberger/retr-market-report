from openpyxl import load_workbook

from retr_report.cli import main

from conftest import FIX, ROOT


def test_offline_build_end_to_end(tmp_path, capsys):
    code = main(["build", str(FIX / "sample_retr.csv"), "--quarter", "2026Q4", "--pulled", "2026-12-31", "--no-agents",
                 "--config", str(ROOT / "config" / "dane_multifamily.toml"), "--findings", str(FIX / "findings"),
                 "--overrides", str(tmp_path / "none.toml"), "--out", str(tmp_path)])
    assert code == 0
    pdf = next(tmp_path.glob("*.pdf"))
    assert pdf.stat().st_size > 5000 and pdf.read_bytes()[:4] == b"%PDF"
    wb = load_workbook(tmp_path / "Sales audit.xlsx")
    assert wb.sheetnames == ["Summary", "Sales in report", "Removed", "Research"]
    assert "commentary by template" in capsys.readouterr().out


def test_investigate_without_key_lists_work(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    main(["investigate", str(FIX / "sample_retr.csv"), "--quarter", "2026Q4", "--findings", str(tmp_path),
          "--config", str(ROOT / "config" / "dane_multifamily.toml")])
    out = capsys.readouterr().out
    assert "need research" in out and "7000222" in out
