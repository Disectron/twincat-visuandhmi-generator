"""Start the twincat-visu MCP server from the installed plugin.

Claude Code starts this file with the Python the user configured (userConfig "python"). It
  1. puts the plugin's own src folder first on the import path (no pip install of the server itself),
  2. finds the server's two dependencies (mcp, pydantic) in a private folder, and on the first start installs them
     there with 'pip install --target' - no virtual environment, nothing installed into the Python itself (the
     Python on Ryan's PC cannot create virtual environments),
  3. runs the server (python -m twincat_visu_mcp) over stdio.
stdout belongs to the MCP protocol: everything this launcher and pip print goes to stderr.

Dependency folder: <TWINCAT_VISU_DEPS>/deps-py<major><minor>, where Claude Code sets TWINCAT_VISU_DEPS to the
plugin's data folder (~/.claude/plugins/data/<id>/, kept across plugin updates). Without it (started by hand):
<repo>/.deps-plugin/deps-py<major><minor>.

Version history
  1.0  2026-12-05  First version.
  1.1  2026-12-06  Review D-F9: (a) arguments are passed on, so the launcher is also the command line of a
                   plugin-only install:  python plugin/launch.py schema-ingest <folder>  (before, every argument
                   was dropped and the server started); (b) an importable but too old mcp / pydantic (found in
                   the Python's own site-packages) no longer counts as present: the required versions are
                   installed into the private folder, which comes first on the import path.
  1.2  2026-12-06  Review item 19: the .pth files of the dependency folder are processed (site.addsitedir), as
                   Python does for site-packages at start-up and pip --target does not. On Windows `import mcp`
                   imports pywintypes (mcp/os/win32/utilities.py), and pywin32 finds its modules and DLLs only
                   through its pywin32.pth. Seen by reading mcp 2.3's source; run-local-ci.cmd stage 6 shows it on
                   the Windows PC (tools/plugin_smoke.py --no-site, pywin32 probe with and without addsitedir).
"""

from __future__ import annotations

import importlib
import importlib.metadata
import os
import re
import runpy
import site
import subprocess
import sys
from pathlib import Path

# Keep in step with [project] dependencies in pyproject.toml (a unit test compares them).
REQUIREMENTS = ["mcp>=1.2.0", "pydantic>=2"]
MIN_PYTHON = (3, 10)
ROOT = Path(__file__).resolve().parent.parent


def say(line: str) -> None:
    print(f"[twincat-visu launcher] {line}", file=sys.stderr, flush=True)


def deps_folder(env: dict[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    base = Path(env["TWINCAT_VISU_DEPS"]) if env.get("TWINCAT_VISU_DEPS") else ROOT / ".deps-plugin"
    return base / f"deps-py{sys.version_info[0]}{sys.version_info[1]}"


def version_ok(requirement: str, version_of=importlib.metadata.version) -> bool:
    """'mcp>=1.2.0' against the installed distribution. True when the version cannot be read: the import
    then decides."""
    name, _, minimum = requirement.partition(">=")
    try:
        have = version_of(name.strip())
    except Exception:
        return True

    def key(v: str) -> tuple[int, ...]:
        return tuple(int(x) for x in re.findall(r"\d+", v)[:4])
    return key(have) >= key(minimum)


def purge(packages: tuple[str, ...]) -> None:
    """Forget already imported modules of these packages, so the next import reads the newly installed ones."""
    for name in [m for m in sys.modules if m.split(".")[0] in packages]:
        del sys.modules[name]


def have_dependencies() -> bool:
    try:
        importlib.invalidate_caches()
        import mcp  # noqa: F401
        import pydantic  # noqa: F401
    except ImportError:
        return False
    if not all(version_ok(r) for r in REQUIREMENTS):
        purge(("mcp", "pydantic", "pydantic_core"))
        return False
    return True


def use_site_dir(deps: Path) -> None:
    """Process the .pth files in the dependency folder, as Python does for its site-packages at start-up.
    pip --target installs them but nothing reads them: pywin32 (a Windows dependency of mcp) needs its
    pywin32.pth to put win32 and win32/lib on the import path and its DLL folder on the DLL search path."""
    if deps.is_dir():
        site.addsitedir(str(deps))


def install(target: Path, run=subprocess.run) -> None:
    say(f"first start: installing {', '.join(REQUIREMENTS)} into {target} (one time, needs internet) ...")
    target.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--upgrade", "--target", str(target), *REQUIREMENTS]
    res = run(cmd, stdout=sys.stderr, stderr=sys.stderr)
    if res.returncode != 0:
        raise SystemExit(f"[twincat-visu launcher] pip failed (exit {res.returncode}). Run by hand and send the output:\n  {' '.join(cmd)}")
    say("dependencies installed")


def prepare(env: dict[str, str] | None = None, run=subprocess.run) -> Path:
    """Import path set up and dependencies present; returns the dependency folder."""
    if sys.version_info[:2] < MIN_PYTHON:
        raise SystemExit(f"[twincat-visu launcher] Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer is needed, this is {sys.version.split()[0]} "
                         f"({sys.executable}). Set the plugin option 'Python command' to a newer python.exe.")
    deps = deps_folder(env)
    for p in (str(ROOT / "src"), str(deps)):
        if p in sys.path:
            sys.path.remove(p)
    sys.path[0:0] = [str(ROOT / "src"), str(deps)]
    use_site_dir(deps)
    if not have_dependencies():
        install(deps, run)
        use_site_dir(deps)              # the .pth files pip has just written
        if not have_dependencies():
            raise SystemExit(f"[twincat-visu launcher] {', '.join(REQUIREMENTS)} still cannot be imported from {deps}")
    return deps


def main() -> None:
    prepare()
    # arguments go on to the command line of the server: none = serve on stdio; "schema-ingest <folder>",
    # "backups", "restore <run>" ... work the same way as  python -m twincat_visu_mcp <command>
    sys.argv = ["twincat_visu_mcp", *sys.argv[1:]]
    runpy.run_module("twincat_visu_mcp", run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
