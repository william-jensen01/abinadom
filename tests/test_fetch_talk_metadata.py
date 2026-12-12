"""scripts/fetch_talk_metadata.py installs talk-metadata-generated-sci<N>-pv<V> in $SCI_DB_DIR/talk-metadata/<name>/.

Every case runs main() in-process against a local fake of GitHub's release downloads and release list
(talk_metadata_server.py), passed with --base-url and --api-url; nothing here touches the network. A failed run
leaves talk-metadata/ exactly as it was.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import fetch_talk_metadata  # noqa: E402
from tests.sci_server import closed_port_url, tree_files  # noqa: E402
from tests.talk_metadata_server import (TalkMetaServer, make_tar, name_for, release_files,  # noqa: E402
                                        release_tar, sums_for)

PV = fetch_talk_metadata.TALK_METADATA_PROMPT_VERSION
N55, N56 = name_for(55, PV), name_for(56, PV)


@pytest.fixture
def vol(tmp_path, monkeypatch):
    monkeypatch.setenv("SCI_DB_DIR", str(tmp_path))
    return tmp_path


def fetch(s, *args):
    return fetch_talk_metadata.main([*map(str, args), "--base-url", s.base, "--api-url", s.api])


def meta(vol):
    d = vol / "talk-metadata"
    return tree_files(d) if d.exists() else {}


def want(n, **kw):
    return release_files(n, PV, **kw)


def test_release_name_uses_pinned_prompt_version():
    assert fetch_talk_metadata.release_name(55) == f"talk-metadata-generated-sci55-pv{PV}"


def test_installs_release_for_n(vol, capsys):
    with TalkMetaServer({N55: release_tar(55, PV)}) as s:
        assert fetch(s, "--version", 55) == 0
    assert meta(vol) == want(55), sorted(meta(vol))
    assert "Installed" in capsys.readouterr().out


def test_installed_release_not_downloaded_again(vol, capsys):
    with TalkMetaServer({N55: release_tar(55, PV)}) as s:
        assert fetch(s, "--version", 55) == 0
        s.log.clear()
        s.releases[N55] = release_tar(55, PV, tag="v2")
        s.sums[N55] = sums_for(N55, s.releases[N55])
        assert fetch(s, "--version", 55) == 0
        assert s.log == [], f"an installed release must not be asked for again: {s.log}"
    assert meta(vol) == want(55)
    assert "already installed" in capsys.readouterr().out


def test_force_downloads_again(vol):
    with TalkMetaServer({N55: release_tar(55, PV)}) as s:
        assert fetch(s, "--version", 55) == 0
        s.releases[N55] = release_tar(55, PV, tag="v2")
        s.sums[N55] = sums_for(N55, s.releases[N55])
        assert fetch(s, "--version", 55, "--force") == 0
        assert len(s.tar_downloads(N55)) == 2
    assert meta(vol) == want(55, tag="v2")


def bad_releases():
    good = release_tar(55, PV, tag="bad")
    name = N55
    d = (f"{name}/", f"{name}/talks/")
    files = release_files(55, PV)
    return {
        "checksum mismatch": (good, sums_for(name, b"something else")),
        "wrong sci_release": (release_tar(55, PV, sci_release=54), None),
        "wrong prompt_version": (release_tar(55, PV, prompt_version=PV + 1), None),
        "absolute path": (make_tar({**files, "/etc/evil": b"x"}, dirs=d), None),
        "dot-dot": (make_tar({**files, f"{name}/../evil": b"x"}, dirs=d), None),
        "symlink": (make_tar(files, dirs=d, symlinks={f"{name}/talks/9.json": "/etc/passwd"}), None),
        "hardlink": (make_tar(files, dirs=d, hardlinks={f"{name}/talks/9.json": "/etc/passwd"}), None),
        "outside the release folder": (make_tar({**files, "other/x.json": b"x"}, dirs=d), None),
        "no manifest": (make_tar({k: v for k, v in files.items() if not k.endswith("manifest.json")}, dirs=d), None),
        "not a tarball": (b"not a tarball at all", None),
        "a file where a folder goes": (make_tar({f"{name}/talks": b"x", **files}, dirs=(f"{name}/",)), None),
    }


@pytest.mark.parametrize("case", list(bad_releases()))
@pytest.mark.parametrize("existing", [False, True], ids=["fresh", "over-installed"])
def test_bad_release_leaves_folder_untouched(vol, capsys, case, existing):
    tar, sums = bad_releases()[case]
    with TalkMetaServer({N55: release_tar(55, PV)}) as s:
        if existing:
            assert fetch(s, "--version", 55) == 0
        before = meta(vol)
        s.releases[N55] = tar
        s.sums[N55] = sums or sums_for(N55, tar)
        code = fetch(s, "--version", 55, "--force")
    assert code == 1, f"{case}: must fail"
    assert meta(vol) == before, f"{case}: talk-metadata/ changed: {sorted(meta(vol))}"
    assert "error:" in capsys.readouterr().err


def test_no_release_at_all_is_not_an_error(vol, capsys):
    other = vol / "talk-metadata" / "keep"
    other.mkdir(parents=True)
    (other / "f").write_text("x")
    with TalkMetaServer({name_for(55, PV + 1): release_tar(55, PV + 1), name_for(57, PV): release_tar(57, PV)}) as s:
        assert fetch(s, "--version", 56) == 0
        assert s.tar_downloads() == []
    assert meta(vol) == {"keep/f": b"x"}
    assert "without generated metadata" in capsys.readouterr().out


def test_no_release_for_n_installs_newest_earlier(vol, capsys):
    rel = {name_for(n, PV): release_tar(n, PV) for n in (52, 55, 53)}
    rel[name_for(55, PV + 1)] = release_tar(55, PV + 1)
    with TalkMetaServer(rel) as s:
        assert fetch(s, "--version", 56) == 0
        assert s.tar_downloads() == [f"/download/{N55}/{N55}.tar.gz"]
    assert meta(vol) == want(55)
    out = capsys.readouterr().out
    assert N55 in out and "SCI 56" in out, out


def test_earlier_release_skips_drafts_and_pages(vol):
    rel = {name_for(n, PV): release_tar(n, PV) for n in (53, 55)}
    filler = [f"unrelated-{i}" for i in range(250)]
    with TalkMetaServer(rel, listed=filler, drafts={N55}) as s:
        assert fetch(s, "--version", 56) == 0
        assert len(s.list_pages()) >= 3, s.list_pages()
    assert set(meta(vol)) == set(want(53))


def test_earlier_release_already_installed(vol, capsys):
    with TalkMetaServer({N55: release_tar(55, PV)}) as s:
        assert fetch(s, "--version", 55) == 0
        s.log.clear()
        assert fetch(s, "--version", 56) == 0
        assert s.tar_downloads() == []
    assert meta(vol) == want(55)
    assert "already installed" in capsys.readouterr().out


def test_network_error_fails_and_leaves_folder(vol, capsys):
    with TalkMetaServer({N55: release_tar(55, PV)}) as s:
        assert fetch(s, "--version", 55) == 0
    before = meta(vol)
    dead = closed_port_url()
    code = fetch_talk_metadata.main(["--version", "55", "--force", "--base-url", dead, "--api-url", dead])
    assert code == 1 and meta(vol) == before
    assert "could not reach" in capsys.readouterr().err


def test_offline_with_earlier_release_installed_warns_and_keeps_it(vol, capsys):
    with TalkMetaServer({N55: release_tar(55, PV)}) as s:
        assert fetch(s, "--version", 55) == 0
    before = meta(vol)
    dead = closed_port_url()
    code = fetch_talk_metadata.main(["--version", "56", "--base-url", dead, "--api-url", dead])
    assert code == 0 and meta(vol) == before
    err = capsys.readouterr().err
    assert "could not reach" in err and N55 in err, err


def test_offline_with_only_a_later_or_other_release_installed_fails(vol, capsys):
    with TalkMetaServer({name_for(57, PV): release_tar(57, PV), name_for(55, PV + 1): release_tar(55, PV + 1)}) as s:
        assert fetch(s, "--version", 57) == 0
    dead = closed_port_url()
    code = fetch_talk_metadata.main(["--version", "56", "--base-url", dead, "--api-url", dead])
    assert code == 1
    assert "could not reach" in capsys.readouterr().err


def test_default_dir_is_checkout_db(monkeypatch):
    monkeypatch.setenv("SCI_DB_DIR", "")
    assert fetch_talk_metadata.metadata_dir() == Path(fetch_talk_metadata.__file__).resolve().parent.parent / "db" / "talk-metadata"
