"""common/corpus.py: the list of public repositories and the download (git itself is replaced by a stand-in)."""
import subprocess

import pytest

from twincat_visu_mcp.common import corpus


def test_the_list_is_shipped_and_well_formed():
    rows = corpus.repositories()
    assert len(rows) > 300
    assert all(set(r) == {"repo", "category", "te2000_version", "te2000_pages", "tcvis", "licence"} for r in rows)
    assert all(r["repo"].count("/") == 1 and " " not in r["repo"] for r in rows)
    assert len({r["repo"].lower() for r in rows}) == len(rows)
    assert {r["category"] for r in rows} == {"TE2000", "TF1800", "TE2000+TF1800"}
    assert any(r["repo"] == "Beckhoff/TE2000_Client_Samples" for r in rows)


def test_filters():
    every, te, tf = corpus.repositories(), corpus.repositories("te2000"), corpus.repositories("tf1800")
    assert 0 < len(te) < len(every) and 0 < len(tf) < len(every)
    assert all("TE2000" in r["category"] for r in te) and all("TF1800" in r["category"] for r in tf)
    v14 = corpus.repositories("te2000", "1.14")
    assert 0 < len(v14) < len(te) and all("1.14" in r["te2000_version"].split() for r in v14)
    assert corpus.repositories("TE2000") == te
    with pytest.raises(ValueError, match="category must be"):
        corpus.repositories("codesys")


@pytest.mark.parametrize("path,want", [
    ("Hmi/Pages/Main.content", True), ("Desktop.view", True), ("UC/Valve.usercontrol", True), ("UC/Valve.usercontrol.json", True),
    ("Plc/Visus/Main.TcVIS", True), ("Hmi/Hmi.hmiproj", True), ("Hmi/packages.config", True), ("LICENSE", True), ("LICENSE.md", True),
    ("COPYING", True), ("licence.txt", True), ("sub/LICENSE", False), ("Hmi/Packages/X/Y.content", False), ("node_modules/a/b.view", False),
    ("Hmi/bin/Main.content", False), ("README.md", False), ("Plc/MAIN.TcPOU", False), ("Hmi/Themes/Base/Style.css", False),
    ("Hmi/tsconfig.json", False), ("Hmi/Pages/Main.content.bak", False), ("LICENSES", False),
])
def test_wanted(path, want):
    assert corpus.wanted(path) is want


def test_folder_name():
    assert corpus.folder_name("Beckhoff/TE2000_Client_Samples") == "Beckhoff__TE2000_Client_Samples"


class FakeGit:
    """Stands in for git: 'clones' by creating the folder, lists a fixed tree, 'checks out' by writing files."""

    def __init__(self, tree, fail_clone=(), fail_checkout=()):
        self.tree, self.fail_clone, self.fail_checkout = tree, set(fail_clone), set(fail_checkout)
        self.calls = []

    def __call__(self, args, cwd=None, timeout=300, inp=None):
        self.calls.append(args[0])
        ok = lambda out="": subprocess.CompletedProcess(args, 0, out, "")
        bad = lambda err: subprocess.CompletedProcess(args, 1, "", err)
        if args[0] == "clone":
            url, dest = args[-2], args[-1]
            if any(name in url for name in self.fail_clone):
                return bad("fatal: repository not found")
            from pathlib import Path
            (Path(dest) / ".git").mkdir(parents=True)
            (Path(dest) / ".git" / "HEAD").write_text("ref", encoding="utf-8")
            return ok()
        if args[0] == "rev-parse":
            return ok("abc123\n")
        if args[0] == "log":
            return ok("2026-11-19\n")
        if args[0] == "ls-tree":
            return ok("\0".join(self.tree) + "\0")
        if args[0] == "checkout":
            if any(name in str(cwd) for name in self.fail_checkout):
                return bad("error: pathspec did not match")
            for rel in inp.split("\0"):
                f = cwd / rel
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text("x", encoding="utf-8")
            return ok()
        raise AssertionError(f"unexpected git call {args}")


TREE = ["LICENSE", "README.md", "Hmi/Pages/Main.content", "Hmi/Hmi.hmiproj", "Hmi/Packages/P/Q.content", "Plc/Visu.TcVIS", "Plc/MAIN.TcPOU"]


@pytest.fixture
def three(monkeypatch):
    rows = [{"repo": f"owner/repo{i}", "category": "TE2000", "te2000_version": "1.14", "te2000_pages": 1, "tcvis": 0, "licence": "MIT"} for i in (1, 2, 3)]
    monkeypatch.setattr(corpus, "repositories", lambda category="all", version="": rows)
    monkeypatch.setattr(corpus.shutil, "which", lambda name: "git")
    return rows


