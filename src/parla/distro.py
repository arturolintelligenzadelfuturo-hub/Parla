"""Which Linux family this is, and how to install a missing piece on it.

Parlà runs the same code on Debian/Ubuntu, Fedora, Arch and openSUSE; only the
package names and the install command differ. Every "install X" hint goes
through install_hint() so the user always gets a command that works on their PC.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

DEBIAN, FEDORA, ARCH, SUSE, OTHER = "debian", "fedora", "arch", "suse", "other"

# IDs (from ID and ID_LIKE in /etc/os-release) mapped to a family.
_IDS = {
    DEBIAN: {"debian", "ubuntu", "linuxmint", "pop", "elementary", "zorin", "kali", "raspbian", "neon"},
    FEDORA: {"fedora", "rhel", "centos", "rocky", "almalinux", "nobara", "ultramarine", "bazzite"},
    ARCH: {"arch", "archlinux", "manjaro", "endeavouros", "cachyos", "garuda", "artix"},
    SUSE: {"opensuse", "opensuse-leap", "opensuse-tumbleweed", "suse", "sles"},
}

INSTALL = {
    DEBIAN: "sudo apt install",
    FEDORA: "sudo dnf install",
    ARCH: "sudo pacman -S --needed",
    SUSE: "sudo zypper install",
}

# Package that provides each feature, per family. None = already part of Python there.
PACKAGES: dict[str, dict[str, str | None]] = {
    "tk": {DEBIAN: "python3-tk", FEDORA: "python3-tkinter", ARCH: "tk", SUSE: "python3-tk"},
    "venv": {DEBIAN: "python3-venv", FEDORA: None, ARCH: None, SUSE: None},
    "pulse": {DEBIAN: "pulseaudio-utils", FEDORA: "pulseaudio-utils", ARCH: "libpulse",
              SUSE: "pulseaudio-utils"},
    "recorder": {DEBIAN: "pulseaudio-utils", FEDORA: "pulseaudio-utils", ARCH: "libpulse",
                 SUSE: "pulseaudio-utils"},
    "clipboard": {DEBIAN: "wl-clipboard xclip", FEDORA: "wl-clipboard xclip", ARCH: "wl-clipboard xclip",
                  SUSE: "wl-clipboard xclip"},
    "notify": {DEBIAN: "libnotify-bin", FEDORA: "libnotify", ARCH: "libnotify", SUSE: "libnotify-tools"},
    "ffmpeg": {DEBIAN: "ffmpeg", FEDORA: "ffmpeg-free", ARCH: "ffmpeg", SUSE: "ffmpeg"},
    "uv": {DEBIAN: None, FEDORA: "uv", ARCH: "uv", SUSE: "uv"},
    # Python of the tested speech engine (engine.ENGINE_PYTHON), when the system one is newer.
    "engine-python": {DEBIAN: None, FEDORA: "python3.13", ARCH: None, SUSE: "python313"},
}

# Shown when the family has no package for a feature that is still missing.
_FALLBACK = {
    "uv": "pipx install uv   (uv: https://docs.astral.sh/uv/)",
    "engine-python": "uv python install 3.13",
}


def parse_os_release(text: str) -> dict[str, str]:
    info: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        info[key.strip()] = value.strip().strip("\"'")
    return info


def family_of(info: dict[str, str]) -> str:
    ids = [info.get("ID", "").lower()] + info.get("ID_LIKE", "").lower().split()
    for name in ids:  # ID first: Ubuntu says ID_LIKE=debian, Manjaro says ID_LIKE=arch
        for fam, known in _IDS.items():
            if name in known or (fam == SUSE and name.startswith("opensuse")):
                return fam
    return OTHER


@lru_cache(maxsize=1)
def _detect(path: str) -> tuple[str, str]:
    try:
        info = parse_os_release(Path(path).read_text("utf-8", "replace"))
    except OSError:
        return OTHER, "Linux"
    return family_of(info), info.get("PRETTY_NAME") or info.get("NAME") or "Linux"


def family(path: str = "/etc/os-release") -> str:
    return _detect(path)[0]


def pretty_name(path: str = "/etc/os-release") -> str:
    return _detect(path)[1]


def package(feature: str, fam: str | None = None) -> str | None:
    fam = fam or family()
    names = PACKAGES[feature]
    return names.get(fam, names[DEBIAN])


def install_hint(feature: str, fam: str | None = None) -> str:
    """A command (or advice) that installs what `feature` needs on this system."""
    fam = fam or family()
    pkg = package(feature, fam)
    if pkg is None:
        return _FALLBACK.get(feature, "")
    if fam in INSTALL:
        return f"{INSTALL[fam]} {pkg}"
    return f"install the package that provides it (on Debian: {pkg}; on Fedora: {PACKAGES[feature][FEDORA]})"
