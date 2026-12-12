"""`enc media …` commands (typer app; the lead wires it into navura_core/cli.py)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import List, Optional

import typer

app = typer.Typer(help="Media helpers: watermark, conform, proxy, loudness, assembly, QA.",
                  no_args_is_help=True)


@app.command()
def watermark(src: List[Path], out_dir: Path = typer.Option(..., "--out-dir"),
              no_refine: bool = False) -> None:
    """Inpaint the bottom-right ✦ on anchor refs; originals untouched."""
    from navura_core.media.watermark import remove_batch
    for r in remove_batch(src, out_dir, refine=not no_refine):
        typer.echo(f"{r.src} -> {r.dst} ({r.mask_pixels}px)")


@app.command()
def conform(src: Path, dst: Path, method: str = "mci") -> None:
    """Re-time a clip to 25 fps."""
    from navura_core.media.video import conform_fps
    typer.echo(conform_fps(src, dst, method=method))


@app.command()
def proxy(src: Path, dst: Path, start_tc: str = "00:00:00:00", label: str = "") -> None:
    """540p review proxy with burned-in timecode."""
    from navura_core.media.video import review_proxy
    typer.echo(review_proxy(src, dst, start_tc=start_tc, label=label))


@app.command()
def loudnorm(src: Path, dst: Path, master: bool = typer.Option(False, help="−14 LUFS platform master")) -> None:
    """Two-pass loudness normalise (−16 LUFS dialogue, −14 master, −1 dBTP)."""
    from navura_core.media.audio import normalize_dialogue, normalize_master
    l = (normalize_master if master else normalize_dialogue)(src, dst)
    typer.echo(f"{l.integrated:.2f} LUFS {l.true_peak:.2f} dBTP")


@app.command()
def assemble(shots: Path, dialogue: Path, dst: Path, clips_dir: Optional[Path] = None,
             room_tone: Optional[Path] = None, lut: Optional[Path] = None) -> None:
    """Cut shots.json over the master dialogue with J/L cuts, LUT, grain, vignette."""
    from navura_core.media.timeline import assemble as run
    from navura_core.media.video import finish_filter
    segs = run(shots, dialogue, dst, clips_dir=clips_dir, room_tone=room_tone,
               look_filter=finish_filter(lut))
    typer.echo(f"{len(segs)} segments -> {dst}")


@app.command()
def qa(shots: Path, clips_dir: Path, plate: Optional[Path] = None) -> None:
    """Run the stage-13 checks that are available on every clip in clips_dir."""
    from navura_core.media.qa import check_shots
    from navura_core.media.timeline import load_shots
    reps = check_shots(load_shots(shots), clips_dir, plate=plate)
    typer.echo(json.dumps([r.to_dict() for r in reps], indent=1))
    raise typer.Exit(0 if all(r.passed for r in reps) else 1)
