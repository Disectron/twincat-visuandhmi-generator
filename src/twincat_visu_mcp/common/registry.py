"""House style (colour palette, page id prefixes) and packaged text files.

Control knowledge no longer lives here: it is ingested from Beckhoff's packages (te2000/schema.py).
A per-user overlay file in the data dir can add or change palette colours and id prefixes.

Version history
  2.0  2026-12-05  The hand-maintained control registry of 1.x is retired; only house style remains.
"""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path
from typing import Any

from ..config import data_dir
from .fsio import read_json

BACKENDS = ("te2000", "tf1800")


def packaged_text(backend: str, name: str) -> str:
    return (
        resources.files(f"twincat_visu_mcp.{backend}")
        .joinpath("data")
        .joinpath(name)
        .read_text(encoding="utf-8")
    )


def overlay_path(backend: str) -> Path:
    return data_dir() / f"{backend}.house.user.json"


def load_house(backend: str = "te2000") -> dict[str, Any]:
    """Packaged house style merged with the user's overlay (overlay wins per key)."""
    base = json.loads(packaged_text(backend, "house.json"))
    over = read_json(overlay_path(backend), {})
    for section in ("palette", "id_prefixes"):
        base.setdefault(section, {}).update(over.get(section, {}))
    if "unprefixed_ids" in over:
        base["unprefixed_ids"] = sorted(set(base.get("unprefixed_ids", [])) | set(over["unprefixed_ids"]))
    return base


def prefix_for(filename: str, house: dict[str, Any]) -> str | None:
    for pre, fn in house.get("id_prefixes", {}).items():
        if fn.lower() == filename.lower():
            return pre
    return None
