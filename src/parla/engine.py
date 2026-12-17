"""Local speech engines (sherpa-onnx for Parakeet, faster-whisper for Whisper) in a private venv.

No distribution packages faster-whisper and they all block system-wide pip,
so on first start Parlà creates ~/.local/share/parla/venv (with access to
system packages) and installs faster-whisper there. The Linux launcher
(packaging/files/parla) then runs the service inside that venv.

Rolling distributions (Arch, Fedora) can ship a Python newer than the one the
pinned engine was tested on, before faster-whisper/ctranslate2 publish wheels
for it. Then the venv is created with uv on the tested Python (uv downloads it
once); the window keeps using the system Python and Tk. The .rpm and the Arch
package depend on uv; if it is still missing (package installed with rpm -i,
another distribution) Parlà fetches uv itself from PyPI into a private folder.
A venv left over from a failed attempt on the system Python is rebuilt.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path
from typing import Callable

from .config import data_dir

# Fallback when the exact versions of data/engine-requirements.txt cannot be
# installed (no wheel for this Python/CPU): stay on the tested major version.
FASTER_WHISPER = "faster-whisper>=1.1,<2"
SHERPA_ONNX = "sherpa-onnx>=2.0,<3"
LOCK_NAME = "engine-requirements.txt"
# Newest Python the pinned engine (data/engine-requirements.txt) was tested on.
TESTED_PYTHON = (3, 13)
ENGINE_PYTHON = "3.13"
# Present in the venv when it runs on a uv-managed Python instead of the system one:
# the launcher then opens the window with the system Python (its Tk matches the desktop).
UV_MARKER = "parla-uv-python"
# Private copy of uv fetched from PyPI when no uv is installed on the system.
UV_TOOL_DIR = "uv-tool"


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
        proc = _pip_install(["--upgrade", FASTER_WHISPER, SHERPA_ONNX])
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout).strip().splitlines()[-3:]
            raise EngineError("pip install faster-whisper failed: " + " | ".join(tail))
    stamp_path().write_text(lock_id() + "\n")


def venv_dir() -> Path:
    return data_dir() / "venv"


def venv_python() -> Path:
    from .platforms import current
    return current().venv_python(venv_dir())


def in_venv() -> bool:
    return Path(sys.prefix).resolve() == venv_dir().resolve()


def must_restart_in_venv() -> bool:
    """True when the engine venv exists but this process does not run on its Python.

    Covers the first install (process on the system Python) and a venv rebuilt
    with uv while the process still runs on the old interpreter of that folder.
    """
    if not venv_python().exists():
        return False
    if not in_venv():
        return True
    return uses_uv_python() and sys.version_info[:2] != tuple(int(x) for x in ENGINE_PYTHON.split("."))


def is_installed() -> bool:
    """Both local engines are importable: faster-whisper (Whisper) and sherpa-onnx (Parakeet)."""
    try:
        import faster_whisper  # noqa: F401
        import sherpa_onnx  # noqa: F401
        return True
    except ImportError:
        pass
    py = venv_python()
    if not py.exists():
        return False
    return subprocess.run([str(py), "-c", "import faster_whisper, sherpa_onnx"],
                          capture_output=True).returncode == 0


class EngineError(RuntimeError):
    pass


class EngineNeedsUv(EngineError):
    """The system Python is too new for the engine; no Python 3.13 and no uv to get one."""

    def __init__(self, hint: str, detail: str = "") -> None:
        self.hint = hint
        super().__init__(f"the speech engine needs Python 3.13 or uv on this system: {hint}" + (f" ({detail})" if detail else ""))


def python_is_tested(version: tuple[int, int] | None = None) -> bool:
    """True when this Python is not newer than the one the pinned engine was tested on."""
    return (version or sys.version_info[:2]) <= TESTED_PYTHON


def uses_uv_python() -> bool:
    return (venv_dir() / UV_MARKER).exists()


def _uv_tool_dir() -> Path:
    return data_dir() / UV_TOOL_DIR


def _bootstrap_uv(log: Callable[[str], None]) -> str | None:
    """Fetch uv from PyPI into a private venv (the uv wheel works on any Python). None if impossible."""
    target = _uv_tool_dir()
    uv = _tool_python(target).parent / "uv"
    if uv.exists():
        return str(uv)
    log(f"uv is not installed: fetching it into {target}")
    try:
        venv.EnvBuilder(with_pip=True, clear=True).create(target)
        py = _tool_python(target)
        if not py.exists():
            return None
        proc = subprocess.run([str(py), "-m", "pip", "install", "--disable-pip-version-check", "--quiet",
                               "--only-binary=:all:", "uv"], capture_output=True, text=True)
    except Exception as exc:  # noqa: BLE001 - no ensurepip, no internet, ...
        log(f"could not fetch uv ({exc})")
        return None
    if proc.returncode != 0 or not uv.exists():
        log("could not fetch uv (" + (proc.stderr or proc.stdout).strip()[-200:] + ")")
        return None
    return str(uv)


def _tool_python(target: Path) -> Path:
    from .platforms import current
    return current().venv_python(target)


def find_uv(log: Callable[[str], None] = print, fetch: bool = True) -> str | None:
    """uv from the system, else Parlà's private copy (fetched from PyPI when `fetch`)."""
    uv = shutil.which("uv")
    if uv:
        return uv
    private = _tool_python(_uv_tool_dir()).parent / "uv"
    if private.exists():
        return str(private)
    return _bootstrap_uv(log) if fetch else None


