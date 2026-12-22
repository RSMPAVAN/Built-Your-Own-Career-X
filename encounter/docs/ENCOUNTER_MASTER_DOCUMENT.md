# The Encounter: requirements, decisions and comparisons

Navura Media · status on 23 December 2026

This document puts the whole project in one place: what was asked for, what was tried, what was decided and why, and what is still open. It is built from the build spec, DECISIONS.md, HANDOVER.md, MODELS.md, REWORK.md, the code and the cost ledger.

Each item carries one of these labels where it matters:

- **Decided**: the owner chose it, or approved it at a gate.
- **Proposed**: recommended, not approved yet.
- **Measured**: a number from our own runs.
- **Published**: a number from the vendor or the model's authors. We have not checked it ourselves.
- **Estimate**: a calculation, not a test.

The build spec (`ENCOUNTER_BUILD_SPEC.md`) stays the source of truth. This document does not change it.

---

## 1. Where the project stands

| Area | Status |
|---|---|
| Software (website, backend, agents, stage code) | Built and merged. Last full counts on record: 331 backend tests and 80 website tests passing (15 Dec). |
| Milestones | M0 to M5 done. M6 and M7 have been worked on through test clips but are not signed off. M8 to M11 are not done. |
| Voices | Working. The owner called the first Gandhi conversation "amazing" and v2 "good for now". |
| Video | Best result so far is LongCat-Video-Avatar 1.6 (test C2). A 32.4 s multi-shot cut and a 17.9 s re-cut exist. No full minute and no full episode yet. |
| Money spent on usage | **$32.36** logged from 13 to 18 December: $30.77 GPU and $1.59 voice. Storage rent and subscriptions are extra. |
| Running now | Nothing. All pods and both storage volumes were deleted on 18 December, so GPU cost is $0 per hour. |
| Main problem | The approved video engine is too expensive for the target of a 15-minute episode under $10. |
| Next step | The owner approves or changes the rework (section 9), then the engine comparison test runs. |

**The central question:** can a faster video engine match the look of C2? If yes, all four rework requirements can be met. If no, quality and the $10 budget conflict and the owner must choose which one moves.

---

## 2. Requirements

### 2.1 What we are building

One intake form, typed or spoken, becomes a realistic two-person podcast episode. The studio is locked and the host, Nithya, is locked. Each episode also produces 6 to 10 vertical shorts, 3 thumbnails and posting copy.

- Claude Code is the only language model. It researches, writes, plans shots and argues its picks.
- The owner approves at every gate.
- Heavy GPU work is rented. Everything else was planned for the MacBook (M5, 16 GB).
- The Encounter is the first of 10 planned verticals, so shared code lives in `navura_core/`.

### 2.2 Hard rules

| # | Rule | Note |
|---|---|---|
| C1 | Low cash, every rupee logged. Paid services: ElevenLabs Starter and RunPod credit only. | The rework asks to add GPU providers. |
| C2 | Locked studio: walls, table, chairs, window view and LED colours never change. | Microphones were later removed (section 4.3). |
| C3 | Locked host: Nithya's face and voice never change. Outfit is chosen per episode. | A second voice was tried on 18 December (section 10). |
| C4 | 100% photoreal. No animation, no cartoon look. No captions in version 1. | |
| C5 | No walk-in shot. Host intro, then a hard cut to the seated guest. | |
| C6 | Talking shots are at most 10 seconds each. | |
| C7 | A human decides at every gate, and each decision is logged. | |
| C8 | Fields the owner fills are followed strictly. Guessed fields are marked `auto`. | |
| C9 | Reuse existing tools before writing new code. | |
| C10 | Secrets never go into git. | |

### 2.3 Rework requirements (owner, 19 to 22 December)

| # | Requirement | What it means |
|---|---|---|
| R1 | No quality loss | Every talking second is at least as good as the C2 LongCat test. |
| R2 | No reuse of avatar footage | Every second on screen is generated for its own line. No loops and no clip library. |
| R3 | A 15-minute episode costs under $10 in total | Images, voice and video, including retakes and failures. |
| R4 | No loss of time or rules | Gates, consent, quality checks and the locked studio stay. A 15-minute episode finishes the same day. |

### 2.4 Realism rules

