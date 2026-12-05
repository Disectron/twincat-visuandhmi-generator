#!/usr/bin/env python3
"""Discovery sweep: find public GitHub repos with TE2000 / TF1800 visualisation code.

Adaptive size banding: code search returns at most 1000 hits per query, so a query whose
total exceeds 1000 is split by file-size range until each slice fits (or cannot be split).
Progress is saved after every slice, so a re-run resumes.

Output: <out>/discovery.json  {repo: {"kinds": {kind: hits}, "paths": [sample paths]}}
"""
from __future__ import annotations
import json, os, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime
from pathlib import Path

API = "https://api.github.com"
PAUSE = 6.6
MAX_SIZE = 400_000   # GitHub code search does not index files above ~384 KB

# (kind, query, adaptive?)
QUERIES = [
    ("content",      "data-tchmi-type extension:content", True),
    ("view",         "data-tchmi-type extension:view", True),
    ("usercontrol",  "data-tchmi-type extension:usercontrol", True),
    ("partial",      "data-tchmi-type extension:partial", False),
    ("hmiproj",      "Project extension:hmiproj", True),
    ("tchmiproj",    "Project extension:tchmiproj", False),
    ("fwcontrol_js", "TcHmi registerEx extension:js", True),
    ("fwcontrol_ts", "TcHmi registerEx extension:ts", True),
    ("3d_babylon",   "TcHmi BABYLON", False),
    ("3d_three",     "TcHmi THREE.WebGLRenderer", False),
    ("tf1800_tcvis", "TcPlcObject extension:TcVIS", True),
    ("tf1800_vismgr", "TcPlcObject extension:TcVMO", True),
    ("webvisu_cfg",  "WebVisu TcPlcObject", False),
    ("te2000_theme", "TcHmi extension:theme", True),
]

def log(m): print(f"[{datetime.now():%H:%M:%S}] {m}", file=sys.stderr, flush=True)

def get(token, params):
    url = API + "/search/code?" + urllib.parse.urlencode(params)
    while True:
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}",
              "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "te2000-discover/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                d = json.loads(r.read().decode()); time.sleep(PAUSE); return d
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            if e.code == 422:
                log(f"  422 for {params['q']!r}: {body[:120]}"); time.sleep(PAUSE); return None
            if e.code in (403, 429):
                ra, rs = e.headers.get("Retry-After"), e.headers.get("X-RateLimit-Reset")
                wait = int(ra) if ra else (max(int(rs) - int(time.time()), 0) + 3 if rs else 60)
                wait = min(max(wait, 5), 900); log(f"  rate limited, sleeping {wait}s"); time.sleep(wait); continue
            log(f"  HTTP {e.code}: {body[:200]}"); time.sleep(30)
        except Exception as e:  # network blip
            log(f"  network error {e!r}, retrying in 20s"); time.sleep(20)

def main():
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or sys.exit("no token")
    state_p = out / "discovery_state.json"
    state = json.loads(state_p.read_text()) if state_p.exists() else {"done": [], "repos": {}, "slices": []}
    repos = state["repos"]

    def record(kind, items):
        for it in items:
            full = it["repository"]["full_name"]
            e = repos.setdefault(full, {"kinds": {}, "paths": [], "seen": []})
            key = it.get("sha", "") + it["path"]
            if key in e["seen"]:
                continue
            e["seen"].append(key)
            e["kinds"][kind] = e["kinds"].get(kind, 0) + 1
            if len(e["paths"]) < 8:
                e["paths"].append(it["path"])

    def page_all(kind, q):
        got = 0
        for page in range(1, 11):
            d = get(token, {"q": q, "per_page": 100, "page": page})
            if not d: break
            items = d.get("items", []); record(kind, items); got += len(items)
            if len(items) < 100 or page * 100 >= min(d.get("total_count", 0), 1000): break
        return got

    def sweep(kind, base, lo, hi, depth=0):
        q = f"{base} size:{lo}..{hi}"
        if q in state["done"]:
            return
        d = get(token, {"q": q, "per_page": 100, "page": 1})
        total = d.get("total_count", 0) if d else 0
        if total > 1000 and hi - lo > 200:
            mid = (lo + hi) // 2
            log(f"  split {kind} size {lo}..{hi} (total {total})")
            sweep(kind, base, lo, mid, depth + 1); sweep(kind, base, mid + 1, hi, depth + 1)
        else:
            got = 0
            if d:
                items = d.get("items", []); record(kind, items); got = len(items)
                if len(items) == 100 and total > 100:
                    for page in range(2, 11):
                        d2 = get(token, {"q": q, "per_page": 100, "page": page})
                        if not d2: break
                        it2 = d2.get("items", []); record(kind, it2); got += len(it2)
                        if len(it2) < 100: break
            state["slices"].append({"kind": kind, "q": q, "total": total, "got": got, "capped": total > 1000})
            log(f"  {kind} size {lo}..{hi}: total {total}, got {got}, repos so far {len(repos)}")
        state["done"].append(q); state_p.write_text(json.dumps(state))

    for kind, base, adaptive in QUERIES:
        log(f"== {kind}: {base!r}")
        if adaptive:
            sweep(kind, base, 0, MAX_SIZE)
        elif base not in state["done"]:
            got = page_all(kind, base)
            state["slices"].append({"kind": kind, "q": base, "got": got}); state["done"].append(base)
            state_p.write_text(json.dumps(state)); log(f"  {kind}: got {got}, repos so far {len(repos)}")

    final = {k: {"kinds": v["kinds"], "paths": v["paths"]} for k, v in sorted(repos.items())}
    (out / "discovery.json").write_text(json.dumps(final, indent=1))
    log(f"DISCOVERY DONE: {len(final)} repos")

if __name__ == "__main__":
    main()
