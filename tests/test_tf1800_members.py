"""tf1800/members.py: member ids as CRC-32 of the property path, the map, decoding, dictionary, roles, probes."""
import json
import xml.etree.ElementTree as ET
import zlib
from collections import Counter

import pytest

from test_tf1800 import element, member, visu
from twincat_visu_mcp.tf1800 import members as M
from twincat_visu_mcp.tf1800 import tcvis


@pytest.fixture(autouse=True)
def _own_data_dir(env):
    """The user map lives in the data dir: every test gets an empty one of its own."""


# ------------------------------------------------------------------------------------------- member ids

@pytest.mark.parametrize("path,mid", [
    ("m_StaticPosition.iX", 1649127785), ("m_StaticPosition.iY", 357335551), ("m_StaticPosition.iWidth", 2422045748),
    ("m_StaticPosition.iHeight", 2134141914), ("m_StaticPosition.m_iAngle", 3719097617), ("m_References", 363316305),
    ("m_References.iCount", 87295452), ("m_StaticPositionPolygon", 1051212449), ("m_StaticPositionPolygon.iPointCount", 3905702663),
    ("m_StaticPosition.iPointCount", 2567711679), ("Tabs", 3002715997), ("Columns", 1668544811), ("m_Bar", 2233288781),
])
def test_member_id_is_crc32_of_the_path(path, mid):
    """Values read from real .TcVIS files."""
    assert M.member_id(path) == mid == zlib.crc32(path.encode()) & 0xFFFFFFFF


def test_member_id_uses_utf8():
    assert M.member_id("Füll") == zlib.crc32("Füll".encode("utf-8")) & 0xFFFFFFFF != zlib.crc32("Füll".encode("latin-1")) & 0xFFFFFFFF


# --------------------------------------------------------------------------------------------- prefixes

@pytest.mark.parametrize("leaf,kinds", [
    ("m_bShowFrame", {"bool"}), ("xEnabled", {"bool"}), ("m_dwFillColor", {"unsigned", "number", "style_colour"}), ("iX", {"number", "unsigned"}),
    ("m_iAngle", {"number", "unsigned"}), ("udiCount", {"number", "unsigned"}), ("rScaleStart", {"number"}), ("m_sText", {"string"}),
    ("wsTooltip", {"string"}), ("m_eHorizontalAlignment", {"string", "number"}), ("pVariable", {"string", "node", "object", "number", "unsigned"}),
])
def test_prefix_kinds(leaf, kinds):
    assert M.prefix_kinds(leaf) == kinds


@pytest.mark.parametrize("leaf", ["Columns", "Tabs", "width", "m_References", "Text", "m_", "x", "ix"])
def test_names_without_a_known_prefix(leaf):
    assert M.prefix_kinds(leaf) is None


@pytest.mark.parametrize("path,kinds,parents,want", [
    ("m_bShowFrame", {"bool"}, set(), True), ("m_bShowFrame", {"string"}, set(), False), ("m_bShowFrame", {"bool", "number"}, set(), False),
    ("m_StaticPosition.iX", {"number"}, {"m_StaticPosition"}, True), ("m_StaticPosition.iX", {"number"}, set(), False),
    ("m_stX.ttitle", {"string"}, {"m_stX"}, False), ("Clipping.eFillColorVariable", {"string"}, set(), False), ("Columns", {"node"}, set(), False),
    ("m_Colors.dwFrameColor", {"unsigned"}, {"m_Colors"}, True), ("m_Scale.rScaleEnd", {"number"}, {"m_Scale"}, True),
])
def test_plausible(path, kinds, parents, want):
    assert M.plausible(path, kinds, parents) is want


def test_chance_hits():
    assert M.chance_hits(2 ** 32, 1) == 1.0 and M.chance_hits(1_712_172, 1440) == pytest.approx(0.574, abs=0.001)


# ------------------------------------------------------------------------------------------- dictionary

