"""common/corpus.py: the list of public repositories and the download (git itself is replaced by a stand-in)."""
import hashlib
import subprocess
from pathlib import Path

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


# ---------------------------------------------------------------------------------- names and paths

@pytest.mark.parametrize("path", ["Main.content", "Hmi/Pages/Main.content", "TwinCAT 3/My HMI/Start Page.content", "a/b.c/d-e_f (1).view",
                                  "Ünïcode/Füllstand.content", "Hmi/.hidden/x.view", "COM10/x.view", "console/x.view", "Hmi/nul_page.content"])
def test_safe_relpath_keeps_ordinary_names(path):
    assert corpus.safe_relpath(path) == path


@pytest.mark.parametrize("path", ["", "/abs/x.content", "../x.content", "a/../x.content", "a/./x.content", "a//x.content", "a\\b.content",
                                  "C:/x.content", "a/b:c.content", "a/what?.content", "a/star*.view", 'a/quo"te.view', "a/<x>.view", "a/pipe|.view",
                                  "a/trailing ./x.view", "a/trailing /x.view", "a/x.view.", "a/x.view ", "CON/x.view", "a/nul.content", "a/NUL",
                                  "a/Aux.view", "a/com1.txt/x.view", "a/LPT9.content", "a/tab\tname.view", "a/new\nline.view"])
def test_safe_relpath_refuses_what_windows_cannot_store(path):
    assert corpus.safe_relpath(path) is None


def test_long_path_prefix_only_on_windows(tmp_path):
    plain = corpus.long_path(tmp_path / "a" / "b.content", windows=False)
    assert plain == str((tmp_path / "a" / "b.content").absolute()) and not plain.startswith("\\\\?\\")
    assert corpus.long_path(tmp_path / "a" / "b.content", windows=True) == "\\\\?\\" + plain


# ------------------------------------------------------------------------------------ git output parsing

def test_parse_tree_takes_regular_files_only():
    listing = ("100644 blob aaa\tLICENSE\0" "100755 blob bbb\tHmi/Pages/Main Page.content\0" "120000 blob ccc\tlink.content\0"
               "160000 commit ddd\tsubmodule\0" "100644 blob eee\tname\twith tab.view\0" "garbage\0" "\0")
    assert corpus.parse_tree(listing) == [("aaa", "LICENSE"), ("bbb", "Hmi/Pages/Main Page.content"), ("eee", "name\twith tab.view")]
    assert corpus.parse_tree("") == []


def batch(*items):
    out = b""
    for oid, kind, content in items:
        out += f"{oid} missing\n".encode() if content is None else f"{oid} {kind} {len(content)}\n".encode() + content + b"\n"
    return out


def test_parse_batch_reads_contents_exactly():
    raw = b"line 1\r\nline 2\n\x00\xff binary \n"
    data = batch(("a1", "blob", b"hello"), ("b2", "blob", b""), ("c3", "blob", raw), ("d4", "blob", None), ("e5", "tree", b"xx"), ("f6", "blob", b"last"))
    got = corpus.parse_batch(data, ["a1", "b2", "c3", "d4", "e5", "f6"])
    assert got == {"a1": b"hello", "b2": b"", "c3": raw, "d4": None, "e5": None, "f6": b"last"}


def test_parse_batch_same_object_asked_twice():
    assert corpus.parse_batch(batch(("a1", "blob", b"x"), ("a1", "blob", b"x")), ["a1", "a1"]) == {"a1": b"x"}


@pytest.mark.parametrize("data,message", [
    (b"", "ends before object"), (b"a1 blob 5\nhel", "shorter than the stated size"), (b"a1 blob five\nhello\n", "unexpected header"),
    (b"fatal: not a git repository\n", "unexpected header"), (batch(("a1", "blob", b"x")), "ends before object"),
])
def test_parse_batch_refuses_output_of_another_form(data, message):
    with pytest.raises(ValueError, match=message):
        corpus.parse_batch(data, ["a1", "b2"])


# ------------------------------------------------------------------------------------------- fetch_one

def oid_of(path):
    return hashlib.sha1(path.encode("utf-8")).hexdigest()


