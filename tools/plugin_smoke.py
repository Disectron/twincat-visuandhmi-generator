"""Plugin first start, exactly as Claude Code does it, then a real MCP handshake.

    python tools/plugin_smoke.py [--python <python.exe>] [--packages <Packages folder>] [--keep <folder>] [--no-site]

What it does, with a line per step:
  1. copies the plugin the way a marketplace install gets it: the files git tracks (a marketplace install is a
     clone of the repository), into a new temporary folder. A file the plugin needs but git does not track
     shows up here as a failure, not on the first real install.
  2. starts plugin/launch.py from that copy with the plain Python (no PYTHONPATH: the plugin does not see this
     repository's src or .deps), an EMPTY dependency folder (TWINCAT_VISU_DEPS) and an empty data folder. When
     that Python cannot import mcp and pydantic, the launcher installs them into the dependency folder with
     pip --target, as on the first start after a marketplace install (needs internet; about a minute; pip's
     lines are shown indented). When it can, nothing is installed, and the smoke test says where they come from.
  3. MCP handshake over stdio with raw JSON-RPC (initialize, notifications/initialized), as Claude Code sends it
  4. tools/list: every tool the server offers
  5. te2000_schema_status on the empty data folder (must answer, with the "ingest first" message), and with
     --packages: te2000_schema_ingest of that folder, then te2000_schema_status again
  6. second start with the filled dependency folder: must not install again
  7. pywin32 probe (Windows): can the dependency folder's pywin32 be imported as the launcher sets up the path,
     and with site.addsitedir? Review item 19 (verdict.md). Runs also when the handshake failed.

Exit code 0 when steps 1-6 pass. Standard library only: runs before anything is installed.

  --python              the Python Claude Code is configured with (plugin option "Python command"); default:
                        the one running this script
  --packages            a folder with the Beckhoff.TwinCAT.HMI.* packages, for step 5
  --keep                put the copy, the dependency folder and the data folder here and keep them (default:
                        a temporary folder, removed at the end)
  --no-site             start the Python with -S: its own site-packages (and the user site) are left out, as
                        on a PC whose Python has no mcp. The launcher must then install mcp and pydantic, so this
                        is a real first start even on a PC whose Python has them (needs internet).
  --inherit-pythonpath  do not remove PYTHONPATH: the server's dependencies come from where they are now. For
                        the unit test, which must not need internet. Not a first start.

Version history
  1.0  2026-12-06  First version (local CI run, run-local-ci.ps1 stage 6).
  1.1  2026-12-06  --no-site. The first run on Ryan's PC installed nothing: C:\\easytime\\Python has mcp and
                   pydantic in its own site-packages, so the install path (pip --target, pywin32 without its
                   .pth) was not tried at all. Says where mcp and pydantic come from when nothing was installed;
                   the pywin32 probe runs also after a failed handshake (that failure is what it explains).
"""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# What a marketplace install needs at the least when git cannot list the tracked files.
FALLBACK = ["src", "plugin", ".claude-plugin", "controls", "pyproject.toml", "README.md", "LICENSE"]
PROTOCOL = "2024-11-05"                 # every MCP SDK 1.x answers it
FIRST_START_TIMEOUT = 900               # seconds: pip install of mcp and pydantic on a slow line
CALL_TIMEOUT = 120


def say(line: str) -> None:
    print(line, flush=True)


class Failed(Exception):
    pass


# ------------------------------------------------------------------------------------------------ step 1

def tracked_files(root: Path) -> list[str] | None:
    """Paths git tracks under `root` (posix), or None when git cannot tell (no git, not a clone)."""
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return [p for p in out.stdout.decode("utf-8", "replace").split("\0") if p]


