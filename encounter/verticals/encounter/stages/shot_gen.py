"""Stage 12, shot generation (spec §8 stage 12, §10, §21.2, §21.4): frames + line audio -> clips/.

- Talking shots: one GPU batch (`talking` items: [first frame, the shot's slice of the master
  dialogue]) at "1080p", so the job runs InfiniteTalk 720p then Real-ESRGAN x1.5 (no face
  enhance). Submitted through the scheduler's GPU pool (`wait_job`): slots, spend cap, provider
  fallback and restart-resume apply. A failed batch stops the stage (no stub clips, ever).
- Fetched clips are conformed to 25 fps; a clip still under 1080 lines is scaled with lanczos
  and flagged (the upscale step did not run).
- Reactions, inserts and titles: slow push-ins on the locked plates on the Mac until the M8
  reaction library exists. B-roll: the archive image (episode `broll/<shot_id>.*` or the shot's
  `source_frame`) as a push-in; missing images become one Manual task.
- QA retries (`pending_shots`) regenerate only those shots with a new seed.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from navura_core.media import ff
from navura_core.media.video import conform_fps, still_to_clip
from verticals.encounter import schemas as s
from verticals.encounter.stages import gpu
from verticals.encounter.stages.common import IMAGE_EXT, copy_into, edir, prereq, read_json, wait_manual_approved

PUSH_IN = 0.04


def slice_audio(src: Path, dst: Path, start: float, dur: float) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    ff.run(["-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", src, "-ac", "1", "-ar", 16000, "-c:a", "pcm_s16le", dst])
    return dst


def broll_image(root: Path, ed: Path, sh: s.Shot) -> Path | None:
    for d in (ed / "broll",):
        if d.is_dir():
            for p in sorted(d.iterdir()):
                if p.stem == sh.id and p.suffix.lower() in IMAGE_EXT:
                    return p
    for cand in (root / sh.source_frame, ed / sh.source_frame):
        if cand.is_file() and cand.suffix.lower() in IMAGE_EXT:
            return cand
    return None


def frame_of(root: Path, ed: Path, sh: s.Shot) -> Path | None:
    for cand in (root / sh.source_frame, ed / sh.source_frame):
        if cand.is_file():
            return cand
    return None


def ensure_1080(src: Path, dst: Path) -> tuple[Path, bool]:
    mi = ff.info(src)
    if mi.height >= 1080:
        return src, False
    ff.run(["-i", src, "-vf", "scale=-2:1080:flags=lanczos", *ff.x264(16), "-c:a", "copy", dst])
    return dst, True


def run(n, state: s.EpisodeState) -> dict:
    root, eid = n.rt.root, state.episode_id
    ed = edir(n.rt, eid)
    shots = s.ShotList.model_validate(n.load(state, "shots"))
    targets = set(state.pending_shots) or {sh.id for sh in shots.shots}
    todo = [sh for sh in shots.shots if sh.id in targets]
    # B-roll images first (owner uploads), so the GPU batch is not held up later
    missing_broll = [sh for sh in todo if sh.type == "broll" and broll_image(root, ed, sh) is None]
    if missing_broll:
        mt = wait_manual_approved(
            n.rt, episode_id=eid, stage="shot_gen", kind="other",
            title=f"B-roll images for {len(missing_broll)} shot(s)",
            prompt=("Upload one archive photo per B-roll shot, named <shot_id>.png/.jpg (public-domain or licensed; "
                    "note the source in a .txt): " + ", ".join(f"{sh.id} ({sh.source_frame})" for sh in missing_broll)),
            key=n.key(state, "shot_gen", "broll_" + hashlib.sha256(",".join(sh.id for sh in missing_broll).encode()).hexdigest()[:8]))
        for u in mt.uploads:
            p = root / u
            if p.suffix.lower() in IMAGE_EXT:
                copy_into(p, ed / "broll" / p.name)
    talking = [sh for sh in todo if sh.type == "talking"]
    dialogue = root / state.artifacts.get("dialogue", f"episodes/{eid}/audio/dialogue.wav")
    job = None
    if talking:
        no_frame = [sh.id for sh in talking if frame_of(root, ed, sh) is None]
        problem = None
        if not dialogue.exists():
            problem = ("the master dialogue (audio/dialogue.wav) is missing", "redo G5 so voices runs for real")
        elif no_frame:
            problem = (f"no first frame for {', '.join(no_frame[:5])}", "redo the frames stage")
        if problem:
            with n.step(state, "shot_gen") as ev:
                raise prereq(ev, *problem)
        gpu.check_gpu(n, state, "shot_gen")
        items = []
        for i, sh in enumerate(talking):
            wav = slice_audio(dialogue, ed / "audio" / "shots" / f"{sh.id}.wav", sh.audio_in, sh.duration)
            seed = 42 + 1000 * state.retry_counts.get(sh.id, 0) + i
            items.append(gpu.Item(sh.id, "talking", [frame_of(root, ed, sh), wav], f"{sh.id}.mp4", "1080p", seed))
        tag = hashlib.sha256(json.dumps(sorted((it.shot_id, it.seed) for it in items)).encode()).hexdigest()[:8]
        rev = n.rev(state, "shot_gen")
        dest = f"episodes/{eid}/clips/raw/r{rev}-{tag}"
        job = gpu.run(n, state, stage="shot_gen", job_id=f"{eid}-talking-r{rev}-{tag}", items=items, dest=dest,
                      key=f"{eid}/shot_gen/talking/r{rev}/{tag}",
                      est=gpu.estimate_usd(items, sum(sh.duration for sh in talking)))
        if job.status == "failed":
            with n.step(state, "shot_gen") as ev:
                raise prereq(ev, f"the talking-shot batch failed on every GPU provider ({(job.error or '')[:120]})",
                             "check the GPU log on the System page, then press Run to retry")
    with n.step(state, "shot_gen") as ev:
        clips_rel = n.epath(state, "clips/manifest.json")
        clips = read_json(n.rt.abs(clips_rel), {}) or {}
        outs = gpu.outputs(root, job, dest) if job else {}
        cdir = ed / "clips"
        for sh in todo:
            dst = cdir / f"{sh.id}.mp4"
            info: dict = {"attempt": state.retry_counts.get(sh.id, 0), "stub": False}
            if sh.type == "talking":
                raw = outs.get(f"{sh.id}.mp4")
                if raw is None:
                    raise prereq(ev, f"the GPU batch returned no clip for {sh.id}", "press Run to retry the batch")
                tmp = cdir / f".{sh.id}.conform.mp4"
                conform_fps(raw, tmp)
                final, scaled = ensure_1080(tmp, cdir / f".{sh.id}.1080.mp4")
                final.replace(dst)
                tmp.unlink(missing_ok=True)
                if scaled:
                    ev.emit("stage.progress", f"{sh.id}: clip under 1080p, lanczos-scaled (upscale step missing)",
                            status="warn", payload={"shot_id": sh.id})
                info.update(method="infinitetalk", provider=(job.result or {}).get("provider"), job_id=job.id,
                            seed=next(it.seed for it in items if it.shot_id == sh.id), upscaled=not scaled)
            else:
                src = broll_image(root, ed, sh) if sh.type == "broll" else frame_of(root, ed, sh)
                if src is None:
                    raise prereq(ev, f"no image for {sh.type} shot {sh.id}", "upload it on the Manual tasks page")
                still_to_clip(src, dst, sh.duration, push_in=PUSH_IN)
                info.update(method="push_in", source=n.rt.rel(src))
            info["path"] = n.rt.rel(dst)
            clips[sh.id] = info
            sh.status, sh.clip = "generated", n.rt.rel(dst)
        ev.progress(f"generated {len(todo)} shot(s)", shots=sorted(targets))
        sr = n.write(ev, state.artifacts["shots"], shots, "qa", "ShotList")
        cr = n.write(ev, clips_rel, clips, "qa")
        ev.summary = f"{len(todo)} clips ({len(talking)} talking on the GPU)"
    return {"stage": "shot_gen", "pending_shots": [], "artifacts": {**state.artifacts, "shots": sr, "clips": cr}}
