# The Encounter (working title) — Build Spec v1 (Navura Media)

> **How to use this file**
> Follow the **10 phases in §13**, one after another: Phase 0 buy, Phase 1 setup (Part A + `enc doctor`), then website → backend → agents → studio → voices → GPU test → full episode → packaging.
>
> This spec is the single source of truth. If code and spec disagree, fix the code or update the spec in the same commit.

---

# PART A — SETUP (do all of this first)

## A1. Buy (≈ $11 for the first month)

| Service | Plan | Cost | Why | Hand over |
|---|---|---|---|---|
| **ElevenLabs** | Starter | **$1** first month if bought before 15 Dec 2026, then ≈ $6/month | Nithya's designed voice, two-speaker dialogue, guest voices, clean takes for archive guests | API key |
| **RunPod** | Pay-as-you-go | **$10** to start | Rented GPUs by the second (RTX 4090 ≈ $0.34/hour) for talking shots, compositing, voice conversion. **Trial rule:** run M6 (the 10-second talking-shot test) on the first $10. If quality and speed are good, top up; if not, switch to Kaggle (free) and decide again. The network volume for model weights is billed as storage (≈ $0.07 per GB per month: 80 GB ≈ $5.60/month), taken from the same credit | API key + SSH key |

Already paid: Claude Pro (Claude Code), Google AI Pro (Gemini app for Nano Banana, used manually). Free: everything else.

## A2. Accounts and access

| # | Account / access | How | Result |
|---|---|---|---|
| 1 | **GitHub** repo access | Clone `RSMPAVAN/Built-Your-Own-Career-X` and check out the work branch `ENCOUNTER_PODCAST` (§2.2). `gh auth login` so Claude Code can commit and push to that branch | Folder `~/navura` |
| 2 | **Claude Code folder access** | Open Claude Code inside `~/navura/encounter` (never Desktop, Documents or Downloads) | Claude Code can read/write the project |
| 3 | **ElevenLabs** | elevenlabs.io → Starter → Profile → API keys | `ELEVENLABS_API_KEY` |
| 4 | **RunPod** | runpod.io → add $10 → Settings → API Keys; Settings → SSH Public Keys → paste `~/.ssh/id_ed25519.pub` (create with `ssh-keygen -t ed25519` if missing); create a **Network Volume** (≈ 50 GB) in one region for model weights | `RUNPOD_API_KEY`, `RUNPOD_NETWORK_VOLUME_ID` |
| 5 | **Kaggle** (free fallback) | kaggle.com → Settings → **Phone verification** → API → create token | `~/.kaggle/kaggle.json` (`chmod 600`) |
| 6 | **Hugging Face** | huggingface.co → Settings → Access Tokens → read token | `HF_TOKEN` (+ `huggingface-cli login`) |
| 7 | **Google Sheet log** | Create `Navura Media - The Encounter - Logs`; Extensions → Apps Script; paste `Code.gs` (generated in M2, §15.2); deploy as Web app | `SHEETS_LOG_URL`, `SHEETS_LOG_SECRET` |
| 8 | **Gemini app** (Google AI Pro) | Logged in on phone or Mac, for Nano Banana Manual tasks (no API) | — |
| 9 | **YouTube + Instagram** (before first upload, not for the build) | YouTube channel phone-verified, 2-step on; Instagram Professional (Creator) account + "AI-generated profile" label (§18) | — |

## A3. Install on the Mac

Do §2.2 first (clone the repo and create the `encounter/` folder), then:

```bash
# Homebrew (skip if installed)
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
brew install python@3.11 node@22 ffmpeg git git-lfs gh rsync jq
brew link --overwrite --force node@22     # make Node 22 the default
git lfs install
# Claude Code (or use the Claude desktop app's Claude Code). Editor is your choice: VS Code or Google Antigravity both work;
# run Claude Code in the editor's terminal or its Claude Code extension, signed in with Claude Pro. Antigravity's own agent
# (Gemini, Google AI Pro quota) may be used only for small code chores; Claude Code stays the brain for every stage and gate.
npm i -g @anthropic-ai/claude-code
# Project Python env
cd ~/navura/encounter && python3.11 -m venv .venv && source .venv/bin/activate
pip install -U pip
pip install kaggle runpod elevenlabs huggingface_hub typer pydantic fastapi "uvicorn[standard]" sse-starlette \
  jinja2 python-multipart python-ulid httpx langgraph langgraph-checkpoint-sqlite langchain-core \
  opencv-python pillow numpy "rembg[cpu]" faster-whisper whisperx yt-dlp demucs auto-editor scenedetect pytest pytest-asyncio
# Frontend toolchain (Node 22)
npm i -g pnpm lighthouse
npx playwright install chromium
```
Installed later by their milestone (Claude Code does it): DeepFilterNet, VoiceFixer, F5-TTS, Chatterbox, IndicF5 (M5); LivePortrait (M8); AudioSR, Seed-VC, InfiniteTalk/Wan2GP, Qwen-Image-Edit, Real-ESRGAN in the RunPod job image (M6).

## A4. Claude Code plugins, skills and MCP servers (project scope)

Claude Code runs these in M0, checks each against its repo README first (commands change), pins the version in `DEPENDENCIES.md`, and commits each separately.

Installed in M0 (2026-12-12). Exact pins: `DEPENDENCIES.md`, `skills-lock.json`, `.mcp.json`, `package-lock.json`. Each pack is installed **selectively** (only the skills that do the job in §6.1/§19.3) to keep every session's skill list, and Claude Pro usage, small; what was left out and why is in `DECISIONS.md`.

```text
# Plugin (project scope)
claude plugin marketplace add obra/superpowers-marketplace --scope project
claude plugin install superpowers@superpowers-marketplace --scope project
# Skills: always pinned to a reviewed commit, project scope, copied
npx skills@1.10.1 add <owner/repo>@<commit> --skill <name>... -a claude-code --copy -y
#   anthropics/skills (skill-creator, frontend-design) · vercel-labs/agent-skills (web-design-guidelines)
#   pbakaus/impeccable (impeccable) · Leonxlnx/taste-skill (design-taste-frontend)
#   nextlevelbuilder/ui-ux-pro-max-skill (ui-ux-pro-max) · blader/humanizer
#   charlie947/social-media-skills (6) · vyralcontent/content-skills (6) · coreyhaines31/marketingskills (8)
#   mvanhorn/last30days-skill · Panniantong/Agent-Reach (skill only, no CLI)
#   aiwithremy/claude-skills-llm-council (llm-council) · alexsmedile/hormozi-skills (9) · JuliusBrussee/caveman
#   heygen-com/hyperframes (hyperframes, hyperframes-cli, hyperframes-registry)
npx hyperframes@0.10.37 init render --skip-skills --non-interactive --example blank   # never installs skills globally
# Agent templates (copied unedited; rewritten to §20.3 and moved to .claude/agents/ in M3)
VoltAgent/awesome-claude-code-subagents, msitarzewski/agency-agents → verticals/encounter/agents/templates/
# MCP servers (project scope, exact versions)
claude mcp add --scope project context7 -- npx -y @upstash/context7-mcp@4.9.9
claude mcp add --scope project playwright -- npx -y @playwright/mcp@0.0.87
npx shadcn@4.24.1 mcp init --client claude          # then pinned to shadcn@4.24.1 in .mcp.json
```

Telemetry off for every tool that has it (`DO_NOT_TRACK`, `IMPECCABLE_NO_TELEMETRY`, `HYPERFRAMES_NO_TELEMETRY` in `.claude/settings.json`).

**Adopted, installed at their milestone** (§6.1/§19.3; the Tech Lead finds and reviews the repo first, then pins it): FFmpeg skill (M7), Archify `tt-ali/archify` (M3), Claude Shorts and OpenMotion (M10), Cold Outreach `rediumvex/hormozi-sales-cold-outreach` (after M10, Sales).

## A5. `.env` (never committed; `ENV.template.md` lists names only)

```
ELEVENLABS_API_KEY=
NITHYA_VOICE_ID=              # filled at gate G5 in M5
RUNPOD_API_KEY=
RUNPOD_NETWORK_VOLUME_ID=
RUNPOD_GPU_TYPES="NVIDIA GeForce RTX 4090,NVIDIA RTX A6000,NVIDIA L40S"
SSH_KEY_PATH=~/.ssh/id_ed25519
SPEND_CAP_USD_PER_DAY=3
SLOTS_CLAUDE=2
SLOTS_MAC_HEAVY=1
SLOTS_MAC_LIGHT=2
SLOTS_GPU=1
GPU_PROVIDER_ORDER=runpod,kaggle
KAGGLE_API_TOKEN=             # or ~/.kaggle/kaggle.json
HF_TOKEN=
SHEETS_LOG_URL=
SHEETS_LOG_SECRET=
SHEETS_LOG_ENABLED=true
GROQ_API_KEY=                 # optional
```

## A6. Files to copy

| From | To |
|---|---|
| `Navura Media AI Podcast/studio_setup_1.png`, `w1`–`w10.png`, `Navura - 2.png`, `logo for background.png` (branch `AIPodcasting`) | `encounter/assets/raw/` |
| `nithya_voice_ref.mp4`, `nithya_voice_ref_trim.wav` (from this chat; not in the repo: the owner supplies them before M5) | `encounter/assets/locked/voice/` |

## A7. Mac settings for the overnight run

Plugged in; System Settings → Battery → prevent sleep when display is off; `caffeinate -dims &` while building; Claude Code started with `--permission-mode acceptEdits`; routine commands approved with "Yes, and don't ask again" in the first 15 minutes.

## A8. Owner-only tasks during the build

Website look approval (gate G-UI, end of M1); gate picks (website → Gate); Nano Banana images (website → Manual tasks: copy prompt, generate in Gemini app, upload); RunPod trial decision (M6); show name confirmation before M10 (working title "The Encounter").

## A9. Verify: `enc doctor`

Built in M0. Checks and prints green/red for: Python, Node 22, ffmpeg, gh auth, `.env` keys present, ElevenLabs key valid (credits left), RunPod key valid + SSH key + network volume, Kaggle token, HF token, Sheets web app reachable (test row; required from M2, since `Code.gs` is generated in M2), disk free > 100 GB, assets present, plugins/skills/MCPs installed. Lines needed by a later milestone show amber until then. The build starts when every line needed for M0–M1 is green.

---

# PART B — THE PLAN

## 0. What we are building (one paragraph)

A local, low-cost pipeline that turns **one intake form** (typed or spoken) into a **realistic 10-minute two-person podcast episode** in a **locked studio** with a **locked anchor (Nithya)**, plus 6–10 vertical shorts, thumbnails and posting copy. Claude Code (Claude Pro) is the only LLM: it researches, writes, plans shots and runs a **two-pick approval gate** with the user at every stage. Heavy GPU steps run on a **rented RunPod GPU**, or Kaggle's free GPU; everything else runs on the **MacBook (M5 chip, 16 GB)**. Paid services: ElevenLabs Starter and RunPod credit only. No Google Cloud project, GCP GPUs or Google Colab (owner decision, 2026-12-12).

---

## 1. Hard constraints (copy into CONSTRAINTS.md)

