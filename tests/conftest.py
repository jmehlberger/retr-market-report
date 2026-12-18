from retr_report.config import load_config
from pathlib import Path

import pytest

from retr_report.findings import load_findings
from retr_report.ingest import load
from retr_report.rules import classify

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"


@pytest.fixture
def cfg():
    return load_config(ROOT / "config" / "dane_multifamily.toml")


@pytest.fixture
def rows(cfg):
    rs = load([FIX / "sample_retr.csv"])
    classify(rs, cfg, load_findings(FIX / "findings"))
    return rs


@pytest.fixture
def by_doc(rows):
    return {r["doc"]: r for r in rows}
