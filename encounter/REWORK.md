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

## 7. Mac capacity with many processes (measured 2026-12-23, Apple M5, 10 cores, 16 GB)

The application will run many episodes (and later other verticals) at once (§23), so the Mac is
sized for all of them together, not for one video.

### 7.1 Baseline now (nothing of ours running)

Recheck 00:44: after closing tabs, Chrome 5.3 GB, swap 4.2 GB, 58% free (was 7.8 GB / 7.7 GB / 47%).

- RAM: Chrome 7.8 GB, VS Code 0.45 GB, Claude Code 0.3 GB; **7.7 GB of swap already in use**, 706k page-outs.
- Our own always-on services (FastAPI + scheduler + graph, 2 Claude workers, Sheets mirror): ~1.5–2 GB (estimate, not measured yet).

### 7.2 Per-frame work measured on this Mac

| Step | Measured | For one 15 min episode |
|---|---|---|
| Camera look (lens + grade), numpy | 0.13 s/frame, 1.8 GB peak | ~49 min, 1 core |
| Face check (face_recognition, 960×540) | 0.41 s/sample | ~12 min at one sample per 0.5 s |
| H.264 encode, x264 medium CRF 18 | 18 s clip: 6.4 s wall, 57.7 CPU-s, 0.8 GB | ~5.4 min, **all 10 cores busy** |
| H.264 encode, VideoToolbox (media engine) | 18 s clip: 1.9 s wall, 4.6 CPU-s, 0.2 GB | ~1.6 min, ~12× less CPU |

Today one 15-min episode = ~65 min of Mac work, and ~2 GB peak. Two or three at once on top of the
baseline would swap hard and stall everything else (the web app, Claude workers, the scheduler).

### 7.3 Rule: the Mac is the control room, not the factory

- **All per-frame work moves into the render job.** A rented GPU machine has 8–16 CPU cores and
  50–100 GB RAM sitting idle while the GPU renders. The look, face/speaker QA and the encode of shot N
  run there on those CPUs while the GPU makes shot N+1: no extra rental time, ~$0 extra.
  The Mac receives finished, graded, QA-checked clips plus their QA JSON.
- **Heavy local models leave the Mac too.** F5-TTS, Seed-VC and Demucs (the `SLOTS_MAC_HEAVY` pool,
  2–4 GB each on MPS) become CPU/GPU job kinds in the same job contract (§23.4 already allows this).
- **What stays on the Mac:** orchestration, the web app, Claude workers, the animatic (stills + audio,
  VideoToolbox), final assembly (frame-exact cuts and J/L cuts need a re-encode, not stream copy:
  ~1.6 min per 15 min on VideoToolbox) + audio mix, 540p proxies (VideoToolbox).
- **Encode on the Mac always uses VideoToolbox**; x264 runs only inside render jobs. Checked for quality
  against the source (18 s clip, SSIM): x264 CRF 18 0.9802, VideoToolbox H.264 12 Mbps 0.9806,
  VideoToolbox HEVC 20 Mbps 0.9842. No loss; the master uses HEVC 20 Mbps.
- **Rented machines must have spare CPU and RAM:** pick offers with ≥ 8 CPU cores and ≥ 64 GB RAM
  (Vast.ai hosts vary). The CPU work hides behind the GPU only while GPU time ≥ CPU time: with the fastest
  engine (~36 GPU-min per 15 min) the ~66 core-min of CPU work takes ~8 min on 8 cores, so it fits.

### 7.4 Result per 15 min episode

