import json
import random
import subprocess
import sys
import tarfile
from pathlib import Path

import cv2
import numpy as np
import pytest

from os_core import assets, bakeoff, colab_bridge as cb, config, gates, ledger
from os_core import ffmpeg as ff
from os_core.config import ROOT, SR, Project, write_json

sys.path.insert(0, str(ROOT / "colab"))
import worker  # noqa: E402


@pytest.fixture
def show(tmp_path, monkeypatch):
    """A tiny approved production: a talking shot, a listening shot and a b-roll slot."""
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "p")
    pr = Project("x")
    write_json(pr.path("bible/delivery_profile.json"), {})
    r = np.random.default_rng(0)
    for n in ("n", "g"):
        cv2.imwrite(str(tmp_path / f"{n}.png"), cv2.GaussianBlur(r.integers(0, 255, (1080, 1920, 3), np.uint8), (0, 0), 9))
    assets.import_assets(pr, [{"id": n, "role": "frame", "who": w, "src": f"{n}.png", "dst": f"{n}.png"}
                              for n, w in (("n", "anchor"), ("g", "guest"))], tmp_path)
    prod = pr.production("e")
    t = np.arange(5 * SR) / SR
    for i, k in enumerate(("anchor", "guest", "master")):
        ff.encode(.2 * np.sin(2 * np.pi * (200 + 90 * i) * t), prod / f"render/audio/{k}.wav", SR)
    shot = lambda i, kind, who, a, f0, f1: {"id": i, "kind": kind, "speaker": "anchor", "on_screen": who, "line": "l", "asset": a, "f0": f0, "f1": f1}
    write_json(prod / "shots.json", [shot("s0", "broll", None, None, 0, 24), shot("s1", "talk", "anchor", "n", 24, 60),
                                     shot("s2", "reaction", "guest", "g", 60, 84), shot("s3", "broll", None, None, 84, 96)])
    write_json(prod / "conversation.json", {"broll": {}, "face_refs": {}})
    write_json(prod / "bakeoff.json", {"first": "s1", "last": "s3", "seed": 1, "enlarge": 2.0, "crops": {"n": [840, 90], "g": [1060, 110]},
                                       "prompts": {w: {"talk": "t", "listen": "l"} for w in ("anchor", "guest")}})
    gates.approve(prod, "animatic", "ok")
    return pr, prod


def clip(path, job, item, short=0, value=200):
    path.parent.mkdir(parents=True, exist_ok=True)
    w = ff.VideoWriter(path, *job["size"], job["fps"])
    for _ in range(item["frames"] - short):
        w.write(np.full((job["size"][1], job["size"][0], 3), value, np.uint8))
    w.close()
    path.with_suffix(".json").write_text(json.dumps({"hash": item["hash"], "sha256": assets.sha256(path)}))


def test_job_is_the_same_scene_for_every_engine(show):
    pr, prod = show
    jobs = {e: bakeoff.build(pr, prod, e) for e in bakeoff.ENGINES}
    for e, (job, src) in jobs.items():
        assert [i["id"] for i in job["items"]] == ["s1", "s2"]
        for i in job["items"]:
            sec = len(ff.decode(src / i["audio"], 16000)) / 16000
            assert sec * job["fps"] == pytest.approx(i["frames"], abs=1.5)     # one engine frame per programme frame
            assert cv2.imread(str(src / i["image"])).shape[:2] == (job["size"][1], job["size"][0])
    assert jobs["liveact"][0] == bakeoff.build(pr, prod, "liveact")[0]           # same inputs, same hashes
    assert len({j["items"][0]["hash"] for j, _ in jobs.values()}) == 3


def test_changed_preview_blocks_the_job(show):
    pr, prod = show
    (prod / "render/audio/master.wav").write_bytes(b"new")
    with pytest.raises(PermissionError):
        bakeoff.build(pr, prod, "liveact")


def test_films_keep_the_cut_and_refuse_short_clips(show, tmp_path):
    pr, prod = show
    job, _ = bakeoff.build(pr, prod, "liveact")
    for i in job["items"]:
        clip(tmp_path / f"c/{i['id']}.mp4", job, i, short=bakeoff.TAIL - 1)
    out = tmp_path / "A.mp4"
    assert bakeoff.assemble(pr, prod, "liveact", tmp_path / "c", out) == 72
    v = ff.video_info(out)
    assert (v["frames"], v["width"], v["height"], v["fps"], v["audio"]) == (72, 1920, 1080, 24, True)
    clip(tmp_path / "c/s1.mp4", job, job["items"][0], short=bakeoff.TAIL + 1)
    with pytest.raises(ValueError, match="frames"):
        bakeoff.assemble(pr, prod, "liveact", tmp_path / "c", out)


def test_comparison_is_blind(show):
    pr, prod = show
    root = prod / "render/bakeoff"
    for e in ("liveact", "longcat"):
        job, _ = bakeoff.build(pr, prod, e)
        for i in job["items"]:
            clip(root / e / "clips" / f"{i['id']}.mp4", job, i)
    pytest.importorskip("face_recognition")
    rep = bakeoff.compare(pr, prod, random.Random(1))
    assert set(rep) == {"A", "B"} and sorted(json.loads((root / "key.json").read_text()).values()) == ["liveact", "longcat"]
    shown = json.dumps(rep) + " ".join(p.name for p in (root / "blind").iterdir())
    assert not any(e in shown for e in bakeoff.ENGINES)


