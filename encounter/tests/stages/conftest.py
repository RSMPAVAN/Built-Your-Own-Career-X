"""Fakes for the real stage bodies (M9): no network, no spend, tiny generated media.

- ElevenLabs: `httpx.MockTransport` (subscription, TTS, Voice Design) with a call log.
- GPU: a fake `gpu_batch` worker that claims the scheduler job, makes the outputs a real pod
  would (composites with the Mac fallback code, talking clips with a blinking corner box and a
  gated tone so lip-sync correlates) and completes the job.
- Faces: crops of assets/locked/anchor/w09.png (read only; copied into the tmp root).
"""

from __future__ import annotations

import base64
import json
import shutil
from pathlib import Path

import cv2
import httpx
import numpy as np
import pytest

from navura_core.contract import Brief, BriefField, GateDecide, GatePick
from navura_core.cost_ledger import CostLedger
from navura_core.elevenlabs_client import ElevenLabsClient
from navura_core.graph_runtime import GraphRuntime
from navura_core.jobs import JobQueue
from navura_core.media import ff
from navura_core.media.audio import sine_wav
from verticals.encounter.simulate import Simulator
from verticals.encounter.stages import frames as FR
from verticals.encounter.stages import wardrobe as W
from verticals.encounter.stages.common import sha256_file, write_json

PROJECT = Path(__file__).resolve().parents[2]
W09 = PROJECT / "assets" / "locked" / "anchor" / "w09.png"
ENV = {"ELEVENLABS_API_KEY": "test-key", "NITHYA_VOICE_ID": "nithya-test", "RUNPOD_API_KEY": "test-runpod",
       "SPEND_CAP_USD_PER_DAY": "3"}


@pytest.fixture(autouse=True)
def _heavy_lock(tmp_path, monkeypatch):
    monkeypatch.setenv("ENC_HEAVY_LOCK", str(tmp_path / "heavy.lock"))


# ---- images ----------------------------------------------------------------------------

def w09() -> np.ndarray:
    img = cv2.imread(str(W09))
    assert img is not None
    return img


def face_crop(variant: int = 0) -> np.ndarray:
    """Crops of w09 around Nithya's face (face box at full scale ~ y 264-624, x 1456-1816)."""
    img = w09()
    boxes = [(100, 1000, 1150, 2150), (200, 900, 1300, 2000), (60, 1100, 1050, 2250)]
    y0, y1, x0, x1 = boxes[variant % 3]
    c = img[y0:y1, x0:x1]
    return c[:, ::-1].copy() if variant == 1 else c


def anchor_plate() -> np.ndarray:
    """A 960x540 'plate' with Nithya in it (w09 scaled)."""
    return cv2.resize(w09(), (960, 540), interpolation=cv2.INTER_AREA)


def empty_plate() -> np.ndarray:
    y, x = np.mgrid[0:540, 0:960]
    return np.dstack([60 + 40 * x / 960, 70 + 30 * y / 540, 90 + 0 * x]).astype(np.uint8)


