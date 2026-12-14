"""A whole episode in REAL mode with fakes: every deterministic stage runs its real body, the GPU
work goes through the scheduler's job queue, ElevenLabs is a MockTransport, nothing is spent."""

from __future__ import annotations

import json
from pathlib import Path

from navura_core.media import ff

from .conftest import Driver, guest_photos, make_brief

EID = "20261212-test-guest"


def test_real_episode_end_to_end(world, tmp_path):
    rt, eleven, gpu = world()
    rt.create_episode(EID, make_brief("Test Guest", duration_min=3, num_shorts=2))
    drv = Driver(rt, gpu, photos=guest_photos(tmp_path))
    st = drv.drive(EID, max_steps=400)
    assert st["done"], st
    ed = rt.root / "episodes" / EID

    # intake: defaults tagged auto, user fields untouched (C8)
    brief = json.loads((ed / "brief.json").read_text())
    assert brief["duration_min"] == {"value": 3, "source": "user", "note": ""}
    assert brief["platforms"]["source"] == "auto" and brief["platforms"]["value"]
    # guest look: scored reference set from the owner's uploads (Manual task), same face
    man = json.loads((ed / "guest/reference_set/manifest.json").read_text())
    assert man["stub"] is False and man["usable"] == 3 and man["picks"]["front"]
    assert all(c["distance"] < 0.6 for c in man["candidates"])
    # voices: per-line audio, dialogue, timings; paid calls logged
    voice = json.loads((ed / "guest/voice/voice.json").read_text())
    assert voice["anchor_voice_id"] == "nithya-test" and voice["guest_voice_id"] == "guest-gen-a"
    timings = json.loads((ed / "audio/timings.json").read_text())
    assert [t["line_id"] for t in timings["lines"]] == ["l1", "l2", "l3", "l4"]
    assert (ed / "audio/dialogue.wav").exists()
    assert eleven.tts_calls() == 4
    costs = rt.log.list(episode_id=EID, type="cost.voice")
    assert len(costs) == 5  # 4 lines + 1 Voice Design preview batch
    # studio: outfit from the library with approved plates; continuity bible
    studio = json.loads((ed / "studio.json").read_text())
    assert studio["outfit"] == "grey_blazer" and studio["stub"] is False
    assert json.loads((ed / "continuity.json").read_text())["outfit"] == "grey blazer"
    # frames: guest composite came from the GPU job; anchor frames are the plates
    frames = json.loads((ed / "frames/manifest.json").read_text())["frames"]
    assert frames["A2_guest_medium"]["method"] == "gpu_composite"
    assert frames["A2_guest_medium"]["face_ok"] is True
    assert frames["A3_anchor_medium"]["method"] == "plate"
    # shot_gen + qa: clips at 1080p / 25 fps, every shot passed (identity, lip-sync, duration, ...)
    shots = json.loads((ed / "shots.json").read_text())["shots"]
    assert {s["status"] for s in shots} == {"qa_pass"}
    mi = ff.info(ed / "clips/sh1.mp4")
    assert mi.height == 1080 and abs(mi.fps - 25) < 0.01
    rep = json.loads((ed / "qa/sh3.json").read_text())
    names = {c["name"]: c for c in rep["checks"]}
    assert names["face_similarity"]["passed"] and names["lipsync"]["passed"]
    assert (ed / "clips/proxy/sh1_540p.mp4").exists()
    # GPU work went through the scheduler queue: composite + talking batches
    kinds = [j.kind for j in rt.jobs.list(pool="gpu")]
    assert kinds == ["gpu_batch", "gpu_batch"]
    # assemble: master at -14 LUFS + G9 proxy
    rc = json.loads((ed / "out/rough_cut.json").read_text())
    assert abs(rc["loudness"]["lufs"] - (-14.0)) <= 1.0 and rc["stub"] is False
    assert (ed / "out/episode_16x9.mp4").exists() and (ed / "out/proxy/episode_540p.mp4").exists()
    # package: 9:16 shorts, thumbnails, post copy from the Claude task
    pkg = json.loads((ed / "out/package.json").read_text())
    assert len(pkg["shorts"]) == 2 and len(pkg["thumbs"]) >= 2
    si = ff.info(rt.root / pkg["shorts"][0]["path"])
    assert (si.width, si.height) == (1080, 1920)
    assert "Platform checklist" in (ed / "out/post_copy.md").read_text()
    # gates show the real artifacts each stage produced
    for gate, needle in [("g4_guest_image", "guest/reference_set"), ("g5_guest_voice", "audio/dialogue.wav"),
                         ("g6_mood_props_outfit", "studio.json"), ("g8_shot_picks", "qa/report.json"),
                         ("g9_rough_cut", "out/proxy/episode_540p.mp4"), ("g10_shorts_thumbs", "out/shorts/")]:
        opts = json.loads((ed / f"gates/{gate}.options.json").read_text())
        paths = [p for o in opts for p in o["artifact_paths"]]
        assert any(needle in p for p in paths), (gate, paths)
        assert all((rt.root / p).exists() for p in paths)
    # no stub artifacts anywhere in a real episode
    for f in ("guest/reference_set/manifest.json", "studio.json", "frames/manifest.json", "out/rough_cut.json",
              "out/package.json"):
        assert json.loads((ed / f).read_text()).get("stub") is False, f
    rel = json.loads((ed / "release.json").read_text())
    assert rel["manual"] is True and rel["checklist"]["labels"] is None  # no ticked boxes nobody checked
    assert not rt.log.list(episode_id=EID, type="stage.failed")


