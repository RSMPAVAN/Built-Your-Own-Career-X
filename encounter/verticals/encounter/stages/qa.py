"""Stage 13, QA (spec §8 stage 13, §21): every generated clip is checked; a fail is regenerated
(the graph routes back to shot_gen) at most 3 times, then left for the owner at G8.

Checks: duration (talking <= 10 s and the planned length), black frames, colour drift vs the
shot's first frame/plate, lip-sync sanity (per-frame audio energy vs mouth-open, MediaPipe
FaceLandmarker `jawOpen` or the dlib lips), and identity: face_recognition distance (< 0.6) of
the first/middle/last frame against Nithya's locked refs (assets/locked/anchor, the outfit's)
and the guest reference set, for the people the camera angle shows. Writes `qa/<shot>.json`,
`qa/report.json` and 540p timecoded proxies for G8 (`clips/proxy/`).
"""

from __future__ import annotations

from pathlib import Path

from navura_core.contract import GateOption
from navura_core.media import ff
from navura_core.media import qa as mqa
from navura_core.media.video import review_proxy
from verticals.encounter import schemas as s
from verticals.encounter.stages import faces as F
from verticals.encounter.stages.common import deps, edir, options_key, read_json, write_gate_options, write_json

MAX_QA_RETRIES = 3
PEOPLE_BY_ANGLE = {"A1": ("anchor", "guest"), "A2": ("guest",), "A3": ("anchor",), "A4": ("guest",),
                   "A5": ("anchor",)}


def expected_people(sh: s.Shot, human_guest: bool) -> list[str]:
    if sh.type not in ("talking", "reaction"):
        return []
    people = list(PEOPLE_BY_ANGLE.get(sh.angle, ()))
    return [p for p in people if p == "anchor" or human_guest]


def speaker_visible(sh: s.Shot) -> mqa.Check:
    """A talking shot must show the person whose voice plays (2026-12-18: voice over empty chairs)."""
    people = PEOPLE_BY_ANGLE.get(sh.angle, ())
    ok = sh.type != "talking" or (sh.speaker in people)
    note = "" if ok else f"{sh.speaker} speaks but angle {sh.angle} shows {', '.join(people) or 'nobody'}"
    return mqa.Check("speaker_visible", ok, list(people), sh.speaker or "", note)


def sample_frames(clip: Path) -> list:
    d = ff.duration(clip)
    return [ff.read_frame(clip, t) for t in (min(0.1, d / 4), d / 2, max(0.0, d - 0.1))]


def identity_check(clip: Path, refs: dict[str, list], people: list[str]) -> mqa.Check:
    res = F.check_identity(sample_frames(clip), refs, people)
    return mqa.Check("face_similarity", res.passed, res.distances, F.SAME_PERSON, res.note)


def run(n, state: s.EpisodeState) -> dict:
    root, eid = n.rt.root, state.episode_id
    ed = edir(n.rt, eid)
    retries, errors, pending = dict(state.retry_counts), list(state.errors), []
    shots = s.ShotList.model_validate(n.load(state, "shots"))
    studio = read_json(n.rt.abs(state.artifacts["studio"]), {}) if "studio" in state.artifacts else {}
    man = read_json(n.rt.abs(state.artifacts["reference_set"]), {}) if "reference_set" in state.artifacts else {}
    human = (man or {}).get("guest_type", "human") == "human"
    mouth = deps(n.rt).mouth_open
    with n.step(state, "qa") as ev:
        refs = {"anchor": F.encode_refs([root / r for r in (studio or {}).get("anchor_refs", []) if (root / r).exists()]
                                        or sorted((root / "assets" / "locked" / "anchor").glob("w*.png"))),
                "guest": F.encode_refs([root / r for r in (man or {}).get("refs", [])])}
        reports = {}
        for sh in shots.shots:
            if sh.status != "generated" or not sh.clip:
                continue
            clip = root / sh.clip
            plate = root / sh.source_frame if (root / sh.source_frame).is_file() else None
            rep = mqa.check_shot(sh.model_dump(), clip, plate=plate, mouth_open=mouth)
            rep.checks.append(speaker_visible(sh))
            exp = expected_people(sh, human)
            if exp:
                rep.checks.append(identity_check(clip, refs, exp))
            reports[sh.id] = rep.to_dict()
            write_json(ed / "qa" / f"{sh.id}.json", rep.to_dict())
            scores = {c.name: c.value for c in rep.checks}
            if rep.passed:
                sh.status = "qa_pass"
                ev.emit("qa.passed", f"Shot {sh.id} passed QA", payload={"shot_id": sh.id, "scores": scores})
            else:
                retries[sh.id] = retries.get(sh.id, 0) + 1
                give_up = retries[sh.id] > MAX_QA_RETRIES
                sh.status = "qa_fail"
                failed = [c.name for c in rep.checks if not c.passed]
                ev.emit("qa.failed", f"Shot {sh.id} failed QA ({', '.join(failed)})" + (
                    " for good" if give_up else f", regenerating ({retries[sh.id]}/{MAX_QA_RETRIES})"),
                    status="warn", payload={"shot_id": sh.id, "retry": retries[sh.id], "failed": failed,
                                            "scores": scores})
                if give_up:
                    errors.append(f"qa: shot {sh.id} failed after {MAX_QA_RETRIES} retries ({', '.join(failed)})")
                else:
                    pending.append(sh.id)
        rel = n.write(ev, state.artifacts["shots"], shots, "continuity-supervisor", "ShotList")
        report = {"shots": reports, "passed": [sh.id for sh in shots.shots if sh.status == "qa_pass"],
                  "failed": [sh.id for sh in shots.shots if sh.status == "qa_fail"], "stub": False}
        rrel = n.write(ev, n.epath(state, "qa/report.json"), report, "producer")
        upd = {"stage": "qa", "retry_counts": retries, "errors": errors, "pending_shots": pending,
               "route": "retry" if pending else "next", "artifacts": {**state.artifacts, "shots": rel, "qa": rrel}}
        if not pending:  # final pass: proxies + G8 options
            proxies = []
            for sh in shots.shots:
                if sh.clip and (root / sh.clip).exists():
                    dst = ed / "clips" / "proxy" / f"{sh.id}_540p.mp4"
                    if not dst.exists() or dst.stat().st_mtime < (root / sh.clip).stat().st_mtime:
                        review_proxy(root / sh.clip, dst, label=sh.id)
                    proxies.append(n.rt.rel(dst))
            ok, bad = report["passed"], report["failed"]
            opts = [GateOption(option_id="A", summary=f"Approve the {len(ok)} QA-passed shots"
                                                      + (f"; {len(bad)} failed shots go to the cut as flagged" if bad else ""),
                               artifact_paths=[rrel, *proxies[:20]]),
                    GateOption(option_id="B", summary=("Regenerate " + (", ".join(bad[:8]) if bad else "the shots you name")
                                                       + ": redo with a note"), artifact_paths=[rrel])]
            upd["artifacts"][options_key("g8_shot_picks")] = write_gate_options(n, ev, state, "g8_shot_picks", opts)
        ev.summary = f"QA: {len(report['passed'])} passed, {len(report['failed'])} failed, {len(pending)} to regenerate"
    return upd
