"""patterns.py: built-in list, resolving, user patterns."""
import json

import pytest

from twincat_visu_mcp.te2000 import examples as ex
from twincat_visu_mcp.te2000 import patterns as pt
from twincat_visu_mcp.te2000.build import build
from twincat_visu_mcp.te2000.spec import spec_ids

BUILTIN = pt.builtin()
REFERENCES = [p for p in BUILTIN if "source" in p]
INLINE = [p for p in BUILTIN if "source" not in p]


@pytest.fixture(autouse=True)
def _own_data_dir(env):
    """User patterns live in the data dir: every test gets an empty one of its own, never the real one."""


@pytest.fixture
def lib():
    return ex.Library({ex.BUILTIN: ex.builtin_root()})


# ------------------------------------------------------------------------------------------ built-in list

def test_there_are_built_in_patterns_of_both_kinds():
    assert len(REFERENCES) >= 10 and len(INLINE) >= 3


def test_names_are_unique_and_well_formed():
    names = [p["name"] for p in BUILTIN]
    assert len(names) == len(set(names)) and all(pt.NAME.match(n) for n in names)


@pytest.mark.parametrize("p", BUILTIN, ids=lambda p: p["name"])
def test_every_pattern_has_the_fields_a_reader_needs(p):
    assert p["kind"] in pt.KINDS and p["origin"] in ("beckhoff", "house")
    assert len(p["title"]) > 5 and len(p["use_when"]) > 20
    assert isinstance(p["adapt"], list) and isinstance(p["needs"], list) and isinstance(p["designer_verified"], bool)
    assert sum(k in p for k in ("source", "spec", "bundle")) == 1


@pytest.mark.parametrize("p", BUILTIN, ids=lambda p: p["name"])
def test_only_designer_written_patterns_are_marked_verified(p):
    assert p["designer_verified"] is (p["origin"] == "beckhoff")


@pytest.mark.parametrize("p", REFERENCES, ids=lambda p: p["name"])
def test_references_point_at_a_real_page_and_control(p, lib):
    assert p["source"] == ex.BUILTIN
    page = lib.page(lib.resolve(p["source"], p["file"]))
    assert page is not None and page.root is not None
    if p.get("control_id"):
        assert p["kind"] == "control" and p["control_id"] in [c.id for c in page.controls()]
    else:
        assert p["kind"] == "page"


@pytest.mark.parametrize("p", [x for x in INLINE if "spec" in x], ids=lambda p: p["name"])
def test_snippets_hold_controls_with_unique_ids(p):
    assert p["kind"] == "snippet" and list(p["spec"]) == ["controls"]
    ids = spec_ids(p["spec"])
    assert ids and len(ids) == len(set(ids))


@pytest.mark.parametrize("p", [x for x in INLINE if "bundle" in x], ids=lambda p: p["name"])
def test_bundles_have_the_engine_shape(p):
    b = p["bundle"]
    assert p["kind"] == "bundle" and set(b) == {"name", "files"} and b["files"]
    for f in b["files"]:
        assert set(f) == {"dir", "spec"} and f["spec"]["file_name"].rsplit(".", 1)[1] in ("content", "view", "usercontrol")
    all_ids = [i for f in b["files"] for i in spec_ids(f["spec"])]
    assert len(all_ids) == len(set(all_ids))


def test_the_valve_bundle_declares_what_its_user_control_uses():
    b = pt.find("house-dosing-valve")["bundle"]
    uc_spec = next(f["spec"] for f in b["files"] if f["spec"]["file_name"].endswith(".usercontrol"))
    declared = {p["name"] for p in uc_spec["parameters"]}
    text = json.dumps(uc_spec)
    assert declared == {"Title", "BulkOpen", "FineOpen"} and all(f"%pp%{n}%/pp%" in text for n in declared)
    host_page = next(f["spec"] for f in b["files"] if f["spec"]["file_name"].endswith(".content"))
    hosts = [c for c in host_page["controls"] if c["type"] == "TcHmiUserControlHost"]
    assert len(hosts) == 2
    for h in hosts:
        assert h["props"]["target-user-control"] == "UserControls/DosingValve.usercontrol"
        assert {"data-tchmi-title", "data-tchmi-bulkopen", "data-tchmi-fineopen"} <= set(h["props"])