def test_living_guest_needs_approval_email(world, tmp_path):
    """Owner rule 2026-12-15: a living guest stops at resolve_guest until the approval email passes."""
    from datetime import datetime, timezone
    from email.message import EmailMessage
    from email.utils import format_datetime

    def mail(name: str, body: str) -> Path:
        m = EmailMessage()
        m["Authentication-Results"] = "mx.google.com; dkim=pass header.i=@testguest.org"
        m["From"], m["Subject"] = "Test Guest <me@testguest.org>", "The Encounter"
        m["Date"] = format_datetime(datetime.now(timezone.utc))
        m.set_content(body)
        p = tmp_path / name
        p.write_bytes(bytes(m))
        return p

    rt, _, gpu = world()
    eid = "20261215-living-guest"
    rt.create_episode(eid, make_brief("Test Guest", duration_min=3, num_shorts=2))
    drv = Driver(rt, gpu, answers={"guest_status": lambda t: {"living": True, "born": "1975"}})
    consent = lambda st: (st["interrupt"] or {}).get("manual_task_id") and \
        rt.manual.get(st["interrupt"]["manual_task_id"]).kind == "consent"
    st = drv.drive(eid, until=consent)
    tid = st["interrupt"]["manual_task_id"]
    assert rt.status(eid)["stage"] in ("intake", "resolve_guest")
    # a screenshot is refused; the card says why and asks again; nothing moves on
    shot = tmp_path / "shot.png"
    shot.write_bytes(b"\x89PNG")
    rt.upload_manual(tid, [shot])
    mt = rt.manual.get(tid)
    assert mt.status == "requested" and mt.consent.status == "rejected" and "not an .eml" in mt.consent.reasons[0]
    blocked = [e for e in rt.log.list(episode_id=eid, type="stage.progress") if e.payload.get("blocked") == "consent"]
    assert blocked and "deepfake" in blocked[-1].summary
    # voice only: still refused (likeness missing)
    rt.upload_manual(tid, [mail("voice.eml", "I, Test Guest, approve AI-generated use of my voice.")])
    assert rt.manual.get(tid).consent.reasons == ["does not cover the face / likeness"]
    # a full approval passes the checks and the review; the episode goes on to G1
    rt.upload_manual(tid, [mail("ok.eml", "I, Test Guest, approve AI-generated use of my voice and likeness "
                                          "for The Encounter podcast.")])
    st = drv.drive(eid, until=lambda st: (st["interrupt"] or {}).get("gate_id") == "g1_brief")
    mt = rt.manual.get(tid)
    assert mt.status == "approved" and mt.consent.status == "approved" and mt.consent.scope == ["voice", "likeness"]
    rec = json.loads((rt.root / "episodes" / eid / "guest/consent.json").read_text())
    assert rec["status"] == "approved" and rec["file"] == "ok.eml"