- **Camera:** Nithya is always on the left looking right. The guest is always on the right looking left. They look at each other, except in Nithya's intro and outro.
- **Continuity:** one outfit, one light direction, one time of day, 25 fps and one resolution per episode.
- **Story:** a historical guest knows only their own lifetime. Real quotes need a source.
- **Audio is the master:** audio is final before any video is made. The mix is −16 LUFS and platform masters are −14 LUFS.
- **Language:** English first. Telugu dubbing comes after English episodes are proven.

### 2.5 Platform rules that shape the product (checked December 2026)

| Platform rule | What we do |
|---|---|
| YouTube does not monetise template-like or repetitive content | Five rotating episode formats, plus a variety check against the last 5 episodes |
| YouTube does not monetise AI personas on sensitive topics | Nithya and AI guests never give health, finance or legal advice |
| Realistic AI video must be labelled on YouTube and Instagram | A label checklist must be ticked at gate G10 |
| From 1 Feb 2027, new YouTube partners need 1,000 subscribers plus 8,000 watch hours in 12 months, or 20 million Shorts views in 90 days | Early income is planned from brand clients, not ads |

---

## 3. How the system works

### 3.1 The pipeline

| # | Stage | Result | Gate |
|---|---|---|---|
| 1–2 | Intake, guest type | Brief and guest plan | G1 |
| 3–4 | Research, slices | Fact sheet with sources; 10 ideas scored, top 5 kept | G2 |
| 5–6 | Script, script check | Script with every claim traced to a fact | G3 |
| 7 | Guest look | Reference images | G4 |
| 8 | Voices | Line audio, dialogue mix, timings | G5 |
| 9 | Studio and wardrobe | Outfit, light mood, props | G6 |
| 10 | Shot plan | Shot list | G7 |
| 11–13 | Frames, shot generation, QA | Checked clips | G8 |
| 14 | Assembly | 16:9 episode | G9 |
| 15 | Packaging | Shorts, thumbnails, copy | G10 |
| 16 | Release | Scheduled release | Release |

### 3.2 Architecture

| Part | Choice | Why |
|---|---|---|
| Workflow | LangGraph with SQLite checkpoints | A crash resumes at the exact step |
| Language model | Claude Code through a task queue | No paid model API |
| Backend | FastAPI on 127.0.0.1:8787, live events | Local and simple |
| Website | React, TypeScript, Vite, Tailwind, shadcn/ui | |
| Data | SQLite; Google Sheets as an optional mirror | Sheets is switched off for now |
| Parallel work | Job queue with fixed slots per resource | Several episodes can run side by side |
| Kubernetes | Rejected | One owner and one Mac; it would add cost without fixing the real failures |

### 3.3 Gates and agents

- **Gate rule:** Claude writes its pick first, the owner picks blind, then both are shown. If they differ, there are at most 2 rounds of discussion. The owner wins ties.
- **Exception, decided 13 December:** for versions of a requested image, the system picks and the owner may overrule.
- **Agents:** 25 agent files, each with one job. No agent approves its own work. A council reviews G3, G9 and Release.

---

## 4. Decisions so far

### 4.1 Setup and software

| Date | Decision | Reason |
|---|---|---|
| 12 Dec | Build website, backend, agents and media code in parallel | Owner wanted speed; replaced the serial plan |
| 12 Dec | No website login | One user, local only. Same-origin checks stay |
| 12 Dec | Google Sheets log off, no auto-start service | Owner's choice for now |
| 12 Dec | Google Colab removed | Reconsidered on 23 December as a proposal (section 7) |
| 12 Dec | Website look approved (gate G-UI) | Owner tested the real site |
| 12 Dec | MediaPipe and face_recognition for face checks | Free for commercial use. InsightFace rejected because its model licence is non-commercial |
| 13 Dec | Real episodes never fall back to placeholder output | A missing key or asset stops the stage with a clear message |

### 4.2 Voice

| Date | Decision | Reason |
|---|---|---|
| 13 Dec | Nithya's voice locked: candidate d3, ID `KI38n00DL4kJiNTYx0dh` | Round 1 was "childish and too fast". The owner chose d3 over Claude's pick |
| 13 Dec | Archive voice method approved | Owner judged the converted voice close to the real one |
| 14 Dec | Guest speech profile added | The voice was right but the wording did not sound like the guest. We now measure pace, pauses and phrasing |
| 14 Dec | Gandhi audio v2 "good for now" | 90 s, guest at 116 to 123 words per minute (v1 was 151 to 218) |
| 15 Dec | Living guests need written approval by email | The system verifies the email. There is no override |

