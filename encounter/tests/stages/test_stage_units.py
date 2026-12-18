"""Unit tests for the real stage helpers (no graph): intake defaults, faces, composite fallback,
GPU job folders, wardrobe, voices helpers, ElevenLabs Voice Design, shorts planning, QA."""

from __future__ import annotations

import json

import cv2
import httpx
import numpy as np
import pytest

from gpu_jobs.lib import manifest as GM
from navura_core.contract import Brief, BriefField
from navura_core.cost_ledger import CostLedger
from navura_core.db import connect
from navura_core.elevenlabs_client import ElevenLabsError
from navura_core.events import EventLog
from navura_core.gpu_bridge import load_job
from navura_core.media.audio import sine_wav
from verticals.encounter import schemas as s
from verticals.encounter.stages import faces as F
from verticals.encounter.stages import frames as FR
from verticals.encounter.stages import gpu
from verticals.encounter.stages import intake
from verticals.encounter.stages import package as PK
from verticals.encounter.stages import qa as QA
from verticals.encounter.stages import voices as V
from verticals.encounter.stages import wardrobe as W
from verticals.encounter.stages.common import write_json

from .conftest import (FakeEleven, anchor_plate, corner_mouth, ellipse_segmenter, empty_plate, face_crop,
                       install_plates, talking_clip)


# ---- intake (C8) ----------------------------------------------------------------------------

def test_intake_fills_only_empty_auto_fields():
    b = Brief(guest_name=BriefField(value="Homi Bhabha", source="user"),
              tone=BriefField(value="playful", source="user"),
              must_avoid=BriefField(value=[], source="user"))
    filled, names = intake.fill_defaults(b)
    assert filled.tone.value == "playful" and filled.tone.source == "user"  # never changed
    assert filled.must_avoid.source == "user" and "must_avoid" not in names  # explicit empty kept
    assert filled.platforms.source == "auto" and filled.platforms.value and "platforms" in names
    assert filled.platforms.note
    assert filled.thumbnail_text.value == "HOMI BHABHA" and filled.thumbnail_text.source == "auto"
    assert filled.duration_min.value == 10


def test_intake_validation():
    bad = Brief(guest_name=BriefField(value=" ", source="user"), duration_min=BriefField(value=7, source="user"),
                guest_type=BriefField(value="alien", source="user"), cta_link=BriefField(value="ftp://x", source="user"))
    errs = intake.validate(bad)
    assert len(errs) == 4
    assert intake.validate(Brief(guest_name=BriefField(value="A", source="user"))) == []


# ---- faces (two crops of w09, read only) -------------------------------------------------

def test_same_person_two_crops_of_w09():
    a, b = face_crop(0), face_crop(1)
    refs = F.encode_refs([cv2.cvtColor(a, cv2.COLOR_BGR2RGB)])
    assert len(refs) == 1
    d, nfaces = F.best_distance(F.load_rgb(cv2.cvtColor(b, cv2.COLOR_BGR2RGB)), refs)
    assert nfaces == 1 and d < F.SAME_PERSON


def test_no_face_in_an_empty_plate():
    refs = F.encode_refs([cv2.cvtColor(face_crop(0), cv2.COLOR_BGR2RGB)])
    d, nfaces = F.best_distance(F.load_rgb(empty_plate()), refs)
    assert nfaces == 0 and d == 1.0
    res = F.check_identity([empty_plate()], {"anchor": refs}, ["anchor"])
    assert not res.passed and res.distances["anchor"] == 1.0


def test_identity_needs_reference_faces():
    res = F.check_identity([cv2.cvtColor(face_crop(0), cv2.COLOR_BGR2RGB)], {"guest": []}, ["guest"])
    assert not res.passed and "no reference faces" in res.note


def test_mouth_open_dlib_is_a_ratio():
    v = F.mouth_open_dlib(cv2.cvtColor(face_crop(0), cv2.COLOR_BGR2RGB))
    assert 0.0 <= v <= 1.0
    assert F.mouth_open_dlib(empty_plate()) == 0.0