| # | Rule |
|---|---|
| C1 | **Low cash, every rupee logged.** Paid: ElevenLabs Starter and RunPod credit only. Everything else is Claude Pro, Google AI Pro (manual Nano Banana), Kaggle, and free open-source tools. No Anthropic API key: Claude Code itself is the brain. A daily spend cap (`SPEND_CAP_USD_PER_DAY`, default 3) stops GPU work when reached. |
| C2 | **Locked studio:** `studio_setup_1.png` (as `plate_master.png`) and the angle plates generated from it in M4. Walls, table, chairs, boom-arm mics, window view, LED colours never change. |
| C3 | **Locked anchor:** Nithya. Face and voice never change. Outfit is chosen **per episode** (§8, stage 9) and never changes within an episode. |
| C4 | **100% photoreal.** No animation, no 3D style, no cartoon, no motion graphics on faces. Motion graphics only for titles, lower thirds, logo inserts. **No captions or subtitles in V1 (owner decision); burned-in captions for Shorts/Reels come in phase 2.** |
| C5 | **No walk-in shot.** Anchor intro → hard cut to guest already seated → slow push-in + name card. |
| C6 | **Talking shots ≤ 10 s each.** Long answers are split and covered with reactions/cutaways. |
| C7 | **Human-in-the-loop at every gate** (protocol in §9). Nothing advances without a logged decision. |
| C8 | **Context fence:** any field the user fills is followed strictly. Empty fields are guessed and tagged `auto` so the review screen shows them. |
| C9 | **Reuse before build:** use the repos in §6. New code only glues them together. |
| C10 | **Secrets never in git:** ElevenLabs, RunPod, Kaggle, Hugging Face, Sheets and Groq keys live in `~/.kaggle/` and `.env` (gitignored). `ENV.template.md` documents names only. |

---

## 2. Repository and source assets

### 2.1 Source repo (existing, read-only for assets)

- Repo: `https://github.com/RSMPAVAN/Built-Your-Own-Career-X`
- Branch: `AIPodcasting`
- Asset folder: `Navura Media AI Podcast/`

### 2.2 Work branch and folder

```bash
git clone https://github.com/RSMPAVAN/Built-Your-Own-Career-X.git ~/navura   # NOT in ~/Desktop, ~/Documents or ~/Downloads (macOS permission issues)
cd ~/navura
git checkout ENCOUNTER_PODCAST           # the work branch; it already holds encounter/ENCOUNTER_BUILD_SPEC.md
git fetch origin AIPodcasting     # assets only: copy the A6 files with `git checkout origin/AIPodcasting -- <file>`
```

**Work branch:** `ENCOUNTER_PODCAST` in `RSMPAVAN/Built-Your-Own-Career-X`. Every commit and push goes there. (Renamed 2026-12-12 from `https/github.com/RSMPAVAN/AI_podcasting_by_navura`, which stays on GitHub untouched.) A copy of this spec also sits on `main` of `RSMPAVAN/AI_podcasting_by_navura`, which is not built in.

All new code lives in **`encounter/`** (no spaces in any path). Old folders stay untouched.

### 2.3 Asset manifest (the ONLY files used from the source repo)

Only these files are copied from `Navura Media AI Podcast/` on branch `AIPodcasting`. **Nothing else in that folder is used**: no older studio plates, angle kits, clips, scripts, tools, test outputs or state files.

| Source file | Target in `encounter/assets/locked/` | Role |
|---|---|---|
| `studio_setup_1.png` | `studio/plate_master.png` | **The locked studio** (glass wall at sunset, bridge view, wood table, boom-arm NM mics, NM mugs, teal and orange LEDs) |
| `w1.png` … `w10.png` (the repo has no `w6`; use the ones present in w1–w10) | `anchor/w01.png` … | **Nithya's identity references** (4 outfits: teal silk saree, rust kurta, maroon saree/kurta, grey blazer) |
| `Navura - 2.png` | `brand/logo_full.png` | Logo with "NAVURA MEDIA" wordmark |
| `logo for background.png` | `brand/logo_mark.png` | NM mark for backdrops, mugs, lower thirds |

**Nithya's voice (v1 decision): a new designed voice.** The only clip of her (`nithya_voice_ref.mp4`, 2.3 s of speech in the first 3 s, cut to `nithya_voice_ref_trim.wav`) is too short to clone well, so it is used as a **style reference**: the Voice Director listens to it and writes the ElevenLabs Voice Design description (pitch, warmth, pace, accent). ElevenLabs makes 3 candidates; the owner picks one at gate G5; its voice ID is locked in `CONSTRAINTS.md` and never changes. The clip's 9.2–14 s logo outro is the style reference for the end card.

**Prep in M4:**
- Every `w*.png` has a small ✦ watermark bottom-right → inpaint it (OpenCV `cv2.inpaint`, fixed corner mask) and keep the originals in `assets/raw/`.
- The anchor photos are on a grey backdrop, so **the camera-angle plates are generated in M4** from `plate_master.png` plus the anchor references: A1 wide two-shot, A2 guest medium and close (empty guest chair, guest added per episode), A3 anchor medium and close, A4 over the anchor's shoulder, A5 over the guest's shoulder, A6 inserts (mic, mug), a window cutaway and an empty wide. Each plate goes through gate G0 "Studio angles" and is then locked.
- Angle plates are made per outfit and cached in `library/wardrobe/<outfit>/angles/`. M4 makes the first set for one outfit; others are made the first time an episode needs them (§8, stage 9).

---

## 3. Target layout (`encounter/`)

```
encounter/
├─ CLAUDE.md                 # rules for Claude Code (see §4)
├─ CONSTRAINTS.md  ARCHITECTURE.md  DECISIONS.md  FLOW.md  HANDOVER.md
├─ CHECKLIST.md  BUGS.md  ROADMAP.md  ROLLBACK.md  DEPENDENCIES.md
├─ DIFFS.md  ENV.template.md  MODELS.md  MENTAL-MODEL.md
├─ ENCOUNTER_BUILD_SPEC.md   # this file
├─ pyproject.toml            # python deps (uv or pip)
├─ package.json              # node deps (hyperframes)
├─ .env.example  .gitignore  .gitattributes (Git LFS for assets/)
├─ requirements.lock  package-lock.json  skills-lock.json  .mcp.json
├─ scripts/build_loop.sh     # restarts a phase after a Claude Pro usage reset (§13)
├─ assets/
│  ├─ raw/                   # untouched copies
│  └─ locked/{studio,angles,anchor,brand,voice}/
├─ library/
│  ├─ anchor_reactions/      # LivePortrait loops per angle (built once)
│  ├─ wardrobe/<outfit>/     # Nithya outfit refs + angle plates per outfit
│  └─ guests/<guest_slug>/   # refs, voice, reference set, reused forever
├─ episodes/<episode_id>/    # one folder per episode (schema §7)
├─ navura_core/              # shared by every vertical (§16): events, gates, claude_queue, graph_runtime,
│                            #   gpu_bridge, cost_ledger, sheets_log, media/, voice/, cli (`enc`)
├─ verticals/encounter/      # this show: schemas.py, stages/, graph.py, agents config, templates
│                            #   agents/templates/: A4 agent templates until M3 moves them to .claude/agents/
├─ gpu_jobs/
│  ├─ talking_shot/          # job script + RunPod image setup + Kaggle notebook twin
│  ├─ composite/             # guest-into-studio compositing
│  └─ voice_convert/         # AudioSR + Seed-VC for archive guests
├─ web/
│  ├─ api/                   # FastAPI (§14.4)
│  └─ app/                   # React + TypeScript website (§14.6, §20.1)
├─ data/encounter.db         # SQLite: events, episodes, gates, tasks, LangGraph checkpoints (gitignored)
├─ render/                   # HyperFrames projects (titles, lower thirds, end card)
├─ .claude/agents/           # one file per agent (§19)
├─ .claude/skills/           # one SKILL.md per stage (§8) + installed skills (Part A4)
└─ tests/                    # pytest + Playwright
```

---

## 4. CLAUDE.md (write exactly this, then extend)

```markdown
# CLAUDE.md — The Encounter
- You are the only LLM. No API keys for LLMs. You research with web search/fetch, write scripts, plan shots, and run code. Paid APIs allowed: ElevenLabs (voice) and RunPod (GPU), each call logged as a cost event; stop GPU work at the daily spend cap.
- Read CONSTRAINTS.md, HANDOVER.md and ROADMAP.md at the start of every session. Update HANDOVER.md at the end.
- Work through ROADMAP in order. Prove each milestone with CHECKLIST.md before marking it done; never skip a check.
- Every stage ends at a gate (gates.py). Never advance a stage without a decision in DECISIONS.md. When blocked on the owner (gate or Manual task), continue with any other milestone work that doesn't depend on it.
- Always stop RunPod pods when a job ends.
- Gate protocol: produce 2–3 options; write your pick + reason to episodes/<id>/gates/<stage>.claude.json BEFORE asking; ask the user to pick blind; then reveal; if different, ask why, argue once with evidence, max 2 rounds; user wins ties.
- Only install what DEPENDENCIES.md allows. Ask before adding anything.
- Never write secrets to the repo. Never put the project in ~/Desktop, ~/Documents, ~/Downloads.
- Prefer existing tools listed in MODELS.md over new code.
- Follow the production-grade rules in §21 of the spec for every shot, script and render.
- Commit and push after every passing milestone: `feat(mX): …` and log the hash in DIFFS.md.
```

The other 14 governance files start as short stubs (title + 3–5 lines) created in M0; they grow as work happens. `DECISIONS.md` is the gate log (append-only).

---

## 5. Machine setup

All setup lives in **Part A** at the top (A1–A9). GPU providers: **RunPod** (primary; one RTX 4090 pod per batch, weights on the network volume, pods stopped after every batch or 10 idle minutes) and **Kaggle** (free fallback; private kernels with GPU and internet on, weights saved once as a private dataset).

---

## 6. Tools (reuse list → DEPENDENCIES.md + MODELS.md)

| Job | Tool | Where |
|---|---|---|
| Fetch archive audio/video | yt-dlp | Mac |
| Vocal isolation | Demucs (`htdemucs`) | Mac |
| Audio restoration | resemble-enhance, DeepFilterNet, VoiceFixer, AudioSR (super-resolution) | Mac / RunPod |
| Voice conversion (archive guests) | Seed-VC (zero-shot), OpenVoice v2, RVC | RunPod / Mac |
| Transcribe (voice intake, script-vs-audio QA, picking Shorts moments) | faster-whisper, whisperX | Mac |
| Clean voice synthesis for archive guests (fallback to ElevenLabs) | F5-TTS, Chatterbox, IndicF5 (Telugu/Hindi) | Mac (MPS) |
| Voice from description (fallback to ElevenLabs Voice Design) | Parler-TTS | Mac |
| Draft/preview voices | Kokoro, Piper | Mac |
| **Voice (primary)** | ElevenLabs Starter: Voice Design (Nithya, guests without recordings), multi-speaker dialogue with emotion tags, clean takes for archive guests. 30,000 credits/month ≈ 3 ten-minute episodes. Never used to clone real public figures (§8, stage 8) | API from the Mac; every call logs a `cost.*` event |
| Background removal | rembg | Mac |
| Anchor reaction loops | LivePortrait (Apple Silicon supported, slow, fine for one-time library) | Mac |
| Guest-into-studio compositing | Qwen-Image-Edit (via Wan2GP) — fallback: rembg cut-out + colour match on Mac, or a Nano Banana Manual task | RunPod (Kaggle fallback) |
| Talking shots (photo + audio → lip-synced video) | InfiniteTalk (via Wan2GP; 720p on a rented RTX 4090, 480p low-VRAM on Kaggle) | RunPod (primary), Kaggle (fallback) |
| Upscale to 1080p | Real-ESRGAN | Mac / RunPod |
| Archive footage splitting | PySceneDetect | Mac |
| Titles, lower thirds, logo inserts, photo parallax | HyperFrames (`npx hyperframes`, Node ≥ 22) | Mac |
| Silence trimming | auto-editor | Mac |
| Assembly, J/L cuts, loudness, encode | FFmpeg | Mac |
| Shorts selection + 9:16 face-track | openshorts or AI Shorts Gen (bake-off M10) | Mac |
| Optional manual touch-up | OpenCut / Kdenlive | Mac |
| Live web research | Claude Code's built-in web search and page fetch (included in Claude Pro) | Mac |

