import numpy as np
import pytest

from os_core import assets, gates, ledger
from os_core import ffmpeg as ff
from os_core.audio import stems
from os_core.config import SR, Profile
from os_core.qa import checks
from os_core.video import shots as sh

P = Profile()


def tone(path, sec, hz):
    t = np.arange(int(sec * SR)) / SR
    x = .3 * np.sin(2 * np.pi * hz * t) * (np.sin(2 * np.pi * .7 * t) > -.6)
    return ff.encode(x, path, SR)


@pytest.fixture(scope="module")
def talk(tmp_path_factory):
    d = tmp_path_factory.mktemp("talk")
    lines = [{"id": "a", "speaker": "anchor", "wav": tone(d / "a.wav", 4, 300), "text": "one two three four"},
             {"id": "b", "speaker": "guest", "wav": tone(d / "b.wav", 19, 150), "text": "five six"},
             {"id": "c", "speaker": "anchor", "wav": tone(d / "c.wav", 3, 300), "text": "seven", "gap_before": -.3}]
    return d, stems.build(lines, d, d / "out", P)


def test_stems_pass_every_audio_check(talk):
    d, tim = talk
    bad = [r for r in checks.stems(d / "out", tim, P) if not r["ok"]]
    assert not bad
    assert tim["wpm"]["anchor"] == pytest.approx(5 * 60 / 7, rel=.02)  # the room echo adds ~40 ms a line


def test_leak_check_catches_a_mixed_stem(talk):
    d, tim = talk
    x = {k: ff.decode(d / "out" / f"{k}.wav", SR) for k in ("anchor", "guest", "bed", "master")}
    for k, v in x.items():
        ff.encode(v + (x["guest"] * .1 if k == "anchor" else 0), d / "leaky" / f"{k}.wav", SR)
    rows = {r["check"]: r["ok"] for r in checks.stems(d / "leaky", tim, P)}
    assert rows["no other voice in a speaker's stem"] is False


def test_interruption_overlaps(talk):
    _, tim = talk
    assert tim["lines"][2]["start"] == pytest.approx(tim["lines"][1]["end"] - .3, abs=.001)


CAST = {"opening": "o", "anchor": {"talk": ["n"], "listen": ["n"]}, "guest": {"talk": ["g1", "g2"], "listen": ["g1"]}}


def timings(turns, fps=24):
    t, lines = 2.5, []
    for i, (who, sec, gap) in enumerate(turns):
        s = t + (gap if i else 0)
        lines.append({"id": f"l{i}", "speaker": who, "start": s, "end": s + sec})
        t = s + sec
    n = int(np.ceil((t + 1) * fps))
    return {"lines": lines, "frames": n, "seconds": n / fps}


@pytest.mark.parametrize("seed", range(40))
def test_plan_is_always_valid(seed):
    r = np.random.default_rng(seed)
    who = ["anchor", "guest"]
    tim = timings([(who[i % 2], float(r.uniform(.8, 45)), float(r.uniform(-.3, .6))) for i in range(12)])
    pauses = lambda w, a, b: sorted(r.uniform(a, b, int((b - a) / 2)).tolist())
    plan = sh.plan(tim, CAST, P, pauses)
    assert sh.check(plan, tim, P) == []


def test_check_catches_wrong_face_long_shot_and_empty_chairs():
    tim = timings([("anchor", 5, 0), ("guest", 5, .3)])
    plan = sh.plan(tim, CAST, P, lambda *a: [])
    plan[1]["on_screen"] = "guest"
    plan[0]["f1"] = plan[1]["f0"] = 80
    bad = " ".join(sh.check(plan, tim, P))
    assert "is shown" in bad and "empty chairs" in bad
    long = [{"id": "x", "kind": "talk", "speaker": "anchor", "on_screen": "anchor", "line": "l0", "f0": 0, "f1": tim["frames"]}]
    assert "talking shot is" in " ".join(sh.check(long, tim, P))


def test_24fps_from_a_25fps_engine_keeps_sync(tmp_path):
    """A click at 7.000 s must land on programme frame 168 when the engine's 25 fps frames play at 24."""
    x = np.zeros(10 * SR)
    x[7 * SR:7 * SR + 2400] = np.sin(np.arange(2400) * .1) * .8
    src = ff.encode(x, tmp_path / "s.wav", SR)
    y = ff.decode(stems.engine_audio(src, 0, 10, tmp_path / "e.wav", fps=24, engine_fps=25, pad=0), 16000)
    assert len(y) / 16000 * 25 == pytest.approx(240, abs=1)
    heard = int(np.argmax(np.abs(y) > .3)) / 16000
    assert heard * 25 == pytest.approx(168, abs=1)


def test_cost_gate(tmp_path):
    led = ledger.Ledger(tmp_path / "l.db")
    cheap, dear = ledger.estimate("liveact", 450, 600), ledger.estimate("longcat_720p", 450, 600)
    assert cheap.ok and not dear.ok
    led.require("ep", cheap)
    led.record_gpu("ep", 10, "test")
    with pytest.raises(ledger.OverBudget):
        led.require("ep", cheap)
    with pytest.raises(Exception, match="append only"):
        led.db.execute("DELETE FROM entry")
    assert led.total("ep") == {"cu": 10.0, "usd_cash": 0.0, "usd_loaded": 1.18}


def test_approval_lapses_when_the_work_changes(tmp_path):
    (tmp_path / "render/audio").mkdir(parents=True)
    (tmp_path / "shots.json").write_text("[]")
    (tmp_path / "render/audio/master.wav").write_bytes(b"x")
    assert not gates.approved(tmp_path, "animatic")
    gates.approve(tmp_path, "animatic", "looks good")
    assert gates.approved(tmp_path, "animatic")
    (tmp_path / "shots.json").write_text("[1]")
    assert not gates.approved(tmp_path, "animatic")


def test_assets_refuse_small_wrong_shape_duplicate_and_changed(tmp_path, monkeypatch):
    import cv2

    from os_core import config
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "p")
    pr = config.Project("x")
    for name, size in (("ok", (941, 1672)), ("small", (312, 557)), ("tall", (1920, 1080))):
        cv2.imwrite(str(tmp_path / f"{name}.png"), np.zeros((*size, 3), np.uint8))
    one = {"id": "a", "role": "plate", "src": "ok.png", "dst": "a.png"}
    for bad in ("small", "tall"):
        with pytest.raises(assets.AssetError):
            assets.import_assets(pr, [{**one, "src": f"{bad}.png"}], tmp_path)
    with pytest.raises(assets.AssetError, match="same file"):
        assets.import_assets(pr, [one, {**one, "id": "b", "dst": "b.png"}], tmp_path)
    assets.import_assets(pr, [one], tmp_path)
    assert assets.verify(pr) == []
    pr.path("a.png").write_bytes(b"changed")
    assert assets.verify(pr) and pytest.raises(assets.AssetError, assets.get, pr, "a")


def test_music_drop_is_found_and_speech_pauses_are_not():
    from os_core.style import lifts
    r, sr = np.random.default_rng(0), 16000
    n = r.standard_normal(20 * sr)
    t = np.arange(20 * sr) / sr
    assert lifts(n * np.where(t < 10, .01, .3), sr) == pytest.approx([10], abs=.5)
    assert lifts(n * np.where(t % 3 < 2.2, .1, .001), sr) == []
