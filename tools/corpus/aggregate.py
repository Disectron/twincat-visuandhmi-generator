#!/usr/bin/env python3
"""Aggregate work/repos.json into: repo_list.csv/.md (enriched), corpus_summary.json, findings.md (style + bindings + versions)."""
import csv, json, sys
from collections import Counter, defaultdict
from pathlib import Path
work = Path(sys.argv[1] if len(sys.argv) > 1 else "work")
R = json.loads((work / "repos.json").read_text())
ok = {k: v for k, v in R.items() if v.get("clone") == "ok"}

def short(t): return t.rsplit(".", 1)[-1]
def te_pages(v): fc = v.get("file_counts", {}); return sum(fc.get(e, 0) for e in (".content", ".view", ".usercontrol", ".partial"))
import importlib.util as _u
_spec = _u.spec_from_file_location("an", Path(__file__).with_name("analyze.py")); _an = _u.module_from_spec(_spec); _spec.loader.exec_module(_an)
def versions(v): return sorted({_an.derive_version(p["markers"]) for p in v.get("projects", []) if p["file"].lower().endswith((".hmiproj", ".tchmiproj", ".hmiextproj", "packages.config"))} - ({"unknown"} if any(_an.derive_version(p["markers"]) != "unknown" for p in v.get("projects", [])) else set()))
def _old_versions(v): return sorted({p["version"] for p in v.get("projects", []) if p["file"].lower().endswith((".hmiproj", ".tchmiproj", "packages.config"))})

rows = []
for full, v in R.items():
    fc = v.get("file_counts", {}); tp = te_pages(v); tv = fc.get(".tcvis", 0)
    cat = "TE2000+TF1800" if tp and tv else "TE2000" if tp or v.get("framework_control_count") else "TF1800" if tv or fc.get(".tcvmo") else "none-found"
    st = v.get("style", {})
    rows.append({"repo": full, "url": f"https://github.com/{full}", "category": cat, "clone": v.get("clone"),
        "license": v.get("license_file", ""), "last_commit": v.get("commit_date", ""), "te2000_version": " ".join(versions(v)),
        "te2000_pages": tp, "control_types": len(v.get("control_types", {})), "live_bindings": v.get("live_bindings", 0),
        "framework_controls": v.get("framework_control_count", 0), "themes_css": fc.get(".theme", 0) + fc.get(".css", 0),
        "stacked_box_shadows": st.get("stacked_box_candidates", 0), "tcvis": tv, "tcvis_element_types": len(v.get("tcvis_element_types", {})),
        "3d": "yes" if (v.get("code_3d") or v.get("assets_3d_count")) else "", "server_extensions": ";".join(v.get("server_extensions", []))})
