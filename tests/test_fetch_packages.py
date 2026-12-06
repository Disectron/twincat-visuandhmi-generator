"""tools/fetch_test_packages.py: fetches Beckhoff's packages for the real-package tests and checks their content.

The download itself is replaced by a function that copies a synthetic package; nothing here needs a network.

Version history
  1.0  2026-12-06  First version.
"""
import importlib.util
import re
import shutil
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def fetcher():
    spec = importlib.util.spec_from_file_location("fetch_test_packages", REPO / "tools" / "fetch_test_packages.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ENTRIES = {"_rels/.rels": b"rels", "[Content_Types].xml": b"types", "Pkg.nuspec": b"<package/>",
           "runtimes/native1.12-tchmi/TcHmiLamp/Description.json": b'{"name": "TcHmiLamp"}', "README.md": b"readme"}


def nupkg(path, signature=b"signed by Beckhoff", entries=None, compression=zipfile.ZIP_DEFLATED, order=None):
    entries = dict(ENTRIES if entries is None else entries)
    if signature is not None:
        entries[".signature.p7s"] = signature
    names = order or list(entries)
    with zipfile.ZipFile(path, "w", compression) as z:
        for name in names:
            z.writestr(name, entries[name])
    return path


def test_the_digest_ignores_the_signature_the_compression_and_the_order(fetcher, tmp_path):
    """nuget.org adds its repository signature to every package: its copy must give the same digest."""
    a = fetcher.content_digest(nupkg(tmp_path / "a.nupkg"))
    b = fetcher.content_digest(nupkg(tmp_path / "b.nupkg", signature=b"signed by Beckhoff, countersigned by nuget.org",
                                     compression=zipfile.ZIP_STORED, order=[".signature.p7s"] + sorted(ENTRIES, reverse=True)))
    c = fetcher.content_digest(nupkg(tmp_path / "c.nupkg", signature=None))
    assert a == b == c and re.fullmatch(r"[0-9a-f]{64}", a)


@pytest.mark.parametrize("change", [
    {"runtimes/native1.12-tchmi/TcHmiLamp/Description.json": b'{"name": "TcHmiLamp2"}'},      # a changed file
    {"extra.txt": b"x"},                                                                     # a file more
    {"README.md": None},                                                                     # a file less
])
def test_the_digest_changes_with_any_file(fetcher, tmp_path, change):
    entries = {**ENTRIES, **change}
    entries = {k: v for k, v in entries.items() if v is not None}
    assert fetcher.content_digest(nupkg(tmp_path / "x.nupkg", entries=entries)) != fetcher.content_digest(nupkg(tmp_path / "a.nupkg"))


def test_a_renamed_file_changes_the_digest(fetcher, tmp_path):
    renamed = {("runtimes/Description.json" if k.endswith("Description.json") else k): v for k, v in ENTRIES.items()}
    assert fetcher.content_digest(nupkg(tmp_path / "r.nupkg", entries=renamed)) != fetcher.content_digest(nupkg(tmp_path / "a.nupkg"))


def packages_for(fetcher, source):
    return [("Beckhoff.TwinCAT.HMI.Controls", "1.2.3", fetcher.content_digest(source))]


def copier(source, calls):
    def get(url, target):
        calls.append(url)
        shutil.copy(source, target)
    return get


def test_fetch_downloads_checks_and_unpacks(fetcher, tmp_path, capsys):
    source = nupkg(tmp_path / "source.nupkg")
    calls = []
    dest = fetcher.fetch(tmp_path / "pkgs", packages_for(fetcher, source), copier(source, calls))
    folder = dest / "Beckhoff.TwinCAT.HMI.Controls.1.2.3"
    assert calls == ["https://www.nuget.org/api/v2/package/Beckhoff.TwinCAT.HMI.Controls/1.2.3"]
    assert (folder / "Beckhoff.TwinCAT.HMI.Controls.1.2.3.nupkg").is_file()
    assert (folder / "runtimes" / "native1.12-tchmi" / "TcHmiLamp" / "Description.json").read_bytes() == b'{"name": "TcHmiLamp"}'
    assert (folder / ".unpacked").read_text(encoding="utf-8") == fetcher.content_digest(source)
    out = capsys.readouterr().out
    assert "[1/1] downloading Beckhoff.TwinCAT.HMI.Controls.1.2.3 from https://www.nuget.org/" in out
    assert "content checked, 6 files unpacked, 1 Description.json" in out


