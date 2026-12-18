"""Thin wrapper so the pipeline runs with or without an API key."""
from __future__ import annotations

import os


def get_client():
    """An Anthropic client, or None when no key or SDK is available (the pipeline then runs offline)."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    try:
        import anthropic
    except ImportError:
        return None
    return anthropic.Anthropic()