def copy_plugin(root: Path, dest: Path) -> tuple[int, str]:
    """Copy the plugin as a marketplace install has it. Returns (files copied, how they were chosen)."""
    files = tracked_files(root)
    how = "the files git tracks"
    if files is None:
        how = f"git could not list the tracked files; copied {', '.join(FALLBACK)} instead"
        files = []
        for top in FALLBACK:
            p = root / top
            if p.is_file():
                files.append(top)
            elif p.is_dir():
                files += [f.relative_to(root).as_posix() for f in p.rglob("*") if f.is_file() and "__pycache__" not in f.parts]
    n = 0
    for rel in files:
        src = root / rel
        if not src.is_file():          # tracked but deleted in the working copy
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
        n += 1
    return n, how


# ------------------------------------------------------------------------------------------------ the server process

class Server:
    """The launcher as a child process, spoken to with newline-delimited JSON-RPC on stdin/stdout."""

    def __init__(self, cmd: list[str], env: dict[str, str]):
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        self.lines: queue.Queue = queue.Queue()
        self.stderr: list[str] = []
        threading.Thread(target=self._read_out, daemon=True).start()
        threading.Thread(target=self._read_err, daemon=True).start()
        self.next_id = 1

    def _read_out(self) -> None:
        for raw in self.proc.stdout:
            self.lines.put(raw.decode("utf-8", "replace").strip())
        self.lines.put(None)

    def _read_err(self) -> None:
        for raw in self.proc.stderr:
            line = raw.decode("utf-8", "replace").rstrip()
            self.stderr.append(line)
            print("      | " + line, flush=True)

    def send(self, msg: dict) -> None:
        self.proc.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
        self.proc.stdin.flush()

    def request(self, method: str, params: dict, timeout: float) -> dict:
        rid = self.next_id
        self.next_id += 1
        self.send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        end = time.monotonic() + timeout
        while True:
            left = end - time.monotonic()
            if left <= 0:
                raise Failed(f"no answer to {method} within {timeout:.0f} s")
            try:
                line = self.lines.get(timeout=min(left, 1.0))
            except queue.Empty:
                if self.proc.poll() is not None and self.lines.empty():
                    raise Failed(f"the server stopped (exit {self.proc.returncode}) before it answered {method}")
                continue
            if line is None:
                raise Failed(f"the server closed its output before it answered {method} (exit {self.proc.wait()})")
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                raise Failed(f"the server wrote something that is not JSON-RPC on stdout (it belongs to the protocol): {line[:200]}")
            if msg.get("id") == rid:
                if "error" in msg:
                    raise Failed(f"{method} answered with an error: {msg['error']}")
                return msg.get("result", {})
            # a notification or log message from the server: not ours

    def call(self, tool: str, params: dict) -> tuple[bool, str]:
        """(is error, text) of a tool call. The server's tools take one argument, 'params'."""
        res = self.request("tools/call", {"name": tool, "arguments": {"params": params}}, CALL_TIMEOUT)
        text = "\n".join(c.get("text", "") for c in res.get("content", []) if isinstance(c, dict))
        return bool(res.get("isError", res.get("is_error", False))), text

    def stop(self) -> int:
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            return self.proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            return self.proc.wait()


def child_env(deps: Path, data: Path, inherit_pythonpath: bool) -> dict[str, str]:
    """The environment Claude Code gives the plugin's server (plugin.json "env"), on top of the user's."""
    env = dict(os.environ)
    if not inherit_pythonpath:
        env.pop("PYTHONPATH", None)
    env.update({"TWINCAT_VISU_DEPS": str(deps), "TWINCAT_VISU_DATA": str(data), "TWINCAT_VISU_EXAMPLES": "",
                "PYTHONIOENCODING": "utf-8"})
    return env


def handshake(server: Server, timeout: float) -> dict:
    res = server.request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                        "clientInfo": {"name": "twincat-visu plugin smoke", "version": "1.0"}}, timeout)
    server.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
    return res


# ------------------------------------------------------------------------------------------------ step 7

PROBE = r"""
import sys, site
deps = sys.argv[1]
sys.path.insert(0, deps)
mode = sys.argv[2]
if mode == "addsitedir":
    site.addsitedir(deps)
try:
    import pywintypes, win32api
    print("ok")
except Exception as e:
    print(type(e).__name__ + ": " + str(e))
"""