### 4.3 Studio and images

| Date | Decision | Reason |
|---|---|---|
| 12 Dec | All 9 Nithya reference photos cleaned and approved | Watermark removed |
| 13 Dec | First outfit is the teal silk saree | Owner made the first plates in it |
| 13 Dec | Close and over-the-shoulder angles skipped | Two plates became the required minimum: wide, and guest medium |
| 17 Dec | New room: dusk set | Clean bridge in every frame and covers more angles |
| 17 Dec | **No microphones on set** | Owner: they clutter the window view. Claude had suggested small table mics |
| 18 Dec | Owner's image library is the only source of frames | Tests had been using the wrong folder. Nine named plates were cut from it |

### 4.4 Video and GPU

| Date | Decision | Reason |
|---|---|---|
| 14 Dec | Storage volume raised to 200 GB | Model weights needed the space |
| 17 Dec | Speed add-on (lightx2v) allowed for InfiniteTalk | The default was far too slow |
| 18 Dec | **LongCat 1.6 chosen over InfiniteTalk** | Owner compared test clips A, B and C |
| 18 Dec | Qwen-Image Lightning is the default for frames | About 5 times faster, with closer faces |
| 18 Dec | Both storage volumes deleted | No RunPod money for about a week; stops the rent |

---

## 5. Model comparisons

### 5.1 Talking video (the most important choice)

| | InfiniteTalk 480p (A) | InfiniteTalk 720p (B) | LongCat-Avatar 1.6 (C2) | SoulX-FlashTalk 14B | SoulX-LiveAct 18B |
|---|---|---|---|---|---|
| Status | Tested, not chosen | Tested, not chosen | **Tested, chosen** | Not tested | Not tested |
| Speed | About 1.7 min per 81-frame chunk on an A100 with the speed add-on (measured) | 142 s per step, about 95 min per 81-frame chunk without the add-on (measured) | 3.2 min per 3.2 s of video on an H100 (measured) | 32 fps on 8 H800 cards (published) | 20 fps on 2 H100 cards (published) |
| GPU seconds per finished second | Not calculated | Not calculated | **about 60** (measured) | about 6 (from published speed) | about 2.5 (from published speed) |
| Quality | Owner preferred C2 | Owner preferred C2 | Best so far. Owner still wants it more real, with fewer hand gestures | Unknown. Built on InfiniteTalk, which lost to LongCat | Unknown. Native size is 720×416 or 512×512, below our 720p |
| Memory | RTX 4090 pods failed on load | Runs out of memory on 48 GB unless offloaded | Needs one 80 GB card; failed twice on 2 × A40 | Unknown for us | Unknown for us |
| Licence | Not recorded in our notes | Not recorded in our notes | MIT | Apache-2.0 | Apache-2.0 |

**Reading:** LongCat has the look but not the price. FlashTalk and LiveAct may have the price, but nobody on this project has seen their output in our studio. Only a side-by-side test settles it.

### 5.2 Why the early video looked fake, and what fixed it

| Owner's note | Cause | Fix |
|---|---|---|
| Looks like anime | Whole frame made at 480p, then enlarged 2.25× | Generate only the person, close to native size. No Real-ESRGAN on faces |
| "Stone face" | The cut-out method kept only pixels that changed a lot, so small head movement was lost | Keep the whole generated crop, colour-matched and feathered into the still |
| Stiff guest | Weak motion settings and a flat pose | Engaged start frames and prompts for gaze and posture |
| Frozen bridge | The background was one still image | A moving layer for traffic and water |
| Too many gestures | Prompt and start frame | Calm start frame, age-true prompts |

### 5.3 Studio frames (placing people in the room)

| | Qwen-Image-Edit, 40 steps | Qwen with Lightning, 8 steps | Gemini Nano Banana | rembg cut-out |
|---|---|---|---|---|
| Status | Replaced | **Default** | Used by hand by the owner | Fallback |
| Time per frame | About 2 min of generation | About 25 s | Owner's time | Local, on the Mac |
| Face distance, Nithya (lower is closer) | 0.518 | **0.301** | 0.41 on one accepted image | Not recorded |
| Face distance, Gandhi | 0.332 | **0.273** | Not recorded | Not recorded |
| Cost | $2.35 for 8 frames | About $0.15 for 15 frames (estimate) | Included in Google AI Pro | $0 |

