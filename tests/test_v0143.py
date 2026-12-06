"""v0.14.3: Fedora — engine on the distribution's python3.13, uv allowed to download Python."""

import subprocess
from pathlib import Path

import pytest

from parla import distro, engine


def _fake_run(calls, ok=True):
    def run(cmd, *a, **kw):
        calls.append((cmd, kw.get("env")))
        if ok:
            target = Path(cmd[-1])
            (target / "bin").mkdir(parents=True, exist_ok=True)
            (target / "bin" / "python3").write_text("")
        return subprocess.CompletedProcess(cmd, 0 if ok else 2, "", "" if ok else "downloads set to never")
    return run


def test_distribution_python313_preferred(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(engine, "TESTED_PYTHON", (3, 0))
    monkeypatch.setattr(engine.shutil, "which",
                        lambda n: {"python3.13": "/usr/bin/python3.13", "uv": "/usr/bin/uv"}.get(n))
    calls = []
    monkeypatch.setattr(engine.subprocess, "run", _fake_run(calls))
    assert engine.create_venv(lambda m: None) == "python3.13"
    assert calls[0][0][:3] == ["/usr/bin/python3.13", "-m", "venv"]
    assert "--system-site-packages" in calls[0][0]
    assert engine.uses_uv_python()  # the window stays on the system Python


def test_uv_may_download_python_even_if_distro_says_never(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(engine, "TESTED_PYTHON", (3, 0))
    monkeypatch.setattr(engine.shutil, "which", lambda n: "/usr/bin/uv" if n == "uv" else None)
    calls = []
    monkeypatch.setattr(engine.subprocess, "run", _fake_run(calls))
    assert engine.create_venv(lambda m: None) == "uv"
    assert calls[0][1]["UV_PYTHON_DOWNLOADS"] == "automatic"


def test_failure_message_is_short_and_says_what_to_install(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(engine, "TESTED_PYTHON", (3, 0))
    monkeypatch.setattr(engine.shutil, "which", lambda n: "/usr/bin/uv" if n == "uv" else None)
    monkeypatch.setattr(distro, "family", lambda path="/etc/os-release": distro.FEDORA)
    monkeypatch.setattr(engine.subprocess, "run", _fake_run([], ok=False))
    with pytest.raises(engine.EngineError) as err:
        engine.create_venv(lambda m: None)
    msg = str(err.value)
    assert "sudo dnf install python3.13" in msg
    assert "never" not in msg and len(msg) < 160


@pytest.mark.parametrize("fam,expected", [
    (distro.FEDORA, "sudo dnf install python3.13"),
    (distro.SUSE, "sudo zypper install python313"),
    (distro.ARCH, "uv python install 3.13"),
])
def test_engine_python_hint(fam, expected):
    assert distro.install_hint("engine-python", fam) == expected


def test_window_message_never_longer_than_two_lines():
    from parla.gui import SHORT_LINE_MAX, short_line

    long = "Motore vocale: " + "uv could not prepare Python 3.13 " * 10
    assert len(short_line(long)) <= SHORT_LINE_MAX and short_line(long).endswith("…")
    assert short_line("Pronto") == "Pronto"
