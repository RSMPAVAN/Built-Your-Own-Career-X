# Handoff: real stage bodies (M9)

Branch `worktree-agent-a9cd796844c562097`, fast-forwarded to `ENCOUNTER_PODCAST` (3f3cd5b) before any work.

## Done

| Piece | Where |
|---|---|
| Mode switch `ENC_STAGE_MODE=stub\|real`. Order: runtime option → pytest (always stub, checked before `.env`) → pinned `episodes/<id>/stage_mode.json` → `ENC_STAGE_MODE` → auto (real only when ELEVENLABS_API_KEY, NITHYA_VOICE_ID and a GPU provider exist). The mode is pinned per episode, with a warn event when it is stub, so an episode never switches half way | `verticals/encounter/stages/mode.py` |
| Graph dispatch: each deterministic node calls `stages/<stage>.run(nodes, state)` in real mode. The stub bodies stay inline. Gates and the Council show `gates/<gate>.proposed.json` (options the stage wrote with real artifact paths, checked to exist), otherwise the stub A/B options | `verticals/encounter/graph.py` |
| intake: validates the brief and fills §7.2 defaults tagged `auto` with notes. `source: user` fields are never touched (C8) | `stages/intake.py` |
| resolve_guest: follows the owner's guest_type strictly; otherwise a `resolve_guest` Claude task (Researcher) with the default as a hint. Writes the G1 options | `stages/resolve_guest.py` |
| guest_look: photos come only from the owner's uploads (brief uploads, `guest/sources/`, `library/guests/<slug>/sources/`, or a Manual task). There is no scraping code. Each photo is scored on sharpness, resolution, face size, yaw and B&W. The medoid identity is computed with face_recognition, and photos at ≥ 0.6 distance are dropped. Writes front / three-quarter / refs, and the G4 options are the top fronts | `stages/guest_look.py`, `stages/faces.py` |
| voices: checks the ElevenLabs key, NITHYA_VOICE_ID and the spend cap before buying anything. The guest voice is ElevenLabs Voice Design: the description comes from the brief or a `voice_brief` Claude task, 3 previews are made (they become the G5 options; a redo note `preview B` switches), and the chosen one is saved. Optional archive timbre goes through a GPU `voice_convert` job. Per-line mp3s are cached on (voice, model, text), so a re-run is free. `assemble_dialogue` writes dialogue.wav and the stage writes timings.json. Every paid call goes through `ElevenLabsClient` and emits `cost.voice` | `stages/voices.py`, `navura_core/elevenlabs_client.py` (`design_voice`, `save_designed_voice`) |
| studio_adapter: the wardrobe library (layout below). The outfit is picked by keyword hits (grey blazer wins ties); a G6 redo note `outfit <slug>` forces another. An outfit without approved plates gets a Nano Banana Manual task with every plate prompt, and the stage waits for upload + Done. The plates are installed into `library/wardrobe/<outfit>/angles/` with sha256s, under the file lock. Writes continuity.json and studio.json | `stages/studio_adapter.py`, `stages/wardrobe.py` |
| frames: anchor frames are the approved plates. Guest plates use a GPU `composite` job through the scheduler. If it fails, the rembg cut-out + colour match + feather fallback runs (§22) with a warn event. Every guest frame is face-checked. shots.json gets the real `source_frame` | `stages/frames.py`, `stages/gpu.py` |
| shot_gen: talking shots are built from the frame plus the shot's slice of the master dialogue, as one `talking` batch at 1080p (InfiniteTalk then Real-ESRGAN in the pod job), via `wait_job` in the gpu pool. Clips are conformed to 25 fps; anything under 1080 lines gets a lanczos scale and a warn. Reactions, inserts and B-roll are push-ins; missing B-roll images become one Manual task. QA retries regenerate only the failed shots, with a new seed | `stages/shot_gen.py` |
| qa: `navura_core.media.qa` duration / black / colour drift, plus lip-sync (MediaPipe FaceLandmarker `jawOpen` if its model file exists, otherwise dlib lips), plus identity on first/mid/last frames vs `assets/locked/anchor` (the outfit's refs) and the guest set (< 0.6). Up to 3 retries. Writes 540p timecoded proxies and the G8 options | `stages/qa.py` |
| assemble: timeline → normalize_master −14 LUFS → `out/episode_16x9.mp4`, plus the 540p G9 proxy and the EDL | `stages/assemble.py` |
| package: 9:16 shorts from per-speaker clips, with the master dialogue slice as audio (the chosen slices first, ≤ 60 s). Thumbnails are 3 frame grabs. post_copy.md comes from a `post_copy` Claude task, plus the AI-label checklist | `stages/package.py` |
| release in real mode writes an honest manual checklist (`null`, not pre-ticked) and a warn event | `graph.py` |
| `GraphDriver.ready` waits for Done (approve) when a stage interrupts with `need: "approved"` (angle plates). Without this, the advance loop would spin on an uploaded-but-not-approved task | `web/api/graph_services.py` |
| New schemas `VoiceBrief`, `Timings`, `PostCopy`, `ShortCopy`; stub answers for `resolve_guest`, `voice_brief`, `post_copy` | `schemas.py`, `stub_claude.py` |

Wardrobe layout: `library/wardrobe/<outfit>/outfit.json` (optional: name, tags, anchor_refs) and `angles/<plate_id>.png`. Also `angles/approved.json` = `{approved, plates: {plate_id: sha256}, guest_boxes?}`. Plates count only while the hashes match.

**Tests:** `tests/stages/`, 37 tests. The full suite gives 301 passed (`PYTHONPATH=. .venv/bin/pytest -p no:cacheprovider`, about 70 s).
- A whole REAL episode with fakes:
  - ElevenLabs via MockTransport
  - a fake GPU worker that claims scheduler jobs
  - plates and faces made from crops of `w09.png`, copied into the tmp root (read only)
  - a fake segmenter
  - a corner-box "mouth" so lip-sync correlates
- Prerequisite stops, each with no stub output: no NITHYA_VOICE_ID, the spend cap, no GPU key, no scheduler, no plates (→ Manual task → install).
- Composite failure → rembg fallback.
- G6 redo switches the outfit.
- A QA face failure regenerates only that shot with a new seed.
- The mode switch.
- Units: intake C8, faces, composite, job manifest (the pod runner's and the bridge's parsers), wardrobe hashes, Voice Design, shorts, post copy.

No network, no spend, `.env` never read by the tests (pytest forces stub before `.env`; real-mode tests inject `env`).

## Decisions (reasons; for the lead to copy into DECISIONS.md, which this task may not edit)
- **The mode is pinned per episode.** A real episode must never fall back to stub output. Auto-stub (keys missing) is loud: a warn event and the pinned file. Pytest is always stub, so an owner's `.env` can't make tests spend.
- **Missing keys stop the stage with an error event; missing assets open a Manual task.** Secrets can't travel through a Manual task. Plates and photos are exactly what Manual tasks are for.
- **frames with no GPU key stops; frames whose GPU job ran and failed falls back to rembg.** The first case is a missing prerequisite (rule). The second is the spec's §22 fallback, and it is logged as a warn.
- **Talking items at `1080p` instead of `params.upscale`.** The bridge's `GpuItem` has no `params`, so the pod job's own `resolution == "1080p"` rule triggers Real-ESRGAN.
- **Lines are voiced with Voice Design preview A by default; the other previews are G5 options (redo note `preview X`).** This avoids paying for every line 3 times.
- **The outfit pick is a keyword rule, not a Claude task.** It is deterministic and free, and G6 lets the owner overrule it. The "nothing fits → new Nano Banana outfit" branch is left to the owner via a G6 redo.
- **Lip-sync uses dlib lips when the MediaPipe model file is absent.** No download is needed today, and MediaPipe takes over once the owner approves its `.task` file.

## Needs from owner
1. **M5:** lock Nithya's voice and put `NITHYA_VOICE_ID` in `.env`. Real voices stop until then.
2. **M4/G0:** approve the grey-blazer angle plates. Put them in `library/wardrobe/grey_blazer/angles/<plate_id>.png`, or upload them on the studio_adapter Manual task the first real episode opens (8 required: A1_wide, A2_guest_medium, A2_guest_close, A3_anchor_medium, A3_anchor_close, A3_anchor_to_camera, A4_ots_anchor, A5_ots_guest). Optionally tune `guest_boxes` in `approved.json` for the rembg fallback.
3. **M6:** `RUNPOD_API_KEY`, and the pod volume with the gpu_jobs code at `/workspace/code` (the `run_job.py` shim imports `gpu_jobs.<kind>.run` from `ENC_CODE_DIR`).
4. **Approve two one-time model downloads:**
   - rembg `u2net.onnx` (~170 MB to `~/.u2net`), on the first fallback composite;
   - optionally the MediaPipe `face_landmarker.task`, saved as `data/models/face_landmarker.task` (or `MEDIAPIPE_FACE_LANDMARKER`).
5. **To run real episodes:** set `ENC_STAGE_MODE=real` (or have all the keys). Episodes created while keys were missing stay pinned to stub; make a new episode, or delete its `stage_mode.json`.
6. **Per guest:** upload 3+ (ideally 20–40) photos when the guest_look Manual task asks. Respect site terms and note licences.

## Contract requests (status 2026-12-13, lead)
- 1 DONE: `GpuItem.params` added; stages write params into job.json.
- 2 DONE: the RunPod provider rsyncs gpu_jobs code to `/workspace/code` with each job.
- 3 open (doc only). 4 not needed: `waiting_on: "job"` maps to state running in the API sync.
- Owner skipped the close angles: REQUIRED_PLATES is now A1_wide + A2_guest_medium, first outfit teal silk saree (see DECISIONS 2026-12-13).

1. `navura_core.gpu_bridge.base.GpuItem`: add `params: dict = {}`, so `load_job` accepts manifest items with params (prompts, outscale, low_vram). Today a `params` key would raise TypeError, so the stages leave it out.
2. GPU bridge: upload `gpu_jobs/<kind>/` + `lib` + `pins.env` with each job, or confirm the volume path the shim uses (media handoff request, still open).
3. `ManualTask` interrupt payload: document the optional `need: "approved"` key (used by `GraphDriver.ready`).
4. Optional: add `"job"` to `Episode.waiting_on` (unchanged from the integration handoff).

## Open issues
- ElevenLabs Voice Design endpoints (`/v1/text-to-voice/create-previews`, `/v1/text-to-voice`) and their billing are written from memory. Confirm them at M5 against the live API (tests use a mock).
- The archive restore chain (Demucs → DeepFilterNet → VoiceFixer → AudioSR) still raises NotInstalled. The voices stage expects an already restored reference in `guest/voice/archive/`.
- Guest refs live in `episodes/<id>/guest/reference_set/`, not `library/guests/<slug>/` (no shared write yet). B&W photos are flagged, not restored. Seated refs come from frames.
- §21.2 "generate the person only, matte, composite over the static plate" is not done for talking shots; clips are used as generated. There is no contact shadow / rim light on the rembg fallback. A5 (over the guest's shoulder) can't be faked from a front photo; it is noted in the frames manifest.
- Reactions are push-ins until the M8 LivePortrait library exists. B-roll is a push-in, not the HyperFrames parallax. Close-ups don't get 2 variants yet. Shorts use a fixed `crop_x` (M10 face tracking). No music in the timeline (M7).
- Assembly, proxies and shorts run inside the graph advance (under the heavy-job lock), not as `mac_heavy` scheduler jobs.
- The cost estimates in `stages/gpu.py` (4090 $0.69/h, 25 GPU-s per video second, 240 s setup) are placeholders for the M6 cost model.
- `StagePrereqMissing` inside the API advance is retried by the scheduler (max_attempts). Each retry logs another stage.failed until the owner fixes the cause and presses Run.