The face-check limit used in the pipeline is 0.6. Lower means a closer match.

### 5.4 Voice

| Need | Choice | Alternatives and why not |
|---|---|---|
| Nithya | ElevenLabs Voice Design, locked voice | Cloning: only 2.3 s of clean speech exists, too short |
| Guest with no recordings | ElevenLabs Voice Design | Parler-TTS kept as a fallback |
| Historical guest with recordings | Clean ElevenLabs take, then Seed-VC converts it to the restored timbre | Public figures are never cloned on ElevenLabs. OpenVoice v2 and RVC are fallbacks |
| Telugu | `eleven_v4`, tested on a fictional actor | The pipeline's current `eleven_multilingual_v2` has no Telugu. Switching by language is not built yet |

The archive conversion took 405 GPU seconds and $0.078 in its test.

### 5.5 Other tools

| Job | Chosen | Rejected or replaced |
|---|---|---|
| Titles and lower thirds | HyperFrames | Remotion, Motion Canvas, Manim |
| Person cut-out | rembg human model, used for the lens look | Difference matte (caused the stone face). Robust Video Matting and BiRefNet are named in the spec but have not been installed or tested |
| Encoding on the Mac | VideoToolbox: 1.9 s for an 18 s clip | x264: 6.4 s and all 10 cores. Measured quality was equal (SSIM 0.9806 against 0.9802) |
| Research | Claude Code's own web search | Perplexity (paid) |

---

## 6. What was tested and what it cost

### 6.1 Timeline

| Date | Test | Result |
|---|---|---|
| 13 Dec | Nithya voice, 60 s dialogue, archive chain | Approved. M5 done |
| 14 Dec | Gandhi conversation v1 (60.2 s) and v2 (90 s) | "Amazing", then "good for now" |
| 15 Dec | Fictional actor in English (74 s) and Telugu (91 s) | "Good" |
| 17 Dec | One-minute Gandhi video | **Failed.** Job went silent and ran to the 5-hour limit: $10.45, no video |
| 18 Dec | 14 s Gandhi test | Worked, but looked like anime |
| 18 Dec | A, B and C comparison, then single shots | LongCat C2 chosen |
| 18 Dec | 30 s cut (32.4 s) | Finished. Worst face distance: Gandhi 0.600, Nithya 0.494 |
| 18 Dec | Free re-cut (17.9 s) | A person is on screen throughout. Template for the next cut |
| 22–23 Dec | Rework study: engines, providers, Mac load | This is the proposal in sections 7 to 9 |

### 6.2 Logged spend

| Day (UTC) | GPU | Voice |
|---|---|---|
| 13 Dec | $1.66 | $0.71 |
| 14 Dec | $0.23 | $0.68 |
| 16 Dec | $2.39 | none |
| 17 Dec | $13.38 | none |
| 18 Dec | $13.11 | $0.20 |
| **Total** | **$30.77** | **$1.59** |

Days follow UTC, so they can differ from the India-time days in the handover notes.

### 6.3 What went wrong, and the fix

| Problem | Cost or effect | Fix |
|---|---|---|
| Hung job was not counted against the daily cap | $10.45 | The cap now includes running pods. Pods with no progress for 1 hour are stopped |
| Upload hung for 27 minutes | $0.59 | Timeouts added |
| Mac went to sleep during GPU work | Lost time | GPU jobs now keep the Mac awake |
| Cut showed empty chairs while a voice played | About $20 to find out | New check: the speaker must be visible. Free preview proposed |
| Low-quality audio used in the final mix | Dull, distorted voice | The final mix always uses the 48 kHz master |

About half the GPU money produced nothing usable. That is the main reason for the rework.

---

## 7. Where to run the work

### 7.1 GPU providers (prices checked 23 December 2026)

