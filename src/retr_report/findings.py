"""Research findings (one JSON file per document) and reviewer decisions.

Findings are cached so an agent never re-researches a deal unless asked to. Reviewer decisions come
from two places: config/overrides.toml (hand-edited) and data/decisions.json (answers given in the
web app). Decisions always win over rules and findings.
"""
from __future__ import annotations

import datetime as dt
import json
import tomllib
from pathlib import Path

FIELDS = {
    "doc": str, "question": str, "related_probability": (float, type(None)), "units_estimate": (int, type(None)),
    "units_confidence": float, "summary": str, "sources": list, "method": str,
}


def load_findings(folder: str | Path) -> dict[str, dict]:
    out = {}
    for p in sorted(Path(folder).glob("*.json")) if Path(folder).exists() else []:
        f = json.loads(p.read_text())
        out[str(f["doc"])] = f
    return out


def save_finding(folder: str | Path, finding: dict) -> Path:
    for k, t in FIELDS.items():
        if not isinstance(finding.get(k), t):
            raise ValueError(f"finding {finding.get('doc')}: field {k!r} is missing or the wrong type")
    Path(folder).mkdir(parents=True, exist_ok=True)
    p = Path(folder) / f"{finding['doc']}.json"
    p.write_text(json.dumps(finding, indent=2) + "\n")
    return p


def load_overrides(path: str | Path | None) -> dict[str, dict]:
    if not path or not Path(path).exists():
        return {}
    data = tomllib.loads(Path(path).read_text())
    return {str(k): v for k, v in data.get("deal", {}).items()}


def load_decisions(path: str | Path | None) -> dict[str, dict]:
    if not path or not Path(path).exists():
        return {}
    return {str(k): v for k, v in json.loads(Path(path).read_text()).items()}


def save_decision(path: str | Path, doc: str, keep: bool | None, units: int | None = None, note: str = "") -> dict:
    """Record (or clear, with keep=None) a reviewer answer for one document."""
    data = load_decisions(path)
    if keep is None:
        data.pop(str(doc), None)
    else:
        data[str(doc)] = {"keep": bool(keep), "units": int(units) if units else None, "note": note.strip(),
                          "decided": dt.date.today().isoformat()}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    return data


def load_reviews(overrides_toml: str | Path | None, decisions_json: str | Path | None) -> dict[str, dict]:
    """Both sources merged; an answer given in the app beats an older line in the TOML file."""
    out = load_overrides(overrides_toml)
    for doc, d in load_decisions(decisions_json).items():
        out[doc] = {k: v for k, v in d.items() if v not in (None, "")}
    return out
