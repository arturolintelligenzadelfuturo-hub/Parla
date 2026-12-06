"""v0.14.1: speech engine on Fedora/Arch with a Python newer than the tested one."""

import subprocess
from pathlib import Path

import pytest

from parla import engine, i18n

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def newer_python(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(engine, "TESTED_PYTHON", (3, 0))
    return tmp_path


def _make_python(target: Path) -> None:
    (target / "bin").mkdir(parents=True, exist_ok=True)
    (target / "bin" / "python3").write_text("")


def test_old_venv_on_untested_python_is_rebuilt_with_uv(newer_python, monkeypatch):
    _make_python(engine.venv_dir())                        # left by 0.14.0 without uv
    (engine.venv_dir() / "junk").write_text("x")
    monkeypatch.setattr(engine.shutil, "which", lambda name: "/usr/bin/uv" if name == "uv" else None)
    calls = []

    def run(cmd, *a, **kw):
        calls.append(cmd)
        if cmd[:2] == ["/usr/bin/uv", "venv"]:
            _make_python(Path(cmd[-1]))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(engine.subprocess, "run", run)
    engine.install(lambda m: None)
    assert calls[0][:2] == ["/usr/bin/uv", "venv"]
    assert engine.uses_uv_python()
    assert not (engine.venv_dir() / "junk").exists()


def test_uv_venv_is_not_rebuilt(newer_python):
    _make_python(engine.venv_dir())
    (engine.venv_dir() / engine.UV_MARKER).write_text("3.13\n")
    assert not engine._venv_on_untested_python()


def test_uv_failure_does_not_fall_back_to_system_python(newer_python, monkeypatch):
    monkeypatch.setattr(engine.shutil, "which", lambda name: "/usr/bin/uv" if name == "uv" else None)
    monkeypatch.setattr(engine.subprocess, "run",
                        lambda cmd, *a, **kw: subprocess.CompletedProcess(cmd, 1, "", "network unreachable"))
    made = []
    monkeypatch.setattr(engine.venv.EnvBuilder, "create", lambda self, target: made.append(target))
    with pytest.raises(engine.EngineError, match="Python 3.13 is missing"):
        engine.create_venv(lambda m: None)
    assert not made and not engine.venv_dir().exists()


def test_uv_is_fetched_from_pypi_when_missing(newer_python, monkeypatch):
    monkeypatch.setattr(engine.shutil, "which", lambda name: None)
    monkeypatch.setattr(engine.venv.EnvBuilder, "create", lambda self, target: _make_python(Path(target)))
    calls = []

    def run(cmd, *a, **kw):
        calls.append(cmd)
        if "pip" in cmd:
            (Path(cmd[0]).parent / "uv").write_text("")
        elif cmd[1:2] == ["venv"]:
            _make_python(Path(cmd[-1]))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(engine.subprocess, "run", run)
    assert engine.create_venv(lambda m: None) == "uv"
    assert calls[0][-1] == "uv" and "pip" in calls[0]
    assert calls[1][0].endswith(engine.UV_TOOL_DIR + "/bin/uv")
    assert engine.find_uv(fetch=False).endswith("/bin/uv")


def test_no_uv_at_all_raises_a_clear_error(newer_python, monkeypatch):
    monkeypatch.setattr(engine.shutil, "which", lambda name: None)
    monkeypatch.setattr(engine.venv.EnvBuilder, "create", lambda self, target: None)  # no python made
    with pytest.raises(engine.EngineNeedsUv) as err:
        engine.create_venv(lambda m: None)
    # Fedora/openSUSE: install the distribution's Python 3.13; elsewhere: get uv (or uv's Python).
    assert err.value.hint == engine._engine_python_hint()
    assert "python3.13" in err.value.hint or "python313" in err.value.hint or "uv" in err.value.hint


def test_needs_uv_message_in_every_language():
    for ui in ("it", "fr", "qc", "en"):
        text = i18n.t("engine_needs_uv", ui, cmd="sudo dnf install uv")
        assert "sudo dnf install uv" in text and "Parlà" in text


def test_restart_after_rebuild_inside_the_old_venv(newer_python, monkeypatch):
    _make_python(engine.venv_dir())
    (engine.venv_dir() / engine.UV_MARKER).write_text("3.13\n")
    monkeypatch.setattr(engine, "in_venv", lambda: True)
    monkeypatch.setattr(engine, "ENGINE_PYTHON", "3.0")    # process is not on the venv's Python
    assert engine.must_restart_in_venv()
    monkeypatch.setattr(engine, "ENGINE_PYTHON", "{}.{}".format(*__import__("sys").version_info[:2]))
    assert not engine.must_restart_in_venv()


def test_arch_package_requires_uv():
    pkgbuild = (ROOT / "packaging" / "arch" / "PKGBUILD").read_text()
    depends = pkgbuild.split("depends=(", 1)[1].split(")", 1)[0]
    assert "'uv'" in depends
    nfpm = (ROOT / "packaging" / "nfpm.yaml").read_text()
    arch = nfpm.split("archlinux:", 1)[1].split("rpm:", 1)[0]
    assert "- uv" in arch
    rpm = nfpm.split("rpm:", 1)[1].split("archlinux:", 1)[0]
    assert "- uv" in rpm


def test_update_link_accepts_repo_spelled_differently(monkeypatch):
    """The API answers with the repo's current spelling (parla -> Parla): keep its link."""
    import io
    import json as _json
    from parla import updates

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    page = "https://github.com/arturolintelligenzadelfuturo-hub/Parla/releases/tag/v9.0.0"
    monkeypatch.setattr(updates.urllib.request, "urlopen", lambda req, timeout: Resp(
        _json.dumps({"tag_name": "v9.0.0", "html_url": page}).encode()))
    assert updates.latest("arturolintelligenzadelfuturo-hub/parla") == ("9.0.0", page)
