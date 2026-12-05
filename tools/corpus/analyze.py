#!/usr/bin/env python3
"""Clone (blob-less, selective checkout) and parse every discovered TwinCAT HMI repo. Facts only.

No GitHub REST API calls (blocked in some environments): licence is read from the repo's own
LICENSE/COPYING file. Server/ folders are never checked out.

Per repo: HMI projects + version markers, page counts, control-type histogram, live-binding samples,
script-block object types, framework controls, 3D evidence, TF1800 .TcVIS element/property counts,
and a STYLE section (backgrounds, gradients, borders, radius, shadows, opacity, fonts, stacked-box
shadow candidates, theme/CSS properties).
Usage: python analyze.py <workdir> [--workers N] [--limit N]
"""
from __future__ import annotations
import json, os, re, shutil, subprocess, sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

KEEP_EXT = {".content", ".view", ".usercontrol", ".partial", ".hmiproj", ".tchmiproj", ".hmipkgs",
            ".tcvis", ".tcvmo", ".theme", ".css", ".json", ".js", ".ts", ".config", ".hmiextproj", ".hmifwctrlproj"}
PAGE_EXT = {".content", ".view", ".usercontrol", ".partial"}
SKIP_DIR = {"server", "node_modules", "bin", "obj", ".vs", "packages", ".git", "_private"}
LICENSE_RE = re.compile(r"^(licen[cs]e|copying)(\.(md|txt|rst))?$", re.I)
MAX_FILE = 800_000
LIVE = re.compile(r"%([a-zA-Z]+)%(.*?)%/\1%", re.S)
ASSET3D = re.compile(r"\.(gltf|glb|stl|obj|fbx|babylon|3mf|dae)$", re.I)
STYLE_KEY = re.compile(r"(color|background|gradient|shadow|radius|border|opacity|font|stroke|fill|image|transform|class-names|padding|theme|blur|glow)", re.I)
CSS_PROPS = ("box-shadow", "text-shadow", "border-radius", "linear-gradient", "radial-gradient", "opacity",
             "backdrop-filter", "filter", "transition", "animation", "transform", "background-image", "rgba(")
NUM = re.compile(r"-?\d+(\.\d+)?$")

def log(m): print(f"[{datetime.now():%H:%M:%S}] {m}", file=sys.stderr, flush=True)

def clip(s, n=240): s = " ".join(str(s).split()); return s if len(s) <= n else s[:n] + "..."

