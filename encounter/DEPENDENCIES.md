# DEPENDENCIES.md — The Encounter

Only what is listed here may be installed (CLAUDE.md). Ask the owner before adding anything. Full lock: `requirements.lock`.

## System (Homebrew / global npm)

| Tool | Version |
|---|---|
| Python | 3.11.18 |
| Node | v22.24.0 |
| ffmpeg | 9.0.1 |
| git-lfs | 3.8.1 |
| gh | 2.107.0 |
| jq | jq-1.8.2 |
| pnpm | 12.29.0 |
| lighthouse | 13.8.0 |
| Playwright Chromium | chromium_headless_shell-1259 chromium-1259  |

## Python (A3 + §14.8)

| Package | Version |
|---|---|
| kaggle | 2.2.5 |
| runpod | 2.5.0 |
| elevenlabs | 2.82.0 |
| huggingface_hub | 0.36.2 |
| typer | 0.29.3 |
| pydantic | 2.14.4 |
| fastapi | 0.168.0 |
| uvicorn | 0.56.0 |
| sse-starlette | 3.7.1 |
| jinja2 | 3.1.6 |
| python-multipart | 0.0.34 |
| python-ulid | 4.2.0 |
| httpx | 0.29.0 |
| langgraph | 1.3.3 |
| langgraph-checkpoint-sqlite | 3.2.0 |
| langchain-core | 1.9.4 |
| opencv-python | 5.1.0.95 |
| pillow | 13.0.0 |
| numpy | 2.4.6 |
| rembg | 2.0.91 |
| faster-whisper | 1.2.1 |
| whisperx | 3.8.6 |
| yt-dlp | 2026.12.06 |
| demucs | 4.1.0 |
| auto-editor | 31.12.0 |
| scenedetect | 0.7.4 |
| pytest | 9.2.0 |
| pytest-asyncio | 1.5.0 |
| langchain-groq | _allowed, not installed (optional, off by default)_ |
| bcrypt | _not a direct dependency (no login); stays as paramiko's dependency_ |
| gspread, google-auth | _allowed only if the service-account Sheets writer is used_ |
| deepfilternet | 0.5.6, own venv `.venv-tools/deepfilter` (torch 2.0.1, torchaudio 2.0.2; M5) |
| voicefixer | 0.1.3, own venv `.venv-tools/voicefixer` (torch 2.1.2, torchaudio 2.1.2, numpy<1.24, librosa 0.9.2, setuptools<70; M5) |

Later, by milestone: F5-TTS, Chatterbox, IndicF5 (M5); LivePortrait (M8); AudioSR, Seed-VC, InfiniteTalk/Wan2GP, Qwen-Image-Edit, Real-ESRGAN in the RunPod image (M6).

## Claude Code plugins, skills, MCP servers (Part A4, project scope)

One commit each; reason in DECISIONS.md. Revert the commit to remove.

| Item | Source | Pinned version / commit | Installed |
|---|---|---|---|
| superpowers (plugin) | obra/superpowers-marketplace → obra/superpowers | v7.1.0 (522986dabe61) | 2026-12-12 |
| skill-creator, frontend-design | anthropics/skills | c82f95bc9d46 | 2026-12-12 |
| vercel-labs/agent-skills: web-design-guidelines | vercel-labs/agent-skills | 18e8440f8e9e | 2026-12-12 |
| Leonxlnx/taste-skill: design-taste-frontend | Leonxlnx/taste-skill | 952435f63ace | 2026-12-12 |
| nextlevelbuilder/ui-ux-pro-max-skill: ui-ux-pro-max | nextlevelbuilder/ui-ux-pro-max-skill | 24355cfcc529 | 2026-12-12 |
| blader/humanizer: humanizer | blader/humanizer | a32f24407364 | 2026-12-12 |
| charlie947/social-media-skills: hook-generator post-writer post-formatter pinned-comment youtube-thumbnail content-matrix | charlie947/social-media-skills | 10ca79c0ec0b | 2026-12-12 |
| vyralcontent/content-skills: viral-hooks viral-short-form viral-short-form-ideas viral-youtube-shorts viral-instagram-reels viral-captions-and-ctas | vyralcontent/content-skills | 349e495d9702 | 2026-12-12 |
| coreyhaines31/marketingskills: copywriting copy-editing social video content-strategy product-marketing cold-email prospecting | coreyhaines31/marketingskills | 64d38bd2457a | 2026-12-12 |
| alexsmedile/hormozi-skills: hormozi-offer offer-angles value-perception bonus-stack pricing-strategy objection-destroyer hormozi-pitch landing-page-copy hormozi-hooks | alexsmedile/hormozi-skills | 910545c278d9 | 2026-12-12 |
| pbakaus/impeccable: impeccable | pbakaus/impeccable | v4.13.8 (d5d8b7526ed8) | 2026-12-12 |
| mvanhorn/last30days-skill: last30days | mvanhorn/last30days-skill | 3c8e96b510ef | 2026-12-12 |
| Panniantong/Agent-Reach: agent-reach | Panniantong/Agent-Reach | 3bf3f00078d3 | 2026-12-12 |
| JuliusBrussee/caveman: caveman | JuliusBrussee/caveman | c5fea1e0b4f1 | 2026-12-12 |
| heygen-com/hyperframes: CLI + render/ project + hyperframes, hyperframes-cli, hyperframes-registry | heygen-com/hyperframes | CLI v0.10.37; skills e3e72ab82bea | 2026-12-12 |
| VoltAgent/awesome-claude-code-subagents (6 engineering templates) | VoltAgent/awesome-claude-code-subagents | ed74d115b7fb | 2026-12-12 |
| msitarzewski/agency-agents (14 content/growth templates) | msitarzewski/agency-agents | dca2ec4dfad6 | 2026-12-12 |
| context7 (MCP) | upstash/context7 | @upstash/context7-mcp@4.9.9 | 2026-12-12 |
| playwright (MCP) | microsoft/playwright-mcp | @playwright/mcp@0.0.87 | 2026-12-12 |
| shadcn (MCP) | shadcn-ui/ui | shadcn@4.24.1 | 2026-12-12 |
| aiwithremy/claude-skills-llm-council: llm-council | aiwithremy/claude-skills-llm-council | 55ee36e89e0f | 2026-12-12 |

