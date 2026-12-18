# M7 realism v3: director's plan (owner notes 2026-12-18)

Owner notes on gandhi_test_14s.mp4: (1) looks anime, (2) anchor not professional, (3) Gandhi: only the
mouth moves, "stone face", (4) guest side stiff, (5) bridge traffic frozen.
Strict rules: no anime look; faces never change (position may); guest must look engaged; background
lights handled.

## Why it looked like that (diagnosis)
| Note | Cause in our pipeline |
|---|---|
| Anime | 480p generation of the WHOLE frame, then Real-ESRGAN x2.25 (painterly, plastic skin); 4-step distill LoRA smooths texture and pushes saturation; glossy HDR plates; no grade/grain matching the plate. |
| Stone face | Our lock_background used a *difference matte* (pixels that change > 10/255): small head turns, cheek and brow motion fell under the threshold and were replaced by the still plate. Only the mouth survived. |
| Stiff guest | Seated pose leaning back with hands flat; text guide 1 / audio guide 2 (distill settings) gives weak body motion; no listening reactions; one long static shot per line. |
| Frozen bridge | The whole background is the still plate by design. Nothing in the window ever moves. |
| Anchor | Owner's photo is a casual seat pose; we used it as is. |

## Fixes
1. **Generate the person, not the room.** Crop a tight 2:1 box around the person (head to hands) from
   the 1080p plate, generate that at InfiniteTalk 480p (896x448, near-native for the crop), and put
   it back on the full-resolution plate. No Real-ESRGAN on faces (light Lanczos only). Face pixels
   come from the model at native scale, so no painterly upscale.
2. **Keep all motion.** Replace the difference matte with a person segmentation matte (MediaPipe,
   allowed in DEPENDENCIES) computed on the generated clip itself, dilated and feathered. Head,
   shoulders, hands and cloth all come from the clip. Walls, LEDs and window come from the plate.
3. **More life.** Distill LoRA at 8 steps and scale 0.8 (more texture, less smoothing), audio guide 3
   (stronger expression). The prompt asks for nods, eyebrows, hand gestures and leaning in. A/B test
   on one 6 s Gandhi line before the minute.
4. **Engaged guest frames.** New Gandhi stills: leaning slightly forward, one hand mid-gesture, eyes on
   the host, warm half-smile. 3 variants per angle, face-locked (face distance to the 1931 refs
   < 0.5, and to the approved Gandhi frame < 0.35).
5. **Listening reactions.** While Nithya speaks, 1.5-3 s guest reaction cutaways (silent-audio
   InfiniteTalk: listening, small nod, blink), and anchor reactions during long guest answers. Cut
   like a real podcast: J/L cuts, no single shot longer than ~8 s without a cut or punch-in, the wide
   centre two-shot as the opener.
6. **Living window.** A procedural layer on the plate's window (no new dependencies): headlight and
   taillight points moving both ways along the bridge deck with soft bloom, faint water shimmer, slow
   cloud drift. The same layer for every shot of an angle, so cuts stay continuous.
7. **Lights.** The LED strips stay steady; the person is colour-matched to the plate (warm window key,
   teal rim from the LED side); light direction checked per angle (§21.2); one grade for the whole
   episode: about 12 % less saturation, gentle contrast, real grain, slight halation on highlights.
8. **Anchor system.** `scripts/anchor_frames.py`: Qwen-Image-Edit-2509 with Nithya's face refs and
   each anchor plate. A professional on-air posture (upright, slight lean toward the guest, notes or
   tablet, relaxed hands) in a tailored look (blazer over saree, or a structured saree). 3 styles x 2
   seeds per angle; auto-pick by face distance (< 0.40 to her locked refs), no mic, eyeline to the
   guest. The owner may overrule.
9. **Face lock QA.** Every finished shot: face distance on every 25th frame against the locked
   reference; any frame > 0.45 fails the shot and it is regenerated. No face restorers (GFPGAN,
   CodeFormer).

## Order and cost (Montreal volume, 2x A40 at $1.18/h)
| Step | GPU | Est. $ |
|---|---|---|
| 6, 2, 7 (local code: living window, matte, grade) | none | 0 |
| 8 anchor frames + 4 Gandhi frames (Qwen download on the Montreal volume, first time) | ~60 min | ~1.2 |
| 1+3 A/B: one 6 s Gandhi line, two settings | ~35 min | ~0.7 |
| Full minute + reactions (after the A/B pick) | ~3 h | ~3.5 |
