"""Local speech engine (faster-whisper) installed in a private venv.

Debian does not package faster-whisper and blocks system-wide pip, so on
first start Parlà creates ~/.local/share/parla/venv (with access to system
packages) and installs faster-whisper there. The
launcher /usr/bin/parla then always runs inside that venv.
"""

from __future__ import annotations

import os
import subprocess
import sys
import venv
from pathlib import Path
from typing import Callable

from .config import data_dir

# Fallback when the exact versions of data/engine-requirements.txt cannot be
# installed (no wheel for this Python/CPU): stay on the tested major version.
FASTER_WHISPER = "faster-whisper>=1.1,<2"
LOCK_NAME = "engine-requirements.txt"


def lock_text() -> str:
    from importlib import resources

    return resources.files("parla").joinpath("data/" + LOCK_NAME).read_text("utf-8")


def lock_id() -> str:
    """Short fingerprint of the pinned versions shipped with this Parlà version."""
    import hashlib

    return hashlib.sha256(lock_text().encode("utf-8")).hexdigest()[:16]


def stamp_path() -> Path:
    return venv_dir() / "parla-engine.id"


def needs_update() -> bool:
    """True when the engine was installed from another list of versions (older Parlà)."""
    if not venv_python().exists():
        return False
    try:
        return stamp_path().read_text().strip() != lock_id()
    except OSError:
        return True


def _pip_install(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([str(venv_python()), "-m", "pip", "install", "--disable-pip-version-check",
                           "--quiet", "--only-binary=:all:", *args], capture_output=True, text=True)


def _install_pinned(log: Callable[[str], None]) -> None:
    """Install the pinned versions; fall back to the version range if that is impossible."""
    import tempfile

    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as fh:
        fh.write(lock_text())
        req = fh.name
    try:
        proc = _pip_install(["-r", req])
    finally:
        os.unlink(req)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout).strip().splitlines()[-2:]
        log("pinned versions not installable here (" + " | ".join(tail) + "); using " + FASTER_WHISPER)
        proc = _pip_install(["--upgrade", FASTER_WHISPER])
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout).strip().splitlines()[-3:]
            raise EngineError("pip install faster-whisper failed: " + " | ".join(tail))
    stamp_path().write_text(lock_id() + "\n")


def venv_dir() -> Path:
    return data_dir() / "venv"


def venv_python() -> Path:
    return venv_dir() / "bin" / "python3"


def in_venv() -> bool:
    return Path(sys.prefix).resolve() == venv_dir().resolve()


def is_installed() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        pass
    py = venv_python()
    if not py.exists():
        return False
    return subprocess.run([str(py), "-c", "import faster_whisper"], capture_output=True).returncode == 0


class EngineError(RuntimeError):
    pass


def install(log: Callable[[str], None] = print) -> None:
    """Create the venv and pip-install faster-whisper (needs internet, ~200 MB)."""
    target = venv_dir()
    if not venv_python().exists():
        log(f"creating {target}")
        try:
            venv.EnvBuilder(system_site_packages=True, with_pip=True, clear=False).create(target)
        except Exception as exc:  # missing ensurepip (python3-venv) and similar
            raise EngineError(f"cannot create venv ({exc}); install python3-venv") from exc
    log("installing faster-whisper (first time only, a few minutes)")
    _install_pinned(log)
    log("faster-whisper installed")


def update(log: Callable[[str], None] = print) -> None:
    """Bring an existing engine to the versions pinned by this Parlà version."""
    log("updating the speech engine to the versions shipped with this Parlà")
    _install_pinned(log)
    log("speech engine updated")


def reexec_in_venv() -> None:
    """Restart the current process inside the venv (after installing)."""
    py = str(venv_python())
    os.execv(py, [py, "-P", "-m", "parla", *sys.argv[1:]])


# ------------------------------------------------------- offline bundle ---
# To use Parlà on a PC without internet: on a connected PC with the same
# Debian/Python version run "parla offline-bundle", copy the .tar.gz, then on
# the other PC "parla offline-install file.tar.gz" (after installing the .deb).

def _python_tag() -> str:
    return f"py{sys.version_info.major}{sys.version_info.minor}"