| | Modal | RunPod | Vast.ai | Colab Pro |
|---|---|---|---|---|
| H100 80 GB per hour | $4.29, about $5.2 with CPU and memory | $2.89 (PCIe), $4.39 (SXM) | about $1.3–1.9 interruptible; from $1.73 on demand | Not on Pro. Pro+ about $1.77 |
| A100 80 GB per hour | $2.69 plus CPU and memory | $2.09–2.19 | Varies | about $0.83 (unverified) |
| Free allowance | $30 per month | None | None | Owner has 600 units, about 85–113 A100 hours |
| Weight storage | Free up to 1 TiB | $0.09 per GB per month | Download again each run | Download again each run |
| Reliability | High | Medium: stock waits | Varies; can be taken back | A100 not guaranteed |
| Work needed | New code | **Already built** | New code | New code, official command-line tool |

Not chosen as the main provider: Google Cloud (H100 spot $4.25–6.59 per hour, slow quota approval) and Kaggle (free, but limited to low-memory 480p; it stays the free fallback).

### 7.2 Video cost for one 15-minute episode (estimates)

| Engine | H100 hours | Modal | RunPod PCIe | Vast interruptible |
|---|---|---|---|---|
| LongCat as it runs now | 15 | ~$78 | ~$45 | ~$25 |
| LongCat tuned (estimated 2–2.5× faster) | ~7 | ~$37 | ~$22 | ~$12 |
| Faster engine (from published speed) | ~1.6 | ~$8, inside the free $30 | ~$6 | ~$4 |

Voice adds about $2.25 and frames about $0.15. That leaves about $7.50 for video inside a $10 budget. **LongCat does not fit on any paid provider, even when tuned.** LongCat's speed settings are also unavailable on A100 cards, so Colab does not solve it: one episode would use about $16–21 of units.

### 7.3 Recommended use (proposed)

1. **Colab Pro** for the comparison test and early pipeline tests, using the 600 units already paid for.
2. **Modal** for tests that need an H100, using the free $30 per month.
3. **Vast.ai interruptible** for production, because it is the cheapest.
4. **RunPod** as the fallback, because the code already works.

### 7.4 The Mac and the control room

Measured on the Mac: one 15-minute episode needs about 65 minutes of local work and uses all 10 cores at peaks. Two or three at once would slow everything.

- **Proposed:** move per-frame work (look, face checks, encoding) into the rented GPU job, whose processors sit idle anyway. Mac work drops to about 3–4 minutes per episode (estimate).
- **Control room:** Mac now, then Oracle Cloud's free server when episodes must run while the Mac is off, then a small paid server for paying clients.

---

## 8. Review of the two technical gaps

Two gaps were raised in review on 23 December. Both were checked against the code. The solutions here are **proposed**; no code or spec has been changed.

### 8.1 Gap 1: putting the person back into the locked studio

**Is it real?** Partly.

- The microphone part no longer applies, because the owner removed microphones from the set on 17 December.
- The table and mugs still matter. The risk is smaller than the review says: our start frame already shows the person seated behind the table, so person and room line up. A person-only cut-out leaves the table in place.
- Shadows are a true gap. A strict cut-out drops the moving shadow and reflection of hands on the table.

**A larger problem the review missed:** the production stage (`shot_gen.py`) does no compositing at all. It uses the generated clip as it comes. The working composite exists only in the test scripts (`scripts/m7_gandhi_v3.py`).

**Proposed solution, from back to front:**

| Layer | Content | Source |
|---|---|---|
| 1 | Room and moving window | Locked plate plus the living-window layer |
| 2 | Contact zone: table next to hands and arms, chair behind the body | Generated clip, feathered, so real shadows survive |
| 3 | Person | Generated clip, cut out with a video matte |
| 4 | Foreground: mugs and front table edge | Locked plate, with one mask per camera angle made in M4 |

- If a hand passes in front of a mug, layer 4 is switched off for that object in that shot.
- Rim light comes from the start frame, which is made inside the room. The clip is then colour-matched to the plate.
- QA adds two checks: the background outside the person must not move, and edges must not flicker.
- Video matting needs the owner's approval, because Robust Video Matting and BiRefNet are not in DEPENDENCIES.md.

### 8.2 Gap 1, continued: two people in one shot

**Is it real?** Yes, and the current code makes it more likely. When a close plate of Nithya is missing, her talking shots fall back to the wide shot, which shows both people. The job sends one audio track with no instruction about who is speaking. QA has no check for the listener's mouth or for a frozen listener.

Both engines support two voices in their own code. InfiniteTalk accepts two audio tracks and a box for each person. LongCat has a separate two-voice script. Our job code uses neither.

