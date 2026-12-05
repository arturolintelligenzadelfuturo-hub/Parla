"""0.10.1: meetings record every audio output, not only the default one."""
import array

from parla import audio

SINKS = (
    "47\talsa_output.pci-0000_00_1f.3.analog-stereo\tPipeWire\ts32le 2ch 48000Hz\tSUSPENDED\n"
    "88\tbluez_output.AA_BB_CC_DD_EE_FF.1\tPipeWire\ts16le 1ch 16000Hz\tRUNNING\n"
)


def _tone(v: int, n: int) -> bytes:
    return array.array("h", [v] * n).tobytes()


def test_parse_sinks():
    assert audio.parse_sinks(SINKS) == ["alsa_output.pci-0000_00_1f.3.analog-stereo",
                                        "bluez_output.AA_BB_CC_DD_EE_FF.1"]
    assert audio.parse_sinks("") == []


def test_monitor_device_uses_parecord(monkeypatch):
    monkeypatch.setattr(audio.shutil, "which", lambda name: "/usr/bin/" + name)
    cmd = audio.recorder_command("arecord", 16000, "bluez_output.X.monitor")
    assert cmd[0] == "parecord" and "--device=bluez_output.X.monitor" in cmd


def test_mix_many():
    out = array.array("h")
    out.frombytes(audio.mix_many([_tone(1000, 4), _tone(2000, 4), _tone(32000, 4)]))
    assert list(out) == [32767] * 4
    assert audio.mix_many([_tone(5, 3)]) == _tone(5, 3)


def _mixer(chunks):
    clock = [100.0]
    m = audio.MixRecorder("auto", 16000, 0.001, chunks.append, monitors=lambda: [])
    m._time = lambda: clock[0]
    for name in ("mic", "headphones.monitor", "speakers.monitor"):
        m.sources[name] = audio._Source(name, None, factor=1)
        m.sources[name].last = clock[0] if name != "speakers.monitor" else 0.0   # speakers suspended
    return m, clock


def _feed(m, name, data, now):
    src = m.sources[name]
    src.buf.extend(data)
    src.last = now
    m._drain()


def test_other_person_on_non_default_output_is_mixed():
    chunks = []
    m, clock = _mixer(chunks)
    # speakers (default) stay silent/suspended: they never send data
    _feed(m, "mic", _tone(10, 800), clock[0])
    assert not chunks                      # waits for the headphones
    _feed(m, "headphones.monitor", _tone(1000, 800), clock[0])
    mixed = array.array("h")
    mixed.frombytes(b"".join(chunks))
    assert len(mixed) == 800 and set(mixed) == {1010}   # my voice + the other person


def test_dead_output_does_not_block():
    chunks = []
    m, clock = _mixer(chunks)
    _feed(m, "headphones.monitor", _tone(1000, 400), clock[0])
    _feed(m, "mic", _tone(10, 400), clock[0])
    n = len(b"".join(chunks))
    clock[0] += 5                          # headset unplugged: only the mic keeps going
    _feed(m, "mic", _tone(10, 400), clock[0])
    assert len(b"".join(chunks)) == n + 800


def test_rate_factor_and_downsample():
    assert audio.rate_factor(64000 * 3, 3.0, 16000) == 2      # stereo read as mono
    assert audio.rate_factor(96000 * 3, 3.0, 16000) == 3      # 48 kHz
    assert audio.rate_factor(32000 * 3, 3.0, 16000) == 1
    out = array.array("h")
    out.frombytes(audio.downsample(array.array("h", [10, 30, 100, 300]).tobytes(), 2))
    assert list(out) == [20, 200]


def test_fast_output_never_speeds_up_the_meeting(monkeypatch):
    """Real processes: the mic at 1x, an output that arrives twice as fast (stereo)."""
    import sys
    import time
    gen = ("import sys,time,array\nv,k=int(sys.argv[1]),int(sys.argv[2])\n"
           "b=array.array('h',[v]*(1600*k)).tobytes()\n"
           "while True:\n sys.stdout.buffer.write(b); sys.stdout.buffer.flush(); time.sleep(0.1)")
    cmds = {"": [sys.executable, "-c", gen, "10", "1"], "fast.monitor": [sys.executable, "-c", gen, "1000", "2"]}
    monkeypatch.setattr(audio, "recorder_command", lambda rec, rate, device="": cmds[device])
    chunks = []
    m = audio.MixRecorder("auto", 16000, 0.5, chunks.append, monitors=lambda: ["fast.monitor"])
    m.MEASURE_SECONDS = 1.0
    m.start()
    time.sleep(4)
    m.stop()
    seconds = len(b"".join(chunks)) / 32000
    assert 3.0 <= seconds <= 4.6, seconds
    assert m.sources["fast.monitor"].factor == 2
    mixed = array.array("h")
    mixed.frombytes(b"".join(chunks)[-32000:])
    assert 1010 in set(mixed)          # the other person is in the mix