def test_fetch_one_keeps_only_the_wanted_files(tmp_path, monkeypatch):
    git = FakeGit(TREE)
    monkeypatch.setattr(corpus, "_git", git)
    res = corpus.fetch_one("owner/repo1", tmp_path)
    assert res == {"repo": "owner/repo1", "status": "fetched", "files": 4, "note": ""}
    dest = tmp_path / "owner__repo1"
    assert sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()) == [
        "Hmi/Hmi.hmiproj", "Hmi/Pages/Main.content", "LICENSE", "Plc/Visu.TcVIS", "SOURCE.txt"]
    source = (dest / "SOURCE.txt").read_text(encoding="utf-8")
    assert source.startswith("https://github.com/owner/repo1\ncommit abc123\ncommit date 2026-11-19\n")
    assert git.calls == ["clone", "rev-parse", "log", "ls-tree", "checkout"]


def test_fetch_one_skips_what_is_there_and_cleans_half_done_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus, "_git", FakeGit(TREE))
    corpus.fetch_one("owner/repo1", tmp_path)
    assert corpus.fetch_one("owner/repo1", tmp_path)["status"] == "skipped"
    half = tmp_path / "owner__repo2"
    (half / "junk").mkdir(parents=True)
    (half / "junk" / "old.txt").write_text("x", encoding="utf-8")
    assert corpus.fetch_one("owner/repo2", tmp_path)["status"] == "fetched"
    assert not (half / "junk").exists()


@pytest.mark.parametrize("kwargs,note", [({"fail_clone": ["repo1"]}, "repository not found"), ({"fail_checkout": ["repo1"]}, "pathspec did not match")])
def test_fetch_one_failure_leaves_no_folder(tmp_path, monkeypatch, kwargs, note):
    monkeypatch.setattr(corpus, "_git", FakeGit(TREE, **kwargs))
    res = corpus.fetch_one("owner/repo1", tmp_path)
    assert res["status"] == "failed" and note in res["note"] and not (tmp_path / "owner__repo1").exists()


def test_fetch_one_survives_a_timeout(tmp_path, monkeypatch):
    def slow(args, cwd=None, timeout=300, inp=None):
        raise subprocess.TimeoutExpired("git", timeout)
    monkeypatch.setattr(corpus, "_git", slow)
    assert corpus.fetch_one("owner/repo1", tmp_path)["status"] == "failed"


def test_fetch_reports_progress_and_counts(tmp_path, monkeypatch, three):
    monkeypatch.setattr(corpus, "_git", FakeGit(TREE, fail_clone=["repo2"]))
    lines = []
    res = corpus.fetch(tmp_path / "examples", progress=lines.append)
    assert (res["repositories"], res["fetched"], res["skipped"], res["failed"]) == (3, 2, 0, 1)
    assert [x["repo"] for x in res["failed_list"]] == ["owner/repo2"]
    assert lines == ["[1/3] fetched owner/repo1 (4 files)", "[2/3] failed  owner/repo2 - fatal: repository not found", "[3/3] fetched owner/repo3 (4 files)"]
    again = corpus.fetch(tmp_path / "examples")
    assert (again["fetched"], again["skipped"], again["failed"]) == (0, 2, 1)


def test_fetch_limit(tmp_path, monkeypatch, three):
    monkeypatch.setattr(corpus, "_git", FakeGit(TREE))
    assert corpus.fetch(tmp_path, limit=2)["repositories"] == 2
    assert sorted(p.name for p in tmp_path.iterdir()) == ["owner__repo1", "owner__repo2"]


def test_fetch_without_git_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus.shutil, "which", lambda name: None)
    with pytest.raises(ValueError, match="git was not found"):
        corpus.fetch(tmp_path)


def test_fetched_folders_work_as_an_example_source(tmp_path, monkeypatch, three):
    from conftest import BTN, page_src
    from twincat_visu_mcp.te2000.examples import Library
    monkeypatch.setattr(corpus, "_git", FakeGit(TREE))
    corpus.fetch(tmp_path, limit=1)
    (tmp_path / "owner__repo1" / "Hmi" / "Pages" / "Main.content").write_text(page_src(f'<div id="b" data-tchmi-type="{BTN}"></div>'), encoding="utf-8")
    (tmp_path / "owner__repo1" / "LICENSE").write_text("MIT License", encoding="utf-8")
    lib = Library({"corpus": tmp_path})
    hit = lib.find(control="TcHmiButton")["hits"][0]
    assert hit["file"] == "owner__repo1/Hmi/Pages/Main.content" and hit["licence"]["name"] == "MIT" and hit["licence"]["file"] == "owner__repo1/LICENSE"
