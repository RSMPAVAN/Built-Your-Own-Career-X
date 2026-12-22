# REWORK.md — whole-application rework (proposal, 2026-12-22)

Status: proposal for the owner. Nothing here is built yet. When approved, the decision goes to
DECISIONS.md and the spec (§10, §12, §17, §21) is changed in the same commit.

## 1. The brief (owner, 2026-12-19 → 12-22)

| # | Rule | Means |
|---|---|---|
| R1 | No quality loss | Every talking second is at least as good as the approved C2 LongCat test (photoreal, age-true, gaze right). |
| R2 | No reuse of avatar footage | Every second on screen is freshly generated for its own line. No base clips, loops or clip libraries. |
| R3 | 15 min episode < $10 all-in | Image + voice + video, including retakes and failures. |
| R4 | No loss of time or rules | Gates, consent, QA, locked studio/anchor stay. Wall time for 15 min: same day. |

## 2. Why the current application cannot meet it

Measured on our own runs (2026-12-18):

- LongCat-1.6 on one H100: 3.2 min per 80-frame (3.2 s) segment → **~60 GPU-seconds per finished second**.
- 15 min = 900 s → **~15 H100-hours** → $22 (cheapest paid H100 ~$1.5/h) to $66 (RunPod $4.39/h).
- Our real spend was worse than the compute: hung jobs ($10.45), OOM crashes, waiting for stock,
  the Mac sleeping, re-downloading 180 GB of weights, network-volume rent. Roughly half the money
  bought nothing.

Root causes in the design (not bad luck):

1. **Money is watched, not designed in.** There is a daily cap, but no per-episode budget and no
   estimate before starting. A job can start that can never fit the budget.
2. **GPU spent before the cut is proven.** The 30 s cut with empty chairs cost ~$20 to find out it
   was wrong. A free preview would have shown it.
3. **Long-lived pods + network volumes + rsync/SSH polling.** Billed while idle, fragile, slow to set up.
4. **We run the model at its slowest.** FlashAttention 2, no FP8, no compile, one model load per shot.
   LongCat's own README offers FA3 (Hopper), `--use_fp8`, `--compile_dit/--compile_vae`.
5. **Two systems.** The staged pipeline and the ad-hoc `scripts/m7_*` scripts do the same work
   differently; bugs fixed in one stay in the other (16 kHz audio, empty frames, wrong folders).
6. **One engine, no bake-off.** We never measured whether a newer model beats LongCat on cost at the same quality.

## 3. The reworked application

### 3.1 Order of work (new)

```
script → voice (master audio) → shot plan → ANIMATIC (free, Mac) → owner OK → frames → video render → QA → assemble
```

- **Animatic** = the full episode cut with the real audio, every shot shown as its still frame,
  correct length and order. Made on the Mac in minutes for $0. Checks run on it: a person is on screen
  whenever a voice plays, the speaker matches the camera, shot ≤ 10 s, continuity. GPU work starts
  only after the owner approves the animatic. This replaces "render, watch, find gaps, pay again".

### 3.2 Budget is a gate, not a log

- Each episode gets a budget (default $10 for 15 min).
- **Preflight:** estimate = finished seconds × measured GPU-seconds per second × price + voice + frames
  + 15% retake margin. If the estimate is over budget, the run does not start: the screen shows what to change.
- **In flight:** the bridge stops the job when actual spend reaches the budget.
- Throughput numbers (GPU-s per finished second) are measured on every run and stored, so estimates get real.

### 3.3 One render path: stateless render jobs

- One container image per engine with weights, kernels and pins baked in. No setup step, no volumes to rent.
- A job is: inputs in → video out → container exits. Per-second billing. Hard timeout per job
  (expected time × 1.5). No progress for 10 min → killed.
- **One warm process renders all shots of an episode** (model loads once, not once per shot).
- Long answers are generated as continuous takes and cut into ≤ 10 s shots in the edit (C6 is about
  screen time, not generation length).
- Wall time comes from parallel jobs (4–8 GPUs at once), not from bigger pods. Cost is the same.
- Providers are interchangeable behind the job contract; the cheapest one that passes a reliability
  test is used (candidates: Vast.ai, Modal, RunPod Serverless).