| | Today | After the rework |
|---|---|---|
| Mac work | ~65 min, peaks of 10 cores / 2 GB | ~3–4 min, 1–2 cores, < 1 GB |
| Parallel episodes the Mac can host | 1 (and the Mac is hard to use meanwhile) | 10+ (limits are the owner's gates and the Claude plan, not the Mac) |

### 7.5 Limits that remain (not CPU or RAM)

1. **The owner** reviews every gate: one inbox for all episodes (§23.3).
2. **Claude Pro usage**: 2 workers (§23.1).
3. **The Mac must stay on and online**: lid open/power, keep-awake (done for GPU jobs), home internet.
   For paying clients the control room moves to a small cloud VM (a few $ a month); the code does not
   change because every job already goes through the job contract.
4. **Disk**: 333 GB free; ~2–5 GB per finished episode (clips + proxies) → clean-up after release.

## 8. Cloud for the control room (checked 2026-12-23)

| Option | What you get | Cost | Fit |
|---|---|---|---|
| Mac (today) | 10 cores, 16 GB, VideoToolbox | $0 | Fine after §7; must stay on and online |
| **Oracle Cloud Always Free** (Hyderabad/Mumbai regions) | Ampere A1 **2 OCPU / 12 GB** (halved in mid-2026), 200 GB disk, 24/7 | $0 | Runs FastAPI + scheduler + SQLite + Claude workers + final assembly (x264 on 2 cores: ~25 min per 15 min episode, nobody waits on it). Risks: "out of capacity" when creating the VM; idle free-only VMs can be reclaimed |
| Modal CPU functions | per-second CPU, from the same $30/month | ~$0.05 per episode of per-frame CPU work | Good for bursts; not a home for the SQLite state |
| Small paid VM (e.g. Hetzner CAX21 4 vCPU / 8 GB) | 24/7 | ~€10.5–12.7/month (2026 rises; often "not available") | Later, for paying clients |
| Google Cloud e2-micro (always free) | 1 GB RAM | $0 | Too small |

Plan: Mac now → Oracle Always Free when episodes must run while the Mac is off → paid VM when clients pay.
The code stays the same: the control room only orchestrates; per-frame work is in render jobs (§7.3).

### 8.1 Google Cloud (owner has Google AI Pro)

| What | Detail | Use |
|---|---|---|
| **$10/month Google Cloud credits** in Google AI Pro (since 27 Jan 2026; grants stack month to month) | Claim: Developer Program profile + linked Cloud billing, in Google AI Studio | Gemini API image generation for frames (automates the manual Nano Banana step; public-figure guests stay manual), Cloud Run, small tests |
| $300 trial (if this Google account never had one), 90 days | GPUs only after upgrading to a paid account, then a GPU quota request (often slow or refused for new accounts); since 16 Nov 2026 the credit no longer pays Vertex AI | Could pay the engine bake-off and 1–2 tests on A100 80 GB spot |
| Google for Startups Cloud, Start tier | Up to $2,000, no investors needed; needs a company and a working product | Later |
| GPU prices | H100 spot $4.25–6.59/h (asia-south1 ≈ $6.15); A100 80 GB spot ≈ $1.75–3.04/h | 2–4× Vast.ai: not the main render provider |
| Control room | Always-free e2-micro has 1 GB RAM; a usable VM ≈ $12–25/month | Oracle Always Free is better |

Verdict: Google Cloud is a **credit source** (frames via Gemini API now, bake-off on trial credit),
not the main GPU or control-room provider.

## 9. Modal vs RunPod vs Vast.ai (prices checked 2026-12-23)

| | **Modal** (serverless) | **RunPod** (pods) | **Vast.ai** (marketplace) |
|---|---|---|---|
| H100 80 GB | $4.29/h GPU **+ CPU/RAM billed separately** (8 cores + 64 GB ≈ +$0.89/h) → **≈ $5.2/h** | SXM $4.39/h, PCIe $2.89/h (CPU/RAM included); serverless $5.89/h | on-demand from $1.73 (median $3.54); **interruptible ≈ $1.3–1.9/h** |
| A100 80 GB | $2.69/h + CPU/RAM | PCIe $2.09, SXM $2.19; serverless $2.99 | varies by host |
| 96 GB card | — | RTX PRO 6000 $2.69/h | varies by host |
| Model storage (~80 GB per engine) | **free** (1 TiB free, then $0.09/GiB-mo) | network volume $0.09/GB-mo (≈ $7–16/mo) or re-download each pod (~$1–2 of GPU time) | per host ~$0.12–1.00/GB-mo (median $0.27), billed while the instance exists even if stopped → re-download per run instead |
| Data transfer | 1 TiB/mo free, then $0.04/GiB | not charged | ~$0.013/GB median (≈ $1 per 80 GB weight download) |
| Starts and stops | per job, automatic, billed per second | we start/stop pods (our code); billed while on | we start/stop instances; billed per second while on |
| Free allowance | **$30/month** | none | none |
| Reliability (our experience / known) | high; max 10 GPUs at once on the free plan | medium: stock waits, our hung job | varies by host; interruptible can be taken back |
| Work to use | new code + `modal` package | already built | new code (REST API) |

Cost of the video for one 15 min episode (GPU hours: LongCat now ≈ 15, LongCat tuned ≈ 7 (est.), faster engine ≈ 1.6 (est.); + storage/download):

| Engine | Modal | RunPod H100 PCIe | Vast interruptible |
|---|---|---|---|
| LongCat now | ~$78 | ~$45 | ~$25 |
| LongCat tuned | ~$37 | ~$22 | **~$12** |
| Faster engine | ~$8 (≈ free inside $30/mo) | ~$6 | **~$4** |

Verdict: **Vast.ai interruptible for production** (cheapest by 2–3×), **Modal for tests** (free $30/month,
no setup), **RunPod H100 PCIe as the fallback** (already built; drop the paid network volume).
Correction to earlier notes: RunPod network volume is $0.09/GB-month (not $0.07), and Modal is not cheaper
per hour than RunPod once CPU/RAM are added; its advantages are the free $30, free storage and auto stop.

## 10. Colab Pro and Antigravity (owner has Colab Pro; checked 2026-12-23)

- **Official Colab CLI** (googlecolab/google-colab-cli, Apache-2.0, June 2026, macOS/Linux):
  `colab run --gpu A100 --high-mem job.py` provisions a GPU, runs the script and releases the VM
  (also on error). `--timeout` is an idle limit; `colab usage` shows compute units. This makes Colab
  a scriptable GPU provider for our bridge, no browser tab and no notebook clicking.
- **Colab Pro** ($9.99, 100 units/month, units last 90 days): T4, L4, A100 (40 **or** 80 GB, not
  guaranteed); no H100 / G4 (Pro+ only since Aug 2026). Measured by users: A100 40 GB ≈ 5.3 units/h
  (≈ $0.53/h); A100 80 GB higher (≈ 7 units/h, unverified). Extra units $9.99 per 100.
- No storage between runs: weights are downloaded each run (Hugging Face → Colab is fast; minutes).
- A100 has no FP8 / FlashAttention 3, so LongCat's Hopper speed-ups do not apply there; A100 ≈ 2× slower than H100.

| Video for a 15 min episode | Colab Pro A100 (est.) | Vast H100 interruptible |
|---|---|---|
| LongCat (A100: ~23–30 h) | ~$16–21 in units | ~$12 (tuned) |
| Faster engine (A100: ~3 h, ~22 units) | **$0 extra** (inside the 100 units: ~4 episodes/month) | ~$4 |

**Antigravity** (Google's agent IDE; quota comes with AI Pro) does not add GPUs; its GPU access is the same
Colab units. The Colab CLI works from our current setup, so a rebuild in Antigravity would cost weeks and
change nothing in the bill. Keep the code; add Colab as a provider.

Free GPU the owner already has each month: Colab Pro 100 units (≈ 14–19 A100 h) + Modal $30 (≈ 6 H100 h).

### 10.1 Owner's Colab account (screenshot 2026-12-23)

- **600 compute units available now** (expire 90 days after purchase). Prices shown: Pay As You Go
  $11.79 / 100 units or $58.99 / 500; Pro $11.79/month (100 units); Pro+ $58.99/month (600 units,
  priority premium GPUs, background execution up to 24 h).
- At ≈ $0.118/unit: A100 40 GB ≈ 5.3 units/h ≈ $0.62/h; A100 80 GB ≈ 7 units/h ≈ $0.83/h (unverified).
  Pro+ only: H100 ≈ 18 units/h ≈ $1.77/h; G4 (RTX PRO 6000 96 GB) ≈ 8.9 units/h ≈ $0.87/h.
- 600 units ≈ 85–113 A100-hours: covers the whole stabilisation phase (bake-off ≈ 10–20 units, all
  pipeline tests, first full episodes) with no new money.
- Pro+ later, when: the blind test says LongCat needs H100 speed-ups (FP8/FA3 are Hopper-only), or
  monthly episodes need more than the units on hand.
