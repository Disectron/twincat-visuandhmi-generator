"""Paths and access control.

Two environment variables:

TWINCAT_VISU_ROOTS  Folders the server may read from / write generated files into
                    (os.pathsep separated: ';' on Windows). There is NO default:
                    with it unset, every file tool refuses and says how to set it.
TWINCAT_VISU_DATA   Folder for the server's own state (lessons, registry overlay,
                    proposals). Default: ~/twincat-visu-mcp-data. Never auto-deleted.
"""

from __future__ import annotations

import os
from pathlib import Path

ENV_DATA = "TWINCAT_VISU_DATA"
ENV_ROOTS = "TWINCAT_VISU_ROOTS"


class AccessError(Exception):
    """Raised when a path is outside the folders the user has allowed."""


def data_dir() -> Path:
    p = Path(os.environ.get(ENV_DATA) or (Path.home() / "twincat-visu-mcp-data"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def allowed_roots() -> list[Path]:
    raw = os.environ.get(ENV_ROOTS, "")
    return [Path(x).expanduser().resolve() for x in raw.split(os.pathsep) if x.strip()]


def resolve_in_roots(path: str | Path) -> Path:
    """Resolve `path` (following symlinks) and require it to sit inside an allowed root."""
    roots = allowed_roots()
    if not roots:
        raise AccessError(
            f"No project folders are allowed yet. Set {ENV_ROOTS} to the folder(s) holding your HMI "
            f"projects (separate several with '{os.pathsep}') in the MCP server's env, then restart the server."
        )
    p = Path(path).expanduser().resolve()
    for r in roots:
        if p == r or r in p.parents:
            return p
    raise AccessError(
        f"'{p}' is outside the allowed folders: {', '.join(str(r) for r in roots)}. "
        f"Add its parent folder to {ENV_ROOTS} if this is intended."
    )
