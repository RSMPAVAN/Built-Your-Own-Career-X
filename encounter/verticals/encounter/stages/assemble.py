"""Stage 14, assembly (spec §8 stage 14, §21.4-21.5): shots.json + clips + master dialogue ->
out/episode_16x9.mp4 at -14 LUFS, plus the 540p timecoded proxy for G9.

`navura_core.media.timeline.assemble` lays the picture over the master dialogue (audio never
moves) with J/L cuts, then one show LUT (`library/looks/show.cube` when present), light grain
and a vignette. `normalize_master` brings the mix to -14 LUFS / -1 dBTP. No captions (C4).
Music placement (cold open / transitions / outro) is not in the timeline yet (media open issue).
Runs under the heavy-job lock inside the advance; a `mac_heavy` job kind is the next step.
"""

from __future__ import annotations

from navura_core.contract import GateOption
from navura_core.media import timeline
from navura_core.media.audio import MASTER_LUFS, normalize_master
from navura_core.media.video import finish_filter, review_proxy
from verticals.encounter import schemas as s
from verticals.encounter.stages.common import edir, options_key, prereq, write_gate_options


def run(n, state: s.EpisodeState) -> dict:
    root, eid = n.rt.root, state.episode_id
    ed = edir(n.rt, eid)
    with n.step(state, "assemble") as ev:
        shots = s.ShotList.model_validate(n.load(state, "shots"))
        usable = [sh for sh in shots.shots if sh.clip and (root / sh.clip).exists()]
        missing = [sh.id for sh in shots.shots if sh not in usable]
        if missing:
            raise prereq(ev, f"no clip for {', '.join(missing[:8])}", "redo G8 so shot_gen makes them")
        dialogue = root / state.artifacts.get("dialogue", f"episodes/{eid}/audio/dialogue.wav")
        if not dialogue.exists():
            raise prereq(ev, "the master dialogue is missing", "redo G5 so voices runs for real")
        rows = [{**sh.model_dump(), "clip": str(root / sh.clip)} for sh in usable]
        lut = root / "library" / "looks" / "show.cube"
        out = ed / "out"
        raw = out / ".episode_raw.mp4"
        segs = timeline.assemble(rows, dialogue, raw, look_filter=finish_filter(lut if lut.exists() else None),
                                 edl_path=out / "edl.json")
        master = out / "episode_16x9.mp4"
        loud = normalize_master(raw, master)
        raw.unlink(missing_ok=True)
        proxy = review_proxy(master, out / "proxy" / "episode_540p.mp4", label=eid)
        total = segs[-1].tl_out - segs[0].tl_in
        flagged = [sh.id for sh in usable if sh.status == "qa_fail"]
        rc = {"master": n.rt.rel(master), "proxy": n.rt.rel(proxy), "edl": n.rt.rel(out / "edl.json"),
              "seconds": round(total, 2), "shots": len(usable), "flagged_shots": flagged,
              "loudness": {"lufs": loud.integrated, "dbtp": loud.true_peak, "target": MASTER_LUFS},
              "lut": n.rt.rel(lut) if lut.exists() else None, "captions": False,
              "music": "not placed yet (M7)", "stub": False}
        ev.artifacts += [rc["master"], rc["proxy"]]
        rel = n.write(ev, n.epath(state, "out/rough_cut.json"), rc, "showrunner")
        opts = [GateOption(option_id="A", summary=f"Approve the rough cut ({total / 60:.1f} min, {loud.integrated:.1f} LUFS"
                                                  + (f", {len(flagged)} flagged shots" if flagged else "") + ")",
                           artifact_paths=[rc["proxy"], rel]),
                GateOption(option_id="B", summary="Re-cut: redo with timecoded notes (from the 540p proxy)",
                           artifact_paths=[rc["proxy"]])]
        o = write_gate_options(n, ev, state, "g9_rough_cut", opts)
        ev.summary = f"Rough cut {total:.1f} s, {loud.integrated:.1f} LUFS, proxy ready for G9"
    return {"stage": "assemble", "artifacts": {**state.artifacts, "rough_cut": rel, "master": rc["master"],
                                               options_key("g9_rough_cut"): o}}
