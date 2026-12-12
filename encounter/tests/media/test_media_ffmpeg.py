import json
import numpy as np
import pytest

from navura_core.media import audio, ff, qa, timeline, video
from navura_core.media.cache import ContentCache, cache_key
from navura_core.media.heavy import HeavyJobBusy, heavy_job


def test_conform_to_25fps(clip_factory, tmp_path):
    src = clip_factory("c30.mp4", 1.0, bars=True, fps=30)
    for method in ("fps", "mci"):
        out = video.conform_fps(src, tmp_path / f"c25_{method}.mp4", method=method)
        mi = ff.info(out)
        assert mi.fps == pytest.approx(25.0)
        assert ff.frame_count(out) == pytest.approx(25, abs=1)


def test_proxy_has_burned_timecode(clip_factory, tmp_path):
    src = clip_factory("big.mp4", 2.0, color="0x336699", size="1280x720", tone_hz=300)
    out = video.review_proxy(src, tmp_path / "proxy.mp4", start_tc="01:00:00:00")
    mi = ff.info(out)
    assert mi.height == 540 and mi.width == 960 and mi.has_audio
    assert mi.timecode == "01:00:00:00"
    a, b = ff.read_frame(out, 0.0), ff.read_frame(out, 1.0)
    # top-left box holds text that changes over time; elsewhere the flat source colour stays
    assert np.abs(a[10:40, 10:200].astype(int) - b[10:40, 10:200]).mean() > 1.0
    assert np.abs(a[400:500, 600:900].astype(int) - b[400:500, 600:900]).mean() < 2.0
    assert a[12:40, 12:200].max() > 200  # white digits on dark box
    assert video.frames_to_tc(video.tc_to_frames("00:01:02:24")) == "00:01:02:24"


def test_loudnorm_two_pass_within_half_lu(tmp_path):
    src = audio.sine_wav(tmp_path / "s.wav", 6.0, hz=440, amp_db=-30)
    out = audio.normalize_dialogue(src, tmp_path / "d.wav")
    assert out.integrated == pytest.approx(-16.0, abs=0.5) and out.true_peak <= -0.9
    m = audio.normalize_master(src, tmp_path / "m.wav")
    assert m.integrated == pytest.approx(-14.0, abs=0.5)
    assert qa.check_loudness(tmp_path / "m.wav", -14.0).passed


def test_black_frame_detection(tmp_path, clip_factory):
    a = clip_factory("a.mp4", 1.0, color="white")
    b = clip_factory("b.mp4", 0.6, color="black")
    c = clip_factory("c.mp4", 1.0, color="white")
    lst = tmp_path / "l.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in (a, b, c)))
    joined = tmp_path / "j.mp4"
    ff.run(["-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", joined])
    iv = video.black_frames(joined)
    assert len(iv) == 1 and iv[0].start == pytest.approx(1.0, abs=0.05)
    assert iv[0].duration == pytest.approx(0.6, abs=0.05)
    assert video.black_frames(a) == []
    assert not qa.check_black(joined).passed


def _colour_at(path, t):
    return ff.read_frame(path, t).reshape(-1, 3).mean(0)


@pytest.mark.parametrize("transition,cut_at", [("cut", 2.0), ("j_cut", 2.4), ("l_cut", 1.6)])
def test_jl_cut_timing(tmp_path, clip_factory, transition, cut_at):
    red = clip_factory("s1.mp4", 2.0, color="red")
    blue = clip_factory("s2.mp4", 2.0, color="blue")
    dlg = audio.sine_wav(tmp_path / "dlg.wav", 4.0, hz=220)
    shots = [{"id": "s1", "start": 0.0, "end": 2.0, "type": "talking", "transition": "cut",
              "clip": str(red)},
             {"id": "s2", "start": 2.0, "end": 4.0, "type": "talking", "transition": transition,
              "clip": str(blue), "jl_offset": 0.4}]
    sj = tmp_path / "shots.json"
    sj.write_text(json.dumps({"shots": shots}))
    out = tmp_path / "cut.mp4"
    segs = timeline.assemble(sj, dlg, out, width=320, height=180, crf=30,
                             room_tone=audio.room_tone(tmp_path / "rt.wav", 1.0),
                             edl_path=tmp_path / "edl.json")
    assert segs[1].tl_in == pytest.approx(cut_at)
    assert segs[1].src_in == pytest.approx(cut_at - 2.0)
    mi = ff.info(out)
    assert mi.duration == pytest.approx(4.0, abs=0.1) and mi.fps == pytest.approx(25)
    before, after = _colour_at(out, cut_at - 0.12), _colour_at(out, cut_at + 0.12)
    assert before[0] > 150 and before[2] < 80     # still red
    assert after[2] > 150 and after[0] < 80       # now blue
    assert json.loads((tmp_path / "edl.json").read_text())[1]["shot_id"] == "s2"


