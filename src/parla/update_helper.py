"""Silent update on Debian/Ubuntu (Giorgio, 18/12/2026): runs as root through pkexec, without a
password, thanks to the polkit rule shipped by the .deb (ca.arturo.parla.update).

It takes NO arguments and installs nothing it did not fetch and check itself:
  - asks GitHub for the latest release of the one repository written in updates.GITHUB_REPO;
  - only a version NEWER than the installed parla-reload, never the same or older;
  - downloads parla-reload_<v>_all.deb over HTTPS into a folder only root can write;
  - its SHA-256 must match what the release publishes (GitHub's digest and SHA256SUMS);
  - the file must really be the package "parla-reload";
  - then apt-get installs it.
So whoever can run it can at most install the latest official Parlà Reload release.

Exit codes: 0 installed (the new version on stdout), 10 nothing newer, 1 error.
"""
from __future__ import annotations

import os
import re
import shutil
import signal
import time
import subprocess
import sys
import tempfile
from pathlib import Path

PACKAGE = "parla-reload"
HELPER = "/usr/lib/parla/parla-update-helper"
POLICY = "/usr/share/polkit-1/actions/ca.arturo.parla.update.policy"
NOTHING_NEW = 10
TOO_SOON = 11
STAMP = Path("/var/lib/parla-reload/last-update-run")
COOLDOWN_S = 3600          # anyone at the computer may start it: at most once an hour
DEADLINE_S = 600           # the whole run, download included

_ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "DEBIAN_FRONTEND": "noninteractive"}


def installed_version() -> str:
    out = subprocess.run(["dpkg-query", "-W", "-f", "${Version}", PACKAGE], capture_output=True,
                         text=True, env=_ENV, check=False)
    return out.stdout.strip() if out.returncode == 0 else ""


def deb_field(path: Path, field: str) -> str:
    out = subprocess.run(["dpkg-deb", "-f", str(path), field], capture_output=True, text=True,
                         env=_ENV, check=False)
    return out.stdout.strip()


def run(release=None, download=None, install=None, current: str | None = None) -> tuple[int, str]:
    from . import distro, updates

    release = release or updates.release
    download = download or updates.download
    rel = release()
    version = rel["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise updates.UpdateError(f"unexpected release version {version!r}: not installed")
    have = installed_version() if current is None else current
    if not have:
        raise updates.UpdateError(f"{PACKAGE} is not installed")
    if updates.parse_version(version) <= updates.parse_version(have):
        return NOTHING_NEW, version
    workdir = Path(tempfile.mkdtemp(prefix="parla-update-"))       # 0700, owned by root
    try:
        path = download(rel, distro.DEBIAN, dest=workdir)
        if deb_field(path, "Package") != PACKAGE:
            raise updates.UpdateError("the file is not the Parlà Reload package: not installed")
        if deb_field(path, "Version") != version:
            raise updates.UpdateError("the package version is not the release's: not installed")
        os.chmod(workdir, 0o755)            # only root can write here; apt's _apt user may read
        os.chmod(path, 0o644)
        (install or _apt_install)(path)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    return 0, version


def _apt_install(path: Path) -> None:
    from .updates import UpdateError
    done = subprocess.run(["apt-get", "install", "-y", "-o", "Dpkg::Options::=--force-confdef",
                           "-o", "Dpkg::Options::=--force-confold", "--", str(path)], env=_ENV,
                          stdin=subprocess.DEVNULL, check=False)
    if done.returncode != 0:
        raise UpdateError(f"apt-get failed ({done.returncode})")


def main() -> int:
    from .updates import UpdateError
    if os.geteuid() != 0:
        print("parla-update-helper: run it through pkexec", file=sys.stderr)
        return 1
    os.umask(0o022)
    try:
        if STAMP.exists() and time.time() - STAMP.stat().st_mtime < COOLDOWN_S:
            print("parla-update-helper: already run in the last hour", file=sys.stderr)
            return TOO_SOON
        STAMP.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
        STAMP.touch()
    except OSError:
        pass
    def too_long(*_):
        raise UpdateError("took too long")

    signal.signal(signal.SIGALRM, too_long)
    signal.alarm(DEADLINE_S)
    try:
        code, version = run()
    except (UpdateError, OSError, ValueError) as exc:
        print(f"parla-update-helper: {exc}", file=sys.stderr)
        return 1
    print(version)
    return code


def available() -> bool:
    """True where the silent update is installed (the .deb ships the helper and its polkit rule)."""
    return os.access(HELPER, os.X_OK) and os.path.exists(POLICY) and shutil.which("pkexec") is not None


if __name__ == "__main__":
    sys.exit(main())