class Page(HTMLParser):
    """Collects controls with geometry, attributes and script blocks."""
    def __init__(s):
        super().__init__(convert_charrefs=True)
        s.ctrls, s.stack, s.cur = [], [], None
    def handle_starttag(s, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "div":
            c = {"a": a, "scripts": {}} if "data-tchmi-type" in a else None
            if c: s.ctrls.append(c)
            s.stack.append(c)
        elif tag == "script":
            owner = next((c for c in reversed(s.stack) if c), None)
            s.cur = [owner, a.get("data-tchmi-target-attribute", ""), ""]
    def handle_endtag(s, tag):
        if tag == "div" and s.stack: s.stack.pop()
        elif tag == "script" and s.cur:
            o, t, body = s.cur
            if o is not None and t: o["scripts"][t] = body
            s.cur = None
    def handle_data(s, d):
        if s.cur: s.cur[2] += d

def num(v):
    try: return float(v) if v is not None and NUM.match(v.strip()) else None
    except Exception: return None

def geom(c):
    a = c["a"]; g = [num(a.get(f"data-tchmi-{k}")) for k in ("left", "top", "width", "height")]
    return None if None in g else g

def analyze_page(text, rel, acc):
    p = Page()
    try: p.feed(text); p.close()
    except Exception: acc["counts"]["parse_error"] += 1; return
    for c in p.ctrls:
        t = c["a"]["data-tchmi-type"]; acc["types"][t] += 1
        for k, v in c["a"].items():
            for m in LIVE.finditer(v):
                acc["n_live"] += 1; acc["markers"][m.group(1)] += 1
                if len(acc["binds"]) < 8: acc["binds"].append({"type": t, "attr": k, "value": clip(v), "file": rel})
            if k.startswith("data-tchmi-") and STYLE_KEY.search(k):
                acc["style_attrs"][k] += 1
                if len(acc["style_attr_samples"].setdefault(k, [])) < 4 and clip(v, 120) not in acc["style_attr_samples"][k]:
                    acc["style_attr_samples"][k].append(clip(v, 120))
        for tgt, body in c["scripts"].items():
            acc["targets"][tgt] += 1
            for m in re.finditer(r'"objectType"\s*:\s*"([^"]+)"', body): acc["objs"][m.group(1)] += 1
            for m in LIVE.finditer(body): acc["n_live"] += 1; acc["markers"][m.group(1)] += 1
            if STYLE_KEY.search(tgt):
                try: j = json.loads(body.strip() or "null")
                except Exception: j = None
                shape = ",".join(sorted(j.keys())) if isinstance(j, dict) else type(j).__name__
                if isinstance(j, list) and j and isinstance(j[0], dict): shape = "list[" + ",".join(sorted(j[0].keys())) + "]"
                key = f"{tgt} :: {shape}"; acc["style_scripts"][key] += 1
                if len(acc["style_script_samples"].setdefault(key, [])) < 3:
                    acc["style_script_samples"][key].append({"type": t.rsplit(".", 1)[-1], "json": clip(body, 300), "file": rel})
    # stacked-box shadow candidates: an earlier (behind) box with ~same size offset by 1..12 px
    boxes = [(i, c, geom(c)) for i, c in enumerate(p.ctrls[1:], 1)]
    boxes = [b for b in boxes if b[2] and b[2][2] >= 20 and b[2][3] >= 20]
    for x in range(len(boxes)):
        i, ci, gi = boxes[x]
        for y in range(x + 1, min(x + 6, len(boxes))):
            j, cj, gj = boxes[y]
            dx, dy = gj[0] - gi[0], gj[1] - gi[1]; dw, dh = abs(gj[2] - gi[2]), abs(gj[3] - gi[3])
            if dw <= 4 and dh <= 4 and (dx, dy) != (0, 0) and abs(dx) <= 12 and abs(dy) <= 12 and (dx or dy):
                acc["stacked"] += 1
                if len(acc["stacked_samples"]) < 6:
                    acc["stacked_samples"].append({"file": rel, "behind": ci["a"].get("id"), "front": cj["a"].get("id"),
                        "behind_type": ci["a"]["data-tchmi-type"].rsplit(".", 1)[-1], "offset": [-dx, -dy],
                        "behind_colors": {k: clip(v, 80) for k, v in ci["scripts"].items() if "color" in k}})
                break

def version_markers(txt):
    out = {}
    for tag in ("TcHmiCreatorVersion", "HmiInitial", "HmiRecent", "HmiFrameworkVersion", "HmiVersion"):
        m = re.search(rf"<{tag}>([^<]*)</{tag}>", txt)
        if m: out[tag] = m.group(1).strip()
    pk = {}
    for m in re.finditer(r'<PackageReference\s+Include="([^"]+)"(?:\s+Version="([^"]*)")?', txt): pk[m.group(1)] = (m.group(2) or "").strip()
    for m in re.finditer(r'<package\s+id="([^"]+)"\s+version="([^"]+)"', txt): pk[m.group(1)] = m.group(2)
    if pk: out["packages"] = pk
    return out

def derive_version(mk):
    for name, v in mk.get("packages", {}).items():
        if name.lower() in ("beckhoff.twincat.hmi.framework", "beckhoff.twincat.hmi.controls"):
            m = re.match(r"(\d+)\.", v)
            if m and int(m.group(1)) >= 10: return f"1.{m.group(1)}"
    for key in ("HmiRecent", "HmiInitial"):
        v = mk.get(key, "")
        m = re.match(r"1\.(\d+)\.", v)
        if m: return f"1.{m.group(1)}"
        m = re.match(r"(1[0-9])\.\d+", v)          # newer scheme: 14.3.765.1 == 1.14
        if m: return f"1.{m.group(1)}"
    m = re.search(r"1\.(\d+)\]", mk.get("TcHmiCreatorVersion", ""))
    return f"<=1.{m.group(1)}" if m else "unknown"

def detect_license(text):
    t = text[:3000].lower()
    for key, name in (("mit license", "MIT"), ("permission is hereby granted, free of charge", "MIT"), ("apache license", "Apache-2.0"),
                      ("gnu general public license", "GPL"), ("gnu lesser general public", "LGPL"), ("mozilla public license", "MPL-2.0"),
                      ("bsd 3-clause", "BSD-3-Clause"), ("redistribution and use in source and binary forms", "BSD"),
                      ("unlicense", "Unlicense"), ("creative commons", "CC"), ("0bsd", "0BSD")):
        if key in t: return name
    return "OTHER"

def git(args, cwd=None, timeout=300, inp=None):
    env = dict(os.environ, GIT_LFS_SKIP_SMUDGE="1", GIT_TERMINAL_PROMPT="0")
    return subprocess.run(["git"] + args, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env, input=inp)

def analyze(full, dest):
    r = {"url": f"https://github.com/{full}", "clone": "ok"}
    if dest.exists(): shutil.rmtree(dest, ignore_errors=True)
    c = git(["clone", "--depth", "1"] + ([] if os.environ.get("FULL_CLONE") else ["--filter=blob:none"]) + ["--no-checkout", "-q", f"https://github.com/{full}.git", str(dest)], timeout=600)
    if c.returncode != 0:
        return {**r, "clone": "failed", "error": c.stderr.strip()[-200:]}
    r["commit"] = git(["rev-parse", "HEAD"], cwd=dest).stdout.strip()
    r["commit_date"] = git(["log", "-1", "--format=%cs"], cwd=dest).stdout.strip()
    tree = [t for t in git(["ls-tree", "-r", "--name-only", "-z", "HEAD"], cwd=dest).stdout.split("\0") if t]
    r["tree_files"] = len(tree)
    want, ext_dirs, assets3d, server = [], set(), [], set()
    for t in tree:
        parts = t.split("/"); low = [p.lower() for p in parts]
        if "server" in low[:-1]:
            i = low.index("server"); server.add("/".join(parts[:i + 1]))
            if len(parts) > i + 2 and low[i + 1] == "extensions": ext_dirs.add(parts[i + 2])
            continue
        if ASSET3D.search(t): assets3d.append(t)
        if len(parts) == 1 and LICENSE_RE.match(parts[0]): want.append(t); continue
        if set(low[:-1]) & SKIP_DIR: continue
        ext = os.path.splitext(low[-1])[1]
        if ext in KEEP_EXT and not low[-1].endswith(".min.js"): want.append(t)
    r.update({"server_dirs": len(server), "server_extensions": sorted(ext_dirs), "assets_3d": assets3d[:25], "assets_3d_count": len(assets3d)})
    for i in range(0, len(want), 400):
        git(["checkout", "HEAD", "--pathspec-from-file=-", "--pathspec-file-nul"], cwd=dest, timeout=900, inp="\0".join(want[i:i + 400]))
    shutil.rmtree(dest / ".git", ignore_errors=True)
    acc = {"counts": Counter(), "types": Counter(), "markers": Counter(), "targets": Counter(), "objs": Counter(), "binds": [], "n_live": 0,
           "style_attrs": Counter(), "style_attr_samples": {}, "style_scripts": Counter(), "style_script_samples": {}, "stacked": 0, "stacked_samples": []}
    projects, fw, code3d, lic = [], [], [], "NONE"
    vis_elems, vis_props, vis_prop_samples, vmo = Counter(), Counter(), {}, Counter()
    vis_types, vis_names, vis_style_names, vis_bg = Counter(), Counter(), Counter(), Counter()
    css = Counter(); css_samples = {}
    for f in dest.rglob("*"):
        if not f.is_file(): continue
        rel = str(f.relative_to(dest)); ext = f.suffix.lower()
        try:
            if f.stat().st_size > MAX_FILE: f.unlink(); acc["counts"]["skipped_large"] += 1; continue
            text = f.read_text(encoding="utf-8-sig", errors="replace")
        except OSError: continue
        if f.parent == dest and LICENSE_RE.match(f.name): lic = detect_license(text); continue
        if ext in PAGE_EXT:
            acc["counts"][ext] += 1; analyze_page(text, rel, acc)
        elif ext in (".hmiproj", ".tchmiproj", ".hmiextproj", ".hmifwctrlproj") or f.name.lower() == "packages.config":
            mk = version_markers(text); projects.append({"file": rel, "version": derive_version(mk), "markers": mk})
        elif ext == ".tcvis":
            acc["counts"][".tcvis"] += 1
            for m in re.finditer(r'<o[^>]*\bt="([^"]+)"', text): vis_elems[m.group(1)] += 1
            for m in re.finditer(r'<v\s+n="([^"]+)"[^>]*>([^<]{0,120})</v>', text):
                n = m.group(1); vis_props[n] += 1
                if STYLE_KEY.search(n) and len(vis_prop_samples.setdefault(n, [])) < 3 and m.group(2).strip() not in vis_prop_samples[n]:
                    vis_prop_samples[n].append(m.group(2).strip())
            for m in re.finditer(r'<v n="VisualElementTypeName">"([^"]+)"', text): vis_types[m.group(1)] += 1
            for m in re.finditer(r'<v n="VisualElementName">"([^"]+)"', text): vis_names[m.group(1)] += 1
            for m in re.finditer(r'<v n="CanonicalName">"([^"]+)"', text): vis_style_names[m.group(1)] += 1
            if re.search(r'<v n="BgUseGradient">true', text): vis_bg["gradient"] += 1
            if re.search(r'<v n="BgUseBmp">true', text): vis_bg["bitmap"] += 1
        elif ext == ".tcvmo":
            acc["counts"][".tcvmo"] += 1
            for m in re.finditer(r'<v\s+n="([^"]+)"', text): vmo[m.group(1)] += 1
            for kw in ("WebVisu", "TargetVisu", "VisuStyle", "Style"):
                if kw in text: vmo["_has_" + kw] += 1
        elif ext in (".theme", ".css"):
            acc["counts"][ext] += 1
            for p in CSS_PROPS:
                n = text.count(p)
                if n:
                    css[p] += n
                    if len(css_samples.setdefault(p, [])) < 3:
                        i = text.find(p); css_samples[p].append({"file": rel, "snippet": clip(text[max(0, i - 60):i + 140], 200)})
        elif ext == ".json" and f.name.lower() == "description.json" and ('"apiVersion"' in text or "TcHmi" in text):
            m = re.search(r'"name"\s*:\s*"([^"]+)"', text); fw.append({"file": rel, "name": m.group(1) if m else ""})
        elif ext in (".js", ".ts"):
            if re.search(r"\bBABYLON\.|new THREE\.|from ['\"]three['\"]|WebGLRenderer|from ['\"]@babylonjs", text): code3d.append(rel)
    r.update({"license_file": lic, "file_counts": dict(acc["counts"]), "control_types": dict(acc["types"].most_common()),
              "live_bindings": acc["n_live"], "binding_markers": dict(acc["markers"]), "binding_samples": acc["binds"],
              "script_targets": dict(acc["targets"].most_common(50)), "script_object_types": dict(acc["objs"].most_common()),
              "projects": projects, "framework_controls": fw[:40], "framework_control_count": len(fw), "code_3d": code3d[:15],
              "tcvis_elements": dict(vis_elems.most_common(60)), "tcvis_element_types": dict(vis_types.most_common()),
              "tcvis_element_names": dict(vis_names.most_common()), "tcvis_style_color_names": dict(vis_style_names.most_common()),
              "tcvis_background": dict(vis_bg), "tcvis_props_top": dict(vis_props.most_common(80)),
              "tcvis_style_samples": vis_prop_samples, "tcvmo_props": dict(vmo.most_common(40)),
              "style": {"attrs": dict(acc["style_attrs"].most_common(60)), "attr_samples": acc["style_attr_samples"],
                        "scripts": dict(acc["style_scripts"].most_common(60)), "script_samples": acc["style_script_samples"],
                        "stacked_box_candidates": acc["stacked"], "stacked_samples": acc["stacked_samples"],
                        "css": dict(css), "css_samples": css_samples}})
    return r

def main():
    work = Path(sys.argv[1]); args = sys.argv[2:]
    workers = int(args[args.index("--workers") + 1]) if "--workers" in args else 6
    limit = int(args[args.index("--limit") + 1]) if "--limit" in args else 0
    disc = json.loads((work / "discovery.json").read_text())
    out_p = work / "repos.json"; res = json.loads(out_p.read_text()) if out_p.exists() else {}
    res = {k: v for k, v in res.items() if v.get("clone") == "ok" or v.get("clone") == "failed"}
    corpus = work / "corpus"; corpus.mkdir(exist_ok=True)
    todo = [r for r in disc if r not in res]
    if limit: todo = todo[:limit]
    log(f"{len(disc)} repos discovered, {len(res)} already done, {len(todo)} to process with {workers} workers")
    def job(full):
        try: return full, {"discovery": disc[full], **analyze(full, corpus / full.replace("/", "__"))}
        except subprocess.TimeoutExpired: return full, {"clone": "timeout", "url": f"https://github.com/{full}"}
        except Exception as e: return full, {"clone": "error", "error": repr(e)[:200], "url": f"https://github.com/{full}"}
    done = 0; st = Counter()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for fu in as_completed([ex.submit(job, f) for f in todo]):
            full, r = fu.result(); res[full] = r; done += 1; st[r.get("clone")] += 1
            if done % 10 == 0 or done == len(todo):
                tmp = out_p.with_suffix(".tmp"); tmp.write_text(json.dumps(res)); os.replace(tmp, out_p)
                log(f"  {done}/{len(todo)} [{'#' * (30 * done // max(len(todo),1)):<30}] status {dict(st)} last {full}")
    tmp = out_p.with_suffix(".tmp"); tmp.write_text(json.dumps(res, indent=1)); os.replace(tmp, out_p)
    log("ANALYZE DONE")

if __name__ == "__main__":
    main()