def test_short_render_from_per_speaker_clips(tmp_path, clip_factory):
    a = clip_factory("a.mp4", 1.0, size="640x360", color="red", tone_hz=300)
    b = clip_factory("b.mp4", 1.0, size="640x360", color="green", tone_hz=500)
    out = video.render_short([video.ShortPiece(a, 0, 0.8, 0.3), video.ShortPiece(b, 0.2, 1.0)],
                             tmp_path / "short.mp4", width=270, height=480)
    mi = ff.info(out)
    assert (mi.width, mi.height) == (270, 480) and mi.has_audio
    assert mi.duration == pytest.approx(1.6, abs=0.1)


def test_finish_with_lut_grain_vignette(tmp_path, clip_factory):
    src = clip_factory("g.mp4", 0.5, color="gray")
    lut = video.write_identity_cube(tmp_path / "warm.cube", warm=0.2)
    out = video.finish(src, tmp_path / "f.mp4", lut=lut)
    c = _colour_at(out, 0.2)
    assert c[0] > c[2] + 5  # warm shift applied
    centre = ff.read_frame(out, 0.2)[40:50, 75:85].mean()
    corner = ff.read_frame(out, 0.2)[:8, :8].mean()
    assert corner < centre  # vignette


def test_qa_duration_and_drift(tmp_path, clip_factory):
    long = clip_factory("long.mp4", 10.5, color="gray", size="64x36")
    assert not qa.check_duration(long, "talking").passed
    assert qa.check_duration(long, "broll").passed
    import cv2
    plate = tmp_path / "plate.png"
    cv2.imwrite(str(plate), np.full((36, 64, 3), 128, np.uint8))
    assert qa.check_color_drift(long, plate).passed
    rep = qa.check_shot({"id": "x", "type": "talking"}, long, plate=plate)
    names = {c.name: c for c in rep.checks}
    assert not rep.passed and "skipped" in names["lipsync"].note
    with pytest.raises(qa.NotInstalled):
        qa.mouth_open_series(long)


def test_lipsync_interface_with_fake_landmarks(tmp_path, clip_factory):
    clip = clip_factory("t.mp4", 1.0, color="gray", size="64x36", tone_hz=200)
    e = qa.audio_energy(clip)
    assert len(e) == pytest.approx(25, abs=1)
    c = qa.check_lipsync(clip, mouth_open=lambda f: 0.0)
    assert not c.passed and c.note == "flat signal"


def test_cache_hits_and_key_changes(tmp_path):
    src = tmp_path / "in.txt"
    src.write_text("abc")
    cache = ContentCache(tmp_path / "cache")
    calls = []

    def make(dst):
        calls.append(dst)
        dst.write_text("out")

    p1 = cache.get_or_make([src], {"w": 960}, ".txt", make)
    p2 = cache.get_or_make([src], {"w": 960}, ".txt", make)
    assert p1 == p2 and len(calls) == 1 and cache.hits == 1
    cache.get_or_make([src], {"w": 540}, ".txt", make)
    src.write_text("abd")
    cache.get_or_make([src], {"w": 960}, ".txt", make)
    assert len(calls) == 3
    assert cache_key([src], {"a": 1, "b": 2}) == cache_key([src], {"b": 2, "a": 1})

    def boom(dst):
        dst.write_text("partial")
        raise RuntimeError("crash")

    with pytest.raises(RuntimeError):
        cache.get_or_make([src], {"w": 1}, ".txt", boom)
    assert cache.lookup([src], {"w": 1}, ".txt") is None


def test_one_heavy_job_at_a_time(tmp_path):
    lock = tmp_path / "h.lock"
    with heavy_job("first", path=lock):
        assert "first" in lock.read_text()
        with pytest.raises(HeavyJobBusy, match="first"):
            with heavy_job("second", path=lock, timeout=0.2, poll=0.05):
                pass
    with heavy_job("third", path=lock, timeout=0):
        pass
