"""Stage 15, packaging (spec §8 stage 15, §18, §21.5): shorts, thumbnails, post copy.

- Shorts (6-10, brief `num_shorts`): one per strong segment (the chosen slices first, then cold
  open, rapid fire, reveal), each up to 60 s, rendered 9:16 from the per-speaker clips (never
  cropped from the 16:9 wide) with the master dialogue slice as audio. No captions (C4).
  `crop_x` is a fixed per-angle guess until face tracking (M10).
- Thumbnails: 3 frame grabs (guest close, anchor close, wide) at 1280x720; the designed versions
  with `thumbnail_text` are picked at G10.
- post_copy.md: a `post_copy` Claude task (Social Media Manager) for titles, description with
  fact sources, hashtags and per-short copy, plus the platform AI-label checklist (§18.1).
"""

from __future__ import annotations

from pathlib import Path

import cv2

from navura_core.contract import GateOption
from navura_core.media import ff
from navura_core.media.video import ShortPiece, render_short
from verticals.encounter import schemas as s
from verticals.encounter.stages.common import edir, options_key, prereq, read_json, write_gate_options

MAX_SHORT_S = 60.0
PRIORITY = ["slice_1", "slice_2", "slice_3", "slice_4", "slice_5", "cold_open", "rapid_fire", "reveal", "intro",
            "outro"]
CHECKLIST = ["YouTube: Altered or synthetic content = Yes", "Instagram: AI label on every post",
             "Instagram: AI-generated profile label", "Facebook: AI-generated Page label",
             "Sources listed in the description"]
CROP_X = {"A1": {"guest": 0.74, "anchor": 0.26}, "A4": {"guest": 0.6}, "A5": {"anchor": 0.4}}


def plan_shorts(shots: list[s.Shot], script: s.Script, n_max: int) -> list[dict]:
    seg_of = {ln.id: ln.segment for ln in script.lines}
    groups: dict[str, list[s.Shot]] = {}
    cur = None
    for sh in sorted(shots, key=lambda x: x.start):
        cur = seg_of.get(sh.line_id or "", cur)
        if cur:
            groups.setdefault(cur, []).append(sh)
    plans = []
    for seg in PRIORITY:
        g = [sh for sh in groups.get(seg, []) if sh.clip]
        if not g:
            continue
        keep, t = [], 0.0
        for sh in g:
            if t + sh.duration > MAX_SHORT_S:
                break
            keep.append(sh)
            t += sh.duration
        if keep:
            plans.append({"id": f"short_{len(plans) + 1}", "segment": seg, "shots": [sh.id for sh in keep],
                          "start": keep[0].start, "end": keep[-1].end, "seconds": round(t, 2)})
        if len(plans) >= n_max:
            break
    return plans


def crop_for(sh: s.Shot) -> float:
    return CROP_X.get(sh.angle, {}).get(sh.speaker or "", 0.5)


def grab(clip: Path, t: float, dst: Path) -> Path:
    rgb = ff.read_frame(clip, t)
    img = cv2.resize(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), (1280, 720), interpolation=cv2.INTER_AREA)
    dst.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(dst), img)
    return dst


def render_copy(pc: s.PostCopy, shorts: list[dict]) -> str:
    out = ["# Post copy", "", "## Titles (pick one at G10)", ""] + [f"{i + 1}. {t}" for i, t in enumerate(pc.titles)]
    out += ["", "## Description", "", pc.description, ""]
    if pc.sources:
        out += ["Sources:"] + [f"- {u}" for u in pc.sources] + [""]
    if pc.hashtags:
        out += [" ".join(h if h.startswith("#") else f"#{h}" for h in pc.hashtags), ""]
    if pc.shorts:
        out += ["## Shorts", ""]
        files = {p["id"]: p.get("path", "") for p in shorts}
        for sc in pc.shorts:
            out += [f"### {sc.short_id}: {sc.title}", f"File: {files.get(sc.short_id, '')}", "", sc.caption,
                    " ".join(h if h.startswith("#") else f"#{h}" for h in sc.hashtags), ""]
    out += ["## Platform checklist", ""] + [f"- [ ] {c}" for c in CHECKLIST]
    return "\n".join(out) + "\n"


