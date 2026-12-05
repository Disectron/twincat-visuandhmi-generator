"""Download the HMI files of the public repositories listed in corpus_repos.json to a folder on this PC.

Only the files the example search reads are fetched, with plain git and no GitHub account:
  TE2000   .view .content .usercontrol .usercontrol.json  + the .hmiproj and packages.config (version)
  TF1800   .TcVIS
  and each repository's licence file, so that every search hit can name its licence.
Each repository lands in <dest>/<owner>__<repo>/ with a SOURCE.txt (link, commit, date). The .git folder
is removed afterwards. Repositories already fetched are skipped.

The downloaded files stay on this PC. Most of these repositories carry no licence: they are reference
material to study, not material to copy or to publish again.

Version history
  1.0  2026-12-05  First version (the clone method is the one used to study the corpus: blob-less clone,
                   then checkout of the wanted paths only).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path
from typing import Any, Callable, Optional

from .registry import packaged_text

WANT_EXT = (".view", ".content", ".usercontrol", ".usercontrol.json", ".tcvis", ".hmiproj")
WANT_NAME = ("packages.config",)
LICENCE = re.compile(r"^(licen[sc]e|copying|unlicense)(\.[a-z]+)?$", re.I)
SKIP_PARTS = {"node_modules", "bin", "obj", ".vs", "packages", ".git"}
MAX_FILES = 6000


def repositories(category: str = "all", version: str = "") -> list[dict[str, Any]]:
    """Entries of the packaged list. category: all | te2000 | tf1800. version: e.g. '1.14' (TE2000 only)."""
    rows = json.loads(packaged_text("te2000", "corpus_repos.json"))["repositories"]
    cat = category.lower()
    if cat not in ("all", "te2000", "tf1800"):
        raise ValueError("category must be all, te2000 or tf1800")
    if cat != "all":
        rows = [r for r in rows if cat in r["category"].lower()]
    if version:
        rows = [r for r in rows if version in (r.get("te2000_version") or "").split()]
    return rows


def wanted(path: str) -> bool:
    parts = path.split("/")
    if set(p.lower() for p in parts[:-1]) & SKIP_PARTS:
        return False
    name = parts[-1].lower()
    if len(parts) == 1 and LICENCE.match(name):
        return True
    return name.endswith(WANT_EXT) or name in WANT_NAME


def _git(args: list[str], cwd: Optional[Path] = None, timeout: int = 300, inp: Optional[str] = None) -> subprocess.CompletedProcess:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    return subprocess.run(["git", "-c", "core.longpaths=true"] + args, cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout, env=env, input=inp)


def _rmtree(p: Path) -> None:
    def on_error(func, path, _exc):
        try:
            os.chmod(path, stat.S_IWRITE)     # git marks its object files read-only on Windows
            func(path)
        except OSError:
            pass
    shutil.rmtree(p, onerror=on_error)


def folder_name(repo: str) -> str:
    return repo.replace("/", "__")


def fetch_one(repo: str, dest_root: Path) -> dict[str, Any]:
    """Fetch one repository. Returns {"repo", "status": fetched | skipped | failed, "files", "note"}."""
    dest = dest_root / folder_name(repo)
    if (dest / "SOURCE.txt").is_file():
        return {"repo": repo, "status": "skipped", "files": 0, "note": "already fetched"}
    if dest.exists():
        _rmtree(dest)
    url = f"https://github.com/{repo}.git"
    try:
        c = _git(["clone", "--depth", "1", "--filter=blob:none", "--no-checkout", "-q", url, str(dest)], timeout=600)
        if c.returncode != 0:
            raise RuntimeError((c.stderr or "git clone failed").strip().splitlines()[-1][:200])
        commit = _git(["rev-parse", "HEAD"], cwd=dest).stdout.strip()
        date = _git(["log", "-1", "--format=%cs"], cwd=dest).stdout.strip()
        tree = [t for t in _git(["ls-tree", "-r", "--name-only", "-z", "HEAD"], cwd=dest).stdout.split("\0") if t]
        want = [t for t in tree if wanted(t)][:MAX_FILES]
        for i in range(0, len(want), 400):
            r = _git(["checkout", "HEAD", "--pathspec-from-file=-", "--pathspec-file-nul"], cwd=dest, timeout=900,
                     inp="\0".join(want[i:i + 400]))
            if r.returncode != 0:
                raise RuntimeError((r.stderr or "git checkout failed").strip().splitlines()[-1][:200])
        _rmtree(dest / ".git")
        (dest / "SOURCE.txt").write_text(f"https://github.com/{repo}\ncommit {commit}\ncommit date {date}\n"
                                         f"Fetched for reference by twincat-visu-mcp. See the licence file here, if any.\n", encoding="utf-8")
        return {"repo": repo, "status": "fetched", "files": len(want), "note": ""}
    except (RuntimeError, subprocess.TimeoutExpired, OSError) as e:
        if dest.exists():
            _rmtree(dest)
        return {"repo": repo, "status": "failed", "files": 0, "note": str(e)[:200]}


def fetch(dest_root: Path, category: str = "all", version: str = "", limit: int = 0,
          progress: Optional[Callable[[str], None]] = None) -> dict[str, Any]:
    """Fetch every listed repository of the category into dest_root. One progress line per repository."""
    say = progress or (lambda _line: None)
    if shutil.which("git") is None:
        raise ValueError("git was not found on this PC. Install Git for Windows, open a new terminal and run the command again.")
    rows = repositories(category, version)
    if limit:
        rows = rows[:limit]
    dest_root.mkdir(parents=True, exist_ok=True)
    results = []
    for i, r in enumerate(rows, 1):
        res = fetch_one(r["repo"], dest_root)
        results.append(res)
        say(f"[{i}/{len(rows)}] {res['status']:7} {r['repo']}" + (f" ({res['files']} files)" if res["status"] == "fetched" else "")
            + (f" - {res['note']}" if res["note"] and res["status"] == "failed" else ""))
    count = {s: sum(x["status"] == s for x in results) for s in ("fetched", "skipped", "failed")}
    return {"dest": str(dest_root), "repositories": len(rows), **count, "failed_list": [x for x in results if x["status"] == "failed"]}
