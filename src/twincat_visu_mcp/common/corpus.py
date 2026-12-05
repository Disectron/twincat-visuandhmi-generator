"""Download the HMI files of the public repositories listed in corpus_repos.json to a folder on this PC.

Only the files the example search reads are fetched, with plain git and no GitHub account:
  TE2000   .view .content .usercontrol .usercontrol.json  + the .hmiproj and packages.config (version)
  TF1800   .TcVIS
  and each repository's licence file, so that every search hit can name its licence.
Each repository lands in <dest>/<owner>__<repo>/ with a SOURCE.txt (link, commit, date).
Repositories already fetched are skipped; failed ones are tried again on the next run.

How a repository is fetched (version 1.1): git is used for the network and its object store only. It never
writes a working tree. The files are written by this module.
  1. bare, shallow, blob-less clone into <dest>/.work/<name>.git      (no files of the repository yet)
  2. git ls-tree: the list of all paths with their object ids
  3. one batched fetch of exactly the wanted objects                  (best effort; without it step 4 fetches
                                                                       them one by one, which is slower)
  4. git cat-file --batch: the content of the wanted objects, written to disk here
  5. the bare clone is removed
Every failure is written with git's full output to <dest>/fetch-log.txt.

The downloaded files stay on this PC. Most of these repositories carry no licence: they are reference
material to study, not material to copy or to publish again.

Version history
  1.0  2026-12-05  First version: blob-less clone, then 'git checkout' of the wanted paths.
  1.1  2026-12-05  No working tree any more. On the first run on a Windows PC, 'git checkout' of selected
                   paths failed for every repository ("cannot create directory at '...': Directory not empty",
                   or "Updated 0 paths" with an error exit), although the same commands work on Linux. The
                   cause inside Git for Windows was not established. The files are now read from git's object
                   store and written by Python, which also lets a single unusable file name be skipped
                   instead of failing the repository. Failures are logged in full to fetch-log.txt.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Optional

from .registry import packaged_text

WANT_EXT = (".view", ".content", ".usercontrol", ".usercontrol.json", ".tcvis", ".hmiproj")
WANT_NAME = ("packages.config",)
LICENCE = re.compile(r"^(licen[sc]e|copying|unlicense)(\.[a-z]+)?$", re.I)
SKIP_PARTS = {"node_modules", "bin", "obj", ".vs", "packages", ".git"}
MAX_FILES = 6000
MAX_FILE_BYTES = 20_000_000
PREFETCH_CHUNK = 2000        # object ids per batched fetch
READ_CHUNK = 100             # objects per cat-file call (bounds the memory used)
LOG_NAME = "fetch-log.txt"
WORK_DIR = ".work"
_BAD_CHARS = re.compile(r'[<>:"|?*\x00-\x1f]')
_RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$", re.I)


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


def safe_relpath(path: str) -> Optional[str]:
    """The repository path if every part of it can be stored on Windows and stays inside the folder, else None.
    Refused: absolute paths, '.' and '..' parts, the characters < > : " | ? * and control characters, names
    ending in a space or a dot, and the reserved device names (CON, PRN, AUX, NUL, COM1-9, LPT1-9)."""
    if not path or path.startswith("/") or "\\" in path:
        return None
    parts = path.split("/")
    for part in parts:
        if part in ("", ".", "..") or _BAD_CHARS.search(part) or part[-1] in " ." or _RESERVED.match(part):
            return None
    return "/".join(parts)


def long_path(p: Path, windows: Optional[bool] = None) -> str:
    """Path text for file calls. On Windows it gets the extended-length prefix, so that paths longer than
    260 characters work whatever the PC's long-path setting is."""
    is_windows = os.name == "nt" if windows is None else windows
    s = os.path.abspath(str(p))
    if not is_windows or s.startswith("\\\\?\\"):
        return s
    return "\\\\?\\UNC\\" + s[2:] if s.startswith("\\\\") else "\\\\?\\" + s


def _git(args: list[str], cwd: Optional[Path] = None, timeout: int = 300, inp: Optional[str] = None) -> subprocess.CompletedProcess:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    return subprocess.run(["git", "-c", "core.longpaths=true"] + args, cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout, env=env, input=inp)


