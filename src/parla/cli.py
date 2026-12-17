"""Command-line interface: `parla <command>`."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import APP_NAME, __version__, config


def _print_reply(reply: dict) -> int:
    if reply.get("ok"):
        result = reply.get("result")
        if isinstance(result, dict):
            for k, v in result.items():
                print(f"{k}: {v}")
        else:
            print(result)
        return 0
    print(f"error: {reply.get('error')}", file=sys.stderr)
    return 1


def _remote(cmd: str, arg: str | None = None) -> int:
    """Send a command to the service, starting it first if it isn't running."""
    from .daemon import send, spawn_background
    from .i18n import t
    from .notify import notify

    try:
        return _print_reply(send(cmd, arg))
    except ConnectionError:
        pass
    if cmd != "status" and spawn_background():
        import time
        # The service may restart once right after starting (switching into the
        # speech-engine environment): retry for a few seconds.
        for _ in range(40):
            try:
                return _print_reply(send(cmd, arg))
            except ConnectionError:
                time.sleep(0.25)
    ui = "it"
    try:
        ui = config.load()["general"]["ui_language"]
    except Exception:
        pass
    print(t("not_running", ui), file=sys.stderr)
    notify(t("not_running", ui), urgency="normal")
    return 2


def cmd_daemon(args) -> int:
    from .daemon import run

    config.ensure_user_config()
    return run(config.load())


