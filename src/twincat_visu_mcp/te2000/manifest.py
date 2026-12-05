"""Binding manifest: every binding expression in a page, as control / attribute / kind / expression rows.

Kinds follow the marker of the expression as seen in Designer-written files:
  s     server symbol (PLC, extension)      ctrl  property of another control      l    localised text
  f     function expression                 i     internal symbol                  pp   partial (user control) parameter
  ctx   context (owner control)             tr    themed resource (theme icon...)  other anything else

Version history
  2.0  2026-12-05  Rebuilt on page.py; reads attributes and JSON script blocks (triggers, symbol objects).
"""

from __future__ import annotations

import re
from typing import Any

from .page import Page

EXPR = re.compile(r"%([a-zA-Z]+)%(.*?)%/\1%", re.S)
KINDS = {"s": "server symbol", "ctrl": "control property", "l": "localisation", "f": "function", "i": "internal symbol",
         "pp": "user-control parameter", "ctx": "context", "tr": "themed resource"}


def _rows(text: str):
    for m in EXPR.finditer(text):
        yield m.group(1), m.group(2).strip()
        yield from _rows(m.group(2))  # nested: %f%...%s%X%/s%...%/f%


def _strings(v: Any):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from _strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from _strings(x)


def extract(p: Page) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for c in p.controls():
        for k, v in c.attrs.items():
            for marker, expr in _rows(v):
                rows.append({"control": c.label, "type": c.stype, "attribute": k, "marker": marker,
                             "kind": KINDS.get(marker, "other"), "expression": expr, "line": c.line})
        for s in c.scripts:
            texts = _strings(s.value) if s.valid else [s.raw]
            for t in texts:
                for marker, expr in _rows(t):
                    rows.append({"control": c.label, "type": c.stype, "attribute": s.target, "marker": marker,
                                 "kind": KINDS.get(marker, "other"), "expression": expr, "line": s.line})
    return rows