def test_mediapipe_used_only_when_its_model_exists(tmp_path):
    assert F.mediapipe_model_path({}, tmp_path) is None
    assert F.default_mouth_open({}, tmp_path) is F.mouth_open_dlib


# ---- frames: §22 fallback composite ---------------------------------------------------------

def test_composite_local_puts_the_guest_in_the_chair(tmp_path):
    plate, guest = tmp_path / "A2.png", tmp_path / "g.png"
    cv2.imwrite(str(plate), empty_plate())
    cv2.imwrite(str(guest), face_crop(0))
    out = FR.composite_local(plate, guest, tmp_path / "out.png", "A2_guest_medium", ellipse_segmenter)
    img = cv2.imread(str(out))
    assert img.shape == empty_plate().shape
    refs = F.encode_refs([guest])
    d, n = F.best_distance(F.load_rgb(out), refs)
    assert n == 1 and d < F.SAME_PERSON
    # outside the chair box the plate is untouched (room geometry locked, C2)
    assert np.array_equal(img[:, :100], empty_plate()[:, :100])


def test_composite_local_refuses_an_empty_cutout(tmp_path):
    plate, guest = tmp_path / "A2.png", tmp_path / "g.png"
    cv2.imwrite(str(plate), empty_plate())
    cv2.imwrite(str(guest), face_crop(0))
    with pytest.raises(ValueError, match="no person"):
        FR.composite_local(plate, guest, tmp_path / "o.png", "A2_guest_medium", lambda rgb: np.zeros(rgb.shape[:2]))


def test_plate_for_angles():
    def shot(angle, **kw):
        return s.Shot(id="x", start=0, end=2, duration=2, type=kw.pop("type", "talking"), angle=angle,
                      speaker="anchor", line_id="l1", source_frame="frames/x.png", **kw)
    have = {p: p for p in W.REQUIRED_PLATES + ("A2_guest_close", "A3_anchor_medium", "A3_anchor_to_camera")}
    assert FR.plate_for(shot("A3"), "intro", have) == "A3_anchor_to_camera"  # intro/outro look into camera
    assert FR.plate_for(shot("A3"), "slice_1", have) == "A3_anchor_medium"
    assert FR.plate_for(shot("A2"), "slice_1", have) == "A2_guest_medium"
    assert FR.plate_for(shot("A6", type="insert"), None, have) == "A1_wide"  # optional insert plate missing
    # only the required plates (owner skipped the close angles): fall back to the wide / guest medium
    minimal = {p: p for p in W.REQUIRED_PLATES}
    assert FR.plate_for(shot("A3"), "intro", minimal) == "A1_wide"
    assert FR.plate_for(shot("A3"), "slice_1", minimal) == "A1_wide"
    assert FR.plate_for(shot("A4"), "slice_1", minimal) == "A2_guest_medium"
    assert FR.plate_for(shot("A5"), "slice_1", minimal) == "A1_wide"
    hinted = s.Shot(id="y", start=0, end=2, duration=2, type="talking", angle="A2", speaker="guest", line_id="l1",
                    source_frame="A2_guest_close.png")
    assert FR.plate_for(hinted, None, have) == "A2_guest_close"


# ---- GPU job folder (§10) ----------------------------------------------------------------

def test_build_job_writes_a_valid_manifest(tmp_path):
    f = tmp_path / "frame.png"
    cv2.imwrite(str(f), anchor_plate())
    w = sine_wav(tmp_path / "l1.wav", 0.5)
    rel = gpu.build_job(tmp_path, "20261212-x", "20261212-x-talking-r0", [
        gpu.Item("sh1", "talking", [f, w], "sh1.mp4", "1080p", 42)])
    folder = tmp_path / rel
    job = GM.load(folder / "job.json")  # what the pod's runner reads
    assert job.items[0].inputs == ["in/sh1__frame.png", "in/sh1__l1.wav"] and job.items[0].resolution == "1080p"
    assert all((folder / p).exists() for p in job.items[0].inputs)
    bj = load_job(folder)  # what the bridge reads (GpuItem has no params)
    assert bj.items[0].shot_id == "sh1" and bj.episode_id == "20261212-x"
    assert "gpu_jobs.talking_shot.run" in (folder / "run_job.py").read_text()
    with pytest.raises(GM.ManifestError):
        gpu.build_job(tmp_path, "e", "bad", [gpu.Item("a", "talking", [f], "o.mp4", "1080p"),
                                             gpu.Item("b", "talking", [f], "o.mp4", "1080p")])


