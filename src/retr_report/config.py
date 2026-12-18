"""Settings: the committed config, plus an optional git-ignored `<name>.local.toml` next to it.

The local file is where a real company's details go (name, contact, logo, accent colour, cover photo),
so the public repository can stay generic.
"""
from __future__ import annotations

import tomllib
from pathlib import Path

THEME_DEFAULTS = {
    "accent": "#00ACD8",        # fills, bars, rules
    "accent_text": "#007FA3",   # accent used as small text on white (readable contrast)
    "ink": "#111111",
    "cover_title": "Market Report",
    "cover_image": "",          # optional photo you have the rights to; replaces the cover artwork
    "logo": "",                 # optional PNG logo for the cover
    "disclaimer": "",           # optional brokerage line printed at the end of the report
}


def _merge(base: dict, extra: dict) -> dict:
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def local_path(path: str | Path) -> Path:
    p = Path(path)
    return p.with_name(p.stem + ".local.toml")


def load_config(path: str | Path) -> dict:
    p = Path(path)
    cfg = tomllib.loads(p.read_text())
    if (lp := local_path(p)).exists():
        _merge(cfg, tomllib.loads(lp.read_text()))
    cfg["theme"] = {**THEME_DEFAULTS, **cfg.get("theme", {})}
    for key in ("cover_image", "logo"):       # paths in the config are relative to the config folder
        val = cfg["theme"][key]
        if val and not Path(val).is_absolute():
            cfg["theme"][key] = str((p.parent / val).resolve())
    return cfg
