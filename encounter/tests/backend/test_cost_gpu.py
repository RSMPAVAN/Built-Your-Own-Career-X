"""Cost ledger + cap, GPU bridge (fakes only), RunPod/Kaggle real code paths against fake SDK/CLI."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from navura_core.cost_ledger import CostLedger, SpendCapReached, ist_day, ist_day_bounds_utc
from navura_core.db import connect
from navura_core.events import EventLog
from navura_core.gpu_bridge import (IDLE_LIMIT_S, GpuBridge, GpuItem, GpuJob, KaggleProvider, ProviderFailed,
                                    RunPodProvider, providers_from_env)

from navura_core.gpu_bridge.base import PollResult

from .conftest import FakeProvider


@pytest.fixture
def log(tmp_path):
    return EventLog(connect(tmp_path / "t.db"))


def job(tmp_path: Path, eid: str = "20261212-alpha", jid: str = "job1", estimate: float = 0.0) -> GpuJob:
    folder = tmp_path / "gpu_jobs" / jid
    folder.mkdir(parents=True, exist_ok=True)
    return GpuJob(job_id=jid, episode_id=eid, folder=folder, estimate_usd=estimate,
                  items=[GpuItem(shot_id=f"s{i}", kind="talking", inputs=["a.wav"], out_name=f"s{i}.mp4")
                         for i in range(3)])


# ---- ledger ---------------------------------------------------------------------------


def test_ledger_totals_and_cap(log):
    led = CostLedger(log, cap_usd=1.0)
    led.record_gpu("e1", provider="runpod", gpu_seconds=1800, usd_per_hour=0.70)
    led.record_voice("e2", characters=3000, usd=0.5)
    assert led.spend_today() == pytest.approx(0.85)
    assert led.episode_spend("e1") == pytest.approx(0.35) and led.spend_by_episode()["e2"] == 0.5
    assert led.gpu_seconds_today() == 1800 and led.spend_week() == pytest.approx(0.85)
    assert led.gpu_allowed(0.1) and not led.gpu_allowed(0.2)
    with pytest.raises(SpendCapReached):
        led.ensure_gpu_allowed(0.5)
    led.record_voice(None, characters=1000, usd=0.2)
    assert led.cap_reached() and not led.gpu_allowed(0)
    ev = log.list(type="cost.gpu")[0]
    assert ev.payload["usd"] == 0.35 and ev.payload["provider"] == "runpod"


def test_ist_day_bounds():
    late_utc = datetime(2026, 12, 12, 20, 0, tzinfo=timezone.utc)  # 01:30 IST next day
    assert ist_day(late_utc) == "2026-12-13"
    a, b = ist_day_bounds_utc("2026-12-13")
    assert a == "2026-12-12T18:30:00.000Z" and b == "2026-12-13T18:30:00.000Z"


def test_episode_cost_on_api(client, core):
    from .conftest import new_episode

    eid = new_episode(client)["id"]
    core.ledger.record_voice(eid, characters=600, usd=0.1)
    assert client.get(f"/api/episodes/{eid}").json()["cost_usd"] == 0.1


# ---- bridge ---------------------------------------------------------------------------


def test_bridge_runs_job_stops_pod_logs_cost(log, tmp_path):
    rp = FakeProvider("runpod", polls_until_done=3)
    led = CostLedger(log, cap_usd=3.0)
    t = [0.0]

    def mono():
        t[0] += 100.0
        return t[0]

    br = GpuBridge(log, [rp, FakeProvider("kaggle")], led, poll_s=0, sleep=lambda s: None, monotonic=mono)
    res = br.run_job(job(tmp_path), tmp_path / "out")
    assert res.provider == "runpod" and res.files and rp.stopped == ["runpod-pod-1"]
    types = [r[0] for r in log.conn.execute("SELECT type FROM events ORDER BY rowid")]
    assert types[0] == "gpu.submitted" and "gpu.progress" in types
    assert types[-3:] == ["cost.gpu", "gpu.completed", "gpu.pod_stopped"]
    assert res.usd > 0 and led.spend_today() == pytest.approx(res.usd)
    assert (tmp_path / "gpu_jobs" / "job1" / "job.json").exists()
    assert br.sticky_provider("20261212-alpha") == "runpod"


def test_bridge_two_failures_then_kaggle(log, tmp_path):
    rp = FakeProvider("runpod", fail_times=2)
    kg = FakeProvider("kaggle", rate=0)
    br = GpuBridge(log, [rp, kg], CostLedger(log, cap_usd=3.0), poll_s=0, sleep=lambda s: None)
    res = br.run_job(job(tmp_path), tmp_path / "out")
    assert res.provider == "kaggle" and len(rp.submitted) == 2 and len(rp.stopped) == 2  # pods always stopped
    assert res.attempts == {"runpod": 2, "kaggle": 1}
    assert br.sticky_provider("20261212-alpha") == "kaggle"  # whole job re-run there: episode moves
    assert len(log.list(type="gpu.failed")) == 2


def test_bridge_unavailable_moves_on_and_all_fail(log, tmp_path):
    br = GpuBridge(log, [FakeProvider("runpod", unavailable=True), FakeProvider("kaggle", fail_times=5)],
                   CostLedger(log, cap_usd=3.0), poll_s=0, sleep=lambda s: None)
    with pytest.raises(ProviderFailed):
        br.run_job(job(tmp_path), tmp_path / "out")


def test_bridge_refuses_over_cap(log, tmp_path):
    led = CostLedger(log, cap_usd=1.0)
    led.record_gpu(None, provider="runpod", gpu_seconds=3600, usd_per_hour=0.9)
    rp = FakeProvider("runpod")
    br = GpuBridge(log, [rp], led, poll_s=0, sleep=lambda s: None)
    with pytest.raises(SpendCapReached):
        br.run_job(job(tmp_path, estimate=0.5), tmp_path / "out")
    assert rp.submitted == []  # nothing started, nothing spent


def test_bridge_stops_pod_when_cap_hit_mid_job(log, tmp_path):
    led = CostLedger(log, cap_usd=1.0)
    rp = FakeProvider("runpod", polls_until_done=100)
    polls = [0]
    orig = rp.poll

    def poll(h):
        polls[0] += 1
        if polls[0] == 2:
            led.record_voice(None, characters=1, usd=1.0)  # someone else spends the rest
        return orig(h)

    rp.poll = poll
    br = GpuBridge(log, [rp], led, poll_s=0, sleep=lambda s: None)
    with pytest.raises(SpendCapReached):
        br.run_job(job(tmp_path), tmp_path / "out")
    assert rp.stopped == ["runpod-pod-1"]


def test_bridge_counts_running_pod_cost_against_cap(log, tmp_path):
    """2026-12-17: a pod ran 5 h at $2.09/h past a $6 cap because only finished jobs were counted."""
    led = CostLedger(log, cap_usd=1.0)
    rp = FakeProvider("runpod", rate=3.6, polls_until_done=10_000)  # $0.001 per second
    t = [0.0]

    def mono():
        t[0] += 60.0
        return t[0]

    br = GpuBridge(log, [rp], led, poll_s=0, sleep=lambda s: None, monotonic=mono, stall_s=1e9)
    with pytest.raises(SpendCapReached):
        br.run_job(job(tmp_path), tmp_path / "out")
    assert rp.stopped == ["runpod-pod-1"] and led.spend_today() < 1.5  # stopped near the cap, not hours later


def test_bridge_stops_stalled_pod(log, tmp_path):
    rp = FakeProvider("runpod", polls_until_done=10_000)
    rp.poll = lambda h: PollResult(state="running", progress="volume ready")  # never moves on
    t = [0.0]

    def mono():
        t[0] += 60.0
        return t[0]

    br = GpuBridge(log, [rp], CostLedger(log, cap_usd=100), poll_s=0, sleep=lambda s: None, monotonic=mono,
                   stall_s=600)
    with pytest.raises(ProviderFailed, match="stalled"):
        br.run_job(job(tmp_path), tmp_path / "out")
    assert len(rp.stopped) == 2  # two strikes, each pod stopped


def test_resubmit_only_missing_items(log, tmp_path):
    j = job(tmp_path)
    (j.folder / "results.json").write_text('{"items": [{"shot_id": "s0", "ok": true}]}')
    seen = []
    rp = FakeProvider("runpod")
    orig = rp.submit
    rp.submit = lambda jb: (seen.append([i.shot_id for i in jb.items]), orig(jb))[1]
    GpuBridge(log, [rp], CostLedger(log, cap_usd=3), poll_s=0, sleep=lambda s: None).run_job(j, tmp_path / "o")
    assert seen == [["s1", "s2"]]


def test_watchdog_idle_and_cap(log):
    clock = [datetime(2026, 12, 12, 6, 0, tzinfo=timezone.utc)]
    rp = FakeProvider("runpod")
    from navura_core.gpu_bridge.base import PodInfo

    rp.pods["stray"] = PodInfo(id="stray", provider="runpod", gpu="RTX 4090", status="RUNNING", usd_per_hour=0.7)
    led = CostLedger(log, cap_usd=3.0)
    br = GpuBridge(log, [rp], led, clock=lambda: clock[0])
    assert br.watchdog_tick() == []  # first sight: idle clock starts
    assert len(br.pods()) == 1
    clock[0] += timedelta(seconds=IDLE_LIMIT_S - 1)
    assert br.watchdog_tick() == []
    clock[0] += timedelta(seconds=2)
    assert br.watchdog_tick() == ["stray"] and rp.stopped == ["stray"]
    rp.pods["p2"] = PodInfo(id="p2", provider="runpod", gpu="RTX 4090", status="RUNNING")
    led.record_voice(None, characters=1, usd=3.0)
    assert br.watchdog_tick() == ["p2"]  # cap reached: stop at once
    assert log.list(type="gpu.pod_stopped")[0].payload["reason"] == "daily spend cap reached"


def test_stop_all(log):
    from navura_core.gpu_bridge.base import PodInfo

    rp = FakeProvider("runpod")
    for i in range(3):
        rp.pods[f"p{i}"] = PodInfo(id=f"p{i}", provider="runpod", gpu="x", status="RUNNING")
    br = GpuBridge(log, [rp, FakeProvider("kaggle")], CostLedger(log, cap_usd=3))
    assert sorted(br.stop_all()) == ["p0", "p1", "p2"] and br.running_pods() == []


# ---- real provider code against a fake SDK / CLI ------------------------------------------


class FakeRunpodSDK:
    def __init__(self, stock=("NVIDIA RTX A6000",)):
        self.stock = set(stock)
        self.pods: dict[str, dict] = {}
        self.calls: list[tuple] = []

    def get_pods(self):
        return list(self.pods.values())

    def get_pod(self, pid):
        return self.pods.get(pid)

    def create_pod(self, **kw):
        self.calls.append(("create", kw["gpu_type_id"]))
        if kw["gpu_type_id"] not in self.stock:
            raise RuntimeError("no instances available")
        pid = f"pod{len(self.pods) + 1}"
        self.pods[pid] = {"id": pid, "name": kw["name"], "desiredStatus": "RUNNING", "costPerHr": 0.49,
                          "machine": {"gpuDisplayName": kw["gpu_type_id"]},
                          "runtime": {"ports": [{"privatePort": 22, "isIpPublic": True, "ip": "1.2.3.4",
                                                 "publicPort": 40022}]}}
        return self.pods[pid]

    def resume_pod(self, pid, gpu_count=1):
        self.pods[pid]["desiredStatus"] = "RUNNING"

    def stop_pod(self, pid):
        self.calls.append(("stop", pid))
        self.pods[pid]["desiredStatus"] = "EXITED"


def test_runpod_provider_flow_with_fakes(tmp_path):
    key = tmp_path / "id_ed25519"
    key.write_text("k")
    sdk = FakeRunpodSDK()
    cmds: list[list[str]] = []
    state = {"polls": 0}

    def run(args, timeout):
        cmds.append(args)
        if args[0] == "ssh" and "STATE=" in args[-1]:
            state["polls"] += 1
            return 0, ("STATE=done\n" if state["polls"] > 1 else "STATE=running\n") + "shot 2/3\n"
        return 0, ""

    p = RunPodProvider(api_key="x", network_volume_id="vol", ssh_key_path=str(key), sdk=sdk, run=run,
                       sleep=lambda s: None)
    j = job(tmp_path)
    h = p.submit(j)
    assert ("create", "NVIDIA GeForce RTX 4090") in sdk.calls and ("create", "NVIDIA RTX A6000") in sdk.calls
    assert h.ref["host"] == "1.2.3.4" and h.ref["port"] == 40022 and h.ref["usd_per_hour"] == 0.49
    assert any(c[0] == "rsync" for c in cmds)
    code_sync = [c for c in cmds if c[0] == "rsync" and c[-1].endswith(":/workspace/code/gpu_jobs/")]
    assert code_sync and "--include=talking_shot/***" in code_sync[0] and "--exclude=*" in code_sync[0]
    assert p.poll(h).state == "running" and p.poll(h).state == "done"
    p.fetch(h, tmp_path / "dl")
    p.release(h)
    assert ("stop", h.ref["pod_id"]) in sdk.calls
    assert [x.status for x in p.list_pods()] == ["EXITED"]
    # a second job reuses the stopped pod by name instead of creating one
    h2 = p.submit(job(tmp_path, jid="job2"))
    assert h2.ref["pod_id"] == h.ref["pod_id"]


class FakeRunpodSDKv2(FakeRunpodSDK):
    """runpod SDK 2.x / REST v2 shapes: status, cost, gpu.id, ssh.direct; strict kwargs."""

    def get_pods(self):  # the list never carries ssh.direct
        return [{**p, "ssh": {"proxy": None, "direct": None}} for p in self.pods.values()]

    def create_pod(self, *, support_public_ip=False, **kw):
        if support_public_ip is not False:
            raise ValueError("REST API v2 does not support: support_public_ip")
        self.calls.append(("create", kw["gpu_type_id"]))
        if kw["gpu_type_id"] not in self.stock:
            raise RuntimeError("no instances available")
        pid = f"pod{len(self.pods) + 1}"
        self.pods[pid] = {"id": pid, "name": kw["name"], "status": "RUNNING", "cost": 0.59,
                          "gpu": {"id": kw["gpu_type_id"], "count": 1},
                          "ssh": {"proxy": None, "direct": {"host": "5.6.7.8", "port": 41022,
                                                            "username": "root", "command": "ssh"}}}
        return self.pods[pid]

    def resume_pod(self, pid, gpu_count=None):
        if gpu_count is not None:
            raise ValueError("REST API v2 does not support gpu_count when resuming a pod")
        self.pods[pid]["status"] = "RUNNING"

    def stop_pod(self, pid):
        self.calls.append(("stop", pid))
        self.pods[pid]["status"] = "EXITED"


def test_runpod_provider_rest_v2_shapes(tmp_path):
    key = tmp_path / "id_ed25519"
    key.write_text("k")
    sdk = FakeRunpodSDKv2()
    p = RunPodProvider(api_key="x", network_volume_id="vol", ssh_key_path=str(key), sdk=sdk,
                       run=lambda a, t: (0, ""), sleep=lambda s: None)
    h = p.submit(job(tmp_path))
    assert h.ref["host"] == "5.6.7.8" and h.ref["port"] == 41022 and h.ref["usd_per_hour"] == 0.59
    assert h.ref["gpu"] == "NVIDIA RTX A6000"
    p.release(h)
    assert [x.status for x in p.list_pods()] == ["EXITED"]
    h2 = p.submit(job(tmp_path, jid="job2"))  # resume without gpu_count
    assert h2.ref["pod_id"] == h.ref["pod_id"] and sdk.pods[h.ref["pod_id"]]["status"] == "RUNNING"


def test_runpod_no_stock_is_unavailable(tmp_path):
    from navura_core.gpu_bridge.base import ProviderUnavailable

    key = tmp_path / "k"
    key.write_text("k")
    p = RunPodProvider(api_key="x", network_volume_id="v", ssh_key_path=str(key), sdk=FakeRunpodSDK(stock=()),
                       run=lambda a, t: (0, ""))
    with pytest.raises(ProviderUnavailable):
        p.submit(job(tmp_path))
    assert RunPodProvider(api_key=None, network_volume_id=None).available()[0] is False
    assert RunPodProvider(api_key=None, network_volume_id=None).list_pods() == []


def test_kaggle_provider_flow_with_fakes(tmp_path):
    kdir = tmp_path / "gpu_jobs" / "talking_shot" / "kaggle"
    kdir.mkdir(parents=True)
    (kdir / "kernel-metadata.json").write_text('{"id": "me/encounter-talking-shot", "code_file": "run.py"}')
    cmds = []
    status = iter(['status "running"', 'status "complete"'])

    def run(args, timeout):
        cmds.append(args[1:3])
        if args[1:3] == ["kernels", "status"]:
            return 0, next(status)
        if args[1:3] == ["kernels", "output"]:
            Path(args[-1]).mkdir(parents=True, exist_ok=True)
            (Path(args[-1]) / "s0.mp4").write_bytes(b"v")
        return 0, ""

    p = KaggleProvider(username="me", token_present=True, run=run)
    j = job(tmp_path)
    j.kaggle_kernel_dir = kdir
    h = p.submit(j)
    import json

    meta = json.loads((kdir / "kernel-metadata.json").read_text())
    assert meta["enable_gpu"] and meta["is_private"] and "me/encounter-gpu-job" in meta["dataset_sources"]
    assert cmds[:2] == [["datasets", "version"], ["kernels", "push"]]
    assert p.poll(h).state == "running" and p.poll(h).state == "done"
    assert [f.name for f in p.fetch(h, tmp_path / "dl")] == ["s0.mp4"]
    assert KaggleProvider(username=None, token_present=False).available()[0] is False


def test_kaggle_quota_is_unavailable(tmp_path):
    from navura_core.gpu_bridge.base import ProviderUnavailable

    kdir = tmp_path / "k"
    kdir.mkdir()
    (kdir / "kernel-metadata.json").write_text("{}")
    p = KaggleProvider(username="me", token_present=True,
                       run=lambda a, t: (1, "429 Too Many Requests") if a[1] == "kernels" else (0, ""))
    j = job(tmp_path)
    j.kaggle_kernel_dir = kdir
    with pytest.raises(ProviderUnavailable):
        p.submit(j)


def test_providers_from_env_order():
    ps = providers_from_env({"GPU_PROVIDER_ORDER": "kaggle,runpod", "KAGGLE_USERNAME": "me"})
    assert [p.name for p in ps] == ["kaggle", "runpod"]


def test_scheduler_gpu_batch_handler_end_to_end(make_app, root):
    import asyncio

    from navura_core.gpu_bridge.base import GpuItem as Item

    app = make_app()
    core = app.state.core
    j = GpuJob(job_id="jobx", episode_id="20261212-alpha", folder=root / "gpu_jobs" / "jobx",
               items=[Item(shot_id="s1", kind="talking", inputs=[], out_name="s1.mp4")])
    j.folder.mkdir(parents=True)
    j.write_manifest()
    q = core.queue.enqueue("gpu_batch", "gpu", episode_id="20261212-alpha",
                           payload={"folder": "gpu_jobs/jobx", "dest": "episodes/20261212-alpha/clips/raw"})
    core.scheduler.poll_s = 0.01
    asyncio.run(core.scheduler.drain(timeout=10))
    done = core.queue.get(q.id)
    assert done.status == "done" and done.result["provider"] == "runpod"
    assert done.result["files"] == ["episodes/20261212-alpha/clips/raw/jobx.mp4"]


def test_load_job_keeps_item_params(tmp_path):
    import json

    from navura_core.gpu_bridge import load_job

    (tmp_path / "job.json").write_text(json.dumps({"job_id": "j", "episode_id": None, "items": [
        {"shot_id": "s1", "kind": "talking", "inputs": ["in/a.png"], "out_name": "s1.mp4",
         "params": {"low_vram": True}}]}))
    j = load_job(tmp_path)
    assert j.items[0].params == {"low_vram": True}
    j.write_manifest()
    assert json.loads((tmp_path / "job.json").read_text())["items"][0]["params"] == {"low_vram": True}


def test_runpod_submit_failure_after_pod_start_stops_and_bills(log, tmp_path):
    """A failed upload after the pod is up must not leak the pod (M5 real run, 2026-12-13)."""
    key = tmp_path / "id_ed25519"
    key.write_text("k")
    sdk = FakeRunpodSDKv2()

    def run(args, timeout):
        return (12, "rsync: command not found") if args[0] == "rsync" else (0, "")

    rp = RunPodProvider(api_key="x", network_volume_id="vol", ssh_key_path=str(key), sdk=sdk, run=run,
                        sleep=lambda s: None)
    led = CostLedger(log, cap_usd=3.0)
    br = GpuBridge(log, [rp], led, poll_s=0, sleep=lambda s: None)
    with pytest.raises(ProviderFailed):
        br.run_job(job(tmp_path), tmp_path / "out")
    assert all(p["status"] == "EXITED" for p in sdk.pods.values())
    assert ("stop", "pod1") in sdk.calls
    assert log.conn.execute("select count(*) from events where type='cost.gpu'").fetchone()[0] >= 1
    ssh_cmds = []  # rsync is installed on the pod when missing
    sdk.pods["pod1"]["status"] = "RUNNING"
    rp.run = lambda a, t: (ssh_cmds.append(a), (0, ""))[1]
    rp._start_job(job(tmp_path, jid="j3"), sdk.pods["pod1"] | {"status": "RUNNING"}, __import__(
        "navura_core.gpu_bridge.base", fromlist=["Handle"]).Handle("runpod", "j3", {"pod_id": "pod1"}))
    assert any("apt-get install -y -qq rsync" in c[-1] for c in ssh_cmds if c[0] == "ssh")