def test_summary_has_no_payload():
    s = pt.summary(pt.find("house-dosing-valve"))
    assert set(s) == {"name", "title", "origin", "kind", "designer_verified", "use_when", "needs"}


def test_find_unknown_pattern_suggests_similar_names():
    with pytest.raises(ValueError, match="Similar: .*event-grid-page"):
        pt.find("event")
    with pytest.raises(ValueError, match="te2000_pattern_list"):
        pt.find("zzz-nothing")


# ------------------------------------------------------------------------------------------------ resolve

def test_resolve_a_page_reference(env, lib, db):
    r = pt.resolve("event-grid-page", lib, db, file_name="Alarms.content")
    assert r["spec"]["file_name"] == "Alarms.content" and r["spec"]["root"]["id"] == "Alarms" and r["bundle"] is None
    assert r["licence"]["name"] == "0BSD" and r["pattern"]["name"] == "event-grid-page" and "spec" not in r["pattern"]
    assert r["rebuild"]["status"] in ("identical", "blocked")


def test_resolve_a_control_reference_with_prefix(env, lib, db):
    r = pt.resolve("symbol-lamp", lib, db, id_prefix="ovw")
    assert [c["id"] for c in r["spec"]["controls"]] == ["ovw_ContextLamp"] and r["renamed"] == {"ContextLamp": "ovw_ContextLamp"}
    trig = r["spec"]["controls"][0]["props"]["data-tchmi-trigger"][0]
    assert trig["event"] == "%s%MachineRunning%/s%"
    assert trig["actions"][0]["parts"][0]["if"][0]["compare1"]["symbolExpression"] == "%ctx%args[0]%/ctx%"


def test_resolve_a_snippet(env, lib, db):
    r = pt.resolve("house-card", lib, db)
    assert list(r["spec"]) == ["controls"] and r["bundle"] is None and r["rebuild"] is None and r["losses"] == []
    r = pt.resolve("house-card", lib, db, id_prefix="ovw")
    assert spec_ids(r["spec"]) == ["ovw_Card", "ovw_Card_Title"]
    assert spec_ids(pt.find("house-card")["spec"]) == ["Card", "Card_Title"]


def test_resolve_a_bundle_with_prefix_renames_every_file_alike(env, lib, db):
    r = pt.resolve("house-dosing-valve", lib, db, id_prefix="st1")
    assert r["spec"] is None
    files = {f["spec"]["file_name"]: f["spec"] for f in r["bundle"]["files"]}
    assert all(i.startswith("st1_") for s in files.values() for i in spec_ids(s))
    lamp = next(c for c in files["DosingValve.usercontrol"]["controls"][0]["children"] if c["id"] == "st1_DosingValve_BulkLamp")
    write = lamp["props"]["trigger"][0]["actions"][0]["parts"][0]["then"][0]
    assert write["symbolExpression"] == "%ctrl%st1_DosingValve_BulkLamp::FillColor%/ctrl%"
    assert pt.find("house-dosing-valve")["bundle"]["files"][0]["spec"]["controls"][0]["id"] == "DosingValve_Card"


def test_resolve_unknown(env, lib, db):
    with pytest.raises(ValueError, match="not known"):
        pt.resolve("nope-nope", lib, db)


# ------------------------------------------------------------------------------------------ user patterns

SNIPPET = {"controls": [{"type": "TcHmiButton", "id": "Go", "props": {"text": "Go"}}]}