### 6.1 Claude Code plugins and skills (build-time helpers)

These change **how Claude Code works while building and running the pipeline**. They never replace `navura_core/`, the graph, the gate protocol or any tool in the table above.

**Adopt**

| Plugin / skill | Repo | Used for | When |
|---|---|---|---|
| superpowers | github.com/obra/superpowers | Plan-before-build, test-first and debugging discipline for every milestone session | M0 onward |
| context7 (MCP) | github.com/upstash/context7 | Current docs for LangGraph, FastAPI, ElevenLabs, RunPod, HyperFrames, Kaggle CLI and more, so code uses today's APIs | M0 onward |
| skill-creator | github.com/anthropics/skills | Writing and testing the per-stage `SKILL.md` files in `.claude/skills/` | M0, then each stage |
| frontend-design | github.com/anthropics/skills | The tracking website's look (§14.6) | M1, M11 |
| web-design-guidelines | github.com/vercel-labs/agent-skills | Checking the website before calling M1/M11 done | M1, M11 |
| hyperframes | github.com/heygen-com/hyperframes | Titles, lower thirds, logo inserts, photo parallax (already in §6) | M7 onward |
| FFmpeg skill | (from the repo list you shared) | Consistent FFmpeg commands for assembly and shorts | M7 onward |
| Claude Shorts | (from the repo list you shared) | Third candidate in the shorts bake-off with openshorts and AI Shorts Gen | M10 |
| marketingskills | github.com/coreyhaines31/marketingskills | Titles, descriptions, hooks and thumbnail text in Packaging; later the client pitch page | M10 |
| ui-ux-pro-max | github.com/nextlevelbuilder/ui-ux-pro-max-skill | App UI/UX patterns for the website (dashboards, timelines, forms) | M1 |
| impeccable + taste | github.com/pbakaus/impeccable, github.com/Leonxlnx/taste-skill | Design critic and anti-generic rules; every page must pass before M1 is done | M1, M11 |
| shadcn MCP | ui.shadcn.com (MCP) | Correct, current shadcn/ui components | M1 |
| Playwright MCP | github.com/microsoft/playwright-mcp | Screenshots and click-through tests of every page | M1 onward |
| caveman | github.com/JuliusBrussee/caveman | Shorter replies during **build sessions only**, to stretch Claude Pro usage. Never on for research, scripts or gate debates | M0 onward, build sessions |

**Skip (and why)**

| Item | Reason |
|---|---|
| Perplexity connector | Removed: paid API; Claude Code's built-in search covers research |
| codex-plugin-cc | Needs a separate paid OpenAI/Codex plan |
| gstack, claude-skills (400+) | Overlap with superpowers; two workflow systems would fight over how sessions run |
| find-skills | Installs skills automatically, which breaks the "approved dependencies only" rule |
| financial-services, claude-for-legal, office skills, claude-seo | Not needed for this vertical (claude-seo can come back for the Navura website later) |
| Granola, Notion, Slack, Zapier, Shopify | Not part of this pipeline |
| Apify | Possible later for large archive scraping; not needed now |
| Stripe | Later, for client invoices in client mode (§16.2) |

