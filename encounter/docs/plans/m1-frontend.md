# M1 plan — website against a typed mock API (Phase 2)

Acceptance (spec §12 M1): every §14.6 page in React against a typed mock API matching the §14.4
contract; live-timeline simulation; gate flow; Manual-tasks upload; System page; light + dark;
phone layout for gates; §20.1 rules; Playwright screenshots at 1440 and 390 px reviewed by the
Design Critic (Impeccable + Taste + UI UX Pro Max + web-design-guidelines) with zero open
findings; Lighthouse accessibility ≥ 95; owner approves the look at gate G-UI.

## Stack (spec §14.1; all in DEPENDENCIES.md)
Vite + React + TypeScript, Tailwind CSS, shadcn/ui (Radix), TanStack Query, TanStack Table,
lucide-react, Inter (self-hosted via @fontsource), MSW for the mock API, Vitest, Playwright.
Lives in `web/app/`. `pnpm dev` while building; FastAPI serves the build from M2.

## Brand tokens (sampled from logo_full.png, 2026-12-12)
- Logo teal `#37b4aa` — accents, focus ring, logo only (2.6:1 on white: not for text).
- Text/button teal `#1f7a73` (≥ 4.5:1 on white) light theme; `#5ccdc2` on dark.
- Gold `#c5ab5c` — sparing accent (gate "your turn" badge, selected pick), never body text.
- Neutrals: warm greys around `#e4e2dd` (logo backdrop) for surfaces; near-black text.

## Steps (each a commit; tests first where logic exists)
1. Scaffold `web/app` (Vite React TS), Tailwind, shadcn init, Inter, tokens as CSS variables, light/dark.
2. API contract: `src/api/types.ts` from §14.3/§14.4 (Episode, Event, Gate, ClaudeTask, ManualTask,
   Health) + `src/api/client.ts` (plain fetch; no login, §14.5). The same types become generated-from-OpenAPI in M2.
3. Mock layer: MSW handlers + realistic fixtures (2–3 episodes at different stages, IST times,
   real-looking costs) + an SSE simulator emitting events every few seconds.
4. App shell: sidebar nav, top bar (live/reconnecting dot, running pods, today's spend vs cap),
   theme toggle, keyboard shortcuts (`g e`, `g t`, `/`, `j/k`), toasts.
5. Pages (no login page): Episodes (lanes, waiting-on, Run) → New episode (§7.2 form, mic buttons,
   uploads) → Timeline (stage bar, SSE feed, filters, payload + artifact preview) → Gate
   (options, blind pick, reveal, why, reply, decide; 390 px) → Gate inbox → Claude tasks →
   Manual tasks (prompt copy, refs, drop zone) → System (health, spend, slots, metrics) → `/design`.
6. Playwright: screenshots of every page at 1440/390, light/dark; smoke click-through of the gate flow.
7. Review loop: Design Critic pass, fix findings, Lighthouse a11y ≥ 95, then gate G-UI with the owner.
