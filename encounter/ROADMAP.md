# ROADMAP.md — The Encounter

Work in order; a milestone is done only when its CHECKLIST.md items pass (spec §12, phases §13).

| M | Goal | Acceptance check |
|---|---|---|
| **M0** | Scaffold + setup check | Layout §3 (with the `navura_core/` + `verticals/encounter/` split, §16); 15 governance files; `CLAUDE.md` §4; `.gitignore` covers `.env`, `.venv`, `episodes/*/clips`, `*.wav`, `node_modules`; Part A plugins/skills/MCPs installed and pinned; `enc --help` and **`enc doctor`** run; pytest green |
| **M1** | **Frontend first** | Every page in §14.6 built in React against a **typed mock API** (MSW or fixtures that match the §14.4 OpenAPI contract), including live-timeline simulation, gate flow, Manual tasks upload, System page, light and dark themes, phone layout for gates. Passes the design rules in §20.1: Playwright screenshots of every page at 1440 px and 390 px reviewed by the Design Critic agent (Impeccable + Taste) with zero open findings; Lighthouse accessibility ≥ 95; owner approves the look at gate G-UI |
| **M2** | **Backend** | FastAPI implements the §14.4 contract exactly (OpenAPI generated, frontend types generated from it); SQLite events + SSE; localhost-only access with the same-origin check (§14.5); Sheets mirror (§15); cost ledger and spend cap; GPU bridge and ElevenLabs client with health checks (stubbed jobs); frontend switched from mocks to the real API with no UI changes; restart-resume works; job queue, pools and scheduler pass the 3-episode test (§23.5); pytest + Playwright end-to-end green |
| **M3** | **Agents** | LangGraph graph (§14.2) with stub stage nodes; Claude task queue; gate protocol; Manual tasks; agent company (§19): agent files, reviewer nodes, Council at G3/G9/Release; dry run on a stub episode where every agent, reviewer and gate fires once and appears on the timeline and in Sheets; then two stub episodes side by side (§23.5) |
| **M4** | Lock assets | Only the A6 files used; watermark removed on `w*.png`; angle plates A1–A6, cutaway and empty wide made from `plate_master.png` + anchor refs (via Nano Banana Manual tasks), approved at gate G0, hashed in `CONSTRAINTS.md`; every plate passes the 180-degree, eyeline, mic-placement and light-direction checks (§21.1–21.2) |
| **M5** | Voices | Nithya's voice designed with ElevenLabs from her clip's style, 3 candidates, owner picks at G5, voice ID locked; 3 English test lines; a 60 s two-speaker dialogue in English; the archive-guest chain (§8, stage 8) runs end to end on one public-domain recording; costs logged |
| **M6** | Talking-shot test (RunPod trial) | 10 s of Nithya speaking an ElevenLabs line from her A3 close plate at 720p on RunPod; pod auto-stops; GPU seconds and $ logged; 1080p upscale; talking head composited over the static plate (§21.2); **cost model written to MODELS.md:** GPU seconds per finished second of video, $ per finished minute, and the projected $ and calendar days for one 10-minute episode; owner rates realism 1–5 → decide to top up RunPod or switch to Kaggle |
| **M7** | 60-second scene | Cold open + intro + reveal without a guest: talking shots, reaction, insert, cutaway, lower third, assembled; passes C2–C6 and every rule in §21; becomes the golden test |
| **M8** | Reaction library | ~40 LivePortrait loops for A3 and A5, approved at a gate |
| **M9** | Full episode | Stages 1–15 end to end for the first guest the owner names; 10 minutes (or 5 if M6 throughput or the spend cap demands) |
| **M10** | Packaging | Shorts bake-off, 8 shorts, 3 thumbnails, `post_copy.md` with the label checklist, OpenMotion end card, release-tracker rows; show name locked |
| **M11** | Final polish | Website re-audited against the real M9 episode (design rules §20.1, accessibility, performance); HANDOVER.md written as the operating manual |

Status: **M0–M5 done** (M5 on 2026-12-13; M9 stage code and M1–M3 merged earlier). Next: **M6** talking-shot test on RunPod.