rows.sort(key=lambda r: (r["category"], -(r["te2000_pages"] + r["tcvis"]), r["repo"].lower()))
with open(work / "repo_list.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
md = ["# TwinCAT HMI repos on GitHub", "", f"{len(R)} repos checked, {len(ok)} cloned. Counts are parsed from the cloned files.", ""]
for cat in ("TE2000", "TE2000+TF1800", "TF1800", "none-found"):
    sel = [r for r in rows if r["category"] == cat]
    if not sel: continue
    md += [f"## {cat} ({len(sel)})", "", "| Repo | Licence | Last commit | TE2000 ver | Pages | Live bindings | .TcVIS | 3D |", "|---|---|---|---|---:|---:|---:|---|"]
    md += [f"| [{r['repo']}]({r['url']}) | {r['license']} | {r['last_commit']} | {r['te2000_version']} | {r['te2000_pages']} | {r['live_bindings']} | {r['tcvis']} | {r['3d']} |" for r in sel]
    md.append("")
(work / "repo_list.md").write_text("\n".join(md), encoding="utf-8")

# ---- aggregates
A = defaultdict(Counter); S = defaultdict(list)
def add_samples(key, items, n=4):
    for it in items:
        if len(S[key]) < n and it not in S[key]: S[key].append(it)
def is_twincat(v):
    fc = v.get("file_counts", {})
    return bool(te_pages(v) or fc.get(".tcvis") or fc.get(".tcvmo") or v.get("framework_control_count"))
for full, v in ok.items():
    if not is_twincat(v): continue
    if te_pages(v):
        for vv in versions(v) or ["unknown"]: A["te_version_repos"][vv] += 1
    A["license"][v.get("license_file", "NONE")] += 1
    for t, n in v.get("control_types", {}).items(): A["control_types"][t] += n; A["control_type_repos"][t] += 1
    for m, n in v.get("binding_markers", {}).items(): A["binding_markers"][m] += n
    add_samples("binding", [{**b, "repo": full} for b in v.get("binding_samples", [])[:2]], 12)
    for o, n in v.get("script_object_types", {}).items(): A["script_object_types"][o] += n
    st = v.get("style", {})
    for k, n in st.get("attrs", {}).items(): A["style_attrs"][k] += n; A["style_attr_repos"][k] += 1
    for k, smp in st.get("attr_samples", {}).items(): add_samples("attr:" + k, smp, 3)
    for k, n in st.get("scripts", {}).items(): A["style_scripts"][k] += n; A["style_script_repos"][k] += 1
    for k, smp in st.get("script_samples", {}).items(): add_samples("script:" + k, [{**x, "repo": full} for x in smp], 2)
    if st.get("stacked_box_candidates"): A["stacked"]["repos"] += 1; A["stacked"]["candidates"] += st["stacked_box_candidates"]
    add_samples("stacked", [{**x, "repo": full} for x in st.get("stacked_samples", [])[:2]], 10)
    for k, n in st.get("css", {}).items(): A["css"][k] += n; A["css_repos"][k] += 1
    for k, smp in st.get("css_samples", {}).items(): add_samples("css:" + k, [{**x, "repo": full} for x in smp[:1]], 3)
    for k, n in v.get("tcvis_element_types", {}).items(): A["tcvis_types"][k] += n; A["tcvis_type_repos"][k] += 1
    for k, n in v.get("tcvis_style_color_names", {}).items(): A["tcvis_style_colors"][k] += n
    for k, n in v.get("tcvis_background", {}).items(): A["tcvis_bg"][k] += n
    for k, n in v.get("tcvmo_props", {}).items():
        if k.startswith("_has_"): A["tcvmo_flags"][k[5:]] += 1
    if (v.get("code_3d") or v.get("assets_3d_count")) and (te_pages(v) or v.get("file_counts", {}).get(".tcvis") or v.get("framework_control_count")):
        add_samples("3d", [{"repo": full, "code": v.get("code_3d", [])[:3], "assets": v.get("assets_3d", [])[:3]}], 200)
    for fw in v.get("framework_controls", []): A["fw_controls"][fw["name"]] += 1
    for e in v.get("server_extensions", []): A["server_extensions"][e] += 1
summary = {k: dict(c.most_common()) for k, c in A.items()}; summary["samples"] = S
(work / "corpus_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")

def table(title, c, n=30, repos=None):
    out = [f"### {title}", "", "| Item | Uses | Repos |" if repos else "| Item | Count |", "|---|---:|---:|" if repos else "|---|---:|"]
    for k, x in c.most_common(n):
        out.append(f"| `{k}` | {x} | {repos[k]} |" if repos else f"| `{k}` | {x} |")
    return out + [""]
cats = Counter(r["category"] for r in rows)
F = ["# TwinCAT HMI corpus findings", "", f"Repos: {len(R)} checked, {len(ok)} cloned; categories {dict(cats)}.",
     "Facts parsed from files at each repo's latest commit; nothing here is verified in a Designer.",
     "Aggregates below exclude the 'none-found' repos (search noise with no TwinCAT HMI files).", ""]
F += ["## Versions and licences", ""] + table("TE2000 version per repo (from .hmiproj)", A["te_version_repos"]) + table("Licence file", A["license"])
F += ["## Bindings (L10 evidence)", ""] + table("Binding markers in attributes/scripts", A["binding_markers"])
F += ["Samples:", ""] + [f"- `{b['type'].rsplit('.',1)[-1]}`.{b['attr']} = `{b['value'][:160]}` ({b['repo']})" for b in S["binding"]] + [""]
F += table("Script-block objectType", A["script_object_types"])
F += ["## TE2000 controls", ""] + table("Control types (uses / repos)", A["control_types"], 50, A["control_type_repos"])
F += ["## TE2000 style", ""] + table("Style attributes on controls", A["style_attrs"], 50, A["style_attr_repos"])
F += table("Style script blocks (target :: JSON shape)", A["style_scripts"], 40, A["style_script_repos"])
F += ["Samples of style script blocks:", ""]
for k in list(A["style_scripts"])[:0] or [k for k, _ in A["style_scripts"].most_common(25)]:
    for x in S.get("script:" + k, [])[:1]: F.append(f"- **{k}** on {x['type']}: `{x['json'][:220]}` ({x['repo']})")
F += ["", f"### Stacked-box shadow candidates: {A['stacked']['candidates']} in {A['stacked']['repos']} repos", "",
      "Two boxes of about the same size, the earlier one (behind) offset by 1-12 px. Candidates, not confirmed shadows.", ""]
F += [f"- {x['repo']} {x['file']}: `{x['behind']}` ({x['behind_type']}) behind `{x['front']}`, offset {x['offset']}, colours {x['behind_colors']}" for x in S["stacked"]] + [""]
F += table("Theme / CSS properties", A["css"], 20, A["css_repos"])
for k, _ in A["css"].most_common(8):
    for x in S.get("css:" + k, [])[:1]: F.append(f"- **{k}**: `{x['snippet'][:180]}` ({x['repo']})")
F += ["", "## TF1800 (PLC HMI / WebVisu)", ""] + table("Element types (.TcVIS)", A["tcvis_types"], 40, A["tcvis_type_repos"])
F += table("Style colour names used", A["tcvis_style_colors"], 30) + table("Background settings", A["tcvis_bg"]) + table("Visualisation manager flags (repos)", A["tcvmo_flags"])
F += ["## 3D evidence (TwinCAT HMI repos only)", ""] + [f"- {x['repo']}: code {x['code']} assets {x['assets']}" for x in S["3d"]] + [""]
F += table("Framework controls (description.json names)", A["fw_controls"], 30) + table("Server extensions (folder names only)", A["server_extensions"], 30)
(work / "findings.md").write_text("\n".join(F), encoding="utf-8")
print("rows", len(rows), dict(cats))