### 3.4 Quality is a test, not a promise

- **Reference scene:** a fixed 30 s scene (Gandhi + Nithya, three angles), with C2 as the bar.
- Any engine or speed setting change renders the reference scene; the owner ranks it blind against C2.
  It is adopted only if it ties or wins. Per-shot QA (face distance, lip-sync, speaker visible) runs as today.

### 3.5 Engines to put through the bake-off (all generate every second fresh, R2)

| Engine | Why it might fit R3 | Unknown until tested |
|---|---|---|
| **LongCat-1.6, tuned** (FA3 + FP8 + compile + one warm process) | Same model as C2; official speed flags we never used | Real speed-up (I estimate 2–2.5×, unmeasured); FP8 must pass the blind test |
| **SoulX-FlashTalk-14B** (Apache-2.0, Jan 2026) | 32 fps real-time on 8×H800 ≈ 0.25 GPU-s per frame vs LongCat ~2.4: ~10× cheaper | Quality vs C2; output resolution; built on InfiniteTalk, which lost to LongCat |
| **SoulX-LiveAct-18B** (Apache-2.0, Mar 2026) | 20 fps on 2×H100 with FP8: ~25× cheaper | Native 720×416 / 512×512, lower than our 720p |

### 3.6 Whole-app clean-up

- Retire `scripts/m7_*`: everything runs through the pipeline stages (one code path, one set of fixes).
- Frames come only from the owner's library (`assets/locked` → `data/library/studio_angles`).
- Audio: the model gets 16 kHz cuts; the mix always uses the 48 kHz master (already enforced).
- Keep-awake, no default volume, speaker-visible QA: done (3e21bb3).

## 4. Cost for a 15-minute episode (estimates; to be replaced by measured numbers)

Fixed parts: voice ≈ 13.5k characters of ElevenLabs (~$2.25 of the Starter plan); frames ≈ 15 unique
frames on Qwen-Lightning (~$0.15) or $0 via Gemini. **That leaves ~$7.5 for 900 s of video.**

| Engine | GPU-s per finished s | H100-h for 15 min | Video at $1.5/h | **Episode total** |
|---|---|---|---|---|
| LongCat now | ~60 (measured) | 15 | $22.5 | ~$25 ✗ |
| LongCat tuned (est. 2–2.5× faster) | ~24–30 | 6–7.5 | $9–11 | ~$11–14 ✗ borderline |
| FlashTalk (from published speed) | ~6 | 1.6 | $2.4 | **~$5 ✓** |
| LiveAct (from published speed) | ~2.5 | 0.6 | $1 | **~$3.5 ✓** |

Honest reading: **LongCat alone will very likely not fit $10 for 15 min**, even tuned. R3 is met only
if a faster engine passes the blind test against C2 (R1). If none does, R1 and R3 conflict, and the
owner chooses which one moves (or the price per episode for clients covers ~$12–14).

## 5. Plan

1. **Bake-off (≈ $3–5, or $0 on Modal's free $30/month):** render the 30 s reference scene with
   LongCat-tuned, FlashTalk, LiveAct. Measure GPU-s per second. Owner ranks blind against C2.
2. **Rework build (no GPU):** animatic stage + checks; budget gate with preflight; stateless render
   job contract + container image for the winning engine; retire m7 scripts. Tests for each.
3. **First 15-min episode** on the winner, with the budget gate on.

## 6. What the owner must decide or supply

- Approve this direction (→ DECISIONS.md).
- C1 change: allow a second GPU provider (Vast.ai and/or Modal) next to RunPod.
- DEPENDENCIES.md: new engines (FlashTalk, LiveAct repos and weights; Transformer Engine for FP8; `modal` if used).
- An account + key for the chosen provider, put in `.env` by the owner. Budget for the bake-off ($0–5).

Sources for the published figures: LongCat-Video README (FA3, `--use_fp8`, compile), SoulX-FlashTalk
README (32 fps on 8×H800, Apache-2.0), SoulX-LiveAct README (20 fps on 2×H100, 720×416/512×512).
