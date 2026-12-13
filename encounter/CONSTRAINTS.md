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

- NITHYA_VOICE_ID: `KI38n00DL4kJiNTYx0dh` (locked at G5, 2026-12-13; ElevenLabs Voice Design, eleven_multilingual_ttv_v2, round 2 candidate d3). Approved sample `data/review/voice_m5/round2/d3.mp3` sha256 7c7cf43c677cda5ebe7fe97fc16a8782266f12b6d89ebac350e5fabe6a336f60; description in `round2/candidates.json`

### Source asset hashes (A6, copied 2026-12-12 from branch AIPodcasting; sha256)

- `assets/locked/studio/plate_master.png` 850e172bad2a9d559bedfb1ded841d584aaa9079bd180c9d95d7c9828e22f867
- `assets/locked/brand/logo_full.png` 5fc77509001c73992d7e81bc270abdf007991e4b29a060bf77a7481a06ab190f
- `assets/locked/brand/logo_mark.png` 0264a136cfe161a7d443458ff4d1121f12cf155f74c2df22ca46e468adcb9244

Anchor refs `w1–w10` (no w6) stay in `assets/raw/` until M4 removes the watermark; angle plates are hashed at G0.

### Anchor refs (watermark removed, approved by owner 2026-12-12; sha256)

Outfits: teal silk saree w01–w02 · rust kurta w03–w04 · maroon saree w05 · maroon embroidered kurta w07 · grey blazer w08–w10 (w08 ≈ w10). First angle-plate set: **teal silk saree** (G0, 2026-12-13): `library/wardrobe/teal_silk_saree/angles/` holds A1_wide + A2_guest_medium (required) and the mic, mug and window inserts. The close and over-the-shoulder angles were skipped by the owner; shots needing them fall back to the wide.

- `assets/locked/anchor/w01.png` 2847cca199f255c203b73c0d04532b6b1c34b98e5adfeeddec44e19e2e5a3e28
- `assets/locked/anchor/w02.png` 32db9ce89e3cdcbf80a65685225ec523c527c2d3f524cb806ecdde083c089631
- `assets/locked/anchor/w03.png` dc6ce0c61da8de831c3c6d3d26e9cc51270adcc88e511de3805d21bdb6065296
- `assets/locked/anchor/w04.png` de945e1c57a7c0f466272df3183a9a051d6cbaccbce974e303cde9603b21f67d
- `assets/locked/anchor/w05.png` 299d00db278e1e24978b72a94ae03c80b7a227a95c62e7edeaca2b4f2cd6bc1c
- `assets/locked/anchor/w07.png` c12d0c01a643ca6559a0aa2324d634810ac931420f21347f83bca85881b2ee38
- `assets/locked/anchor/w08.png` f2a067d86376ca72c7f210e66393ad8f0aad8a47c681cebd06500de490ba162f
- `assets/locked/anchor/w09.png` 4ee1286f0123212072d4b35be00265a96092cbd517705c0774bc4468539cf594
- `assets/locked/anchor/w10.png` f2a067d86376ca72c7f210e66393ad8f0aad8a47c681cebd06500de490ba162f
