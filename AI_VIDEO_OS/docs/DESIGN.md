# Project B — AI Production Operating System (Master Design Spec)

> **Product:** Navura Studio OS — Multi-Agent AI Film, Podcast & Content Production Operating System
> **Build Mode:** Clean-Slate Scratch Rebuild (`navura-studio/`) using your locked assets only
> **Compute (V1):** **Google Colab Pro ONLY** (600 prepaid CU · **A100 + High-RAM**) + **MacBook M5 (16 GB)** local
> **Delivery Standard:** **Max 10 minutes** (600 s) · **24 FPS native cinema** (25 FPS optional separate profile, never mixed) · **1080p master** · **<\$5 target**
> **Locked Anchor Voice (Validation Project #1):** Nithya Indian accent (`r6HevqV7rc2elixTZ1bS`, ElevenLabs Starter 30k credits)
> **Core Operating Principle:** *One reusable AI Production OS (unlimited specialized digital crew + versioned global skills) that powers any show, character, genre, or client—never hardcoded to one video.*

---

## 1. System Vision: The AI Production Operating System

Instead of prompting one model or building single-purpose scripts, **Project B** operates as a full **AI Production Operating System** modeled on a real movie studio + modern AI orchestration:

1. **Dual-Mode Production Engine (Two Revenue Engines on One Architecture):**
   - **Mode 1 — AI Cinema & Podcast Studio (24 FPS):** Generates photoreal multi-character episodes, historical interviews, short films, mythology/sci-fi teasers, and brand films under **\$5** using Colab Pro A100 + Mac M5.
   - **Mode 2 — \$0-GPU Client Raw-Footage Editing Canvas:** Ingests real recorded camera footage from podcasters, founders, or brands, applies their fine-tuned viral `style_sheet.md` skill, and outputs edited 10-min masters + 8 viral 9:16 Reels + TFI/Hollywood promo cuts at **\$0 GPU cost** (100% Mac FFmpeg + HyperFrames + WhisperX).
2. **Global Skill Library vs. Isolated Project Bibles:**
   - **Global Skills (`skills/`):** Versioned, reusable production playbooks (camera grammar, viral retention decoding, 4-layer compositing, −14 LUFS mastering, TFI/Hollywood trailer cutting). Zero character or show names ever live here.
   - **Project Bibles (`projects/<project_id>/bible/`):** Character refs, voices, measured WPM, 9-angle set plates, foreground prop masks, and per-client `style_sheet.md`. Swapping projects swaps the entire creative universe with zero code changes.
3. **Human-in-the-Loop Taste Only:** Agents orchestrate autonomously across departments, pulling you in only at **creative taste & budget gates** (via Web Studio or **Chat-Ops Mobile Approvals** on Telegram/WhatsApp/Slack).

---

## 2. Clean-Slate Repository & Locked Asset Import

### 2.1 Only These 5 Proven Assets Carry Over (Zero Legacy Debt)
| Asset | Source | Target in `navura-studio/` | Notes |
|---|---|---|---|
| **Dusk Studio 9-Angle Sheet** | Local `Cinematic Podcast Studio Camera Angles-3.png` | `projects/the-encounter/sets/dusk_bridge/` | Cut into 9 named plates + `living_window.mp4` + static Layer-4 foreground prop masks (notebook/front table edge — zero microphones). |
| **Nithya Identity Refs** | `assets/locked/anchor/w01–w05, w07–w09` | `projects/the-encounter/cast/nithya/refs/` | 8 unique watermark-free PNGs (`w10.png` dropped — duplicate SHA256 of `w08.png`). |
| **Brand Logos** | `assets/locked/brand/logo_full.png`, `logo_mark.png` | `projects/the-encounter/brand/` | Add transparent PNG when ready. |
| **Nithya Locked Voice** | ElevenLabs Voice Design v3 | `projects/the-encounter/cast/nithya/voice.json` | `r6HevqV7rc2elixTZ1bS` (measured ~120 wpm). |
| **Gandhi Validation Refs** | Approved Gandhi stills + restored 48 kHz timbre ref | `projects/the-encounter/cast/gandhi/` | Validation Project #1 (~118 wpm). |

### 2.2 Clean Directory Architecture
```text
navura-studio/
├─ os_core/                        # Deterministic OS Kernel (Tier 0 — 0 LLM tokens)
│  ├─ cli.py                       # `navura` CLI (doctor, extract-style, animatic, bakeoff, render, qa, ledger)
│  ├─ orchestrator.py              # LangGraph StateGraph + single-writer SQLite (WAL + busy_timeout)
│  ├─ llm_router.py                # Local: Claude Code queue | Wave C/D SaaS: OpenRouter multi-model router
│  ├─ colab_bridge.py              # Google Colab Pro CLI + Google Drive per-clip checkpointing + A100 guard
│  ├─ chatops.py                   # Wave B/C: Telegram/WhatsApp/Slack mobile gate alerts + 1-tap approvals
│  ├─ cron_loops.py                # Wave B/C: Autonomous weekly trend + 48h analytics brief daemon
│  ├─ audio/                       # Kokoro/Edge drafts, ElevenLabs stitching, Seed-VC, 3-stem 48k mixer, whisperX
│  ├─ video/                       # Engine-agnostic adapter, 4-layer compositor, DI LUT/grain, VideoToolbox 24fps
│  ├─ qa/                          # SyncNet offset + $0 auto-shift, MediaPipe face QA, speaker_visible, Scorecard
│  └─ ledger.py                    # Per-episode $5 / CU budget gate + Marginal & Fully-Loaded P&L
├─ colab/                          # Self-contained Colab Pro A100 workers (1 engine per session)
│  ├─ job_qwen_frames.py           # Qwen-Image-Edit-2509 + 8-step Lightning LoRA
│  ├─ job_longcat_batch.py         # LongCat 1.6 (--use_distill --use_int8, load-once, 480p person-crop)
│  ├─ job_liveact_batch.py         # SoulX-LiveAct 18B (24fps native, load-once, 512x512 person-crop)
│  ├─ job_flashtalk_batch.py       # SoulX-FlashTalk 14B (load-once, 480p person-crop)
│  ├─ job_reactions.py             # Unique per-shot LivePortrait listening reactions (zero loops)
│  └─ job_post_gpu.py              # MatAnyone/RVM video matte + SyncNet + MediaPipe face check
├─ skills/                         # Global Reusable Skill Library (versioned, project-agnostic)
│  ├─ viral-style-decoder/SKILL.md # Decodes 3 ref viral videos -> viral_dna.json + style_sheet.md
│  ├─ ffmpeg-cinema/SKILL.md       # ffprobe-first 24fps contracts, 4-layer alpha, J/L cuts, -14 LUFS
│  ├─ hyperframes/SKILL.md         # Titles, source cards, archival parallax, TFI title slams, kinetic Reels captions
│  ├─ raw-edit-canvas/SKILL.md     # Mode 2: $0-GPU client raw-footage auto-editing + viral Reels extraction
│  └─ promo-tfi-hollywood/SKILL.md # First Look, 15s Glimpse, 45s Teaser, 90s 3-Act Trailer, 7-day hype ladder
├─ agents/                         # Structured YAML/MD Agent Contracts (10 Core now -> 30 Full in Wave B)
├─ projects/<project_id>/          # Completely isolated project/client universe
│  ├─ bible/                       # brief, viral_dna.json, style_sheet.md, cinematography, audio, delivery_profile
│  ├─ cast/<char_id>/              # refs/, voice.json, speech_profile.json (measured WPM)
│  ├─ sets/<set_id>/               # 9 plates, living_window.mp4, fg_masks/*.png
│  └─ productions/<prod_id>/       # script, audio/{master_48k, stems/, turns/}, animatic/, shots/, campaign/, reports/
└─ web/                            # Wave D Commercial AI SaaS UI (unlocked after Video #1 passes)
```

---

## 3. End-to-End 24 FPS Dual-Mode Pipeline (Colab Pro ONLY · <\$5)

```mermaid
flowchart TD
    I["Intake + Project Bible + 3 Viral Ref Videos"] --> V["Viral Retention Decoder -> viral_dna.json + style_sheet.md"]
    V --> M{"Production Mode?"}

    M -- "Mode 2: Client Raw Footage ($0 GPU)" --> R1["Ingest Raw Video -> WhisperX + Silence Trim + Viral Moment Scoring"]
    R1 --> R2["Apply Client style_sheet.md: Jump/J-L Cuts + HyperFrames + SFX + Captions"]
    R2 --> O

    M -- "Mode 1: AI Cinema / Podcast (24 FPS)" --> S1["Research + Fact-Check + Script (Measured WPM, gap_before)"]
    S1 --> S2["Free Draft Audio (Kokoro / Edge TTS) + 24fps Mac Animatic"]
    S2 --> G1{"Gate 1 (Web / Mobile Chat-Ops): Approve Animatic & CU Budget <= $5?"}
    G1 -- "Revise" --> S1
    G1 -- "Approved" --> S3["Final 48kHz Audio: Master + Isolated Speaker Stems + BGM/SFX"]
    S3 --> S4["Editorial Split (Zero Loops): 57% Talking | 18% Unique LivePortrait | 25% Mac B-Roll"]
    S4 --> S5["Colab Pro A100 Load-Once Batch (480p/512p Person-Crop + Drive Checkpointing)"]
    S5 --> S6["On-Colab Post: MatAnyone/RVM Video Matte + SyncNet + Face QA"]
    S6 --> Q{"QA Pass?"}
    Q -- "1-3f Lag" --> Q1["$0 FFmpeg Audio Micro-Shift"]
    Q -- "Fail (<=1 Retry)" --> S5
    Q -- "Pass" --> S7["Mac 4-Layer Composite (Locked BG -> Tabletop Reflections -> Matte -> FG Mask)"]
    Q1 --> S7
    S7 --> S8["DI Color Match + Show LUT + Uniform 24fps Grain + HyperFrames Titles/B-Roll"]
    S8 --> G2{"Gate 2: 540p Timecode Proxy Review"}
    G2 -- "Timecode Note (Re-gen 1 Shot Only)" --> S7
    G2 -- "Approved" --> O["24fps 1080p Master (-14 LUFS) + 10-Point Quality Scorecard"]
    O --> P["TFI + Hollywood Promo Engine (First Look, 15s Glimpse, 45s Teaser, 90s Trailer, 8 Shorts)"]
    P --> G3{"Gate 3: Release + Marginal & Fully-Loaded P&L"}
    G3 --> C["48h Analytics Cron Loop -> Feeds Next Week's Viral Briefs"]
```

### 3.1 Google Colab Pro ONLY Compute Rules (600 CU · \$0 Extra Cash)
| Guardrail | Exact Rule |
|---|---|
| **A100 VRAM Assert (Line 1)** | Every heavy talking script checks `nvidia-smi`. If VRAM `< 38 GB` (e.g., T4 16 GB assigned), exit in 3 seconds and call `colab stop`. Only run 14B/18B models on **A100 (40/80 GB) + High-RAM**. |
| **1 Engine Per Session** | Never co-install Qwen + LongCat + LiveAct on one Colab VM (~200–235 GB disk). Keep each session lean (<100 GB). |
| **Load-Once Batching** | Initialize pipeline **once** into VRAM; loop every pending item in `job.json` (eliminates the 8–11 min cold load per shot). |
| **480p / 512p Person-Only Crop** | Generate only the person + tabletop-reflection ROI (`832×480` LongCat/FlashTalk; `512×512` native 24fps LiveAct). Cuts compute ~2.5× and sits at **1:1 native pixel density** in 1080p (zero "anime" upscaling). |
| **Google Drive Checkpointing** | Save every finished `shot_XX.mp4` + metadata immediately to `/content/drive/MyDrive/navura_jobs/<prod_id>/`. Content-addressed by `sha256(audio_slice + frame + engine_rev + seed)`—re-runs skip completed shots automatically. |
| **On-Container Kill Switch** | Background watchdog inside the Colab script: **10-min no-progress kill** + **2.5-hour hard ceiling** + `colab stop -s <name>` in local `try/finally`. |
| **4-Layer Tabletop-Reflection Composite** | (1) Locked dusk plate + `living_window.mp4` → (2) **Feathered tabletop reflection/shadow zone** from clip (preserves glossy wood reflections from your 12-frame reference!) → (3) Temporal video matte (`MatAnyone`/`RVM`, zero `rembg` flicker) → (4) Static foreground prop mask (notebook/front table edge). |
| **Isolated 48 kHz Stems** | Per-line WAVs via ElevenLabs `previous_text`/`next_text` stitching (and Seed-VC for archive guests), `gap_before` interruptions, 200 ms head/tail silence pad, exported as 3 equal-length 48 kHz files (`master`, `anchor`, `guest`). Lip-sync & 9:16 Shorts **never** read the mixed master. |

### 3.2 600-CU Allocation & <\$5 Unit Economics (10-Min @ 24 FPS)
- **30s Blind Bake-Off (M3):** **~30 CU** (`LongCat 1.6 --use_int8 + 480p-crop` vs `LiveAct 18B 512p-crop` vs `FlashTalk 14B 480p-crop` + `MatAnyone` + `SyncNet`).
- **1-Min Golden Cut (M4):** **~15 CU**.
- **Remaining ~555 CU for 10-Min Episodes:** At **~10–24 CU per 10-min episode** *(Estimate — measured in M3)* → **~23 to 55 full 10-minute episodes** on your existing 600 units!

| Cost Item (10-Min Episode · ~340 s Talking · 24 FPS) | Marginal Cash Today | Fully-Loaded *(CU @ ~\$0.10 + ElevenLabs Starter)* |
|---|---|---|
| Start Frames (`Qwen-Image-Lightning`, ~12 frames on Colab A100, ~1 CU) | \$0.00 | ~\$0.10 |
| Talking Video (~340 s, winning engine, load-once, person-crop, ~8–20 CU) | \$0.00 | \$0.80 – \$2.00 |
| Unique Listening Reactions (~110 s `LivePortrait`, zero loops, ~0.5 CU) | \$0.00 | ~\$0.05 |
| Unique B-Roll, Source Cards & Titles (~150 s, Mac HyperFrames) | \$0.00 | \$0.00 |
| Video Matte (`MatAnyone`/`RVM`) + `SyncNet` + Face QA (~1 CU) | \$0.00 | ~\$0.10 |
| Retake Reserve (20% buffer, ~2–4 CU) | \$0.00 | \$0.20 – \$0.40 |
| Voice (Kokoro/Edge drafts \$0 + ElevenLabs final stitched stems, ~5k–10k credits) | \$0.00 | \$1.00 – \$1.80 |
| **TOTAL per 10-Minute Episode** | **\$0.00 cash today** | **\$2.25 – \$4.45** ✅ |

---

## 4. The 5 Adopted AI Production OS Upgrades

| # | OS Upgrade | Technical Implementation | When Active |
|---|---|---|---|
| **1** | **Viral Retention Decoder** | `skills/viral-style-decoder/SKILL.md`: Takes 3 reference viral Reels/trailers/podcasts → probes cut cadence (`ffprobe`), transcribes (`whisperX`), decodes **3s hook type, curiosity-loop intervals, pattern-interrupt frequency, BGM drop timings, LUT & typography** → writes `viral_dna.json` + `style_sheet.md`. | **M1 (Day 1)** |
| **2** | **\$0-GPU Client Raw-Footage Editing Canvas** | `skills/raw-edit-canvas/SKILL.md`: Mode 2 entry point accepting raw client camera recordings → auto-cuts dead air, scores top viral moments against `viral_dna.json`, applies client's `style_sheet.md` (J/L cuts, HyperFrames titles/captions, SFX, −14 LUFS) → outputs master + 8 Reels at **\$0 GPU**. | **Wave B** |
| **3** | **Chat-Ops Mobile Gate Approvals** | `os_core/chatops.py`: Lightweight webhook/bot for **Telegram / WhatsApp / Slack**. Sends compressed preview clips + cost summary (`"Animatic ready · Est. 18 CU · $0 cash"`) with 1-tap `Approve`, `Reject`, or timecode comment reply directly from phone. | **Wave B/C** |
| **4** | **Scheduled Autonomous Intelligence Loops** | `os_core/cron_loops.py`: Weekly scheduled run of Trend Scout + Analytics Agent pulling 48h YouTube/IG metrics (AVD, CTR, swipe-away rate) + trending niche hooks → auto-queues next week's top 3 production briefs for morning review. | **Wave B/C** |
| **5** | **OpenRouter Multi-Model LLM Routing** | `os_core/llm_router.py`: Abstracted provider interface. Uses **Claude Code (Claude Pro, \$0 extra)** for M1–M5 locally; switches cleanly to **OpenRouter** in Wave C/D SaaS (routing Tier-1 bulk tasks to fast open-source models like DeepSeek/Qwen/Flash at pennies/episode and Tier-2 Creative Council to frontier models). | **Wave C/D** |

---

## 5. Multi-Agent Orchestrator Architecture (1 Manager + 6 Pods → 30 Specialist Agents)

### 5.1 Hub-and-Spoke Orchestrator Topology (Wave 1 → Wave 2 Zero-Rewrite Scaling)
Rather than managing 30 flat agents on day one, the OS uses a clean **1 Orchestrator + 6 Specialist Pods + Distribution** topology. In **Wave 1**, each pod runs as a lean core agent (8 total agents to ship Episode #1 fast); in **Wave 2**, each pod expands internally into specialized film-studio sub-agents (**30 total agents**) without changing the orchestrator graph or contracts.

```mermaid
flowchart TD
    PM["AI Video Production Orchestrator: Production Manager Agent<br/>(Requirements · $5/CU Budget Gate · Style Sheet & References · Delivery Profile)"]

    PM --> P1["1. Research & Story Pod<br/>(Source Material · Script · WPM)"]
    PM --> P2["2. Director Pod<br/>(Shot Planning · Sets/Cast · $0 Animatic)"]
    PM --> P3["3. Audio Pod<br/>(48kHz Stems · Dubbing · BGM · Sync)"]
    PM --> P4["4. Generation Pod<br/>(Colab A100 Load-Once GPU · Matte)"]
    PM --> P5["5. Editor Pod<br/>(4-Layer Composite · 24fps Cuts · LUT)"]
    PM --> P6["6. QA Pod<br/>(SyncNet · Face/Continuity · Scorecard)"]

    P1 --> P2 --> P3 --> P4 --> P5 --> P6
    P6 -- "Failed Shot Only (<=1 Retry)" --> P4
    P6 -- "Timecode Recut Note" --> P5
    P6 -- "All 10 Scorecard Checks Pass" --> DIST["7. Approved Master + Distribution Pod<br/>(24fps Master · TFI/Hollywood Glimpse, Teaser, Trailer · Shorts · Captions · Publishing)"]
    DIST -- "48h Analytics Cron Loop" --> PM
```

### 5.2 3-Tier Execution Model (Built Inside Production Token Limits)
- **Tier 0 — Deterministic Kernel Agents (0 LLM tokens):** Python, FFmpeg, Colab batch workers, SyncNet, MediaPipe, HyperFrames, WhisperX, Ledger.
- **Tier 1 — Scoped-Context Creative Agents (~1k–3k tokens/call):** Receive only compact JSON inputs + `style_sheet.md` + `viral_dna.json` (never raw logs or full repos). Return strict Pydantic JSON.
- **Tier 2 — Executive Creative Council (Gated Triggers Only):** Fires only at major gates (Script, Rough Cut, Promo/Release).

### 5.3 Pod-by-Pod Mapping: Wave 1 (Core Orchestrator) → Wave 2 (Full 30 Cinema Agents)
| Pod | Wave 1 Core Agent (Build Now — Ships Video #1) | Tier | Wave 2 Expanded Specialist Sub-Agents (30 Total) | Key Tools & Skills |
|---|---|---|---|---|
| **Orchestrator** | **`production-manager`** (Requirements, \$5/CU Budget Gate, References, Delivery Profile, Blind Gate Chair) | T2 + T0 | `01 Executive Producer` · `02 Line Producer` · `03 Production Coordinator` · `04 Script Supervisor (Continuity)` | `ledger.py`, `colab_bridge.py`, `chatops.py`, `llm_router.py` |
| **1. Research Pod** | **`research-and-script-agent`** (Verified URL factsheet, era accuracy, measured-WPM script, `gap_before`) | T1 | `05 Trend Intel Scout (Cron)` · `06 Research Historian` · `07 Research Fact-Checker` · `08 Screenwriter` · `09 Dialogue & Language Polisher (EN/TE/HI/TA)` | Web search, `viral_dna.json`, `humanizer` |
| **2. Director Pod** | **`director-agent`** (`style_sheet.md` from 3 ref Reels, 24fps 57/18/25 shot plan, 9 dusk plates/frames, **\$0 Mac Animatic**) | T1 + T0 | `10 Creative & Film Director` · `11 Cinematographer / DOP` · `12 Storyboard & Animatic Artist` · `13 Production, Casting & Wardrobe Designer` | `viral-style-decoder`, `job_qwen_frames.py`, `ffmpeg-cinema` |
| **3. Audio Pod** | **`audio-agent`** (Kokoro/Edge drafts, ElevenLabs `previous_text` stitching, Seed-VC archive, 3 equal-length 48 kHz stems, BGM/SFX) | T0 + T1 | `14 Voice Casting Director` · `15 Archive Voice Restoration Engineer` · `16 Dubbing & Localization Director` · `17 Music Director & BGM Composer` · `18 Sound Designer, Foley & Re-Recording Mixer` | `audio/`, `whisperX`, `eleven_v4`, `IndicF5`, `-14 LUFS` |
| **4. Generation Pod** | **`generation-agent`** (Engine-agnostic Colab Pro A100 load-once batch: `LongCat`/`LiveAct`/`FlashTalk` 480p/512p crop + unique `LivePortrait` + `MatAnyone`/`RVM`) | T0 | `19 Video Generation Supervisor` · `20 Shot Generation Batch Producer` · `21 Performance & Unique Reaction Director` · `22 Lip-Sync & Facial Animation Specialist` · `23 VFX Roto & Video Matting Artist` | `colab/job_*`, Drive checkpointing, A100 guard |
| **5. Editor Pod** | **`editor-agent`** (4-layer tabletop-reflection composite, DI Rec.709 LUT + 24fps grain, J/L cuts, HyperFrames titles, 540p timecode proxy, Mode-2 Raw-Footage Canvas) | T0 | `24 4-Layer VFX Compositor` · `25 Offline/Online Film Editor` · `26 DI Colorist` · `27 Motion Graphics & Title Designer (HyperFrames/Remotion)` | `video/`, `ffmpeg-cinema` (VideoToolbox), `hyperframes`, `raw-edit-canvas` |
| **6. QA Pod** | **`qa-agent`** (**SyncNet \$0 lag auto-shift**, per-shot face distance, `speaker_visible`, tabletop-reflection/flicker check, 10-Point Scorecard) | T0 + T1 | `28 Technical QC Supervisor (SyncNet & Scorecard)` · `29 Retention & Hook Auditor (Viral DNA Check)` | `qa/`, `SyncNet`, `MediaPipe` |
| **7. Master + Distribution Pod** | **`distribution-agent`** (Final 24fps 1080p master, **TFI + Hollywood Promo Pack**: First-Look Poster, 15s Glimpse, 45s Teaser, 90s Trailer, 8 per-speaker Shorts, subtitles, 7-day Hype Calendar) | T1 + T0 | `30 Trailer, Key-Art & Campaign Distribution Director` *(with sub-skills: TFI Glimpse/Teaser, Hollywood 3-Act Trailer, First-Look Posters, 7-Day Hype Ladder, 48h Analytics Cron)* | `promo-tfi-hollywood`, `hyperframes`, `cron_loops.py` |

### 5.4 10-Point Automated Quality Scorecard (`reports/quality_report.json`)
Every production is scored automatically before final release:
1. **Character Identity** (per-shot speaker-span face distance `≤ 0.55`) · 2. **Lip-Sync** (`SyncNet` offset `≤ ±1f` after \$0 auto-shift + LSE-C) · 3. **Speaker Visibility** (`0` empty-chair seconds) · 4. **Visual Realism & Gaze** (180° rule + eyeline lock) · 5. **Background Stability & Edge Flicker** · 6. **Tabletop Reflection / Contact Integrity** · 7. **Audio Loudness & Stem Purity** (`-14 LUFS`, `-1 dBTP`, 48 kHz) · 8. **24 FPS Codec & Frame Integrity** (`0` black/dropped frames) · 9. **Factual & Era Consistency** (100% claims traced) · 10. **Operational Economics** (`CU/min`, `marginal $`, `fully-loaded $`, `retake_rate`, `failed_rate`).

---

## 6. Clean-Slate Execution Roadmap (M1–M5: Video Proof First)

| Milestone | Deliverable | Colab CU / Cash | Done When |
|---|---|---|---|
| **M1 — Clean Scratch Scaffold & Asset Lock** | Create `navura-studio/`, import the 5 locked assets (dedupe `w10`, lock `r6HevqV7rc2elixTZ1bS`, cut 9 dusk plates + Layer-4 prop masks), build `viral-style-decoder` (`viral_dna.json` + `style_sheet.md`), `ledger.py`, `navura doctor`. | **0 CU / \$0** | `navura doctor` green; all locked assets hashed; `style_sheet.md` generated. |
| **M2 — 3-Stem Audio + \$0 24fps Animatic** | Build `audio/` (Kokoro/Edge drafts, ElevenLabs `previous_text` stitching, 3 equal-length 48 kHz stems, `gap_before`, per-speaker WPM) + 24fps Mac Animatic + `speaker_visible` gate. | **0 CU / \$0** | Full 10-min Gandhi **animatic** plays smoothly at 24fps with isolated stems and 0 empty chairs. |
| **M3 — Colab Pro 30s Blind Engine Bake-Off** | Build `colab_bridge.py` (`google-colab-cli` + Drive checkpointing + A100 VRAM guard + 10-min stall kill) + load-once batch workers. Run 30s blind test: **LongCat 1.6 (`--use_int8`, 480p-crop)** vs **LiveAct 18B (512p-crop, 24fps)** vs **FlashTalk 14B (480p-crop)** + `MatAnyone`/`RVM` + `SyncNet`. | **~30 CU / \$0 cash** | Owner picks winner blind (≥ your 12-frame reference); **Measured** `CU/min` & SyncNet logged. |
| **M4 — 4-Layer Composite + 1-Min Golden Cut** | Production 4-layer compositor (preserving glossy tabletop reflections) + DI LUT/grain + HyperFrames titles + 10-Point Scorecard + Core Orchestrator Pods (`Production Manager` + 6 Specialist Pods + `Distribution`). | **~15 CU / \$0 cash** | 1-min Gandhi scene + 15s TFI Glimpse pass all 10 scorecard checks; 10-min cost confirmed **≤ \$5**. |
| **M5 — Complete 10-Min Episode #1 + TFI/Hollywood Promo Pack** | Full 10-minute 24fps 1080p master (−14 LUFS) + First-Look Poster, 15s Glimpse, 45s Teaser, 90s Trailer, 8 per-speaker Shorts, 7-Day Hype Calendar, full P&L report. | **~15–25 CU / \$0 cash** *(~\$2.25–\$4.45 fully loaded)* | **Video #1 completed, synced, approved at Gate 3.** |

---

## 7. Post-30s-Success Future Expansion Waves (M3 Pass → Full AI SaaS OS)

Once **M3 (30-second Colab Pro bake-off)** proves quality and cost, expansion unlocks in 4 disciplined waves:

### Wave A — Immediate Post-30s Unlock (Episodes 1–5 & Multilingual Dubbing)
- Lock winning 24fps engine → ship **M4 (1-min golden cut)** → **M5 (full 10-min Episode #1 + TFI/Hollywood Promo Pack)**.
- After 3 proven English episodes, activate **Multi-Language Dubbing** (Telugu first via `eleven_v4` / `IndicF5` + `ElevenLabs Scribe`, then Hindi/Tamil/global) delivered as **YouTube Multi-Language Audio tracks** + re-lip-synced regional hero Shorts; enable optional `whisperX` kinetic captions on Shorts/Reels.

### Wave B — Full 30-Agent Multi-Genre Studio + \$0-GPU Client Editing Canvas
- Expand 10 Core Agents → all **30 Specialist Agents** across 7 departments.
- Activate **Mode 2 (\$0-GPU Client Raw-Footage Editing Canvas)** for podcasters/founders/brands using per-client `viral_dna.json` + `style_sheet.md`.
- Activate **Chat-Ops Mobile Approvals** (Telegram/WhatsApp/Slack) + **Weekly Autonomous Trend & 48h Analytics Cron Loops**.
- Launch non-Encounter genres via Project Bibles only: **24fps AI Short Films, Mythology/Sci-Fi Teasers, Brand Films & Ads (50-brand outreach), Biopics, and Creator Reels Packs**.

### Wave C — Quantitative Infrastructure & Model Scale Triggers
Stay **Colab Pro ONLY** through M3–M5 (~23–55 episodes). Scale out only when a measurable trigger fires:
- **> 2 episodes/week or 600 CU depleted:** Plug **Vast.ai interruptible H100/L40S** (or another GPU cloud) behind the same adapter + upgrade ElevenLabs Starter → Creator.
- **3+ concurrent productions or client SLAs:** Move orchestration off Mac to cloud VM + **PostgreSQL** + **Redis/BullMQ** + **Cloudflare R2/S3 signed URLs + HLS proxies** + **OpenRouter multi-model LLM routing** + YouTube Data API auto-scheduling.

### Wave D — Commercial Multi-Tenant AI SaaS Product (Calm Cinema Studio UI)
- **4-Pane Studio Workspace:** Left = 7 Film Departments & Stages · Center = 24fps Animatic / Timecode Proxy Player + Clickable Script (Descript pattern) · Right = Shot Inspector (takes history, SyncNet/face badges, 1-click **Lock Shot**, **Re-roll Single Shot**) · Bottom = Live Render Queue + **Cancel Render**.
- **Creator SaaS Modules:** Prompt-First Studio Home with constraint chips (`[Project Bible] [Cast] [Style Sheet] [24fps] [10 min] [Cap: $5] [Mode: AI / Raw Edit]`) + 4 Starter Templates + **`Cmd+K`** Command Palette · **Style Lab** (3-Reel Viral Decoder) · **Studio Vault** (Cast, Voices, 4-Layer Sets, Wardrobe, BGM/SFX) · **Dubbing Matrix** · **TFI/Hollywood Campaign Hub** · **Shareable Magic-Link Client Review** (`/review/:token`).
- **SaaS Multi-Tenancy & Monetization:** Auth + Organizations + RBAC (Owner / Producer / Editor / Brand Client) + **PostgreSQL Row-Level Security (RLS)** + **Append-Only Integer Credit Ledger + Stripe Subscriptions & Top-Ups** (idempotent webhooks) + Pre-Render Cost Reservation Modal + Marginal vs. Fully-Loaded P&L dashboards.