ORIGIN = r"""
import importlib.metadata as m
for name in ("mcp", "pydantic"):
    try:
        mod = __import__(name)
        print(name + " " + m.version(name) + " from " + str(mod.__file__))
    except Exception as e:
        print(name + ": not importable (" + type(e).__name__ + ": " + str(e) + ")")
"""


def import_origin(python: str, env: dict[str, str] | None, flags: list[str]) -> list[str]:
    """Where `python` (with `flags`, in `env`) imports mcp and pydantic from, one line each."""
    r = subprocess.run([python, *flags, "-c", ORIGIN], capture_output=True, env=env, timeout=120)
    lines = [x.strip() for x in r.stdout.decode("utf-8", "replace").splitlines() if x.strip()]
    return lines or [f"could not tell: {r.stderr.decode('utf-8', 'replace').strip()[:200]}"]


def pywin32_probe(python: str, deps: Path, flags: list[str] = ()) -> list[str]:
    """`deps` is TWINCAT_VISU_DEPS; the launcher installs into its subfolder deps-py<major><minor>. `flags`: the
    Python flags the server was started with (-S with --no-site)."""
    if sys.platform != "win32":
        return ["not Windows: pywin32 is a Windows-only dependency of mcp, nothing to probe"]
    folders = sorted(deps.glob("deps-py*"))
    if not folders or not any(folders[0].glob("pywin32*")):
        return [f"no pywin32 in {folders[0] if folders else deps} (mcp did not need it, or it came from elsewhere)"]
    deps = folders[0]
    out = []
    for mode in ("plain", "addsitedir"):
        r = subprocess.run([python, *flags, "-c", PROBE, str(deps), mode], capture_output=True, timeout=60)
        out.append(f"import pywintypes, win32api ({'as the launcher sets the path' if mode == 'plain' else 'with site.addsitedir'}): "
                   f"{(r.stdout or r.stderr).decode('utf-8', 'replace').strip()[:200]}")
    return out


# ------------------------------------------------------------------------------------------------ main