def test_fetch_does_not_download_a_package_that_is_there(fetcher, tmp_path, capsys):
    source = nupkg(tmp_path / "source.nupkg")
    calls = []
    fetcher.fetch(tmp_path / "pkgs", packages_for(fetcher, source), copier(source, calls))
    fetcher.fetch(tmp_path / "pkgs", packages_for(fetcher, source), copier(source, calls))
    assert len(calls) == 1 and "[1/1] Beckhoff.TwinCAT.HMI.Controls.1.2.3 already there" in capsys.readouterr().out


def test_fetch_downloads_again_when_the_pinned_content_changed(fetcher, tmp_path):
    first, second = nupkg(tmp_path / "first.nupkg"), nupkg(tmp_path / "second.nupkg", entries={**ENTRIES, "README.md": b"new"})
    calls = []
    fetcher.fetch(tmp_path / "pkgs", packages_for(fetcher, first), copier(first, calls))
    fetcher.fetch(tmp_path / "pkgs", packages_for(fetcher, second), copier(second, calls))
    assert len(calls) == 2
    assert (tmp_path / "pkgs" / "Beckhoff.TwinCAT.HMI.Controls.1.2.3" / "README.md").read_bytes() == b"new"


def test_fetch_refuses_other_content_and_leaves_nothing_behind(fetcher, tmp_path):
    good, other = nupkg(tmp_path / "good.nupkg"), nupkg(tmp_path / "other.nupkg", entries={**ENTRIES, "README.md": b"changed"})
    with pytest.raises(ValueError) as e:
        fetcher.fetch(tmp_path / "pkgs", packages_for(fetcher, good), copier(other, []))
    assert f"content digest {fetcher.content_digest(other)}, expected {fetcher.content_digest(good)}. Not used." in str(e.value)
    assert not (tmp_path / "pkgs" / "Beckhoff.TwinCAT.HMI.Controls.1.2.3").exists()


@pytest.mark.parametrize("name", ["../outside.txt", "a/../../outside.txt"])
def test_an_entry_that_would_leave_the_folder_is_refused(fetcher, tmp_path, name):
    evil = tmp_path / "evil.nupkg"
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr(name, "x")
    with pytest.raises(ValueError, match="would be written outside"):
        fetcher.safe_extract(evil, tmp_path / "into")
    assert not (tmp_path / "outside.txt").exists()


def test_pinned_packages_are_the_ones_the_tests_name(fetcher):
    assert [(p, v) for p, v, _ in fetcher.PACKAGES] == [("Beckhoff.TwinCAT.HMI.Framework", "14.3.500"), ("Beckhoff.TwinCAT.HMI.Controls", "14.4.64")]
    assert all(re.fullmatch(r"[0-9a-f]{64}", d) for _, _, d in fetcher.PACKAGES)
    text = (REPO / "tests" / "test_real_packages.py").read_text(encoding="utf-8")
    assert "Framework 14.3.500 and Controls 14.4.64" in text


def test_main(fetcher, tmp_path, capsys, monkeypatch):
    source = nupkg(tmp_path / "source.nupkg")
    assert fetcher.main([]) == 2 and "Fetch the two Beckhoff" in capsys.readouterr().err
    assert fetcher.main(["--digest", str(source)]) == 0 and capsys.readouterr().out.strip() == fetcher.content_digest(source)
    monkeypatch.setattr(fetcher, "PACKAGES", packages_for(fetcher, source))
    monkeypatch.setattr(fetcher, "download", copier(source, []))
    assert fetcher.main([str(tmp_path / "pkgs")]) == 0 and "packages are in" in capsys.readouterr().out
    monkeypatch.setattr(fetcher, "PACKAGES", [("Beckhoff.TwinCAT.HMI.Controls", "1.2.3", "0" * 64)])
    assert fetcher.main([str(tmp_path / "pkgs2")]) == 1 and "FAILED:" in capsys.readouterr().out
