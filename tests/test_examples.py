"""examples.py: example sources, search, licence, getting a page or control as a spec."""
import os

import pytest

from conftest import BTN, SYS, TXT, page_src
from twincat_visu_mcp.te2000 import examples as ex
from twincat_visu_mcp.te2000.examples import BUILTIN, Library, classify_licence, outside_references

MIT = "MIT License\n\nPermission is hereby granted, free of charge, to any person obtaining a copy ..."
SHADOW = '<script data-tchmi-target-attribute="data-tchmi-box-shadow" type="application/json">\n[{"blur": 8, "offsetY": 2}]\n</script>'
TRIGGER = ('<script data-tchmi-target-attribute="data-tchmi-trigger" type="application/json">\n'
           '[{"event": "Go.onPressed", "actions": [{"objectType": "WriteToSymbol", "symbolExpression": "%ctrl%Info::Text%/ctrl%", "value": 1}]}]\n</script>')


@pytest.fixture
def lib(tmp_path):
    """Two sources: 'free' (MIT licence at the top, one repo folder with its own GPL licence) and 'bare' (no licence)."""
    free, bare = tmp_path / "free", tmp_path / "bare"
    (free / "ProjA" / "Pages").mkdir(parents=True)
    (free / "RepoB" / "Hmi").mkdir(parents=True)
    (free / "ProjA" / "Packages" / "X").mkdir(parents=True)
    bare.mkdir()
    (free / "LICENSE").write_text(MIT, encoding="utf-8")
    (free / "RepoB" / "LICENSE.txt").write_text("GNU GENERAL PUBLIC LICENSE\nVersion 3", encoding="utf-8")
    (free / "ProjA" / "Pages" / "Main.content").write_text(page_src(
        f'<div id="Go" data-tchmi-type="{BTN}" data-tchmi-text="Start" data-tchmi-left="10">\n{TRIGGER}\n</div>\n'
        f'<div id="Card" data-tchmi-type="{SYS}.TcHmiContainer">\n{SHADOW}\n<div id="Info" data-tchmi-type="{TXT}" data-tchmi-text="hello"></div>\n</div>\n'
        f'<div id="Note" data-tchmi-type="{SYS}.TcHmiHtmlHost">\n<p>Special NOTE text</p>\n</div>', root_id="Main"), encoding="utf-8")
    (free / "ProjA" / "Packages" / "X" / "Hidden.content").write_text(page_src(f'<div id="H" data-tchmi-type="{BTN}"></div>'), encoding="utf-8")
    (free / "RepoB" / "Hmi" / "Other.view").write_text(page_src(f'<div id="Go2" data-tchmi-type="{BTN}"></div>\n<div id="Custom1" data-tchmi-type="My.Custom.Gauge"></div>',
                                                                root_type=f"{SYS}.TcHmiView", root_id="Other"), encoding="utf-8")
    (bare / "Lonely.usercontrol").write_text(page_src(f'<div id="L" data-tchmi-type="{TXT}" data-tchmi-text="Start here"></div>',
                                                      root_type=f"{SYS}.TcHmiUserControl", root_id="Lonely"), encoding="utf-8")
    (bare / "notes.txt").write_text("not a page", encoding="utf-8")
    return Library({"free": free, "bare": bare})


# ------------------------------------------------------------------------------------------------ sources

def test_builtin_source_is_shipped_with_its_licence():
    root = ex.builtin_root()
    assert root.is_dir() and (root / "LICENSE").is_file() and (root / "README.md").is_file()
    lib = Library({BUILTIN: root})
    assert len(lib.files(BUILTIN)) == 66
    lic = lib.licence(BUILTIN, lib.files(BUILTIN)[0])
    assert lic["name"] == "0BSD" and lic["copy_allowed"] is True


