"""tf1800/tcvis.py: reading, searching and diffing .TcVIS files (no writing)."""
import pytest

from twincat_visu_mcp.tf1800 import tcvis


def member(mid, value, vtype=None):
    t = f' t="{vtype}"' if vtype else ""
    return f'<o><v n="Id">{mid}L</v><v n="Value"{t}>{value}</v></o>'


def element(ident, tname, name, members, inner=""):
    return ('<o><o n="VisualElemMemberList" t="VisualElemMemberList"><l n="VisualElemMemberList" t="VisualElemMemberCollection">'
            + "".join(members) + f'</l></o><v n="VisualElementName">"{name}"</v><v n="VisualElementTypeName">"{tname}"</v>'
            f'<v n="VisualElementIdentifier">"{ident}"</v><v n="VisualElementId">{ident[-1]}</v>{inner}</o>')


def visu(elements, name="Main", background="16777215"):
    return ('﻿<?xml version="1.0" encoding="utf-8"?>\n<TcPlcObject Version="1.1.0.1" ProductVersion="3.1.4024.12">\n'
            f'<Visu Name="{name}" Id="{{23ea9bd1-da8d-4de5-b75e-eda7cd7af884}}"><XmlArchive><Data><o xml:space="preserve" t="VisualObject">'
            '<o n="VisualElemList" t="VisualElemList"><l n="VisualElementList" t="VisualElemCollection">' + "".join(elements)
            + f'</l><v n="BackgroundColor">{background}</v></o></o></Data></XmlArchive></Visu></TcPlcObject>')


BUTTON = element("GenElemInst_1", "VisuFbElemButton", "Button", [
    member(100, "10", "Int16"), member(101, "20", "Int16"), member(102, "150", "Int16"), member(103, "30", "Int16"),
    member(200, '"Start"'), member(201, '"GVL.bStart"'), member(202, '"Arial"'), member(203, '""'), member(300, "4278190080U"),
    member(301, "4294967295U"), member(302, "1U"), member(400, "true"), member(401, "0.5"), member(402, "{662807d5-88af-4748-b07b-5eef70c98120}")])
LAMP = element("GenElemInst_2", "VisuFbElemLamp", "Lamp1", [member(100, "200", "Int16"), member(201, '"MAIN.fbValve.stStatus.bOpen"'),
                                                            member(204, '"aValues[3].rLevel"'), member(300, "4294901760U")])
TWO = visu([BUTTON, LAMP])


def test_parse_reads_name_elements_and_background():
    v = tcvis.parse_text(TWO, "Main.TcVIS")
    assert (v["name"], v["file"], v["background_color"]) == ("Main", "Main.TcVIS", "#FFFFFFFF")
    assert [(e["type"], e["name"], e["identifier"], e["element_id"]) for e in v["elements"]] == [
        ("VisuFbElemButton", "Button", "GenElemInst_1", "1"), ("VisuFbElemLamp", "Lamp1", "GenElemInst_2", "2")]


def test_parse_sorts_strings_into_expressions_and_texts():
    b, lamp = tcvis.parse_text(TWO)["elements"]
    assert b["expressions"] == ["GVL.bStart"] and b["texts"] == ["Start", "Arial"]
    assert lamp["expressions"] == ["MAIN.fbValve.stStatus.bOpen", "aValues[3].rLevel"] and lamp["texts"] == []


def test_parse_reads_colours_from_unsigned_values():
    b, lamp = tcvis.parse_text(TWO)["elements"]
    assert b["colours"] == ["#FF000000", "#FFFFFFFF"] and lamp["colours"] == ["#FFFF0000"]


