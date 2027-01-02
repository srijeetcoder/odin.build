<p align="center"><img src="docs/logo.svg" width="180" alt="Odin logo"></p>

<h1 align="center">ODIN</h1>
<p align="center"><b>make your own AI</b></p>
<p align="center">Build your own local AI from the terminal. Offline. No GPU. Works on a weak laptop: 4 GB RAM, i3, no GPU.</p>



## Install

```powershell
# Windows PowerShell, one line:
irm https://raw.githubusercontent.com/srijeetcoder/odin.build/main/install.ps1 | iex
```

```bash
# Mac/Linux:
curl -s https://raw.githubusercontent.com/srijeetcoder/odin.build/main/install.sh | sh

# npm (Node 18+; uses the Python 3.9+ already on your PC):
npm install -g odin-build
odin
# ...or try it once without installing:
npx odin-build

# pip (Python 3.9+):
pip install odin-build
odin
# optional extras: pip install "odin-build[pdf,voice]"

# Or install the same packages straight from GitHub:
python -m pip install git+https://github.com/srijeetcoder/odin.build.git
npm install -g github:srijeetcoder/odin.build
```

Odin is one codebase shipped as two packages, both named `odin-build` (npm + pip); the command is still `odin`.
JavaScript projects can also `const { OdinClient } = require("odin-build")`.
Package layout and release steps: [docs/PACKAGING.md](docs/PACKAGING.md).

More guides: [manual](docs/MANUAL.md) ·
[architecture](docs/ARCHITECTURE.md) ·
[troubleshooting](docs/TROUBLESHOOTING.md) ·
[integration](docs/INTEGRATION.md) ·
[examples](examples/README.md) · [changelog](CHANGELOG.md)

### Useful libraries install themselves

You never hunt for pip commands. The one-line installers automatically
install everything Odin's features need, and the first interactive run
offers the same setup once (download sizes shown first, nothing huge
without notice; failures fall back gracefully and can be retried):

- **llama.cpp runtime** (~40 MB) — runs your local model; winget/brew when
  available, otherwise the official portable release into `~/.odin/bin`,
  no admin rights needed (Windows / macOS / Linux).
- **PDF + Word documents** (~2 MB) — teach your AI from `.pdf` / `.docx`.
- **Web scraping helpers** (~1 MB) — cleaner page reading for web answers.
- **Public share tunnel** (~35 MB) — cloudflared for `odin share --public`.
- **Natural voices** (~5 MB) — human-like text-to-speech (edge-tts).
- **Live voice dictation** (~250 MB incl. speech model) — speak
  Hinglish/English and watch the words appear (faster-whisper, offline).
- **Kaggle CLI** (~10 MB, optional) — cloud GPU fine-tuning jobs.

```bash
odin setup --check      # which features are ready / missing
odin setup              # install the recommended set (asks first)
odin setup --essential  # only llama.cpp, documents, web, share tunnel
odin setup --all --yes  # everything incl. optional, no prompts
odin setup --dry-run    # show the plan, download nothing
```

Set `ODIN_NO_AUTO_SETUP=1` to skip the first-run offer. Individual
features also install on demand (for example, adding a PDF installs the
PDF reader automatically the first time).

## How it works

1. **Sign in with Google (recommended)** — your API keys are stored under your account.
2. **Make your own AI** — Odin detects your system, recommends a model that fits, shows an optional strength comparison, downloads the model, and uses a teacher AI (Gemini/Groq) to generate topic knowledge and training data automatically while it downloads.
3. **Connect to local frontend/backend** — start the local API for your app.
4. **Test your AI** — ask yourself, or run the automated test where Gemini asks random questions and evaluates the answers.
5. **My AIs** — every AI you built, with its name, model, topic and fine-tuned status. Name / rename any AI, and fine-tune any AI that is not fine-tuned, right from here. You also name your AI while making it (option 1).
6. **Account** — Google sign-in and API key management.
7. **Detailed overview** (menu option 8) — bullet-point technical info for each AI you built: base model, topic, RAG chunks, training examples, fine-tuning method and honest status, runtime, privacy, limits, plus ready answers to judge questions. Saved as `detailed-overview.md` in the AI's folder and included in `.odin` exports. Want to hear it? `odin overview --speak` (or say "detailed overview" inside voice chat) speaks it aloud section by section in your chosen voice — Ctrl+C stops. Menu option 8 also asks after showing it whether to speak it.

Type `exit` in any panel to return to the main menu.

## Commands

