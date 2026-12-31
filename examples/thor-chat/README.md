# THOR Chat for Vercel

A ChatGPT-style web interface for **THOR**, the Offline Exam Doubt Solver AI made with Odin.

It includes:

- A clean dark chat UI with sidebar, saved local chats, suggestions, copy and regenerate.
- ChatGPT-style visible process: **Thinking**, live searching/reading steps, elapsed time, then **Thought for Xs** with collapsible steps.
- Streaming status events from Odin over Server-Sent Events (SSE).
- Conversation history sent with every question, so short follow-ups keep context.
- Markdown answers with headings, lists, tables, links and code blocks.
- A Vercel serverless proxy (`api/chat.js`) so the Odin API key stays on the server and never appears in browser code.
- No frontend framework, fonts or CDN assets: one HTML file, so the page itself loads fast.

## Important: what Vercel hosts

Vercel hosts this **frontend and proxy only**. It does not run THOR's 4B local model.

THOR must be running somewhere reachable over HTTPS:

1. **Fastest demo:** your Windows PC running Odin, exposed with a Cloudflare Tunnel.
2. **Always online:** an Odin Docker/server deployment on a VPS, Render, Railway, Fly.io, or another host with enough RAM.

If that backend or tunnel is off, the Vercel page opens but shows **Backend offline**.

---

## Step 1 - Start THOR on your PC

Update Odin, then create a web API key once:

```powershell
py -m pip install --upgrade --force-reinstall git+https://github.com/srijeetcoder/odin.build.git
odin api-key create thor-web
```

Copy the printed `odin_sk_...` key somewhere safe. Odin shows it only once.

Start THOR's API:

```powershell
odin serve --topic offline-exam-doubt-solver --require-key
```

Leave this PowerShell window open. The API listens on:

```text
http://127.0.0.1:8765
```

## Step 2 - Give the PC a public HTTPS URL

Install Cloudflare Tunnel once if needed:

```powershell
winget install --id Cloudflare.cloudflared
```

Open a **second** PowerShell window and run:

```powershell
cloudflared tunnel --url http://127.0.0.1:8765
```

Copy the printed HTTPS URL, for example:

```text
https://example-words.trycloudflare.com
```

Keep both windows open while people use THOR. A free quick-tunnel URL changes when the tunnel restarts; update Vercel's `ODIN_API_URL` when it changes. For a permanent URL, use a named Cloudflare Tunnel with your own domain, or deploy Odin on a server.

Quick check in a browser:

```text
https://example-words.trycloudflare.com/health
```

It should return JSON with `"ok": true`.

## Step 3 - Deploy this folder on Vercel

### Option A: Vercel dashboard (easiest)

1. Push this repository to GitHub.
2. Open [vercel.com/new](https://vercel.com/new) and import `srijeetcoder/odin.build`.
3. Set **Root Directory** to:

   ```text
   examples/thor-chat
   ```

4. Framework Preset: **Other**. Leave Build Command and Output Directory empty.
5. Add these Environment Variables before deploying:

   | Name | Value |
   | --- | --- |
   | `ODIN_API_URL` | Your public Odin HTTPS URL, e.g. `https://example-words.trycloudflare.com` |
   | `ODIN_API_KEY` | The `odin_sk_...` key from Step 1 |

6. Click **Deploy**.
7. Open the Vercel URL. The sidebar should say **THOR backend online**.
8. Ask: `What is the conductance of NaCl?` and then the follow-up `Explain it with an example`.

If you change an environment variable later, redeploy from **Deployments > ... > Redeploy** so the function picks it up.

### Option B: Vercel CLI

From this folder:

```powershell
npm install -g vercel
vercel
vercel env add ODIN_API_URL production
vercel env add ODIN_API_KEY production
vercel --prod
```

Paste the tunnel URL and Odin key only into Vercel's prompts. Never commit them.

### Option C: Upload only this folder

Copy `examples/thor-chat` into its own GitHub repository and import that repository into Vercel with the root directory left as `.`. Add the same two environment variables.

## Local test without Vercel

Direct mode is only for your own testing. Start THOR as above, expose it with the tunnel, then open `index.html` and use **Backend settings** to paste the tunnel URL and API key. The key is stored in that browser's local storage, so do not use direct mode for a public site.

For a closer Vercel test:

```powershell
cd examples\thor-chat
copy .env.example .env.local
# Edit .env.local with your tunnel URL and key, then:
npx vercel dev
```

## How the request flows

```text
Browser on Vercel
  -> POST /api/chat                 (same domain, no key in browser)
  -> Vercel Edge function api/chat.js
  -> POST https://your-backend/ask  (Authorization: Bearer <ODIN_API_KEY>)
  -> Odin THOR on PC/server
  <- SSE status events: Thinking / Searching / Reading / Writing
  <- final answer event
```

The browser sends the last conversation pairs as `history`, the chat ID as `session`, and `stream: true`. Odin returns live process events first and the final answer last.

## Lower latency checklist

- Keep `odin serve` already running; the first question after a cold start loads the model.
- Qwen3 4B gives stronger answers but is slower on CPU. Qwen3 1.7B is the faster weak-laptop option.
- Keep the PC plugged in, awake, and on a stable network. A tunnel adds network delay on top of model time.
- Do not put another buffering proxy in front of `/api/chat`; the included proxy disables buffering for SSE.
- The page has no framework or external assets, sends history only (last 8 pairs), and renders status immediately.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| Sidebar says **Backend offline** | Check `odin serve` is running, the tunnel window is open, and `ODIN_API_URL` in Vercel matches the current tunnel URL. Redeploy after changing it. |
| `ODIN_API_URL is not set` | Add both environment variables in Vercel, then redeploy. |
| `Missing or wrong Odin API key` | `ODIN_API_KEY` in Vercel does not match a live Odin key. Create a new one with `odin api-key create thor-web`, update Vercel, redeploy. |
| Page works locally but not on Vercel | The backend URL must be public HTTPS. `127.0.0.1` in Vercel points to Vercel's machine, not your PC. |
| Thinking steps appear but answer is slow | That is model generation time on the backend PC/server. Use a smaller model or stronger hardware for lower latency. |
| Tunnel URL changed | Quick tunnels get a new URL on restart. Update `ODIN_API_URL` and redeploy, or use a named tunnel/domain. |

## Files

```text
index.html       Complete chat UI (HTML + CSS + JavaScript, no build step)
api/chat.js      Vercel Edge proxy; streams Odin SSE and hides the API key
vercel.json      Vercel headers / no-buffer streaming settings
.env.example     Environment variable names with placeholder values only
package.json     Optional Vercel CLI scripts
README.md        This deployment guide
```
