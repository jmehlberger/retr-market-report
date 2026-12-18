"""Research findings (one JSON file per document) and reviewer overrides (one TOML file).

Findings are cached so an agent never re-researches a deal unless asked to. Overrides always win.
"""
from __future__ import annotations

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