def test_dictionary_search_single_and_dotted():
    ids = {M.member_id("m_bShowFrame"), M.member_id("m_StaticPosition.iX"), M.member_id("m_Colors.dwFillColor"), 12345}
    hits = M.dictionary_search(ids, ["m_bShowFrame", "iX", "dwFillColor", "nothing"], ["m_StaticPosition", "m_Colors"])
    assert hits == {M.member_id("m_bShowFrame"): "m_bShowFrame", M.member_id("m_StaticPosition.iX"): "m_StaticPosition.iX",
                    M.member_id("m_Colors.dwFillColor"): "m_Colors.dwFillColor"}


def test_dictionary_search_prefers_the_single_name():
    ids = {M.member_id("iX")}
    assert M.dictionary_search(ids, ["iX"], ["m_StaticPosition"]) == {M.member_id("iX"): "iX"}


def test_dictionary_search_with_nothing():
    assert M.dictionary_search(set(), ["a"], ["b"]) == {} and M.dictionary_search({1}, [], []) == {}


# --------------------------------------------------------------------------------------------- roles

@pytest.mark.parametrize("values,kinds,role", [
    (["HCENTER", "LEFT"], {"string"}, "text horizontal alignment"), (["VCENTER"], {"string"}, "text vertical alignment"),
    (["NONE", "ELLIPSIS"], {"string"}, "text format (none / ellipsis / line break)"), (["PS_SOLID", "PS_DASH"], {"string"}, "line style"),
    (["BS_SOLID"], {"string"}, "fill attributes"), (["ISOTROPIC", "FIXED"], {"string"}, "scaling type"), (["TOGGLE", "TAP"], {"string"}, "input type (toggle / tap)"),
    (["VISU_ST_RECTANGLE", "VISU_PT_POLYGON"], {"string"}, "shape (rectangle / round rectangle / circle / line ...)"),
    (["Element-Lamp-Lamp1-Red"], {"string"}, "style image of a library element (lamp, switch, meter ...)"),
    (["Arial", "Tahoma"], {"string"}, "font name"),
    (["4278190080", "4294967295", "4294901760"], {"unsigned"}, "a colour (ARGB); which colour needs a probe file"),
    (["4278190080", "4294967295", "4294901760", "Element-Color"], {"unsigned", "style_colour"}, "a colour (ARGB); which colour needs a probe file"),
])
def test_infer_role(values, kinds, role):
    assert M.infer_role(Counter(values), Counter(kinds)) == role


@pytest.mark.parametrize("values,kinds", [
    (["HCENTER", "SOMETHING"], {"string"}), (["NONE"], {"string"}), ([""], {"string"}), (["Arial", "x"], {"string"}),
    (["4278190080", "4294967295"], {"unsigned"}), (["1", "2", "3"], {"unsigned"}), (["4278190080", "4294967295", "4294901760"], {"unsigned", "string"}),
    (["HCENTER"], {"string", "number"}), ([], {"string"}),
])
def test_infer_role_leaves_doubt_alone(values, kinds):
    assert M.infer_role(Counter(values), Counter(kinds)) is None


# --------------------------------------------------------------------------------------------- profile

def parsed(*elements):
    return tcvis.parse_text(visu(list(elements)))


def test_profile_collects_facts_per_id():
    a = element("GenElemInst_1", "VisuFbElemSimple", "R", [member(M.member_id("m_StaticPosition.iX"), "10", "Int16"), member(7, '"HCENTER"')])
    b = element("GenElemInst_2", "VisuFbElemButton", "B", [member(M.member_id("m_StaticPosition.iX"), "20"), member(7, '"LEFT"')])
    p = M.profile([parsed(a, b)])
    x = p[M.member_id("m_StaticPosition.iX")]
    assert x["uses"] == 2 and x["kinds"] == {"number": 2} and x["value_types"] == {"Int16": 1}
    assert set(x["samples"]) == {"10", "20"} and x["element_types"] == {"VisuFbElemSimple": 1, "VisuFbElemButton": 1}
    assert set(p[7]["samples"]) == {"HCENTER", "LEFT"}


# ------------------------------------------------------------------------------------------ type nodes

def node_member(mid, name, children=""):
    return (f'<o><v n="Id">{mid}L</v><o n="Value" t="VisualizationNode"><v n="TypeNodeName">"{name}"</v><v n="TypeNodeIdLong">{mid}L</v>'
            f'<l n="TypeNodeChildren" t="ArrayList">{children}</l></o></o>')


