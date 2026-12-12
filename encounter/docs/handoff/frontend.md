# Frontend handoff (M1)

Branch `worktree-agent-a8836f0f58fdbaaa7`, fast-forwarded from `ENCOUNTER_PODCAST` at 34102b7 (the worktree started from `main`, which has no project folder).
Owns `web/app/**` and `tests/e2e/**` only.

## Done

The whole §14.6 site in `web/app/`, built against an MSW mock of every contract endpoint, aligned with contract v1.1 and the backend's `openapi.json`.

- **Stack (pinned exactly, `pnpm-lock.yaml` committed):** Vite 7.3.8, React 19.3.1, TypeScript 5.9.3, Tailwind 4.3.5, shadcn/ui (Radix, `radix-ui` 1.8.4), TanStack Query 5.108.7, TanStack Table 8.21.3, lucide-react 0.577.0, Inter variable (@fontsource), sonner, MSW 2.15.0, Vitest 3.2.7, Playwright 1.66.0 (matches the installed Chromium 1259). I pinned the latest release of majors I know well instead of brand-new majors (Vite 8, MSW 3, Table 9, TS 7).
- **Pages (no login):**
  - Episodes: lanes showing stage, waiting-on, ETA, cost and the last event; Run, or "Open G3 Script" when the episode waits on you.
  - New episode: all §7.2 fields in Basics / Story / Brand / Look & sound / Delivery; a mic per field (MediaRecorder → `/api/transcribe`); "Speak the full brief"; uploads; every empty field shows "Auto" and what will fill it; warns before leaving with unsaved changes.
  - Timeline (`/timeline` and `/episodes/:id`): stage bar, live SSE feed with slide-in highlight and IST day groups, filters in the URL (stage, type, actor, episode, search), j/k, event detail with JSON payload and inline image/audio/video/JSON previews. Deep links resolve through `GET /events/{id}`.
  - Gate: options side by side, blind pick, reveal, why box with mic, Claude's reply (2 rounds at most), Decide. Also "Send back for a redo" (note required) with an attempt badge. Quick accept only where allowed. Sticky action bar at 390 px. Picks are optimistic and roll back on error.
  - Gate inbox: open gates and manual tasks across episodes, by priority.
  - Claude tasks: TanStack Table with agent, sorting, and expandable input/output.
  - Manual tasks: copy prompt, reference downloads, multi-file drop zone, optimistic upload with rollback, then approve.
  - System: health, spend vs cap, running pods in red, GPU time, ElevenLabs credits, disk, slots per pool, Sheets backlog, spend per episode, §18.3 metrics, last errors.
  - `/design`: every token, component and state.
- **Shell:** sidebar, top bar (live / connecting / reconnecting, pods, spend vs cap), light and dark themes via CSS variables, shortcuts (`g e/t/i/n/s`, `/`, `j/k`, `?`), toasts for background events, skeletons, empty states, inline errors with retry, relative + absolute IST times, tabular numbers, skip link.
- **API layer:**
  - `src/api/types.ts` mirrors contract v1.1.
  - `src/api/contract.test.ts` checks every model's fields and the full endpoint list against `src/api/openapi.snapshot.json` (a copy of `web/api/openapi.json`). It passes, so the types match the backend.
  - `client.ts`: plain fetch, no cookies, `Idempotency-Key` on POSTs.
  - `sse.ts`: lets the browser retry on its own; after a hard close it reconnects with backoff and `?last_event_id=`, and drops duplicates.
- **Mocks** (`src/mocks/`): stateful.
  - Four episodes: Kalam at G1, Vivekananda at G3, Amul rendering on RunPod, Bhagat Singh released.
  - The SSE simulator renders Amul shot by shot, stops the pod, and opens G8 with a toast.
  - Claude replies to a gate's "why".
  - Upload a file named `fail*` to test rollback.
  - `?sim=off` or `localStorage enc.sim=off` freezes the simulation; `enc.latency` (ms) sets the delay.