def test_source_roots_from_the_environment(tmp_path, monkeypatch):
    a, b = tmp_path / "one" / "examples", tmp_path / "two" / "examples"
    a.mkdir(parents=True)
    b.mkdir(parents=True)
    monkeypatch.setenv(ex.ENV_EXAMPLES, os.pathsep.join([str(a), str(tmp_path / "missing"), "", str(b)]))
    roots = ex.source_roots()
    assert list(roots) == [BUILTIN, "examples", "examples-2"]
    assert roots["examples"] == a.resolve() and roots["examples-2"] == b.resolve()
    assert ex.missing_folders() == [str(tmp_path / "missing")]


def test_source_roots_without_the_environment_variable(monkeypatch):
    monkeypatch.delenv(ex.ENV_EXAMPLES, raising=False)
    assert list(ex.source_roots()) == [BUILTIN] and ex.missing_folders() == []


def test_files_skips_package_folders_and_other_file_types(lib):
    assert [f.name for f in lib.files("free")] == ["Main.content", "Other.view"]
    assert [f.name for f in lib.files("bare")] == ["Lonely.usercontrol"]


def test_unknown_source(lib):
    with pytest.raises(ValueError, match="not known. Available: free, bare"):
        lib.files("nope")


def test_page_cache_follows_the_file(lib):
    f = lib.files("bare")[0]
    first = lib.page(f)
    assert lib.page(f) is first
    f.write_text(page_src(f'<div id="L" data-tchmi-type="{TXT}"></div>\n<div id="M" data-tchmi-type="{TXT}"></div>',
                          root_type=f"{SYS}.TcHmiUserControl", root_id="Lonely"), encoding="utf-8")
    os.utime(f, ns=(1, 1))
    assert [c.id for c in lib.page(f).controls()] == ["Lonely", "L", "M"]


def test_page_of_a_missing_or_huge_file(lib, tmp_path, monkeypatch):
    assert lib.page(tmp_path / "nope.content") is None
    monkeypatch.setattr(ex, "MAX_FILE_BYTES", 10)
    assert lib.page(lib.files("bare")[0]) is None


# ------------------------------------------------------------------------------------------------ licence

@pytest.mark.parametrize("text,name", [
    (MIT, "MIT"), ("Zero-Clause BSD\nPermission to use, copy, modify, and/or distribute this software ...", "0BSD"),
    ("Permission to use, copy, modify, and/or distribute this software for any purpose", "0BSD / ISC style"),
    ("Apache License\nVersion 2.0, January 2004", "Apache-2.0"), ("GNU GENERAL PUBLIC LICENSE Version 3", "GPL"),
    ("GNU LESSER GENERAL PUBLIC LICENSE", "LGPL"), ("GNU AFFERO GENERAL PUBLIC LICENSE", "AGPL"), ("Mozilla Public License Version 2.0", "MPL-2.0"),
    ("This is free and unencumbered software released into the public domain.", "Unlicense"),
    ("Redistribution and use in source and binary forms, with or without modification", "BSD"),
    ("Creative Commons Attribution 4.0", "Creative Commons"), ("All rights reserved. Ask first.", "unrecognised licence text"), ("", "unrecognised licence text"),
    ("permission  is hereby\n granted, free   of charge", "MIT"),
])
def test_classify_licence(text, name):
    assert classify_licence(text) == name


def test_licence_is_the_nearest_one(lib):
    main, other = lib.files("free")
    assert lib.licence("free", main) == {"name": "MIT", "file": "LICENSE", "copy_allowed": True,
                                         "note": "copying and changing is allowed; keep the licence notice with what you copy"}
    gpl = lib.licence("free", other)
    assert (gpl["name"], gpl["file"], gpl["copy_allowed"]) == ("GPL", "RepoB/LICENSE.txt", False)
    assert gpl["note"] == "read the licence before copying anything"


def test_no_licence_means_reference_only(lib):
    lic = lib.licence("bare", lib.files("bare")[0])
    assert lic["name"] is None and lic["copy_allowed"] is False and "do not copy" in lic["note"]