def child(name, mid, inner=""):
    return f'<o t="BasicTypeNode"><v n="TypeNodeName">"{name}"</v><v n="TypeNodeIdLong">{mid}L</v><l n="TypeNodeChildren" t="ArrayList">{inner}</l></o>'


def test_decode_type_nodes_reads_top_level_and_nested_paths():
    refs = M.member_id("m_References")
    inner = child("iCount", M.member_id("m_References.iCount")) + child("pReferences", M.member_id("m_References.pReferences"),
                                                                         child("[0]", M.member_id("m_References.pReferences.[0]")))
    text = visu([element("GenElemInst_1", "VisuFbFrame", "Frame", [node_member(refs, "m_References", inner)])])
    got = M.decode_type_nodes(ET.fromstring(text.lstrip("﻿")))
    assert got == {refs: "m_References", M.member_id("m_References.iCount"): "m_References.iCount",
                   M.member_id("m_References.pReferences"): "m_References.pReferences",
                   M.member_id("m_References.pReferences.[0]"): "m_References.pReferences.[0]"}


def test_decode_type_nodes_never_names_an_id_that_does_not_hash():
    text = visu([element("GenElemInst_1", "VisuFbFrame", "Frame", [node_member(4242, "m_References", child("iCount", 4243))])])
    assert M.decode_type_nodes(ET.fromstring(text.lstrip("﻿"))) == {}


def test_decode_type_nodes_of_a_file_without_nodes():
    assert M.decode_type_nodes(ET.fromstring(visu([]).lstrip("﻿"))) == {}


# --------------------------------------------------------------------------------------------- build_map

def test_build_map_combines_the_three_sources():
    pos = M.member_id("m_StaticPosition")
    x, frame = M.member_id("m_StaticPosition.iX"), M.member_id("m_bShowFrame")
    els = [element(f"GenElemInst_{i}", "VisuFbElemSimple", "R", [
        node_member(pos, "m_StaticPosition"), member(x, str(10 + i)), member(frame, "true"), member(55, '"HCENTER"'), member(66, f'"text {i}"')])
        for i in range(3)]
    text = visu(els)
    result = M.build_map([tcvis.parse_text(text)], [ET.fromstring(text.lstrip("﻿"))], ["iX", "m_bShowFrame", "iY"], [])
    by = {e["id"]: e for e in result["entries"]}
    assert by[pos]["evidence"] == "DECODED" and by[pos]["path"] == "m_StaticPosition"
    assert by[x]["evidence"] == "DICTIONARY" and by[x]["path"] == "m_StaticPosition.iX"
    assert by[frame]["evidence"] == "DICTIONARY" and by[frame]["path"] == "m_bShowFrame"
    assert by[55]["evidence"] == "INFERRED" and by[55]["role"] == "text horizontal alignment" and "path" not in by[55]
    assert 66 not in by
    s = result["stats"]
    assert (s["member_ids"], s["decoded"], s["dictionary_accepted"], s["inferred"]) == (5, 1, 2, 1)
    assert s["uses_covered"] == pytest.approx(12 / 15, abs=1e-4) and s["chance_hits_expected"] >= 0


def test_build_map_refuses_an_implausible_dictionary_hit():
    bad = M.member_id("m_bShowFrame")
    text = visu([element("GenElemInst_1", "VisuFbElemSimple", "R", [member(bad, '"a string, not a bool"')])])
    result = M.build_map([tcvis.parse_text(text)], [], ["m_bShowFrame"], [])
    assert result["entries"] == [] and result["stats"]["dictionary_hits"] == 1 and result["stats"]["dictionary_accepted"] == 0


# ----------------------------------------------------------------------------------------- packaged map