@pytest.mark.parametrize("raw,kind,value", [
    ('"text"', "string", "text"), ('""', "string", ""), ("12", "number", 12), ("-3", "number", -3), ("4294967295U", "unsigned", 4294967295),
    ("1975726888L", "long", 1975726888), ("true", "bool", True), ("false", "bool", False), ("0.5", "number", 0.5), ("1.5e3", "number", 1500.0),
    ("{662807d5-88af-4748-b07b-5eef70c98120}", "guid", "{662807d5-88af-4748-b07b-5eef70c98120}"), ("HCENTER", "other", "HCENTER"), ("", "other", ""),
])
def test_value_kinds(raw, kind, value):
    v = tcvis.parse_text(visu([element("GenElemInst_1", "T", "N", [member(1, raw)])]))["elements"][0]["members"][0]
    assert (v["kind"], v["value"], v["raw"], v["id"]) == (kind, value, raw, 1)


def test_members_keep_their_declared_type_and_order():
    m = tcvis.parse_text(TWO)["elements"][0]["members"]
    assert [x["id"] for x in m][:4] == [100, 101, 102, 103] and m[0]["type"] == "Int16" and "type" not in m[4]
    assert len(m) == 14


def test_nested_elements_are_found():
    frame = element("GenElemInst_9", "VisuFbFrame", "Frame", [], inner='<l n="Elements" t="ArrayList">' + LAMP + "</l>")
    v = tcvis.parse_text(visu([frame]))
    assert [e["identifier"] for e in v["elements"]] == ["GenElemInst_9", "GenElemInst_2"]


def test_empty_visualisation():
    v = tcvis.parse_text(visu([], background="0"))
    assert v["elements"] == [] and v["background_color"] == "#FF000000"


@pytest.mark.parametrize("text,message", [
    ("<not xml", "not well-formed XML"), ("", "not well-formed XML"), ("<TcPlcObject><POU Name='x'/></TcPlcObject>", "no <Visu> object"),
    ('<!DOCTYPE x [<!ENTITY a "b">]><TcPlcObject><Visu Name="x"/></TcPlcObject>', "document type declarations"),
    ('<?xml version="1.0"?><!ENTITY a "b"><TcPlcObject/>', "document type declarations"),
])
def test_parse_refuses(text, message):
    with pytest.raises(tcvis.TcVisError, match=message):
        tcvis.parse_text(text, "x.TcVIS")


def test_parse_file_and_size_limit(tmp_path, monkeypatch):
    f = tmp_path / "Main.TcVIS"
    f.write_text(TWO, encoding="utf-8")
    assert tcvis.parse_file(f)["name"] == "Main"
    monkeypatch.setattr(tcvis, "MAX_BYTES", 10)
    with pytest.raises(tcvis.TcVisError, match="not read"):
        tcvis.parse_file(f)


def test_collect_walks_folders_and_skips_build_output(tmp_path):
    (tmp_path / "Visus" / "Sub").mkdir(parents=True)
    (tmp_path / "_Boot").mkdir()
    for p in ("Visus/B.TcVIS", "Visus/a.tcvis", "Visus/Sub/C.TcVIS", "_Boot/Old.TcVIS", "Visus/readme.txt"):
        (tmp_path / p).write_text("x", encoding="utf-8")
    single = tmp_path / "Visus" / "B.TcVIS"
    assert [p.name for p in tcvis.collect([tmp_path])] == ["B.TcVIS", "a.tcvis", "C.TcVIS"]
    assert tcvis.collect([single]) == [single]


def test_summary_counts_types_and_can_include_members():
    s = tcvis.summary(tcvis.parse_text(visu([BUTTON, LAMP, LAMP.replace("GenElemInst_2", "GenElemInst_3")])))
    assert s["element_count"] == 3 and list(s["element_types"].items()) == [("VisuFbElemLamp", 2), ("VisuFbElemButton", 1)]
    assert "members" not in s["elements"][0]
    assert "members" in tcvis.summary(tcvis.parse_text(TWO), with_members=True)["elements"][0]


@pytest.fixture
def files(tmp_path):
    (tmp_path / "Main.TcVIS").write_text(TWO, encoding="utf-8")
    (tmp_path / "Other.TcVIS").write_text(visu([element("GenElemInst_5", "VisuFbElemButton", "Button", [member(200, '"Stop"'), member(201, '"GVL.bStop"')])], "Other"), encoding="utf-8")
    (tmp_path / "Broken.TcVIS").write_text("<not xml", encoding="utf-8")
    return tcvis.collect([tmp_path])


