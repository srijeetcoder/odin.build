# Integrate Odin everywhere

One AI, six easy ways in. Run `odin integrate` in the terminal for the
same guide with copy-paste snippets.

## 1. Python library (no server, offline)

```bash
pip install git+https://github.com/srijeetcoder/odin.build.git
```

```python
from odin import OdinAI

ai = OdinAI()                    # your current AI, or OdinAI("pyq-gen-ai")
print(ai.ask("What is physics?"))
ai.add_documents(["notes.pdf"])  # teach it
print(ai.search("binary search"))
print(ai.info())
```

One-liner: `from odin import ask_ai; ask_ai("What is gravity?")`

## 2. HTTP API + API key (any language)

```bash
odin api-key create my-app   # copy the odin_sk_... key - shown once only
odin serve --require-key     # http://127.0.0.1:8765
```

Odin stores only the key's hash. Manage keys: `odin api-key list`,
`odin api-key revoke my-app`. Local-only without a key: plain `odin serve`.

```js
const res = await fetch("http://127.0.0.1:8765/ask", {
  method: "POST",
  headers: { "content-type": "application/json",
             "authorization": "Bearer odin_sk_..." },
  body: JSON.stringify({ question: "What is physics?" })
});
const { answer } = await res.json();
```

OpenAI-compatible: `POST /v1/chat/completions` and `GET /v1/models`.
Tools that accept a custom OpenAI base URL can use
`http://127.0.0.1:8765/v1`, key = your Odin API key, model = `odin`.
Health check: `GET /health` (no key needed, for hosts/uptime checks).

Python client for a running/deployed API:

```python
from odin import OdinClient
client = OdinClient("https://my-odin.example.com", api_key="odin_sk_...")
print(client.ask("What is physics?"))
```

## 3. MCP (Claude Desktop / Cursor)

```bash
odin mcp --config   # paste the printed JSON into the app's MCP settings
```

Tools: `odin_ask`, `odin_list_ais`, `odin_search_knowledge`,
`odin_query_database`, `odin_info`. Your model and documents stay on
your PC; the other app only sends the question.

## 4. Database connection

```bash
odin db add app.db                                   # SQLite, built in
odin db tables
odin db query "SELECT name FROM students LIMIT 5"    # read-only
odin db learn students                               # teach your AI from rows
odin db list / odin db remove
```

```python
ai.connect_database("app.db")
ai.query_database("SELECT ...")
ai.learn_from_database("students")
```

Queries are read-only by design: one `SELECT`, writes refused, and the
SQLite file is opened read-only. Postgres/MySQL: set
`ODIN_DATABASE_URL` (the password lives in the environment, never in
Odin's files) and install the driver once: `pip install psycopg` or
`pip install mysql-connector-python`.

## 5. Deploy online

```bash
odin deploy --write   # Dockerfile, docker-compose.yml, render.yaml,
                      # fly.toml, .env.example, DEPLOY.md
odin deploy           # read the guide in the terminal
```

Docker, Render, Railway, Fly.io and plain-VPS steps are in the
generated `DEPLOY.md`. Production mode (`ODIN_ENV=production`) refuses
to start without `ODIN_API_KEY`, and the server binds `0.0.0.0:$PORT`
automatically. Honest sizing: the smallest model needs ~2 GB RAM, so
tiny free tiers will struggle; for a quick demo from your own PC,
`odin share --public` is simpler. Move your AI's knowledge to the
server with `odin export` / `odin import`.

## 6. SDK snippets (every language)

```bash
odin sdk                # list: JavaScript, TypeScript, Python, Rust, PHP,
                        # Go, Java, C#, Ruby, Swift, Kotlin, cURL/PowerShell
odin sdk rust           # print one ready-to-copy snippet
odin sdk all --write    # write ./odin-sdk/ with every file + README
odin sdk javascript --base-url https://my-odin.example.com
```

Each snippet is a small client for `POST /ask` (plus health where handy)
that reads `ODIN_API_KEY` / `ODIN_BASE_URL` from the environment - never
hardcode a real key, and never ship one in public frontend code. Start
the API with `odin serve --require-key` first. Menu route:
**2. Connect / share -> 6. SDK snippets for every language**.
