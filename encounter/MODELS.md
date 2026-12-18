# MODELS.md — The Encounter

Tools and models in use (spec §6), with pinned versions/revisions and measured throughput.

| Job | Tool | Version / HF revision | Throughput |
|---|---|---|---|
| Transcribe | faster-whisper, whisperX | see DEPENDENCIES.md | — |
| Vocal isolation | Demucs htdemucs | see DEPENDENCIES.md | — |
| Talking shots | InfiniteTalk via Wan2GP | pinned in M6 | M6 cost model |

Cost model (GPU s per finished second, $ per finished minute): written in M6.

## InfiniteTalk speed (measured 2026-12-17)
- Default (40 steps, text + audio CFG = 3 passes), 720p, A100 80GB: 142 s per step, ~95 min per 81-frame chunk. Model load from the network volume: ~10 min.
- With the lightx2v LoRA (`params.lora = "lightx2v"`): 4 steps, text guide 1, audio guide 2, shift 2. Check face likeness after (README warns distill LoRAs can weaken ID).
- RTX 4090 pods: InfiniteTalk 14B is SIGKILLed (exit -9) while "Creating WanModel" (pod RAM limit). Use 48 GB+ cards only.

### Qwen-Image-Edit-2509 + Lightning 8-step LoRA (measured 2026-12-18, A100 80GB)
- 40 steps, true CFG 4: ~2 min of denoising per 1080p frame, 6.5–9.5 min per item with load; 8 frames = $2.35.
- Lightning (8 steps, CFG 1): 3.1 s/step = ~25 s per frame; same look. Face match improved: Nithya blazer 0.518 → 0.301, Gandhi gesture vs approved frame 0.332 → 0.273. Default for frames from now on (`params.lora = "lightning"`).
- LongCat-Video-Avatar on 2x A40 (2026-12-18): OOM-killed twice (pod RAM cgroup 100 GB; both ranks load the model, int8 path, even with accelerate). Use one 80 GB card (H100/A100): C2 and the singles ran there fine.