def test_find_by_type_text_and_both(files):
    r = tcvis.find(files, element_type="button")
    assert (r["files"], r["unreadable"], r["total"]) == (3, 1, 2)
    assert [h["identifier"] for h in r["hits"]] == ["GenElemInst_1", "GenElemInst_5"]
    assert [h["identifier"] for h in tcvis.find(files, text="bstart")["hits"]] == ["GenElemInst_1"]
    assert [h["identifier"] for h in tcvis.find(files, text="stop")["hits"]] == ["GenElemInst_5"]
    assert tcvis.find(files, element_type="lamp", text="start")["total"] == 0
    assert [h["visualisation"] for h in tcvis.find(files, element_type="Lamp1")["hits"]] == ["Main"]


def test_find_limit_and_missing_filter(files):
    r = tcvis.find(files, element_type="VisuFb", limit=1)
    assert r["total"] == 3 and len(r["hits"]) == 1
    with pytest.raises(ValueError, match="at least one"):
        tcvis.find(files)


def test_diff_shows_the_member_that_changed():
    a = tcvis.parse_text(TWO)
    b = tcvis.parse_text(TWO.replace('<v n="Id">100L</v><v n="Value" t="Int16">10</v>', '<v n="Id">100L</v><v n="Value" t="Int16">25</v>'))
    d = tcvis.diff(a, b)
    assert d == {"only_in_first": [], "only_in_second": [], "same_elements": 1,
                 "changed": [{"identifier": "GenElemInst_1", "type": "VisuFbElemButton", "members": [{"member_id": 100, "before": "10", "after": "25"}]}]}


def test_diff_of_identical_files_and_of_added_elements():
    a = tcvis.parse_text(TWO)
    assert tcvis.diff(a, tcvis.parse_text(TWO)) == {"only_in_first": [], "only_in_second": [], "changed": [], "same_elements": 2}
    d = tcvis.diff(tcvis.parse_text(visu([BUTTON])), a)
    assert d["only_in_second"] == ["GenElemInst_2"] and d["only_in_first"] == [] and d["same_elements"] == 1
    assert tcvis.diff(a, tcvis.parse_text(visu([BUTTON])))["only_in_first"] == ["GenElemInst_2"]


def test_diff_reports_added_and_removed_members():
    a = tcvis.parse_text(visu([element("GenElemInst_1", "T", "N", [member(1, "5"), member(2, "6")])]))
    b = tcvis.parse_text(visu([element("GenElemInst_1", "T", "N", [member(2, "6"), member(3, "7")])]))
    assert tcvis.diff(a, b)["changed"][0]["members"] == [{"member_id": 1, "before": "5", "after": None}, {"member_id": 3, "before": None, "after": "7"}]


@pytest.mark.parametrize("n,text", [(0xFF000000, "#FF000000"), (0xFFFFFFFF, "#FFFFFFFF"), (0x80FF8000, "#80FF8000"), (255, "#000000FF")])
def test_argb(n, text):
    assert tcvis.argb(n) == text



def test_structured_member_values():
    node = '<o><v n="Id">5L</v><o n="Value" t="VisualizationNode"><v n="TypeNodeName">"m_References"</v><v n="TypeNodeIdLong">5L</v></o></o>'
    style = '<o><v n="Id">6L</v><o n="Value" t="NamedStyleColor"><v n="CanonicalName">"Element-Fill-Color"</v></o></o>'
    other = '<o><v n="Id">7L</v><o n="Value" t="SomethingElse"><v n="X">1</v></o></o>'
    m = tcvis.parse_text(visu([element("GenElemInst_1", "T", "N", [node, style, other])]))["elements"][0]["members"]
    assert [(x["id"], x["kind"], x["raw"], x["type"]) for x in m] == [(5, "node", "m_References", "VisualizationNode"),
                                                                      (6, "style_colour", "Element-Fill-Color", "NamedStyleColor"), (7, "object", "", "SomethingElse")]