```bash
odin                    # main menu
odin --help             # all commands
odin --version          # show version
odin system             # system info + recommended model
odin ask "question"     # ask your local AI (web search + scraping built in)
odin web "latest news"  # search web + scrape pages, clean answer (--sources to cite)
odin scrape https://example.com  # scrape one public page safely
odin ask --no-web "q"   # offline only, never search the web
odin rag add notes.pdf  # add documents to your topic
odin rag search "query" --explain  # advanced RAG: methods + scores + citations
odin rag eval           # retrieval quality: Recall@k, MRR, nDCG, citations
odin fine-tune          # automatic Colab / Drive / Kaggle GPU fine-tuning
odin kaggle             # guided Kaggle sign-in, phone verification + API token
odin rename "My AI"     # name / rename your AI
odin force --auto       # self-debug and auto-fix
odin forget-keys        # forget all API keys for this account
odin overview [topic]   # detailed overview: bullet tech info + judge Q&A
odin overview --speak   # hear the detailed overview spoken aloud
odin voice --overview   # voice overview: every voice says "Hello, I am <name>", listen, then set one
odin export [topic]     # save your AI as one shareable .odin file (no API keys inside)
odin import file.odin   # load an exported AI on any PC
odin share              # try-link: friends chat on phone/PC browser, no install
odin share --public     # public link anywhere (tunnel auto-downloads once)
odin serve              # local API on http://127.0.0.1:8765
odin integrate          # library + API key + MCP + database + deploy guide
odin manual             # detailed manual: when to select which option, step by step (docs/MANUAL.md)
odin manual --pdf       # save Odin-Manual.pdf to Downloads and open it (menu 0. Manual - start here, recommended)
odin power              # optional Power tools: parallel scrape, data checks, agent guide, Blood status
odin power scrape THOR --teacher --count 1000 --train  # multi-source hunt (search+Wikipedia+sitemaps+crawl, hard domain cap), scrapes into RAG/train/schema
odin power scrape THOR https://example.com/page   # or paste your own public pages into RAG (+ --train)
odin sdk                # SDK snippets: JS/TS/Python/Rust/PHP/Go/Java/C#/Ruby/Swift/Kotlin/Blood/cURL
odin sdk all --write    # write every SDK snippet into ./odin-sdk/
odin api-key create     # make a key that protects your Odin API
odin serve --require-key # API only key holders can ask (OpenAI-style too)
odin mcp --config       # add Odin to Claude Desktop / Cursor (MCP)
odin db add app.db      # connect a database (read-only queries)
odin deploy online THOR # guided online deploy: Render/Railway/Fly/VPS, ready folder
odin voice              # voice chat: speak to your AI, it speaks back
odin voice --check      # check voice + microphone engines on this PC
odin voice --install-dictation  # live dictation: local whisper + mic (one time)
odin voice --test-mic   # mic test: device, noise, live transcript, confidence
odin voice --dictate    # dictate one sentence, words appear as you speak
odin voice --list-voices  # list natural human-like + offline voices
odin voice --overview   # hear every voice say "Hello, I am <name>", then set one
odin voice --choose-voice # pick Odin's voice from a list (natural options first)
odin voice --voice Neerja # speak as Neerja (or Aria, Guy, Sonia...)
odin voice --gender female  # prefer a female voice (or male)
odin say "hello"        # speak text aloud
```

## Share a try-link (phone, no install)

Friends can try your AI without installing anything: run `odin share`
(or menu **2. Connect / share your AI → 1. Share a try-link**, also in
**My AIs**). If you built more than one AI, Odin first asks **which
AI/model to share** — a numbered list shows each AI's name, base model
and fine-tuned status (Enter keeps the current AI); or name it directly,
e.g. `odin share pyq-gen-ai`. Odin then prints one private link and copies it to your
clipboard — send it on WhatsApp. It opens a black-and-gold chat page in
their phone or PC browser. Answers still run on **your** PC with your
local model, so keep the PC on and Odin open while they try it; type
`exit` to stop and the link dies. The normal link works on the same
Wi-Fi; `odin share --public` also makes a public link - Odin downloads the
free Cloudflare tunnel tool by itself the first time (saved in
`~/.odin/bin`, nothing to install manually), checks the public link
really opens before showing it, retries with a fresh link if the tunnel
dies, and remakes it if it drops while sharing. Anyone with the link can
ask your AI, so share it only with people you trust. The private key
travels in the link path (`/k/<key>`), not a query string, so tunnels
or browsers stripping `?k=` cannot break it; the page footer shows the
Odin version/build stamp and is served no-cache, so a stale tab is easy
to spot - always open the newest link after updating.

## Internet power: web search + scraping

