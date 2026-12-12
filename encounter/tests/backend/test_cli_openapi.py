"""CLI commands (fakes only) and the committed OpenAPI file."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

import navura_core.cli_web as cli
from navura_core.cost_ledger import CostLedger
from navura_core.db import connect
from navura_core.events import EventLog
from navura_core.gpu_bridge import GpuBridge
from navura_core.gpu_bridge.base import PodInfo

from .conftest import FakeProvider

runner = CliRunner()


def _fake_bridge(tmp_path, n_pods=2, stuck=False):
    log = EventLog(connect(tmp_path / "t.db"))
    rp = FakeProvider("runpod")
    for i in range(n_pods):
        rp.pods[f"p{i}"] = PodInfo(id=f"p{i}", provider="runpod", gpu="RTX 4090", status="RUNNING", usd_per_hour=0.7)
    if stuck:
        rp.stop_pod = lambda pid: None
    led = CostLedger(log, cap_usd=3)
    return GpuBridge(log, [rp], led), led, rp


def test_gpu_status_and_stop_all(tmp_path, monkeypatch):
    br, led, rp = _fake_bridge(tmp_path)
    monkeypatch.setattr(cli, "BRIDGE_FACTORY", lambda: (br, led))
    r = runner.invoke(cli.app, ["gpu", "status"])
    assert r.exit_code == 0 and "RUNNING runpod p0" in r.output and "$0.00 of $3.00" in r.output
    r = runner.invoke(cli.app, ["gpu", "stop-all"])
    assert r.exit_code == 0 and "Stopped 2 pod(s)" in r.output and sorted(rp.stopped) == ["p0", "p1"]
    assert "No pods running" in runner.invoke(cli.app, ["gpu", "status"]).output


def test_stop_all_reports_stuck_pods(tmp_path, monkeypatch):
    br, led, _ = _fake_bridge(tmp_path, stuck=True)
    monkeypatch.setattr(cli, "BRIDGE_FACTORY", lambda: (br, led))
    r = runner.invoke(cli.app, ["gpu", "stop-all"])
    assert r.exit_code == 1


def test_clean_and_backup(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "PROJECT_ROOT", tmp_path)
    eid = "20261212-alpha"
    raw = tmp_path / "episodes" / eid / "clips" / "raw"
    raw.mkdir(parents=True)
    (raw / "a.mp4").write_bytes(b"x")
    assert runner.invoke(cli.app, ["clean", eid]).exit_code == 1  # not approved
    r = runner.invoke(cli.app, ["clean", eid, "--force"])
    assert r.exit_code == 0 and not raw.exists()
    r = runner.invoke(cli.app, ["backup", "--dest", str(tmp_path / "bk")])
    assert r.exit_code == 0 and "Backup in" in r.output


def test_events_tail_no_follow(tmp_path, monkeypatch):
    import navura_core.db as db

    monkeypatch.setattr(db, "DEFAULT_DB", tmp_path / "e.db")
    log = EventLog(connect(tmp_path / "e.db"))
    log.emit("stage.progress", actor="system", summary="hello one", episode_id="e1")
    log.emit("stage.progress", actor="system", summary="other", episode_id="e2")
    r = runner.invoke(cli.app, ["events", "tail", "--no-follow"])
    assert "hello one" in r.output and "other" in r.output
    r = runner.invoke(cli.app, ["events", "tail", "--no-follow", "--episode", "e1"])
    assert "hello one" in r.output and "other" not in r.output


def test_openapi_committed_and_current(tmp_path):
    from web.api.export_openapi import export

    committed = Path(__file__).resolve().parents[2] / "web" / "api" / "openapi.json"
    fresh = json.loads(export(tmp_path / "openapi.json").read_text())
    assert committed.exists(), "run: PYTHONPATH=. .venv/bin/python web/api/export_openapi.py"
    assert json.loads(committed.read_text()) == fresh, "openapi.json is stale: re-export it"
    paths = set(fresh["paths"])
    for p in ["/api/health", "/api/episodes", "/api/episodes/{episode_id}", "/api/episodes/{episode_id}/run",
              "/api/gates", "/api/episodes/{episode_id}/gates/{gate_id}",
              "/api/episodes/{episode_id}/gates/{gate_id}/pick", "/api/episodes/{episode_id}/gates/{gate_id}/why",
              "/api/episodes/{episode_id}/gates/{gate_id}/decide", "/api/transcribe", "/api/manual-tasks",
              "/api/manual-tasks/{task_id}/upload", "/api/manual-tasks/{task_id}/done", "/api/events",
              "/api/events/stream", "/api/claude-tasks", "/api/claude-tasks/{task_id}/complete",
              "/api/artifacts/{episode_id}/{path}"]:
        assert p in paths, p
    for model in ["Episode", "Event", "Gate", "Health", "ClaudeTask", "ManualTask", "ApiError", "Brief"]:
        assert model in fresh["components"]["schemas"], model
