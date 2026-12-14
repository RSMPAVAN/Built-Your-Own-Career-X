"""Stage 8, voices (spec §8 stage 8, §21.4): script -> per-line audio, dialogue.wav, timings.json.

- Nithya: her locked ElevenLabs voice (`NITHYA_VOICE_ID`). Missing -> the stage stops and asks the
  owner to lock the voice (M5, gate G5). Never a stand-in voice.
- Guest with no recordings: ElevenLabs Voice Design from the Voice Director's description
  (brief `guest_voice_notes` when the owner gave it, else a `voice_brief` Claude task). Three previews
  are kept in `guest/voice/previews/` and become the G5 options; lines use preview A unless a G5
  redo note names another ("preview B").
- Guest with archive recordings (a restored timbre reference in `guest/voice/archive/*.wav`): each
  line is spoken clean by the designed voice, then converted to the guest's timbre by the GPU
  `voice_convert` job (Seed-VC) through the scheduler. The restore chain (Demucs, DeepFilterNet,
  VoiceFixer, AudioSR) that makes the reference is `navura_core.voice` (M5).
- Every paid call goes through `ElevenLabsClient` (credits check, queue, `cost.voice`); the daily
  spend cap is checked before any characters are bought. Per-line files are cached on
  (voice, model, text), so a re-run after a crash spends nothing twice.
- Dialogue: `navura_core.voice.dialogue.assemble_dialogue` (one mic chain, natural gaps, room tone,
  -16 LUFS) -> `audio/dialogue.wav` + `audio/timings.json`.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from pathlib import Path

from navura_core.contract import GateOption
from navura_core.voice.dialogue import assemble_dialogue
from navura_core.voice.speech_profile import add_breaks, delivery, fit_pace, spoken_words
from verticals.encounter import schemas as s
from verticals.encounter.stages import gpu
from verticals.encounter.stages.consent import ensure_consent
from verticals.encounter.stages.speech import PROFILE, ensure_speech_profile
from verticals.encounter.stages.common import (AUDIO_EXT, deps, edir, options_key, prereq, read_json,
                                               write_gate_options, write_json)

MODEL = "eleven_multilingual_v2"
CLEAN_WPM = 165.0  # designed clean voices at speed 1.0, pauses included (measured 2026-12-14: 151-218, median ~165)


def _sha(*parts: str) -> str:
    return hashlib.sha256("\x00".join(parts).encode()).hexdigest()[:16]


def _require(n, state, ev_problem: tuple[str, str] | None) -> None:
    if ev_problem:
        with n.step(state, "voices") as ev:
            raise prereq(ev, *ev_problem)


def check_prereqs(n, state, chars: int) -> None:
    d = deps(n.rt)
    env = d.env
    if not env.get("ELEVENLABS_API_KEY"):
        _require(n, state, ("ELEVENLABS_API_KEY is not set", "add the ElevenLabs key to .env and press Run"))
    if not env.get("NITHYA_VOICE_ID"):
        _require(n, state, ("NITHYA_VOICE_ID is not set: Nithya's voice is not locked yet",
                            "lock Nithya's voice at M5 (gate G5), put NITHYA_VOICE_ID in .env, then press Run"))
    est = chars * getattr(d.eleven, "usd_per_char", 0.0)
    led = d.ledger
    if led.spend_today() + est > led.cap_usd:
        _require(n, state, (f"daily spend cap ${led.cap_usd:.2f} would be passed (spent ${led.spend_today():.2f}, "
                            f"voices need about ${est:.2f})",
                            "press Run again tomorrow (IST) or raise SPEND_CAP_USD_PER_DAY in .env"))


def preview_choice(note: str | None) -> str:
    m = re.search(r"preview\s+([A-C])\b", note or "", re.I)
    return m.group(1).upper() if m else "A"


def design_text(script: s.Script) -> str:
    text = " ".join(ln.text for ln in script.lines if ln.speaker == "guest")
    text = text or " ".join(ln.text for ln in script.lines)
    while len(text) < 100:
        text = (text + " " + text).strip() if text else "Hello, and thank you for having me here today."
    return text[:1000].rsplit(" ", 1)[0] if len(text) > 1000 else text


def guest_voice(n, state, script: s.Script, brief) -> dict:
    """Design (once) the guest voice; returns voice.json content. Idempotent on the description."""
    root = n.rt.root
    vdir = edir(n.rt, state.episode_id) / "guest" / "voice"
    vfile = vdir / "voice.json"
    choice = preview_choice(state.notes_from_user.get("voices"))
    if brief.guest_voice_notes.value and brief.guest_voice_notes.source == "user":
        desc = str(brief.guest_voice_notes.value)
    else:
        vb = n.ask(state, "voices", "voice_brief", "voice-director", s.VoiceBrief,
                   "Describe the guest's voice for ElevenLabs Voice Design: age in the chosen life period, era, "
                   "region and accent, pace, personality (§8 stage 8, §21.3 one age per episode).",
                   {"guest_name": brief.guest_name.value, "script_path": state.artifacts.get("script"),
                    "guest_plan_path": state.artifacts.get("guest_plan")})
        desc = vb.description
    v = read_json(vfile, {}) or {}
    if v.get("description") != desc or not v.get("previews"):
        previews = deps(n.rt).eleven.design_voice(desc, design_text(script), episode_id=state.episode_id)
        if not previews:
            raise RuntimeError("ElevenLabs Voice Design returned no previews")
        saved = {}
        for i, p in enumerate(previews[:3]):
            oid = chr(65 + i)
            f = vdir / "previews" / f"{oid}.mp3"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(base64.b64decode(p.get("audio_base_64") or b""))
            saved[oid] = {"generated_voice_id": p["generated_voice_id"], "audio": str(f.relative_to(root))}
        v = {"description": desc, "previews": saved, "saved": {}}
        write_json(vfile, v)
    if choice not in v["previews"]:
        choice = "A"
    if choice not in v.get("saved", {}):
        vid = deps(n.rt).eleven.save_designed_voice(f"Encounter guest {brief.guest_name.value} ({choice})", desc,
                                                    v["previews"][choice]["generated_voice_id"])
        v.setdefault("saved", {})[choice] = vid
        write_json(vfile, v)
    v["chosen"] = choice
    v["guest_voice_id"] = v["saved"][choice]
    return v


def tts_line(n, state, voice_id: str, line: s.ScriptLine, out_dir: Path, deliv: dict | None = None) -> Path:
    """One line -> mp3 (cached on voice, model, text and delivery). `deliv` (archive guests): the
    speech profile's ElevenLabs speed + break tags, so the clean take already has their pace."""
    out = out_dir / f"{line.id}.mp3"
    side = out_dir / f"{line.id}.json"
    text = add_breaks(line.text, deliv) if deliv else line.text
    key = _sha(voice_id, MODEL, text, json.dumps(deliv or {}, sort_keys=True))
    if out.exists() and (read_json(side, {}) or {}).get("key") == key:
        return out  # cached: no second charge
    deps(n.rt).eleven.tts(voice_id, text, out, episode_id=state.episode_id, model_id=MODEL,
                          voice_settings={"speed": deliv["speed"]} if deliv else None)
    write_json(side, {"key": key, "voice_id": voice_id, "model": MODEL, "chars": len(text), "delivery": deliv})
    return out