class FakeColab:
    """Stands in for the `colab` command and the VM behind it."""

    def __init__(self, job, tmp, fail=None, corrupt=(), finish=True, stop_fails=0):
        self.job, self.vm, self.fail, self.corrupt, self.finish = job, tmp / "vm", fail, corrupt, finish
        self.calls, self.stop_fails, self.now = [], stop_fails, 0.0

    def __call__(self, cmd, *a, timeout=0):
        self.calls.append(cmd)
        rc = int(cmd == self.fail)
        if cmd == "stop" and self.stop_fails:
            self.stop_fails, rc = self.stop_fails - 1, 1
        if cmd == "upload" and not rc:
            with tarfile.open(a[2]) as t:
                self.names, self.sent = t.getnames(), json.load(t.extractfile("job.json"))
        if cmd == "exec" and not rc:
            compile(Path(a[-1]).read_text(), "start.py", "exec")
            for i in self.sent["items"]:
                clip(self.vm / f"out/{i['id']}.mp4", self.job, i)
                if i["id"] in self.corrupt:
                    (self.vm / f"out/{i['id']}.mp4").write_bytes(b"half")
            (self.vm / "run.log").write_text("log")
            (self.vm / "status.json").write_text(json.dumps({"seconds": 50, "vram": 40000}))
            if self.finish:
                (self.vm / "exit.txt").write_text("exit 0")
        if cmd == "download":
            src = self.vm / a[2].removeprefix("/content/job/")
            if not src.exists():
                rc = 1
            else:
                Path(a[3]).write_bytes(src.read_bytes())
        return subprocess.CompletedProcess(cmd, rc, "", "boom" if rc else "")

    def sleep(self, s):
        self.now += s


@pytest.fixture
def rent(show, tmp_path, monkeypatch):
    pr, prod = show
    monkeypatch.setattr(cb.shutil, "which", lambda n: "/x/colab")
    gates.approve(prod, "colab_rules", "go")
    job, src = bakeoff.build(pr, prod, "liveact")
    led = ledger.Ledger(tmp_path / "l.db")

    def go(**k):
        f = FakeColab(job, tmp_path, **k)
        said = []
        try:
            res = cb.run(prod, job, src, tmp_path / "clips", led, call=f, clock=lambda: f.now, sleep=f.sleep, say=said.append)
        except cb.BridgeError as e:
            res = e
        return f, res, said
    return go, led, prod


def test_run_saves_clips_stops_and_resumes(rent):
    go, led, _ = rent
    f, res, _ = go(corrupt=("s2",))
    assert res["left"] == ["s2"] and res["made"] == 1 and f.calls[-1] == "stop"
    assert "colab/worker.py" in f.names and not [n for n in f.names if n.startswith("/") or ".." in n]
    first = led.total("e/bakeoff")["cu"]
    assert first > 0
    f, res, _ = go()
    assert [i["id"] for i in f.sent["items"]] == ["s2"] and res["left"] == []
    f, res, _ = go()
    assert f.calls == [] and res["ended"] == "nothing to do"


@pytest.mark.parametrize("step", ["new", "upload", "exec"])
def test_a_failure_still_stops_the_vm_and_is_paid_for(rent, step):
    go, led, _ = rent
    f, res, _ = go(fail=step)
    assert isinstance(res, cb.BridgeError) and f.calls[-1] == "stop"
    assert led.db.execute("SELECT COUNT(*) FROM entry").fetchone()[0] == 1


def test_a_run_that_never_ends_hits_the_limit(rent):
    go, led, _ = rent
    f, res, _ = go(finish=False)
    assert res["ended"] == "time limit" and f.calls[-1] == "stop" and led.total("e/bakeoff")["cu"] <= cb.TEST_CU


def test_an_unconfirmed_stop_is_reported(rent):
    go, _, _ = rent
    f, res, said = go(stop_fails=1)
    assert res["stopped"] and f.calls.count("stop") == 2


def test_warns_when_the_vm_will_not_stop(rent):
    go, _, _ = rent
    _, res, said = go(stop_fails=9)
    assert not res["stopped"] and "WARNING" in said[-1]


def test_nothing_is_rented_without_the_owner_or_the_budget(rent):
    go, led, prod = rent
    led.record_gpu("e/bakeoff", 25, "earlier")
    with pytest.raises(ledger.OverBudget):
        go()
    a = json.loads((prod / "approvals.json").read_text())
    del a["colab_rules"]
    write_json(prod / "approvals.json", a)
    f, res, _ = go()
    assert isinstance(res, cb.BridgeError) and f.calls == []


def test_worker_guard_and_resume(tmp_path):
    with pytest.raises(SystemExit):
        worker.guard(16000)
    worker.guard(40000)
    it = {"id": "a", "hash": "h", "frames": 5}
    job = {"size": [64, 64], "fps": 24, "items": [it, {**it, "id": "b"}]}
    clip(tmp_path / "a.mp4", job, it)
    assert [i["id"] for i in worker.pending(job, tmp_path)] == ["b"]
    clip(tmp_path / "raw/b.mp4", job, it)
    sizes, where = {}, {"b": tmp_path / "raw/b.mp4"}
    assert worker.collect(job["items"][1:], where, tmp_path, sizes, False) == []      # may still be growing
    assert worker.collect(job["items"][1:], where, tmp_path, sizes, False) == ["b"]
    assert worker.pending(job, tmp_path) == []
