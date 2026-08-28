# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A pipeline that syncs Basecamp (projects, cards, comments, attachments, native Timesheet entries) into Supabase Postgres, plus a Flask API and a Next.js dashboard for reporting on that data (open-card status by resource, and a daily consolidated work-log report sourced from real logged hours). Internal tool for a small fixed team, gated behind Google OAuth.

**Repo root is this directory.** If your primary working directory is elsewhere (e.g. a parent folder), `cd` here first — `backend/` and `frontend/` are siblings at this level, not nested under something else.

## Architecture

Four pieces, three of which don't share a process:

1. **Basecamp** — source of truth for projects/cards/comments/timesheets. Reached only from `backend/basecamp_client.py`, via the official REST API (endpoint shapes verified against `basecamp/bc-api` on GitHub, not guessed). OAuth2 web-server flow; token stored in `backend/token_store.json` (gitignored, file-based — fine for one long-lived Flask process, would need a real store if this ever runs on serverless/multi-instance).
2. **Supabase Postgres** (`schema.sql`) — the synced data lives in `public` tables keyed on Basecamp's own real IDs (not app-generated), so every sync is a safe re-run: cards/comments/people/time_entries upsert by id; `card_assignees` and `attachments` have no natural single id, so those are handled as delete-the-affected-scope-then-insert instead (see `sync_service.py`). All tables have RLS enabled with no policies — only the `sb_secret_` key (service-role equivalent, bypasses RLS) can read/write them; the frontend never queries Supabase data tables directly, it goes through Flask.
3. **Flask backend** (`backend/`) — owns the Basecamp OAuth dance, runs the sync (`sync_service.py`), and serves the two report endpoints. Entry point `app.py`:
   - `/auth/basecamp/login`, `/auth/basecamp/callback` — one-time Basecamp OAuth (unauthenticated, this app's own login, not the team's).
   - `POST /sync/run` — full re-sync, auth-gated.
   - `GET /reports/resource-status`, `GET /reports/daily-work?date=` — auth-gated.
   - Every protected route runs through `@require_auth` (`auth.py`): validates the bearer token by calling Supabase's own `/auth/v1/user`, then checks the email against `allowed_users.py` (queries the `allowed_users` table).
4. **Next.js frontend** (`frontend/`, App Router) — single dashboard page (`app/page.tsx`) with two report tabs, sortable/filterable, calling Flask with the Supabase session's access token attached. Auth: `app/login/page.tsx` (Google OAuth button only, no email/password), `app/auth/callback/route.ts` (exchanges code for session, checks `allowed_users` via `lib/supabase/admin.ts`, signs back out immediately if not on the list), `proxy.ts` + `lib/supabase/middleware.ts` (re-checks on every request — this is Next 16's renamed `middleware.ts`, see Gotchas). `lib/supabase/client.ts`/`server.ts` are the plain browser/server Supabase clients (anon key); `lib/supabase/admin.ts` is a separate, server-only client using the secret key specifically to read the RLS-locked `allowed_users` table.

**Auth is two independent systems layered together**, not one: Google OAuth (via Supabase Auth) establishes *who you are*; the `allowed_users` table (one `email` column, no other logic) decides *whether that's enough*. Both the frontend (twice — callback + middleware) and the backend (`auth.py`) check the table independently; none of them trust each other. Adding/removing a team member is a row in `allowed_users`, never a code change.

## Commands

Backend (from `backend/`):
```bash
pip install -r requirements.txt
python app.py                    # port 5000, debug=True, use_reloader=False (see Gotchas)
python -m py_compile <file>.py    # quick syntax check before restarting the server
python invite_users.py           # vestigial -- see Current State
python progress_poll.py [cards_total] [comments_total]   # polls sync_runs + row counts while a sync is in flight
```
No test suite exists for the backend.

Frontend (from `frontend/`):
```bash
npm install
npm run dev      # port 3000 (Turbopack)
npm run build
npm run lint
```
No test suite exists for the frontend either. To preview via the Browser-pane tool, the dev server config lives in `.claude/launch.json` at the **primary** working directory root (not inside this repo) — see `D:\ai agents\.claude\launch.json`, entry `basecamp-frontend`, pointing at an absolute path into this repo's `frontend/`.

Restarting Flask after an edit: it's run with `use_reloader=False` on purpose (the reloader restarting mid-sync silently kills the request instead of raising -- happened once). Find and kill the existing `python app.py` process yourself, then relaunch; don't rely on autoreload.

## Key decisions and why

