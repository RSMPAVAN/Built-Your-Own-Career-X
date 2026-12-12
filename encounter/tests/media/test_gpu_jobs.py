import json
import subprocess
import sys
from pathlib import Path

import pytest

from gpu_jobs.lib import kaggle, manifest, pins
from gpu_jobs.lib.backends import DryRunBackend, FakeBackend
from gpu_jobs.lib.runner import run_job

ROOT = Path(__file__).resolve().parents[2]


def make_job(tmp_path, n=3, kind="talking"):
    d = tmp_path / "job_001"
    (d / "in").mkdir(parents=True)
    items = []
    for i in range(n):
        (d / "in" / f"f{i}.png").write_bytes(b"png%d" % i)
        (d / "in" / f"l{i}.wav").write_bytes(b"wav%d" % i)
        items.append({"shot_id": f"s{i}", "kind": kind, "inputs": [f"in/f{i}.png", f"in/l{i}.wav"],
                      "out_name": f"s{i}.mp4", "resolution": "720p", "seed": 100 + i})
    (d / "job.json").write_text(json.dumps({"job_id": "job_001", "items": items}))
    return d / "job.json"


def test_manifest_validation():
    ok = {"shot_id": "s1", "kind": "talking", "inputs": ["a.png"], "out_name": "s1.mp4",
          "resolution": "720p", "seed": 1}
    assert manifest.parse([ok]).items[0].seed == 1
    bad = [dict(ok, kind="dance"), dict(ok, inputs=[]), dict(ok, inputs=["../x"]),
           dict(ok, out_name="a/b.mp4"), dict(ok, resolution="4k"), dict(ok, extra=1)]
    for b in bad:
        with pytest.raises(manifest.ManifestError):
            manifest.parse([b])
    with pytest.raises(manifest.ManifestError, match="mixed"):
        manifest.parse([ok, dict(ok, shot_id="s2", out_name="s2.mp4", resolution="480p")])
    with pytest.raises(manifest.ManifestError, match="duplicate"):
        manifest.parse([ok, dict(ok, shot_id="s2")])


def test_runner_writes_outputs_and_results(tmp_path):
    job = make_job(tmp_path)
    lines = []
    res = run_job(job, FakeBackend(), progress=lines.append)
    out = job.parent / "out"
    assert res["done"] == 3 and res["failed"] == 0
    saved = json.loads((out / "results.json").read_text())
    for i in range(3):
        assert (out / f"s{i}.mp4").read_bytes().startswith(b"FAKE ")
        item = saved["items"][f"s{i}.mp4"]
        assert item["status"] == "ok" and item["seconds"] >= 0 and item["seed"] == 100 + i
    assert [l["status"] for l in lines] == ["ok"] * 3
    assert not list(out.glob(".tmp*"))


def test_runner_resumes_after_lost_session(tmp_path):
    job = make_job(tmp_path, n=4)
    first = FakeBackend(fail_on={"s2"})
    res = run_job(job, first, retries=0)
    assert res["done"] == 3 and res["failed"] == 1
    # simulate a session lost after s3 finished writing but before results were saved
    out = job.parent / "out"
    data = json.loads((out / "results.json").read_text())
    del data["items"]["s3.mp4"]
    (out / "results.json").write_text(json.dumps(data))
    second = FakeBackend()
    res = run_job(job, second)
    assert second.calls == ["s2"]  # only the failed one re-runs
    assert res["done"] == 4 and res["failed"] == 0
    assert res["items"]["s3.mp4"]["note"].startswith("found complete output")


def test_runner_retries_and_missing_inputs(tmp_path):
    job = make_job(tmp_path, n=2)
    (job.parent / "in" / "l1.wav").unlink()

    class Flaky(FakeBackend):
        def __init__(self):
            super().__init__()
            self.n = 0

        def run(self, item, job_dir, out_tmp):
            self.n += 1
            if self.n == 1:
                raise RuntimeError("CUDA OOM")
            return super().run(item, job_dir, out_tmp)

    res = run_job(job, Flaky(), retries=1)
    assert res["items"]["s0.mp4"]["attempts"] == 2 and res["items"]["s0.mp4"]["status"] == "ok"
    assert "missing inputs" in res["items"]["s1.mp4"]["error"]


@pytest.mark.parametrize("kind,first", [("talking", "generate_infinitetalk.py"),
                                        ("composite", "qwen_edit.py"),
                                        ("voice_convert", "audiosr")])
def test_dry_run_command_lines(tmp_path, kind, first, monkeypatch):
    monkeypatch.setenv("ENC_VOLUME", "/workspace")
    job = make_job(tmp_path, n=1, kind=kind)
    if kind == "talking":
        data = json.loads(job.read_text())
        data["items"][0]["resolution"] = "1080p"
        job.write_text(json.dumps(data))
    res = run_job(job, DryRunBackend(), out_dir=tmp_path / "dry")
    assert res["done"] == 1
    plan = json.loads((tmp_path / "dry" / "s0.mp4").read_text())
    flat = [" ".join(s) for s in plan["steps"]]
    assert first in flat[0]
    if kind == "talking":
        assert "--size infinitetalk-720" in flat[0] and "--base_seed 100" in flat[0]
        assert "inference_realesrgan_video.py" in flat[1] and "--face_enhance" not in flat[1]
        spec = json.loads(plan["files"]["input.json"])
        assert spec["cond_audio"]["person1"].endswith("l0.wav")
    if kind == "voice_convert":
        assert any("seed-vc/inference.py" in f for f in flat)


def test_cli_entry_runs_with_fake_backend(tmp_path):
    job = make_job(tmp_path, n=2)
    p = subprocess.run([sys.executable, "-m", "gpu_jobs.talking_shot.run", "--job", str(job),
                        "--backend", "fake"], cwd=ROOT, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert p.stdout.count("PROGRESS ") == 2 and "done=2 failed=0" in p.stdout


def test_kaggle_twin_metadata(tmp_path):
    for folder in kaggle.KINDS:
        meta = json.loads((ROOT / "gpu_jobs" / folder / "kaggle" / "kernel-metadata.json").read_text())
        assert meta == kaggle.metadata(folder)  # committed files match the generator
        assert meta["is_private"] and meta["enable_gpu"] and meta["enable_internet"]
        assert len(meta["dataset_sources"]) == 2
        nb = json.loads((ROOT / "gpu_jobs" / folder / "kaggle" / meta["code_file"]).read_text())
        assert nb["nbformat"] == 4 and any("gpu_jobs." + folder in "".join(c["source"]) for c in nb["cells"])


def test_pins_all_confirmed():
    # Pinned 2026-12-12 from the live repos; a placeholder must never reach a paid pod.
    assert pins.unconfirmed() == []
    assert pins.load()["RUNPOD_IMAGE"].startswith("runpod/pytorch@sha256:")
    p = subprocess.run(["bash", "-n", str(ROOT / "gpu_jobs" / "talking_shot" / "setup_pod.sh")])
    assert p.returncode == 0
