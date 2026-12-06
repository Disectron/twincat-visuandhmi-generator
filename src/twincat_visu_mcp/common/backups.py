"""Backups of project files the server replaces: one folder per run, outside the project.

Why (adversarial review 2026-12-06, findings A-F2, B-F4, D-F1, E-F2, decision D2)
  Up to 0.4.0 a replaced file got one `X.bak` beside it. The second overwrite replaced that `.bak` with the
  output of the first run, so the hand-made original was gone after two iterations; a failed run moved the
  `.bak` back and so used it up; and the copies piled up inside the HMI project.

How it works now
  <data dir>/backups/<project folder name>/<UTC stamp>-<n>/
      manifest.json      what the run replaced and created, and where the project is
      files/<path relative to the project root>     byte copies of every file before it was replaced
  A run folder is never written to again once the run is over. Rolling a run back COPIES the saved files to
  their places and removes the files the run created; the copies stay. `restore()` does the same later, from
  the command line (`twincat-visu-mcp backups`, `twincat-visu-mcp restore <run folder>`).

  The first copy ever taken of a file is also the oldest run folder that holds it: nothing replaces it, so
  the state before the server first touched a file can always be found.

Version history
  1.0  2026-12-06  First version.
  1.1  2026-12-06  restore() names, per file, the later runs that wrote it again ("written_later"). The second
                   end-to-end test restored a run whose file a later run had replaced, without a word; the later
                   version was saved by the restore, but nothing said that it had been there.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from ..config import data_dir

MANIFEST = "manifest.json"


def backups_root() -> Path:
    return data_dir() / "backups"


def _write_bytes(path: Path, data: bytes) -> None:
    """Write through a temporary file; the temporary file is removed when the write fails."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".engine.tmp")
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.\-]", "_", name) or "project"


class BackupRun:
    """The backups of one run. Create it, call save() before each replace and created() after each new file,
    then close(). On failure call rollback()."""

    def __init__(self, project_root: Path, label: str = ""):
        self.project_root = Path(project_root).resolve()
        self.label = label
        self.folder: Optional[Path] = None
        self.replaced: list[str] = []     # paths relative to the project root, forward slashes
        self.created: list[str] = []
        self._stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    def _rel(self, target: Path) -> str:
        """Path of `target` relative to the project root. A target outside it cannot be backed up by this run."""
        return Path(target).resolve().relative_to(self.project_root).as_posix()

    def _ensure_folder(self) -> Path:
        if self.folder is None:
            base = backups_root() / _safe_name(self.project_root.name)
            n = 1
            while True:
                cand = base / f"{self._stamp}-{n}"
                try:
                    cand.mkdir(parents=True)
                    break
                except FileExistsError:
                    n += 1
            self.folder = cand
        return self.folder

    def save(self, target: Path) -> Optional[str]:
        """Copy `target` (bytes) into the run folder before it is replaced. Returns the copy's path, or None
        when the target does not exist (a new file: call created() once it is written)."""
        target = Path(target)
        if not target.is_file():
            return None
        rel = self._rel(target)
        if rel in self.replaced:
            return str(self._ensure_folder() / "files" / rel)       # already saved in this run: keep the first copy
        copy = self._ensure_folder() / "files" / rel
        _write_bytes(copy, target.read_bytes())
        self.replaced.append(rel)
        self._write_manifest()
        return str(copy)

    def created_file(self, target: Path) -> None:
        rel = self._rel(target)
        if rel not in self.created and rel not in self.replaced:
            self.created.append(rel)
            if self.folder is not None:
                self._write_manifest()

    def _write_manifest(self) -> None:
        if self.folder is None:
            return
        doc = {"project_root": str(self.project_root), "label": self.label, "stamp": self._stamp,
               "replaced": self.replaced, "created": self.created}
        _write_bytes(self.folder / MANIFEST, json.dumps(doc, indent=2).encode("utf-8"))

    def close(self) -> Optional[str]:
        """Finish the run. Returns the run folder (None when nothing was replaced: then there is no folder)."""
        if self.folder is not None:
            self._write_manifest()
        return str(self.folder) if self.folder is not None else None

    def rollback(self) -> list[str]:
        """Put every replaced file back (by copying) and remove every created file. Returns the problems met;
        an empty list means the project is as it was before the run."""
        problems: list[str] = []
        for rel in reversed(self.created):
            try:
                (self.project_root / rel).unlink()
            except FileNotFoundError:
                pass
            except OSError as e:
                problems.append(f"could not remove {rel}: {e}")
        for rel in reversed(self.replaced):
            try:
                _write_bytes(self.project_root / rel, (self.folder / "files" / rel).read_bytes())
            except OSError as e:
                problems.append(f"could not put back {rel}: {e}")
        return problems


