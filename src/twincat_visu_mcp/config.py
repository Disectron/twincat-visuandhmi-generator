"""Paths and access control.

Two environment variables:

TWINCAT_VISU_ROOTS  Optional. Folders the server may read from / write generated files into
                    (os.pathsep separated: ';' on Windows). Unset or empty: no folder restriction,
                    every path the user or Claude names is accepted (Ryan's choice, 2026-12-06).
                    Set: paths outside these folders are refused.
TWINCAT_VISU_DATA   Folder for the server's own state (lessons, registry overlay,
                    proposals). Default: ~/twincat-visu-mcp-data. Never auto-deleted.

What still protects files without a folder restriction: write tools plan only unless write=true, existing files
are replaced only with overwrite=true, every replaced file is first copied to a per-run backup folder in the data
folder (common/backups.py), the engine writes all or nothing, and every write stays inside the one project folder
the call names (review decision D3, 2026-12-06).

Version history
  1.0  2026-10-18  First version: TWINCAT_VISU_ROOTS required, every file tool refused without it.
  1.1  2026-12-06  TWINCAT_VISU_ROOTS optional; unset means no folder restriction.
"""

from __future__ import annotations

import os
from pathlib import Path

ENV_DATA = "TWINCAT_VISU_DATA"
ENV_ROOTS = "TWINCAT_VISU_ROOTS"


class AccessError(Exception):
    """Raised when TWINCAT_VISU_ROOTS is set and a path is outside those folders."""


def data_dir() -> Path:
    p = Path(os.environ.get(ENV_DATA) or (Path.home() / "twincat-visu-mcp-data"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def allowed_roots() -> list[Path]:
    raw = os.environ.get(ENV_ROOTS, "")
    return [Path(x).expanduser().resolve() for x in raw.split(os.pathsep) if x.strip()]


def resolve_in_roots(path: str | Path) -> Path:
    """Resolve `path` (following symlinks). When TWINCAT_VISU_ROOTS is set, require it to sit inside one of those
    folders; when it is unset, every path is accepted."""
    roots = allowed_roots()
    p = Path(path).expanduser().resolve()
    if not roots:
        return p
    for r in roots:
        if p == r or r in p.parents:
            return p
    raise AccessError(
        f"'{p}' is outside the allowed folders: {', '.join(str(r) for r in roots)}. "
        f"Add its parent folder to {ENV_ROOTS} if this is intended."
    )