def test_estimate_grows_with_video_seconds():
    it = [gpu.Item("a", "talking", [], "a.mp4")]
    assert 0 < gpu.estimate_usd(it, 5) < gpu.estimate_usd(it, 60)


# ---- wardrobe ------------------------------------------------------------------------------

def test_wardrobe_pick_by_episode_content(tmp_path):
    assert W.pick(tmp_path, "a freedom movement leader of the independence era")[0][0] == "maroon_saree"
    assert W.pick(tmp_path, "a tech startup founder")[0][0] == "grey_blazer"
    assert W.pick(tmp_path, "someone")[0][0] == W.DEFAULT_OUTFIT  # tie -> the first plate set


def test_approved_plates_need_matching_hashes(tmp_path):
    assert W.missing_plates(tmp_path, "grey_blazer") == list(W.REQUIRED_PLATES)
    install_plates(tmp_path)
    assert W.missing_plates(tmp_path, "grey_blazer") == []
    p = tmp_path / "library/wardrobe/grey_blazer/angles/A1_wide.png"
    cv2.imwrite(str(p), empty_plate())  # swapped after approval -> not approved any more
    assert W.missing_plates(tmp_path, "grey_blazer") == ["A1_wide"]


def test_new_outfit_folder_joins_the_library(tmp_path):
    write_json(tmp_path / "library/wardrobe/khadi_saree/outfit.json", {"name": "khadi saree", "tags": ["khadi"]})
    assert "khadi_saree" in W.outfits(tmp_path)
    assert W.pick(tmp_path, "a khadi weaver")[0][0] == "khadi_saree"


# ---- voices helpers + ElevenLabs Voice Design ------------------------------------------------

def test_preview_choice_and_design_text():
    assert V.preview_choice("please use preview B, warmer") == "B"
    assert V.preview_choice(None) == "A"
    sc = s.Script.model_validate({"lines": [{"id": "l1", "segment": "intro", "speaker": "guest", "text": "Hi.",
                                             "camera": "A2", "est_seconds": 1}],
                                  "variety": {"cold_open_type": "q", "slice_structure": "x", "music": "m",
                                              "broll_style": "b"}})
    t = V.design_text(sc)
    assert 100 <= len(t) <= 1000


def test_voice_design_logs_cost_and_saves(tmp_path):
    log = EventLog(connect(tmp_path / "e.db"))
    fake = FakeEleven(tmp_path)
    c = fake.client(CostLedger(log, cap_usd=3))
    prev = c.design_voice("A calm older man", "x" * 150, episode_id="20261212-x")
    assert [p["generated_voice_id"] for p in prev] == ["gen-a", "gen-b", "gen-c"]
    assert c.save_designed_voice("g", "A calm older man", "gen-b") == "guest-gen-b"
    ev = log.list(type="cost.voice")
    assert len(ev) == 1 and ev[0].payload["units"] == 150 and "test-key" not in ev[0].model_dump_json()
    with pytest.raises(ElevenLabsError):
        c.design_voice("d", "too short")


def test_eleven_errors_do_not_leak_the_key(tmp_path):
    def h(req):
        return httpx.Response(401, json={"detail": {"message": "bad key test-key"}})
    from navura_core.elevenlabs_client import ElevenLabsClient
    c = ElevenLabsClient("test-key", transport=httpx.MockTransport(h), sleep=lambda s: None)
    with pytest.raises(ElevenLabsError) as e:
        c.credits_left()
    assert "test-key" not in str(e.value)


