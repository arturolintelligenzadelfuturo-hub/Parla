"""Configuration loading (TOML) with defaults and XDG paths."""

from __future__ import annotations

import copy
import os
import shutil
import subprocess
import tomllib
from importlib import resources
from pathlib import Path

from . import APP_ID


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return Path(base) / APP_ID


def data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(base) / APP_ID


def _check_private_dir(path: Path) -> None:
    """Refuse a directory owned by someone else or open to other users (e.g. planted in /tmp)."""
    st = path.lstat()
    import stat
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
        raise RuntimeError(f"{path} is not a directory owned by you: refusing to use it")
    if st.st_mode & 0o077:
        os.chmod(path, 0o700)


def runtime_dir() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR")
    if not base:
        base = f"/tmp/{APP_ID}-{os.getuid()}"
        os.makedirs(base, mode=0o700, exist_ok=True)
        _check_private_dir(Path(base))
    path = Path(base) / APP_ID
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    _check_private_dir(path)
    return path


def socket_path() -> Path:
    return runtime_dir() / "control.sock"


def config_path() -> Path:
    return config_dir() / "config.toml"


def default_config_text() -> str:
    return resources.files("parla").joinpath("data/config.default.toml").read_text("utf-8")


def defaults() -> dict:
    return tomllib.loads(default_config_text())


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def ensure_user_config() -> Path:
    """Create the user config from the defaults if it does not exist."""
    path = config_path()
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.write_text(default_config_text(), "utf-8")
    # The file may hold an API key: readable only by its owner.
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def load(path: Path | None = None) -> dict:
    cfg = defaults()
    path = path or config_path()
    if path.exists():
        with open(path, "rb") as fh:
            cfg = _merge(cfg, tomllib.load(fh))
    validate(cfg)
    return cfg


VALID = {
    ("general", "language"): {"it", "fr", "qc", "en", "auto"},
    ("general", "ui_language"): {"it", "fr", "qc", "en"},
    ("stt", "backend"): {"faster-whisper", "server", "whisper-cpp"},
    ("output", "method"): {"paste", "type", "clipboard"},
    ("cleanup", "style"): {"plain", "email", "message"},
}


class ConfigError(ValueError):
    pass


def validate(cfg: dict) -> None:
    for (section, key), allowed in VALID.items():
        value = cfg.get(section, {}).get(key)
        if value not in allowed:
            raise ConfigError(
                f"[{section}] {key} = {value!r} is not valid; use one of: {', '.join(sorted(allowed))}"
            )


def documents_dir() -> Path:
    if shutil.which("xdg-user-dir"):
        try:
            out = subprocess.run(
                ["xdg-user-dir", "DOCUMENTS"], capture_output=True, text=True, timeout=2
            ).stdout.strip()
            if out and out != os.path.expanduser("~"):
                return Path(out)
        except (OSError, subprocess.SubprocessError):
            pass
    return Path.home() / "Documents"


def notes_dir(cfg: dict) -> Path:
    raw = cfg["meeting"].get("notes_dir") or ""
    path = Path(os.path.expanduser(raw)) if raw else documents_dir() / "Parla"
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def save_value(section: str, key: str, value: str) -> None:
    """Change one string setting in the user config, keeping comments intact."""
    import re

    path = ensure_user_config()
    lines = path.read_text("utf-8").splitlines(keepends=True)
    current, done = None, False
    for i, line in enumerate(lines):
        header = re.match(r"\s*\[([^\]]+)\]", line)
        if header:
            if current == section and not done:
                lines.insert(i, f'{key} = "{value}"\n')
                done = True
                break
            current = header.group(1).strip()
            continue
        if current == section and re.match(rf"\s*{re.escape(key)}\s*=", line):
            lines[i] = f'{key} = "{value}"\n'
            done = True
            break
    if not done:
        if current != section:
            lines.append(f"\n[{section}]\n")
        lines.append(f'{key} = "{value}"\n')
    path.write_text("".join(lines), "utf-8")
