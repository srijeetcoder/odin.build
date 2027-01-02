# Odin Website — Specification

> Status: spec only. This document describes a **separate website** (frontend +
> backend, in a new GitHub repository Srijeet will provide) that Srijeet will
> build himself with Claude. It is **not** website code, and nothing here
> changes the Odin CLI.
>
> One-line summary: **Odin stays a CLI tool — the CLI is the stronger, real
> product. The website is a simple window into it**: sign in with Google, see
> your AIs and usage, watch training live in plain words, and ask for an AI
> to be made or trained — while the actual work still runs locally in the
> user's own CLI on their own PC.

---

## 1. Product principles (non-negotiable)

These rules override any design or convenience idea. If a feature breaks one,
the feature does not ship.

1. **CLI first, CLI stronger.** Every real capability lives in the CLI. The
   website never becomes a second, weaker copy of Odin. If the website is
   down, Odin still works fully offline/locally.
2. **Core AI is local.** The user's AI (model + RAG) runs on the user's PC
   (or their own deployment). The website server never runs the user's AI,
   never answers chats for it, and never holds its model files.
3. **Teacher keys and secrets NEVER go to the server.** No teacher API key
   (Gemini, Grok, OpenRouter, NVIDIA, Groq, Cloudflare, Cerebras, Cohere,
   Tavily, Exa, Brave, or any other), no OAuth secret, no Colab/Kaggle
   credential, no GitHub token is ever typed into, sent to, stored by, or
   logged by the website/backend. Keys are entered only in the CLI / Teacher
   Connector popup on the user's PC and stay there. The website must not even
   have a form field that could accept one.
4. **No weak fallback.** If no strong teacher is available, or quota ends,
   work **pauses** and the user is asked to add another teacher in the CLI.
   The website shows that paused state honestly; it never silently switches
   to a weaker model/teacher and never shows fake progress.
5. **No fake success.** A status is shown only if the CLI actually reported
   it. "Fine-tuned" means the adapter returned, merged on the PC, and the
   local model answered. Counts, loss, or a finished cloud email alone are
   not proof and must not be presented as proof.
6. **Privacy by default.** No training data, notes, PDFs, chats, scraped
   content, or student work is uploaded by default. The server stores only
   the small metadata listed in §10. Anything more is explicit opt-in,
   per-item, revocable, and explained in plain words before it happens.
7. **Proprietary licence.** Odin is proprietary (see repo `LICENSE` /
   `NOTICE`). The website must show the licence/copyright notice, must not
   describe Odin as open source/MIT, and must not publish Odin source,
   prompts, schemas, or training internals beyond what Srijeet approves.
8. **Simple for unknown users.** A first-time visitor who has never seen a
   terminal should understand, in under a minute: what Odin is, that it runs
   on their PC, what to install, and what the dashboard is showing. Plain
   words first; technical detail behind an explicit "Details" toggle.
9. **The website commands nothing dangerous.** The web can only *request*
   allow-listed jobs (§8). It can never send arbitrary shell commands, file
   paths, code, or URLs for the CLI to execute blindly. The CLI validates
   every job locally and may refuse it.

---

## 2. Who it is for

- **Unknown / first-time users** (hackathon judges, students, teachers,
  non-technical users): landing page, install steps, sign-in, simple
  dashboard.
- **Existing CLI users**: see AIs, training status, and usage from phone or
  another PC; queue "make/train" requests that their CLI picks up.
- **Not for**: running models in the browser, chatting with a cloud copy of
  the user's AI, storing keys, or replacing the CLI menu.

---

## 3. Pages / routes

Keep the route set small. Suggested paths (framework-neutral):