def run(n, state: s.EpisodeState) -> dict:
    ensure_consent(n, state, "voice")  # a living guest's voice needs their approval (2026-12-15)
    script = s.Script.model_validate(n.load(state, "script"))
    brief = n.brief(state)
    chars = sum(len(ln.text) for ln in script.lines)
    check_prereqs(n, state, chars)
    env = deps(n.rt).env
    root, eid = n.rt.root, state.episode_id
    ed = edir(n.rt, eid)
    archive = sorted(p for p in (ed / "guest" / "voice" / "archive").glob("*") if p.suffix.lower() in AUDIO_EXT) \
        if (ed / "guest" / "voice" / "archive").is_dir() else []
    has_guest = any(ln.speaker == "guest" for ln in script.lines)
    if archive and has_guest:
        gpu.check_gpu(n, state, "voices")
    v = guest_voice(n, state, script, brief) if has_guest else {"guest_voice_id": None}
    # archive guest: speak and pace the lines the way they really spoke (speech profile)
    prof = ensure_speech_profile(ed, str(brief.guest_name.value or "guest")) if archive and has_guest else None
    deliv = delivery(prof, CLEAN_WPM) if prof else None
    lines_dir = ed / "audio" / "lines"
    files: dict[str, Path] = {}
    for ln in script.lines:
        guest = ln.speaker != "anchor"
        vid = env["NITHYA_VOICE_ID"] if not guest else v["guest_voice_id"]
        files[ln.id] = tts_line(n, state, vid, ln, lines_dir, deliv if guest else None)
    converted = False
    if archive and has_guest:  # generate clean, then convert to the guest's timbre (Seed-VC on the GPU)
        ref = archive[0]
        items = [gpu.Item(ln.id, "voice_convert", [files[ln.id], ref], f"{ln.id}.wav", "audio")
                 for ln in script.lines if ln.speaker == "guest"]
        job_id = f"{eid}-vc-r{n.rev(state, 'voices')}"
        dest = f"episodes/{eid}/audio/converted"
        job = gpu.run(n, state, stage="voices", job_id=job_id, items=items, dest=dest,
                      key=f"{eid}/voices/voice_convert/r{n.rev(state, 'voices')}", est=gpu.estimate_usd(items))
        if job.status == "failed":
            with n.step(state, "voices") as ev:
                raise prereq(ev, f"voice conversion failed on every GPU provider ({(job.error or '')[:120]})",
                             "check the GPU job log on the System page; or pick the Voice Design voice at G5 "
                             "(§22 fallback) by redoing voices with the note 'no archive'")
        outs = gpu.outputs(root, job, dest)
        text = {ln.id: ln.text for ln in script.lines}
        for it in items:
            if it.out_name in outs:
                files[it.shot_id] = outs[it.out_name]
                if prof:  # nudge toward their measured pace (at most ±12 %, pitch kept)
                    paced = outs[it.out_name].with_name(f"{it.shot_id}_paced.wav")
                    fit_pace(outs[it.out_name], paced, words=spoken_words(text[it.shot_id]), target_wpm=prof.wpm)
                    files[it.shot_id] = paced
        converted = True
    with n.step(state, "voices") as ev:
        audio_dir = ed / "audio"
        wav, tims = assemble_dialogue([{"id": ln.id, "speaker": ln.speaker, "wav": str(files[ln.id])}
                                       for ln in script.lines], audio_dir, seed=0)
        total = max(t.end for t in tims)
        voice = {"anchor_voice_id": env["NITHYA_VOICE_ID"], "guest_voice_id": v.get("guest_voice_id"),
                 "guest_voice_chosen": v.get("chosen"), "description": v.get("description"),
                 "previews": v.get("previews", {}), "archive_reference": str(archive[0].relative_to(root)) if archive else None,
                 "converted": converted, "model": MODEL, "stub": False,
                 "speech_profile": PROFILE if prof else None, "delivery": deliv,
                 "lines": {k: str(p.relative_to(root)) for k, p in files.items()}}
        vrel = n.write(ev, n.epath(state, "guest/voice/voice.json"), {**(read_json(ed / "guest/voice/voice.json", {}) or {}),
                                                                      **voice}, "script-editor")
        timings = s.Timings(lines=[{"line_id": t.line_id, "speaker": t.speaker, "start": t.start, "end": t.end}
                                   for t in tims], total=round(total, 3), dialogue=n.rt.rel(wav))
        trel = n.write(ev, n.epath(state, "audio/timings.json"), timings, "shot_plan", "Timings")
        ev.artifacts.append(n.rt.rel(wav))
        opts = [GateOption(option_id="A", summary=f"Guest voice {v.get('chosen') or 'n/a'} in the full dialogue "
                                                  f"({total:.0f} s)", artifact_paths=[n.rt.rel(wav), vrel])]
        for oid, p in sorted((v.get("previews") or {}).items()):
            if oid != v.get("chosen") and len(opts) < 3:
                opts.append(GateOption(option_id=oid, summary=f"Re-voice the guest with preview {oid} "
                                                              f"(redo voices with the note 'preview {oid}')",
                                       artifact_paths=[p["audio"]]))
        if len(opts) < 2:
            opts.append(GateOption(option_id="B", summary="Redo the voices with a note (pace, accent, age)",
                                   artifact_paths=[n.rt.rel(wav)]))
        o = write_gate_options(n, ev, state, "g5_guest_voice", opts)
        ev.summary = f"Voices: {len(script.lines)} lines, {total:.1f} s dialogue" + (", archive timbre" if converted else "")
    return {"stage": "voices", "artifacts": {**state.artifacts, "voice": vrel, "timings": trel,
                                             "dialogue": n.rt.rel(wav), options_key("g5_guest_voice"): o}}
