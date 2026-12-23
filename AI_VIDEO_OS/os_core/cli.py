"""navura: the Studio OS command line."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import typer

from os_core import assets, gates, ledger
from os_core.config import ROOT, Project, read_json, write_json

app = typer.Typer(add_completion=False, no_args_is_help=True)
P, D = typer.Option("the-encounter", "--project"), typer.Option("gandhi-001", "--production")
MARK = {True: "ok  ", False: "FAIL", None: "todo"}


def _show(rows: list[dict]) -> bool:
    for r in rows:
        lim = f"   (limit {r['limit']})" if r.get("limit") is not None else ""
        typer.echo(f"{MARK[r['ok']]}  {r['check']}: {r['value']}{lim}")
    return all(r["ok"] is not False for r in rows)


@app.command("import-assets")
def import_assets(project: str = P):
    """Copy the locked assets listed in assets.sources.json, check them and lock their hashes."""
    pr = Project(project)
    src = read_json(pr.path("assets.sources.json"))
    base = (ROOT / src["base"]).resolve()
    reg = assets.import_assets(pr, src["assets"], base)
    for s in src.get("sheets", []):
        assets.cut_sheet(base / s["src"], pr.path(s["dst"]))
    typer.echo(f"{len(reg)} assets locked")


@app.command()
def doctor(project: str = P, production: str = D):
    """Is everything ready?"""
    pr, rows = Project(project), []
    from os_core.qa.checks import row
    for t in ("ffmpeg", "ffprobe", "git"):
        rows.append(row(t, bool(shutil.which(t)), shutil.which(t) or "not found"))
    free = shutil.disk_usage(ROOT).free / 1e9
    rows.append(row("free disk", free > 20, f"{free:.0f} GB", "20 GB or more"))
    p = pr.profile
    rows.append(row("delivery", True, f"{p.width}x{p.height}, {p.fps} fps, up to {p.max_seconds} s, {p.lufs:g} LUFS"))
    bad = assets.verify(pr)
    rows.append(row("locked assets", not bad, "; ".join(bad) or f"{len(read_json(pr.path('assets.json')))} unchanged"))
    voice = read_json(pr.path("cast/nithya/voice.json")) if pr.path("cast/nithya/voice.json").exists() else {}
    rows.append(row("anchor voice locked", bool(voice.get("voice_id")), voice.get("voice_id", "missing")))
    dna = pr.path("bible/viral_dna.json")
    ready = dna.exists() and read_json(dna)["complete"]
    rows.append(row("style sheet", ready or None, "from 3 references" if ready else "needs 3 reference videos from the owner"))
    colab = shutil.which("colab")
    rows.append(row("Colab command line", bool(colab) or None, colab or "not installed (needs the owner's OK)"))
    ok = gates.approved(pr.production(production), "colab_rules")
    rows.append(row("Colab content rule", ok or None, "owner signed off" if ok else "owner's decision needed before any talking run"))
    if not _show(rows):
        raise typer.Exit(1)


@app.command("extract-style")
def extract_style(videos: list[Path], project: str = P, out: Path = typer.Option(None, help="folder (default: the project bible)")):
    """Measure reference videos into viral_dna.json and style_sheet.md."""
    from os_core import style
    dst = out or Project(project).path("bible")
    dst.mkdir(parents=True, exist_ok=True)
    typer.echo(json.dumps(style.write(videos, dst)["median"]))


@app.command()
def animatic(project: str = P, production: str = D):
    """Stems -> shot plan -> checks -> the $0 animatic."""
    from os_core.audio import stems
    from os_core.qa import checks
    from os_core.video import animatic as anim
    from os_core.video import shots as sh
    pr = Project(project)
    prod, prof = pr.production(production), pr.profile
    conv = read_json(prod / "conversation.json")
    au = prod / "render" / "audio"
    lines = [{**ln, "wav": assets.get(pr, ln["asset"])[0]} for ln in conv["lines"]]
    tim = stems.build(lines, prod, au, prof)
    rows = checks.stems(au, tim, prof)
    plan = sh.plan(tim, conv["cast"], prof, lambda who, a, b: stems.pauses(au / f"{who}.wav", a, b))
    write_json(prod / "shots.json", plan)
    bad = sh.check(plan, tim, prof)
    rows.append(checks.row("shot plan", not bad, "; ".join(bad) or f"{len(plan)} shots, speaker visible, no gaps"))
    rows += checks.faces(pr, sorted({s["asset"] for s in plan if s["on_screen"]}), conv["face_refs"])
    if bad:
        _show(rows)
        raise typer.Exit(1)
    mp4 = anim.render(pr, plan, conv.get("broll", {}), au / "master.wav", prod / "render" / "animatic.mp4")
    rows += checks.video(mp4, tim["frames"], prof)
    gen = sh.generated_seconds(plan, prof.fps)
    write_json(prod / "reports" / "animatic.json", {
        "seconds": tim["seconds"], "wpm": tim["wpm"], "shares": sh.shares(plan), "generated_seconds": round(gen, 2),
        "checks": rows, "engines": ledger.table(gen, tim["seconds"])})
    ok = _show(rows)
    typer.echo(f"\n{tim['seconds']} s, words a minute {tim['wpm']}, shares {sh.shares(plan)}, GPU seconds of video {gen:.1f}\n{mp4}")
    if not ok:
        raise typer.Exit(1)


@app.command()
def budget(seconds: float = typer.Option(600), generated: float = typer.Option(None, help="seconds of people on screen")):
    """What an episode would cost with each engine, at the low and the high Colab rate."""
    gen = generated if generated is not None else seconds * .75
    typer.echo(f"{seconds:g} s finished, {gen:g} s of people. Limit ${ledger.EPISODE_LIMIT_USD:.2f}, judged at the high rate.")
    for r in ledger.table(gen, seconds):
        typer.echo(f"{'ok  ' if r['ok'] else 'OVER'}  {r['engine']:13s} {r['hours']:5.1f} h  {r['cu_low']:6.1f}-{r['cu_high']:<6.1f} units  "
                   f"${r['usd_low']:.2f}-${r['usd_high']:.2f}")


@app.command()
def approve(gate: str, words: str = typer.Option(..., help="the owner's own words"), project: str = P, production: str = D):
    """Record an owner approval for the files as they are now."""
    if gate not in gates.GATES:
        raise typer.BadParameter(f"one of {', '.join(gates.GATES)}")
    gates.approve(Project(project).production(production), gate, words)
    typer.echo(f"{gate} approved")


@app.command()
def bakeoff(step: str = typer.Argument(..., help="plan | run | compare"), engine: str = typer.Option(None),
            project: str = P, production: str = D):
    """The blind engine test. plan costs nothing; run rents a Colab GPU for one engine; compare makes A/B/C."""
    from os_core import bakeoff as bo
    from os_core import colab_bridge as cb
    pr = Project(project)
    prod = pr.production(production)
    if engine and engine not in bo.ENGINES:
        raise typer.BadParameter(f"one of {', '.join(bo.ENGINES)}")
    if step == "plan":
        total = 0.0
        for e in [engine] if engine else bo.ENGINES:
            job, src = bo.build(pr, prod, e)
            sec = sum(i["frames"] for i in job["items"]) / job["fps"]
            total += (units := cb.cu(cb.test_estimate_s(e, sec) + cb.GRACE_S))
            size = cb.pack(job, src, src.parent / "job.tar.gz").stat().st_size / 1e6
            typer.echo(f"{e:10s} {len(job['items'])} shots, {sec:.1f} s, up to {units:.1f} units, upload {size:.1f} MB")
        typer.echo(f"up to {total:.1f} units (limit {cb.TEST_CU:g}); speeds are estimates until the test runs")
    elif step == "run":
        if not engine:
            raise typer.BadParameter("choose one --engine")
        job, src = bo.build(pr, prod, engine)
        led = ledger.Ledger(ROOT / "ledger.db")
        try:
            res = cb.run(prod, job, src, src.parent / "clips", led)
        except (cb.BridgeError, ledger.OverBudget) as e:
            typer.echo(str(e))
            raise typer.Exit(1)
        write_json(prod / "reports" / f"bakeoff_{engine}.json", res)
        typer.echo(json.dumps(res, indent=1))
        if res["left"]:
            raise typer.Exit(1)
    elif step == "compare":
        for letter, rows in bo.compare(pr, prod).items():
            typer.echo(f"\n{letter}")
            _show(rows)
        typer.echo(f"\n{prod / 'render/bakeoff/blind'}")
    else:
        raise typer.BadParameter("plan, run or compare")


if __name__ == "__main__":
    app()