def test_packaged_map_is_consistent():
    d = M.packaged_map()
    assert d["stats"]["member_ids"] > 1000 and d["files"] > 1500
    for e in d["entries"]:
        assert e["evidence"] in ("DECODED", "DICTIONARY", "INFERRED")
        if "path" in e:
            assert M.member_id(e["path"]) == e["id"], e
        else:
            assert e["evidence"] == "INFERRED" and e["role"]
    paths = {e["path"]: e for e in d["entries"] if "path" in e}
    for p in ("m_StaticPosition.iX", "m_StaticPosition.iY", "m_StaticPosition.iWidth", "m_StaticPosition.iHeight"):
        assert paths[p]["kinds"] == {"number": paths[p]["uses"]}
    assert d["stats"]["chance_hits_expected"] < 1


def test_packaged_map_has_no_probe_or_designer_evidence():
    """Those levels come only from Ryan's TcXaeShell: never shipped."""
    assert {e["evidence"] for e in M.packaged_map()["entries"]} <= {"DECODED", "DICTIONARY", "INFERRED"}


# -------------------------------------------------------------------------------------------- MemberMap

def test_member_map_strongest_evidence_and_element_specific_entries_win():
    m = M.MemberMap([{"id": 1, "path": "a", "evidence": "DICTIONARY"}, {"id": 1, "path": "a", "evidence": "DECODED"},
                     {"id": 1, "path": "a", "evidence": "INFERRED"}, {"id": 2, "role": "r", "evidence": "INFERRED"},
                     {"id": 2, "element_type": "VisuFbElemButton", "role": "Fill color", "evidence": "PROBE"}])
    assert m.get(1)["evidence"] == "DECODED" and m.label(1) == "a" and m.writable(1)
    assert m.label(2) == "r" and m.label(2, "VisuFbElemButton") == "Fill color" and m.label(2, "VisuFbElemSimple") == "r"
    assert not m.writable(2) and not m.writable(2, "VisuFbElemButton"), "a role without a path cannot be written"
    assert m.get(3) is None and m.label(3) is None and not m.writable(3)
    assert m.counts() == {"DESIGNER": 0, "PROBE": 1, "DIFF": 0, "DECODED": 1, "DICTIONARY": 0, "INFERRED": 1}


def test_dictionary_entries_are_not_writable():
    assert not M.MemberMap([{"id": 1, "path": "m_StaticPosition.iX", "evidence": "DICTIONARY"}]).writable(1)


def test_load_merges_the_user_map_and_ignores_broken_entries(env):
    env["data"].mkdir(parents=True, exist_ok=True)
    M.user_map_path().write_text(json.dumps({"entries": [
        {"id": M.member_id("m_StaticPosition.iX"), "element_type": "VisuFbElemSimple", "role": "Position > X", "path": "m_StaticPosition.iX", "evidence": "PROBE"},
        {"id": 5, "evidence": "MADE-UP"}, {"evidence": "PROBE"}, "junk"]}), encoding="utf-8")
    m = M.MemberMap.load()
    assert m.get(M.member_id("m_StaticPosition.iX"), "VisuFbElemSimple")["evidence"] == "PROBE"
    assert m.get(M.member_id("m_StaticPosition.iX"))["evidence"] == "DICTIONARY"
    assert m.get(5) is None and m.counts()["PROBE"] == 1


def test_label_members():
    m = M.MemberMap([{"id": 1, "path": "m_StaticPosition.iX", "evidence": "DECODED"}, {"id": 2, "role": "font name", "evidence": "INFERRED"}])
    el = tcvis.parse_text(visu([element("GenElemInst_1", "T", "N", [member(1, "10"), member(2, '"Arial"'), member(3, "x")])]))["elements"][0]
    assert M.label_members(el, m) == [
        {"id": 1, "value": "10", "name": "m_StaticPosition.iX", "role": None, "evidence": "DECODED"},
        {"id": 2, "value": '"Arial"', "name": None, "role": "font name", "evidence": "INFERRED"},
        {"id": 3, "value": "x", "name": None, "role": None, "evidence": None}]


# ------------------------------------------------------------------------------------------------ probes

