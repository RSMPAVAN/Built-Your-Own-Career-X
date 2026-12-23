# HANDOVER.md — The Encounter

Read at the start of every session; update at the end.

## AI_VIDEO_OS (2026-12-23): the owner's new design, built in `~/navura/AI_VIDEO_OS`
- Design: `AI_VIDEO_OS/docs/DESIGN.md` (copy of the owner's PROJECT_B file). Status and deviations: `AI_VIDEO_OS/README.md`.
- M1 (assets, cost gate, style decoder, doctor) and M2 (stems, shot plan, 24 fps $0 animatic) are built and tested; no GPU or voice spend.
- 16:9 only and quality first (owner). Owner approval still needed: install the Colab command line, Colab sign-in, the Colab "deepfakes" rule, the animatic itself; three reference videos for the style sheet.
- Later on 2026-12-23: owner approved the 92 s animatic. M3 code built (`os_core/colab_bridge.py`, `os_core/bakeoff.py`, `colab/`), tested only against a fake Colab. Test scene: s015-s022 (30 s), up to 28.7 of 30 units. Next: owner decides the content rule, OKs the Colab CLI (googlecolab/google-colab-cli, Python 3.12+, was removed 2026-12-12) and signs in; then `./navura bakeoff run --engine liveact`.
- `encounter/` code is unchanged; the new OS only copies assets from it.

## Last session (2026-12-12): Phase 1 setup + M0
- A3 installs done (Homebrew, `.venv` Python 3.11 with every A3 package, pnpm, Lighthouse, Playwright Chromium).
- M0 scaffold: layout §3, 15 governance files, `enc` CLI (`doctor`; later commands stubbed with their milestone), 36 tests green.
- A4 installed at project scope, each pinned (DEPENDENCIES.md, `skills-lock.json`, `.mcp.json`) and in its own commit (DIFFS.md):
  superpowers plugin; 43 skills from 14 packs; HyperFrames CLI + `render/`; MCPs context7, playwright, shadcn; 20 agent templates in `verticals/encounter/agents/templates/` (moved to `.claude/agents/` in M3).
- Telemetry off: `DO_NOT_TRACK`, `IMPECCABLE_NO_TELEMETRY`, `HYPERFRAMES_NO_TELEMETRY` in `.claude/settings.json`.

## Notes for M1–M3
- Packs were installed selectively (one job per §6.1/§19.3); left-out skills are listed in DECISIONS.md. Add more with `npx skills add <repo>@<sha> --skill <name> -a claude-code --copy -y`.
- `taste` (design-taste-frontend) targets marketing sites; §20.1 wins (app UI, no hero sections).
- llm-council runs 5 advisors by default; M3 adapts it to §19.2 (3 advisors + CEO chairman).
- Agent Reach: skill only; its CLI (stealth browser, copies Chrome logins) needs owner approval before install.
- last30days: no browser cookies or ScrapeCreators sign-up without the owner (C1).
- Do not use skill-creator's `improve_description.py` (needs ANTHROPIC_API_KEY; CLAUDE.md forbids LLM keys).
- Phase 1 also done: `.claude/settings.json` allow/ask/deny, `scripts/build_loop.sh <phase>`.

## Waiting on the owner
- Approve the 3 project MCP servers when Claude Code asks at the next session start.
- Nithya voice files (`nithya_voice_ref.mp4`, `nithya_voice_ref_trim.wav`) → `assets/locked/voice/` before M5; Sheets web app (M2).
- `.env` / `.env.example`: remove `COLAB_*` and `ENC_*` lines, `GPU_PROVIDER_ORDER=runpod,kaggle`.

## GPU providers (2026-12-12)
- Google Colab removed (owner). GPU order: RunPod first, Kaggle free fallback. Possible third provider: Modal free Starter plan; owner to decide.
- Work branch renamed to `ENCOUNTER_PODCAST` (owner) and pushed; the old remote branch is left as it was.

## Next: Phase 2 / M1
Plan: `docs/plans/m1-frontend.md` (brand tokens sampled from the logo). Start at step 1 (scaffold `web/app`).
- No website login (owner, 2026-12-12): no password, sessions or `enc auth`; localhost only + same-origin check (§14.5).

## Parallel build (2026-12-12)
- Merged on ENCOUNTER_PODCAST: M2 backend, M3 graph + 25 agents + 16 stage skills, M4–M8 media/GPU-job code; one `enc` CLI; 251 tests pass.
- Running: frontend (M1, `web/app`), integration (backend ↔ LangGraph, end-to-end test, live `enc web` check).
- Owner needs collected from `docs/handoff/{media,backend,agents}.md`.

## All code merged (2026-12-12)
- M1 website, M2 backend, M3 graph, integration and M4–M8 media code are on ENCOUNTER_PODCAST. 264 Python + 75 website tests pass; `enc web` serves the built site on 127.0.0.1:8787.
- Run it: `cd web/app && pnpm build` then `enc web`, or `pnpm dev` for the mock site. Screenshots: `tests/e2e/screenshots/`.
- Owner: Sheets off, no launchd, M5 downloads approved. Next owner step: gate G-UI (approve the look).
- Open: `enc claude done` and the server both resume the graph: complete tasks via the API while `enc web` runs. Heavy stage work should use `wait_job` jobs. Face model for QA not chosen yet (owner asked about using the anchor refs).

## Session 2026-12-13: M9 merged, G0 done, contract requests closed
- M9 real stage bodies merged (behind `ENC_STAGE_MODE`, pinned per episode). G-UI approved by the owner.
- G0: owner made the plates in the **teal silk saree** and skipped the close and over-the-shoulder angles; the owner delegated the pick. Plates in `library/wardrobe/teal_silk_saree/angles/` (A1_wide = wide v1, A2_guest_medium = guest v1, mic, mug, window), Git LFS, hashes in `approved.json`. Gemini's corner mark removed by cropping to 2400x1350. Review copies: `data/review/angles_m4/`.
- Code: REQUIRED_PLATES = A1_wide + A2_guest_medium, missing angles fall back to the wide; default outfit teal silk saree; `GpuItem.params`; RunPod ships gpu_jobs code to `/workspace/code`; Manual tasks can be cancelled (`enc manual list|cancel`), 11 grey-blazer tasks cancelled; `gpu_jobs` added to the installed packages (the `enc` CLI could not import the graph before).
- Tests: 304 Python, 75 website; typecheck and build clean.
- Watch on the first real episode: the wide's guest-side mic arm sits in front of the guest chair, and both guest plates show the chair back slightly toward camera.

## Waiting on the owner (2026-12-13)
1. Studio plate: replace the locked `assets/locked/studio/plate_master.png` (still has the mark) with `data/review/angles_m4/studio_empty_wide.png` or `data/review/studio_m4/plate_master_v4.png`.
2. Nithya voice files → `assets/locked/voice/`, then M5 Voice Design → `NITHYA_VOICE_ID` in `.env`.
3. Transparent logo PNG → `assets/raw/`.
4. `.env`: `SHEETS_LOG_ENABLED=false`, delete `ENC_*` and `COLAB_*` lines, `GPU_PROVIDER_ORDER=runpod,kaggle` (RunPod key, volume and Kaggle token already pass enc doctor).
5. OK for downloads: rembg u2net (~170 MB), optionally MediaPipe `face_landmarker.task`.

## Next (no owner input needed)
- At M5: confirm the ElevenLabs Voice Design endpoints against the live docs. At M6: check the composite and voice_convert pod setup scripts against their repos like talking_shot.

## Image requests (2026-12-13, later)
- One Manual task card per picture; references numbered with "Download all" (zip); any file names; the system crops Gemini's mark, checks Nithya's face, picks the best version; "Use this one" overrules and reinstalls the plate. Plates use global keys `plate:<outfit>:<plate_id>`; B-roll asks one card per shot.
- New API: `POST /api/manual-tasks/{id}/pick`, `GET /api/manual-tasks/{id}/references.zip`, `GET /api/files/{path}`. GraphRuntime now creates every registered table on start (the Manual tasks table could be missing on a fresh API start).
- Tests: 315 Python, 78 website; typecheck and build clean.

## Session 2026-12-13 (evening): M5 started, G5 done
- Pushed the image-requests work (4f8b0a8). `episodes/20261212-a-p-j-abdul-kalam/` is a stub test run, left untracked.
- Voice Design moved to `POST /v1/text-to-voice/design` (live docs); client takes `model_id` + `options` (v3 reference audio, prompt_strength).
- G5: round 1 rejected ("childish, too fast"); round 2 (mature, slow, polished English) → owner locked **d3**, voice ID `KI38n00DL4kJiNTYx0dh` (CONSTRAINTS.md, DECISIONS.md). Script: `scripts/m5_nithya_voice_candidates.py`; files in `data/review/voice_m5/`.
- 3 English test lines: `data/review/voice_m5/test_lines/` (awaiting owner listen). ElevenLabs used ~980 credits today (39,022 left).
- Note: Nithya speaks ~120 wpm, not the spec's 150 wpm assumption; the script stage's length target (~150 wpm × duration) will overshoot for her lines. Fix at the dialogue step (measure, then set a per-speaker wpm).
- Claude cannot write `.env` or `assets/locked/` (deny rules): owner adds `NITHYA_VOICE_ID=KI38n00DL4kJiNTYx0dh` to `.env`.

## Next (M5 remaining)
1. ~~60 s dialogue~~ done: `scripts/m5_dialogue_test.py` → `data/review/voice_m5/dialogue/dialogue.wav` (64.7 s, −16.6 LUFS, −1.0 dBTP, 13 lines, 2 overlaps); fictional test guest voice (station master), not a locked asset. Owner said the test lines are good. ElevenLabs left: 38,288.
2. Archive chain done end to end (`scripts/m5_archive_chain.py`, Gandhi 1931, public domain): Mac (Demucs → DeepFilterNet → VoiceFixer → 30 s ref) + RunPod L4 (AudioSR → Seed-VC), 405 s, $0.078. Listen: `data/review/voice_m5/archive/listen/`. Volume now holds the Seed-VC + AudioSR venvs (later voice jobs skip setup).
   - Real-run fixes: REST v2 pod shapes; rsync + ffmpeg installed per pod; rsync without chown (network volume); SSH re-read after resume; pod never leaks on submit failure; setup runs when /workspace exists (SSH sessions lack RUNPOD_* env); runner uses an absolute job dir; matplotlib added to both venvs; failed polls show out/results.json.
   - Seed-VC outputs 22.05 kHz; the dialogue mix resamples. Consider the 44.1 kHz Seed-VC model at M6.
3. **M5 done** (owner: archive result close). Next milestone: M6 talking-shot test (10 s Nithya line from the A3 close plate, 720p on RunPod, cost model to MODELS.md). Note: A3 close plate was skipped at G0, so M6 uses A1_wide/A2 or needs a close plate request.

## ON HOLD (2026-12-14, owner): podcast room redesign + close-ups
Owner is changing the podcast room and wants close-up plates. Hold all video work until the owner is back.
- Done since last note: Gandhi 60 s conversation (`data/review/gandhi_conv/conversation.wav`), **owner: amazing** (DECISIONS). Script: `scripts/m6b_gandhi_dialogue.py`.
- M6: InfiniteTalk + Wan2.1 weights (~94 GB) are installed on the 200 GB volume. Run 1 failed on unpinned diffusers (needs torch >= 2.6); pins added (`IT_DIFFUSERS=0.33.1`, transformers 4.51.3, accelerate 1.6.0, xfuser 0.4.1, marker `venv_infinitetalk_pins_v1`). Run 2 was stopped by us mid pin-install (room changing): the marker is not set, so the next run reinstalls the pins. No pod running.
- After the new room: re-lock plates at G0 (including close-ups), redo the crop in `scripts/m6_talking_test.py` / `m6_composite.py` (crop box and ROI are for the old A1_wide), then M6 shot, then the 1-minute Gandhi video.
- Open Manual task `guest:gandhi-1931:A2_guest_medium` uses the OLD guest plate: cancel or re-ask with the new plate.
- `enc web` was started on 127.0.0.1:8787 (background); fine to leave or stop.
- RunPod balance was ~$24 after the owner's $15 top-up; volume 200 GB = $14/month.

## 2026-12-14 late: guest speech profile (audio only; the room/video hold still applies)
- New: navura_core/voice/speech_profile.py and verticals/encounter/stages/speech.py. Wired into graph script/script_qa, checks.guest_speech, and voices (delivery + fit_pace). Tests in tests/media/test_speech_profile.py; full suite 325 passed. Pushed 17f96de.
- Gandhi v2 audio: data/review/gandhi_conv_v2/conversation.wav (90 s; GPU $0.23). Waiting on the owner's verdict. If approved, the 1-min video plan needs the script trimmed to ~60 s at the slower pace.
- All pods stopped (EXITED). The room redesign hold continues for video work.
- Owner on v2 (2026-12-14): "good for now". Owner is collecting more opinions. HOLD everything until the owner sends the new room/close-up images; nothing is running.

## 2026-12-15: living-guest consent gate
- Owner asked for Mahesh Babu audio (a living actor). Declined: no clone of a living person without their approval. Built the consent gate the owner described instead. It is the only route to a living guest.
- Files: navura_core/consent.py, verticals/encounter/stages/consent.py, contract ConsentStatus/ConsentCheck, ManualTask kind "consent", consent card on the Manual tasks page. Tests: tests/backend/test_consent.py, plus test_living_guest_needs_approval_email. Backend 331 passed, frontend 80 passed.
- Old episodes get a guest_status Claude task the first time they reach voices or guest_look (the guard is lazy).
- Hold for images still applies.

## 2026-12-15: fictional actor tests (owner: "good")
- English: data/review/fictional_actor/conversation.wav (74 s). Telugu: data/review/fictional_actor_te/conversation.wav (91 s, eleven_v4). Both use the designed voice of a fictional actor (Arjun Varma, film "Kondapalli").
- Open: the voices stage MODEL is eleven_multilingual_v2, which has no Telugu. Telugu episodes need a language → model switch (v4: no speed, no SSML breaks). Not done yet.
- HOLD: waiting for the owner's room and close-up images. Nothing is running; pods are stopped.

## 2026-12-17 — spend-cap overrun (fixed)
- Gandhi 1-min video: InfiniteTalk job on an A100 80GB ($2.09/h) went silent after "talking_shot volume ready" and ran to the 5 h timeout: $10.45, day total $12.86 against the $6 cap. No video produced. All pods EXITED (checked via RunPod API).
- Cause: the bridge counted only finished jobs against the cap; a running pod's cost was invisible until it stopped. Fix: cap check adds the running pod's elapsed cost; new stall guard (no new progress line for 1 h → stop the pod). Tests added in tests/backend/test_cost_gpu.py.
- Open: why InfiniteTalk hung (log on the network volume, gpu_jobs/gandhi-video-v2-talking). Frames picked: data/review/gandhi_video_v2/frames/picks.json (s7 both).
- InfiniteTalk speed fixed with the lightx2v 4-step LoRA (owner OK): 480p, ~25 s/step, ~1.7 min per 81-frame chunk on an A100; model load ~11 min. The 14 s test made Nithya's raw clip, then Real-ESRGAN failed ("Numpy is not available": torch 2.1.2 vs NumPy 2). Fixed: numpy pinned in the realesrgan venv (marker realesrgan_numpy_v1); a failing later step now keeps earlier media as <shot>.partial.*. Day spend $14.20 of $14.50 (owner-raised). Next (after IST midnight): rerun `TEST=1 python scripts/m7_gandhi_video.py gpu`, then `TEST=1 ... assemble`; then scripts/m7_two_shot.py.

## 2026-12-18 (later) — M7 realism v3 tests
- Owner picked LongCat-Video-Avatar 1.6 (C2: gaze-first prompt) over InfiniteTalk 480p (A) and 720p (B). Kind `avatar` (gpu_jobs/avatar_longcat), H100 80GB pod `encounter-gpu-lc`, ~10 min per 6 s shot incl. model load; install done on the Montreal volume (now 360 GB).
- Owner notes on C2: make it more real; fewer hand gestures (age-true). Fix in `m7_gandhi_v3.py singles`: calm start frame (gandhi_medium_listen), prompts `gandhi_lc2` / `nithya_lc`. Outputs single_gandhi.mp4 (face worst 0.602, one frame), single_nithya.mp4 (0.463; turns toward camera ~1 s).
- Camera look in the composite: rembg person matte → lens depth of field, tamed neon, film tone; living window laid over the generated frame when the crop covers the window.
- Frames: Qwen-Image-Lightning 8-step LoRA is the default (25 s/frame, faces closer). Picks: anchor_blazer(_ltn), gandhi_medium_gesture / _listen, two_shot_s42.
- InfiniteTalk 720p OOMs on a 48 GB A40 (auto low-VRAM now < 60 GB at 720p).
- Spend 2026-12-18: $12.60 of $14.50. Full minute (~$8) waits for a cap raise or the IST reset. Next: full-minute build on LongCat (cut lines, listening cutaways, two-shot opener, J/L cuts, look, QA).
- 2026-12-18 12:00Z: 30 s multi-shot cut done: data/review/gandhi_video_v3/gandhi_30s_v3.mp4 (32.4 s; per-shot face check Gandhi worst 0.600, Nithya 0.494; whole-video qa() wrongly checks each person on every shot: fix to per-shot spans).
- Owner has no RunPod money for ~a week (balance $0.50). On the owner's choice, BOTH network volumes (lzc1f2rgu4 Montreal, a82ref8spi EU-RO-1) and all stopped pods were deleted: spend is $0/h. Next GPU run: create a new volume, pass VOLUME_ID, first setup re-downloads weights (~30 min GPU). Scripts still default to lzc1f2rgu4.
- Lost time today: A100 stock wait, Mac slept (caffeinate expired); two LongCat OOMs on 2x A40; a hung rsync (now timeouts).

## 2026-12-18 (end) — audit fixes, no GPU spend
- Free re-cut gandhi_clip_v3.mp4 (17.9 s, person on screen throughout, one look, 48 kHz audio) is the template for the next cut.
- Folder fix: the owner's library is the source. `scripts/m7_assets.py` cuts assets/locked/studio/"Cinematic Podcast Studio Camera Angles-3.png" into 9 named plates in data/library/studio_angles/ (manifest.json: shot_map, anchor w08–w10 blazer, w01–w02 saree). `FRAMES=v4 python scripts/m7_frames_v3.py` makes the next frames from those plates (n_/g_ close talk/listen, two_shot, wide).
- Audio: Nithya re-voiced with an Indian-accent design (voice r6HevqV7rc2elixTZ1bS, preview 3, pitch 245 Hz ≈ v2's 246 Hz). data/review/gandhi_conv_v3/conversation.wav (89.5 s); previews 1–3 beside it. My echo metrics did NOT show it drier than v2: owner must listen and confirm before the next video.
- GPU bridge: `keep_awake()` runs `caffeinate -i -w <pid>` for every GPU job on macOS (ENC_NO_CAFFEINATE=1 to skip).
- Scripts: no default VOLUME_ID (both volumes are gone); m7_gandhi_v3 exits with a clear message.
- QA stage: new `speaker_visible` check, a talking shot fails if its angle doesn't show the speaker. Assemble stage already muxes the 48 kHz master (aresample 48000, aac 192k); the 16 kHz cut in shot_gen is model input only.
- Next when money is added: create a volume, `setup`, FRAMES=v4 frames (~$0.40), LongCat shots with the v3 conversation, assemble on the free-cut pattern. ~$4.5–5.5 for 30 s, ~$7–9 for the full minute.

## 2026-12-23 — master document
- `docs/ENCOUNTER_MASTER_DOCUMENT.md` (+ `.pdf`, 19 pages): requirements, decisions, model and provider comparisons, spend, rework proposal, open decisions. A summary only; the spec is unchanged.
- Found while checking the code (not fixed, waiting on the owner's rework decision): `shot_gen` does no compositing; it cuts lip-sync audio from the mixed dialogue; script lines have no `gap_before`; A3 falls back to the two-person wide with one audio track. Proposed fixes: section 8 of the document.
- Owner decisions needed: section 11.1. Conflicts in the record (Nithya voice d3 vs v3, mics in C2, M8 vs R2): section 10.
