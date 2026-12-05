"""Lessons store (human-gated) and house style."""
import json

import pytest

from twincat_visu_mcp.common import lessons
from twincat_visu_mcp.common.registry import load_house, overlay_path, packaged_text, prefix_for
from twincat_visu_mcp.config import AccessError, allowed_roots, data_dir, resolve_in_roots


def test_seed_lessons_reflect_the_1_14_evidence(env):
    by_id = {x["id"]: x for x in lessons.list_lessons("te2000")}
    assert len(by_id) == 11
    assert {k for k, v in by_id.items() if v["status"] == "rejected"} == {"L1", "L2", "L5", "L6", "L7", "L10"}
    assert {k for k, v in by_id.items() if v["status"] == "promoted"} == {"L3", "L4", "L8", "L9", "L11"}
    assert all(v.get("note_2026_12_05") for v in by_id.values())


def test_seed_lessons_keep_their_original_text(env):
    l6 = next(x for x in lessons.list_lessons("te2000") if x["id"] == "L6")
    assert "Beckhoff namespace" in l6["title"] and l6["wrong"] and l6["right"]


@pytest.mark.parametrize("status,count", [("promoted", 5), ("rejected", 6), ("pending", 0), ("suspected", 0)])
def test_list_by_status(env, status, count):
    assert len(lessons.list_lessons("te2000", status)) == count


def test_add_pending_gets_next_id_and_is_stored(env):
    x = lessons.add_pending("te2000", "A brand new mistake", "did this", "do that", "INFERRED", "Designer log")
    assert x["id"] == "L12" and x["status"] == "pending" and x["backend"] == "te2000"
    assert [l["id"] for l in lessons.list_lessons("te2000", "pending")] == ["L12"]
    assert json.loads((env["data"] / "lessons.json").read_text(encoding="utf-8"))["lessons"][0]["title"] == "A brand new mistake"


def test_duplicate_title_is_rejected_ignoring_case_and_punctuation(env):
    lessons.add_pending("te2000", "A brand new mistake", "w", "r", "INFERRED", "log")
    with pytest.raises(ValueError, match="Duplicate"):
        lessons.add_pending("te2000", "a brand-new mistake!", "w", "r", "VERIFIED", "log")


@pytest.mark.parametrize("backend,evidence,match", [("wincc", "VERIFIED", "Unknown backend"), ("te2000", "CERTAIN", "evidence must be")])
def test_add_pending_validates_input(env, backend, evidence, match):
    with pytest.raises(ValueError, match=match):
        lessons.add_pending(backend, "Some new title here", "w", "r", evidence, "log")


@pytest.mark.parametrize("evidence,result", [("VERIFIED", "promoted"), ("INFERRED", "suspected")])
def test_promotion_depends_on_evidence(env, evidence, result):
    x = lessons.add_pending("te2000", "Evidence decides the outcome", "w", "r", evidence, "log")
    assert lessons.set_status(x["id"], "promote")["status"] == result


def test_reject_and_bad_action(env):
    x = lessons.add_pending("te2000", "To be rejected later", "w", "r", "VERIFIED", "log")
    assert lessons.set_status(x["id"], "reject")["status"] == "rejected"
    with pytest.raises(ValueError, match="action must be"):
        lessons.set_status(x["id"], "delete")


def test_packaged_lessons_cannot_be_changed(env):
    with pytest.raises(ValueError, match="packaged"):
        lessons.set_status("L1", "promote")
    with pytest.raises(ValueError, match="No lesson"):
        lessons.set_status("L999", "promote")


def test_tf1800_backend_has_no_seed_yet_and_its_own_id_prefix(env):
    assert lessons.list_lessons("tf1800") == []
    assert lessons.add_pending("tf1800", "First visualisation lesson", "w", "r", "INFERRED", "log")["id"] == "F1"


# -------------------------------------------------------------- house style

def test_house_palette_and_prefixes(env):
    h = load_house("te2000")
    assert h["palette"]["page"] == "rgba(28, 30, 34, 1)" and len(h["palette"]) == 15
    assert h["id_prefixes"]["alm"] == "ActiveAlarms.content" and "MainRegion" in h["unprefixed_ids"]


@pytest.mark.parametrize("file_name,prefix", [("ActiveAlarms.content", "alm"), ("activealarms.CONTENT", "alm"), ("Desktop.view", "dsk"), ("Unknown.content", None)])
def test_prefix_for(env, file_name, prefix):
    assert prefix_for(file_name, load_house("te2000")) == prefix


def test_user_overlay_adds_and_overrides(env):
    env["data"].mkdir(parents=True, exist_ok=True)
    overlay_path("te2000").write_text(json.dumps({"palette": {"page": "rgba(0, 0, 0, 1)", "brand": "rgba(1, 2, 3, 1)"},
                                                  "id_prefixes": {"trd": "Trends.content"}, "unprefixed_ids": ["Popup"]}), encoding="utf-8")
    h = load_house("te2000")
    assert h["palette"]["page"] == "rgba(0, 0, 0, 1)" and h["palette"]["brand"] == "rgba(1, 2, 3, 1)" and h["palette"]["card"]
    assert h["id_prefixes"]["trd"] == "Trends.content" and h["id_prefixes"]["alm"] and {"Popup", "MainRegion"} <= set(h["unprefixed_ids"])


def test_packaged_rules_text(env):
    t = packaged_text("te2000", "rules.md")
    assert "rule set v2" in t and "te2000_build_page" in t


# ------------------------------------------------------------------ config

def test_data_dir_is_created_from_env(env):
    assert data_dir() == env["data"] and env["data"].is_dir()


@pytest.mark.parametrize("value", [None, "", "  "])
def test_no_roots_means_no_folder_restriction(monkeypatch, tmp_path, value):
    if value is None:
        monkeypatch.delenv("TWINCAT_VISU_ROOTS", raising=False)
    else:
        monkeypatch.setenv("TWINCAT_VISU_ROOTS", value)
    assert allowed_roots() == []
    assert resolve_in_roots(tmp_path / "any" / "where.content") == (tmp_path / "any" / "where.content").resolve()
    assert resolve_in_roots(tmp_path / "a" / ".." / "b") == (tmp_path / "b").resolve()


def test_paths_outside_the_roots_are_refused(env):
    outside = env["tmp"] / "outside"
    outside.mkdir()
    with pytest.raises(AccessError, match="outside the allowed folders"):
        resolve_in_roots(outside)
    with pytest.raises(AccessError):
        resolve_in_roots(env["roots"] / ".." / "outside")
    assert resolve_in_roots(env["roots"] / "sub" / "file.content") == (env["roots"] / "sub" / "file.content").resolve()


def test_several_roots(env, monkeypatch):
    import os
    second = env["tmp"] / "second"
    second.mkdir()
    monkeypatch.setenv("TWINCAT_VISU_ROOTS", f"{env['roots']}{os.pathsep}{second}")
    assert resolve_in_roots(second / "x.content").parent == second.resolve()
    assert len(allowed_roots()) == 2