def run(n, state: s.EpisodeState) -> dict:
    root, eid = n.rt.root, state.episode_id
    ed = edir(n.rt, eid)
    shots = s.ShotList.model_validate(n.load(state, "shots")).shots
    script = s.Script.model_validate(n.load(state, "script"))
    brief = n.brief(state)
    n_max = int(brief.num_shorts.value or 8)
    plans = plan_shorts(shots, script, n_max)
    for p in plans:
        p["path"] = n.epath(state, f"out/shorts/{p['id']}.mp4")
    fs = read_json(n.rt.abs(state.artifacts["factsheet"]), {}) if "factsheet" in state.artifacts else {}
    sources = sorted({f["source_url"] for f in (fs or {}).get("facts", [])})
    pc = n.ask(state, "package", "post_copy", "social-media-manager", s.PostCopy,
               "Write the post copy (§8 stage 15, §18): 3 YouTube titles, a description that lists the sources, "
               "hashtags, and a title + caption + hashtags for every planned short. Honest, no clickbait claims "
               "beyond the fact sheet; no captions are burned in.",
               {"script_path": state.artifacts.get("script"), "factsheet_path": state.artifacts.get("factsheet"),
                "shorts": plans, "sources": sources, "cta_line": brief.cta_line.value, "cta_link": brief.cta_link.value})
    with n.step(state, "package") as ev:
        by_id = {sh.id: sh for sh in shots}
        dialogue = root / state.artifacts.get("dialogue", f"episodes/{eid}/audio/dialogue.wav")
        if not plans:
            raise prereq(ev, "no shots with clips to cut shorts from", "redo G8/G9")
        made = []
        for p in plans:
            dst = root / p["path"]
            pieces = [ShortPiece(root / by_id[i].clip, 0.0, by_id[i].duration, crop_for(by_id[i])) for i in p["shots"]]
            aud = None
            if dialogue.exists():
                aud = ed / "out" / "shorts" / f".{p['id']}.wav"
                aud.parent.mkdir(parents=True, exist_ok=True)
                ff.run(["-ss", f"{p['start']:.3f}", "-t", f"{p['end'] - p['start']:.3f}", "-i", dialogue,
                        "-c:a", "pcm_s16le", aud])
            render_short(pieces, dst, audio=aud)
            if aud:
                aud.unlink(missing_ok=True)
            made.append(p["path"])
        thumbs = []
        picks = [next((sh for sh in shots if sh.angle == a and sh.clip and sh.type == "talking"), None)
                 for a in ("A2", "A3", "A1")]
        picks = [sh for sh in picks if sh] or [sh for sh in shots if sh.clip][:3]
        for i, sh in enumerate(picks[:3]):
            thumbs.append(n.rt.rel(grab(root / sh.clip, sh.duration / 2, ed / "out" / "thumbs" / f"thumb_{i + 1}.png")))
        ev.artifacts += made + thumbs
        copy_rel = n.write(ev, n.epath(state, "out/post_copy.md"), render_copy(pc, plans), "humanizer")
        pkg = n.write(ev, n.epath(state, "out/package.json"),
                      {"shorts": plans, "thumbs": thumbs, "post_copy": copy_rel, "titles": pc.titles,
                       "thumbnail_text": brief.thumbnail_text.value, "platform_checklist": CHECKLIST, "stub": False},
                      "humanizer")
        opts = [GateOption(option_id=chr(65 + i), summary=f"Thumbnail {i + 1} with title \"{pc.titles[i % 3]}\" "
                                                          f"and {len(made)} shorts",
                           artifact_paths=[t, *made[:3], copy_rel]) for i, t in enumerate(thumbs[:3])]
        if len(opts) < 2:
            opts.append(GateOption(option_id="B", summary="Redo the package with a note", artifact_paths=[pkg]))
        og = write_gate_options(n, ev, state, "g10_shorts_thumbs", opts)
        ev.summary = f"{len(made)} shorts, {len(thumbs)} thumbnails, post copy"
    return {"stage": "package", "artifacts": {**state.artifacts, "package": pkg, "post_copy": copy_rel,
                                              options_key("g10_shorts_thumbs"): og}}