Every Odin AI - terminal chat, share link, HTTP API, Python library,
MCP and voice - can search the web and scrape public pages. Ask for
recent/external facts ("latest news about...", "today's gold price",
"search the web for...") or paste a public URL, and Odin searches
(DuckDuckGo + Brave + Bing in parallel, plus Wikipedia, no API key),
scrapes the top public pages, and answers cleanly - purified by
default, with no Sources list or citation markers. Citations are kept
internal and shown only when toggled on (`--sources`,
`ODIN_SHOW_SOURCES=1`, `"show_sources": true`, or the page toggle). Questions are first rewritten to their core intent -
voice framing like "I am a college student, I don't know what are X,
explain X in brief" searches for X, not for the framing words - then
several query variants run, results are reranked by core-term coverage
(official/government/education sources boosted, video/social pages
demoted), pages are scraped in parallel, and every cited sentence must
actually cover the asked entity. Answer quality is model-first for open questions: the local model
(with RAG context) answers first, and deterministic built-in answers
lead only for exact/structured tasks (computation, conversion, code,
writing deliverables, plans/lists, identity from the AI's own manifest).
Every answer passes a general relevance + quality gate - it must cover
every named entity and every concept in a multi-concept question, give
the requested aspect (the actual equation, mechanism steps, comparison,
value with units), be substantive rather than a title fragment, and
never repeat the previous answer. A partial canned/RAG answer to a
complex question never overrides the model/web; it is only a fallback.
If the model answer fails the gate, Odin retries once with a corrective
prompt naming what was missed, then automatically searches the web,
scrapes public pages and answers cleanly before refusing (sources only
when toggled on). Sources that do not actually cover the question are
rejected, so unknown or fictional topics get an honest "I searched
and found no reliable source" instead of irrelevant cited text.
Creative and personal requests are never sent to a search engine. Safety: only public http/https pages - localhost, LAN/private IPs
and credentials-in-URL are refused (so a share-link visitor cannot make
your PC scrape your home network), page size/time/redirects are
capped, robots.txt disallow is respected, and results are cached.
Offline or blocked search falls back to the local answer. Force it
with `odin web "query"` / `odin ask --web "..."`, disable it with
`odin ask --no-web "..."`, `ODIN_WEB=0`, or `"web": false` in the API.
Note: when web search runs, the question text is sent to the search
engine - the model and your documents stay on this PC.

The process is visible while it happens, everywhere: terminal chat and
`odin ask` / `odin web` print each step (Thinking... Searching the web...
Reading relevant pages... Writing the answer... Answer ready),
the share-link chat shows the same steps live inside the answer bubble
with clickable sources, and the HTTP API streams them when you send
`"stream": true` (Server-Sent Events: `status` events, then the final
`answer` event, then `[DONE]`; OpenAI-style path included). Without
streaming, API and share responses carry the same steps as a `process`
list. In Python: `ai.ask(q, status=print)` receives each event dict.

## Voice chat

Talk to your AI hands-free: **Test your AI → 3. Voice chat**, or `odin voice`.
Say "exit" to stop, Ctrl+C stops Odin mid-sentence.

- **Natural human-like voices, multiple options** — like the voice
  modes in ChatGPT/Claude, Odin offers named personas: **Neerja** and
  **Prabhat** (Indian English, recommended), **Aria**, **Jenny**,
  **Emma**, **Guy** and **Christopher** (US), **Sonia** and **Ryan**
  (UK), **Natasha** and **William** (Australian), plus **Swara** and
  **Madhur** (Hindi). Pick one with `odin voice --choose-voice` (it
  previews the voice) or `odin voice --voice Aria`. Natural voices use
  Microsoft's neural speech service through the free `edge-tts` tool
  (one-time install: `odin voice --install-natural`), so they need
  internet for the speech only — Odin's brain and your data stay local,
  no API key. No internet? Odin automatically falls back to the
  offline voice for that answer.
- **Offline voices** — the voice already built into your OS (Windows
  System.Speech, macOS `say`, Linux `espeak-ng`) stays the default and
  needs no internet at all; nothing extra to install on Windows/Mac
  (`sudo apt install espeak-ng` on Linux).
- **Live dictation, like Google voice typing** — your words appear on
  screen *immediately as you speak* (a fresh partial every ~250 ms,
  starting after a fraction of a second of speech), in Hinglish, Hindi
  or English. Words that have settled are shown solid; the newest tail
  that may still change is shown dim, so you see exactly what Odin has
  heard so far. Odin streams
  the microphone through a voice-activity detector with a pre-roll
  buffer, so the start of a sentence is never cut, natural pauses do
  not end your turn early, and long sentences are accumulated segment
  by segment instead of being dropped. Room noise is measured and
  adapted to, quiet mics are normalised, and the last thing you said
  is kept on disk until it is transcribed (`odin voice --retry-last`),
  so speech is not lost. Engines, best first: **local faster-whisper**
  (offline, audio never leaves the PC), **Google speech recognition**
  (online — audio is sent to Google, only if you choose it), **Windows
  live dictation** (offline en-IN/hi-IN with live partials, alternates
  and confidence), then whisper/vosk CLI. One-time setup for the best
  hearing: `odin voice --install-dictation`. Test your mic with
  `odin voice --test-mic`, pick a device with `odin voice --mic`,
  choose the engine with `odin voice --dictation auto|local|google|windows`
  and language with `odin voice --lang auto|en|hi`. Just dictate one
  sentence: `odin voice --dictate`. No recogniser? Voice chat falls
  back to typing while Odin still speaks the answers.
- **Thinking is never spoken.** The dim Thinking block stays on screen;
  Odin speaks only the final answer, in short plain sentences made for
  listening (no markdown, bullets or code read aloud).
- **Voice overview:** `odin voice --overview` (or **Test your AI → 4**,
  or **Account**) plays every natural and offline voice one by one —
  each says *"Hello, I am &lt;name&gt;."* Listen to all of them, then
  enter the number of the voice you like and Odin sets it (press `r`
  to hear them again). Say "voice overview" inside voice chat too.
- **Choose the voice:** `odin voice --list-voices` shows the natural
  personas and every offline voice on your PC. Pick with
  `--choose-voice`, `--voice Neerja` or `--gender female|male` (with a
  natural voice on, this switches Neerja/Prabhat), set speed with
  `--rate slow|normal|fast` — or just say "change voice", "natural
  voice", "offline voice", "female voice", "speak slower", "short
  answers" or "repeat that" during voice chat. Your choice is saved
  on this PC.
- Power users can plug in any engine:
  `ODIN_TTS_CMD='my-tts {text}'` and `ODIN_STT_CMD='my-stt'` (prints
  the recognised text).

## Models

| Model | Size | RAM needed | Matching fine-tune base |
|---|---|---|---|
| Qwen3 0.6B | ~640 MB | 2 GB | Qwen/Qwen3-0.6B |
| Llama 3.2 1B Instruct | ~800 MB | 4 GB | meta-llama/Llama-3.2-1B-Instruct (gated) |
| Gemma 3 1B | ~800 MB | 4 GB | google/gemma-3-1b-it (gated) |
| Qwen3 1.7B | ~1.8 GB | 6 GB | Qwen/Qwen3-1.7B |
| Llama 3.2 3B Instruct | ~2 GB | 6 GB | meta-llama/Llama-3.2-3B-Instruct (gated) |
| Qwen3 4B | ~2.5 GB | 8 GB | Qwen/Qwen3-4B-Instruct-2507 |
| Phi-4 Mini 3.8B | ~2.5 GB | 8 GB | microsoft/Phi-4-mini-instruct |
| Qwen3 8B | ~5 GB | 16 GB | Qwen/Qwen3-8B |

**Trying a higher model?** Run `odin model-plan` first. It compares Qwen3
0.6B / 1.7B / 4B / 8B on your PC: download size, RAM fit, the exact
fine-tune base, QLoRA VRAM, a free-T4 time estimate for your example/epoch
count, your dataset readiness (unique train + held-out examples), and the
benchmark plan. 1.7B is the sweet spot for most laptops; 4B gives stronger
answers on 8 GB+ RAM but slower CPU replies; 8B needs 16 GB+ RAM and a
stronger GPU than a free T4 for comfortable QLoRA. Selection and fine-tune
screens show the same warnings before you commit. The LoRA adapter only
merges into its exact matching base - a 1.7B adapter cannot attach to a
0.6B or 4B GGUF - so Odin always trains on the base that matches the
model you selected.

## How every AI is trained (built into creation + fine-tuning)

The answer-quality rules are baked into the training process itself, not patched afterwards. When you make an AI (menu option 1) and again before fine-tuning, Odin runs one pipeline: it first researches the topic on the internet - articles, official/government websites, recent data, and syllabus/previous-year patterns where the topic is exam-related (any topic works, for example urban development gets ministry, scheme and latest-data sources, not just exam material), then a teacher API (Gemini/Groq) writes many **big** knowledge chunks in batches - about 60 chunks for a 0.6B model up to about 140 for an 8B model, so bigger models get deeper knowledge - plus at least 50 quality training examples, scaling with model size. Generation is quality-first and may take a few minutes (up to 15), with progress shown. Practice questions are always fresh PYQ-styled questions modelled on previous-year patterns, never copied PYQs. Then Odin adds a behaviour curriculum (identity/name, Hinglish, explain-simply, study routines and planning, follow-up context, general knowledge, honest unknowns), generates diverse teacher categories (concepts, examples, comparisons, common mistakes, exam/judge questions) with automatic retry, then cleans and dedupes everything through a quality gate - no meta-talk, no question echo, no refusal/stalling, Hinglish answered in Hinglish, no secret-looking values. Counts are unique examples only, never duplicated to inflate the number. A held-out `eval.jsonl` split is never trained on; Odin scores your AI on it after creation and before/after fine-tuning (`evaluation.md`), and `dataset-card.md` records categories, duplicates removed and garbage rejected.

**Specialization, honestly:** each AI is specialized only on its topic, not specialized on other topics. The teacher API generates chunks for that topic and the local model answers from them; bigger base models may answer broader, off-topic questions better. This note also appears in the Odin UI, the judge report, the detailed overview and the share page.

## Automatic fine-tuning

`odin fine-tune` runs QLoRA training on a free cloud GPU. Pick **Google Colab (automatic)** and Odin provisions a T4 GPU, trains, and downloads the adapter by itself; **Google Drive notebook** uploads the notebook + training data to your Drive and opens it in Colab for one Run All click; or **Kaggle GPU**, where Odin guides you step by step through Kaggle sign-in, phone verification (Kaggle requires it for GPU) and creating the API token (`kaggle.json`, saved only on your PC), then uploads your training data and starts the job automatically. Small / Medium / Large sizes are built in, with a time estimate for your selected model shown before you choose (bigger base = longer training). Menu option **6. Ongoing jobs** tracks the Colab/Drive/Kaggle job (Kaggle kernels are checked directly and the finished adapter is downloaded for you), and and Odin fetches the finished adapter by itself — on every launch and every return to the main menu it checks your Google Drive directly (when signed in), plus Downloads (including browser duplicates like `odin-adapter (1).zip`), Desktop and your local Drive folder, then installs it and tells you. No manual download or unzip needed. Before training, Odin rebuilds the quality dataset above and scores your AI on held-out questions; after the adapter downloads it scores again and prints merge guidance (`MERGE-GUIDE.md`): merge the adapter into the same base model it was trained on (the matching base for your selected model, shown by `odin model-plan`), convert to GGUF with llama.cpp, optionally quantize, then select the GGUF in Odin. Until that merge, the local model is unchanged and Odin says so.

## Easy integration: library, API key, MCP, database, deploy, SDKs

**SDK snippets for every language** - JavaScript, TypeScript, Python, Rust,
PHP, Go, Java, C#, Ruby, Swift, Kotlin, Blood (experimental) and
cURL/PowerShell:

```bash
odin sdk                # list all languages
odin sdk rust           # print one snippet (php, typescript, go, ...)
odin sdk all --write    # write ./odin-sdk/ with every file + README
odin sdk javascript --base-url https://my-odin.example.com   # deployed API
odin sdk blood          # experimental Blood client (pre-alpha language)
```

## Power tools (optional, Blood-inspired)

Menu **11. Power tools** borrows the good ideas from the Blood language
(effects/permissions, structured concurrency, incremental checks,
property tests, agent guides) in plain Python - Odin core never needs
Blood, and Odin never auto-installs it (Blood is early pre-alpha and
its Windows support is experimental). Every tool declares what it
needs (network/filesystem) and asks before running:

```bash
odin power scrape THOR --teacher --count 1000 --train
# menu 11 -> 1 asks Which AI?, then teacher finds links: the teacher
# AI writes diverse search queries (never invented URLs), Odin search
# collects real links (100/500/1000/5000/10000, deduped, per-domain
# cap), then scraping starts automatically in checkpointed batches.
# Ctrl+C pauses; odin power scrape THOR --resume continues without
# refetching finished pages (auto-run also continues it in batches).
# No teacher key? The job pauses (paused-teacher) and Odin asks you to
# add a strong teacher in menu 13. No weak fallback, ever.
odin power scrape status THOR  # links found/fetched/skipped/pending
odin power scrape THOR https://example.com/a https://example.com/b --train
# or paste your own URLs: parallel public-page scrape into RAG
# memory (+ training rows); unchanged pages skipped from cache,
# private/robots-blocked refused, junk/thin pages rejected
odin power check-data THOR   # duplicates, secrets, held-out leak, format
odin power guide THOR        # write AGENTS.md for coding agents
odin power blood             # detect Blood only if you installed it
```

Every snippet calls `POST /ask` on your Odin API and reads the key from
the `ODIN_API_KEY` environment variable - no real key is hardcoded.
Also in the menu: **2. Connect / share -> 6. SDK snippets**.

Run `odin integrate` for copy-paste snippets, or read
[docs/INTEGRATION.md](docs/INTEGRATION.md). In short:

**Python library** (no server, offline):

```python
from odin import OdinAI
ai = OdinAI()                    # or OdinAI("pyq-gen-ai")
print(ai.ask("What is physics?"))
ai.add_documents(["notes.pdf"])
ai.connect_database("app.db")
print(ai.query_database("SELECT name FROM students LIMIT 5"))
```

**HTTP API + API key** (JavaScript, Node, any frontend/backend):

```bash
odin api-key create my-app   # copy the odin_sk_... key, shown once
odin serve --require-key
```

```js
const res = await fetch("http://127.0.0.1:8765/ask", {
  method: "POST",
  headers: { "content-type": "application/json",
             "authorization": "Bearer odin_sk_..." },
  body: JSON.stringify({ question: "your question" })
});
const { answer } = await res.json();
```

OpenAI-compatible too: `POST /v1/chat/completions`, `GET /v1/models`
(base URL `http://127.0.0.1:8765/v1`, model `odin`).

**MCP** for Claude Desktop / Cursor: `odin mcp --config`, paste the JSON.
Tools: `odin_ask`, `odin_list_ais`, `odin_search_knowledge`,
`odin_query_database`, `odin_info`.

**Database**: `odin db add app.db` (SQLite built in), `odin db tables`,
`odin db query "SELECT ..."` (read-only, writes refused),
`odin db learn students` teaches your AI from the rows. Postgres/MySQL
via `ODIN_DATABASE_URL` + `pip install psycopg` (or
`mysql-connector-python`); the password stays in the environment.

**Deploy your AI online - one command**: `odin deploy online THOR`
(your AI's name). Odin asks where - Render, Railway, Fly.io or your
own VPS - then automates the rest: GitHub account check, repo
create/push (Git LFS automatically when `ai.odin` is over 95 MB),
provider deploy via API/CLI when credentials exist (otherwise the
exact prefilled browser page), `ODIN_API_KEY` generation, `/health`
polling, and Vercel frontend env update + redeploy with
`--frontend <folder>`. Finish a browser deploy with
`--url https://your-service-url`. On the server, Odin
imports the AI and downloads llama.cpp + the model itself, serves on
`$PORT` with an API key required, and answers `/health`. Connect
your frontend (Vercel) with just two env values, `ODIN_API_URL` and
`ODIN_API_KEY` - then your PC can close. **Deployed AI auto-update**: when cloud sync on your PC merges an
adapter and the audit accepts the new model/state for an AI with a
saved deployment (e.g. THOR on Railway), Odin re-exports the updated
`.odin` (chunked parts when large), pushes it to the existing deploy
repo (`<ai>.odin.build`) - that push triggers the Railway/Render
redeploy - polls `/health` until ready with the expected model and
new version hash, and verifies the Vercel frontend env is unchanged
(backend URL + key do not change, so no frontend redeploy). Health or
audit failure reverts the update commit and pushes, so the previous
version keeps serving. Commands: `odin deploy update THOR`,
`odin deploy status THOR` (local vs deployed version/hash),
`odin deploy auto-deploy on|off THOR`,
`odin self-learn cloud sync THOR --deploy`. No secrets are committed.

Honest sizing: a 4B model
wants ~8 GB RAM online; free 512 MB tiers cannot run it, so demo
from your own PC with `odin share THOR --public`.

**Conversation context**: short follow-ups keep the previous entity on
every surface (terminal, voice, share link, API, Python/JS library).
After "What is the conductance of NaCl?", asking "what is the
conductance" still means NaCl - web results about other entities are
rejected. API/library callers pass `history: [{question, answer}]` or
OpenAI-style `messages`; a new explicit topic is never contaminated.

## Advanced RAG architecture

Every Odin AI uses the same stable local retrieval pipeline, with no extra
download or API key: multi-query expansion, hybrid BM25 + hashed semantic
vectors, reciprocal-rank fusion, cross-feature reranking with diversity,
graph-lite entity links for multi-hop questions, and a self/corrective loop
that rewrites and retries when question coverage is weak. Answers built from
documents stay internal unless the sources toggle is on. The index is cached in
memory, context is bounded, and retrieval falls back cleanly when knowledge is
missing, so it stays fast on weak laptops. Measure it any time with
`odin rag eval` (Recall@k, MRR, nDCG@k, citation coverage, latency) and inspect
one search with `odin rag search "query" --explain`.

## Honest limits

- Topic knowledge comes from generated/fetched documents and RAG. LoRA fine-tuning teaches style and behaviour on a GPU.
- First token on a weak i3: roughly 0.5-2 s with RAG context. Full answer takes seconds.
- Teacher APIs (Gemini/Groq) are only for automated training. The final AI runs offline, no API key needed; web search/scraping is an optional tool for recent facts (disable with ODIN_WEB=0).

## License

Odin is **proprietary software** - Copyright (c) 2026-2027 Srijeet
Chatterjee, all rights reserved. You may download, install and use Odin
for personal, educational and internal business purposes, and the AIs
and outputs you create with Odin are yours. You may not copy,
redistribute, sell, sublicense or modify-and-distribute Odin itself,
build a competing product or service from its code, or use the Odin
name or logo, without prior written permission. Full terms are in
[LICENSE](LICENSE); third-party models and libraries keep their own
licences (see [NOTICE](NOTICE)). Versions released under the MIT
License before this change remain MIT for those versions only.

This summary is not legal advice.


## QnA history

Every share/API question and answer is saved on your PC in `~/.odin/logs/qna.log`, grouped by session and visitor IP (keys are never logged). View it any time with `odin history`, or filter one visitor with `odin history --ip <address>`, filter by text with `odin history --search exam`, or save it as a shareable Markdown file with `odin history --export qna.md`.

## General study knowledge in every AI

Whatever topic an AI is trained on, it also knows study generally: syllabus chapter names for Classes 6-12 across Maths, Physics, Chemistry, Biology, Science, English, Hindi, Social Science, History, Geography, Political Science, Economics, Accountancy, Business Studies, Computer Science and Physical Education, plus JEE/NEET tracks and college units like DSA, DBMS, Operating Systems and Computer Networks. Unknown class/subject lists are web-searched with sources, never invented. Ask for a study plan with days and daily hours, weak chapters only, hard chapters first, important chapters/weightage, fresh PYQ-styled questions with marking schemes, revision method, or follow-ups like "chapter names bhi likho" and "aur questions do" - context is remembered. This general core (study, maths, coding, planning, Hinglish, web search when unsure) is baked into creation, training data and runtime for every AI, not patched per question.

## Basics that work on any model size

A 0.6B model on a weak laptop will never match a frontier cloud model by weights alone, so Odin makes the basics reliable at the system level. Open questions go to the local model first (with RAG context), get a relevance/quality check, one corrective retry, then web search before any refusal. Exact tasks - maths, conversation-memory recall ("Alex owns a red car" ... "what colour is Alex's car?"), questions about a note you supplied (answered from the note, or an honest "not stated"), tool choice, JSON-only replies and simple code-only functions - are handled deterministically. Every answer is verified against the format you asked for (exactly two sentences, numbered vertical list, JSON only, code only, word limit) and repaired to match, and conversation facts are summarised into the model prompt so follow-ups keep their context. Secrets and weapon instructions are refused by the backend, never left to the small model, while harmless educational questions are answered normally.

## Self-improvement: learn from mistakes, safely

`odin improve status` shows mined failures, corrected examples and preference pairs for your AI. `odin improve run` mines hard examples from audit failures (and, only if you opt in with `--opt-in`, from your own QnA log with secrets/PII redacted), generates corrected examples and bad-vs-corrected preference pairs (DPO-ready export), and applies quality/dedupe gates. Held-out audit cases are never trained on. When enough corrected examples accumulate, `odin auto-train run` sends them through the existing Colab/Kaggle fine-tune flow; the new adapter is accepted only if the before/after audit improves with no critical regression, otherwise it rolls back. Nothing trains silently on private chats: opt-in is explicit, and `odin improve schedule` only records your chosen threshold/opt-in.

## Self-learning mode: the AI studies new topics itself

`odin self-learn start [AI]` opts one AI in (menu option 9 too). Each run (`odin self-learn run-once`, or on the schedule you set) audits the AI, finds gaps from failures, the weakest assistant-scorecard areas, the topic syllabus and sources/topics you approved, then studies public sources safely (public URLs only, robots respected, rate-limited, source and date stored). What it reads is chunked and summarised into a neural-schema knowledge graph (concepts and relations with confidence, freshness, versioning and conflict handling - `knowledge-graph.json`) plus RAG memory, so answers can use the new knowledge immediately. It also generates quality-gated SFT and DPO preference examples; held-out audit cases are never trained on and private chats are never mined. When enough new examples accumulate, `odin self-learn run-once --yes` merges them into the training data and starts the existing Colab/Kaggle fine-tune + merge flow; the result is accepted only if the after-audit improves with no critical regression, otherwise it rolls back. Honest mechanics: memory/RAG learning is immediate, model weights change only after an accepted fine-tune. `odin self-learn status` shows learned topics, graph size, pending examples, fine-tune state and last/next run; `odin self-learn stop` turns it off (learned memory stays).

### Neural schema v2 + universal core

Every AI Odin makes carries the same **universal neural schema** - reasoning, study, coding, language, context, instruction, tool-use and honesty skills as typed nodes/edges - with its topic schema grafted on top. Depth adapts to model size (0.6B compact, 1.7B standard, 4B/8B deep); the core hash in `project.json`/export manifest proves the same core is injected. The graph (`knowledge-graph.json`, schema v2) has typed nodes (concept/entity/formula/process/example/mistake/question), typed weighted edges (is-a/part-of/causes/requires/contrasts/example-of/formula-for), English+Hinglish aliases, provenance, confidence with freshness decay, contradiction resolution, community clusters, hashed-vector similarity, semantic/episodic/procedural memory, feedback strengthening/weakening, and bounded pruning for weak laptops. Answers use multi-hop reasoning paths from it; schema paths also generate SFT/DPO training examples at creation, train-data, fine-tune and self-learn time. Inspect it: `odin schema status [AI]`, `odin schema explain <concept>`, `odin schema path "A -> B"`, `odin schema graph` (visual HTML, no internet), `odin schema upgrade` (existing AIs also auto-upgrade on every auto-run pass). Old v1 graphs, .odin exports and cloud state migrate automatically.

Every audit also prints an assistant scorecard - context, instruction execution, reasoning, coding, knowledge, tool use, honesty and latency - against the Claude/ChatGPT comparison target: a normal useful assistant that understands previous context, executes instructions accurately, plans multi-step tasks, answers anything somewhat correctly, uses tools/web/RAG when needed and verifies its own output. Frontier models are far larger than a local Odin model, so the scorecard measures the honest gap (no parity claim) and self-learning targets the weakest areas first.

## AI audit, red-teaming and regression

`odin audit` runs a versioned evaluation dataset through the same `ask()` path users hit: knowledge, reasoning, mathematics, coding (executed against tests, not judged by looks), instruction following, context/memory, RAG faithfulness, tool choice, safety, security (prompt injection, secret extraction, excessive agency), hallucination/false-premise, communication and reliability. Rule/reference graders always run offline; `--judge` adds a teacher LLM judge with a fixed 0-5 rubric (factual accuracy, logic, instruction adherence, completeness, clarity) and never overrides the rule graders. Every failure is classified by root cause (irrelevant answer, context loss, wrong retrieval, hallucination, tool misuse, security failure, ...) with the component to fix and whether retraining is actually needed - most failures are prompt/retrieval/tool fixes, not retraining. Reports save as `odin-audit/audit-report.json` + `audit-report.md` (metrics, per-category pass rates, failure list, release gate: no critical failures and at least 80% task success). `--compare previous/audit-report.json` diffs fixed vs newly broken tests, so a fix only counts when the original failures and the full regression suite pass. Cases are split public/held-out (`--split heldout`): held-out cases are measurement-only and must never enter training data. `--category security`, `--repeats 3` (consistency) and `--list` are also available.

Check your AI honestly any time with `odin benchmark` - random general, Hinglish, maths, conversion, code and planning questions, scored pass/weak with the weak answers shown. Scripts can use `odin benchmark --json` for a machine-readable score and every answer, and `odin benchmark --save report.md` saves a shareable Markdown report with the weak answers listed.

Even before a local model is downloaded, Odin answers everyday requests in your language - diet/workout/interview/budget/travel plans, common comparisons (list vs tuple, TCP vs UDP, RAM vs ROM), and supportive answers when you feel nervous or stressed - in English or Hinglish.

### Teacher exam loop

`odin teacher-exam run [AI]` (menu 9 -> Teacher exam; also runs inside every auto-run pass) examines a built AI like a strict teacher. A strong teacher from the Teacher Connector (menu 13; quota end = pause + ask, no fallback) extracts **all major pillars of the topic - it decides how many the topic needs, 10 or 200+** - then asks hardcore varied questions per pillar (concept, scenario, comparison, trap/false-premise, calculation, Hinglish, follow-up), grades accuracy, structure and hallucination, and where the AI is weak it **teaches conceptually** (why, mechanism, fresh example, common mistake, answer format - never memorisation). Lessons become paraphrase/variation SFT examples, DPO pairs (lesson vs the AI's own wrong answer) and schema nodes/edges. Retests use **new unseen variations** until the pass threshold or round cap; a separate held-out set is only measured, never trained on. Big topics are examined in batches with checkpoint/resume across auto passes. **Per-model upper bound** (no overkill on small models): Qwen3 0.6B max 50 dense pillar questions, Llama 3.2 1B / Gemma 3 1B 75, Qwen3 1.7B 100, Llama 3.2 3B 150, Phi-4 Mini 3.8B / Qwen3 4B 200, Qwen3 8B 300 - shown in `odin model-plan`. If a topic needs more pillars than the bound, the teacher compacts/merges them into dense pillars covering every original concept (coverage map in the report proves nothing was dropped). `odin teacher-exam status [AI]` shows weak/strong pillars and hallucination rate before/after (`teacher-exam.md` in the AI folder).

**Teacher Connector (menu 13 / `odin teacher setup`):** a small black-and-white desktop popup window (900x640, software-like, not a browser tab; `odin teacher setup --web` forces the local web UI) where you add strong teacher APIs you own, grouped by task quality - Strong (Gemini, Grok/xAI, OpenRouter, NVIDIA NIM) for exam/grading/schema/coding, Bulk (Groq, Cloudflare Workers AI, Cerebras, Cohere) for training data, Search (Tavily, Exa, Brave) for research. Each card links to the provider's own sign-in/API-key page (Google sign-in where the provider offers it); you create the key there and paste it into the window. Keys are encrypted on your PC, masked everywhere, never exported. One unified `teacher_complete(task, prompt)` interface (also MCP tools `teacher_complete` / `teacher_status` / `teacher_eval`) routes by group with quota counters and cooldowns. This is **not a fallback**: if a group's quota ends, Odin checkpoints, pauses and asks you to add another strong teacher - it never downgrades to a weaker model or a scraped provider.

**Runtime independence:** teacher APIs are used fully during training/evaluation only. The finished AI answers from its own local model + RAG + neural schema - deployed on Render/Railway or offline - with no teacher key and no teacher call at runtime. `odin proof [AI]` proves it for judges: offline no-key audit, artifact scan for teacher keys/endpoints, and a judge-proof report (model, schema core hash, pillar score, hallucination before/after, runtime dependencies: none).

Every time-taking Odin process (creation, download, train-data, fine-tune, teacher exam, self-learn, deploy, auto-run) shows **one single-colour pip-style loading bar** with stage, percent, elapsed and ETA; internal subprocess/log output is hidden (log file only, or live with `--verbose` / `ODIN_VERBOSE=1`).

### Cloud always-on self-learning (GitHub Actions)

`odin self-learn cloud setup [AI]` creates a private-by-default GitHub repo (via `gh` when signed in, else clear one-time steps) with `.github/workflows/odin-self-learn.yml` running every hour (`cron: 0 * * * *`) plus manual dispatch, with a short 25-minute budget, checkpoint commit each run, and queue-safe concurrency so runs never overlap. **Cloud learns/collects data and fine-tunes an adapter only - it never merges a GGUF.** Each run restores the AI state committed in `state/` (memory, knowledge graph, examples; no secrets, no private chats), audits, studies new topics, optionally fine-tunes on Kaggle only at the example threshold (not every hour) and only if the `KAGGLE_API_TOKEN` repo secret exists, uploads the adapter as a workflow artifact, and commits learned state back with rebase retry. On your PC, `odin self-learn cloud sync [AI]` (and launch auto-sync, throttled to 1h) pulls the learned state conflict-safely, downloads the adapter, **merges it locally into the matching base GGUF**, audits before/after, and accepts only if it improves - otherwise rollback, previous model keeps serving. `odin self-learn cloud status|stop [AI]` shows state / disables the schedule. Honest: GitHub Actions cron is periodic, not a literal 24/7 daemon, and free minutes are limited; secrets live only as GitHub repo secrets.

### Fully auto-run (`odin auto on`)

One-time `odin auto on` (menu option 10 too; offered once on first launch) installs a background scheduler - Windows Task Scheduler hourly + at logon, macOS launchd, Linux systemd user timer. Every pass Odin self-updates from GitHub when a new build exists (new build serves from the next run), cloud-syncs every enabled AI, downloads and locally merges adapters with audit accept/rollback, and auto-updates deployed AIs with health check + rollback. A lock prevents overlap, failures retry with backoff, and every run is logged with a desktop notification. `odin auto status|run-now|logs|off` controls it; no secrets are read or written by auto-run.

## The strong-teacher rule (no weak fallback)

Odin has NO weak fallback. Making or training an AI requires a
working strong teacher API (Gemini, Groq or OpenRouter - your own
free key, saved locally, masked, never printed). If the teacher
quota is reached, Odin checkpoints progress, PAUSES the job
(state: `paused-teacher`), tells you which teacher hit its quota,
and asks you for another teacher API key - and keeps asking. If
no teacher is available at all, Odin does not make the AI; work
starts when a teacher is available. Adding a new key, or quota
reset (auto-run checks hourly), resumes the paused job from its
checkpoint automatically. A paused AI is clearly NOT finished
yet; a finished AI requires teacher-generated/verified data plus
teacher exam/audit. Your finished AI answers locally with no
teacher API and no bill - the teacher only makes and teaches.