class FakeGit:
    """Stands in for git. `files` maps repository paths to contents; nothing is read from the network."""

    def __init__(self, files, fail_clone=(), fail_prefetch=False, fail_read=False, missing=(), extra_tree=""):
        self.files, self.fail_clone, self.fail_prefetch, self.fail_read = files, set(fail_clone), fail_prefetch, fail_read
        self.missing, self.extra_tree = set(missing), extra_tree
        self.calls, self.prefetched = [], []

    @staticmethod
    def _command(args):
        rest = list(args)
        while rest and rest[0] == "-c":
            rest = rest[2:]
        return rest

    def text(self, args, cwd=None, timeout=300, inp=None):
        rest = self._command(args)
        self.calls.append(rest[0])
        ok = lambda out="": subprocess.CompletedProcess(args, 0, out, "")
        bad = lambda err: subprocess.CompletedProcess(args, 1, "", err)
        if rest[0] == "clone":
            assert "--bare" in rest, "the download must never create a working tree"
            url, dest = rest[-2], rest[-1]
            if any(name in url for name in self.fail_clone):
                return bad("Cloning into bare repository ...\nremote: Repository not found.\nfatal: repository not found")
            Path(dest).mkdir(parents=True)
            (Path(dest) / "HEAD").write_text("ref: refs/heads/main", encoding="utf-8")
            return ok()
        if rest[0] == "rev-parse":
            return ok("abc123\n")
        if rest[0] == "log":
            return ok("2026-11-19\n")
        if rest[0] == "ls-tree":
            return ok("".join(f"100644 blob {oid_of(p)}\t{p}\0" for p in self.files) + self.extra_tree)
        if rest[0] == "fetch":
            if self.fail_prefetch:
                return bad("error: unknown option `stdin'")
            self.prefetched += inp.split()
            return ok()
        raise AssertionError(f"unexpected git call {rest}")

    def binary(self, args, cwd=None, timeout=900, inp=b""):
        rest = self._command(args)
        self.calls.append(rest[0])
        assert rest[:2] == ["cat-file", "--batch"]
        if self.fail_read:
            return subprocess.CompletedProcess(args, 128, b"", b"fatal: unable to read object")
        by_oid = {oid_of(p): (None if p in self.missing else c) for p, c in self.files.items()}
        out = b""
        for oid in inp.decode("ascii").split():
            c = by_oid.get(oid)
            out += f"{oid} missing\n".encode() if c is None else f"{oid} blob {len(c)}\n".encode() + c + b"\n"
        return subprocess.CompletedProcess(args, 0, out, b"")


PAGE = b'<div id="Main" data-tchmi-type="TcHmi.Controls.System.TcHmiContent">\r\n</div>'
FILES = {"LICENSE": b"MIT License\n", "README.md": b"readme", "Hmi/Pages/Main.content": PAGE, "Hmi/Hmi.hmiproj": b"<Project/>",
         "Hmi/Packages/P/Q.content": b"package page", "Plc/Visu.TcVIS": b"\xef\xbb\xbf<TcPlcObject/>\x00", "Plc/MAIN.TcPOU": b"pou"}


def use(monkeypatch, git):
    monkeypatch.setattr(corpus, "_git", git.text)
    monkeypatch.setattr(corpus, "_git_bytes", git.binary)
    return git