## Website (web/app, pnpm; §14.1)

Exact pins; lockfile `web/app/pnpm-lock.yaml`.

| Package | Version |
|---|---|
| @fontsource-variable/inter | 5.3.1 |
| @tanstack/react-query | 5.108.7 |
| @tanstack/react-table | 8.21.3 |
| class-variance-authority | 0.7.1 |
| clsx | 2.1.1 |
| lucide-react | 0.577.0 |
| radix-ui | 1.8.4 |
| react | 19.3.1 |
| react-dom | 19.3.1 |
| react-router | 7.18.7 |
| sonner | 2.0.8 |
| tailwind-merge | 3.7.3 |
| @playwright/test | 1.66.0 |
| @tailwindcss/vite | 4.3.5 |
| @testing-library/jest-dom | 6.9.1 |
| @testing-library/react | 16.3.3 |
| @types/node | 22.20.8 |
| @types/react | 19.3.3 |
| @types/react-dom | 19.3.0 |
| @vitejs/plugin-react | 5.2.0 |
| jsdom | 26.1.0 |
| msw | 2.15.0 |
| tailwindcss | 4.3.5 |
| tw-animate-css | 1.4.0 |
| typescript | 5.9.3 |
| vite | 7.3.8 |
| vitest | 3.2.7 |

## Face checks for QA (owner choice 2026-12-12: MediaPipe + face_recognition)

| Package | Version | Note |
|---|---|---|
| mediapipe | 1.4.0 | installed `--no-deps` so it uses the existing `opencv-python` (its `opencv-contrib-python` would be a second, clashing cv2) |
| face_recognition | 1.3.0 | installed `--no-deps`; uses `dlib-bin` |
| dlib-bin | 20.0.1.post1 | prebuilt dlib for arm64, no compile |
| face_recognition_models | 0.3.0 | needs `pkg_resources` |
| setuptools | 80.9.0 | pinned below 81 because face_recognition_models imports `pkg_resources` |
| absl-py, flatbuffers, sounddevice | 2.5.1, 25.12.19, 0.5.6 | mediapipe's own deps |

`pip check` reports two expected mismatches (mediapipe wants opencv-contrib-python; face_recognition wants the name `dlib`); both are satisfied by the packages above. Verified: Nithya w1 vs w2 face distance 0.275 (same person < 0.6); empty studio plate has no face.

## Model weights added 2026-12-17 (owner OK)
- lightx2v step-distill LoRA for Wan2.1 14B (`Kijai/WanVideo_comfy` @ 8260d42, `Wan21_T2V_14B_lightx2v_cfg_step_distill_lora_rank32.safetensors`, 317 MB). Used by InfiniteTalk talking shots: 4 steps instead of 40 (README of MeiGen-AI/InfiniteTalk). Downloaded to the RunPod volume only.

## Added 2026-12-18 (owner OK: "ok'" for the LongCat experiment, "go ahead" for the Qwen speed LoRA)
- LongCat-Video-Avatar 1.6 (MIT): repo `meituan-longcat/LongCat-Video` @ 58eb336, weights `meituan-longcat/LongCat-Video` @ 03b5552 (tokenizer, text encoder, VAE, scheduler) and `meituan-longcat/LongCat-Video-Avatar-1.6` @ acfc628. Own pod venv `longcat`: torch 2.6.0 / torchvision 0.21.0 / torchaudio 2.6.0 (cu124), flash-attn 2.7.4.post1 wheel, the repo's requirements files. RunPod volume only.
- Qwen-Image-Lightning 8-step LoRA for Qwen-Image-Edit-2509 (Apache-2.0): `lightx2v/Qwen-Image-Lightning` @ d468c53, `Qwen-Image-Edit-2509-Lightning-8steps-V1.0-bf16.safetensors`; loaded by diffusers through `peft==0.17.1` in the pod `qwen` venv. RunPod volume only.
- Mac: none (rembg's `u2net_human_seg` model, fetched by the already-allowed rembg on first use, gives the person matte for the lens look).
