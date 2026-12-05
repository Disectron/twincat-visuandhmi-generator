"""common/backups.py: one backup folder per run, outside the project; rollback and restore copy, never consume.

Version history
  1.0  2026-12-06  First version (adversarial review 2026-12-06, findings A-F2, B-F4, D-F1, E-F2).
"""
import json
from pathlib import Path

import pytest

from twincat_visu_mcp.common import backups
from twincat_visu_mcp.common.backups import BackupRun


@pytest.fixture
def proj(env):
    root = env["roots"] / "Hmi"
    (root / "Pages").mkdir(parents=True)
    (root / "Pages" / "A.content").write_bytes(b"\xef\xbb\xbforiginal A\r\n")
    (root / "B.json").write_text("original B", encoding="utf-8")
    return root


def test_no_folder_until_something_is_replaced(proj, env):
    run = BackupRun(proj)
    assert run.save(proj / "Pages" / "New.content") is None
    run.created_file(proj / "Pages" / "New.content")
    assert run.close() is None and not backups.backups_root().exists()


def test_save_copies_bytes_into_the_data_folder(proj, env):
    run = BackupRun(proj, label="bundle x")
    copy = Path(run.save(proj / "Pages" / "A.content"))
    assert copy.read_bytes() == b"\xef\xbb\xbforiginal A\r\n"          # BOM and CRLF kept: a byte copy
    assert env["data"] in copy.parents and proj not in copy.parents
    assert copy.relative_to(run.folder).as_posix() == "files/Pages/A.content"
    man = json.loads((run.folder / "manifest.json").read_text(encoding="utf-8"))
    assert man["replaced"] == ["Pages/A.content"] and man["label"] == "bundle x" and man["project_root"] == str(proj.resolve())
    assert run.close() == str(run.folder)


def test_saving_the_same_file_twice_keeps_the_first_copy(proj):
    run = BackupRun(proj)
    run.save(proj / "B.json")
    (proj / "B.json").write_text("changed by the run", encoding="utf-8")
    run.save(proj / "B.json")
    assert (run.folder / "files" / "B.json").read_text(encoding="utf-8") == "original B" and run.replaced == ["B.json"]


def test_each_run_gets_its_own_folder_and_none_is_overwritten(proj):
    first = BackupRun(proj)
    first.save(proj / "B.json")
    first.close()
    (proj / "B.json").write_text("second state", encoding="utf-8")
    second = BackupRun(proj)
    second.save(proj / "B.json")
    second.close()
    assert first.folder != second.folder
    assert (first.folder / "files" / "B.json").read_text(encoding="utf-8") == "original B"
    assert (second.folder / "files" / "B.json").read_text(encoding="utf-8") == "second state"


def test_rollback_puts_back_and_removes_created_and_keeps_the_copies(proj):
    run = BackupRun(proj)
    run.save(proj / "B.json")
    (proj / "B.json").write_text("new B", encoding="utf-8")
    (proj / "Pages" / "New.content").write_text("new page", encoding="utf-8")
    run.created_file(proj / "Pages" / "New.content")
    assert run.rollback() == []
    assert (proj / "B.json").read_text(encoding="utf-8") == "original B" and not (proj / "Pages" / "New.content").exists()
    assert (run.folder / "files" / "B.json").is_file()                  # the copy was copied back, not moved
    assert not list(proj.rglob("*.tmp"))


def test_rollback_tolerates_a_created_file_that_is_already_gone(proj):
    run = BackupRun(proj)
    run.created_file(proj / "Pages" / "Never.content")
    assert run.rollback() == []


def test_a_target_outside_the_project_cannot_be_backed_up(proj, env):
    outside = env["tmp"] / "elsewhere.json"
    outside.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError):
        BackupRun(proj).save(outside)


def test_write_bytes_removes_its_temporary_file_on_failure(proj, monkeypatch):
    def boom(_a, _b):
        raise PermissionError("locked")
    monkeypatch.setattr(backups.os, "replace", boom)
    with pytest.raises(PermissionError):
        backups._write_bytes(proj / "Pages" / "X.content", b"data")
    assert not list(proj.rglob("*.tmp")) and not (proj / "Pages" / "X.content").exists()


def test_list_runs_newest_first_and_by_project(proj, env):
    assert backups.list_runs() == []
    a = BackupRun(proj, label="one")
    a.save(proj / "B.json")
    a.close()
    b = BackupRun(proj, label="two")
    b.save(proj / "Pages" / "A.content")
    b.close()
    runs = backups.list_runs()
    assert [r["label"] for r in runs] == ["two", "one"] and runs[0]["replaced"] == ["Pages/A.content"]
    assert backups.list_runs("Hmi") == runs and backups.list_runs("Other") == []


def test_list_runs_skips_folders_without_a_manifest(proj):
    run = BackupRun(proj)
    run.save(proj / "B.json")
    run.close()
    (run.folder.parent / "junk").mkdir()
    assert len(backups.list_runs()) == 1


def test_restore_copies_back_and_saves_the_state_before(proj):
    run = BackupRun(proj, label="bundle x")
    run.save(proj / "B.json")
    (proj / "B.json").write_text("after the bundle", encoding="utf-8")
    (proj / "Made.content").write_text("made", encoding="utf-8")
    run.created_file(proj / "Made.content")
    run.close()
    res = backups.restore(run.folder)
    assert res["restored"] == ["B.json"] and res["removed"] == [] and (proj / "Made.content").exists()
    assert (proj / "B.json").read_text(encoding="utf-8") == "original B"
    assert (Path(res["state_before_restore"]) / "files" / "B.json").read_text(encoding="utf-8") == "after the bundle"
    res2 = backups.restore(run.folder, remove_created=True)
    assert res2["removed"] == ["Made.content"] and not (proj / "Made.content").exists()


def test_restore_refuses_what_is_not_a_run_folder(proj, env):
    with pytest.raises(ValueError, match="not a backup run folder"):
        backups.restore(env["tmp"])


def test_restore_refuses_when_the_project_is_gone(proj):
    run = BackupRun(proj)
    run.save(proj / "B.json")
    run.close()
    import shutil
    shutil.rmtree(proj)
    with pytest.raises(ValueError, match="no longer exists"):
        backups.restore(run.folder)


def test_restore_refuses_when_a_copy_is_missing(proj):
    run = BackupRun(proj)
    run.save(proj / "B.json")
    run.close()
    (run.folder / "files" / "B.json").unlink()
    with pytest.raises(ValueError, match="lacks its copy"):
        backups.restore(run.folder)
