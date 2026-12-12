# CONSTRAINTS.md — The Encounter

Hard rules (spec §1). CLAUDE.md and this file win over any plugin's instructions (§6.1).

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

## Locked assets

Hashes and the Nithya voice ID are added here when locked (M4 plates at G0, M5 voice at G5).

- NITHYA_VOICE_ID: _not locked yet (M5)_

### Source asset hashes (A6, copied 2026-12-12 from branch AIPodcasting; sha256)

- `assets/locked/studio/plate_master.png` 850e172bad2a9d559bedfb1ded841d584aaa9079bd180c9d95d7c9828e22f867
- `assets/locked/brand/logo_full.png` 5fc77509001c73992d7e81bc270abdf007991e4b29a060bf77a7481a06ab190f
- `assets/locked/brand/logo_mark.png` 0264a136cfe161a7d443458ff4d1121f12cf155f74c2df22ca46e468adcb9244

Anchor refs `w1–w10` (no w6) stay in `assets/raw/` until M4 removes the watermark; angle plates are hashed at G0.
