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