def system_engine_python() -> str | None:
    """The distribution's own interpreter of the tested version (e.g. /usr/bin/python3.13), if any."""
    return shutil.which("python" + ENGINE_PYTHON)


def _engine_python_hint() -> str:
    from . import distro

    return distro.install_hint("engine-python") or distro.install_hint("uv")


def create_venv(log: Callable[[str], None] = print) -> str:
    """Create the engine venv; return "uv" or "venv" (which tool made it)."""
    from . import distro

    target = venv_dir()
    if not python_is_tested():
        # 1) The distribution's own Python 3.13 (Fedora: python3.13, openSUSE: python313):
        #    no download and no uv needed.
        own = system_engine_python()
        if own:
            log(f"Python {sys.version.split()[0]} is newer than the tested engine: "
                f"creating {target} with {own}")
            proc = subprocess.run([own, "-m", "venv", "--system-site-packages", str(target)],
                                  capture_output=True, text=True)
            if proc.returncode == 0 and venv_python().exists():
                (target / UV_MARKER).write_text(ENGINE_PYTHON + "\n")
                return "python" + ENGINE_PYTHON
            log(f"{own} could not create the venv: " + (proc.stderr or proc.stdout).strip()[-200:])
            shutil.rmtree(target, ignore_errors=True)
        # 2) uv downloads Python 3.13 once. Fedora's uv is configured with
        #    python-downloads = "never": the environment variable overrides it for this call only.
        uv = find_uv(log)
        if not uv:
            raise EngineNeedsUv(_engine_python_hint(), f"Python {sys.version.split()[0]}")
        log(f"Python {sys.version.split()[0]} is newer than the tested engine: "
            f"creating {target} with uv on Python {ENGINE_PYTHON}")
        env = dict(os.environ, UV_PYTHON_DOWNLOADS="automatic")
        proc = subprocess.run([uv, "venv", "--quiet", "--seed", "--system-site-packages",
                               "--python", ENGINE_PYTHON, str(target)], capture_output=True, text=True, env=env)
        if proc.returncode == 0 and venv_python().exists():
            (target / UV_MARKER).write_text(ENGINE_PYTHON + "\n")
            return "uv"
        shutil.rmtree(target, ignore_errors=True)
        log("uv venv failed: " + (proc.stderr or proc.stdout).strip()[-300:])
        raise EngineError(f"Python {ENGINE_PYTHON} is missing for the speech engine. "
                          f"Install it with: {_engine_python_hint()} (or connect to the internet) "
                          "and restart Parlà")
    log(f"creating {target}")
    try:
        venv.EnvBuilder(system_site_packages=True, with_pip=True, clear=False).create(target)
    except Exception as exc:  # missing ensurepip (python3-venv) and similar
        hint = distro.install_hint("venv")
        raise EngineError(f"cannot create venv ({exc})" + (f"; {hint}" if hint else "")) from exc
    return "venv"


def _venv_on_untested_python() -> bool:
    """A venv made with the system Python while that Python is newer than the tested one.

    Left behind by Parlà 0.13/0.14 when uv was missing: faster-whisper cannot be
    installed there, so it must be rebuilt with uv instead of being reused forever.
    """
    return venv_python().exists() and not uses_uv_python() and not python_is_tested()


def install(log: Callable[[str], None] = print) -> None:
    """Create the venv and pip-install faster-whisper (needs internet, ~200 MB)."""
    if _venv_on_untested_python():
        log(f"rebuilding {venv_dir()}: it was made with Python {sys.version.split()[0]}, "
            f"too new for the speech engine")
        shutil.rmtree(venv_dir(), ignore_errors=True)
    if not venv_python().exists():
        create_venv(log)
    log("installing the speech engines: sherpa-onnx (Parakeet) and faster-whisper (first time only, a few minutes)")
    _install_pinned(log)
    log("speech engines installed")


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
                              "with the same distribution and Python version")
        if not venv_python().exists():
            create_venv(log)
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