**Rules that keep the core safe**
- Install every plugin and skill **at project scope** (inside the repo's `.claude/`), never globally, with the version or commit pinned in `DEPENDENCIES.md`.
- `CLAUDE.md` and `CONSTRAINTS.md` win over any plugin's instructions. The gate protocol (§9) and the Claude task queue (§14.1) are never skipped, even when a plugin suggests its own flow.
- A plugin is added in its own commit with a one-line reason in `DECISIONS.md`, so it can be removed with one revert.
- After adding any plugin, re-run the M1–M3 acceptance checks and the golden test (§16.2).

**Excluded:** flow-mcp (Flow refuses real people), lemo-opuscar, Manim, Motion Canvas, Three.js, MotionClone (non-photoreal), OBS.

---

## 7. Data model (`encounter/schemas.py`, pydantic)

### 7.1 Episode folder
```
episodes/<episode_id>/            # id = YYYYMMDD-<guest_slug>
├─ brief.json        # intake (7.2)
├─ factsheet.json    # research with source URLs
├─ slices.json       # 10 candidates scored, top 5 chosen
├─ script.json       # dialogue lines (7.3)
├─ guest/            # refs.jpg, reference_set/, voice/
├─ audio/            # dialogue.wav + per-line wavs + timings.json
├─ shots.json        # shot list (7.4)
├─ frames/           # first frames per shot (composited stills)
├─ clips/            # generated clips (raw, upscaled)
├─ broll/            # archive photos + rendered parallax clips
├─ render/           # titles, lower thirds
├─ out/              # episode_16x9.mp4, shorts/*.mp4, thumbs/*.png, post_copy.md
└─ gates/            # <stage>.options.json, <stage>.claude.json, <stage>.decision.json
```

### 7.2 `brief.json`
Every field: `{ "value": …, "source": "user" | "auto", "note": "…" }`.
Fields: `guest_name` (required), `guest_type` (human|object_brand|topic), `occasion`, `air_date`, `audio_language` (en default | te | hi | guest language), `extra_audio_tracks[]`, `duration_min` (3|5|10|15, default 10), `target_audience`, `platforms`, `context`, `key_message`, `must_include[]`, `must_avoid[]`, `facts_to_use[]`, `tone`, `cold_open_line`, `client_name`, `business_goal`, `cta_line`, `cta_link`, `product_mentions_max` (default 3), `guest_appearance_notes`, `guest_voice_notes`, `lighting_mood`, `props`, `music_mood`, `uploads[]`, `num_shorts` (default 8), `thumbnail_text`, `deadline`.

### 7.3 `script.json` line
`{ id, segment (cold_open|intro|reveal|slice_1..5|rapid_fire|outro), speaker (anchor|guest), text, emotion, audio_tags[], camera (A1..A6|broll), broll_ref?, est_seconds, fact_ids[] }`
Rule: every factual claim carries `fact_ids` that exist in `factsheet.json` or in `brief.context`.

### 7.4 `shots.json` shot
`{ id, start, end, type (talking|reaction|broll|insert|title), angle, speaker?, line_id?, source_frame, audio_in, duration ≤ 10.0 for talking, transition (cut|j_cut|l_cut), status (todo|generated|qa_pass|qa_fail|approved) }`

### 7.5 Gate files
- `<stage>.options.json`: `[{option_id, summary, artifact_paths[]}]`
- `<stage>.claude.json`: `{option_id, reason, written_at}`, written **before** the user is asked.
- `<stage>.decision.json`: `{user_pick, claude_pick, agreed, rounds:[{who, text}], final, decided_at}` and a one-line append to `DECISIONS.md`.

---

## 8. Stages (each = one module in `encounter/stages/` + one `.claude/skills/<stage>/SKILL.md`)

| # | Stage | Input → Output | How | Gate |
|---|---|---|---|---|
| 1 | Intake | web form / voice → `brief.json` | Web form (§11). Voice: browser records → `faster-whisper` → Claude Code maps transcript to fields. Empty fields filled with defaults, `source:auto` | G1 Brief |
| 2 | Guest resolver | brief → `guest_type`, embodiment plan | Claude Code classifies: human / object-brand (product as hero prop + persona) / topic (expert persona + heavy B-roll) | (part of G1) |
| 3 | Research | brief → `factsheet.json` | Claude Code web search + fetch: Wikipedia, Wikidata, official sites, archives, news. Every fact has a URL. Context fence applied | — |
| 4 | Slices | factsheet → `slices.json` | 10 candidates scored 1–5 on surprise, emotion, conflict, occasion fit, visual potential; top 5 | G2 Slices |
| 5 | Script | slices → `script.json` | ~150 wpm × duration. Blueprint: cold open 0:20, intro 0:40, reveal 0:20, 5 slices × ~85 s, rapid fire 0:50, outro 0:30. Natural speech, one hard question, each slice yields a 30–60 s standalone clip. Uses the episode's **format** from the rotation (§18.2) and passes the variety check against the last 5 episodes | G3 Script |
| 6 | Script QA | script → script (fixed) | Trace every claim to `fact_ids`; check must_include/must_avoid; check hook in first 15 s | — |
| 7 | Guest look | name → `library/guests/<slug>/reference_set/` | Gather 20–40 real images (Wikimedia Commons, official/press pages, user uploads), score (sharpness, frontal, resolution, era), pick best, restore/colourise if B&W, then make front / three-quarter / seated-in-studio references with the compositing job on RunPod or, when that fails, a Nano Banana Manual task; face-similarity check vs source | G4 Guest image |
| 8 | Voices | archive/desc → `guest/voice/` + `audio/dialogue.wav` | **Nithya:** her locked ElevenLabs voice ID. **Guest with no recordings:** ElevenLabs Voice Design from the Voice Director's description (age, era, region, personality). **Guest with real archive recordings** (public figures): never cloned on ElevenLabs; the **studio-grade archive chain** instead: (1) restore: yt-dlp → Demucs → DeepFilterNet → VoiceFixer → AudioSR (rebuilds high frequencies to 48 kHz); (2) pick the best 20–60 s as the timbre reference; (3) **generate clean, then convert**: each line is spoken first by a clean voice of matching age, accent and pace (ElevenLabs Voice Design, or F5-TTS), then converted to the guest's timbre with Seed-VC (OpenVoice v2 fallback; RVC when ≥ 10 min of audio exists); (4) approved lines become the next, cleaner reference; (5) both voices get the same mic EQ, compression and studio reverb. Dialogue assembled with natural gaps, interruptions and room tone. Heavy steps on RunPod | G5 Guest voice |
| 9 | Studio adapter + wardrobe | brief + guest → overlays + Nithya's outfit | **Wardrobe:** the Art Director picks Nithya's outfit from the episode's content, the guest's age, era and timeline, and the occasion (for example: handloom or khadi saree for a freedom-movement guest, silk saree for a festival, blazer for tech, business or brand guests). First choice comes from the wardrobe library (teal silk saree, rust kurta, maroon saree, maroon embroidered kurta, grey blazer, plus anything added later). **If nothing fits**, a new outfit is generated with **Gemini Nano Banana** from Nithya's references (face kept identical, only clothing changes): as a **Manual task** (no API): the system writes the prompt and picks the reference images, the owner generates in the Gemini app and uploads the results on the website's Manual tasks page, and they are saved to `library/wardrobe/<new_outfit>/`. New outfits get face-match checks and their own angle plates, then join the library for reuse. Also: lighting mood, backdrop card, table props, lower-third colour. Room geometry untouched | G6 Mood, props & outfit |
| 10 | Shot planner | script + timings → `shots.json` | Cut every 4–8 s; talking ≤ 10 s; reactions from anchor library during long answers; B-roll ~18%; J/L cuts | G7 Shot list |
| 11 | Frames | angles + guest refs → `frames/*.png` | Guest composited into each guest-angle plate (empty chair) (RunPod `composite` job; fallback rembg + colour match on Mac, or a Nano Banana Manual task). Anchor frames come straight from the locked angle plates | (in G8) |
| 12 | Shot generation | frames + line audio → `clips/` | Talking shots on RunPod (`talking_shot` job, InfiniteTalk 720p; Kaggle 480p as fallback) → Real-ESRGAN to 1080p. 2 variants only for close-ups and hero moments; wides, overs and inserts get 1 (a second only if QA fails). B-roll: archive photos → depth/parallax via HyperFrames. Inserts/cutaways: slow push-ins on the locked angle plates | G8 Shot picks |
| 13 | QA | clips → status | Face similarity vs reference (InsightFace/face_recognition), lip-sync sanity (audio energy vs mouth-open ratio), duration, black frames, colour drift. Fail → regenerate ≤ 3 times | — |
| 14 | Assembly | approved clips → `out/episode_16x9.mp4` | FFmpeg: timeline from shots.json, J/L cuts, one LUT, light grain, vignette, room tone, music only at cold open/transitions/outro, loudness −14 LUFS, HyperFrames titles/lower thirds; no captions | G9 Rough cut |
| 15 | Packaging | episode → shorts, thumbs, copy | 6–10 shorts (best moments, 9:16 face-track, no captions), 3 thumbnails, titles/descriptions/hashtags → `post_copy.md`; slot each into the release tracker | G10 Shorts & thumbs |

**Each SKILL.md contains:** purpose, inputs, exact commands, outputs, acceptance check, gate name, and failure fallbacks.

---

## 9. Gate protocol (`encounter/gates.py` + CLI)

```
enc gate <episode_id> <stage>
```
1. Show options (paths open in the web UI or Finder).
2. Verify `<stage>.claude.json` exists (Claude Code wrote it first) — refuse to continue if missing.
3. Ask user for their pick (blind).
4. Reveal Claude's pick + reason.
5. Same → write decision, advance.
6. Different → prompt user for "why" → save → Claude Code replies in chat with evidence → up to 2 rounds → user's final pick wins if still split.
**Quick accept:** for low-risk gates (G1, G2, G6, G7) the owner may tap "Accept Claude's pick" without a blind pick (logged as `quick_accept=true`). G3, G4, G5, G8, G9, G10 and Release always use the full blind two-pick.
7. Write `<stage>.decision.json` and append one line to `DECISIONS.md`:
   `2026-12-12 20260112-vivekananda G3 user=B claude=A final=B agreed=false reason="hook stronger"`

---

## 10. GPU bridge (`navura_core/gpu_bridge.py`): RunPod first, Kaggle fallback

One interface, `submit(job) → poll() → fetch()`, with two providers tried in `GPU_PROVIDER_ORDER` (default `runpod,kaggle`). The Producer moves to the next provider when one has no GPU free, no credit or quota left, or fails twice. **One episode = one provider and one resolution (§21.2):** an episode that starts on RunPod finishes there unless the whole batch is re-run elsewhere.

**Job manifest** (`gpu_jobs/<job_id>/job.json`): list of `{shot_id, kind (talking|composite|voice_convert|upscale), inputs[], out_name, resolution, seed}`. The job script loops the list, writes outputs and `results.json` with seconds per item (throughput logged to `MODELS.md`).

**RunPod flow** (Python SDK `runpod` + SSH):
1. Create or resume the pod (RTX 4090, PyTorch template, network volume with weights mounted) with `runpod.create_pod(...)`.
2. Upload the job folder over SSH (`rsync`).
3. Run the job script; stream its log into `gpu.progress` events.
4. Download outputs (`rsync`), then `runpod.stop_pod(...)`.
5. Write a `cost.gpu` event: seconds used × hourly rate.
Watchdog: any pod idle for 10 minutes is stopped; any pod still running at the daily cap is stopped.

**Before a batch starts**, the Producer estimates its cost from the M6 cost model and shows it on the System page; a batch above the remaining daily cap is split across days rather than started. **GPU stock:** a network volume is tied to one data centre, so create it in a data centre that lists RTX 4090 stock, and set a fallback list (`RUNPOD_GPU_TYPES=RTX 4090,RTX A6000,L40S`) in the same data centre; if none is free, wait 15 minutes, then fall back to Kaggle. **Volume size:** 80 GB (weights for Wan2GP/InfiniteTalk, Qwen-Image-Edit, Seed-VC, Real-ESRGAN, LivePortrait), ≈ $5.60/month.

**Kaggle flow** (fallback, free):
```bash
kaggle datasets version -p gpu_jobs/<job_id> -m "job <job_id>" --dir-mode zip
kaggle kernels push -p gpu_jobs/talking_shot/kaggle
kaggle kernels status <user>/encounter-talking-shot
kaggle kernels output <user>/encounter-talking-shot -p episodes/<id>/clips/raw
```
Kernel metadata: private, `enable_gpu: true`, `enable_internet: true`, `dataset_sources` = weights dataset + current job dataset. Batch many shots per run; stay inside the 12-hour session limit.

---

## 11. Local web app (superseded by §14; kept for the page list)

Pages:
1. **Intake** — all fields of §7.2 grouped (Basics, Story, Brand, Look & sound, Delivery). Each field: textbox + mic button (MediaRecorder → `/transcribe` → faster-whisper → fills that box). Top: "Speak the full brief" recorder (≤ 5 min) → transcript saved → Claude Code fills the form → user reviews. Uploads: images, logos, context PDF/doc.
2. **Review brief** — every `auto` field highlighted with its guessed value.
3. **Gate view** — options side by side (images, audio players, video players, text diffs), blind pick buttons, then reveal panel with Claude's reason and a "why" textbox.
4. **Episode board** — stage status per episode, links to outputs.

Superseded by §14 (events, Manual tasks). No LLM calls from the web app: it reads/writes files; Claude Code does the thinking.

---

## 12. Milestones (build order: frontend → backend → agents → production)

| M | Goal | Acceptance check |
|---|---|---|
| **M0** | Scaffold + setup check | Layout §3 (with the `navura_core/` + `verticals/encounter/` split, §16); 15 governance files; `CLAUDE.md` §4; `.gitignore` covers `.env`, `.venv`, `episodes/*/clips`, `*.wav`, `node_modules`; Part A plugins/skills/MCPs installed and pinned; `enc --help` and **`enc doctor`** run; pytest green |
| **M1** | **Frontend first** | Every page in §14.6 built in React against a **typed mock API** (MSW or fixtures that match the §14.4 OpenAPI contract), including live-timeline simulation, gate flow, Manual tasks upload, System page, light and dark themes, phone layout for gates. Passes the design rules in §20.1: Playwright screenshots of every page at 1440 px and 390 px reviewed by the Design Critic agent (Impeccable + Taste) with zero open findings; Lighthouse accessibility ≥ 95; owner approves the look at gate G-UI |
| **M2** | **Backend** | FastAPI implements the §14.4 contract exactly (OpenAPI generated, frontend types generated from it); SQLite events + SSE; localhost-only access with the same-origin check (§14.5); Sheets mirror (§15); cost ledger and spend cap; GPU bridge and ElevenLabs client with health checks (stubbed jobs); frontend switched from mocks to the real API with no UI changes; restart-resume works; job queue, pools and scheduler pass the 3-episode test (§23.5); pytest + Playwright end-to-end green |
| **M3** | **Agents** | LangGraph graph (§14.2) with stub stage nodes; Claude task queue; gate protocol; Manual tasks; agent company (§19): agent files, reviewer nodes, Council at G3/G9/Release; dry run on a stub episode where every agent, reviewer and gate fires once and appears on the timeline and in Sheets; then two stub episodes side by side (§23.5) |
| **M4** | Lock assets | Only the A6 files used; watermark removed on `w*.png`; angle plates A1–A6, cutaway and empty wide made from `plate_master.png` + anchor refs (via Nano Banana Manual tasks), approved at gate G0, hashed in `CONSTRAINTS.md`; every plate passes the 180-degree, eyeline, no-occlusion and light-direction checks (§21.1–21.2) |
| **M5** | Voices | Nithya's voice designed with ElevenLabs from her clip's style, 3 candidates, owner picks at G5, voice ID locked; 3 English test lines; a 60 s two-speaker dialogue in English; the archive-guest chain (§8, stage 8) runs end to end on one public-domain recording; costs logged |
| **M6** | Talking-shot test (RunPod trial) | 10 s of Nithya speaking an ElevenLabs line from her A3 close plate at 720p on RunPod; pod auto-stops; GPU seconds and $ logged; 1080p upscale; talking head composited over the static plate (§21.2); **cost model written to MODELS.md:** GPU seconds per finished second of video, $ per finished minute, and the projected $ and calendar days for one 10-minute episode; owner rates realism 1–5 → decide to top up RunPod or switch to Kaggle |
| **M7** | 60-second scene | Cold open + intro + reveal without a guest: talking shots, reaction, insert, cutaway, lower third, assembled; passes C2–C6 and every rule in §21; becomes the golden test |
| **M8** | Reaction library | ~40 LivePortrait loops for A3 and A5, approved at a gate |
| **M9** | Full episode | Stages 1–15 end to end for the first guest the owner names; 10 minutes (or 5 if M6 throughput or the spend cap demands) |
| **M10** | Packaging | Shorts bake-off, 8 shorts, 3 thumbnails, `post_copy.md` with the label checklist, OpenMotion end card, release-tracker rows; show name locked |
| **M11** | Final polish | Website re-audited against the real M9 episode (design rules §20.1, accessibility, performance); HANDOVER.md written as the operating manual |

---

## 13. Start the build: 10 phases, one after another (owner decision: serial, not parallel)

> **Update 2026-12-12 (owner):** the code for M1 (website), M2 (backend), M3 (agents) and the M4–M8 media/GPU code is now built **in parallel** by four agents, each in its own worktree, against the shared contract `navura_core/contract.py`; ownership and rules in `docs/handoff/README.md`. Owner-only steps (gates, keys, Manual tasks, GPU trial) still follow the phase order.

Each phase starts only when the previous one is done. At the end of every phase Claude Code commits, pushes, updates HANDOVER.md and stops to show the result; the owner says "next phase" to continue. Paste the prompt in each phase into Claude Code (started in `~/navura/encounter` with `claude --permission-mode acceptEdits`, after `caffeinate -dims &`).

| Phase | Name | Who | What happens | Done when |
|---|---|---|---|---|
| **0** | Buy and accounts | Owner (browser) | Everything in A1 and A2: ElevenLabs Starter, RunPod $10, Hugging Face token, Kaggle phone-verified + token, Gemini app logged in | Every key copied somewhere safe (not in chat) |
| **1** | Setup | Claude Code + owner | Repo cloned and the work branch checked out (§2.2); installs A3; plugins/skills/MCPs A4; `.env` A5 (keys asked one at a time); `.claude/settings.json` allow/deny lists; `scripts/build_loop.sh`; M0 scaffold; `enc doctor` | `enc doctor` green for everything up to M1 |
| **2** | Website (frontend) | Claude Code; owner approves the look | M1: every page against the mock API, design rules §20.1, screenshots, Lighthouse | Owner approves at G-UI |
| **3** | Backend | Claude Code | M2: API, events + live timeline, Google Sheets log (owner pastes `Code.gs` into Apps Script), cost ledger, job queue and pools (§23), GPU bridge stubs | Website runs on the real backend; 3-episode stub test passes |
| **4** | Agents | Claude Code | M3: LangGraph graph, agent company (§19), reviews, Council, gates, Manual tasks | Stub episodes run every agent and gate once, visible on the timeline and in Sheets |
| **5** | Studio lock | Owner (Nano Banana) + Claude Code | M4: watermark removed; angle plates A1–A6, cutaway, empty wide (Manual tasks); 180-degree and continuity checks | Owner approves at G0; plates hashed and locked |
| **6** | Voices | Claude Code + owner | M5: Nithya's voice designed (3 candidates), archive voice chain tested, 60 s English dialogue | Owner picks Nithya's voice at G5; voice ID locked |
| **7** | GPU test + first scene | Claude Code + owner | M6: 10 s talking-shot test on RunPod (Kaggle 480p for comparison), cost model written; M7: 60-second scene (golden test) | Owner rates realism; RunPod top-up or Kaggle decided; 60 s scene passes §21 |
| **8** | Full episode | Claude Code + owner at gates | M8 reaction library; M9 stages 1–15 for the first guest the owner names | Owner approves the rough cut at G9 |
| **9** | Packaging, release, polish | Claude Code + owner | M10: Shorts, thumbnails, post copy, label checklist, release-tracker rows, show name; M11: website re-audit, HANDOVER.md | Owner approves at G10 and the Release gate |

**Prompt for each phase** (replace N):
> Read ENCOUNTER_BUILD_SPEC.md and HANDOVER.md. Do Phase N of §13 only, following CLAUDE.md and using Superpowers to plan and test. When its "Done when" check passes, commit, push, update HANDOVER.md, and stop to show me the result. If you need me (a key, a gate, a Manual task), ask and wait.

**Rules for tonight**
- `SPEND_CAP_USD_PER_DAY=10` for tonight only (phases 7–8); set back to 3 afterwards.
- If the Claude Pro limit hits, Claude Code writes HANDOVER.md first; after the reset, run the same phase prompt again and it continues from HANDOVER.md (the build loop can do this automatically).
- Keep `http://127.0.0.1:8787` open from Phase 3 onward to answer gates and Manual tasks.
- Parallel episodes (§23) are built into the system, but the build itself runs one phase at a time.

---

## 14. Agent graph, event log and tracking website (M1 frontend, M2 backend, M3 agents)

This replaces the simpler web app in §11. §11's pages still exist, now inside this site.

### 14.1 Who does what

| Layer | Tool | Job |
|---|---|---|
| Orchestration | **LangGraph** (`langgraph`, `langgraph-checkpoint-sqlite`) | One `StateGraph` per episode. Each stage in §8 is a node. Gates use LangGraph `interrupt()`; the website resumes with `Command(resume=…)`. A `SqliteSaver` checkpointer saves state, so a crash or restart resumes at the exact node |
| Thinking (LLM work) | **Claude Code** (Claude Pro) via a **Claude task queue** | Nodes that need an LLM (research, slices, script, script QA, shot planning, Claude's gate pick, debate replies) do not call any API. They write a task, emit an event, and `interrupt()`. Claude Code picks the task up with `enc claude next`, does the work and writes the result with `enc claude done <task_id>`. The backend then resumes the graph |
| Optional small LLM | Groq free tier (LangChain `ChatGroq`) | Only for bulk, non-creative chores (field tagging, translation drafts). Off by default. Never for script or gate picks |
| Tools | Python functions (§6 tools) | Deterministic nodes: ffmpeg, Whisper, Demucs, ElevenLabs calls, GPU bridge submit/poll/fetch, QA |
| Backend API | **FastAPI** + Uvicorn | REST + Server-Sent Events (SSE). Binds to `127.0.0.1:8787` only |
| Event store | **SQLite** (`data/encounter.db`, WAL mode) | Append-only `events` table + tables for episodes, gates and claude_tasks |
| Website | **React + TypeScript + Vite**, **Tailwind CSS**, **shadcn/ui** (Radix primitives), **TanStack Query** (server state), **TanStack Table** (event lists), `EventSource` for live SSE, **lucide** icons, **Inter** font. Served by FastAPI in production build; `pnpm dev` while building | Pages in §14.6; design rules in §20 |
| Access | No login (owner decision): localhost only + same-origin check | §14.5 |

### 14.2 Graph

```
intake → resolve_guest → [G1 brief] → research* → slices* → [G2 slices] → script* → script_qa* → [G3 script]
→ guest_look → [G4 guest image] → voices → [G5 guest voice] → studio_adapter → [G6 mood & props]
→ shot_plan* → [G7 shot list] → frames → shot_gen (RunPod / Kaggle) → qa ⟲ (≤3 retries) → [G8 shot picks]
→ assemble → [G9 rough cut] → package → [G10 shorts & thumbs] → [Release] → done
```
Every author node is followed by its reviewer node (§19.2); the Council runs before G3, G9 and Release.
`*` = node creates a Claude task. `[Gx]` = gate node (`interrupt()`). Conditional edges: QA failure → back to `shot_gen` for that shot only; gate "redo" → back to the stage node with the user's note in state.

**State (`EpisodeState`, pydantic):** `episode_id`, `stage`, `brief`, paths to every artifact in §7.1, `gate_decisions`, `retry_counts`, `notes_from_user`, `errors`. **Rule:** state holds paths, never big blobs.

### 14.3 Events

Every node runs inside one wrapper, `with step(episode_id, stage) as ev:`, that emits events automatically. Nodes add their own events for data handoffs and progress.

**`events` table:** `id` (ULID), `ts` (UTC ISO), `episode_id`, `run_id`, `stage`, `type`, `actor` (user|claude|system|gpu), `status` (ok|warn|error), `summary` (one human sentence), `payload` (JSON, ≤ 32 KB), `artifacts` (JSON list of paths), `duration_ms`, `parent_id`.

**Event types:**

| Type | When |
|---|---|
| `episode.created` | Brief saved |
| `stage.started` / `stage.progress` / `stage.completed` / `stage.failed` | Node wrapper |
| `data.handoff` | A node passes an artifact to the next: `{from, to, path, bytes, sha256, schema}` |
| `claude.task_created` / `claude.task_claimed` / `claude.task_completed` | Task queue |
| `gate.opened` / `gate.user_picked` / `gate.claude_revealed` / `gate.why` / `gate.reply` / `gate.decided` | Gate flow |
| `gpu.submitted` / `gpu.progress` / `gpu.completed` / `gpu.failed` / `gpu.pod_stopped` | GPU bridge, with provider (runpod or kaggle) and GPU seconds |
| `cost.gpu` / `cost.voice` | Every paid call: provider, units, USD |
| `manual.requested` / `manual.uploaded` / `manual.approved` | Manual tasks (Nano Banana) |
| `review.requested` / `review.passed` / `review.changes_requested` | Agent reviews (§19) |
| `qa.passed` / `qa.failed` | QA node, with scores |
| `graph.resumed` / `graph.interrupted` | LangGraph |

Never put secrets, tokens or passwords in an event.

### 14.4 API (all under `/api`; no login, see §14.5)

| Method + path | Does |
|---|---|
| `GET /health` | Liveness, DB, RunPod and Kaggle reachable, ElevenLabs key valid, disk free, spend today vs cap |
| `POST /episodes` | Create from a brief (form or voice), start the graph thread |
| `GET /episodes` · `GET /episodes/{id}` | List and detail, with current stage and state |
| `POST /episodes/{id}/run` | Advance the graph until the next interrupt |
| `GET /episodes/{id}/gates/{stage}` | Options (Claude's pick stays hidden until the user picks) |
| `POST /episodes/{id}/gates/{stage}/pick` | Blind pick → reveal Claude's pick |
| `POST /episodes/{id}/gates/{stage}/why` | User's reason → creates a Claude task for the reply |
| `POST /episodes/{id}/gates/{stage}/decide` | Final decision → `Command(resume=…)` |
| `POST /transcribe` | Audio → text (faster-whisper) for the mic buttons |
| `GET /manual-tasks` · `POST /manual-tasks/{id}/upload` · `POST /manual-tasks/{id}/done` | Nano Banana and other owner tasks; upload stores files and resumes the graph |
| `GET /events?episode_id=&since=&type=` | History |
| `GET /events/stream?episode_id=` | Live SSE feed |
| `GET /claude-tasks?status=pending` · `POST /claude-tasks/{id}/complete` | Queue (the CLI uses these too) |
| `GET /artifacts/{episode_id}/{path}` | File serving (images, audio, video, JSON), only inside `episodes/` and `library/` |

### 14.5 Access (no login — owner decision, 2026-12-12)

- **No password, no login page, no session.** The owner is the only user, on their own Mac.
- The server binds to `127.0.0.1` only, so nothing outside the Mac can reach it.
- **Same-origin check** (protects against other websites in the same browser calling `localhost`): every request that changes something (`POST`, `PUT`, `DELETE`) must carry an `Origin` header equal to the site's own (`http://127.0.0.1:8787`, or the Vite dev server in development); the server also rejects any `Host` other than `127.0.0.1:8787` / `localhost:8787` (DNS-rebinding guard). No cookies, no tokens; the owner never sees it.
- For phone access later: Cloudflare Tunnel with Cloudflare Access (free tier) in front, which brings its own sign-in; never an open port.
- **Future multi-user (client mode, §16.2):** add login then, plus a `users` table and an `owner_id` on episodes.

### 14.6 Website pages

1. **Episodes** — cards with the current stage, the last event and a Run button.
2. **New episode** — the intake form from §7.2: typed fields, a mic button per field, a "Speak the full brief" recorder and uploads.
3. **Episode timeline** (main screen) — a live vertical event feed (SSE), filterable by stage, type and actor. Click an event to see its JSON payload and to preview its artifacts inline (image, audio, video, JSON, diff). A stage bar on top shows done, running, waiting for you, waiting for Claude, and failed.
4. **Gate** — options side by side, blind pick, then the reveal panel, the "why" box, Claude's reply when it arrives, and Decide.
5. **Claude tasks** — pending and done tasks with their inputs and outputs. This is also how you see what Claude Code is working on.
6. **Manual tasks** — Nano Banana jobs: prompt with a copy button, reference images to download, a drop zone to upload results (several at once), and a status. Upload resumes the paused graph (`interrupt()` → `Command(resume=…)`). Events: `manual.requested`, `manual.uploaded`, `manual.approved`. Also used for anything else only the owner can do.
7. **System** — health, GPU seconds and $ spent today and this week vs the cap (from `gpu.*` and `cost.*` events), ElevenLabs credits left, disk use, last errors, and the channel metrics in §18.3.

### 14.7 CLI additions

```
enc web                      # start the API and website on 127.0.0.1:8787
enc claude next              # print the oldest pending Claude task (JSON + instructions)
enc claude done <task_id> <result.json>
enc events tail [--episode]  # live events in the terminal
enc graph run <episode_id>   # the same as the Run button
enc doctor                   # setup and health check (Part A9)
enc gpu status               # running pods, today's spend
enc gpu stop-all             # kill switch: stop every RunPod pod now
```

### 14.8 Dependencies to add (DEPENDENCIES.md)

`langgraph`, `langgraph-checkpoint-sqlite`, `langchain-core`, `langchain-groq` (optional), `fastapi`, `uvicorn[standard]`, `sse-starlette`, `python-ulid`, `jinja2`, `python-multipart`, `httpx` (Sheets writer and tests); `gspread` and `google-auth` only if the optional service-account writer is used.

---

## 15. Google Sheets log mirror (part of M2)

SQLite stays the source of truth. Google Sheets is a **readable mirror** for the owner: every event is also written to one workbook, with one tab per day.

### 15.1 Workbook

- Name: **`Navura Media - The Encounter - Logs`**
- Tabs:
  - `README`: column meanings, the timezone (IST), and a link back to the website.
  - `Daily summary`: one row per day with events, errors, episodes advanced, gates decided, Claude tasks done, GPU seconds, USD spent and the first and last event time.
  - **One tab per day**, named `YYYY-MM-DD` in IST (for example `2026-12-12`), created on the day's first event and placed after `Daily summary`, newest first.
- Columns of a day tab:

| Time (IST) | Episode | Stage | Event type | Actor | Status | Summary | Duration (s) | Artifacts | Event ID |
|---|---|---|---|---|---|---|---|---|---|

  The full JSON payload stays in SQLite; the `Event ID` links back to `/api/events/<id>` on the site. The header is frozen, and status cells are coloured (ok green, warn yellow, error red).
- Rollover: start a new workbook each calendar year (`… Logs 2027`) so one file never gets heavy.

### 15.2 Setup (one time, no Google Cloud project needed)

The log is written through a small **Google Apps Script web app** attached to the workbook, so only a Google account and the Sheet are needed.

1. Create the workbook `Navura Media - The Encounter - Logs` in Google Drive.
2. In the Sheet: **Extensions → Apps Script**, paste `navura_core/sheets_log/Code.gs` (written in M2). It exposes `doPost(e)` that:
   - checks a shared secret sent with every request (`LOG_SECRET`, stored in Script Properties, never in the repo);
   - takes a batch of rows, creates today's `YYYY-MM-DD` tab if missing, appends all rows in one `setValues` call, and updates `Daily summary`;
   - uses `LockService` so two batches never write at once.
3. **Deploy → New deployment → Web app**, execute as *Me*, access *Anyone with the link* (the secret protects it). Copy the web app URL.
4. `.env`: `SHEETS_LOG_URL=<web app URL>`, `SHEETS_LOG_SECRET=<same secret>`, `SHEETS_LOG_ENABLED=true`.

### 15.3 Writer (`navura_core/sheets_log/writer.py`)

- Events go into an on-disk outbox (`data/sheets_outbox.jsonl`). A background task sends a batch **every 30 seconds, only when there are new events**, as one HTTPS POST (`httpx`) to the web app.
- Apps Script has daily execution quotas, so the writer never sends per event: batching keeps a busy day to a few hundred calls at most.
- On a network error, a non-200 response or a script error: exponential backoff; rows stay in the outbox until the script confirms how many it wrote. After offline periods, rows go out in order.
- If Sheets is unreachable, the pipeline never waits; the site shows a "Sheets mirror: behind by N events" badge.
- Never send secrets, tokens, file contents or full payloads; only the columns in §15.1.
- Optional later: a service-account writer (`gspread`) behind the same interface, if volume ever outgrows Apps Script.

### 15.4 Acceptance (added to M2)

Running the stub graph creates today's tab and the summary row within 15 seconds; pulling the network for a minute and reconnecting fills the gap in order; a forced 429 (test double) retries without losing rows.

---

## 16. Built for more verticals (do this from M0)

The Encounter is vertical 1 of 10. Everything not specific to podcasts goes into a shared core, so vertical 2 starts at "write its stages", not "build a platform".

### 16.1 Split

```
navura_core/        # shared by every vertical
  events.py  gates.py  claude_queue.py  graph_runtime.py  sheets_log.py
  gpu_bridge.py  cost_ledger.py  media/ (ffmpeg, upscale, watermark)
  voice/ (yt-dlp, demucs, whisper, clone)  web/ (site shell, timeline, gate UI)
verticals/
  encounter/        # this spec: stages, schemas, skills, GPU job scripts, templates
  <next_vertical>/  # same shape
```
Wherever this spec says `encounter/<module>` for a shared piece (events, gates, GPU bridge, voice, media, web), it lives in `navura_core/`. A vertical registers itself with `register_vertical(name, graph_builder, intake_schema, gates)` and appears automatically on the website and in its own Sheets workbook (`Navura Media - <Vertical> - Logs`).

### 16.2 Things that are easy to forget (all in scope)

| Item | What to do | Milestone |
|---|---|---|
| Versions in every event | Each event carries `git_sha`, `skill_version` and `model_versions`, so a good or bad episode can be traced to exactly what made it | M2 |
| Golden test episode | A 60-second fixed test (M7 scene) re-run after any change to stages, models or skills; compare durations, face-similarity scores and loudness against stored values | M7 onward |
| Backups | Nightly copy of `data/encounter.db`, `library/` and approved `out/` to iCloud Drive; keep 14 days. Raw clips are disposable | M2 |
| Disk guard | Models plus episodes fill 512 GB fast. The System page warns at 80 GB free; `enc clean <episode>` deletes raw clips after final approval | M2 |
| Cost ledger | Every RunPod job and ElevenLabs call writes a `cost.*` event; the Daily summary shows GPU seconds and $ spent; GPU work stops at `SPEND_CAP_USD_PER_DAY` | M2 |
| Platform toggles at upload | Packaging writes a checklist per platform into `post_copy.md`, including YouTube's altered or synthetic content setting, so uploads follow each platform's current rules and reach isn't throttled | M10 |
| Analytics loop | After posting, pull views and watch time at 48 hours (manually at first, YouTube Analytics API later) into the release tracker; after 4 weeks, re-rank posting slots from real data | after M10 |
| Upload automation | YouTube Data API upload with schedule time from the release tracker (free quota); Instagram stays manual until a supported route is chosen | later |
| Client mode | Login added then (§14.5), multi-user, per-client workspaces, client gate view (they approve gates 3, 9 and 10 only), invoice row in Sheets | later |

---

## 17. Reliability without Kubernetes

One owner, one Mac, one rented GPU at a time: Kubernetes would add cost and moving parts without fixing the real failure points (a GPU job failing, a pod left running, the Mac sleeping). Reliability comes from these instead:

| Failure | Protection |
|---|---|
| Server or Mac crashes mid-episode | LangGraph `SqliteSaver` checkpoints after every node; `enc web` restarts and resumes at the exact node |
| Server stops when the terminal closes | macOS `launchd` agent (`~/Library/LaunchAgents/media.navura.encounter.plist`, `KeepAlive=true`) starts it at login and restarts it if it dies; `caffeinate` during long runs so the Mac doesn't sleep |
| A node fails halfway | Every node is idempotent: it writes to a temp path and renames on success, so a re-run never leaves half files |
| GPU job fails | Job manifest records which items finished; re-submit only the missing ones; after 2 RunPod failures, switch that job to Kaggle |
| Pod left running (money leak) | Stop after every batch; 10-minute idle watchdog; hard stop at the daily spend cap; System page shows any running pod in red |
| Google Sheets down | Outbox queue (§15.3) |
| Disk full | Disk guard (§16.2) |
| Lost data | Nightly iCloud backup (§16.2); git for code and specs |
| "Works on my Mac only" | `requirements.lock` + `package-lock.json`; optional `docker compose` file for the API and website only (not for GPU work) |

**When to move up:** more than one machine or more than ~3 clients producing at once → containers on one rented VM with a managed queue. Kubernetes only after that, if ever.

---

## 18. Platform rules, monetization and reach (Packaging and the Episode blueprint must follow this)

### 18.1 What the platforms say (checked Dec 2026)

- **YouTube monetization:** YouTube's July 2026 guidance names three kinds of "inauthentic content" that can't be monetized: generic, repetitive or template-based content; off-putting content; and AI personas discussing sensitive topics such as health, finance and legal matters. AI itself is allowed when the creator adds a real transformative spin.
- **YouTube labels:** realistic AI content must be disclosed with the "Altered content" setting at upload. YouTube says disclosure doesn't limit audience or monetization.
- **Instagram (from 2 Dec 2026):** unlabelled realistic AI posts lose recommendations, and repeat offenders lose recommendations for the whole profile. Accounts featuring an AI-generated person need the "AI-generated profile" label; labelled accounts keep their reach. Facebook uses an "AI-generated Page" label the same way.
- **YouTube Partner Program:** from 1 Feb 2027, new channels need 1,000 subscribers plus 8,000 watch hours in 12 months or 20 million Shorts views in 90 days.

### 18.2 What changes in the pipeline

| Risk | Change |
|---|---|
| "Template-based" demonetization (same studio, same anchor, same structure every week) | **Format rotation:** 5 episode formats that share the studio but differ in structure: Classic Interview, Hot Seat (tough questions only), Myth vs Fact, Viewer Questions (from comments), and One Day in Their Life (B-roll-led story). A **variety check** at the Script gate compares the new episode with the last 5 (cold-open type, slice structure, music, B-roll style) and blocks near-copies |
| Low originality | Every episode carries visible research: on-screen source cards for key facts and a sources list in the description. Scripts must include one argument, one surprising fact and one modern connection that a template can't produce |
| AI persona on sensitive topics | **Hard rule:** Nithya and AI guests never give health, finance, investment or legal advice. Brand episodes in those sectors use history, story and brand values only, or a real human expert's recorded voice. The Script QA stage flags these words automatically |
| Missing labels | Packaging makes a per-platform checklist that must be ticked at Gate G10 before anything is scheduled: YouTube "Altered content = Yes"; Instagram AI label on every post plus the "AI-generated profile" label on the account; Facebook "AI-generated Page" label |
| Human presence | A short human element strengthens originality: the owner's real voice in a 10-second "editor's note" at the end of each long-form episode, and a monthly behind-the-scenes Short about how the show is researched |
| Content ID claims (ad money goes to the claimant) | Archive speeches and interviews are used only as voice-cloning references, never in the final mix. Music only from the YouTube Audio Library or other royalty-free sources. B-roll from Wikimedia Commons public-domain files or the show's own renders |
| Channel not ready on launch day | Before the first upload: YouTube channel phone-verified (needed for custom thumbnails), 2-step verification on, AdSense linked when eligible; Instagram switched to a Professional (Creator) account so Reels insights and scheduling work |

### 18.3 Business plan for monetization

- **Money in the first 60 days comes from brand clients, not ad revenue.** The channel is the portfolio. Track brand leads in the release tracker.
- **Offer (Sales agent drafts with Hormozi Skills, owner sets the prices at a gate before any outreach):** three packages: a single brand episode; an episode plus 8 Shorts; a monthly series. Each with what's included, turnaround, revisions and price in ₹.
- **Proof before pitching:** 2 spec episodes about well-known Indian brands' founding stories (not paid, not claimed as sponsored) + a one-page pitch site, then outreach to a 50-brand list in batches of 10 per week.
- **Capacity:** ElevenLabs Starter ≈ 3 episodes/month and the $3/day GPU cap set the pace. Plan **one long-form episode every 2 weeks** plus Shorts until the M6 cost model and first paid client justify ElevenLabs Creator and more GPU; the release tracker's long-form slots follow this pace.
- **Targets to review every 2 weeks:** episodes shipped, Shorts views, subscribers, brand leads contacted / replied / paid.
- **YouTube ad revenue route:** long-form watch hours (10-minute episodes count; Shorts watch time doesn't). Shorts drive subscribers and discovery.
- **Weekly metrics on the website's System page:** subscribers, long-form watch hours toward 8,000, Shorts views, average view duration, Shorts swipe-away rate, and Instagram non-follower reach (falls if labels are missed).

---

## 19. Navura Media as an agent company (CEO to release)

The pipeline is run by a team of Claude Code **subagents**, each with one job, its own skills and its own reviewer, like a real studio plus software team. Every subagent is a file in `.claude/agents/<name>.md` (role, inputs, outputs, tools, skills, who reviews it). LangGraph (§14) decides **when** each agent runs; the agent files decide **how** it works. The owner is the Board: final say at every gate.

### 19.1 Org chart

```
Board (owner) ── final decision at every gate
 └─ CEO agent ── weekly goals from the release tracker, assigns work, escalates disagreements
     ├─ Content studio
     │   ├─ Showrunner (creative director) ── owns format rotation and episode quality
     │   ├─ Trend Scout ── what people are talking about this week
     │   ├─ Research Desk: Researcher + Fact-Checker
     │   ├─ Writers' Room: Head Writer + Script Editor + Humanizer
     │   ├─ Voice Director ── voice design, archive voice chain, delivery, pronunciation
     │   ├─ Art Director + Continuity Supervisor ── studio plates, guest look, face drift
     │   ├─ Producer ── shot plan, GPU jobs (RunPod/Kaggle), schedule, cost ledger
     │   ├─ Editor + Motion Designer ── assembly, titles (HyperFrames)
     │   └─ QA & Standards ── golden test, platform rules (§18), labels
     ├─ Growth
     │   ├─ Social Media Manager ── shorts, hooks, posting copy, release tracker
     │   └─ Sales (BD) ── brand pitches, spec episodes, outreach (later: CRM, invoices)
     ├─ Release Manager ── final checklist, schedules the release, writes the release note
     └─ Engineering (builds and runs the software)
         ├─ Tech Lead / Architect ── owns this spec and ARCHITECTURE.md
         ├─ Backend Engineer ── navura_core, LangGraph, API, GPU bridge
         ├─ Frontend Engineer ── website (§14.6)
         ├─ QA Engineer ── pytest, Playwright tests of the website
         ├─ DevOps ── launchd service, backups, disk guard, Sheets mirror
         └─ Code Reviewer ── reviews every diff before commit
```

### 19.2 Who reviews whom (no agent approves its own work)

| Work | Author | Reviewer | Gate |
|---|---|---|---|
| Fact sheet | Researcher | Fact-Checker (opens every source URL) | — |
| Top 5 slices | Head Writer | Showrunner + Trend Scout | G2 |
| Script | Head Writer | Script Editor, Fact-Checker, QA & Standards (sensitive-topic and variety checks), then the **Council** | G3 |
| Guest look | Art Director | Continuity Supervisor (face match) | G4 |
| Voices | Voice Director | Script Editor (pronunciation, delivery) | G5 |
| Shot list | Producer | Editor + Showrunner | G7 |
| Shots | Producer (GPU bridge) | Continuity Supervisor (drift, lip-sync) | G8 |
| Rough cut | Editor + Motion Designer | Showrunner, QA & Standards, then the **Council** | G9 |
| Shorts, thumbnails, copy | Social Media Manager | Showrunner + Humanizer | G10 |
| Release | Release Manager | QA & Standards (labels, Content ID-safe audio, checklist), then the **Council** | Release gate |
| Code | Backend / Frontend Engineer | Code Reviewer + QA Engineer (tests must pass) | Commit |
| Architecture changes | Tech Lead | CEO + Code Reviewer | DECISIONS.md |

**Council** (used only at G3, G9 and Release, to save Claude Pro usage): 3 advisors (Showrunner, QA & Standards, Social Media Manager) each write a short verdict, and the CEO acts as chairman and writes Claude's pick. That pick goes into the normal two-pick gate with the owner (§9). Pattern adopted from the council skills below, run inside Claude Code with no extra APIs.

Every review is an event (`review.requested`, `review.passed`, `review.changes_requested`), so the website timeline and the Sheets log show who reviewed what and why.

### 19.3 Skills and tools per team (from the shared screenshots)

**Adopt now** (project scope, pinned, own commit, §6.1 rules apply):

| Team | Skill / tool | Repo | Job here |
|---|---|---|---|
| Engineering | Superpowers | obra/superpowers | Plan and test before code (already adopted) |
| Engineering | Context7 | upstash/context7 | Current library docs (already adopted) |
| Engineering | Subagent library | VoltAgent/awesome-claude-code-subagents | Starting templates for the engineering agents' `.md` files, edited to this spec |
| Engineering | The Agency | msitarzewski/agency-agents | Starting templates for content and growth agents, edited to this spec |
| Engineering / QA | Playwright MCP | microsoft/playwright-mcp | QA Engineer opens the website and tests every page and gate flow |
| Engineering | Skills by Anthropic | anthropics/skills | skill-creator, frontend-design (already adopted) |
| Board | Council skill | aiwithremy/claude-skills-llm-council (llm-council) | Advisors + chairman pattern for the Council, run with Claude only |
| Design | Impeccable | pbakaus/impeccable | Design critic for the website |
| Design | Taste | Leonxlnx/taste-skill | Keeps the website and thumbnails from looking generic |
| Design | Archify | tt-ali/archify | Clickable system diagram for ARCHITECTURE.md |
| Research | Last 30 Days | mvanhorn/last30days-skill | Trend Scout: what people said this month about a guest or topic |
| Research | Agent Reach | Panniantong/Agent-Reach | Trend Scout: reads YouTube, Reddit and X for audience questions (feeds the "Viewer Questions" format) |
| Content | Humanizer | blader/humanizer | Removes the AI tone from scripts, descriptions and post copy |
| Content / Growth | Social Media Skills | charlie947/social-media-skills | Hooks, Reels and Shorts structure, posting copy |
| Content / Growth | Viral Content skills | vyralcontent/content-skills | Hooks grounded in videos that already performed |
| Content | HyperFrames | heygen-com/hyperframes | Titles, lower thirds, motion (already adopted) |
| Growth | Marketing Skills | coreyhaines31/marketingskills | Copy and the client pitch page (already adopted) |
| Sales | Hormozi Skills | alexsmedile/hormozi-skills | Package offers for brand clients |
| Sales | Cold Outreach | rediumvex/hormozi-sales-cold-outreach | Outreach messages for the 50-brand pitch list |
| Office | Caveman | JuliusBrussee/caveman | Short replies in build sessions only (already adopted) |
| Content | OpenMotion | (from the @maxjohnscn list) | Rebuilds a reference video as an editable motion project: used once to recreate the "Podcasts by Navura / A Navura Media Original" end card from `nithya_voice_ref.mp4` as a HyperFrames template |
| Engineering | Awesome Video Skills | (from the @maxjohnscn list; 180+ video repos sorted by type) | Reference catalog the Tech Lead checks first when an agent needs a video skill that isn't listed here |

**Later** (when the need is real): Postiz (gitroomhq/postiz-app, self-hosted scheduler, when posting is automated), Twenty CRM (twentyhq/twenty, when clients arrive), Stripe agent toolkit (invoices), claude-seo / claude-blog (Navura website), Google Analytics and Search Console MCPs, Claude Ads / Meta Ads MCP (when running paid promotion), claude-mem (if HANDOVER.md stops being enough).

**Skip**: Open Generative AI / Open Higgsfield and Generative-Media-Skills (Anil-matcha, SamurAIGPT: a studio UI and skills that call the paid MuAPI service for every generation; we already run the same open models — Wan-based InfiniteTalk, Qwen-Image-Edit — directly on RunPod/Kaggle, and its text-to-video B-roll breaks the locked-studio realism rule. Kept only as a paid last resort if every open lip-sync model fails M6), Ghost Editor (turns raw camera takes into reels; we don't film raw takes), Motion Skills (overlaps HyperFrames), Three.js skills (3D style breaks the realistic look), karpathy/llm-council and Exa/Firecrawl (paid APIs), ElevenLabs MCP (the pipeline calls the ElevenLabs API directly), Remotion (HyperFrames covers it), n8n / Activepieces / Composio / browser-use (LangGraph already orchestrates; browser-use needs an LLM API), Graphify, Ponytail (overlaps Superpowers), Diagram Design (overlaps Archify), Google Workspace MCP (Sheets goes through Apps Script), Wondel and Hormozi Audit (not needed yet), Knowledge Work plugins, Shopify, Resend, PostHog, AI Marketing packs (overlap Marketing Skills), GEO-SEO / Open SEO / DataForSEO (later, website only).

Rule: if an agent needs a skill that isn't listed, the Tech Lead searches for it, writes the reason in DECISIONS.md, and adds it only after the owner approves at the next gate.

### 19.4 Usage budget (Claude Pro)

Subagents share the same Claude Pro limit. So: the Council runs at 3 gates only; reviewers read summaries and diffs, not whole files; Caveman is on for engineering sessions; the CEO agent runs once per day (morning plan) and once per episode (kickoff), not continuously.

### 19.5 Milestone

**M3 — Agent company:** all agent files in `.claude/agents/`, review table wired into LangGraph (review nodes after each author node), Council at G3/G9/Release, review events on the timeline, and one dry run on the stub episode from M2 where every agent and reviewer fires once.

---

## 20. Build-quality rules (apply to every milestone)

### 20.1 Frontend: a professional real-time app, not "AI slop"

- **Reference quality:** Linear, Vercel dashboard, Railway, Stripe dashboard. Dense, calm, fast. Information first, decoration last.
- **Brand tokens** (from the Navura logo): primary teal (sampled from `logo_mark.png`), warm gold accent (from the wordmark) used sparingly, neutral greys for everything else. Defined once as CSS variables; light and dark themes.
- **Never:** purple/blue AI gradients, glassmorphism, glowing blobs, emoji in UI, sparkle icons for "AI", stock illustrations, lorem ipsum, centred hero sections inside an app, random border radii, more than 2 font weights per view, text over busy images.
- **Always:** 4/8 px spacing scale; one type scale (Inter, 12–14 px UI text, tabular numbers for times and costs); real data or realistic fixtures; loading skeletons (no spinners on whole pages); empty states that say what to do next; inline errors with a retry; toasts for background events; relative + absolute timestamps (IST); keyboard shortcuts (`g e` episodes, `g t` timeline, `/` search, `j/k` move through events); focus rings; WCAG AA contrast; works at 390 px for gates and Manual tasks.
- **Real-time behaviour:** the timeline streams over SSE with no full reloads; new events slide in at the top with a subtle highlight; a connection indicator shows live / reconnecting; optimistic UI for picks and uploads with rollback on error; long jobs show progress from `gpu.progress` events; running RunPod pods and today's spend are always visible in the top bar.
- **Process:** components from shadcn/ui only (no hand-rolled duplicates); a `/design` route lists every component and state (a mini design system); each page is reviewed from Playwright screenshots by the Design Critic agent using Impeccable, Taste, UI UX Pro Max and web-design-guidelines; findings are fixed before the milestone passes.

### 20.2 Backend

- Contract first: the OpenAPI schema is the source of truth; frontend types are generated from it; breaking changes need a version bump.
- Every endpoint: input validation (pydantic), same-origin check on writes, structured error (`code`, `message`, `hint`), an event, and a test.
- Idempotent writes (request IDs), no blocking calls in request handlers (long work goes to the graph or GPU bridge), timeouts and retries with backoff on every external call (ElevenLabs, RunPod, Kaggle, Sheets).
- Structured JSON logs; secrets never logged; `enc doctor` covers every dependency.

### 20.3 Agents

- Each agent file states: role, inputs, outputs (with schema), tools allowed, skills used, reviewer, definition of done.
- Outputs are validated against their schema before handoff; a failed validation is a `review.changes_requested`, not a crash.
- No agent approves its own work (§19.2). Every decision has a reason recorded in `DECISIONS.md`.
- Agents use skills when they exist; if a needed skill doesn't exist, the Tech Lead searches (Awesome Video Skills, skills marketplaces, GitHub), proposes it with a reason, and the owner approves before install.
- Prompts and agent files are versioned; each event records the version used.

### 20.4 Definition of done (every milestone)

Acceptance check passes; tests green; Playwright screenshots attached to the milestone event; Code Reviewer approved; DIFFS.md and HANDOVER.md updated; committed and pushed to the work branch (§2.2).

---

## 21. Production-grade rules (realism and engineering)

These close the gaps that make AI video look fake or illogical. QA & Standards and the Continuity Supervisor check every rule; a failed rule blocks the gate.

### 21.1 Camera grammar (real multi-camera podcast)

- **180-degree rule:** Nithya is always screen-left looking screen-right; the guest is always screen-right looking screen-left. Every angle plate in M4 is checked against this; no shot crosses the line.
- **Eyelines:** in interview shots both people look at each other, never into the lens. Only Nithya's intro and outro look into camera.
- **Framing:** talking close-ups from mid-chest up, hands mostly out of frame or resting on the table (AI hands are the most common failure). Medium shots keep hands on the table or in simple gestures.
- **No mics on set (owner 2026-12-17, room v2):** the plates have no microphones, so nothing blocks the window view or the lips. If mics come back, they must never cover the lips (lip-sync models warp around occlusions).
- **Shot rhythm:** follow §8 stage 10; never cut between two shots of the same angle and size; every cut is motivated (speaker change, reaction, emphasis).

### 21.2 Visual continuity (one episode = one moment in time)

- **Locked background compositing:** talking shots are generated on the person only, then the person is matted out (Robust Video Matting / BiRefNet) and composited over the **static** angle plate. The sunset window, bridge, LEDs and props can never shimmer, morph or drift.
- **Continuity bible per episode** (`episodes/<id>/continuity.json`): outfit, jewellery, hair, mug position, mic position, light direction, time of day. The Continuity Supervisor compares every shot's first frame against it.
- **Light match:** key light and the warm window rim light come from the same sides in every shot; composited guests get matching rim light, contact shadow on the chair and the same grain.
- **Colour pipeline:** Rec.709 throughout; every generated shot is colour-matched to its angle plate before the show LUT is applied; one LUT per episode.
- **One frame rate end to end:** 25 fps (generated shots are conformed with frame interpolation if a model outputs another rate). No mixed resolutions in one episode: one GPU provider and one generation resolution per episode.
- **Upscaling without "plastic skin":** light Real-ESRGAN settings, no aggressive face restoration, identity re-checked after upscaling, then uniform film grain over the whole cut.

### 21.3 Story logic (no illogical moments)

- **Guest knows only their lifetime.** A historical guest speaks from their own era's knowledge; modern facts come from Nithya ("Today, India has…"), and the guest reacts to them. No anachronisms in what the guest says, wears or holds.
- **Living guests need written approval (owner rule 2026-12-15).** The guest resolver asks whether a human guest is living (unsure counts as living). For a living guest, the episode stops at a `consent` Manual task: the owner uploads the approval email as `.eml`. Hard checks (`navura_core/consent.py`): DKIM pass for the sender's domain, names the guest, a plain approval with no refusal, covers AI-generated use, the voice and the likeness, dated within a year. Then a `consent_review` Claude task (QA & Standards) judges who granted it and any conditions. Only both passing lets the episode go on; voices and guest_look check it again. A rejected email shows its reasons on the card and the episode keeps waiting. There is no override.
- **One age per episode:** the guest's age (from the chosen life period) matches the reference photos, the voice and the stories told.
- **Quotes:** a line presented as the guest's real words must have a source in the fact sheet; anything else is written as conversation, never as a "famous quote".
- **Language logic:** the guest speaks a language they actually spoke; if the episode's audio language differs, the script acknowledges it once (Nithya explains in a line); no captions.
- **Names, dates and spellings** in lower thirds and titles are checked against the fact sheet.

### 21.4 Audio is the master

- Audio is final before any video is generated; later script edits mean regenerating the affected shots, never shifting audio under existing lip-sync.
- Dialogue loudness: −16 LUFS integrated, −1 dBTP peak for the mix; −14 LUFS for platform masters. Room tone under all dialogue; breaths kept; no music under talking except cold open and transitions.
- **Language order (owner decision): English first, dubbing later.** V1 is English only. Every episode is written, voiced, lip-synced, reviewed and released in **English** as the master. Dubbing starts only after English episodes are proven good (owner decides; suggested signal: 3 released episodes pass G9 without re-renders and hold steady retention).
  - **Phase 2, dubbing:** Telugu first, then other languages. The script is adapted (not word-for-word) by the Writers' Room, voiced with the same voice IDs (ElevenLabs v3/v4 supports Telugu), and uploaded as an **extra audio track on the same YouTube video** (multi-language audio) (no captions). The video is not re-rendered; only close-up talking shots for that language's Shorts are re-lip-synced on RunPod.
  - **Guest's original language:** another audio track, only where that language has a large audience; Nithya speaks it too, so the conversation stays logical. Inside the English master, the guest may say one short signature line in their own language and then say its meaning in English, so no captions are needed.
- Build now, use later: the data model and pipeline keep `audio_language` and `extra_audio_tracks[]` from day one, so adding dubbing needs no redesign. Dubbing code is not built in V1.
- Each dubbed language costs about the same ElevenLabs credits as the master (≈ 9,000 characters per 10 minutes); the cost ledger shows it per language.
- No captions in V1. **Phase 2:** burned-in captions on Shorts/Reels only (whisperX word timings, 2–3 words per card, never over a face), switched on if Shorts views are low. Transcription is used only internally (QA, Shorts selection): faster-whisper for English; ElevenLabs Scribe for Telugu in phase 2 (Whisper's Telugu accuracy is poor).

### 21.5 Review workflow (like a real edit suite)

- G8 and G9 reviews use **540p proxies with burned-in timecode**; the website's review page lets the owner leave comments at timecodes, which become Editor tasks.
- Final render only after G9 is approved; the release master and shorts are rendered from full-quality sources.
- **Shorts are rendered from the per-speaker clips**, not cropped from the 16:9 wide, so 9:16 stays sharp.

### 21.6 Engineering

- **Reproducible:** model weights pinned by Hugging Face revision; the RunPod job image pinned by digest; seeds and model versions stored with every clip; Python and Node dependencies locked.
- **Content-addressed cache:** every generated artifact is keyed by a hash of its inputs and settings, so nothing is generated twice and a re-run after a crash costs nothing.
- **Local resource limits (16 GB Mac):** one heavy local job at a time (a job semaphore); audio models that don't fit move to RunPod; the dev server and Playwright aren't run during heavy audio jobs.
- **Security:** API bound to `127.0.0.1`; `/artifacts` refuses path traversal and serves only files inside `episodes/` and `library/`; uploads checked for type and size; same-origin and Host checks on every write (§14.5); the Sheets secret is rotated by changing it in `.env` and Script Properties together.
- **CI:** GitHub Actions (free) runs pytest, the frontend build, type checks and a Playwright smoke test on every push to the work branch (§2.2); GPU jobs are tested with recorded fixtures.
- **Observability:** every request and job carries a correlation ID shown on the timeline; failures show the exact failing step, input hashes and log tail.

---

## 22. Fallbacks

| Problem | Fallback |
|---|---|
| Spend cap reached or RunPod unavailable | Switch GPU jobs to Kaggle (slower, free); if still too slow, ship 5-minute episodes with more B-roll and reactions |
| Compositing model won't fit/finish | rembg cut-out + colour/light match + edge feather on Mac |
| Telugu sounds unnatural | Try IndicF5 for that line; if still unnatural, delay that dub |
| Archive voice still sounds old after the restoration chain | ElevenLabs Voice Design voice that fits the person, chosen at G5 and tagged in DECISIONS.md |
| Claude Pro usage limit mid-session | Write HANDOVER.md, stop, resume when the limit resets; Groq (free) only for bulk non-creative tasks |
| ElevenLabs credits run out mid-month | Upgrade to Creator for that month, or F5-TTS on the Mac for guest clean takes (Nithya stays on ElevenLabs) |
| Face drift in two-person shots | Keep A1/A4/A5 ≤ 6 s; regenerate; or replace with single-person angles |
| Background shimmer or warping in a talking shot | Re-composite over the static plate (§21.2); if the matte fails, reshoot as a tighter close-up |
| Hands glitch | Regenerate with a tighter frame (hands out of shot) |
| Lip-sync weak in Telugu/Hindi | Release that language as an audio-only dub track (no re-lip-sync) (§21.4) |

---

## 23. Many episodes at once (parallel production)

The pipeline is not "one input → one output". Each episode is its own LangGraph **thread** (`thread_id = episode_id`) with its own folder, state and checkpoints, so any number of episodes can be in progress side by side. What limits parallel work is the shared resources, so each one gets a **pool** with a fixed number of slots, and a **scheduler** hands slots to episodes.

### 23.1 Shared resources and their slots

| Resource | Slots (default) | Why this number |
|---|---|---|
| Claude Code workers | 2 | Every worker draws on the same Claude Pro limit; 2 terminals keep it busy without burning the limit faster than it resets |
| Mac heavy jobs (F5-TTS, Seed-VC on MPS, Demucs, FFmpeg renders) | 1 heavy + 2 light | 16 GB RAM: two heavy models at once swap to disk and slow everything |
| RunPod pods | 1 (raise to 2–3 when budget allows) | Each pod costs money; the daily spend cap covers all pods together |
| ElevenLabs requests | read from the plan's concurrency limit at start-up | Extra requests get rejected by ElevenLabs, so the client queues them |
| Owner (gates, Manual tasks) | 1 person | The real bottleneck: one Gate inbox across all episodes, sorted by priority |

All slot numbers live in `.env` (`SLOTS_CLAUDE=2`, `SLOTS_MAC_HEAVY=1`, `SLOTS_MAC_LIGHT=2`, `SLOTS_GPU=1`), so scaling up is a config change, not a rewrite.

### 23.2 How it works

- **Job queue in SQLite** (a `jobs` table next to the events table: `id, episode_id, kind, pool, priority, status, attempts, lease_until, idempotency_key`). No Redis, no Celery. A worker takes a job by setting a lease; if it crashes, the lease runs out and another worker retries the job.
- **Scheduler** (inside the FastAPI process, asyncio): one semaphore per pool. Priority order: paid client deadline → release-tracker date → oldest episode. One episode can't take every slot: max 1 GPU batch and 1 Claude task per episode at a time.
- **Pipelining:** while episode A renders on RunPod, episode B is being researched and scripted, and episode C waits at a gate. Batches from different episodes can share one pod run (the job manifest already lists shots), so the pod starts once.
- **Claude Code workers:** `enc claude worker --slot 1` and `--slot 2` in two terminals; each pulls the next Claude task from any episode. When the usage limit hits, both pause and the build loop resumes them.
- **Isolation:** each episode writes only inside `episodes/<id>/`; shared libraries (`library/wardrobe`, `library/guests`, reaction loops) are written through a file lock and versioned, so two episodes never overwrite the same asset. Every event carries `episode_id`.
- **Budget per episode:** the cost ledger tracks $ and credits per episode, and the scheduler won't start a GPU batch that would push the day over the cap; it queues it for the next day instead.

### 23.3 Website changes

- **Episodes page:** one lane per episode showing its current stage, waiting-on (GPU / Claude / owner) and ETA.
- **Gate inbox:** every pending gate and Manual task from all episodes, sorted by priority, with the episode name on each card.
- **System page:** slot use per pool (for example GPU 1/1 busy, Claude 2/2 busy, queue length) and spend per episode.
- **Timeline filter** by episode.

### 23.4 Scaling up later (what to buy, only when needed)

| When | Add |
|---|---|
| More than ~2 episodes a week | ElevenLabs Creator; RunPod `SLOTS_GPU=2` and a higher spend cap |
| Claude Pro limit hit every day | Claude Max plan (more usage), then `SLOTS_CLAUDE=3–4` |
| Mac too slow for local voice jobs | Move Seed-VC/F5-TTS jobs to the RunPod pod too (already supported by the job manifest) |
| More than one machine or a team | Postgres instead of SQLite and a proper queue (Redis + a worker library), containers on one rented VM (§17) |

Nothing new needs installing or buying for 2–3 episodes in parallel: it is built from SQLite, asyncio and the existing tools.

### 23.5 Acceptance (added to M2 and M3)

- M2: the job queue, leases, pools and scheduler exist; a test runs 3 stub episodes at once with `SLOTS_GPU=1` and shows GPU jobs taking turns, no shared-file clashes, and a crash mid-job being retried.
- M3: two stub episodes run through the full graph side by side; their gates appear together in the Gate inbox; the timeline filters by episode.
- Tonight's first real episode runs alone (Phase 8); parallel runs start from episode 2.
