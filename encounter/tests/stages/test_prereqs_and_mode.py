"""Real mode never falls back to stub output: a missing prerequisite stops the stage with an
owner-facing error event or a Manual task. Plus the stub/real mode switch itself."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import pytest

from navura_core.contract import GateDecide, GatePick
from verticals.encounter.stages import mode as M
from verticals.encounter.stages import wardrobe as W
from verticals.encounter.stages.mode import StagePrereqMissing

from .conftest import ENV, Driver, anchor_plate, empty_plate, guest_photos, make_brief

EID = "20261212-test-guest"


def _failed(rt, stage):
    return [e for e in rt.log.list(episode_id=EID, type="stage.failed") if e.stage == stage]


def _blocked(rt, stage):
    return [e for e in rt.log.list(episode_id=EID, type="stage.progress")
            if e.stage == stage and e.status == "error" and "owner_action" in e.payload]


def test_missing_nithya_voice_id_stops_voices(world, tmp_path):
    env = {k: v for k, v in ENV.items() if k != "NITHYA_VOICE_ID"}
    rt, eleven, gpu = world(env=env)
    rt.create_episode(EID, make_brief())
    with pytest.raises(StagePrereqMissing, match="NITHYA_VOICE_ID"):
        Driver(rt, gpu, photos=guest_photos(tmp_path)).drive(EID)
    assert _failed(rt, "voices") and "M5" in _blocked(rt, "voices")[0].payload["owner_action"]
    ed = rt.root / "episodes" / EID
    assert not (ed / "audio/timings.json").exists() and not (ed / "guest/voice/voice.json").exists()
    assert eleven.tts_calls() == 0 and not rt.log.list(episode_id=EID, type="cost.voice")


def test_spend_cap_stops_voices_before_buying(world, tmp_path):
    rt, eleven, gpu = world(env={**ENV, "SPEND_CAP_USD_PER_DAY": "0"})
    rt.create_episode(EID, make_brief())
    with pytest.raises(StagePrereqMissing, match="spend cap"):
        Driver(rt, gpu, photos=guest_photos(tmp_path)).drive(EID)
    assert eleven.tts_calls() == 0


def test_no_runpod_key_stops_frames(world, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))  # no ~/.kaggle/kaggle.json either
    env = {k: v for k, v in ENV.items() if k != "RUNPOD_API_KEY"}
    rt, eleven, gpu = world(env=env)
    rt.create_episode(EID, make_brief())
    with pytest.raises(StagePrereqMissing, match="GPU provider"):
        Driver(rt, gpu, photos=guest_photos(tmp_path)).drive(EID)
    assert _failed(rt, "frames")
    assert not (rt.root / "episodes" / EID / "frames/manifest.json").exists()
    assert not rt.jobs.list(pool="gpu")


def test_no_scheduler_stops_gpu_stage(world, tmp_path):
    rt, eleven, gpu = world(jobs=False)
    rt.create_episode(EID, make_brief())
    with pytest.raises(StagePrereqMissing, match="scheduler"):
        Driver(rt, gpu, photos=guest_photos(tmp_path)).drive(EID)


def test_outfit_without_plates_asks_the_owner(world, tmp_path):
    rt, eleven, gpu = world(plates=False)
    rt.create_episode(EID, make_brief())
    drv = Driver(rt, gpu, photos=guest_photos(tmp_path))
    st = drv.drive(EID, until=lambda s: s["waiting_on"] == "owner" and s["interrupt"].get("manual_task_id")
                   and rt.manual.get(s["interrupt"]["manual_task_id"]).stage == "studio_adapter")
    # one card per required plate, all open at once, global plate keys (owner rule 2026-12-13)
    cards = [t for t in rt.manual.list() if t.stage == "studio_adapter"]
    assert sorted(t.slot for t in cards) == sorted(W.REQUIRED_PLATES)
    name = W.CATALOGUE[W.DEFAULT_OUTFIT].name
    for t in cards:
        assert t.kind == "nano_banana" and name in t.title and t.slot in t.prompt
        assert t.reference_paths[0] == "assets/locked/studio/plate_master.png"
    assert not (rt.root / "episodes" / EID / "continuity.json").exists()
    # the owner uploads 2 versions per card with Gemini's own file names; no Done needed
    up = tmp_path / "plates"
    up.mkdir()
    for t in sorted(cards, key=lambda t: t.slot):
        files = []
        for v in (1, 2):
            img = empty_plate() if t.slot.startswith("A2") else anchor_plate()
            if v == 2:
                img = cv2.resize(img, (img.shape[1] // 2, img.shape[0] // 2))  # smaller version loses
            f = up / f"Gemini_Generated_Image_{t.slot}_{v}.png"
            cv2.imwrite(str(f), img)
            files.append(f)
        rt.upload_manual(t.id, files)
        got = rt.manual.get(t.id)
        assert got.picked_by == "system" and got.picked.endswith(f"Gemini_Generated_Image_{t.slot}_1.png")
        assert set(got.checks) == set(got.uploads)
    drv.drive(EID, until=lambda s: rt.status(EID)["stage"] not in ("studio_adapter",) or s["waiting_on"] == "owner"
              and s["interrupt"].get("gate_id"))
    approved = json.loads((rt.root / "library/wardrobe" / W.DEFAULT_OUTFIT / "angles/approved.json").read_text())
    assert approved["approved"] and set(approved["plates"]) == set(W.REQUIRED_PLATES)
    assert W.missing_plates(rt.root, W.DEFAULT_OUTFIT) == []
    # the owner overrules one pick on the card: the library plate follows
    t = next(t for t in cards if t.slot == "A1_wide")
    t = rt.manual.get(t.id)
    other = next(u for u in t.uploads if u != t.picked)
    rt.manual.pick(t.id, other)
    approved = json.loads((rt.root / "library/wardrobe" / W.DEFAULT_OUTFIT / "angles/approved.json").read_text())
    assert approved["picked_by"]["A1_wide"].startswith("owner")
    assert W.missing_plates(rt.root, W.DEFAULT_OUTFIT) == []
    assert json.loads((rt.root / "episodes" / EID / "studio.json").read_text())["outfit"] == W.DEFAULT_OUTFIT


def test_gpu_composite_failure_uses_the_rembg_fallback(world, tmp_path):
    rt, eleven, gpu = world(gpu_fail=("composite",))
    rt.create_episode(EID, make_brief())
    Driver(rt, gpu, photos=guest_photos(tmp_path)).drive(EID, until=lambda s: s["stage"] == "frames")
    man = json.loads((rt.root / "episodes" / EID / "frames/manifest.json").read_text())["frames"]
    assert man["A2_guest_medium"]["method"] == "rembg_fallback"
    assert man["A2_guest_medium"]["face_ok"] is True
    warns = [e for e in rt.log.list(episode_id=EID, type="stage.progress") if e.stage == "frames" and e.status == "warn"]
    assert any("rembg" in e.summary for e in warns)


def test_g6_redo_note_switches_the_outfit(world, tmp_path):
    rt, eleven, gpu = world()

    def owner(g):
        if g.gate_id == "g6_mood_props_outfit" and g.attempt == 1:
            return GatePick(option_id="A"), GateDecide(final="redo", note="outfit maroon_saree")
        return GatePick(option_id=g.options[0].option_id), None

    rt.create_episode(EID, make_brief())
    drv = Driver(rt, gpu, photos=guest_photos(tmp_path), owner=owner)
    st = drv.drive(EID, until=lambda s: s["interrupt"] and s["interrupt"].get("manual_task_id")
                   and rt.manual.get(s["interrupt"]["manual_task_id"]).stage == "studio_adapter")
    mt = rt.manual.get(st["interrupt"]["manual_task_id"])
    assert "maroon saree" in mt.title  # that outfit has no plates yet -> the owner is asked


# ---- the mode switch ---------------------------------------------------------------------

class _RT:
    def __init__(self, root: Path, options=None):
        from navura_core.db import connect
        from navura_core.events import EventLog
        self.root, self.options = root, options or {}
        self.log = EventLog(connect(root / "m.db"))


def test_mode_under_pytest_is_stub_and_not_pinned(tmp_path):
    rt = _RT(tmp_path)
    info = M.resolve(rt, EID, {"ENC_STAGE_MODE": "real", **ENV})
    assert info.mode == "stub" and not (tmp_path / "episodes" / EID / M.MODE_FILE).exists()


def test_mode_options_win(tmp_path):
    assert M.resolve(_RT(tmp_path, {"stage_mode": "real"}), EID, {}).mode == "real"


def test_mode_auto_pins_stub_when_keys_are_missing(tmp_path, monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    rt = _RT(tmp_path)
    info = M.resolve(rt, EID, {"ELEVENLABS_API_KEY": "sk-secret-123"})
    assert info.mode == "stub" and "NITHYA_VOICE_ID" in info.missing
    pinned = json.loads((tmp_path / "episodes" / EID / M.MODE_FILE).read_text())
    assert pinned["mode"] == "stub"
    ev = rt.log.list(episode_id=EID)[0]
    assert ev.status == "warn" and "STUB" in ev.summary and "sk-secret-123" not in ev.model_dump_json()
    # pinned: adding the keys later does not flip this episode half way
    assert M.resolve(rt, EID, ENV).mode == "stub"


def test_mode_auto_real_with_keys_and_explicit_env(tmp_path, monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    assert M.resolve(_RT(tmp_path), EID, ENV).mode == "real"
    assert M.resolve(_RT(tmp_path), "20261212-other", {"ENC_STAGE_MODE": "real"}).mode == "real"
    assert M.resolve(_RT(tmp_path), "20261212-third", {**ENV, "ENC_STAGE_MODE": "stub"}).mode == "stub"


def test_qa_failure_regenerates_only_that_shot_with_a_new_seed(world, tmp_path):
    from .conftest import FakeGpu, talking_clip

    blank = tmp_path / "blank.png"
    cv2.imwrite(str(blank), empty_plate())

    class FaceLossOnce(FakeGpu):
        broke = False

        def run_pending(self):
            jid = super().run_pending()
            job = self.rt.jobs.get(jid)
            man = json.loads((self.rt.root / job.payload["folder"] / "job.json").read_text())
            if not self.broke and any(i["kind"] == "talking" for i in man["items"]):
                self.broke = True  # the pod returned sh3 with the face lost
                out = self.rt.root / job.payload["dest"] / "sh3.mp4"
                wav = self.rt.root / job.payload["folder"] / next(i for i in man["items"] if i["shot_id"] == "sh3")["inputs"][1]
                talking_clip(blank, wav, out)
            return jid

    rt, eleven, _ = world()
    gpu = FaceLossOnce(rt)
    rt.create_episode(EID, make_brief())
    Driver(rt, gpu, photos=guest_photos(tmp_path)).drive(EID, until=lambda s: s["stage"] == "review_shots")
    fails = rt.log.list(episode_id=EID, type="qa.failed")
    assert [e.payload["shot_id"] for e in fails] == ["sh3"] and "face_similarity" in fails[0].payload["failed"]
    talking = [json.loads((rt.root / j.payload["folder"] / "job.json").read_text()) for j in gpu.jobs
               if "talking" in j.payload["folder"]]
    assert len(talking) == 2 and [i["shot_id"] for i in talking[1]["items"]] == ["sh3"]
    seed = {i["shot_id"]: i["seed"] for i in talking[0]["items"]}["sh3"]
    assert talking[1]["items"][0]["seed"] != seed
    shots = json.loads((rt.root / "episodes" / EID / "shots.json").read_text())["shots"]
    assert {sh["status"] for sh in shots} == {"qa_pass"}


def test_driver_waits_for_done_when_a_stage_needs_approval(world, tmp_path):
    from web.api.graph_services import GraphDriver

    rt, _, gpu = world(plates=False)
    drv = GraphDriver(rt, None, rt.jobs)
    mt, _ = rt.manual.request(title="plates", prompt="p", episode_id=EID, stage="studio_adapter", key="k1")
    p = {"waiting_on": "owner", "manual_task_id": mt.id, "need": "approved"}
    f = tmp_path / "A1_wide.png"
    cv2.imwrite(str(f), anchor_plate())
    rt.manual.upload(mt.id, [f])
    assert drv.ready(EID, p) is None  # uploaded is not enough
    assert drv.ready(EID, {k: v for k, v in p.items() if k != "need"}) == {"manual_task_id": mt.id}
    rt.manual.approve(mt.id)
    assert drv.ready(EID, p) == {"manual_task_id": mt.id}