- **Run:**
  - `cd web/app && pnpm install && pnpm dev` (mocks on, http://127.0.0.1:5173).
  - `pnpm dev:real` (`VITE_MOCK=0`) proxies `/api` to 127.0.0.1:8787.
  - `pnpm build` writes `web/app/dist`. It currently includes the mocks; for production use `VITE_MOCK=0 pnpm build`.
- **Tests:**
  - `pnpm test`: **75 Vitest tests pass.** They cover the client, SSE reconnect/resume, the gate flow reducer, formatting, the client against the real MSW handlers (gate protocol, redo, uploads, simulator), and the OpenAPI contract.
  - `pnpm e2e`: **55 Playwright tests pass.**
    - 44 screenshots: 11 pages × 1440/390 × light/dark, each also checked for no page errors and no horizontal overflow.
    - 11 flows: the gate disagree/why/reply/decide path at 1440 and at 390, agree, quick accept on a phone, redo, manual upload rollback/retry/approve, new episode, live stream, shortcuts, URL filters, event deep link.
  - Screenshots are in `tests/e2e/screenshots/`.
- **Lighthouse 13.8 accessibility** on the production build: **100 on all 10 pages tested, in both light and dark.** This was after fixing four audit failures: stage-bar targets, file input labels, the System `<dl>` structure, and a loading-state role.
- **Design Critic pass** (impeccable, taste, ui-ux-pro-max, web-design-guidelines; §20.1 wins). Fixed:
  - Done and running looked alike in dark mode.
  - Released episodes showed a dead Run button.
  - Last errors were squeezed at 390 px.
  - Gate step connectors wrapped badly on phone.
  - Approve appeared before an optimistic upload had finished (a real race).
  - j/k dropped keypresses that came faster than a render.
  - A redo kept the old selection.
  - The IST "just now" wording was off.

## Needs from owner

- **Gate G-UI:** look at `tests/e2e/screenshots/` (or `pnpm dev`) and approve the look, or give notes. M1 isn't complete without this.
- The sidebar uses `logo_mark.png` with its grey backdrop, which reads as a light square in dark mode. Keep it, or supply a transparent mark.

## Contract requests

1. **Brief uploads:** there is no endpoint to upload files with a new brief. Proposal: `POST /api/episodes` as multipart (`brief` JSON + `files[]`), or `POST /api/uploads` returning paths for `brief.uploads.value`. Until then the form sends only the file names in `brief.uploads`.
2. Optional: an `ETag`/`version` on `Gate` so two tabs can't decide the same gate twice. Today a 409 `already_decided` covers it.

## New dependencies

Everything is in `web/app/package.json`, pinned exactly. All of it is in the §14.1 stack except these helpers that the stack implies:
- shadcn's peers: `class-variance-authority` 0.7.1, `clsx` 2.1.1, `tailwind-merge` 3.7.3, `tw-animate-css` 1.4.0, `sonner` 2.0.8 (shadcn's toast).
- `@tailwindcss/vite` 4.3.5.
- `react-router` 7.18.7 (routing).
- Test-only: `@testing-library/react` 16.3.3, `@testing-library/jest-dom` 6.9.1, `jsdom` 26.1.0.

**Please add these to DEPENDENCIES.md.** No openapi-typescript: the contract test does the drift check without a generator.

## Open issues

- **Not yet run against the real backend.** That backend lives on another branch, and running it was outside my paths. The contract test passes against its OpenAPI, so `pnpm dev:real` should work. The first thing to check is `/api/events/stream` through the Vite proxy (SSE buffering).
- **Bundle size:** the main chunk is 505 kB (160 kB gzip) with the mocks inside. Fine on localhost; a production `VITE_MOCK=0` build drops MSW.
- **Copy uses sentence case.** web-design-guidelines asks for Title Case on buttons; I kept sentence case (Linear/Vercel style, and frontend-design's rule). Switch if the owner prefers.
- **Full-page screenshots** show the fixed sidebar ending at the viewport height. That is how Playwright captures it, not a layout bug.