def list_runs(project: Optional[str] = None) -> list[dict[str, Any]]:
    """Every run folder, newest first. `project` filters by the project folder name."""
    out: list[dict[str, Any]] = []
    root = backups_root()
    if not root.is_dir():
        return out
    for proj in sorted(p for p in root.iterdir() if p.is_dir()):
        if project and proj.name.lower() != _safe_name(project).lower():
            continue
        for run in sorted((r for r in proj.iterdir() if r.is_dir()), reverse=True):
            try:
                man = json.loads((run / MANIFEST).read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                continue
            out.append({"folder": str(run), "project": proj.name, "stamp": man.get("stamp"), "label": man.get("label", ""),
                        "project_root": man.get("project_root"), "replaced": man.get("replaced", []), "created": man.get("created", [])})
    out.sort(key=lambda r: r["folder"], reverse=True)
    return out


def _run_order(name: str) -> tuple[str, int]:
    """Sort key of a run folder name '<UTC stamp>-<n>': by stamp, then by n as a number (-10 after -9)."""
    stamp, _, n = name.rpartition("-")
    return (stamp, int(n)) if n.isdigit() else (name, 0)


def written_later(run_folder: Path, rels: list[str]) -> dict[str, list[str]]:
    """For each of `rels` (paths relative to the project root): the run folders of the same project, later than
    `run_folder`, that replaced or created it again. Oldest first; files no later run touched are left out."""
    run_folder = Path(run_folder)
    try:
        root = json.loads((run_folder / MANIFEST).read_text(encoding="utf-8-sig")).get("project_root")
    except (OSError, ValueError):
        return {}
    out: dict[str, list[str]] = {}
    later = sorted((r for r in run_folder.parent.iterdir() if r.is_dir() and _run_order(r.name) > _run_order(run_folder.name)),
                   key=lambda r: _run_order(r.name))
    for run in later:
        try:
            man = json.loads((run / MANIFEST).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if man.get("project_root") != root:
            continue
        touched = set(man.get("replaced", [])) | set(man.get("created", []))
        for rel in rels:
            if rel in touched:
                out.setdefault(rel, []).append(run.name)
    return out


def restore(run_folder: Path, remove_created: bool = False) -> dict[str, Any]:
    """Copy the files saved by one run back to the project. The current state of each of those files is first
    saved in a new run folder (label 'before restore'), so a restore can itself be undone.

    remove_created  also delete the files that run created (off by default: they may have been edited since).
    Raises ValueError when the folder is not a run folder or the project folder is gone."""
    run_folder = Path(run_folder)
    try:
        man = json.loads((run_folder / MANIFEST).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        raise ValueError(f"'{run_folder}' is not a backup run folder (no readable {MANIFEST}): {e}") from e
    project_root = Path(str(man.get("project_root") or ""))
    if not project_root.is_dir():
        raise ValueError(f"the project folder of this run no longer exists: {project_root}")
    later = written_later(run_folder, list(man.get("replaced", [])))      # before the guard adds its own run folder
    guard = BackupRun(project_root, label=f"before restore of {run_folder.name}")
    restored: list[str] = []
    removed: list[str] = []
    for rel in man.get("replaced", []):
        src = run_folder / "files" / rel
        if not src.is_file():
            raise ValueError(f"the run folder lacks its copy of {rel}; nothing more was restored (restored so far: {restored})")
        target = project_root / rel
        guard.save(target)
        _write_bytes(target, src.read_bytes())
        restored.append(rel)
    if remove_created:
        for rel in man.get("created", []):
            target = project_root / rel
            if target.is_file():
                guard.save(target)
                target.unlink()
                removed.append(rel)
    return {"project_root": str(project_root), "restored": restored, "removed": removed, "written_later": later,
            "state_before_restore": guard.close()}
