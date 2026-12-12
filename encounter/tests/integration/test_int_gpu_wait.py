"""A graph node's GPU work runs as a scheduler job in the gpu pool (`wait_job`); the episode
waits on "gpu" meanwhile and resumes when the job ends. Uses a one-node test vertical."""

from __future__ import annotations

import threading
from typing import TypedDict

from fastapi.testclient import TestClient
from langgraph.graph import END, START, StateGraph

from navura_core.contract import Brief
from navura_core.graph_runtime import wait_job
from navura_core.vertical import register_vertical

from .conftest import BASE, create_episode, wait_for


class _State(TypedDict, total=False):
    episode_id: str
    stage: str
    result: dict


def _build(rt):
    def shot_gen(state: _State) -> dict:
        eid = state["episode_id"]
        job = wait_job(rt, episode_id=eid, stage="shot_gen", kind="fake_gpu", pool="gpu",
                       key=f"{eid}/shot_gen/batch1", payload={"shots": 3}, estimate_usd=0.10)
        with rt.log.step(eid, "shot_gen") as ev:
            ev.summary = f"shot_gen got {job.result}"
        return {"stage": "shot_gen", "result": job.result or {}}

    g = StateGraph(_State)
    g.add_node("shot_gen", shot_gen)
    g.add_edge(START, "shot_gen")
    g.add_edge("shot_gen", END)
    return g


register_vertical("int_gpu_test", _build, Brief, [])


def test_gpu_work_goes_through_the_scheduler(make_app):
    release = threading.Event()
    ran: list[str] = []

    def fake_gpu(job, ctx):
        ran.append(job.episode_id)
        assert release.wait(10)
        return {"clips": job.payload["shots"]}

    app = make_app(vertical="int_gpu_test")
    core = app.state.core
    core.scheduler.register("fake_gpu", fake_gpu)
    with TestClient(app, base_url=BASE) as c:
        eid = create_episode(c, "Homi Bhabha")
        ep = wait_for(lambda: (e := c.get(f"/api/episodes/{eid}").json())["state"] == "waiting_gpu" and e,
                      what="waiting_gpu")
        assert ep["waiting_on"] == "gpu" and ep["stage"] == "shot_gen"
        wait_for(lambda: ran, what="the gpu job to start")
        gpu_jobs = core.queue.list(pool="gpu")
        assert [(j.kind, j.status) for j in gpu_jobs] == [("fake_gpu", "leased")]
        release.set()
        wait_for(lambda: c.get(f"/api/episodes/{eid}").json()["state"] == "done", what="done")
        st = core.graph_rt.status(eid)
        assert st["done"] and core.graph_rt.snapshot(eid).values["result"] == {"clips": 3}
        assert ran == [eid]  # the node ran its GPU job once, even though it re-ran on resume
