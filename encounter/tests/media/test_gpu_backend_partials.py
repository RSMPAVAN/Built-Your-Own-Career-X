"""RealBackend keeps earlier steps' media when a later step fails (2026-12-17: a raw clip was lost)."""
import sys

import pytest

from gpu_jobs.lib import backends
from gpu_jobs.lib.backends import Plan, RealBackend
from gpu_jobs.lib.manifest import JobItem


def test_later_step_failure_keeps_raw_clip(tmp_path, monkeypatch):
    class Mod:
        @staticmethod
        def build(item, job_dir, work, vol):
            make = [sys.executable, "-c", "open('raw.mp4','wb').write(b'x')"]
            fail = [sys.executable, "-c", "import sys; sys.exit(2)"]
            return Plan([make, fail], work / "raw_up.mp4")

    monkeypatch.setattr(backends, "module_for", lambda kind: Mod)
    out = tmp_path / "out"
    out.mkdir()
    item = JobItem("sh5", "talking", ["a.png", "a.wav"], "sh5.mp4")
    with pytest.raises(RuntimeError, match="exit 2"):
        RealBackend().run(item, tmp_path, out / ".tmp.sh5.mp4")
    assert (out / "sh5.partial.raw.mp4").read_bytes() == b"x"