def run(python: str, work: Path, packages: Path | None, inherit_pythonpath: bool, no_site: bool = False) -> list[str]:
    """All steps. Returns the problems found (empty = PASS)."""
    problems: list[str] = []
    flags = ["-S"] if no_site else []
    plugin, deps, data = work / "plugin-copy", work / "deps", work / "data"
    for p in (plugin, deps, data):
        if p.exists():
            shutil.rmtree(p)
        p.mkdir(parents=True)

    say(f"[1/7] copying the plugin as a marketplace install gets it, into {plugin} ...")
    n, how = copy_plugin(ROOT, plugin)
    say(f"      {n} files ({how})")
    manifest = json.loads((plugin / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    server_cfg = manifest["mcpServers"]["twincat-visu"]
    args = [a.replace("${CLAUDE_PLUGIN_ROOT}", str(plugin)) for a in server_cfg["args"]]
    say(f"      plugin {manifest.get('version')}: command '{server_cfg['command']}' -> {python}, args {args}")

    env = child_env(deps, data, inherit_pythonpath)
    if inherit_pythonpath:
        first = "dependencies from PYTHONPATH as given (not a first start)"
    elif no_site:
        first = ("python -S: its own site-packages left out, as on a PC whose Python has no mcp; EMPTY dependency folder: "
                 "the launcher must install mcp and pydantic now (needs internet, about a minute)")
    else:
        first = "EMPTY dependency folder: the launcher installs mcp and pydantic if this Python cannot import them"
    say(f"[2/7] starting launch.py with {python} {' '.join(flags)}; {first}".replace("  ", " "))
    t0 = time.monotonic()
    server = Server([python, *flags, *args], env)
    try:
        say("[3/7] MCP handshake (initialize) ...")
        init = handshake(server, FIRST_START_TIMEOUT)
        info = init.get("serverInfo", {})
        say(f"      server '{info.get('name')}' {info.get('version', '')}, protocol {init.get('protocolVersion')}, "
            f"first answer after {time.monotonic() - t0:.0f} s")
        if any("first start: installing" in x for x in server.stderr):
            say(f"      dependencies: installed now into {deps} (a real first start)")
        elif not inherit_pythonpath:
            say("      dependencies: NOT installed, this Python imports them itself (the install path was not tried; "
                "--no-site tries it):")
            for line in import_origin(python, env, flags):
                say("        " + line)
        say("[4/7] tools/list ...")
        tools = server.request("tools/list", {}, CALL_TIMEOUT).get("tools", [])
        names = sorted(t.get("name", "") for t in tools)
        say(f"      {len(names)} tools: {', '.join(names)}")
        if not names:
            problems.append("tools/list returned no tools")
        say("[5/7] te2000_schema_status on the empty data folder ...")
        err, text = server.call("te2000_schema_status", {})
        say(f"      {'error (expected: nothing ingested yet)' if err else 'answer'}: {text.splitlines()[0][:160] if text else '(empty)'}")
        if not text:
            problems.append("te2000_schema_status gave no text")
        if packages is not None:
            say(f"      te2000_schema_ingest {packages} ...")
            err, text = server.call("te2000_schema_ingest", {"folders": [str(packages)]})
            say(f"      {'ERROR' if err else 'ok'}: {text.splitlines()[0][:200] if text else '(empty)'}")
            if err:
                problems.append(f"te2000_schema_ingest failed: {text[:300]}")
            err, text = server.call("te2000_schema_status", {})
            say(f"      te2000_schema_status: {text.splitlines()[0][:200] if text else '(empty)'}")
            if err:
                problems.append(f"te2000_schema_status after the ingest failed: {text[:300]}")
    except Failed as e:
        problems.append(str(e))
    finally:
        code = server.stop()
        say(f"      server stopped (exit {code})")
    if problems:
        tail = [x for x in server.stderr if x.strip()][-15:]
        if tail:
            problems.append("last lines the launcher / server wrote to stderr:\n        " + "\n        ".join(tail))
        if not inherit_pythonpath:
            say("[7/7] pywin32 probe after the failed start (review item 19) ...")
            for line in pywin32_probe(python, deps, flags):
                say("      " + line)
        return problems

    say("[6/7] second start with the filled dependency folder (must not install again) ...")
    t0 = time.monotonic()
    server = Server([python, *flags, *args], env)
    try:
        handshake(server, CALL_TIMEOUT)
        say(f"      handshake after {time.monotonic() - t0:.1f} s")
    except Failed as e:
        problems.append(f"second start: {e}")
    finally:
        server.stop()
    if any("first start: installing" in x for x in server.stderr):
        problems.append("the second start installed the dependencies again")

    say("[7/7] pywin32 probe (review item 19: does the launcher need site.addsitedir?) ...")
    if inherit_pythonpath:
        say("      not a first start (--inherit-pythonpath): the dependency folder is empty, nothing to probe")
    else:
        for line in pywin32_probe(python, deps, flags):
            say("      " + line)
    return problems


def main(argv: list[str]) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="plugin_smoke", description="Plugin first start as Claude Code does it, then an MCP handshake.")
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--packages", default=None)
    ap.add_argument("--keep", default=None)
    ap.add_argument("--inherit-pythonpath", action="store_true")
    ap.add_argument("--no-site", action="store_true")
    a = ap.parse_args(argv)
    packages = Path(a.packages).resolve() if a.packages else None
    if packages is not None and not packages.is_dir():
        say(f"PLUGIN SMOKE: FAIL\n  - --packages {packages} is not a folder")
        return 1
    if a.keep:
        work = Path(a.keep).resolve()
        work.mkdir(parents=True, exist_ok=True)
        problems = run(a.python, work, packages, a.inherit_pythonpath, a.no_site)
    else:
        with tempfile.TemporaryDirectory(prefix="twincat-visu-plugin-", ignore_cleanup_errors=True) as tmp:
            problems = run(a.python, Path(tmp), packages, a.inherit_pythonpath, a.no_site)
    if problems:
        say("PLUGIN SMOKE: FAIL")
        for p in problems:
            say(f"  - {p}")
        return 1
    say("PLUGIN SMOKE: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