def test_licence_search_stops_at_the_source_folder(tmp_path):
    (tmp_path / "LICENSE").write_text(MIT, encoding="utf-8")
    src = tmp_path / "src"
    src.mkdir()
    (src / "A.content").write_text(page_src(""), encoding="utf-8")
    lib = Library({"src": src})
    assert lib.licence("src", lib.files("src")[0])["name"] is None


# ------------------------------------------------------------------------------------------------- status

def test_status_counts_and_unknown_types(lib, db):
    s = lib.status(db)
    free, bare = s["sources"]
    assert (free["source"], free["pages"], free["controls"], free["built_in"]) == ("free", 2, 8, False)
    assert free["control_types"]["TcHmiButton"] == 2 and free["types_not_in_schema"] == ["My.Custom.Gauge"]
    assert (bare["pages"], bare["controls"], bare["types_not_in_schema"]) == (1, 2, [])
    assert s["env"] == "TWINCAT_VISU_EXAMPLES"


def test_status_without_schema_reports_no_unknown_types(lib):
    assert lib.status()["sources"][0]["types_not_in_schema"] == []


# --------------------------------------------------------------------------------------------------- find

def ids(result):
    return [h["control_id"] for h in result["hits"]]


def test_find_by_control_type_short_and_full(lib):
    assert ids(lib.find(control="TcHmiButton")) == ["Go", "Go2"]
    assert ids(lib.find(control=BTN)) == ["Go", "Go2"]
    assert ids(lib.find(control="tchmibutton")) == ["Go", "Go2"]


def test_find_falls_back_to_part_of_the_type_name(lib):
    # "gauge" is the short type name of My.Custom.Gauge, an exact match; only a part of the full name is fuzzy
    assert lib.find(control="gauge")["type_matched_by_part_of_name"] is False
    r = lib.find(control="custom.gau")
    assert ids(r) == ["Custom1"] and r["type_matched_by_part_of_name"] is True
    assert lib.find(control="TcHmiButton")["type_matched_by_part_of_name"] is False


def test_find_by_attribute_in_attributes_and_script_blocks(lib):
    r = lib.find(attribute="box-shadow")
    assert ids(r) == ["Card"] and r["hits"][0]["match"][0].startswith("data-tchmi-box-shadow = [")
    assert ids(lib.find(attribute="data-tchmi-left")) == ["Go"]
    assert lib.find(attribute="left")["hits"][0]["match"] == ['data-tchmi-left="10"']


def test_find_by_text_in_values_json_and_html(lib):
    assert ids(lib.find(text="start")) == ["Go", "L"]
    assert ids(lib.find(text="WriteToSymbol")) == ["Go"]
    assert ids(lib.find(text="special note")) == ["Note"]
    assert lib.find(text="special note")["hits"][0]["match"][0].startswith("html: ")


def test_find_combines_filters_on_the_same_control(lib):
    assert ids(lib.find(control="TcHmiButton", text="start")) == ["Go"]
    assert ids(lib.find(control="TcHmiTextblock", text="start")) == ["L"]
    assert ids(lib.find(control="TcHmiButton", attribute="trigger", text="Info")) == ["Go"]
    assert lib.find(control="TcHmiButton", attribute="box-shadow")["total"] == 0


def test_find_limit_source_and_counts(lib):
    r = lib.find(text="start", limit=1)
    assert (r["total"], r["shown"], ids(r), r["by_source"]) == (2, 1, ["Go"], {"free": 1, "bare": 1})
    assert ids(lib.find(text="start", source="bare")) == ["L"]
    with pytest.raises(ValueError, match="not known"):
        lib.find(text="x", source="nope")


def test_find_needs_a_filter(lib):
    with pytest.raises(ValueError, match="at least one"):
        lib.find()


