# Navura Studio OS (AI_VIDEO_OS)

The build of `docs/DESIGN.md`. Run it with `./navura` (uses the Python environment in `../encounter/.venv`).

| Command | What it does |
|---|---|
| `./navura import-assets` | Copies the locked assets, checks them, records their sha256 |
| `./navura doctor` | Is everything ready? Lists what still waits on the owner |
| `./navura extract-style a.mp4 b.mp4 c.mp4` | Measures reference videos into `viral_dna.json` and `style_sheet.md` |
| `./navura animatic` | Stems, shot plan, checks and the $0 preview at 1080p, 24 fps |
| `./navura budget --seconds 600` | Units and dollars for each engine |
| `./navura bakeoff plan` | Builds the 30 s engine test and its unit estimate. Costs nothing |
| `./navura bakeoff run --engine liveact` | Rents a Colab A100 for one engine, saves the clips, stops the VM |
| `./navura bakeoff compare` | Blind films A, B, C. `render/bakeoff/key.json` says which is which: open it after picking |
| `./navura approve animatic --words "..."` | Records the owner's approval; it lapses if the cut or the sound changes |

Tests: `../encounter/.venv/bin/python -m pytest`

Guest pictures and all voice files stay on the owner's Mac. The repository is public and holds only their hashes.

## Status

| Milestone | State |
|---|---|
| M1 scaffold and assets | Built. The style sheet needs three reference videos from the owner |
| M2 stems and animatic | Built and run on the real 92 s Gandhi scene. The 10-minute version needs a 10-minute script. Kokoro/Edge drafts and ElevenLabs stitching are not built |
| M3 Colab engine test | Code built and tested against a stand-in for Colab; never run on a real VM. Waits for the Colab command line, sign-in and the content-rule decision. SyncNet and the video matte are not built |
| M4, M5 | Not started |

## Where the build differs from the design, and why

1. **Nine-angle sheet.** The panels are about 557 px wide, carry printed labels and show a different room from the
   approved Gandhi and Nithya frames. They are cut as layout guides. The picture uses the full-size plates.
2. **24 fps from 25 fps engines.** LongCat and FlashTalk only make 25 fps. The voice they hear is sped up by 25/24 and
   their frames are played at 24, so every frame is kept and stays in sync (tested with a synthetic click, not yet on
   an engine).
3. **480p crop is not 1:1.** With today's crop it is enlarged about 2x at 1080p. The profile sets a limit of 1.5x.
4. **Budget.** The estimate adds setup time and uses the highest A100 rate reported. At that rate only LiveAct fits
   $5 for 10 minutes, and its speed is a published figure. M3 measures it.
5. **Licences.** MatAnyone is non-commercial and LivePortrait's usual face models are too. They are not used until
   that is resolved. The estimate counts listening shots as engine-generated.
6. **Colab content rule.** Google's Colab FAQ prohibits "creating deepfakes". Talking runs wait for the owner's
   written decision (`approve colab_rules`).
7. **No Google Drive on the VM.** Each finished clip is copied straight to the Mac and checked, and a second run makes
   only what is missing. This avoids a Drive sign-in on the VM.
8. **Engine test picture.** All engines are enlarged 2x (over the 1.5x limit) so the whole person fits, and the window
   is still. Both are for the test only; M4 must settle them. Test units are capped at 30, counted at the highest rate.