| Option | How | For | Against |
|---|---|---|---|
| A. Avoid it | Lines play on single-person angles only | Safest and cheapest | Fewer true two-person shots |
| B. Two passes | Generate each person separately; the listener gets silent audio; place both on the plate | Full control of each mouth | Twice the GPU cost for that shot |
| C. Native two-voice mode | One pass, two audio tracks, one box per person | One pass | Not tested by us |

**Proposed:** use A for normal lines. Use B for the short wide shots that need both people. Test C in the engine comparison and replace B if it passes. For over-the-shoulder shots, keep the listener's shoulder inside the generated area so it moves naturally.

QA adds: the listener's mouth stays closed, the listener blinks or moves, and the speaker's mouth matches their own audio.

### 8.3 Gap 2: natural conversation against separate voices

**Is it real?** Partly.

- The pipeline already makes one file per line and builds `dialogue.wav` and `timings.json` from them. It does not use ElevenLabs' multi-speaker mode, although spec section 6 says it will.
- The review says multi-speaker mode returns mixed audio. That is correct, but ElevenLabs also offers a version with timestamps that marks which line each part belongs to. Turns that do not overlap can be cut apart. Overlapping speech cannot.
- Interruptions are supported by the mixer (`gap_before`), and the test dialogues used them. The production script format has no field for them, so real episodes would never have one.

**A larger problem the review missed:** lip-sync audio is cut from the **mixed** dialogue. Whenever two people overlap, the speaker's face would also be driven by the other person's voice.

**Proposed solution:**

| Step | Rule |
|---|---|
| 1. Generate | One file per line stays the master method. Historical guests need it anyway, because each line is converted separately |
| 2. Keep the flow | Give ElevenLabs the surrounding lines as context. Linking requests by ID is available, with at most 3 earlier requests, but not on `eleven_v3` |
| 3. Direct the timing | Add `gap_before` to script lines. A negative value is an interruption |
| 4. Mix | Write three files of equal length: the mix, Nithya only, and guest only |
| 5. Lip-sync | Cut audio from the speaker's own file, never from the mix |
| 6. Shorts | Use the same separate files |
| 7. Multi-speaker mode | Optional, as a guide for rhythm. Not the source of the final audio |

This fix is small, needs no GPU and should come first.

---

## 9. The rework proposal

**Status: proposed on 22 December. Not approved and not built.**

### 9.1 Why it is needed

1. Money was watched but not planned. A job could start that could never fit the budget.
2. GPU money was spent before the edit was proven.
3. Long-running machines cost money while idle or stuck.
4. LongCat runs at its slowest settings.
5. Two systems do the same work: the pipeline and the test scripts. Fixes reach only one of them. Sections 8.1 to 8.3 are examples.
6. Faster engines were never compared.

### 9.2 What changes

| Change | Effect |
|---|---|
| **Free preview first (animatic)** | The full episode with real audio and still frames, made on the Mac for $0. GPU work starts only after the owner approves it |
| **Budget as a gate** | Default $10 per 15-minute episode. If the estimate is too high, the job does not start |
| **Self-contained render jobs** | One package per engine. The job runs and exits. No storage rent, a hard time limit, and a stop after 10 minutes without progress |
| **One model load per episode** | Today the model loads again for every shot |
| **Quality test** | A fixed 30 s scene. A new engine is accepted only if the owner, picking blind, finds it equal to or better than C2 |
| **One code path** | The `m7` test scripts are retired and their good parts move into the pipeline |

### 9.3 Expected cost per 15-minute episode

| Engine | Total | Under $10? |
|---|---|---|
| LongCat now | ~$25 | No |
| LongCat tuned | ~$11–14 | Probably not |
| FlashTalk | ~$5 | Yes, if quality passes |
| LiveAct | ~$3.5 | Yes, if quality passes |

These assume an H100 at about $1.50 per hour and speeds we have not yet confirmed.

---

## 10. Conflicts in the record to settle

These are places where our own documents, code or choices disagree.

