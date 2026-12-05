"""v0.13: Fedora and Arch support (distro hints, engine on a tested Python, packaging)."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from parla import distro, engine

ROOT = Path(__file__).resolve().parents[1]

OS_RELEASES = {
    "debian": ('PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\nID=debian\n', distro.DEBIAN),
    "ubuntu": ('NAME="Ubuntu"\nID=ubuntu\nID_LIKE=debian\n', distro.DEBIAN),
    "mint": ('ID=linuxmint\nID_LIKE="ubuntu debian"\n', distro.DEBIAN),
    "fedora": ('NAME="Fedora Linux"\nID=fedora\nVERSION_ID=43\n', distro.FEDORA),
    "rocky": ('ID="rocky"\nID_LIKE="rhel centos fedora"\n', distro.FEDORA),
    "arch": ('NAME="Arch Linux"\nID=arch\n', distro.ARCH),
    "manjaro": ('ID=manjaro\nID_LIKE=arch\n', distro.ARCH),
    "endeavour": ('ID=endeavouros\nID_LIKE=arch\n', distro.ARCH),
    "tumbleweed": ('ID="opensuse-tumbleweed"\nID_LIKE="opensuse suse"\n', distro.SUSE),
    "nixos": ('ID=nixos\n', distro.OTHER),
    "empty": ('', distro.OTHER),
}


@pytest.mark.parametrize("name", OS_RELEASES)
def test_family_from_os_release(name):
    text, expected = OS_RELEASES[name]
    assert distro.family_of(distro.parse_os_release(text)) == expected


def test_family_reads_a_file(tmp_path):
    f = tmp_path / "os-release"
    f.write_text('PRETTY_NAME="Fedora Linux 43"\nID=fedora\n')
    assert distro.family(str(f)) == distro.FEDORA
    assert distro.pretty_name(str(f)) == "Fedora Linux 43"
    assert distro.family(str(tmp_path / "missing")) == distro.OTHER


@pytest.mark.parametrize("fam,feature,expected", [
    (distro.DEBIAN, "tk", "sudo apt install python3-tk"),
    (distro.FEDORA, "tk", "sudo dnf install python3-tkinter"),
    (distro.ARCH, "tk", "sudo pacman -S --needed tk"),
    (distro.FEDORA, "ffmpeg", "sudo dnf install ffmpeg-free"),
    (distro.ARCH, "pulse", "sudo pacman -S --needed libpulse"),
    (distro.FEDORA, "notify", "sudo dnf install libnotify"),
    (distro.ARCH, "uv", "sudo pacman -S --needed uv"),
])
def test_install_hints(fam, feature, expected):
    assert distro.install_hint(feature, fam) == expected


def test_no_package_needed_gives_no_command():
    assert distro.install_hint("venv", distro.FEDORA) == ""
    assert "uv" in distro.install_hint("uv", distro.DEBIAN)
    assert "Debian" in distro.install_hint("tk", distro.OTHER)


def test_every_feature_has_a_name_for_every_family():
    for feature, names in distro.PACKAGES.items():
        for fam in (distro.DEBIAN, distro.FEDORA, distro.ARCH, distro.SUSE):
            assert fam in names, (feature, fam)


def test_no_apt_only_hints_left_in_the_code():
    for path in (ROOT / "src" / "parla").glob("*.py"):
        if path.name == "distro.py":
            continue
        assert "apt install" not in path.read_text("utf-8"), path.name


# ----------------------------------------------------------------- engine ---

def test_python_is_tested():
    assert engine.python_is_tested((3, 11))
    assert engine.python_is_tested(engine.TESTED_PYTHON)
    assert not engine.python_is_tested((3, 99))


def _fake_run(calls, make_python=True):
    def run(cmd, *a, **kw):
        calls.append(cmd)
        if make_python:
            target = Path(cmd[-1])
            (target / "bin").mkdir(parents=True, exist_ok=True)
            (target / "bin" / "python3").write_text("")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    return run


def test_new_python_uses_uv(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(engine, "TESTED_PYTHON", (3, 0))
    monkeypatch.setattr(engine.shutil, "which", lambda name: "/usr/bin/uv" if name == "uv" else None)
    calls = []
    monkeypatch.setattr(engine.subprocess, "run", _fake_run(calls))
    assert engine.create_venv(lambda m: None) == "uv"
    assert calls[0][:2] == ["/usr/bin/uv", "venv"]
    assert "--system-site-packages" in calls[0] and engine.ENGINE_PYTHON in calls[0]
    assert engine.uses_uv_python()


def test_tested_python_uses_stdlib_venv(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(engine, "TESTED_PYTHON", (3, 99))  # Fedora/Arch CI run a newer Python
    monkeypatch.setattr(engine.shutil, "which", lambda name: "/usr/bin/uv")
    made = []
    monkeypatch.setattr(engine.venv.EnvBuilder, "create", lambda self, target: made.append(target))
    assert engine.create_venv(lambda m: None) == "venv"
    assert made and not engine.uses_uv_python()


def test_new_python_without_uv_says_how_to_get_it(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(engine, "TESTED_PYTHON", (3, 0))
    monkeypatch.setattr(engine.shutil, "which", lambda name: None)
    monkeypatch.setattr(engine.venv.EnvBuilder, "create", lambda self, target: None)
    # 0.14.1: no fallback to the system Python (the engine cannot install there).
    with pytest.raises(engine.EngineNeedsUv) as err:
        engine.create_venv(lambda m: None)
    assert "uv" in str(err.value)


# -------------------------------------------------------------- launcher ---

@pytest.mark.skipif(sys.platform != "linux", reason="POSIX launcher")
@pytest.mark.parametrize("command,uv,expected", [
    ("gui", True, "/usr/bin/python3"),
    ("overlay", True, "/usr/bin/python3"),
    ("daemon", True, "venv"),
    ("gui", False, "venv"),
])
def test_launcher_keeps_the_window_on_system_python(tmp_path, command, uv, expected):
    venv_bin = tmp_path / "parla" / "venv" / "bin"
    venv_bin.mkdir(parents=True)
    fake = venv_bin / "python3"
    fake.write_text("#!/bin/sh\necho venv\n")
    fake.chmod(0o755)
    if uv:
        (tmp_path / "parla" / "venv" / engine.UV_MARKER).write_text("3.13\n")
    script = (ROOT / "packaging" / "files" / "parla").read_text()
    # Print the chosen interpreter instead of running it.
    script = script.replace('exec "$PY" -P -m parla "$@"', 'case "$PY" in */venv/*) echo venv ;; *) echo "$PY" ;; esac')
    launcher = tmp_path / "parla.sh"
    launcher.write_text(script)
    out = subprocess.run(["sh", str(launcher), command], capture_output=True, text=True,
                         env={**os.environ, "XDG_DATA_HOME": str(tmp_path)}).stdout.strip()
    assert out == expected


# ------------------------------------------------------------- packaging ---

@pytest.mark.skipif(not shutil.which("install"), reason="needs coreutils install")
def test_install_script_builds_the_same_tree_for_every_package(tmp_path):
    subprocess.run(["sh", str(ROOT / "packaging" / "install.sh"), str(tmp_path)], check=True,
                   capture_output=True)
    for rel in ("usr/bin/parla", "usr/lib/parla/parla/__init__.py", "usr/lib/parla/parla/distro.py",
                "usr/lib/systemd/user/parla.service", "etc/xdg/autostart/parla.desktop",
                "usr/share/applications/parla.desktop", "usr/share/icons/hicolor/128x128/apps/parla.png",
                "usr/share/fonts/truetype/parla/Montserrat-Bold.ttf", "usr/share/doc/parla/LICENSE"):
        assert (tmp_path / rel).is_file(), rel
    assert os.access(tmp_path / "usr/bin/parla", os.X_OK)
    assert not list(tmp_path.rglob("__pycache__"))
    assert not (tmp_path / "usr/lib/parla/parla/data/sfondo-1.png").exists()


def test_nfpm_config_names_fedora_and_arch_packages():
    text = (ROOT / "packaging" / "nfpm.yaml").read_text()
    for needle in ("python3-tkinter", "pulseaudio-utils", "ffmpeg-free", "libpulse", "tk"):
        assert needle in text, needle


def test_versions_agree():
    import parla
    assert f'version = "{parla.__version__}"' in (ROOT / "pyproject.toml").read_text()
    assert f"pkgver={parla.__version__}" in (ROOT / "packaging" / "arch" / "PKGBUILD").read_text()
    assert f"## {parla.__version__}" in (ROOT / "CHANGELOG.md").read_text()