def files_in(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def test_fetch_one_writes_only_the_wanted_files_byte_for_byte(tmp_path, monkeypatch):
    git = use(monkeypatch, FakeGit(FILES))
    res = corpus.fetch_one("owner/repo1", tmp_path)
    assert res == {"repo": "owner/repo1", "status": "fetched", "files": 4, "note": ""}
    dest = tmp_path / "owner__repo1"
    assert files_in(dest) == ["Hmi/Hmi.hmiproj", "Hmi/Pages/Main.content", "LICENSE", "Plc/Visu.TcVIS", "SOURCE.txt"]
    assert (dest / "Hmi" / "Pages" / "Main.content").read_bytes() == PAGE
    assert (dest / "Plc" / "Visu.TcVIS").read_bytes() == b"\xef\xbb\xbf<TcPlcObject/>\x00"
    source = (dest / "SOURCE.txt").read_text(encoding="utf-8")
    assert source.startswith("https://github.com/owner/repo1\ncommit abc123\ncommit date 2026-11-19\n")


def test_fetch_one_never_asks_git_for_a_working_tree(tmp_path, monkeypatch):
    git = use(monkeypatch, FakeGit(FILES))
    corpus.fetch_one("owner/repo1", tmp_path)
    assert git.calls == ["clone", "rev-parse", "log", "ls-tree", "fetch", "cat-file"]
    assert "checkout" not in git.calls


def test_fetch_one_prefetches_exactly_the_wanted_objects(tmp_path, monkeypatch):
    git = use(monkeypatch, FakeGit(FILES))
    corpus.fetch_one("owner/repo1", tmp_path)
    assert sorted(git.prefetched) == sorted(oid_of(p) for p in ("LICENSE", "Hmi/Pages/Main.content", "Hmi/Hmi.hmiproj", "Plc/Visu.TcVIS"))


def test_fetch_one_removes_its_work_folders(tmp_path, monkeypatch):
    use(monkeypatch, FakeGit(FILES))
    corpus.fetch_one("owner/repo1", tmp_path)
    assert list((tmp_path / corpus.WORK_DIR).iterdir()) == []
    assert not (tmp_path / corpus.LOG_NAME).exists()


def test_fetch_one_skips_what_is_there_and_cleans_half_done_folders(tmp_path, monkeypatch):
    use(monkeypatch, FakeGit(FILES))
    corpus.fetch_one("owner/repo1", tmp_path)
    assert corpus.fetch_one("owner/repo1", tmp_path) == {"repo": "owner/repo1", "status": "skipped", "files": 0, "note": "already fetched"}
    half = tmp_path / "owner__repo2"
    (half / "junk").mkdir(parents=True)
    (half / "junk" / "old.txt").write_text("x", encoding="utf-8")
    stale = tmp_path / corpus.WORK_DIR / "owner__repo2.git"
    stale.mkdir(parents=True)
    (stale / "HEAD").write_text("old", encoding="utf-8")
    assert corpus.fetch_one("owner/repo2", tmp_path)["status"] == "fetched"
    assert not (half / "junk").exists() and (half / "SOURCE.txt").is_file()


def test_fetch_one_works_without_the_batched_fetch(tmp_path, monkeypatch):
    use(monkeypatch, FakeGit(FILES, fail_prefetch=True))
    res = corpus.fetch_one("owner/repo1", tmp_path)
    assert (res["status"], res["files"], res["note"]) == ("fetched", 4, "")
    assert "batched fetch failed" in (tmp_path / corpus.LOG_NAME).read_text(encoding="utf-8")


def test_fetch_one_clone_failure_is_reported_and_logged_in_full(tmp_path, monkeypatch):
    use(monkeypatch, FakeGit(FILES, fail_clone=["repo1"]))
    res = corpus.fetch_one("owner/repo1", tmp_path)
    assert res == {"repo": "owner/repo1", "status": "failed", "files": 0, "note": "clone: fatal: repository not found"}
    assert not (tmp_path / "owner__repo1").exists()
    log = (tmp_path / corpus.LOG_NAME).read_text(encoding="utf-8")
    assert "=== owner/repo1 - clone" in log and "remote: Repository not found." in log


def test_fetch_one_read_failure(tmp_path, monkeypatch):
    use(monkeypatch, FakeGit(FILES, fail_read=True))
    res = corpus.fetch_one("owner/repo1", tmp_path)
    assert res["status"] == "failed" and res["note"] == "read objects: fatal: unable to read object"
    assert not (tmp_path / "owner__repo1").exists() and list((tmp_path / corpus.WORK_DIR).iterdir()) == []


def test_fetch_one_leaves_out_single_files_instead_of_failing(tmp_path, monkeypatch):
    files = dict(FILES)
    files.update({"Hmi/Pages/what?.content": b"bad name", "Hmi/Pages/Aux.content": b"device name", "Hmi/pages/main.content": b"case twin",
                  "Hmi/Pages/Gone.content": b"gone", "Hmi/Pages/Big.content": b"x" * 200})
    monkeypatch.setattr(corpus, "MAX_FILE_BYTES", 100)
    use(monkeypatch, FakeGit(files, missing=["Hmi/Pages/Gone.content"]))
    res = corpus.fetch_one("owner/repo1", tmp_path)
    assert res["status"] == "fetched" and res["files"] == 4
    assert res["note"] == ("2 file(s) with a name Windows cannot store left out; 1 file(s) differing only in upper / lower case from another left out; "
                           "1 file(s) git could not deliver left out; 1 file(s) larger than 0 MB left out")
    dest = tmp_path / "owner__repo1"
    assert files_in(dest) == ["Hmi/Hmi.hmiproj", "Hmi/Pages/Main.content", "LICENSE", "Plc/Visu.TcVIS", "SOURCE.txt"]
    source = (dest / "SOURCE.txt").read_text(encoding="utf-8")
    assert "left out (with a name Windows cannot store): Hmi/Pages/what?.content" in source and "Hmi/pages/main.content" in source
    assert "fetched with files left out" in (tmp_path / corpus.LOG_NAME).read_text(encoding="utf-8")


def test_fetch_one_ignores_links_and_submodules(tmp_path, monkeypatch):
    extra = f"120000 blob {oid_of('x')}\tHmi/Pages/Link.content\0160000 commit {oid_of('y')}\tHmi/Pages/Sub.content\0"
    use(monkeypatch, FakeGit(FILES, extra_tree=extra))
    assert corpus.fetch_one("owner/repo1", tmp_path)["files"] == 4


def test_fetch_one_of_a_repository_without_wanted_files(tmp_path, monkeypatch):
    git = use(monkeypatch, FakeGit({"README.md": b"readme", "src/main.py": b"code"}))
    res = corpus.fetch_one("owner/repo1", tmp_path)
    assert (res["status"], res["files"]) == ("fetched", 0)
    assert files_in(tmp_path / "owner__repo1") == ["SOURCE.txt"] and "cat-file" not in git.calls


def test_fetch_one_reads_in_chunks(tmp_path, monkeypatch):
    files = {f"Pages/P{i:03}.content": f"page {i}".encode() for i in range(25)}
    monkeypatch.setattr(corpus, "READ_CHUNK", 10)
    git = use(monkeypatch, FakeGit(files))
    assert corpus.fetch_one("owner/repo1", tmp_path)["files"] == 25
    assert git.calls.count("cat-file") == 3
    assert (tmp_path / "owner__repo1" / "Pages" / "P024.content").read_bytes() == b"page 24"


def test_fetch_one_survives_a_timeout(tmp_path, monkeypatch):
    def slow(args, cwd=None, timeout=300, inp=None):
        raise subprocess.TimeoutExpired("git", timeout)
    monkeypatch.setattr(corpus, "_git", slow)
    res = corpus.fetch_one("owner/repo1", tmp_path)
    assert res["status"] == "failed" and "did not finish within" in res["note"]


# ------------------------------------------------------------------------------------------------ fetch

@pytest.fixture
def three(monkeypatch):
    rows = [{"repo": f"owner/repo{i}", "category": "TE2000", "te2000_version": "1.14", "te2000_pages": 1, "tcvis": 0, "licence": "MIT"} for i in (1, 2, 3)]
    monkeypatch.setattr(corpus, "repositories", lambda category="all", version="": rows)
    monkeypatch.setattr(corpus.shutil, "which", lambda name: "git")
    return rows


def test_fetch_reports_progress_and_counts(tmp_path, monkeypatch, three):
    use(monkeypatch, FakeGit(FILES, fail_clone=["repo2"]))
    lines = []
    dest = tmp_path / "examples"
    res = corpus.fetch(dest, progress=lines.append)
    assert (res["repositories"], res["fetched"], res["skipped"], res["failed"]) == (3, 2, 0, 1)
    assert [x["repo"] for x in res["failed_list"]] == ["owner/repo2"] and res["log"] == str(dest / corpus.LOG_NAME)
    assert lines == ["[1/3] fetched owner/repo1 (4 files)", "[2/3] failed  owner/repo2 - clone: fatal: repository not found",
                     "[3/3] fetched owner/repo3 (4 files)"]
    assert not (dest / corpus.WORK_DIR).exists()
    again = corpus.fetch(dest)
    assert (again["fetched"], again["skipped"], again["failed"]) == (0, 2, 1)


def test_fetch_progress_names_files_left_out(tmp_path, monkeypatch, three):
    use(monkeypatch, FakeGit(dict(FILES, **{"Hmi/Pages/a:b.content": b"x"})))
    lines = []
    res = corpus.fetch(tmp_path, limit=1, progress=lines.append)
    assert lines == ["[1/1] fetched owner/repo1 (4 files) - 1 file(s) with a name Windows cannot store left out"]
    assert res["failed"] == 0 and res["log"] is not None


def test_fetch_without_failures_has_no_log(tmp_path, monkeypatch, three):
    use(monkeypatch, FakeGit(FILES))
    assert corpus.fetch(tmp_path)["log"] is None


def test_fetch_limit(tmp_path, monkeypatch, three):
    use(monkeypatch, FakeGit(FILES))
    assert corpus.fetch(tmp_path, limit=2)["repositories"] == 2
    assert sorted(p.name for p in tmp_path.iterdir()) == ["owner__repo1", "owner__repo2"]


def test_fetch_without_git_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus.shutil, "which", lambda name: None)
    with pytest.raises(ValueError, match="git was not found"):
        corpus.fetch(tmp_path)


def test_fetched_folders_work_as_an_example_source(tmp_path, monkeypatch, three):
    from conftest import BTN, page_src
    from twincat_visu_mcp.te2000.examples import Library
    page = page_src(f'<div id="b" data-tchmi-type="{BTN}"></div>').encode("utf-8")
    use(monkeypatch, FakeGit(dict(FILES, **{"Hmi/Pages/Main.content": page})))
    corpus.fetch(tmp_path, limit=1)
    leftover = tmp_path / corpus.WORK_DIR / "crashed.files" / "Pages"
    leftover.mkdir(parents=True)
    (leftover / "Half.content").write_bytes(page)
    lib = Library({"corpus": tmp_path})
    hits = lib.find(control="TcHmiButton")["hits"]
    assert [h["file"] for h in hits] == ["owner__repo1/Hmi/Pages/Main.content"], "the download's work folder must not be searched"
    assert hits[0]["licence"]["name"] == "MIT" and hits[0]["licence"]["file"] == "owner__repo1/LICENSE"