# ---- package -------------------------------------------------------------------------------

def _script(*segs):
    return s.Script.model_validate({"lines": [{"id": f"l{i}", "segment": sg, "speaker": "anchor", "text": "t",
                                               "camera": "A3", "est_seconds": 5} for i, sg in enumerate(segs)],
                                    "variety": {"cold_open_type": "q", "slice_structure": "x", "music": "m",
                                                "broll_style": "b"}})


def test_plan_shorts_prefers_slices_and_caps_at_60s():
    script = _script("cold_open", "slice_1", "slice_1", "slice_2")
    shots = [s.Shot(id=f"sh{i}", start=i * 40.0, end=i * 40.0 + 9.5, duration=9.5, type="talking", angle="A3",
                    speaker="anchor", line_id=f"l{i}", source_frame="f.png", clip=f"c{i}.mp4") for i in range(4)]
    plans = PK.plan_shorts(shots, script, 2)
    assert [p["segment"] for p in plans] == ["slice_1", "slice_2"]
    assert plans[0]["shots"] == ["sh1", "sh2"] and plans[0]["seconds"] <= PK.MAX_SHORT_S


def test_post_copy_markdown_has_sources_and_checklist():
    pc = s.PostCopy(titles=["a", "b", "c"], description="d", hashtags=["x"], sources=["https://e.org"],
                    shorts=[s.ShortCopy(short_id="short_1", title="t")])
    md = PK.render_copy(pc, [{"id": "short_1", "path": "episodes/x/out/shorts/short_1.mp4"}])
    assert "https://e.org" in md and "#x" in md and "short_1.mp4" in md
    assert all(c in md for c in PK.CHECKLIST)


# ---- QA identity + lip-sync on a generated clip ---------------------------------------------

def test_qa_checks_a_talking_clip(tmp_path):
    frame = tmp_path / "f.png"
    cv2.imwrite(str(frame), anchor_plate())
    clip = talking_clip(frame, sine_wav(tmp_path / "a.wav", 1.6), tmp_path / "c.mp4")
    refs = {"anchor": F.encode_refs([frame])}
    ok = QA.identity_check(clip, refs, ["anchor"])
    assert ok.passed and ok.value["anchor"] < F.SAME_PERSON
    blank = tmp_path / "b.png"
    cv2.imwrite(str(blank), empty_plate())
    bad = QA.identity_check(talking_clip(blank, tmp_path / "a.wav", tmp_path / "b.mp4"), refs, ["anchor"])
    assert not bad.passed
    from navura_core.media import qa as mqa
    assert mqa.check_lipsync(clip, mouth_open=corner_mouth).passed


def test_expected_people_by_angle():
    sh = s.Shot(id="a", start=0, end=2, duration=2, type="talking", angle="A1", speaker="guest", line_id="l",
                source_frame="f")
    assert QA.expected_people(sh, True) == ["anchor", "guest"]
    assert QA.expected_people(sh, False) == ["anchor"]  # object/topic guest: persona, no identity check
    ins = s.Shot(id="b", start=0, end=2, duration=2, type="insert", angle="A6", source_frame="f")
    assert QA.expected_people(ins, True) == []


def test_timings_schema():
    t = s.Timings(lines=[{"line_id": "l1", "speaker": "anchor", "start": 0.5, "end": 1.7}], total=1.7)
    assert json.loads(t.model_dump_json())["total"] == 1.7


def test_speaker_visible_fails_voice_over_empty_angle():
    from verticals.encounter.stages.qa import speaker_visible
    kw = dict(start=0, end=2, duration=2, type="talking", line_id="l1", source_frame="f.png")
    assert speaker_visible(s.Shot(id="a", angle="A2", speaker="guest", **kw)).passed
    assert speaker_visible(s.Shot(id="b", angle="A1", speaker="anchor", **kw)).passed
    bad = speaker_visible(s.Shot(id="c", angle="A3", speaker="guest", **kw))
    assert not bad.passed and "guest speaks" in bad.note
