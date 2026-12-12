"""Shared fixtures: a temp project root, fake GPU providers, no real network, no real .env."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from navura_core.contract import GateOption
from navura_core.doctor import Result
from navura_core.gpu_bridge.base import GpuJob, Handle, PodInfo, PollResult

ORIGIN = {"Origin": "http://127.0.0.1:8787"}
BASE = "http://127.0.0.1:8787"


class FakeProvider:
    """Records calls; never touches a network."""

    def __init__(self, name: str = "runpod", *, rate: float = 0.69, fail_times: int = 0,
                 unavailable: bool = False, polls_until_done: int = 1):
        self.name = name
        self.rate = rate
        self.fail_times = fail_times
        self.unavailable = unavailable
        self.polls_until_done = polls_until_done
        self.pods: dict[str, PodInfo] = {}
        self.submitted: list[str] = []
        self.stopped: list[str] = []
        self._polls: dict[str, int] = {}

    def available(self):
        return (not self.unavailable, "fake")

    def submit(self, job: GpuJob) -> Handle:
        from navura_core.gpu_bridge.base import ProviderUnavailable

        if self.unavailable:
            raise ProviderUnavailable("no GPU free")
        self.submitted.append(job.job_id)
        pod_id = f"{self.name}-pod-{len(self.submitted)}"
        if self.name == "runpod":
            self.pods[pod_id] = PodInfo(id=pod_id, provider=self.name, gpu="RTX 4090", status="RUNNING",
                                        usd_per_hour=self.rate)
        return Handle(provider=self.name, job_id=job.job_id,
                      ref={"pod_id": pod_id if self.name == "runpod" else None, "usd_per_hour": self.rate,
                           "gpu": "RTX 4090"})

    def poll(self, h: Handle) -> PollResult:
        n = self._polls[h.job_id] = self._polls.get(h.job_id, 0) + 1
        if self.fail_times > 0:
            self.fail_times -= 1
            return PollResult(state="failed", log_tail="CUDA OOM")
        if n >= self.polls_until_done:
            return PollResult(state="done", progress="3/3 shots")
        return PollResult(state="running", progress=f"{n}/3 shots")

    def fetch(self, h: Handle, dest: Path) -> list[Path]:
        dest.mkdir(parents=True, exist_ok=True)
        p = dest / f"{h.job_id}.mp4"
        p.write_bytes(b"fake video")
        return [p]

    def release(self, h: Handle) -> None:
        if h.ref.get("pod_id"):
            self.stop_pod(h.ref["pod_id"])

    def list_pods(self) -> list[PodInfo]:
        return [p for p in self.pods.values()]

    def stop_pod(self, pod_id: str) -> None:
        self.stopped.append(pod_id)
        if pod_id in self.pods:
            self.pods[pod_id].status = "EXITED"


class FakeTranscriber:
    def transcribe(self, path: Path, language: str | None = None):
        from navura_core.contract import Transcript

        return Transcript(text=f"heard {path.stat().st_size} bytes", language=language or "en")


def fake_doctor():
    return [Result("Python 3.11", 0, "green", "3.11"), Result("Sheets web app", 2, "amber", "not set up")]


@pytest.fixture
def root(tmp_path: Path) -> Path:
    for d in ("data", "episodes", "library"):
        (tmp_path / d).mkdir()
    return tmp_path


@pytest.fixture
def make_app(root: Path):
    from web.api.app import Settings, build_core, create_app

    def make(env: dict[str, str] | None = None, providers: list[Any] | None = None, **settings_kw: Any):
        settings_kw.setdefault("background", False)
        settings = Settings(root=root, env=env or {"SPEND_CAP_USD_PER_DAY": "3"},
                            sse_close_after_idle_s=0.5, sse_poll_s=0.05, **settings_kw)
        providers = providers if providers is not None else [FakeProvider("runpod"), FakeProvider("kaggle", rate=0)]
        core = build_core(settings, doctor=fake_doctor, providers=providers,
                          bridge_kw={"poll_s": 0, "sleep": lambda s: None}, transcriber=FakeTranscriber())
        return create_app(settings, core=core)

    return make


@pytest.fixture
def app(make_app):
    return make_app()


@pytest.fixture
def client(app):
    with TestClient(app, base_url=BASE) as c:
        yield c


@pytest.fixture
def core(app):
    return app.state.core


def brief(name: str = "Swami Vivekananda", **extra: Any) -> dict:
    b = {"guest_name": {"value": name, "source": "user"}}
    b.update(extra)
    return {"brief": b}


def new_episode(client: TestClient, name: str = "Swami Vivekananda") -> dict:
    r = client.post("/api/episodes", json=brief(name), headers=ORIGIN)
    assert r.status_code == 200, r.text
    return r.json()


def open_gate(core, eid: str, gate_id: str = "g3_script", claude_pick: str = "b"):
    """Open a gate the way a graph node does (§9): options, Claude's pick on disk, then ask."""
    gs = core.graph_rt.gates
    gs.write_options(eid, gate_id, [GateOption(option_id=o, summary=f"option {o}") for o in ("a", "b", "c")])
    gs.write_claude_pick(eid, gate_id, claude_pick, "b reads best aloud")
    return gs.open(eid, gate_id)


@pytest.fixture
def graph_calls(core):
    """Record what the API asks the graph driver to do (background=False: nothing runs)."""
    calls: list[tuple[str, str]] = []
    core.services.graph.request = lambda eid, reason: calls.append((reason, eid))
    return calls
