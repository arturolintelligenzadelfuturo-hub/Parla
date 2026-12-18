"""0.15.0: automatic updates from the GitHub releases (check, SHA-256, install on a yes)."""
import hashlib

import pytest

from parla import distro, updates

PKG = b"fake deb bytes"
SHA = hashlib.sha256(PKG).hexdigest()
REPO = updates.GITHUB_REPO
BASE = f"https://github.com/{REPO}/releases/download/v0.16.0/"


def _rel(digest=f"sha256:{SHA}", sums=True, url=BASE + "parla-reload_0.16.0_all.deb"):
    assets = [{"name": "parla-reload_0.16.0_all.deb", "url": url, "digest": digest, "size": len(PKG)}]
    if sums:
        assets.append({"name": "SHA256SUMS", "url": BASE + "SHA256SUMS", "digest": "", "size": 100})
    return {"version": "0.16.0", "url": f"https://github.com/{REPO}/releases/tag/v0.16.0",
            "assets": assets, "repo": REPO}


def _fetch(sums_sha=SHA, body=PKG):
    calls = []

    def fetch(url, limit, timeout=30, on_chunk=None):
        calls.append(url)
        if url.endswith("SHA256SUMS"):
            return f"{sums_sha}  parla-reload_0.16.0_all.deb\n0000  other\n".encode()
        return body
    fetch.calls = calls
    return fetch


def test_release_reads_assets(monkeypatch):
    monkeypatch.setattr(updates, "_get_json", lambda url, timeout=8: {
        "tag_name": "v0.16.0", "html_url": f"https://github.com/{REPO}/releases/tag/v0.16.0",
        "assets": [{"name": "SHA256SUMS", "browser_download_url": BASE + "SHA256SUMS", "digest": "x", "size": 3}]})
    rel = updates.release()
    assert rel["version"] == "0.16.0" and rel["assets"][0]["name"] == "SHA256SUMS"


def test_package_names_match_the_release_workflow():
    assert updates.package_name("0.16.0", distro.DEBIAN) == "parla-reload_0.16.0_all.deb"
    assert updates.package_name("0.16.0", distro.FEDORA) == "parla-0.16.0-1.noarch.rpm"
    assert updates.package_name("0.16.0", distro.ARCH) == "parla-0.16.0-1-any.pkg.tar.zst"
    assert updates.package_name("0.16.0", "other") is None


def test_download_checks_sha256(tmp_path):
    path = updates.download(_rel(), distro.DEBIAN, tmp_path, fetch=_fetch())
    assert path.read_bytes() == PKG and path.name == "parla-reload_0.16.0_all.deb"


def test_wrong_bytes_are_thrown_away(tmp_path):
    with pytest.raises(updates.UpdateError, match="SHA-256"):
        updates.download(_rel(), distro.DEBIAN, tmp_path, fetch=_fetch(body=b"evil"))
    assert not list(tmp_path.iterdir())


def test_checksums_must_agree(tmp_path):
    with pytest.raises(updates.UpdateError, match="disagree"):
        updates.download(_rel(), distro.DEBIAN, tmp_path, fetch=_fetch(sums_sha="a" * 64))


def test_no_checksum_no_download(tmp_path):
    fetch = _fetch()
    with pytest.raises(updates.UpdateError, match="no SHA-256"):
        updates.download(_rel(digest="", sums=False), distro.DEBIAN, tmp_path, fetch=fetch)
    assert fetch.calls == []