def make_bundle(dest: Path, log: Callable[[str], None] = print) -> Path:
    """Pack faster-whisper wheels + the downloaded models into one archive."""
    import shutil
    import tarfile
    import tempfile

    py = venv_python() if venv_python().exists() else Path(sys.executable)
    models = data_dir() / "models"
    if not models.exists() or not any(models.iterdir()):
        raise EngineError("no models downloaded yet: use Parlà once (and pick the precision levels you want)")
    with tempfile.TemporaryDirectory() as tmp:
        wheels = Path(tmp) / "wheels"
        (Path(tmp) / LOCK_NAME).write_text(lock_text())
        log("downloading faster-whisper wheels (needs internet)")
        proc = subprocess.run([str(py), "-m", "pip", "download", "--disable-pip-version-check", "--quiet",
                               "--only-binary=:all:", "-d", str(wheels), "-r", str(Path(tmp) / LOCK_NAME)], capture_output=True, text=True)
        if proc.returncode != 0:
            raise EngineError("pip download failed: " + (proc.stderr or proc.stdout).strip()[-300:])
        shutil.copytree(models, Path(tmp) / "models", symlinks=False)
        (Path(tmp) / "PYTHON").write_text(_python_tag() + "\n")
        dest = dest if dest.suffixes[-2:] == [".tar", ".gz"] else dest / f"parla-offline-{_python_tag()}.tar.gz"
        log(f"writing {dest}")
        with tarfile.open(dest, "w:gz") as tar:
            for name in ("wheels", "models", "PYTHON", LOCK_NAME):
                tar.add(Path(tmp) / name, arcname=name)
    return dest


def _safe_extract(tar, dest: str) -> None:
    """Extract only plain files/folders inside dest (no links, devices, ../ or absolute paths)."""
    import tarfile

    if hasattr(tarfile, "data_filter"):  # Python with PEP 706 (3.12+, patched 3.11)
        tar.extractall(dest, filter="data")
        return
    root = os.path.realpath(dest)
    safe = []
    for m in tar.getmembers():
        target = os.path.realpath(os.path.join(dest, m.name))
        if not (m.isfile() or m.isdir()) or os.path.commonpath([root, target]) != root:
            raise EngineError(f"unsafe entry in bundle: {m.name}")
        m.mode &= 0o755
        safe.append(m)
    tar.extractall(dest, members=safe)


def install_bundle(archive: Path, log: Callable[[str], None] = print) -> None:
    """Install faster-whisper and models from a bundle, without internet."""
    import shutil
    import tarfile
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(archive) as tar:
            _safe_extract(tar, tmp)
        tag = (Path(tmp) / "PYTHON").read_text().strip() if (Path(tmp) / "PYTHON").exists() else ""
        if tag and tag != _python_tag():
            raise EngineError(f"bundle made for {tag}, this PC has {_python_tag()}: make it on a PC "
                              "with the same Debian version")
        if not venv_python().exists():
            log(f"creating {venv_dir()}")
            venv.EnvBuilder(system_site_packages=True, with_pip=True, clear=False).create(venv_dir())
        log("installing faster-whisper from the bundle (offline)")
        bundled = Path(tmp) / LOCK_NAME
        spec = ["-r", str(bundled)] if bundled.exists() else [FASTER_WHISPER]  # bundles made before 0.9.1
        proc = subprocess.run([str(venv_python()), "-m", "pip", "install", "--disable-pip-version-check",
                               "--quiet", "--no-index", "--find-links", str(Path(tmp) / "wheels"),
                               *spec], capture_output=True, text=True)
        if proc.returncode != 0:
            raise EngineError("offline install failed: " + (proc.stderr or proc.stdout).strip()[-300:])
        if bundled.exists():
            import hashlib
            stamp_path().write_text(hashlib.sha256(bundled.read_bytes()).hexdigest()[:16] + "\n")
        target = data_dir() / "models"
        target.mkdir(parents=True, exist_ok=True)
        shutil.copytree(Path(tmp) / "models", target, dirs_exist_ok=True)
    log("done: Parlà now works offline on this PC")
