# Handoff: media agent (M4–M8 code)

Branch `worktree-agent-aab51b730853c8284`. Tests: `PYTHONPATH=. .venv/bin/pytest tests/media` → **35 passed** (full suite 75 passed, ~6 s). All fixtures are synthetic and made at test time with ffmpeg/numpy (colour bars, sine tones, a fake star watermark). No media committed. No network, GPU or paid calls.

**Worktree note:** `encounter/` was not committed on `main` when the worktrees were made, so this branch adds ONLY the media-owned paths. To work, I copied the uncommitted baseline into the worktree without committing it. Merge onto a branch that already has the `encounter/` baseline.

## Done

### `navura_core/media/`
- `ff.py`: ffmpeg/ffprobe runner (`FFmpegError` with the stderr tail), `info()` (fps, size, audio, timecode), `read_frame`, Rec.709 x264 defaults.
- `watermark.py`: `remove_watermark` / `remove_batch` (w1→w01 naming) plus a CLI: `python -m navura_core.media.watermark assets/raw/w*.png --out-dir assets/locked/anchor`. Uses a fixed bottom-right box, measured on the real refs (the ✦ is at x 2528–2623, y 1248–1343 on all nine, 2816×1536), then a mask refined to the bright mark and `cv2.inpaint` TELEA. Alpha is kept. It refuses to overwrite the source. It was tried on w1/w4 in a scratch dir: clean on the grey backdrop, a faint smudge on w4's wood texture (owner eyeball at G0).
- `color.py`: `match_to_plate` (Reinhard Lab transfer, optional masks and strength) and `mean_lab_delta`.
- `video.py`:
  - `conform_fps` to 25 fps (mci/blend/fps).
  - `review_proxy`: 540p with burned-in timecode plus a `timecode` tag. **This ffmpeg has no drawtext/freetype**, so the timecode is drawn with Pillow and overlaid from a raw RGBA pipe.
  - `finish`/`apply_lut`/`finish_filter`: lut3d, vignette, temporal grain.
  - `black_frames` (blackdetect).
  - `render_short`: 9:16 from per-speaker clips, with `crop_x` per piece until face-tracking lands in M10.
  - `still_to_clip`: push-in from a plate.
  - `write_identity_cube`.
- `audio.py`: two-pass linear loudnorm (`normalize_dialogue` −16 LUFS, `normalize_master` −14 LUFS, −1 dBTP; tests land within ±0.5 LU), `measure_loudness`, `room_tone` (brown-noise bed at a set LUFS), a shared `mic_chain()` (EQ + compressor + short reverb) and `sine_wav`.
- `timeline.py`: `plan_segments` / `assemble`. Takes `shots.json` (bare list or `{"shots": [...]}`), uses master dialogue + a looped room-tone bed, J/L cuts via `transition` + `jl_offset` (default 0.4 s) snapped to 25 fps, held first/last frames, still images as sources, an optional look filter and an EDL JSON. Runs under the heavy-job lock.
- `qa.py`: duration (talking ≤ 10 s), black frames, colour drift (mean Lab ΔE vs plate, limit 6.0, to be tuned in M6/M7), loudness and `audio_energy`. `check_lipsync` takes a pluggable `mouth_open` fn; `check_face_similarity` raises `NotInstalled` (TODO M6). `check_shot` emits `qa.passed`/`qa.failed`, and checks that cannot run show as "skipped".
- `cache.py`: `ContentCache.get_or_make` (sha256 of input bytes + canonical settings JSON; tmp write and rename, so a crash leaves no false hit).
- `heavy.py`: `heavy_job(name)`, a cross-process `fcntl.flock` at `data/heavy_job.lock` (`ENC_HEAVY_LOCK` env overrides it). Used by Demucs, Whisper and assembly.
- `cli.py`: typer `app` with `watermark`, `conform`, `proxy`, `loudnorm`, `assemble`, `qa`. **The lead should wire it as `enc media`.**
- Every helper takes an optional `log: EventLog` + `episode_id` and emits through `_log.emit` (stage.progress / qa.*).

### `navura_core/voice/`
- `archive.py`:
  - `fetch_audio` (yt-dlp → wav + info JSON).
  - `separate_vocals` (`python -m demucs -n htdemucs --two-stems vocals`).
  - `transcribe`: faster-whisper with word timings and `vad_filter`. The model is injectable; tests use a fake model. **The first real run downloads weights from Hugging Face.**
  - `trim_silence` (auto-editor; tested for real on a tiny wav).
  - The runner is injectable for tests.
- `restore.py`: the DeepFilterNet / VoiceFixer / AudioSR / Seed-VC interfaces. `denoise`, `restore`, `super_resolve` and `convert_voice` raise `NotInstalled` with the milestone and where each will run. `status()`.
- `dialogue.py`: `assemble_dialogue` processes per-line wavs:
  - one mic chain for both voices
  - seeded natural gaps, shorter for the same speaker
  - negative `gap_before` for interruptions
  - room tone and two-pass −16 LUFS
  - writes `audio/dialogue.wav` + `timings.json`

