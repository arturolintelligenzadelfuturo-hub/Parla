"""0.7.0: overlay placement with two screens, sine wave, loading percentage, no emoji."""
from pathlib import Path

from parla import overlay, stt

TWO = [(0, 0, 1920, 1080, True), (1920, 0, 1920, 1080, False)]
XRANDR = """Monitors: 2
 0: +*DP-1 1920/527x1080/296+0+0  DP-1
 1: +HDMI-1 1920/527x1080/296+1920+0  HDMI-1
"""


def test_parse_xrandr():
    assert overlay.parse_monitors(XRANDR) == TWO


def test_overlay_never_between_two_screens():
    # no window open: on the screen under the mouse pointer
    for pointer in ((100, 500), (3000, 500)):
        x, y = overlay.overlay_position(None, TWO, pointer)
        mon = TWO[0] if pointer[0] < 1920 else TWO[1]
        assert mon[0] <= x and x + overlay.W <= mon[0] + mon[2]
    # pointer unknown: primary screen, not the middle of the 3840 px desktop
    x, _ = overlay.overlay_position(None, TWO, None)
    assert x + overlay.W <= 1920
    # window open on the right screen: centred just below it
    x, y = overlay.overlay_position((2400, 100, 560, 720), TWO, (50, 50))
    assert x == 2400 + (560 - overlay.W) // 2 and y == 100 + 720 + 14
    # window at the bottom: overlay stays on screen, inside the window bottom
    x, y = overlay.overlay_position((100, 400, 560, 720), TWO, None)
    assert y + overlay.H <= 1080
    # window at the right edge of the left screen: does not spill onto the other screen
    x, _ = overlay.overlay_position((1700, 100, 560, 400), TWO, None)
    assert x + overlay.W <= 1920 or x >= 1920


def test_guess_two_screens_without_xrandr(monkeypatch):
    monkeypatch.setattr(overlay.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError()))
    assert overlay.monitors(3840, 1080)[0][2] == 1920


def test_wave_follows_voice():
    quiet = overlay.wave_points(0.05, 0)
    loud = overlay.wave_points(1.0, 0)
    spread = lambda pts: max(pts[1::2]) - min(pts[1::2])
    assert len(loud) == overlay.POINTS * 2 and spread(loud) > 5 * spread(quiet)
    assert max(loud[1::2]) <= overlay.H and min(loud[1::2]) >= 0


def test_loading_percentage(tmp_path):
    (tmp_path / "model.bin").write_bytes(b"x" * 3_000_000)
    (tmp_path / "config.json").write_text("{}")
    seen = []
    stt.read_with_progress(tmp_path, seen.append, chunk=500_000)
    assert seen == sorted(seen) and seen[-1] == 95 and len(seen) > 3


def test_no_emoji_in_menu_name():
    root = Path(__file__).resolve().parents[1]
    desktop = (root / "packaging/files/parla.desktop").read_text()
    assert "Name=Parlà\n" in desktop
    import parla
    assert parla.APP_DISPLAY == "Parlà"


def test_no_emoji_anywhere_in_the_package():
    root = Path(__file__).resolve().parents[1]
    for folder in ("src", "packaging"):
        for f in (root / folder).rglob("*"):
            if f.is_file() and f.suffix in ("", ".py", ".desktop", ".in", ".toml", ".service", ".md", ".txt"):
                text = f.read_text("utf-8", errors="ignore")
                assert "\U0001f90c" not in text and "\U0001f956" not in text, f