def _git_bytes(args: list[str], cwd: Optional[Path] = None, timeout: int = 900, inp: bytes = b"") -> subprocess.CompletedProcess:
    """Like _git, with binary input and output (file contents must not pass through a text decoder)."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    return subprocess.run(["git", "-c", "core.longpaths=true"] + args, cwd=cwd, capture_output=True, timeout=timeout, env=env, input=inp)


def _rmtree(p: Path) -> bool:
    """Remove a folder tree, also read-only files (git marks its object files read-only on Windows).
    True when nothing is left."""
    def retry(func, path, _exc):
        try:
            os.chmod(path, stat.S_IWRITE)
            func(path)
        except OSError:
            pass
    target = long_path(p)
    if not os.path.lexists(target):
        return True
    if sys.version_info >= (3, 12):
        shutil.rmtree(target, onexc=retry)
    else:
        shutil.rmtree(target, onerror=retry)
    return not os.path.lexists(target)


def folder_name(repo: str) -> str:
    return repo.replace("/", "__")


def parse_tree(listing: str) -> list[tuple[str, str]]:
    """Output of 'git ls-tree -r -z HEAD' -> [(object id, path)] of the regular files (no symbolic links,
    no submodules)."""
    out: list[tuple[str, str]] = []
    for entry in listing.split("\0"):
        meta, tab, path = entry.partition("\t")
        fields = meta.split()
        if not tab or len(fields) != 3:
            continue
        mode, kind, oid = fields
        if kind == "blob" and mode in ("100644", "100755"):
            out.append((oid, path))
    return out


def parse_batch(data: bytes, oids: list[str]) -> dict[str, Optional[bytes]]:
    """Output of 'git cat-file --batch' for the given ids -> {id: content, or None when git reports it
    missing}. Raises ValueError when the output does not have the documented form."""
    out: dict[str, Optional[bytes]] = {}
    pos = 0
    for oid in oids:
        end = data.find(b"\n", pos)
        if end < 0:
            raise ValueError(f"output ends before object {oid}")
        head = data[pos:end].decode("ascii", "replace").split()
        pos = end + 1
        if len(head) == 2 and head[1] in ("missing", "ambiguous"):
            out[oid] = None
            continue
        if len(head) != 3 or not head[2].isdigit():
            raise ValueError(f"unexpected header for object {oid}: {' '.join(head)[:80]}")
        size = int(head[2])
        if pos + size > len(data):
            raise ValueError(f"output is shorter than the stated size of object {oid}")
        out[oid] = data[pos:pos + size] if head[1] == "blob" else None
        pos += size + 1                      # the content is followed by one line feed
    return out


def _log(dest_root: Path, repo: str, step: str, detail: str) -> None:
    try:
        with open(dest_root / LOG_NAME, "a", encoding="utf-8") as fh:
            fh.write(f"=== {repo} - {step}\n{detail.strip()}\n\n")
    except OSError:
        pass


class _Failed(Exception):
    def __init__(self, step: str, detail: str):
        self.step, self.detail = step, detail
        lines = [x for x in detail.strip().splitlines() if x.strip()]
        super().__init__(f"{step}: {lines[-1][:160] if lines else 'no message'}")


def _run(args: list[str], step: str, cwd: Optional[Path] = None, timeout: int = 300, inp: Optional[str] = None) -> str:
    r = _git(args, cwd=cwd, timeout=timeout, inp=inp)
    if r.returncode != 0:
        raise _Failed(step, (r.stderr or "") + (r.stdout or "") or f"git exited with code {r.returncode}")
    return r.stdout


def fetch_one(repo: str, dest_root: Path) -> dict[str, Any]:
    """Fetch one repository. Returns {"repo", "status": fetched | skipped | failed, "files", "note"}.
    "note" names files that were left out, or the reason of a failure (the full text is in fetch-log.txt)."""
    name = folder_name(repo)
    dest = dest_root / name
    if (dest / "SOURCE.txt").is_file():
        return {"repo": repo, "status": "skipped", "files": 0, "note": "already fetched"}
    work = dest_root / WORK_DIR
    bare = work / (name + ".git")
    stage = work / (name + ".files")
    try:
        work.mkdir(parents=True, exist_ok=True)
        for old in (bare, stage, dest):
            if not _rmtree(old):
                raise _Failed("clean up", f"could not remove the old folder {old} (a file in it is in use?)")
        _run(["clone", "--bare", "--depth", "1", "--filter=blob:none", "-q", f"https://github.com/{repo}.git", str(bare)], "clone", timeout=600)
        commit = _run(["rev-parse", "HEAD"], "read commit", cwd=bare).strip()
        date = _run(["log", "-1", "--format=%cs"], "read commit date", cwd=bare).strip()
        tree = parse_tree(_run(["ls-tree", "-r", "-z", "HEAD"], "list files", cwd=bare))
        want = [(oid, path) for oid, path in tree if wanted(path)][:MAX_FILES]

        # One batched fetch of exactly these objects. Best effort: an older git without 'fetch --stdin' fails
        # here, and cat-file below then fetches each object by itself.
        ids = sorted({oid for oid, _ in want})
        for i in range(0, len(ids), PREFETCH_CHUNK):
            r = _git(["-c", "fetch.negotiationAlgorithm=noop", "fetch", "origin", "--no-tags", "--no-write-fetch-head",
                      "--recurse-submodules=no", "--filter=blob:none", "--stdin"], cwd=bare, timeout=900,
                     inp="\n".join(ids[i:i + PREFETCH_CHUNK]) + "\n")
            if r.returncode != 0:
                _log(dest_root, repo, "batched fetch failed, reading objects one by one instead", r.stderr or "")
                break

        written, unsafe, clash, missing, large = 0, [], [], [], []
        seen: set[str] = set()
        for i in range(0, len(want), READ_CHUNK):
            chunk = want[i:i + READ_CHUNK]
            r = _git_bytes(["cat-file", "--batch"], cwd=bare, inp=("\n".join(oid for oid, _ in chunk) + "\n").encode("ascii"))
            if r.returncode != 0:
                raise _Failed("read objects", (r.stderr or b"").decode("utf-8", "replace") or f"git exited with code {r.returncode}")
            try:
                blobs = parse_batch(r.stdout, [oid for oid, _ in chunk])
            except ValueError as e:
                raise _Failed("read objects", str(e)) from None
            for oid, path in chunk:
                rel = safe_relpath(path)
                data = blobs.get(oid)
                if rel is None:
                    unsafe.append(path)
                elif rel.lower() in seen:
                    clash.append(path)
                elif data is None:
                    missing.append(path)
                elif len(data) > MAX_FILE_BYTES:
                    large.append(path)
                else:
                    seen.add(rel.lower())
                    target = stage / rel
                    os.makedirs(long_path(target.parent), exist_ok=True)
                    with open(long_path(target), "wb") as fh:
                        fh.write(data)
                    written += 1
        left_out = [(unsafe, "with a name Windows cannot store"), (clash, "differing only in upper / lower case from another"),
                    (missing, "git could not deliver"), (large, f"larger than {MAX_FILE_BYTES // 1_000_000} MB")]
        note = "; ".join(f"{len(items)} file(s) {why} left out" for items, why in left_out if items)
        os.makedirs(long_path(stage), exist_ok=True)
        with open(long_path(stage / "SOURCE.txt"), "w", encoding="utf-8") as fh:
            fh.write(f"https://github.com/{repo}\ncommit {commit}\ncommit date {date}\n"
                     f"Fetched for reference by twincat-visu-mcp. See the licence file here, if any.\n")
            for items, why in left_out:
                fh.writelines(f"left out ({why}): {p}\n" for p in items)
        os.replace(long_path(stage), long_path(dest))
        _rmtree(bare)
        if note:
            _log(dest_root, repo, "fetched with files left out", note + "\n" + "\n".join(p for items, _ in left_out for p in items))
        return {"repo": repo, "status": "fetched", "files": written, "note": note}
    except _Failed as e:
        _log(dest_root, repo, e.step, e.detail)
        note = str(e)
    except subprocess.TimeoutExpired as e:
        note = f"git did not finish within {e.timeout} s"
        _log(dest_root, repo, "timeout", note)
    except OSError as e:
        note = f"file error: {e}"
        _log(dest_root, repo, "file error", repr(e))
    for leftover in (bare, stage):
        _rmtree(leftover)
    return {"repo": repo, "status": "failed", "files": 0, "note": note[:200]}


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
        line = f"[{i}/{len(rows)}] {res['status']:7} {r['repo']}"
        if res["status"] == "fetched":
            line += f" ({res['files']} files)" + (f" - {res['note']}" if res["note"] else "")
        elif res["status"] == "failed":
            line += f" - {res['note']}"
        say(line)
    work = dest_root / WORK_DIR
    if work.is_dir() and not any(work.iterdir()):
        _rmtree(work)
    count = {s: sum(x["status"] == s for x in results) for s in ("fetched", "skipped", "failed")}
    return {"dest": str(dest_root), "repositories": len(rows), **count, "failed_list": [x for x in results if x["status"] == "failed"],
            "log": str(dest_root / LOG_NAME) if (dest_root / LOG_NAME).is_file() else None}
