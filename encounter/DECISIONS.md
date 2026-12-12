# DECISIONS.md — The Encounter

Append-only gate and decision log. Gate lines follow spec §9:
`<date> <episode_id> <stage> user=<x> claude=<y> final=<z> agreed=<bool> reason="…"`

Non-gate decisions (dependencies, architecture) use `<date> DECISION <topic> reason="…"`.

2026-12-12 DECISION scaffold reason="M0 scaffold built before Part A4 plugins (owner choice) so every plugin gets a pin in DEPENDENCIES.md and its own commit"
2026-12-12 DECISION skills-scope reason="Owner chose the full §A4 list; the 7 packs not in §6.1 Adopt are adopted in §19.3 (Trend Scout, Humanizer, Council, Sales, Social)"
2026-12-12 DECISION add:superpowers (plugin) reason="§6.1: plan-before-build, test-first, debugging discipline for every milestone. Reviewed: one SessionStart hook injecting its own skill text, local only; it defers to CLAUDE.md"
2026-12-12 DECISION add:skill-creator, frontend-design reason="§6.1: per-stage SKILL.md authoring (M0+) and website look (M1, M11). Official Anthropic skills; installed by skill name instead of the 12-skill example-skills plugin"
2026-12-12 DECISION add:vercel-labs/agent-skills: web-design-guidelines reason="§6.1: checks the website before M1/M11 are done. Only web-design-guidelines; deploy/React skills left out"
2026-12-12 DECISION add:Leonxlnx/taste-skill: design-taste-frontend reason="§6.1/§20.1: anti-generic design rules; every page passes before M1. Has a Stop hook running its local gate.mjs. Its marketing-site layout rules (hero, shaders) lose to §20.1 (app UI, no hero)"
2026-12-12 DECISION add:nextlevelbuilder/ui-ux-pro-max-skill: ui-ux-pro-max reason="§6.1: app UI/UX patterns for dashboards, timelines, forms (M1). Main skill only; banner/slides/brand sub-skills left out"
2026-12-12 DECISION add:blader/humanizer: humanizer reason="§19.3: removes AI tone from scripts, descriptions, post copy"
2026-12-12 DECISION add:charlie947/social-media-skills: hook-generator reels-scripting post-writer post-formatter pinned-comment youtube-thumbnail content-matrix reason="§19.3: hooks, Reels/Shorts structure, posting copy, thumbnail text. Left out: gemini-* (Gemini API), analytics/profile/newsletter skills"
2026-12-12 DECISION add:vyralcontent/content-skills: viral-hooks viral-short-form viral-short-form-ideas viral-youtube-shorts viral-instagram-reels viral-captions-and-ctas reason="§19.3: hooks grounded in videos that performed. Left out: viral-tiktok-content (TikTok not a target platform)"
2026-12-12 DECISION add:coreyhaines31/marketingskills: copywriting copy-editing social video content-strategy product-marketing cold-email prospecting reason="§6.1: titles, descriptions, hooks, thumbnail text in Packaging; client pitch page; brand outreach. 8 of 53 skills (ads, SEO, SaaS, paywall skills left out)"
2026-12-12 DECISION add:alexsmedile/hormozi-skills: hormozi-offer offer-angles value-perception bonus-stack pricing-strategy objection-destroyer hormozi-pitch landing-page-copy hormozi-hooks reason="§18.3/§19.3: Sales agent packages brand-client offers. Offer skills only; audit-offer left out (§19.3 skips Hormozi Audit), product/plugin skills left out"
2026-12-12 DECISION remove:reels-scripting reason="needs APIFY_API_TOKEN + GOOGLE_AI_API_KEY: paid/extra APIs break C1; Apify deferred in §6.1"
2026-12-12 DECISION add:pbakaus/impeccable: impeccable reason="§6.1/§20.1: design critic for the website (M1, M11). Claude Code build (.claude/skills). Downloads its checksum-verified engine binary to ~/.impeccable; telemetry and uploads off via DO_NOT_TRACK + IMPECCABLE_NO_TELEMETRY in .claude/settings.json"
2026-12-12 DECISION add:mvanhorn/last30days-skill: last30days reason="§19.3: Trend Scout research. Limits: no browser-cookie reads and no ScrapeCreators or other paid sign-ups without the owner's OK (C1); free sources only"
2026-12-12 DECISION add:Panniantong/Agent-Reach: agent-reach reason="§19.3: Trend Scout reads YouTube/Reddit/X for viewer questions. Skill file only; the agent-reach CLI (stealth browser, copies Chrome logins) is NOT installed and needs owner approval"
2026-12-12 DECISION add:JuliusBrussee/caveman: caveman reason="§6.1: terse replies in build sessions only, opt-in via /caveman; never for research, scripts or gate debates. Core skill only; its workflow skills overlap superpowers"
2026-12-12 DECISION add:heygen-com/hyperframes: CLI + render/ project + hyperframes, hyperframes-cli, hyperframes-registry reason="§6/§6.1: titles, lower thirds, logo inserts, photo parallax (M7+). init run with --skip-skills (its default installs skills globally, against §6.1). Left out: media-use (HeyGen paid), style-sampling and reverse-any-video (HyperFrames Pro). Telemetry off"
2026-12-12 DECISION add:VoltAgent/awesome-claude-code-subagents (6 engineering templates) reason="§19.3: starting templates for tech-lead, backend, frontend, QA, DevOps, code-reviewer. Held in verticals/encounter/agents/templates until M3 edits them to §20.3"
2026-12-12 DECISION add:msitarzewski/agency-agents (14 content/growth templates) reason="§19.3: starting templates for CEO, Showrunner, Trend Scout, Research Desk, Writers, Art, Producer, Editor, Motion, Social, Sales, Design Critic. Held in verticals/encounter/agents/templates until M3"
2026-12-12 DECISION add:context7 (MCP) reason="§6.1: current library docs (LangGraph, FastAPI, ElevenLabs, RunPod, HyperFrames, Kaggle) so code uses today's APIs. Sends library names and doc queries to context7.com, nothing else"
2026-12-12 DECISION add:playwright (MCP) reason="§6.1/§19.3: QA Engineer screenshots and click-tests every page and gate flow (M1+). Local browser; pinned instead of @latest"
2026-12-12 DECISION add:shadcn (MCP) reason="§6.1: correct, current shadcn/ui components for the website (M1). mcp init added shadcn as a devDependency; pinned exactly, @latest replaced"
2026-12-12 DECISION add:aiwithremy/claude-skills-llm-council: llm-council reason="§19.2/§19.3: Council pattern (advisors + chairman) at G3, G9, Release; Claude subagents only, no extra APIs. Spec's aiwithremy/claude-skills no longer exists; same author's repo. M3 must adapt from 5 advisors + 5 reviews to §19.2's 3 advisors + CEO chairman (usage budget §19.4)"