def ellipse_segmenter(rgb: np.ndarray) -> np.ndarray:
    h, w = rgb.shape[:2]
    m = np.zeros((h, w), np.float32)
    cv2.ellipse(m, (w // 2, h // 2), (int(w * 0.45), int(h * 0.48)), 0, 0, 360, 1.0, -1)
    return m


def install_plates(root: Path, slug: str = "grey_blazer", only: tuple[str, ...] | None = None) -> dict[str, str]:
    adir = root / "library" / "wardrobe" / slug / "angles"
    adir.mkdir(parents=True, exist_ok=True)
    plates = {}
    for pid in only or (W.REQUIRED_PLATES + W.OPTIONAL_PLATES):
        img = empty_plate() if pid.startswith("A2") else anchor_plate()
        cv2.imwrite(str(adir / f"{pid}.png"), img)
        plates[pid] = sha256_file(adir / f"{pid}.png")
    write_json(adir / "approved.json", {"approved": True, "plates": plates})
    return plates


def copy_anchor_refs(root: Path) -> None:
    d = root / "assets" / "locked" / "anchor"
    d.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(W09, d / "w09.png")  # copy OUT of assets into the tmp root (read only use)


def guest_photos(tmp: Path) -> list[Path]:
    out = []
    for i in range(3):
        p = tmp / "uploads" / f"guest_{i + 1}.png"
        p.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(p), face_crop(i))
        out.append(p)
    return out


# ---- fake ElevenLabs ---------------------------------------------------------------------

class FakeEleven:
    def __init__(self, tmp: Path, *, seconds: float = 1.2, credits: int = 100000):
        self.calls: list[tuple[str, str]] = []
        self.credits = credits
        self.wav = sine_wav(tmp / "fake_tts.wav", seconds, hz=220.0, amp_db=-18.0).read_bytes()

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.calls.append((req.method, req.url.path))
        assert req.headers["xi-api-key"] == "test-key"
        p = req.url.path
        if p == "/v1/user/subscription":
            return httpx.Response(200, json={"character_limit": self.credits, "character_count": 0, "tier": "starter"})
        if p.startswith("/v1/text-to-speech/"):
            return httpx.Response(200, content=self.wav)
        if p == "/v1/text-to-voice/create-previews":
            body = json.loads(req.content)
            assert 100 <= len(body["text"]) <= 1000
            return httpx.Response(200, json={"previews": [
                {"generated_voice_id": f"gen-{c}", "audio_base_64": base64.b64encode(self.wav).decode()}
                for c in "abc"]})
        if p == "/v1/text-to-voice":
            return httpx.Response(200, json={"voice_id": "guest-" + json.loads(req.content)["generated_voice_id"]})
        return httpx.Response(404, json={"detail": "unknown"})

    def client(self, ledger: CostLedger) -> ElevenLabsClient:
        return ElevenLabsClient("test-key", ledger=ledger, transport=httpx.MockTransport(self.handler),
                                concurrency=2, sleep=lambda s: None)

    def tts_calls(self) -> int:
        return sum(1 for _, p in self.calls if p.startswith("/v1/text-to-speech/"))


# ---- fake GPU worker ---------------------------------------------------------------------

def talking_clip(frame: Path, wav: Path, out: Path, size: str = "640:360") -> Path:
    d = max(0.4, ff.duration(wav))
    blink = "lt(mod(t\\,0.4)\\,0.2)"
    graph = (f"[0:v]scale={size},format=yuv420p,"
             f"drawbox=x=0:y=0:w=40:h=40:color=white:t=fill:enable='{blink}'[v];"
             f"[1:a]volume='if({blink},1,0)':eval=frame[a]")
    ff.run(["-loop", "1", "-framerate", 25, "-i", frame, "-f", "lavfi", "-i", f"sine=frequency=300:duration={d}",
            "-filter_complex", graph, "-map", "[v]", "-map", "[a]", "-t", f"{d:.3f}", "-r", 25,
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", out])
    return out


def corner_mouth(frame: np.ndarray) -> float:
    return float(frame[:20, :20].mean() / 255.0)


class FakeGpu:
    """Plays the pod: reads gpu_jobs/<id>/job.json, writes outputs to dest, completes the job."""

    def __init__(self, rt: GraphRuntime, *, fail_kinds: tuple[str, ...] = ()):
        self.rt, self.fail_kinds, self.jobs = rt, fail_kinds, []

    def run_pending(self) -> str | None:
        job = self.rt.jobs.claim("gpu", "fake-worker", lease_s=60)
        if job is None:
            return None
        self.jobs.append(job)
        root = self.rt.root
        folder = root / job.payload["folder"]
        man = json.loads((folder / "job.json").read_text())
        kinds = {i["kind"] for i in man["items"]}
        if kinds & set(self.fail_kinds):
            self.rt.jobs.fail(job.id, "fake-worker", "ProviderFailed: fake pod failed", retry=False)
            return job.id
        dest = root / job.payload["dest"]
        dest.mkdir(parents=True, exist_ok=True)
        files = []
        for it in man["items"]:
            ins = [folder / p for p in it["inputs"]]
            out = dest / it["out_name"]
            if it["kind"] == "composite":
                FR.composite_local(ins[0], ins[1], out, it["shot_id"], ellipse_segmenter)
            elif it["kind"] == "talking":
                talking_clip(ins[0], ins[1], out)
            elif it["kind"] == "voice_convert":
                shutil.copyfile(ins[0], out)
            files.append(str(out.relative_to(root)))
        self.rt.jobs.complete(job.id, "fake-worker", {"provider": "fake", "files": files, "gpu_seconds": 1.0,
                                                      "usd": 0.0})
        return job.id


# ---- runtime + driver ----------------------------------------------------------------------

def make_brief(name: str = "Test Guest", **fields) -> Brief:
    return Brief(guest_name=BriefField(value=name, source="user"),
                 **{k: BriefField(value=v, source="user") for k, v in fields.items()})


SCRIPT_LINES = [("l1", "cold_open", "anchor", "A3", "What if one idea could light up a whole country?"),
                ("l2", "intro", "anchor", "A3", "Welcome to The Encounter. Tonight, a very special guest."),
                ("l3", "slice_1", "guest", "A2", "I started with a single lamp and a stubborn question."),
                ("l4", "outro", "anchor", "A3", "Thank you for watching. See you next time.")]


def script_answer(task) -> dict:
    return {"format": "classic_interview", "duration_min": 3,
            "lines": [{"id": i, "segment": seg, "speaker": sp, "text": tx, "camera": cam, "est_seconds": 2.0,
                       "fact_ids": ["f1"] if sp == "guest" else [], "factual": sp == "guest"}
                      for i, seg, sp, cam, tx in SCRIPT_LINES],
            "variety": {"cold_open_type": "question", "slice_structure": f"one slice {task.episode_id}",
                        "music": "sitar", "broll_style": "none"}}


def shot_plan_answer(root: Path):
    def fn(task) -> dict:
        t = json.loads((root / task.input["timings_path"]).read_text())["lines"]
        script = {ln["id"]: ln for ln in json.loads((root / task.input["script_path"]).read_text())["lines"]}
        shots = []
        for i, ln in enumerate(t):
            start = 0.0 if i == 0 else shots[-1]["end"]
            end = round(t[i + 1]["start"], 2) if i + 1 < len(t) else round(ln["end"] + 0.3, 2)
            shots.append({"id": f"sh{i + 1}", "start": start, "end": end, "type": "talking",
                          "angle": script[ln["line_id"]]["camera"], "speaker": ln["speaker"],
                          "line_id": ln["line_id"], "source_frame": f"frames/sh{i + 1}.png", "audio_in": start,
                          "duration": round(end - start, 2), "transition": "cut"})
        return {"shots": shots}
    return fn


@pytest.fixture
def world(tmp_path):
    """A tmp project root ready for a real-mode episode with fakes."""
    made = []

    def _make(*, plates: bool = True, env: dict | None = None, gpu_fail: tuple[str, ...] = (), jobs: bool = True,
              **options):
        root = tmp_path
        copy_anchor_refs(root)
        if plates:
            install_plates(root)
        fake = FakeEleven(tmp_path)
        opts = {"stage_mode": "real", "env": dict(ENV if env is None else env), "segmenter": ellipse_segmenter,
                "mouth_open": corner_mouth, **options}
        rt = GraphRuntime("encounter", db_path=root / "enc.db", root=root, decisions_path=root / "DECISIONS.md",
                          options=opts)
        if jobs:
            rt.jobs = JobQueue(rt.conn)
        ledger = CostLedger(rt.log, cap_usd=float(opts["env"].get("SPEND_CAP_USD_PER_DAY") or 3))
        rt.options["ledger"] = ledger
        rt.options["eleven"] = fake.client(ledger)
        made.append(rt)
        return rt, fake, FakeGpu(rt, fail_kinds=gpu_fail)
    yield _make
    for rt in made:
        rt.close()


class Driver(Simulator):
    """Simulator plus GPU waits and per-task uploads, for real-mode runs with fakes."""

    def __init__(self, rt: GraphRuntime, gpu: FakeGpu, *, photos: list[Path] | None = None, **kw):
        answers = {"script": script_answer, "shot_plan": shot_plan_answer(rt.root)}
        answers.update(kw.pop("answers", {}))
        super().__init__(rt, answers=answers, **kw)
        self.gpu, self.photos = gpu, photos or []

    def step(self, episode_id: str) -> bool:
        st = self.rt.status(episode_id)
        p = st["interrupt"]
        if p and p.get("waiting_on") == "gpu":
            self.handled.append(p)
            self.gpu.run_pending()
            self.rt.resume(episode_id, {"job_id": p["job_id"]})
            return True
        if p and p.get("manual_task_id"):
            mt = self.rt.manual.get(p["manual_task_id"])
            if mt.status == "uploaded":
                self.handled.append(p)
                self.rt.manual.approve(mt.id)
                self.rt.resume(episode_id, {"manual_task_id": mt.id})
                return True
            if "Photos of" in mt.title and self.photos:
                self.handled.append(p)
                self.rt.upload_manual(mt.id, self.photos)
                return True
        return super().step(episode_id)


def accept_all(g):
    if g.quick_accept_allowed:
        return GatePick(quick_accept=True), None
    return GatePick(option_id=g.options[0].option_id), GateDecide(final=g.options[0].option_id)
