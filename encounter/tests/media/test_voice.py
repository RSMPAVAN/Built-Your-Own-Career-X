from pathlib import Path
import json
import subprocess
from types import SimpleNamespace

import pytest

from navura_core.media import audio, ff
from navura_core.voice import archive, dialogue, restore


class FakeRunner:
    def __init__(self, on_call=None):
        self.calls = []
        self.on_call = on_call

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        if self.on_call:
            self.on_call(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")


def test_fetch_and_separate_commands(tmp_path):
    r = FakeRunner()
    out = archive.fetch_audio("https://example.org/speech", tmp_path / "a", runner=r)
    cmd = r.calls[0]
    assert cmd[0].endswith("yt-dlp") and "-x" in cmd and "wav" in cmd and cmd[-1].endswith("speech")
    assert out == tmp_path / "a" / "source.wav"
    v = archive.separate_vocals(tmp_path / "a" / "source.wav", tmp_path / "sep", runner=r)
    assert r.calls[1][1:5] == ["-m", "demucs", "-n", "htdemucs"] and "--two-stems" in r.calls[1]
    assert v == tmp_path / "sep" / "htdemucs" / "source" / "vocals.wav"


def test_runner_failure_raises(tmp_path):
    def bad(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, "", "boom\nno network")
    with pytest.raises(RuntimeError, match="no network"):
        archive.fetch_audio("u", tmp_path, runner=bad)


def test_transcribe_with_fake_model(tmp_path):
    w = SimpleNamespace(start=0.1, end=0.4, word=" Hello", probability=0.9)
    seg = SimpleNamespace(start=0.1, end=0.9, text=" Hello there", words=[w])

    class M:
        def transcribe(self, path, **kw):
            assert kw["word_timestamps"] is True
            return iter([seg]), SimpleNamespace(language="en", duration=1.0)

    res = archive.transcribe(tmp_path / "x.wav", model=M(), out_json=tmp_path / "t.json")
    assert res.text == "Hello there" and res.segments[0].words[0].start == 0.1
    assert json.loads((tmp_path / "t.json").read_text())["segments"][0]["words"][0]["word"] == " Hello"


def test_auto_editor_trims_silence(tmp_path):
    a = audio.sine_wav(tmp_path / "a.wav", 1.0, amp_db=-6)
    s = tmp_path / "s.wav"
    ff.run(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", 2.0, "-c:a", "pcm_s16le", s])
    lst = tmp_path / "l.txt"
    lst.write_text(f"file '{a}'\nfile '{s}'\nfile '{a}'\n")
    src = tmp_path / "in.wav"
    ff.run(["-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", src])
    out = archive.trim_silence(src, tmp_path / "trim.wav")
    assert ff.duration(src) == pytest.approx(4.0, abs=0.1)
    assert ff.duration(out) < 3.0


def test_restore_steps_raise_not_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(restore, "TOOLS_DIR", tmp_path / "no-tools")
    monkeypatch.setattr(restore.shutil, "which", lambda _c: None)
    for fn in (restore.denoise, restore.restore, restore.super_resolve, restore.convert_voice):
        with pytest.raises(restore.NotInstalled, match="not installed"):
            fn(tmp_path / "a.wav", tmp_path / "b.wav")
    assert set(restore.status()) == {"DeepFilterNet", "VoiceFixer", "AudioSR", "Seed-VC"}


def _fake_tools(tmp_path, monkeypatch):
    tools = tmp_path / "tools"
    for venv, cli in (("deepfilter", "deepFilter"), ("voicefixer", "voicefixer")):
        (tools / venv / "bin").mkdir(parents=True)
        (tools / venv / "bin" / cli).write_text("#!/bin/sh\n")
    monkeypatch.setattr(restore, "TOOLS_DIR", tools)
    return tools


def test_denoise_runs_deepfilter_from_tool_venv(tmp_path, monkeypatch):
    tools = _fake_tools(tmp_path, monkeypatch)
    calls = []

    def runner(cmd, **kw):
        calls.append(cmd)
        (Path(cmd[3]) / "in_DeepFilterNet3.wav").write_bytes(b"df")

    out = restore.denoise(tmp_path / "in.wav", tmp_path / "out" / "den.wav", runner=runner)
    assert calls[0][:2] == [str(tools / "deepfilter/bin/deepFilter"), str(tmp_path / "in.wav")]
    assert calls[0][2] == "-o" and out.read_bytes() == b"df"


def test_restore_runs_voicefixer_cpu(tmp_path, monkeypatch):
    tools = _fake_tools(tmp_path, monkeypatch)
    calls = []

    def runner(cmd, **kw):
        calls.append(cmd)
        Path(cmd[cmd.index("--outfile") + 1]).write_bytes(b"vf")

    out = restore.restore(tmp_path / "in.wav", tmp_path / "vf.wav", mode=1, runner=runner)
    assert calls[0][0] == str(tools / "voicefixer/bin/voicefixer")
    assert calls[0][calls[0].index("--mode") + 1] == "1" and "--disable-cuda" in calls[0]
    assert out.read_bytes() == b"vf" and restore.status()["VoiceFixer"]


def test_dialogue_assembly_gaps_room_tone_loudness(tmp_path):
    a1 = audio.sine_wav(tmp_path / "a1.wav", 1.0, hz=220, amp_db=-12)
    g1 = audio.sine_wav(tmp_path / "g1.wav", 1.5, hz=330, amp_db=-24)
    a2 = audio.sine_wav(tmp_path / "a2.wav", 0.8, hz=220, amp_db=-12)
    lines = [{"id": "L1", "speaker": "anchor", "wav": a1},
             {"id": "L2", "speaker": "guest", "wav": g1},
             {"id": "L3", "speaker": "anchor", "wav": a2, "gap_before": -0.2}]
    dst, tims = dialogue.assemble_dialogue(lines, tmp_path / "audio", seed=3)
    assert dst.name == "dialogue.wav"
    gap = tims[1].start - tims[0].end
    assert 0.2 <= gap <= 0.5
    assert tims[2].start == pytest.approx(tims[1].end - 0.2, abs=0.01)  # interruption
    assert tims[0].start == pytest.approx(0.5)
    saved = json.loads((tmp_path / "audio" / "timings.json").read_text())
    assert [t["line_id"] for t in saved] == ["L1", "L2", "L3"]
    assert audio.measure_loudness(dst).integrated == pytest.approx(-16.0, abs=0.5)
    # deterministic for a seed
    _, again = dialogue.assemble_dialogue(lines, tmp_path / "audio2", seed=3)
    assert [t.start for t in again] == [t.start for t in tims]


def test_room_tone_level(tmp_path):
    rt = audio.room_tone(tmp_path / "rt.wav", 3.0, level_db=-50)
    assert audio.measure_loudness(rt).integrated == pytest.approx(-50, abs=1.0)