def cmd_transcribe(args) -> int:
    """Transcribe an audio/video file: plain text to stdout, or meeting notes."""
    from . import audio, cleanup, stt
    from .meeting import decode_file, notes_from_file

    cfg = config.load()
    if args.language:
        cfg["general"]["language"] = args.language
    backend = stt.make_backend(cfg)
    path = Path(args.file)
    try:
        if args.notes:
            print(notes_from_file(cfg, backend, path, args.title or ""))
            return 0
        rate = cfg["audio"]["sample_rate"]
        pcm = decode_file(path, rate)
        lang = cfg["general"]["language"]
        result = backend.transcribe(audio.pcm_to_wav(pcm, rate), lang)
        print(cleanup.polish(result.text, lang if lang != "auto" else (result.language or "it"), cfg))
        return 0
    except (stt.STTError, audio.AudioError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


def cmd_config(args) -> int:
    path = config.ensure_user_config()
    if args.edit:
        editor = os.environ.get("EDITOR") or shutil.which("nano") or "vi"
        return subprocess.call([editor, str(path)])
    print(path)
    return 0


def _check(label: str, ok: bool, hint: str = "") -> bool:
    mark = "OK " if ok else "!! "
    print(f"[{mark}] {label}" + ("" if ok or not hint else f"\n       -> {hint}"))
    return ok


def cmd_doctor(_args) -> int:
    """Check the system and explain how to fix what is missing."""
    from . import audio, distro, inject, platforms

    print(f"{APP_NAME} {__version__} — system check\n")
    print(f"       system: {distro.pretty_name()} (family: {distro.family()}), Python {sys.version.split()[0]}")
    try:
        cfg = config.load()
        _check(f"config {config.config_path()}", True)
    except Exception as exc:
        _check("config", False, str(exc))
        return 1
    ok = True
    session = inject.session_type()
    print(f"       session: {session} ({os.environ.get('XDG_CURRENT_DESKTOP', '?')})")

    try:
        cmd = audio.recorder_command(cfg["audio"]["recorder"], 16000)
        _check(f"audio recorder: {cmd[0]}", True)
    except audio.AudioError as exc:
        ok &= _check("audio recorder", False, str(exc))
    if cfg["meeting"].get("source", "both") != "mic":
        _check("system audio capture for online meetings (parecord)", bool(shutil.which("parecord")),
               distro.install_hint("pulse") + "   (works with PipeWire too)")
        if shutil.which("parecord"):
            outs = audio.list_sink_monitors()
            print(f"       meeting records these audio outputs: {', '.join(outs)}")
    clip = platforms.current().clipboard_tool()
    ok &= _check(f"clipboard tool: {clip or '-'}", clip is not None,
                 platforms.current().install_hint("clipboard"))
    notifier = platforms.current().notifier_tool()
    if notifier != "":
        _check(f"notifications ({notifier or '-'})", bool(notifier), platforms.current().install_hint("notify"))

    backend = cfg["stt"]["backend"]
    if backend == "faster-whisper":
        from . import engine
        _check("local speech engines (sherpa-onnx + faster-whisper)", engine.is_installed(),
               "installed automatically when the service starts (needs internet once); or: parla setup-local")
        if engine.uses_uv_python():
            print(f"       speech engine runs on its own Python {engine.ENGINE_PYTHON}")
        elif (not engine.is_installed() and not engine.python_is_tested()
              and not engine.system_engine_python() and not engine.find_uv(fetch=False)):
            _check(f"Python {sys.version.split()[0]} is newer than the tested engine "
                   f"(Python {engine.ENGINE_PYTHON}): install Python {engine.ENGINE_PYTHON} or uv",
                   False, engine._engine_python_hint())
    elif backend == "server":
        import urllib.error
        import urllib.request
        url = cfg["stt"]["server_url"]
        base = url.split("/v1/")[0]
        try:
            from .cleanup import open_url
            open_url(base, 3).close()
            reachable = True
        except urllib.error.HTTPError:
            reachable = True  # the server answered, even if with 404 on /
        except Exception:
            reachable = False
        ok &= _check(f"transcription server {base}", reachable,
                     "start it on your server, e.g.: docker run -p 8000:8000 "
                     "ghcr.io/speaches-ai/speaches:latest-cpu  — or use parla setup-local")
    else:
        ok &= _check(f"whisper.cpp ({cfg['stt']['whisper_cpp_bin']})",
                     bool(shutil.which(cfg["stt"]["whisper_cpp_bin"])), "build whisper.cpp or change backend")
    if cfg["cleanup"].get("llm"):
        from .cleanup import OllamaError, ollama_generate
        try:
            ollama_generate(cfg["cleanup"]["ollama_url"], cfg["cleanup"]["ollama_model"], "ok", timeout=20)
            _check("Ollama", True)
        except OllamaError as exc:
            _check("Ollama (optional)", False, str(exc))
    from .daemon import is_running, log_path
    _check("Parlà service running", is_running(), "start it: parla daemon &   (log: " + str(log_path()) + ")")
    print()
    print("All good!" if ok else "Fix the items marked !! and run `parla doctor` again.")
    return 0 if ok else 1


def cmd_gui(_args) -> int:
    from .gui import main as gui_main

    return gui_main()


def cmd_badge(_args) -> int:
    from .badge import main as badge_main

    return badge_main()


def cmd_setup_local(args) -> int:
    """Install the local engines (sherpa-onnx + faster-whisper) in the private venv and switch to local."""
    from . import engine

    try:
        engine.install()
    except engine.EngineError as exc:
        print(exc, file=sys.stderr)
        return 1
    path = config.ensure_user_config()
    text = path.read_text("utf-8")
    import re
    text = re.sub(r'(?m)^backend = ".*"', 'backend = "faster-whisper"', text, count=1)
    text = re.sub(r'(?m)^model = ".*"', f'model = "{args.model}"', text, count=1)
    path.write_text(text, "utf-8")
    print(f"Done. Backend set to faster-whisper, model {args.model!r}.")
    print("The model is downloaded on first use. Restart Parlà (log out/in or: pkill -f 'parla daemon').")
    return 0


def cmd_offline_bundle(args) -> int:
    from . import engine
    try:
        out = engine.make_bundle(Path(args.dest).expanduser().resolve())
    except engine.EngineError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Bundle ready: {out}\nCopy it to the other PC and run: parla offline-install {out.name}")
    return 0


def cmd_offline_install(args) -> int:
    from . import engine
    try:
        engine.install_bundle(Path(args.file).expanduser())
    except (engine.EngineError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print("Restart Parlà: pkill -f 'parla daemon' and open it from the menu.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="parla",
        description=f"{APP_NAME} — voice dictation and meeting notes for Linux (it/fr/qc)",
    )
    p.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    d = sub.add_parser("daemon", help="run the background service (systemd starts it for you)")
    d.add_argument("--no-hotkey", action="store_true", help=argparse.SUPPRESS)  # old option, now the default
    d.set_defaults(func=cmd_daemon)

    for name, help_ in [("toggle", "start/stop dictation (bind this to a desktop shortcut)"),
                        ("start", "start dictation"), ("stop", "stop and insert the text"),
                        ("cancel", "stop and discard"), ("paste-last", "paste the last dictation again"),
                        ("status", "show the service state")]:
        sp = sub.add_parser(name, help=help_)
        sp.set_defaults(func=lambda a, n=name: _remote(n))

    lg = sub.add_parser("lang", help="set dictation language (it, fr, qc, en, auto) or cycle")
    lg.add_argument("language", nargs="?", choices=["it", "fr", "qc", "en", "auto"])
    lg.set_defaults(func=lambda a: _remote("lang", a.language))

    m = sub.add_parser("meeting", help="record a meeting and write notes")
    m.add_argument("action", choices=["start", "stop", "toggle"])
    m.add_argument("title", nargs="?", default="")
    m.set_defaults(func=lambda a: _remote(f"meeting-{a.action}", a.title))

    tr = sub.add_parser("transcribe", help="transcribe an audio/video file")
    tr.add_argument("file")
    tr.add_argument("--notes", action="store_true", help="write meeting notes with summary")
    tr.add_argument("--title", help="title for the notes")
    tr.add_argument("-l", "--language", choices=["it", "fr", "qc", "en", "auto"])
    tr.set_defaults(func=cmd_transcribe)

    c = sub.add_parser("config", help="print the config path (or --edit)")
    c.add_argument("--edit", action="store_true")
    c.set_defaults(func=cmd_config)

    sub.add_parser("doctor", help="check the system setup").set_defaults(func=cmd_doctor)
    sub.add_parser("gui", help="open the Parlà window").set_defaults(func=cmd_gui)
    sub.add_parser("badge", help="the listening logo while the window is hidden (started by the service)"
                   ).set_defaults(func=cmd_badge)

    sl = sub.add_parser("setup-local", help="install the offline speech engines (Parakeet and Whisper)")
    sl.add_argument("--model", default="parakeet-v3",
                    help="parakeet-v3 (default) or a Whisper model: tiny, base, small, medium, large-v3-turbo")
    sl.set_defaults(func=cmd_setup_local)

    ob = sub.add_parser("offline-bundle", help="pack speech engine + models to install on a PC without internet")
    ob.add_argument("dest", nargs="?", default=".", help="folder or .tar.gz path")
    ob.set_defaults(func=cmd_offline_bundle)
    oi = sub.add_parser("offline-install", help="install speech engine + models from an offline bundle")
    oi.add_argument("file")
    oi.set_defaults(func=cmd_offline_install)
    return p


def main(argv: list[str] | None = None) -> int:
    # Transcripts, recordings, logs and the control socket are private: other local
    # users must not read them (Debian 12 homes are world-readable by default).
    os.umask(0o077)
    # No Hugging Face usage statistics (also set by the Linux launcher).
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("DO_NOT_TRACK", "1")
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except config.ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