def test_save_and_read_back(env, lib, db):
    e = pt.save("go-button", "A go button", "When something has to go.", "snippet", spec=SNIPPET, adapt=["change the text"], needs=[])
    assert e["origin"] == "user" and e["designer_verified"] is False and e["saved"]
    assert pt.user_path().is_file() and pt.user_path().parent == env["data"]
    assert pt.find("go-button")["spec"] == SNIPPET
    assert [p["name"] for p in pt.all_patterns()][-1] == "go-button"
    r = pt.resolve("go-button", lib, db, id_prefix="x")
    assert spec_ids(r["spec"]) == ["x_Go"]
    assert build({"file_name": "T.content", "controls": r["spec"]["controls"]}, db)["errors"] == []


def test_save_again_replaces(env):
    pt.save("go-button", "A go button", "When something has to go.", "snippet", spec=SNIPPET)
    pt.save("go-button", "Another title", "When something has to go.", "snippet", spec=SNIPPET)
    assert [p["title"] for p in pt.user()] == ["Another title"]


def test_save_a_reference_and_a_bundle(env, lib, db):
    pt.save("my-events", "My events page", "The alarm page of this project.", "page",
            reference={"source": ex.BUILTIN, "file": "Reporting/Reporting_HMI/Pages/Events.content"})
    assert pt.resolve("my-events", lib, db)["spec"]["file_name"] == "Events.content"
    pt.save("my-bundle", "My bundle", "Two files that belong together.", "bundle", bundle={"name": "b", "files": [{"dir": "Pages", "spec": {"file_name": "A.content"}}]})
    assert pt.resolve("my-bundle", lib, db)["bundle"]["name"] == "b"


@pytest.mark.parametrize("kwargs,message", [
    (dict(name="Go Button", kind="snippet", spec=SNIPPET), "name must be"),
    (dict(name="x", kind="snippet", spec=SNIPPET), "name must be"),
    (dict(name="UPPER", kind="snippet", spec=SNIPPET), "name must be"),
    (dict(name="ok-name", kind="widget", spec=SNIPPET), "kind must be"),
    (dict(name="ok-name", kind="snippet"), "exactly one"),
    (dict(name="ok-name", kind="snippet", spec=SNIPPET, bundle={"name": "b", "files": []}), "exactly one"),
    (dict(name="house-card", kind="snippet", spec=SNIPPET), "built-in pattern"),
    (dict(name="ok-name", kind="page", reference={"source": "s"}), "needs 'source' and 'file'"),
])
def test_save_refuses(env, kwargs, message):
    with pytest.raises(ValueError, match=message):
        pt.save(title="A title", use_when="Some use of it.", **kwargs)
    assert pt.user() == []


def test_verify_is_a_separate_human_step(env):
    pt.save("go-button", "A go button", "When something has to go.", "snippet", spec=SNIPPET)
    assert pt.set_verified("go-button")["designer_verified"] is True
    assert pt.find("go-button")["designer_verified"] is True
    assert pt.set_verified("go-button", False)["designer_verified"] is False


@pytest.mark.parametrize("name", ["house-card", "event-grid-page", "no-such-pattern"])
def test_built_in_and_unknown_patterns_cannot_be_marked(env, name):
    with pytest.raises(ValueError, match="not a user pattern"):
        pt.set_verified(name)


def test_a_user_pattern_cannot_shadow_a_built_in_one(env):
    pt.user_path().write_text(json.dumps({"patterns": [{"name": "house-card", "title": "fake", "origin": "user", "kind": "snippet",
                                                        "designer_verified": True, "use_when": "x", "spec": SNIPPET}]}), encoding="utf-8")
    assert pt.find("house-card")["origin"] == "house" and len(pt.all_patterns()) == len(BUILTIN)


def test_user_file_with_odd_content_is_tolerated(env):
    pt.user_path().write_text(json.dumps({"patterns": [5, "x", {"name": "ok-one", "title": "t", "origin": "user", "kind": "snippet",
                                                                "designer_verified": False, "use_when": "u", "spec": SNIPPET}]}), encoding="utf-8")
    assert [p["name"] for p in pt.user()] == ["ok-one"]