def test_find_hit_fields(lib, db):
    h = lib.find(control="TcHmiContainer", db=db)["hits"][0]
    assert h == {"source": "free", "file": "ProjA/Pages/Main.content", "control_id": "Card", "type": f"{SYS}.TcHmiContainer", "line": h["line"],
                 "children": 1, "match": [], "in_schema": True, "licence": h["licence"]}
    assert h["licence"]["name"] == "MIT" and h["line"] > 1
    assert lib.find(control="gauge", db=db)["hits"][0]["in_schema"] is False
    assert lib.find(control="gauge")["hits"][0]["in_schema"] is None


def test_find_never_returns_internal_paths(lib):
    r = lib.find(text="start", limit=1)
    assert all("_path" not in h for h in r["hits"])


def test_find_in_the_builtin_source(db):
    lib = Library({BUILTIN: ex.builtin_root()})
    r = lib.find(control="TcHmiEventGrid", db=db)
    assert r["total"] == 3 and all(h["licence"]["name"] == "0BSD" for h in r["hits"])
    assert lib.find(text="%ctx%args[0]%/ctx%")["total"] >= 1


# ---------------------------------------------------------------------------------------------------- get

def test_get_a_whole_page(lib, db):
    g = lib.get("free", "ProjA/Pages/Main.content", db)
    assert g["file"] == "ProjA/Pages/Main.content" and g["control_id"] is None and g["licence"]["name"] == "MIT"
    assert g["rebuild"]["status"] == "identical" and g["losses"] == []
    assert g["spec"]["file_name"] == "Main.content" and [c["id"] for c in g["spec"]["controls"]] == ["Go", "Card", "Note"]
    assert g["markup"].startswith('<div id="Main"') and g["renamed"] == {} and g["depends_on"] == []


def test_get_one_control_with_what_it_depends_on(lib, db):
    g = lib.get("free", "ProjA/Pages/Main.content", db, control_id="Go")
    assert g["control_id"] == "Go" and g["rebuild"] is None
    assert list(g["spec"]) == ["controls"] and g["spec"]["controls"][0]["id"] == "Go"
    assert g["depends_on"] == ["Info"]
    assert g["markup"].startswith('<div id="Go" data-tchmi-type=') and g["markup"].count("<div ") == 1


def test_get_a_container_brings_its_children(lib, db):
    g = lib.get("free", "ProjA/Pages/Main.content", db, control_id="Card")
    assert [k["id"] for k in g["spec"]["controls"][0]["children"]] == ["Info"] and g["depends_on"] == []


def test_get_with_prefix_and_new_file_name(lib, db):
    g = lib.get("free", "ProjA/Pages/Main.content", db, id_prefix="ovw", file_name="Overview.content")
    s = g["spec"]
    assert s["file_name"] == "Overview.content" and s["root"]["id"] == "Overview"
    assert [c["id"] for c in s["controls"]] == ["ovw_Go", "ovw_Card", "ovw_Note"]
    trig = s["controls"][0]["props"]["data-tchmi-trigger"][0]
    assert trig["event"] == "ovw_Go.onPressed" and trig["actions"][0]["symbolExpression"] == "%ctrl%ovw_Info::Text%/ctrl%"
    assert g["renamed"]["Info"] == "ovw_Info" and g["renamed"]["Main"] == "Overview"


def test_get_with_new_file_name_only(lib, db):
    s = lib.get("free", "ProjA/Pages/Main.content", db, file_name="Copy.content")["spec"]
    assert s["file_name"] == "Copy.content" and s["root"]["id"] == "Copy" and s["controls"][0]["id"] == "Go"


def test_get_one_control_with_prefix(lib, db):
    g = lib.get("free", "ProjA/Pages/Main.content", db, control_id="Go", id_prefix="x")
    assert g["spec"]["controls"][0]["id"] == "x_Go" and g["renamed"] == {"Go": "x_Go"}
    assert g["spec"]["controls"][0]["props"]["data-tchmi-trigger"][0]["actions"][0]["symbolExpression"] == "%ctrl%Info::Text%/ctrl%"


