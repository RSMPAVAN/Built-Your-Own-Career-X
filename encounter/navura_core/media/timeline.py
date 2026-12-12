"""Timeline assembly from shots.json (spec §7.4, §8 stage 14, §21.4).

Audio is the master (§21.4): the finished dialogue track is laid down once and never moves.
Each shot's clip is aligned so clip t=0 sits at the shot's `start` on that track. Pictures
are cut at boundaries derived from the incoming shot's `transition`:

- `cut`    picture changes exactly at the shot's start
- `j_cut`  the incoming audio leads: picture changes `jl_offset` s AFTER the shot's start
           (the outgoing picture holds over the first words)
- `l_cut`  the outgoing audio trails: picture changes `jl_offset` s BEFORE the shot's start
           (the incoming picture appears while the previous line finishes)

Where a picture segment needs frames before or after its clip, the first/last frame is held
(listener reactions and plates tolerate this; talking frames are never shifted against audio).
Boundaries snap to the 25 fps grid.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Sequence

from navura_core.events import EventLog
from navura_core.media import ff
from navura_core.media._log import emit
from navura_core.media.heavy import heavy_job
from navura_core.media.ff import FPS

DEFAULT_JL = 0.4
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}


@dataclass
class Segment:
    shot_id: str
    source: str
    tl_in: float      # timeline seconds
    tl_out: float
    src_in: float     # seconds into the clip (negative = hold the first frame)

    @property
    def duration(self) -> float:
        return self.tl_out - self.tl_in


def _snap(t: float, fps: int = FPS) -> float:
    return round(t * fps) / fps


def load_shots(path: Path | str) -> list[dict[str, Any]]:
    data = json.loads(Path(path).read_text())
    return data["shots"] if isinstance(data, dict) else data


def resolve_source(shot: dict[str, Any], clips_dir: Path | None) -> str:
    for key in ("clip", "out_path"):
        if shot.get(key):
            return str(shot[key])
    if clips_dir is not None:
        for ext in (".mp4", ".mov"):
            p = clips_dir / f"{shot['id']}{ext}"
            if p.exists():
                return str(p)
    if shot.get("source_frame"):
        return str(shot["source_frame"])
    raise FileNotFoundError(f"no clip for shot {shot['id']}")


def plan_segments(shots: Sequence[dict[str, Any]], *, clips_dir: Path | str | None = None,
                  fps: int = FPS) -> list[Segment]:
    """Turn shots (sorted by start) into contiguous picture segments with J/L boundaries."""
    shots = sorted(shots, key=lambda s: float(s["start"]))
    cd = Path(clips_dir) if clips_dir else None
    bounds = [_snap(float(shots[0]["start"]), fps)]
    for prev, cur in zip(shots, shots[1:]):
        t = float(cur["start"])
        off = float(cur.get("jl_offset", DEFAULT_JL))
        tr = cur.get("transition", "cut")
        if tr == "j_cut":
            t += off
        elif tr == "l_cut":
            t -= off
        # never let a boundary eat a whole shot
        t = min(max(t, bounds[-1] + 1 / fps), float(cur["end"]) - 1 / fps)
        bounds.append(_snap(t, fps))
    bounds.append(_snap(float(shots[-1]["end"]), fps))
    segs = []
    for i, s in enumerate(shots):
        segs.append(Segment(s["id"], resolve_source(s, cd), bounds[i], bounds[i + 1],
                            round(bounds[i] - float(s["start"]), 6)))
    return segs


def _segment_filter(i: int, seg: Segment, is_image: bool, clip_dur: float, w: int, h: int,
                    fps: int) -> str:
    fit = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
           f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps}")
    if is_image:
        return f"[{i}:v]{fit},trim=duration={seg.duration:.4f},setpts=PTS-STARTPTS[v{i}]"
    pre = max(0.0, -seg.src_in)
    start = max(0.0, seg.src_in)
    post = max(0.0, seg.src_in + seg.duration - clip_dur) + 1.0
    return (f"[{i}:v]{fit},tpad=start_duration={pre:.4f}:start_mode=clone:"
            f"stop_duration={post:.4f}:stop_mode=clone,"
            f"trim=start={start:.4f}:duration={seg.duration:.4f},setpts=PTS-STARTPTS[v{i}]")


def assemble(shots_json: Path | str | Sequence[dict[str, Any]], dialogue: Path | str | None,
             dst: Path | str, *, clips_dir: Path | str | None = None, width: int = 1920,
             height: int = 1080, fps: int = FPS, room_tone: Path | str | None = None,
             room_tone_gain_db: float = 0.0, look_filter: str | None = None, crf: int = 18,
             edl_path: Path | str | None = None, log: EventLog | None = None,
             episode_id: str | None = None) -> list[Segment]:
    """Render the picture cut over the master dialogue (+ room tone bed). Returns the EDL."""
    shots = load_shots(shots_json) if isinstance(shots_json, (str, Path)) else list(shots_json)
    segs = plan_segments(shots, clips_dir=clips_dir, fps=fps)
    inputs: list[str] = []
    chains = []
    for i, seg in enumerate(segs):
        is_image = Path(seg.source).suffix.lower() in IMAGE_EXT
        if is_image:
            inputs += ["-loop", "1", "-framerate", str(fps), "-t", f"{seg.duration + 1:.3f}",
                       "-i", seg.source]
            clip_dur = seg.duration
        else:
            inputs += ["-i", seg.source]
            clip_dur = ff.duration(seg.source)
        chains.append(_segment_filter(i, seg, is_image, clip_dur, width, height, fps))
    n = len(segs)
    total = segs[-1].tl_out - segs[0].tl_in
    vlabel = "[vcat]"
    graph = ";".join(chains) + ";" + "".join(f"[v{i}]" for i in range(n)) \
        + f"concat=n={n}:v=1:a=0{vlabel}"
    if look_filter:
        graph += f";{vlabel}{look_filter}[vout]"
        vlabel = "[vout]"
    maps = ["-map", vlabel]
    k = n
    if dialogue is not None:
        inputs += ["-i", str(dialogue)]
        a = f"[{k}:a]aresample=48000,atrim=start={segs[0].tl_in:.4f},asetpts=PTS-STARTPTS[dlg]"
        graph += ";" + a
        k += 1
        if room_tone is not None:
            inputs += ["-stream_loop", "-1", "-i", str(room_tone)]
            graph += (f";[{k}:a]aresample=48000,volume={room_tone_gain_db}dB,"
                      f"atrim=duration={total:.4f}[rt];"
                      f"[dlg][rt]amix=inputs=2:duration=first:normalize=0[aout]")
            k += 1
        else:
            graph += ";[dlg]anull[aout]"
        maps += ["-map", "[aout]", *ff.aac()]
    else:
        maps += ["-an"]
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with heavy_job(f"assemble {dst.name}"):
        ff.run([*inputs, "-filter_complex", graph, *maps, *ff.x264(crf), "-r", fps,
                "-t", f"{total:.4f}", "-movflags", "+faststart", dst])
    if edl_path:
        Path(edl_path).write_text(json.dumps([asdict(s) for s in segs], indent=1))
    emit(log, f"Assembled {n} shots → {dst.name} ({total:.1f} s)", episode_id=episode_id,
         stage="assemble", artifacts=[dst], shots=n, seconds=round(total, 3))
    return segs