| # | Conflict | Recommendation |
|---|---|---|
| 1 | Nithya's voice is locked as d3 (13 Dec), but on 18 Dec her lines were re-made with a different Indian-accent voice (`r6HevqV7rc2elixTZ1bS`) | Owner listens to both and locks one |
| 2 | Rule C2 still lists boom-arm microphones, but the owner removed them | Update C2, plus the studio settings that still mention a boom arm |
| 3 | The approved plates are teal saree in the old room. The latest tests use a blazer in the new room | Re-approve the final plates at G0 |
| 4 | Milestone M8 is a library of reaction loops, but R2 forbids reused footage | Drop M8 and generate short listening shots per episode |
| 5 | The spec and production code use InfiniteTalk, but the owner chose LongCat | Change both after the engine test, so it is done once |
| 6 | The spec allows only RunPod and Kaggle, and removed Colab | Update C1 if the new providers are approved |
| 7 | The spec plans 150 words per minute. Nithya speaks at about 120 | Set a speed per speaker, or scripts will run long |
| 8 | The daily cap is $3 in the spec and was raised as high as $14.50 for tests | Replace it with the per-episode budget, plus a daily safety limit |

---

## 11. What happens next

### 11.1 Decisions needed from the owner

| # | Decision | Recommendation |
|---|---|---|
| 1 | Approve the rework direction | Yes |
| 2 | Allow Colab, Modal and Vast.ai next to RunPod | Yes: Colab and Modal for tests, Vast.ai for production |
| 3 | Allow FlashTalk and LiveAct to be installed for testing | Yes |
| 4 | Allow a video matting tool | Yes, one, chosen by a test on an existing clip |
| 5 | Choose Nithya's final voice | Listen to v2 and v3, then lock |
| 6 | If no fast engine matches C2, what moves: quality or budget? | Decide after the test. A client price that covers $12–14 per episode is one way out |

### 11.2 Order of work

| Step | Work | GPU cost |
|---|---|---|
| 1 | Separate voice files, `gap_before`, and lip-sync from the speaker's own file | $0 |
| 2 | Free preview and its checks | $0 |
| 3 | Move the tested composite into the pipeline, with layers and masks | $0 |
| 4 | Engine comparison on the 30 s scene, including a two-person shot | $0–5 |
| 5 | Owner ranks the results blind against C2 | $0 |
| 6 | Budget gate and self-contained render job for the winner | Small tests |
| 7 | First full 15-minute episode | Target under $10 |

### 11.3 Main risks

| Risk | Response |
|---|---|
| No fast engine matches C2 | The owner chooses between R1 and R3, or raises the client price |
| Published speeds do not hold on our setup | Measure before building anything around an engine |
| Cheap machines are taken back during a job | Save finished shots and re-run only the missing ones |
| Faces drift | A face check on every shot. The 30 s cut reached 0.600, which is right at the 0.6 limit |

---

## Appendix A: pinned models

| Model | Version |
|---|---|
| LongCat-Video code | `58eb336` |
| LongCat-Video-Avatar 1.6 weights | `acfc628` |
| InfiniteTalk code / weights | `50aa0a9` / `d59847e` |
| Wan2.1 I2V 14B 480P | `6b73f84` |
| lightx2v speed add-on | `8260d42` |
| Qwen-Image-Edit-2509 | `d3968ef` |
| Qwen-Image-Lightning | `d468c53` |

## Appendix B: files to look at

| What | Where |
|---|---|
| Latest video cuts | `data/review/gandhi_video_v3/gandhi_30s_v3.mp4`, `gandhi_clip_v3.mp4` |
| Engine comparison clips | `data/review/gandhi_video_v3/ab_A.mp4`, `ab_B.mp4`, `ab_C2.mp4` |
| Gandhi audio, v1 to v3 | `data/review/gandhi_conv/`, `gandhi_conv_v2/`, `gandhi_conv_v3/` |
| Studio plates in use | `data/library/studio_angles/` |
| Full decision log | `DECISIONS.md` |
| Full rework study | `REWORK.md` |

## Appendix C: sources for sections 5 and 8

- ElevenLabs, dialogue with timestamps: https://elevenlabs.io/docs/api-reference/text-to-dialogue/convert-with-timestamps
- ElevenLabs, request stitching: https://elevenlabs.io/docs/eleven-api/guides/how-to/text-to-speech/request-stitching
- InfiniteTalk, two-person input: https://github.com/MeiGen-AI/InfiniteTalk
- LongCat-Video, two-voice script: https://github.com/meituan-longcat/LongCat-Video
- Engine speeds and provider prices come from REWORK.md (checked 22 and 23 December 2026) and were not checked again for this document.
