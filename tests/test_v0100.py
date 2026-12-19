"""0.10.0: voice mood, Whisper confidence."""
import array
import math

from parla import audio, face, stt


def _pcm(amp: float, n: int = 2048) -> bytes:
    return array.array("h", (int(amp * 32767 * math.sin(i / 5)) for i in range(n))).tobytes()


def test_classify_voice():
    assert face.classify_voice([]) == "silent"
    assert face.classify_voice([(0.001, 0.003)] * 7) == "silent"
    assert face.classify_voice([(0.01, 0.03)] * 7) == "weak"
    # a pause between words does not make it "silent": the loudest recent block counts
    assert face.classify_voice([(0.001, 0.002)] * 6 + [(0.06, 0.3)]) == "good"
    assert face.classify_voice([(0.3, 1.0), (0.3, 0.99), (0.2, 0.5)]) == "loud"
    assert face.classify_voice([(0.3, 1.0), (0.1, 0.5)]) == "good"   # one click is not saturation


def test_recorder_voice_from_blocks():
    r = audio.Recorder.__new__(audio.Recorder)
    import collections
    r.history = collections.deque(maxlen=7)
    for _ in range(7):
        b = _pcm(0.2)
        r.history.append((audio.rms(b), audio.peak(b)))
    assert r.voice() == "good"
    assert audio.peak(_pcm(1.0)) > 0.98


def test_confidence_from_segments():
    class Seg:
        def __init__(self, s, e, lp, nsp=0.0):
            self.start, self.end, self.avg_logprob, self.no_speech_prob = s, e, lp, nsp
    sure = stt.segments_confidence([Seg(0, 2, -0.1), Seg(2, 4, -0.2)])
    unsure = stt.segments_confidence([Seg(0, 3, -1.2)])
    assert sure > 0.8 and unsure < 0.4
    assert stt.segments_confidence([]) is None
    # verbose_json from a server
    raw = '{"text": "ciao", "segments": [{"start": 0, "end": 1, "avg_logprob": -0.05}]}'
    assert stt.ServerBackend.parse_response(raw).confidence > 0.9
    assert stt.ServerBackend.parse_response('{"text": "ciao"}').confidence is None
    assert face.is_doubtful(0.3) and not face.is_doubtful(0.9) and not face.is_doubtful(None)


def test_daemon_face_and_doubt(monkeypatch):
    from parla import daemon
    c = daemon.Controller.__new__(daemon.Controller)
    c.state, c.recorder, c.meeting, c.doubt_at = "idle", None, None, 0.0
    assert c.face() == ""
    c.state = "transcribing"
    assert c.face() == "thinking"
    c.state = "idle"
    c.doubt_at = daemon.time.monotonic()
    assert c.face() == "doubt"