def test_one_checksum_is_enough(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    assert updates.download(_rel(sums=False), distro.DEBIAN, tmp_path / "a", fetch=_fetch()).exists()
    assert updates.download(_rel(digest=""), distro.DEBIAN, tmp_path / "b", fetch=_fetch()).exists()


def test_only_downloads_from_the_repository_releases(tmp_path):
    for bad in ("http://github.com/" + REPO + "/releases/download/v0.16.0/parla-reload_0.16.0_all.deb",
                "https://evil.example/parla-reload_0.16.0_all.deb",
                "https://github.com/someone/else/releases/download/v0.16.0/parla-reload_0.16.0_all.deb"):
        with pytest.raises(updates.UpdateError):
            updates.download(_rel(url=bad), distro.DEBIAN, tmp_path, fetch=_fetch())


def test_install_asks_the_password_with_pkexec(tmp_path):
    p = tmp_path / "parla-reload_0.16.0_all.deb"
    cmd = updates.install_command(p, distro.DEBIAN, SHA)
    assert cmd[:3] == ["pkexec", "/bin/sh", "-c"]
    assert cmd[5:7] == [str(p.resolve()), SHA] and cmd[-3:] == ["apt-get", "install", "-y"]
    assert updates.install_command(p, distro.ARCH, SHA)[-3:] == ["pacman", "-U", "--noconfirm"]
    with pytest.raises(updates.UpdateError):
        updates.install_command(p, "other", SHA)
    with pytest.raises(updates.UpdateError):
        updates.install_command(p, distro.DEBIAN, "")


def test_root_side_checks_the_hash_again(tmp_path):
    import subprocess
    pkg = tmp_path / "parla-reload_0.16.0_all.deb"
    pkg.write_bytes(PKG)
    seen = tmp_path / "seen"
    base = updates.install_command(pkg, distro.DEBIAN, SHA)[1:7]     # /bin/sh -c SCRIPT name PKG SHA
    ok = subprocess.run(base + ["sh", "-c", f'cp -- "$1" {seen}', "x"], capture_output=True, text=True, check=False)
    assert ok.returncode == 0 and seen.read_bytes() == PKG
    pkg.write_bytes(b"swapped after the check")                       # someone swaps the file
    seen.unlink()
    bad = subprocess.run(base + ["sh", "-c", f'cp -- "$1" {seen}', "x"], capture_output=True, text=True, check=False)
    assert bad.returncode == 3 and not seen.exists()


def test_bad_state_file_is_ignored(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    (tmp_path / "parla").mkdir()
    (tmp_path / "parla" / "updates.json").write_text("[1, 2]")
    assert updates.load_state() == {} and updates.due({"last_check": "junk"})


def test_short_versions_compare_equal():
    assert updates.parse_version("1.0") == updates.parse_version("1.0.0")


def test_daily_and_switchable(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    assert updates.due({}) and not updates.due({"last_check": 1000}, now=1000 + 3600)
    assert updates.due({"last_check": 1000}, now=1000 + updates.CHECK_EVERY_S)
    updates.save_state(last_check=5, skipped="0.16.0")
    assert updates.load_state() == {"last_check": 5, "skipped": "0.16.0"}
    assert updates.auto_enabled({}) and updates.auto_enabled({"updates": {"auto": True}})
    assert not updates.auto_enabled({"updates": {"auto": "false"}})
    assert not updates.auto_enabled({"updates": {"auto": False}})


def test_default_config_turns_it_on():
    from parla import config
    assert config.defaults()["updates"]["auto"] is True


def test_is_newer():
    assert updates.is_newer("99.0.0") and not updates.is_newer("0.1.0") and not updates.is_newer("junk")


# --- Debian silent update helper (root, no arguments) --------------------------------------------
def test_silent_helper_installs_only_a_newer_parla_reload(tmp_path, monkeypatch):
    from parla import update_helper, updates
    pkg = tmp_path / "parla-reload_0.16.0_all.deb"
    pkg.write_bytes(b"x")
    rel = {"version": "0.16.0", "assets": [], "repo": REPO, "url": ""}
    fields = {"Package": "parla-reload", "Version": "0.16.0"}
    monkeypatch.setattr(update_helper, "deb_field", lambda path, f: fields[f])
    installed = []
    run = lambda current: update_helper.run(release=lambda: rel, download=lambda r, fam, dest: pkg,
                                            install=installed.append, current=current)
    assert run("0.15.0-7") == (0, "0.16.0") and installed == [pkg]
    assert run("0.16.0") == (update_helper.NOTHING_NEW, "0.16.0")          # same: nothing
    assert run("0.17.0") == (update_helper.NOTHING_NEW, "0.16.0")          # never older
    fields["Package"] = "something-else"
    with pytest.raises(updates.UpdateError):
        run("0.15.0")
    fields.update(Package="parla-reload", Version="0.15.0")                # file older than claimed
    with pytest.raises(updates.UpdateError):
        run("0.15.0")
    assert len(installed) == 1


def test_monthly_check():
    from parla import updates
    assert not updates.due({"last_check": 1000.0}, now=1000.0 + 29 * 86400)
    assert updates.due({"last_check": 1000.0}, now=1000.0 + 31 * 86400)


def test_polkit_rule_is_narrow():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    pol = (root / "packaging/debian/ca.arturo.parla.update.policy").read_text(encoding="utf-8")
    assert "<allow_active>yes</allow_active>" in pol and "<allow_any>auth_admin</allow_any>" in pol
    assert ">/usr/lib/parla/parla-update-helper</annotate>" in pol
    helper = (root / "packaging/debian/parla-update-helper").read_text(encoding="utf-8")
    assert "python3 -I -S -B" in helper and '"$@"' not in helper and "$1" not in helper