| Route | Page | Who | Purpose |
|---|---|---|---|
| `/` | Landing | Public | What Odin is, how it works (topic → your own local AI + tools), install command, screenshots/video if Srijeet approves, licence footer. No exaggerated claims. |
| `/install` | Install guide | Public | Step-by-step install for Windows first (then macOS/Linux), first-run steps, "open terminal, type `odin`", troubleshooting (PATH, old cached version). Copy-paste commands with copy buttons. |
| `/login` | Sign in | Public | **Continue with Google** only (MVP). One short line on what is/isn't stored. No password form. |
| `/dashboard` | Dashboard | Signed in | Small dashboard (§5): AIs count, training now, usage summary, device online/offline, next action. |
| `/ais` | My AIs | Signed in | List of the user's AIs (§6). |
| `/ais/:aiId` | AI detail | Signed in | One AI: status, capabilities/tools, last training, actions (request train, request tool). |
| `/ais/new` | Make an AI (request) | Signed in | Simple form: name, topic, purpose. Creates a job for the CLI (§8). Clearly says: "This runs on your PC in Odin CLI." |
| `/training` | Live training | Signed in | Live, simplified training view for all running/paused jobs (§7). |
| `/training/:jobId` | Job detail | Signed in | One job's plain-word stages, ETA if CLI provides one, pause reason if any. |
| `/usage` | Usage | Signed in | Usage metrics (§5.2) with date range. Metadata only. |
| `/devices` | My PCs (devices) | Signed in | Paired CLIs, pairing code entry/help, revoke device (§7.1). |
| `/settings` | Settings / privacy | Signed in | Profile, opt-ins, data export, delete account/data, sign out. |
| `/privacy`, `/terms`, `/licence` | Legal | Public | Privacy policy, terms, proprietary licence notice. |
| `/help` | Help / manual | Public | Plain-word help, link to CLI manual (menu `0`), FAQ, support contact Srijeet chooses. |

Rules:

- Every signed-in page handles three states explicitly: **loading**,
  **empty** (e.g. no AIs yet → "Make your first AI" + install/pair steps),
  and **CLI offline** (show last-known data with "last seen …", never pretend
  it is live).
- No page asks for a teacher key, ever. Where a teacher is needed, the copy
  is: "Open Odin on your PC → 13. Teacher Connector → add a teacher there.
  Keys never come to this website."
- Mobile-first responsive: dashboard and live training must be readable on a
  phone (that is a main reason the website exists).

---

## 4. Google Sign-In flow