- **Supabase over BigQuery**: this is relational, small-scale data (projects → boards → cards → comments/attachments/time entries); Postgres with FKs fits better than a columnar analytics warehouse.
- **`time_entries` (native Basecamp Timesheet) over ETA/comment-parsing**: an early ask was to infer "hours worked" from card comments; discovered Basecamp has a real Timesheet feature (`GET /reports/timesheet.json`) with actual logged hours per person/card/day, so that's the real data source for the daily-work report instead of any text inference.
- **Basecamp sync is parallel + batched**: comment-fetching (one Basecamp GET per card, ~1500 of them) runs through a bounded thread pool (`COMMENT_FETCH_WORKERS` in `sync_service.py`) with retry/backoff on 429/5xx (`basecamp_client._request`) -- required together, since parallelizing without backoff would trip Basecamp's documented 50-req/10s-per-IP limit faster, not slower. Supabase writes are batched (`WRITE_BATCH_SIZE`), not one row per HTTP round-trip.
- **Google OAuth + `allowed_users` table over magic-link or hardcoded emails**: the team wanted a single "Continue with Google" button, not an email-link flow. Google OAuth alone only restricts by *organization* (Internal app = any `prodbrew.com` account), not by *person* -- `allowed_users` is what actually restricts to the named few, and it's a table (not a hardcoded array) specifically so adding someone is a data change, not a redeploy.

## Known gotchas (already hit, already fixed -- don't re-derive)

- **Next.js 16 renamed `middleware.ts` to `proxy.ts`** (function export also renamed `middleware` → `proxy`). This repo's route-protection file is `frontend/proxy.ts`. `frontend/AGENTS.md` (auto-generated by `next dev`, re-appears if deleted) carries this warning generally: **treat this Next.js version as unfamiliar and check `node_modules/next/dist/docs/` before assuming API/convention knowledge from training data.**
- **Postgres `ON CONFLICT DO UPDATE` rejects a batch containing two rows with the same key** (error 21000) -- e.g. the same person appearing twice in one page of comment authors. `backend/supabase_client.py`'s `upsert()` dedupes client-side by key before sending, for exactly this reason. If you add a new batched upsert call site, it needs this too (or route through the existing helper).
- **`attachments` has no natural per-row id** (Basecamp embeds them inline in card/comment payloads, not as addressable records) -- upsert-by-id silently duplicates on every re-sync instead of erroring. Handled as delete-the-batch's-scope-then-insert in `sync_service.py`, same pattern as `card_assignees`. If you add another attachment write path, follow the same pattern, not `upsert()`.
- **Supabase's built-in transactional email (used by `invite_users.py`) has a very low rate limit** -- expect "email rate limit exceeded" on more than a couple of invites in a short window. Not an error in the code; there's no workaround short of configuring custom SMTP in the Supabase dashboard (not doable via API).
- **Basecamp's real rate limit is 50 requests/10s per IP**, enforced dynamically, `Retry-After` header on 429. `basecamp_client._request` already retries on 429/5xx with backoff -- if you add new Basecamp calls outside that helper, route them through it rather than raw `requests.get`.

## Current state / what's pending

- Pushed to GitHub (`main`, three commits as of this writing). Both servers currently only run locally (`localhost:5000` / `localhost:3000`) -- nothing is deployed yet.
- Planned deployment: Next.js frontend on Vercel, later pointed at the custom domain `hekaoton.in`. **Flask cannot go on Vercel** (serverless, doesn't fit a long-lived process with file-based OAuth token storage) -- it needs separate hosting, not yet chosen. Once both exist: update `NEXT_PUBLIC_API_BASE` (frontend), the Basecamp OAuth redirect URI (`test.env` + Basecamp's own app settings), and add the real URLs to Supabase's Auth redirect allow-list (dashboard-only setting, not API-reachable).
- `invite_users.py` and the Supabase-magic-link invite flow it sends are **vestigial** -- the team pivoted to Google OAuth mid-project as the actual login method. Two of the three original magic-link invites went out before the pivot; they're harmless leftovers, not part of the live auth path. Don't extend that script; extend `allowed_users` instead.
- Reporting is currently two fixed views (resource-status, daily-work); no per-project dashboard/aggregate view or LLM-based comment summarization yet -- both were flagged as later scope by the team, not started.

## Configuration

Secrets live in `test.env` (repo root, gitignored -- note the non-standard name, `config.py` loads it explicitly rather than relying on `.env` auto-discovery) and `frontend/.env.local` (gitignored). Neither is checked into git; **scan any staged diff for secret values before committing in this repo** (`git diff --cached | grep -i sb_secret` or similar) -- there's already been one near-miss where a debug script hardcoded the Supabase secret key.

Required vars: `BASECAMP_CLIENT_ID/SECRET/ACCOUNT_ID/REDIRECT_URI/USER_AGENT`, `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `SUPABASE_KEY` (anon, backend-side name) / `NEXT_PUBLIC_SUPABASE_ANON_KEY` (same value, frontend-side name), `FLASK_SECRET_KEY`, `NEXT_PUBLIC_API_BASE`, `NEXT_PUBLIC_SUPABASE_URL`, `SUPABASE_SECRET_KEY` (frontend copy, server-only, no `NEXT_PUBLIC_` prefix -- used only by `lib/supabase/admin.ts`).
