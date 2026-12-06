"""Fetch the two Beckhoff TE2000 packages the real-package tests run against, check them and unpack them.

    python tools/fetch_test_packages.py <destination folder>

tests/test_real_packages.py needs Beckhoff's own control definitions. They are public on nuget.org (owner
Beckhoff Automation GmbH & Co. KG). This script downloads exactly the versions in PACKAGES, refuses a package
whose content is not the content pinned here, and unpacks each into <destination>/<package id>.<version>/, the
layout of a TE2000 project's Packages folder. Nothing from Beckhoff is kept in the repository. A package that
is already there and complete is not downloaded again. Standard library only (urllib, zipfile, hashlib), so it
runs before anything is installed.

Why the content is checked and not the file: nuget.org adds its own repository signature to every package
(.signature.p7s inside the .nupkg), so the file from nuget.org is not byte for byte the file Beckhoff ships
with TwinCAT. Every other entry of the package is covered by Beckhoff's author signature and cannot change.
content_digest() hashes exactly those entries: it is the same for both files and still pins every byte of
every control definition.

Why these versions: every expected value of the real-package tests was measured with them (Controls 14.4.64
needs Framework 14.3.418 or newer; 14.3.500 is the one Beckhoff shipped with it). To move to newer packages:
change PACKAGES, put in the new digests (python tools/fetch_test_packages.py --digest <file.nupkg>), and run
the tests.

Version history
  1.0  2026-12-06  First version; replaces tools/fetch-test-packages.ps1 1.0, which compared the SHA-512 of
                   the whole file and therefore refused nuget.org's copy (it carries nuget.org's repository
                   signature, the reference copy only Beckhoff's). The first GitHub run with the PowerShell
                   version stopped there.
"""

from __future__ import annotations

import hashlib
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

SIGNATURE = ".signature.p7s"
MARKER = ".unpacked"
URL = "https://www.nuget.org/api/v2/package/{id}/{version}"

# (package id, version, content_digest of the .nupkg)
PACKAGES = [
    ("Beckhoff.TwinCAT.HMI.Framework", "14.3.500", "18ed1c97c0d71831324299a17535d8dd5e4cf8202fffcdf18a06dfafe92bc860"),
    ("Beckhoff.TwinCAT.HMI.Controls", "14.4.64", "f04f4261e2c456ceb80701b19e4a81f0056fc0fe077de21c9ed8313c6a7d8a6e"),
]


def say(line: str) -> None:
    print(line, flush=True)


def content_digest(nupkg: Path) -> str:
    """SHA-256 over the name and content of every entry of the package except the signature file, in the
    order of the names (code point order). The same for nuget.org's copy and Beckhoff's own."""
    h = hashlib.sha256()
    with zipfile.ZipFile(nupkg) as z:
        for name in sorted(n for n in z.namelist() if not n.endswith("/") and n != SIGNATURE):
            h.update(name.encode("utf-8") + b"\0")
            h.update(hashlib.sha256(z.read(name)).digest())
    return h.hexdigest()


def safe_extract(nupkg: Path, folder: Path) -> int:
    """Unpack the package into `folder`. Refuses an entry whose path would leave the folder. Returns the
    number of files written."""
    root = folder.resolve()
    n = 0
    with zipfile.ZipFile(nupkg) as z:
        for info in z.infolist():
            if info.filename.endswith("/"):
                continue
            parts = PurePosixPath(info.filename.replace("\\", "/")).parts
            target = root.joinpath(*parts).resolve()
            if ".." in parts or info.filename.startswith(("/", "\\")) or ":" in parts[0] or root not in target.parents:
                raise ValueError(f"{nupkg.name}: entry {info.filename!r} would be written outside {root}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            n += 1
    return n


def download(url: str, target: Path) -> None:
    with urllib.request.urlopen(url, timeout=120) as response, open(target, "wb") as out:
        shutil.copyfileobj(response, out)


def fetch(destination: Path, packages=None, get=None) -> Path:
    """Make sure every package is in `destination`, checked and unpacked. Returns the destination folder.
    Raises ValueError when a package does not have the pinned content. `get(url, target)` downloads; the
    tests pass a function that copies a file instead."""
    packages = PACKAGES if packages is None else packages
    get = download if get is None else get
    destination.mkdir(parents=True, exist_ok=True)
    for i, (pid, version, digest) in enumerate(packages, 1):
        name = f"{pid}.{version}"
        folder = destination / name
        nupkg = folder / f"{name}.nupkg"
        tag = f"[{i}/{len(packages)}]"
        marker = folder / MARKER
        if marker.is_file() and nupkg.is_file() and marker.read_text(encoding="utf-8").strip() == digest:
            say(f"      {tag} {name} already there")
            continue
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)
        url = URL.format(id=pid, version=version)
        say(f"      {tag} downloading {name} from {url} ...")
        get(url, nupkg)
        got = content_digest(nupkg)
        if got != digest:
            shutil.rmtree(folder)
            raise ValueError(f"{name} from {url}: content digest {got}, expected {digest}. Not used.")
        files = safe_extract(nupkg, folder)
        marker.write_text(digest, encoding="utf-8")
        controls = sum(1 for _ in folder.rglob("Description.json"))
        say(f"      {tag} {name}: content checked, {files} files unpacked, {controls} Description.json")
    return destination.resolve()


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "--digest":
        print(content_digest(Path(argv[1])))
        return 0
    if len(argv) != 1:
        print(__doc__.split("\n\n")[0], file=sys.stderr)
        return 2
    try:
        folder = fetch(Path(argv[0]))
    except (OSError, ValueError, zipfile.BadZipFile) as e:
        say(f"FAILED: {e}")          # on stdout with the progress lines, so one log file holds the whole story
        return 1
    say(f"      packages are in {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