### `gpu_jobs/` (stdlib only; runs on the pod and on Kaggle)
- `lib/manifest.py`: the §10 schema `{shot_id, kind, inputs[], out_name, resolution, seed, params?}`. It checks: kinds, resolution, relative inputs only, no duplicate outputs, one resolution per job.
- `lib/runner.py`: loops items with per-item retries and writes the output to a tmp name, then renames it. `results.json` is rewritten atomically after each item (status, seconds, attempts, seed, versions). One `PROGRESS {json}` stdout line per item, for `gpu.progress` events. **Resume:** a re-run skips items that are done, including outputs that exist but are missing from results after a lost session.
- `lib/backends.py`: `fake` (deterministic bytes), `dry-run` (writes the exact command plan as JSON) and `real` (runs the plan in a tmp work dir).
- `talking_shot/commands.py`: the InfiniteTalk `generate_infinitetalk.py` command (720p on a 4090, 480p + `--num_persistent_param_in_dit 0` low-VRAM on Kaggle), then Real-ESRGAN video x1.5 with no `--face_enhance`.
- `composite/commands.py` + `qwen_edit.py`: Qwen-Image-Edit through diffusers.
- `voice_convert/commands.py`: AudioSR on the reference, then Seed-VC `inference.py`.
- Each kind has `run.py`: `python -m gpu_jobs.<kind>.run --job <dir>/job.json --backend fake|dry-run|real`.
- `pins.env`: every commit / HF revision / image digest is `TODO_CONFIRM_M6`. `lib/pins.py` lists the ones not yet confirmed.
- `lib/setup_common.sh` + `<kind>/setup_pod.sh`: install only into `$ENC_VOLUME` (/workspace), idempotent with markers, and **refuse unpinned refs** (`ALLOW_UNPINNED=1` to override).
- `lib/kaggle.py`: generates `<kind>/kaggle/kernel-metadata.json` (private, enable_gpu, enable_internet, 2 dataset_sources) + a notebook. Not pushed.
- `gpu_jobs/.gitignore`: job folders and `out/` are never committed.

### `render/compositions/`
- `lower_third.html` (transparent overlay, 6 s, name/role/colour variables) and `title.html` (4 s, show/episode variables).
- `npm run check` (DO_NOT_TRACK=1) passes: 0 errors, contrast 5/5. The only warnings are `composition_unmounted`, because `index.html` is not media-owned.

## Needs from owner
- **M4:**
  - Run `python -m navura_core.media.watermark assets/raw/w*.png --out-dir assets/locked/anchor`.
  - Eyeball the corner of each output, especially w4/w5 on the wood table.
  - Approve, then hash the outputs into CONSTRAINTS.md.
- **M6:**
  - Confirm every `TODO_CONFIRM_M6` in `gpu_jobs/pins.env` (InfiniteTalk/Wan2GP/Real-ESRGAN/Seed-VC commits, HF revisions, RunPod image digest, diffusers and AudioSR versions).
  - Verify the command flags against those commits; they were written from the repos' READMEs as I remember them, not fetched.
- **M6:** decide the InfiniteTalk script vs the Wan2GP runtime.
- **M6:** a Kaggle username and the two datasets per kind (`encounter-weights-<kind>`, `encounter-job-<kind>`).
- **M5:** the first faster-whisper and Demucs runs download model weights (HF / Demucs CDN). Approve those downloads.
- **M7:** a real room-tone recording, if wanted. The synthetic brown-noise bed is a placeholder.

## Contract requests (lead)
- Wire `navura_core.media.cli:app` into `cli.py` as `enc media`.
- Mount `compositions/lower_third.html` and `compositions/title.html` from `render/index.html` (host ids `lower-third` / `title`), or mount them per episode render.
- Backend gpu_bridge:
  - upload `gpu_jobs/<kind>/` + `gpu_jobs/lib` + `pins.env` with each job
  - for Kaggle, put a `code/gpu_jobs` copy inside the job dataset
  - parse `PROGRESS {json}` lines into `gpu.progress` events
  - read `results.json`
  - replace `KAGGLE_USERNAME` in kernel-metadata before `kernels push`
- `shots.json`: the timeline reads the optional fields `clip` and `jl_offset` per shot, otherwise it uses `clips/<id>.mp4`. Consider adding `jl_offset` to the §7.4 schema.

## New dependencies
- None installed.
- Later, by milestone (already allowed in DEPENDENCIES.md): DeepFilterNet, VoiceFixer (M5); AudioSR, Seed-VC, InfiniteTalk/Wan2GP, Qwen-Image-Edit (diffusers), Real-ESRGAN, all in the RunPod image (M6).
- **Ask:** a face-landmark / face-ID model for QA lip-sync and face similarity: InsightFace (named in §8 stage 13) or MediaPipe FaceMesh. It is not in DEPENDENCIES.md yet.

## Open issues
- The ffmpeg build lacks `drawtext`, `subtitles` and `ass`. The timecode is drawn with Pillow instead. Fine for proxies, but no ffmpeg text anywhere else.
- The timeline does not yet place music (cold open / transitions / outro only, §21.4). Add an optional music track list in M7.
- `render_short` crops at a fixed `crop_x`. Face-tracking comes with the M10 openshorts bake-off.
- The colour-drift limit (ΔE 6.0) and the mic-chain values are first guesses. Tune them on real M6/M7 shots and an ear test.
- LivePortrait reaction library (M8): not started. Its runner would reuse `gpu_jobs/lib` (Mac/MPS), but it is not installed.
- I did not take HyperFrames snapshots of the new compositions, because they are unmounted. Look at them once they are mounted.
