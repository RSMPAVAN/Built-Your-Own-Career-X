"""FastAPI backend (spec §14.4): the contract in `navura_core/contract.py`, served under /api.

    from web.api.app import create_app
    app = create_app()                 # real settings from .env, project root
    uvicorn.run(app, host="127.0.0.1", port=8787)

No login (§14.5): 127.0.0.1 only, Host check on every request, same-origin check on writes.
Long work never runs in a handler: the graph runs in background tasks, GPU jobs in the
scheduler, the transcriber in a worker thread.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, BackgroundTasks, FastAPI, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from sse_starlette.event import ServerSentEvent
from sse_starlette.sse import EventSourceResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from navura_core import __version__
from navura_core.artifacts import UnsafePath, resolve_artifact, safe_join
from navura_core.contract import (ClaudeTask, ClaudeTaskComplete, Episode, EpisodeCreate, Event, Gate,
                                  GateDecide, GatePick, GateWhy, Health, ManualPick, ManualTask, Transcript)
from navura_core.cost_ledger import CostLedger
from navura_core.db import connect_shared
from navura_core.disk import disk_status
from navura_core.elevenlabs_client import ElevenLabsClient
from navura_core.envfile import PROJECT_ROOT
from navura_core.episodes import EpisodeNotFound, EpisodeStore
from navura_core.events import EventLog, _row_to_event, now_iso
from navura_core.gpu_bridge import GpuBridge, providers_from_env
from navura_core.jobs import JobQueue
from navura_core.scheduler import Scheduler, slots_from_env
from navura_core.security import ALLOWED_HOSTS, ALLOWED_ORIGINS, WRITE_METHODS, host_ok, load_env, origin_ok
from navura_core.sheets_log.writer import SheetsWriter
from web.api.context import correlation_id, set_correlation_id
from web.api.errors import ERROR_RESPONSES, ApiException, error_response, install
from web.api.services import FasterWhisperTranscriber, Services, check_upload

log = logging.getLogger("navura.api")

API_VERSION = "1.0.0"  # bump on breaking contract changes (§20.2)


@dataclass
class Settings:
    root: Path = PROJECT_ROOT
    db_path: Path | None = None  # default: <root>/data/encounter.db
    env: dict[str, str] | None = None  # default: .env + process env
    dist_dir: Path | None = None  # default: <root>/web/app/dist
    background: bool = True  # scheduler, Sheets mirror, GPU watchdog
    ping_s: float = 15.0
    sse_poll_s: float = 0.25
    sse_close_after_idle_s: float | None = None  # tests only: end the stream when idle
    doctor_milestone: int = 2
    doctor_offline: bool = False
    health_cache_s: float = 300.0
    max_upload_bytes: int = 200 * 1024 * 1024
    allowed_hosts: frozenset[str] = ALLOWED_HOSTS
    allowed_origins: frozenset[str] = ALLOWED_ORIGINS
    vertical: str = "encounter"
    decisions_path: Path | None = None  # default: <root>/DECISIONS.md (tests use a tmp root)
    graph_inline: bool = False  # advance the graph inside the request instead of the scheduler
    scheduler_poll_s: float = 0.5
    shutdown_wait_s: float = 30.0


@dataclass
class Core:
    """Everything the handlers use; tests replace parts of it."""

    settings: Settings
    env: dict[str, str]
    conn: Any
    log: EventLog
    episodes: EpisodeStore
    ledger: CostLedger
    queue: JobQueue
    scheduler: Scheduler
    bridge: GpuBridge
    sheets: SheetsWriter
    eleven: ElevenLabsClient
    services: Services
    graph_rt: Any = None  # navura_core.graph_runtime.GraphRuntime (one per process)
    doctor: Callable[[], list[Any]] | None = None
    loop: Any = None  # the server's event loop, once the lifespan has started
    _cache: dict[str, tuple[float, Any]] = field(default_factory=dict)

    def cached(self, key: str, ttl: float, fn: Callable[[], Any]) -> Any:
        hit = self._cache.get(key)
        if hit and time.monotonic() - hit[0] < ttl:
            return hit[1]
        val = fn()
        self._cache[key] = (time.monotonic(), val)
        return val

    def emit(self, type: str, **kw: Any) -> Event:
        kw.setdefault("correlation_id", correlation_id())
        return self.log.emit(type, **kw)


def build_core(settings: Settings, services: Services | None = None, **overrides: Any) -> Core:
    env = settings.env if settings.env is not None else load_env()
    root = Path(settings.root)
    db_path = Path(settings.db_path or root / "data" / "encounter.db")
    conn = connect_shared(db_path)  # one connection for the whole process (API, scheduler, graph, SSE)
    log_ = overrides.pop("log", None) or EventLog(conn)
    episodes = EpisodeStore(conn, root)
    from navura_core.security import env_float

    ledger = overrides.pop("ledger", None) or CostLedger(log_, cap_usd=env_float(env, "SPEND_CAP_USD_PER_DAY", 3.0))
    queue = JobQueue(conn)
    scheduler = overrides.pop("scheduler", None) or Scheduler(queue, {}, slots=slots_from_env(env), ledger=ledger,
                                                              poll_s=settings.scheduler_poll_s)
    providers = overrides.pop("providers", None)
    bridge = overrides.pop("bridge", None) or GpuBridge(
        log_, providers if providers is not None else providers_from_env(env), ledger,
        **overrides.pop("bridge_kw", {}))
    sheets = overrides.pop("sheets", None) or SheetsWriter.from_env(env, outbox=root / "data" / "sheets_outbox.jsonl")
    log_.subscribe(sheets.enqueue)
    eleven = overrides.pop("eleven", None) or ElevenLabsClient.from_env(env, ledger=ledger)
    transcriber = overrides.pop("transcriber", None) or FasterWhisperTranscriber()
    rt = None
    if services is None:
        from navura_core.graph_runtime import GraphRuntime
        from web.api.graph_services import GRAPH_JOB, graph_services

        rt = GraphRuntime(settings.vertical, db_path=db_path, root=root, log=log_, jobs=queue,
                          decisions_path=settings.decisions_path or root / "DECISIONS.md",
                          options=overrides.pop("graph_options", None))
        services = graph_services(rt, episodes, queue, transcriber=transcriber, inline=settings.graph_inline)
        scheduler.register(GRAPH_JOB, services.graph.handler)
        if scheduler.on_event is None:
            scheduler.on_event = services.graph.on_job_event
    scheduler.register("gpu_batch", gpu_batch_handler(bridge, root))
    return Core(settings=settings, env=env, conn=conn, log=log_, episodes=episodes, ledger=ledger, queue=queue,
                scheduler=scheduler, bridge=bridge, sheets=sheets, eleven=eleven, services=services,
                graph_rt=rt, doctor=overrides.pop("doctor", None))


def gpu_batch_handler(bridge: GpuBridge, root: Path):
    """Scheduler job kind `gpu_batch` (pool gpu). Payload: {folder, dest, kaggle_kernel_dir?}, paths
    relative to the project root. Runs in a worker thread and heartbeats the lease while it polls."""
    from navura_core.gpu_bridge import load_job

    def handler(job, ctx):
        p = job.payload
        kdir = root / p["kaggle_kernel_dir"] if p.get("kaggle_kernel_dir") else None
        gjob = load_job(safe_join(root, p["folder"]), kdir, estimate_usd=job.estimate_usd)
        res = bridge.run_job(gjob, safe_join(root, p["dest"]), heartbeat=ctx.heartbeat)
        return {"provider": res.provider, "files": [str(f.relative_to(root)) for f in res.files
                                                     if f.is_relative_to(root)],
                "gpu_seconds": res.gpu_seconds, "usd": res.usd}

    return handler


# ---- access guard (pure ASGI, so SSE streams pass straight through) ---------------------


class Guard:
    def __init__(self, app: ASGIApp, settings: Settings):
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
        cid = set_correlation_id(headers.get("x-correlation-id"))
        method = scope.get("method", "GET")
        if not host_ok(headers.get("host"), self.settings.allowed_hosts):
            resp = error_response(403, "bad_host", "unknown Host header",
                                  hint="open the site at http://127.0.0.1:8787")
            return await resp(scope, receive, send)
        if method in WRITE_METHODS and not origin_ok(method, headers.get("origin"), self.settings.allowed_origins):
            resp = error_response(403, "cross_origin", "writes need a same-origin Origin header",
                                  hint="send Origin: http://127.0.0.1:8787")
            return await resp(scope, receive, send)

        async def send_with_cid(msg: dict) -> None:
            if msg["type"] == "http.response.start":
                msg.setdefault("headers", []).append((b"x-correlation-id", cid.encode()))
            await send(msg)

        await self.app(scope, receive, send_with_cid)


# ---- idempotent writes (§20.2: request IDs) ---------------------------------------------


def _idem_get(core: Core, request: Request) -> JSONResponse | None:
    key = request.headers.get("idempotency-key")
    if not key:
        return None
    r = core.conn.execute("SELECT * FROM api_idempotency WHERE key=?", (key,)).fetchone()
    if not r:
        return None
    if r["method"] != request.method or r["path"] != request.url.path:
        raise ApiException(409, "idempotency_key_reused", "this Idempotency-Key was used for another request")
    return JSONResponse(json.loads(r["body"]), status_code=r["status"], headers={"idempotent-replay": "true"})


def _idem_put(core: Core, request: Request, model: Any, status: int = 200) -> None:
    key = request.headers.get("idempotency-key")
    if key:
        core.conn.execute("INSERT OR IGNORE INTO api_idempotency VALUES (?,?,?,?,?,?)",
                          (key, request.method, request.url.path, status, model.model_dump_json(), now_iso()))


# ---- the app -------------------------------------------------------------------------------


def create_app(settings: Settings | None = None, *, services: Services | None = None,
               core: Core | None = None, **overrides: Any) -> FastAPI:
    settings = settings or Settings()
    core = core or build_core(settings, services, **overrides)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        tasks: list[asyncio.Task] = []
        core.loop = asyncio.get_running_loop()
        graph = core.services.graph
        if hasattr(graph, "wake"):
            loop = core.loop

            def wake() -> None:
                try:
                    loop.call_soon_threadsafe(core.scheduler.wake)
                except RuntimeError:  # loop closed (shutdown): the next start-up picks the job up
                    pass
            graph.wake = wake
        if settings.background:
            if hasattr(graph, "resume_all"):
                await asyncio.to_thread(graph.resume_all)  # restart: continue every unfinished episode
            tasks.append(asyncio.create_task(core.scheduler.run(), name="scheduler"))
            tasks.append(asyncio.create_task(core.sheets.run(), name="sheets"))
            tasks.append(asyncio.create_task(_watchdog(core), name="gpu-watchdog"))
        try:
            yield
        finally:
            core.scheduler.stop()
            sched = [t for t in tasks if t.get_name() == "scheduler"]
            if sched:  # let running jobs (a graph advance mid-node) finish before the process goes
                await asyncio.wait(sched, timeout=settings.shutdown_wait_s)
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    app = FastAPI(title="The Encounter API", version=API_VERSION, lifespan=lifespan,
                  description="Navura Media pipeline backend (spec §14.4). No login: localhost only, "
                              "same-origin writes (§14.5). Errors are ApiError JSON.",
                  docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
    app.state.core = core
    install(app)
    api = APIRouter(prefix="/api", responses=ERROR_RESPONSES)

    def episode_or_404(eid: str) -> Episode:
        try:
            return core.episodes.get(eid)
        except EpisodeNotFound:
            raise ApiException(404, "episode_not_found", f"no episode {eid}") from None

    # ---- health ---------------------------------------------------------------------
    @api.get("/health", response_model=Health, tags=["system"])
    async def health() -> Health:
        from web.api.health import build_health

        return await asyncio.to_thread(build_health, core)

    # ---- episodes -------------------------------------------------------------------
    @api.post("/episodes", response_model=Episode, tags=["episodes"])
    def create_episode(body: EpisodeCreate, request: Request, bg: BackgroundTasks) -> Any:
        if (hit := _idem_get(core, request)) is not None:
            return hit
        try:
            ep = core.episodes.create(body.brief, transcript=body.transcript)
        except ValueError as e:
            raise ApiException(400, "invalid_brief", str(e)) from None
        # The one episode.created event. EpisodeStore already wrote brief.json, which is all the
        # graph's intake needs, so GraphRuntime.create_episode (which would emit it too) is not called.
        core.emit("episode.created", actor="user", episode_id=ep.id, stage="intake",
                  summary=f"Brief saved for {ep.guest_name}", payload={"guest_name": ep.guest_name},
                  artifacts=[f"episodes/{ep.id}/brief.json"])
        bg.add_task(core.services.graph.start, ep.id)  # queues the first advance (or runs it inline)
        ep = core.episodes.get(ep.id)
        _idem_put(core, request, ep)
        return ep

    @api.get("/episodes", response_model=list[Episode], tags=["episodes"])
    def list_episodes() -> list[Episode]:
        return core.episodes.list()

    @api.get("/episodes/{episode_id}", response_model=Episode, tags=["episodes"])
    def get_episode(episode_id: str) -> Episode:
        return episode_or_404(episode_id)

    @api.post("/episodes/{episode_id}/run", response_model=Episode, tags=["episodes"])
    def run_episode(episode_id: str, request: Request, bg: BackgroundTasks) -> Any:
        ep = episode_or_404(episode_id)
        if (hit := _idem_get(core, request)) is not None:
            return hit
        if ep.state == "running":
            return ep  # already running: a second click does nothing
        core.episodes.set_stage(episode_id, ep.stage, "running")
        core.emit("graph.resumed", actor="user", episode_id=episode_id, stage=ep.stage,
                  summary=f"Run requested at {ep.stage}")
        bg.add_task(core.services.graph.run, episode_id)
        ep = core.episodes.get(episode_id)
        _idem_put(core, request, ep)
        return ep

    # ---- gates ----------------------------------------------------------------------
    @api.get("/gates", response_model=list[Gate], tags=["gates"])
    def list_gates(status: str | None = Query(None, pattern="^(open|picked|debating|decided)$")) -> list[Gate]:
        return core.services.gates.list(status)

    @api.get("/episodes/{episode_id}/gates/{gate_id}", response_model=Gate, tags=["gates"])
    def get_gate(episode_id: str, gate_id: str) -> Gate:
        episode_or_404(episode_id)
        return core.services.gates.get(episode_id, gate_id)

    def _gate_write(action: str):
        def handler(episode_id: str, gate_id: str, body: Any, request: Request) -> Any:
            episode_or_404(episode_id)
            if (hit := _idem_get(core, request)) is not None:
                return hit
            g = getattr(core.services.gates, action)(episode_id, gate_id, body)
            _idem_put(core, request, g)
            return g
        return handler

    pick_h, why_h, decide_h = _gate_write("pick"), _gate_write("why"), _gate_write("decide")

    @api.post("/episodes/{episode_id}/gates/{gate_id}/pick", response_model=Gate, tags=["gates"])
    def gate_pick(episode_id: str, gate_id: str, body: GatePick, request: Request) -> Any:
        return pick_h(episode_id, gate_id, body, request)

    @api.post("/episodes/{episode_id}/gates/{gate_id}/why", response_model=Gate, tags=["gates"])
    def gate_why(episode_id: str, gate_id: str, body: GateWhy, request: Request) -> Any:
        return why_h(episode_id, gate_id, body, request)

    @api.post("/episodes/{episode_id}/gates/{gate_id}/decide", response_model=Gate, tags=["gates"])
    def gate_decide(episode_id: str, gate_id: str, body: GateDecide, request: Request) -> Any:
        return decide_h(episode_id, gate_id, body, request)

    # ---- transcribe -----------------------------------------------------------------
    @api.post("/transcribe", response_model=Transcript, tags=["intake"])
    async def transcribe(audio: UploadFile = File(...), language: str | None = Form(None)) -> Transcript:
        data = await audio.read()
        name = check_upload(audio.filename or "audio.webm", len(data), settings.max_upload_bytes)
        from web.api.services import UPLOAD_TYPES

        if UPLOAD_TYPES.get(Path(name).suffix.lower()) not in ("audio", "video"):
            raise ApiException(415, "unsupported_type", "send an audio file")
        tmp = safe_join(Path(settings.root) / "data", f"tmp/transcribe-{correlation_id()}-{name}")
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(data)
        try:
            t0 = time.monotonic()
            result = await asyncio.to_thread(core.services.transcriber.transcribe, tmp, language)
        finally:
            tmp.unlink(missing_ok=True)
        core.emit("stage.progress", actor="system", stage="intake",
                  summary=f"Transcribed {len(data) // 1024} KB of audio",
                  duration_ms=int((time.monotonic() - t0) * 1000), payload={"chars": len(result.text)})
        return result

    # ---- manual tasks ---------------------------------------------------------------
    @api.get("/manual-tasks", response_model=list[ManualTask], tags=["tasks"])
    def list_manual() -> list[ManualTask]:
        return core.services.manual_tasks.list()

    @api.post("/manual-tasks/{task_id}/upload", response_model=ManualTask, tags=["tasks"])
    async def manual_upload(task_id: str, files: list[UploadFile] = File(...)) -> ManualTask:
        got = []
        for f in files:
            data = await f.read()
            check_upload(f.filename or "", len(data), settings.max_upload_bytes)
            got.append((f.filename or "upload", data))
        return await asyncio.to_thread(core.services.manual_tasks.upload, task_id, got)

    @api.post("/manual-tasks/{task_id}/done", response_model=ManualTask, tags=["tasks"])
    def manual_done(task_id: str) -> ManualTask:
        return core.services.manual_tasks.done(task_id)

    @api.post("/manual-tasks/{task_id}/pick", response_model=ManualTask, tags=["tasks"])
    def manual_pick(task_id: str, body: ManualPick) -> ManualTask:
        """Overrule the system's pick: use this upload instead."""
        return core.services.manual_tasks.pick(task_id, body.path)

    @api.get("/manual-tasks/{task_id}/references.zip", tags=["tasks"], response_class=Response,
             responses={200: {"content": {"application/zip": {}}, "description": "reference images, numbered in attach order"}})
    def manual_references(task_id: str) -> Response:
        import io
        import zipfile

        t = core.services.manual_tasks.get(task_id)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
            for i, rel in enumerate(t.reference_paths, 1):
                try:
                    p = readable_file(Path(settings.root), rel)
                except UnsafePath:
                    continue
                if p.is_file():
                    z.write(p, f"{i}_{p.name}")
        return Response(buf.getvalue(), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="references_{task_id}.zip"'})

    # ---- events ---------------------------------------------------------------------
    @api.get("/events", response_model=list[Event], tags=["events"])
    def list_events(episode_id: str | None = None, since: str | None = None, type: str | None = None,
                    limit: int = Query(200, ge=1, le=1000)) -> list[Event]:
        return core.log.list(episode_id=episode_id, since=since, type=type, limit=limit)

    @api.get("/events/stream", tags=["events"], response_class=Response,
             responses={200: {"content": {"text/event-stream": {}},
                              "description": "SSE: `event: event`, `id: <ULID>`, `data: <Event JSON>`; "
                                             "honours Last-Event-ID; `: ping` every 15 s"}})
    async def stream_events(request: Request, episode_id: str | None = None,
                            last_event_id: str | None = Query(None, description="same as the Last-Event-ID header")):
        from web.api.sse import event_stream

        last = request.headers.get("last-event-id") or last_event_id
        return EventSourceResponse(
            event_stream(core, request, episode_id=episode_id, last_event_id=last),
            ping=settings.ping_s, ping_message_factory=lambda: ServerSentEvent(comment="ping"),
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @api.get("/events/{event_id}", response_model=Event, tags=["events"])
    def get_event(event_id: str) -> Event:
        ev = core.log.get(event_id)
        if not ev:
            raise ApiException(404, "event_not_found", f"no event {event_id}")
        return ev

    # ---- Claude tasks ---------------------------------------------------------------
    @api.get("/claude-tasks", response_model=list[ClaudeTask], tags=["tasks"])
    def list_claude(status: str | None = Query(None, pattern="^(pending|claimed|done|failed)$")) -> list[ClaudeTask]:
        return core.services.claude_tasks.list(status)

    @api.post("/claude-tasks/{task_id}/complete", response_model=ClaudeTask, tags=["tasks"])
    def complete_claude(task_id: str, body: ClaudeTaskComplete, request: Request) -> Any:
        if (hit := _idem_get(core, request)) is not None:
            return hit
        t = core.services.claude_tasks.complete(task_id, body.output)  # resumes the graph (not gate_reply)
        _idem_put(core, request, t)
        return t

    # ---- artifacts ------------------------------------------------------------------
    @api.get("/artifacts/{episode_id}/{path:path}", tags=["artifacts"], response_class=FileResponse,
             responses={200: {"content": {"application/octet-stream": {}}, "description": "the file"}})
    def artifact(episode_id: str, path: str) -> FileResponse:
        try:
            p = resolve_artifact(Path(settings.root), episode_id, path)
        except UnsafePath as e:
            raise ApiException(400, "unsafe_path", str(e), hint="only files inside episodes/ and library/") from None
        if not p.is_file():
            raise ApiException(404, "artifact_not_found", f"no file {episode_id}/{path}")
        return FileResponse(p)

    @api.get("/files/{path:path}", tags=["artifacts"], response_class=FileResponse,
             responses={200: {"content": {"application/octet-stream": {}}, "description": "the file"}})
    def project_file(path: str) -> FileResponse:
        """Read-only files outside episodes (Manual task references and uploads): library/,
        assets/locked/, manual/, data/review/."""
        try:
            p = readable_file(Path(settings.root), path)
        except UnsafePath as e:
            raise ApiException(400, "unsafe_path", str(e), hint="only " + ", ".join(READABLE_DIRS)) from None
        if not p.is_file():
            raise ApiException(404, "file_not_found", f"no file {path}")
        return FileResponse(p)

    @api.api_route("/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
    def api_404(rest: str) -> None:
        raise ApiException(404, "not_found", f"no endpoint /api/{rest}")

    app.include_router(api)
    _mount_site(app, settings)
    app.add_middleware(Guard, settings=settings)
    app.version = API_VERSION
    app.extra = {"navura_core": __version__}
    return app


READABLE_DIRS = ("library/", "assets/locked/", "manual/", "data/review/", "episodes/")


def readable_file(root: Path, rel: str) -> Path:
    """`rel` resolved under one of READABLE_DIRS (no traversal, no symlink escape)."""
    top = next((d for d in READABLE_DIRS if rel.startswith(d)), None)
    if top is None:
        raise UnsafePath("not a readable folder")
    return safe_join(root / top.rstrip("/"), rel[len(top):])


def _mount_site(app: FastAPI, settings: Settings) -> None:
    """Serve the built website (`web/app/dist`) with SPA fallback, if it exists."""
    dist = Path(settings.dist_dir or Path(settings.root) / "web" / "app" / "dist")

    @app.get("/{path:path}", include_in_schema=False)
    def site(path: str) -> Response:
        index = dist / "index.html"
        if not index.is_file():
            return JSONResponse({"message": "website not built yet: cd web/app && pnpm build",
                                 "api": "/api/docs"}, status_code=404)
        if path:
            try:
                f = safe_join(dist, path)
                if f.is_file():
                    return FileResponse(f)
            except UnsafePath:
                pass
        return FileResponse(index)


async def _watchdog(core: Core, every_s: float = 60.0) -> None:
    while True:
        try:
            await asyncio.to_thread(core.bridge.watchdog_tick)
        except Exception:  # noqa: BLE001 - logged; the watchdog keeps going
            log.exception("gpu watchdog tick failed")
        await asyncio.sleep(every_s)