1. User clicks **Continue with Google** on `/login` (or landing CTA).
2. Standard OAuth 2.0 / OpenID Connect authorization-code flow with PKCE
   (or the framework's well-maintained Google provider). Request only
   `openid email profile` scopes. **Never** request Drive, Gmail, or other
   Google scopes for website sign-in.
3. Backend verifies the ID token (issuer, audience, expiry, signature),
   then creates or loads the user by Google subject ID (`sub`), storing only:
   `sub`, email, display name, avatar URL, created/last-login timestamps.
4. Backend issues its own session: secure, `HttpOnly`, `SameSite=Lax` (or
   stricter where compatible) cookie; short-lived access + rotating refresh,
   or an equivalent framework session. CSRF protection on all mutating
   requests. Logout revokes the session server-side.
5. First sign-in lands on an onboarding checklist, not a blank dashboard:
   ① Install Odin CLI → ② Run `odin` → ③ Pair this PC (§7.1) →
   ④ Make your first AI. Each step checks itself off when the backend sees
   evidence (device paired, first AI reported).
6. Account deletion in `/settings` deletes the user row, devices, jobs,
   usage, and AI metadata, and revokes all device tokens. It must **not**
   claim to delete anything on the user's PC (it cannot) — say so plainly.

Security notes: no passwords to store; never log tokens; rate-limit auth
endpoints; generic error messages (don't reveal whether an email exists);
redirect URIs allow-listed exactly.

---

## 5. Dashboard

### 5.1 Widgets (small dashboard — resist adding more)

| Widget | Shows | Source |
|---|---|---|
| My AIs | Total count; how many fine-tuned (CLI-confirmed only) | CLI-reported AI metadata |
| Training now | Running/paused jobs with plain-word stage + progress bar; or "Nothing training right now" | Live job status (§7) |
| My PC | Paired device name, online/offline, last seen, Odin version | Device heartbeat |
| Usage (this month) | Jobs run, trainings completed, active days (§5.2) | Usage events |
| Next step | One clear action: pair PC / add teacher in CLI / make an AI / check a paused job | Derived state |
| Recent activity | Last ~5 events in plain words ("Tutor AI finished training", "Job paused: teacher quota ended — add a teacher in the CLI") | Job/usage events |

Design: clean, professional, not AI-looking; no emoji-as-icons; readable
type; one primary action per screen. (Match Odin's identity as Srijeet
directs; do not invent a new brand without him.)

### 5.2 Usage metrics

Metadata counters only — never content. Per user, per AI, per day/month:

- AIs created; AIs fine-tuned (CLI-confirmed); trainings started /
  completed / paused / failed.
- Jobs by type (§8.2) and outcome; total training wall-time as reported by
  the CLI; capability/tool runs by tool type (count only, e.g.
  "script-check × 12" — never the scripts).
- Active days; devices paired; last activity.
- Explicitly **not** collected: prompts, answers, training rows, notes,
  PDFs, scraped pages, student names/work, teacher keys, file contents,
  precise location. If a metric would need content, it does not ship.

Usage page: summary cards + a simple bar/line chart by day + per-AI table.
State the retention period (suggest 12 months for usage, then aggregate or
delete) in the privacy page.

---

## 6. AIs list & detail; capability system

### 6.1 My AIs list

One card/row per AI, from CLI-reported metadata: name, topic (short),
model size/name as reported (e.g. "Qwen3 4B" — exactly as the CLI reports,
never upgraded in copy), status chip (**Ready / Training / Paused — needs
teacher / Needs setup / Offline — last seen …**), fine-tuned badge only when
CLI-confirmed, last trained date, capability chips (§6.3). Search/filter by
name/status. Empty state teaches the next step.

### 6.2 AI detail

- Header: name, topic, purpose, status, model, created/last-trained.
- **Capabilities / tools** (§6.3): what this AI can do beyond chat, each with
  status (ready / building / needs teacher / not set up) and, where the CLI
  supports it, a "Request" action that queues a job (§8).
- Training history: past jobs with outcome and plain-word summary.
- Actions: **Train more** (auto-train request), **Add a tool** (capability
  request), rename (metadata only; CLI confirms), archive (hides from list;
  does not delete local files — say so).
- Honesty box when relevant: e.g. "Answers run on your PC. This website
  only shows status." / "Paused: teacher quota ended. Add a teacher in the
  CLI (menu 13), then it resumes. Odin does not switch to a weaker teacher."

### 6.3 AI capability system (topic → tools, not just a chatbot)

Core idea: from the **topic/purpose**, Odin (in the CLI) proposes and builds
**automated tools** for that AI, shown in the CLI as an **AI tools menu** and
mirrored read-only (plus request actions) on the website. The website never
builds or runs the tool itself.

Example — topic "tutor / tuition teacher":

| Tool | What it does (runs locally in CLI) |
|---|---|
| Answer key maker | Question paper → answer key with marking points |
| Script checker | Student answer script (photo/PDF via OCR) → marks + mistakes + feedback, against the answer key |
| OCR intake | Photo/scan → clean text the other tools can use; low-confidence text flagged for the teacher, never silently guessed |
| Doubt queue | Student doubts collected → grouped by topic → draft answers for teacher approval |
| Report maker | Per-student / per-batch progress report from checked scripts and doubts |
| Practice / PYQ-style set | Fresh practice questions in the pattern of past papers (never copied questions) |

Other topics get their own tool sets (examples, to be confirmed by Srijeet):
shop/business (bill/invoice helper, stock Q&A, customer reply drafts),
coding helper (explain error, generate tests, review checklist), study AI
(flashcards, mock test, revision plan). The pattern is fixed:

1. **Propose**: CLI suggests tools from topic; user picks in CLI (website may
   show the same list and let the user *request* one).
2. **Build**: CLI builds it locally (teacher used only for training/
   evaluation as per Odin rules; no weak fallback).
3. **Use**: tool runs locally; inputs/outputs (scripts, reports, student
   data) stay on the PC. Website sees only counts/status if the user keeps
   sync on.
4. **Status**: website shows tool name + status + last run count. No student
   data, no script images, no report contents on the server by default.

Capability data the server may store: `tool_type`, display name, status,
created/last-run timestamps, run count. Nothing else.

---

## 7. Live training status design

Goal: a simplified live view a non-technical user understands, fed by the
CLI. The CLI is the source of truth; the website only displays.

### 7.1 Device pairing (CLI ↔ account)

1. Signed-in user opens `/devices` → **Pair a PC** → backend creates a
   short pairing code (e.g. 8 characters, grouped `XXXX-XXXX`), valid
   ~10 minutes, single-use, rate-limited, bound to the user.
2. In the CLI (new pairing command/menu entry, to be built CLI-side
   separately — not in this spec's code scope), user enters the code.
3. CLI exchanges the code over HTTPS for a **device token**: long random
   secret, shown to the CLI once, stored by the CLI in its local secure
   storage, stored by the server **only as a hash**. Token is scoped to:
   heartbeat, status push, job poll/claim, job result — nothing else. It is
   **not** a user session and cannot read other users' data.
4. Website shows the device (name the user/CLI provides, OS, Odin version,
   last seen). User can **revoke** any device instantly; revoked tokens fail
   immediately. Re-pairing issues a fresh token.
5. Pairing never involves teacher keys and never grants the server access to
   the PC's files. Copy on `/devices` says exactly that.

### 7.2 Heartbeat & status push

- CLI sends a heartbeat every ~30–60s while Odin/auto-run is active:
  device id, Odin version, online state, running job ids + stage + percent
  (if known), paused reason code if any. Small JSON, HTTPS, device-token
  auth. No content, no keys, no file paths beyond an AI's display name/id.
- On stage change / job end, CLI pushes an immediate status event (don't
  wait for the next heartbeat).
- Server marks a device **offline** after ~2 missed heartbeats and the UI
  switches to "Offline — last seen HH:MM". Stale "live" is a bug.
- All status payloads are schema-validated server-side with strict field
  allow-lists; unknown/oversized fields are rejected, not stored.

### 7.3 Live transport to the browser

- Preferred: **Server-Sent Events (SSE)** for dashboard/training pages
  (one-way status is all we need; simpler and robust), with automatic
  reconnect and a polling fallback (e.g. every 15s) if SSE fails.
  WebSocket is acceptable if the chosen stack prefers it, but do not build
  chat-like two-way features on it.
- Events: `job.updated`, `job.paused`, `job.completed`, `job.failed`,
  `device.online`, `device.offline`, `ai.updated`. Each carries only the
  metadata in §10. The browser renders; it never invents progress between
  events (a progress bar may animate to the last reported percent, not past
  it).

### 7.4 Simplified progress stages (plain words)

Map CLI internal stages to one short list. Example mapping (final wording
with Srijeet; keep ≤7 stages):

| # | Website stage (plain words) | Means (CLI side) |
|---|---|---|
| 1 | Getting ready | Checking PC, model, teacher |
| 2 | Learning the topic | Research / syllabus / sources |
| 3 | Making study material | Teacher writes training examples |
| 4 | Checking quality | Exam/evaluation, weak examples removed |
| 5 | Training your AI | Fine-tune running (cloud GPU or local) |
| 6 | Bringing it home | Adapter download + merge on the PC |
| 7 | Testing & ready | Local model answers test questions; done only if it passes |

Plus terminal/paused states, always in plain words with the next step:
**Paused — teacher quota ended** ("Add a teacher in Odin CLI, menu 13. It
will resume. Odin won't use a weaker teacher."), **Paused — waiting for your
PC** (CLI offline), **Needs your action in the CLI** (exact menu named),
**Failed** (short reason + "open Odin CLI, menu 6 Ongoing jobs").
ETA is shown only if the CLI provides one, labelled "about … left".
Percent is shown only if the CLI reports a real percent.

---

## 8. Auto-make / auto-train from the web → CLI executes

### 8.1 Flow

1. User submits **Make an AI** (`/ais/new`: name, topic, purpose, optional
   capability picks) or **Train more / Add a tool** on an AI page.
2. Backend validates input (lengths, plain text, no keys/secrets — reject
   anything that looks like an API key with a helpful error), creates a
   **job** in state `queued`, and shows: "Queued. This will run in Odin on
   your PC. Keep Odin/auto-run on." If no device is paired/online, say so
   before queueing and still allow queueing (it runs when the PC returns),
   with that clearly stated.
3. CLI polls for jobs (or long-polls) with its device token, **claims** one
   job (server marks it `claimed` with device + timestamp; claim expires if
   the CLI disappears, returning the job to `queued` — no double-run).
4. CLI **validates locally**: job type allow-listed, parameters sane, user
   confirmation if Odin's local settings require it (default: first web job
   asks once in the CLI; user can allow future web jobs). CLI may refuse
   with a reason code; website shows it plainly.
5. CLI executes locally exactly as if started from the menu — same teacher
   rules, same no-weak-fallback pause, same quality checks. Teacher keys
   are read from local storage only; they are never in the job payload.
6. CLI pushes stage/status events (§7.2); website shows the simplified live
   view (§7.4). On finish, CLI pushes the result summary (AI id/name, model,
   fine-tuned true/false as locally verified, tool statuses, counts) and
   the job becomes `completed` / `paused` / `failed` accordingly.
7. User can **cancel a queued** job from the web. Cancelling a *running*
   job sends a cancel request the CLI honours at a safe point; the website
   shows "Cancelling…" until the CLI confirms — never instant fake cancel.

### 8.2 Job types (allow-list — nothing else)

| Job type | Parameters (metadata only) | CLI does |
|---|---|---|
| `make_ai` | name, topic, purpose, optional tool picks | Menu-1 equivalent build |
| `train_ai` | aiId, optional focus note (short plain text) | Auto-train / fine-tune cycle |
| `add_capability` | aiId, tool_type | Build one AI tool (§6.3) |
| `self_learn` | aiId | One self-learning cycle (if enabled in CLI) |
| `sync_status` | — | CLI re-reports AIs/tools/usage counters |

Explicitly forbidden job content: shell commands, code, file paths, URLs to
fetch, teacher keys, training data, student data. Scrape/power-tool work is
**not** web-queueable in MVP (CLI-only, §9).

### 8.3 Job states

`queued → claimed → running ⇄ paused → completed | failed | cancelled`,
plus `refused` (CLI validation) and `expired` (queued too long, e.g. 7 days,
with a plain-word notice). Every transition is timestamped and shown in job
detail history.

---

## 9. What stays CLI-only

The website must not duplicate or weaken these. It may *explain* them and
point to the exact menu:

- Teacher Connector (menu 13) and all key entry/storage; Account key
  management (menu 5).
- Chat / voice chat / automated test with the AI (menu 3); share try-link,
  API/library/MCP/database/deploy setup (menu 2).
- Power tools (menu 11): parallel scrape, data checks, Blood, agent guide.
- Self-learning and auto-run switches (menus 9–10) — website shows status
  only; turning them on/off happens in the CLI (MVP).
- Manual PDF generation (menu 0), How your AI is made (7), Detailed
  overview (8) — website help may summarise, CLI remains authoritative.
- Anything touching local files: notes/PDF intake, OCR of scripts, reports,
  exports, merges, model downloads.

Rule of thumb for Claude building this: **if it needs a key, a file, the
model, or the student's data, it is CLI-only. The website shows status and
queues requests.**

---

## 10. Backend API endpoints

REST + SSE, JSON, HTTPS only. Two auth kinds: **user session** (browser)
and **device token** (CLI). Never mix them. All list endpoints paginate;
all inputs schema-validated; rate limits on auth, pairing, job creation.

### Browser (user session)

| Method & path | Purpose |
|---|---|
| `GET /api/me` | Current user + onboarding state |
| `DELETE /api/me` | Delete account & server data (§4.6) |
| `GET /api/dashboard` | Widget data (§5.1) in one call |
| `GET /api/ais` · `GET /api/ais/:id` | AI list / detail incl. capabilities |
| `PATCH /api/ais/:id` | Rename/archive (metadata; CLI confirms rename) |
| `GET /api/jobs` · `GET /api/jobs/:id` | Job list / detail + history |
| `POST /api/jobs` | Queue `make_ai` / `train_ai` / `add_capability` / `self_learn` |
| `POST /api/jobs/:id/cancel` | Cancel queued / request cancel running |
| `GET /api/usage?from=&to=` | Usage aggregates (§5.2) |
| `GET /api/devices` | Paired devices + online/last-seen |
| `POST /api/devices/pairing-code` | Create short-lived pairing code |
| `DELETE /api/devices/:id` | Revoke device token |
| `GET /api/events` | SSE stream (§7.3) |
| `GET/PATCH /api/settings` | Opt-ins (sync on/off, activity emails), profile |

### CLI (device token)

| Method & path | Purpose |
|---|---|
| `POST /api/device/pair` | Exchange pairing code → device token (once) |
| `POST /api/device/heartbeat` | Online state + running job stages (§7.2) |
| `POST /api/device/status` | Immediate job/AI/tool status events |
| `GET /api/device/jobs/next` | Poll/claim next queued job (or long-poll) |
| `POST /api/device/jobs/:id/result` | Final result summary / refusal / pause |
| `POST /api/device/sync` | Full metadata sync: AIs, tools, counters (`sync_status`) |

Errors: consistent shape `{ error: { code, message } }` with plain-word
messages safe to show users; no stack traces, no internal ids of other
users, `404` (not `403`) for other users' resources.

---

## 11. Data model (server-side, metadata only)

| Table | Key fields |
|---|---|
| `users` | id, google_sub (unique), email, display_name, avatar_url, created_at, last_login_at |
| `sessions` | id, user_id, token_hash, expires_at, created_at, revoked_at |
| `devices` | id, user_id, name, os, odin_version, token_hash, paired_at, last_seen_at, revoked_at |
| `pairing_codes` | id, user_id, code_hash, expires_at, used_at |
| `ais` | id, user_id, device_id (origin), cli_ai_ref (CLI's id), name, topic, purpose, model_name, status, fine_tuned (bool, CLI-confirmed), created_at, last_trained_at, archived_at |
| `capabilities` | id, ai_id, tool_type, display_name, status, run_count, last_run_at, created_at |
| `jobs` | id, user_id, ai_id (nullable), device_id (nullable), type, params_json (allow-listed fields only), state, stage, percent, eta_seconds, pause_reason_code, result_summary_json, created_at, claimed_at, started_at, finished_at |
| `job_events` | id, job_id, state/stage, message_code, created_at (plain-word rendering client-side from codes) |
| `usage_daily` | user_id, ai_id (nullable), date, jobs_started, jobs_completed, trainings_completed, tool_runs, active (bool) |
| `settings` | user_id, sync_enabled, email_notifications, opt_ins_json |

Notes: store hashes, never raw tokens/codes. `params_json` /
`result_summary_json` must be validated against per-type schemas — they are
not a dumping ground for content. No table has a column for keys, prompts,
training data, or student data; adding one requires Srijeet's explicit
approval and a privacy-page update.

---

## 12. Security & privacy

- **Keys/secrets**: never accepted, stored, logged, or transmitted by the
  website/backend (§1.3). Add a server-side guard: reject job/settings
  payloads matching common API-key patterns, with copy telling the user to
  use the CLI Teacher Connector instead. Scrub logs of tokens/codes.
- **Transport/auth**: HTTPS everywhere (HSTS), secure cookies, CSRF tokens,
  OAuth state + PKCE, device tokens hashed + scoped + revocable, pairing
  codes short-lived/single-use/rate-limited, brute-force limits on pairing
  and auth.
- **Authorisation**: every query scoped by `user_id` (browser) or device's
  user (CLI). A device token can only touch its own user's jobs/AIs.
- **Job safety**: allow-listed types/params only (§8.2); CLI re-validates
  and can refuse; no arbitrary command/code/URL execution path exists.
- **Privacy defaults**: sync of AI/tool metadata can be turned off in the
  CLI and in `/settings` (website then shows "sync off — open Odin CLI");
  usage counters are counts only; no content upload by default; any future
  opt-in (e.g. sharing a report link) is per-item, explicit, revocable, and
  off by default.
- **Data rights**: export my server data (JSON) and delete account from
  `/settings`; state retention plainly on `/privacy`; backups encrypted;
  least-privilege DB access; dependency updates; audit log for auth,
  pairing, revocation, deletion (metadata only).
- **Honesty in copy**: never claim cloud training, cloud chat, or
  "fine-tuned" beyond CLI confirmation; name the model actually reported;
  licence footer (proprietary) on public pages.

---

## 13. Tech suggestions (neutral — Srijeet/Claude choose)

No stack is mandated. Any mainstream, well-maintained option that satisfies
§§4, 7, 10, 12 is fine. Examples of acceptable shapes:

- **Frontend**: React/Next.js, Vue/Nuxt, SvelteKit, or plain
  server-rendered pages — must be fast on low-end phones, accessible
  (labels, focus states, contrast), and work with JS-light fallbacks for
  status pages where practical.
- **Backend**: Node (Fastify/Express/Nest), Python (FastAPI/Django), or the
  frontend framework's API routes — with a real database (Postgres
  preferred; SQLite acceptable for MVP if backups are handled).
- **Auth**: framework Google provider / Auth.js / equivalent OIDC library —
  do not hand-roll OAuth.
- **Live updates**: SSE first (§7.3); WebSocket only if the stack makes it
  simpler, without adding two-way features.
- **Hosting**: any reputable host with HTTPS, env-var secrets, and backups.
  Secrets live in host env vars / secret manager, never in the repo.
- **Repo**: new separate GitHub repo (Srijeet sends it). `.env.example`
  with names only, no values. README with local setup, env list, deploy
  steps, and the §1 rules copied at the top.

Avoid: storing anything in browser localStorage that is a token; analytics
trackers that collect content; third-party scripts on signed-in pages
without Srijeet's approval.

---

## 14. MVP vs later

### MVP (build this first, in this order)

1. Landing + install + help/privacy/licence pages.
2. Google Sign-In + onboarding checklist (§4).
3. Device pairing + heartbeat + devices page (§7.1–7.2).
4. Dashboard widgets + My AIs list/detail (read-only status) (§§5–6).
5. Live training view with plain-word stages via SSE + polling fallback (§7).
6. Queue `make_ai` and `train_ai` jobs; CLI claim/execute/result (§8).
7. Usage page (counters) + settings (sync opt-out, export, delete).

### Later (only after MVP is proven with real CLI)

- `add_capability` / `self_learn` web requests; capability catalogue pages.
- Email notifications (job done/paused) — opt-in only.
- Shareable public AI page (metadata only, opt-in, revocable).
- Team/class views for teachers (still no student data on server by
  default — needs its own privacy design and Srijeet's approval).
- Billing/plans, if Srijeet decides — never gate the local CLI's core use
  behind the website without his explicit decision.

Explicitly **not** planned: browser chat with the user's AI, cloud model
hosting, key storage, training-data upload, arbitrary remote control of the
PC.

---

## 15. Acceptance checklist (for Claude building the website)

Claude: do not call it done until every box is checked with evidence
(screenshot / exact screen text / test output), not just code written.

**Rules**
- [ ] No field, endpoint, log, or table accepts/stores a teacher key or any
      secret; key-shaped input is rejected with CLI guidance.
- [ ] No weak fallback anywhere; paused-for-teacher state shown honestly.
- [ ] "Fine-tuned"/model name shown only exactly as CLI reported.
- [ ] Proprietary licence shown; Odin never described as open source.
- [ ] No training data/chats/student data uploaded or stored by default.

**Auth & account**
- [ ] Google Sign-In works end-to-end (new user + returning user); only
      `openid email profile` scopes; logout revokes session.
- [ ] Onboarding checklist advances on real evidence (pairing, first AI).
- [ ] Export + delete account work and remove server data + device tokens.

**Pairing & live status**
- [ ] Pairing code expires, is single-use, rate-limited; device token
      hashed server-side, scoped, revocable with immediate effect.
- [ ] Heartbeat drives online/offline truthfully (kill CLI → offline within
      ~2 beats; UI says "last seen", not "live").
- [ ] SSE live updates work; polling fallback works with SSE blocked.
- [ ] Stages are the plain-word list (§7.4); percent/ETA only from CLI.

**Jobs**
- [ ] `make_ai` and `train_ai` queued from web are claimed once, executed
      by the real CLI, and reported back; double-claim impossible.
- [ ] CLI refusal, pause (quota/no teacher), failure, cancel-queued, and
      cancel-running all show correct plain-word states.
- [ ] Job payloads reject commands/code/URLs/keys/file paths.
- [ ] Queued-while-offline runs when the PC returns; expiry works.

**Pages & simplicity**
- [ ] All routes in §3 exist with loading/empty/offline states; dashboard
      readable on a phone; one primary action per screen.
- [ ] Unknown-user test: a person who has never seen Odin can explain what
      it is, install it, sign in, pair, and queue an AI without help —
      record where they got stuck and fix the copy.
- [ ] No confusing jargon on user-facing screens (see test workflow doc's
      word list); technical detail only behind "Details".

**Security/privacy**
- [ ] User A cannot see/modify user B's AIs/jobs/devices (tested).
- [ ] Device token cannot act as a browser session or touch other users.
- [ ] CSRF, rate limits, secure cookies, HSTS verified; logs contain no
      tokens/codes/keys.
- [ ] Privacy page matches actual stored data (§11) exactly.

**Handover**
- [ ] README: setup, env names, deploy, §1 rules; `.env.example` has no
      real values; no secrets committed (history checked).
- [ ] Report to Srijeet: what was built, exact URLs, test evidence,
      known gaps — no fake "all done".