def test_get_reports_blocking_losses(lib, db):
    g = lib.get("free", "RepoB/Hmi/Other.view", db)
    assert g["rebuild"]["status"] == "blocked" and any("My.Custom.Gauge" in x["what"] for x in g["losses"])
    assert g["licence"]["copy_allowed"] is False


def test_get_without_schema(lib):
    g = lib.get("free", "RepoB/Hmi/Other.view", None)
    assert g["rebuild"] is None and g["losses"] == [] and len(g["spec"]["controls"]) == 2


@pytest.mark.parametrize("file", ["../bare/Lonely.usercontrol", "../../etc/passwd", "ProjA/../../bare/Lonely.usercontrol"])
def test_get_refuses_to_leave_the_source(lib, db, file):
    with pytest.raises(ValueError, match="outside the example source"):
        lib.get("free", file, db)


def test_get_missing_file_suggests_the_right_path(lib, db):
    with pytest.raises(ValueError, match="Did you mean: ProjA/Pages/Main.content"):
        lib.get("free", "Main.content", db)
    with pytest.raises(ValueError, match="was not found"):
        lib.get("free", "Nothing.content", db)


def test_get_unknown_control_lists_the_ids(lib, db):
    with pytest.raises(ValueError, match="Ids there: Main, Go, Card, Info, Note"):
        lib.get("free", "ProjA/Pages/Main.content", db, control_id="Nope")


def test_get_unknown_source(lib, db):
    with pytest.raises(ValueError, match="not known"):
        lib.get("nope", "A.content", db)


def test_get_a_file_without_controls(lib, db, tmp_path):
    (lib.roots["bare"] / "Empty.content").write_text("<p>nothing</p>", encoding="utf-8")
    with pytest.raises(ValueError, match="holds no TE2000 control"):
        lib.get("bare", "Empty.content", db)


# ------------------------------------------------------------------------------------- outside_references

def test_outside_references():
    controls = [{"id": "A", "props": {"data-tchmi-text": "%ctrl%B::Text%/ctrl% and %ctrl%Outside::Value|BindingMode=OneWay%/ctrl%",
                                      "data-tchmi-trigger": [{"event": "x", "actions": [{"symbolExpression": "%ctrl%Deep.Id::Text%/ctrl%"}]}]},
                 "children": [{"id": "B", "props": {"data-tchmi-text": "%ctrl%A::Text%/ctrl%"}}]}]
    assert outside_references(controls) == ["Deep.Id", "Outside"]
    assert outside_references([]) == [] and outside_references([{"id": "A"}]) == []


# ---------------------------------------------------------------------------- user controls bring their parameters

def test_get_a_user_control_brings_its_parameters(lib, db):
    import json
    (lib.roots["bare"] / "Lonely.usercontrol.json").write_text(json.dumps({"parameters": [
        {"name": "data-tchmi-title", "displayName": "Title", "type": "tchmi:general#/definitions/String", "propertyName": "Title",
         "propertySetterName": "setTitle", "propertyGetterName": "getTitle", "defaultValueInternal": "x"}]}), encoding="utf-8")
    g = lib.get("bare", "Lonely.usercontrol", db, file_name="Mine.usercontrol")
    assert g["spec"]["parameters"] == [{"name": "Title", "type": "tchmi:general#/definitions/String", "default": "x"}]
    from twincat_visu_mcp.te2000.build import build
    res = build(g["spec"], db)
    assert json.loads(res["companion"])["parameters"][0]["name"] == "data-tchmi-title"


def test_get_a_user_control_without_a_parameter_file(lib, db):
    assert "parameters" not in lib.get("bare", "Lonely.usercontrol", db)["spec"]


def test_builtin_user_controls_come_with_their_parameters(db):
    lib = Library({BUILTIN: ex.builtin_root()})
    g = lib.get(BUILTIN, "UserGuidance/UserGuidance_HMI/UserControls/RecipeProduct.usercontrol", db)
    assert [p["name"] for p in g["spec"]["parameters"]] == ["Recipe", "PopUpControl", "Confirm"]