def test_probe_sheets_are_well_formed():
    sheets = M.probe_sheets()["sheets"]
    assert {"rectangle", "button", "textfield", "lamp", "image"} <= set(sheets)
    for name, sh in sheets.items():
        assert sh["element_type"].startswith("VisuFb") and sh["toolbox"]
        forms = [frozenset(M.stored_forms(p["value"])) for p in sh["properties"]]
        assert all(forms), name
        flat = [f for fs in forms for f in fs]
        assert len(flat) == len(set(flat)), f"sheet {name}: two properties share a typed value"
        assert len({p["property"] for p in sh["properties"]}) == len(sh["properties"])


@pytest.mark.parametrize("value,forms", [
    ({"r": 11, "g": 12, "b": 13}, {"4278914061U", "4278914061"}), ({"r": 0, "g": 0, "b": 0, "a": 0}, {"0U", "0"}), (111, {"111", "111U", "111L"}),
    ("PROBE_TEXT", {'"PROBE_TEXT"'}), (True, {"true"}), (False, {"false"}),
])
def test_stored_forms(value, forms):
    assert M.stored_forms(value) == forms


def test_argb():
    assert M.argb(255, 0, 0) == 0xFFFF0000 == 4294901760 and M.argb(0, 0, 0) == 4278190080 and M.argb(1, 2, 3, 0) == 0x00010203


SHEET = [{"property": "Position > X", "value": 111}, {"property": "Text", "value": "PROBE_TEXT"}, {"property": "Fill", "value": {"r": 21, "g": 22, "b": 23}},
         {"property": "Tooltip", "value": "PROBE_TOOLTIP"}]


def probe_element(*members_):
    return tcvis.parse_text(visu([element("GenElemInst_1", "VisuFbElemSimple", "Rectangle", list(members_))]))["elements"][0]


def test_match_probe_found_ambiguous_missing():
    el = probe_element(member(M.member_id("m_StaticPosition.iX"), "111", "Int16"), member(10, '"PROBE_TEXT"'), member(11, '"PROBE_TEXT"'),
                       member(12, f"{M.argb(21, 22, 23)}U"), member(13, "5"))
    res = {r["property"]: r for r in M.match_probe(el, SHEET)}
    assert res["Position > X"]["status"] == "found" and res["Position > X"]["ids"] == [M.member_id("m_StaticPosition.iX")]
    assert res["Text"]["status"] == "ambiguous" and res["Text"]["ids"] == [10, 11]
    assert res["Fill"]["status"] == "found" and res["Fill"]["ids"] == [12]
    assert res["Tooltip"]["status"] == "missing" and res["Tooltip"]["ids"] == []


def test_learn_stores_found_entries_with_the_known_path(env):
    el = probe_element(member(M.member_id("m_StaticPosition.iX"), "111"), member(12, f"{M.argb(21, 22, 23)}U"), member(10, '"PROBE_TEXT"'), member(11, '"PROBE_TEXT"'))
    stored = M.learn(M.match_probe(el, SHEET), "VisuFbElemSimple", "Probe.TcVIS (rectangle)")
    assert [(e["id"], e["role"], e.get("path"), e["evidence"]) for e in stored] == [
        (M.member_id("m_StaticPosition.iX"), "Position > X", "m_StaticPosition.iX", "PROBE"), (12, "Fill", None, "PROBE")]
    m = M.MemberMap.load()
    assert m.writable(M.member_id("m_StaticPosition.iX"), "VisuFbElemSimple"), "PROBE + path = writable"
    assert not m.writable(12, "VisuFbElemSimple") and m.label(12, "VisuFbElemSimple") == "Fill"
    assert m.get(10) is None


def test_learn_again_replaces_the_entry(env):
    el = probe_element(member(12, f"{M.argb(21, 22, 23)}U"))
    M.learn(M.match_probe(el, SHEET), "VisuFbElemSimple", "first")
    M.learn(M.match_probe(el, SHEET), "VisuFbElemSimple", "second")
    entries = json.loads(M.user_map_path().read_text(encoding="utf-8"))["entries"]
    assert [e["source"] for e in entries] == ["second"]


def test_learn_refuses_weak_evidence(env):
    with pytest.raises(ValueError, match="PROBE, DIFF or DESIGNER"):
        M.learn([], "VisuFbElemSimple", "x", evidence="DICTIONARY")
