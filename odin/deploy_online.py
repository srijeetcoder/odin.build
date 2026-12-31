"""One-command online deployment for an Odin AI.

Real-life flow: `odin deploy online THOR` asks one vertical question
(where?), then writes a ready folder. On the server, start.py imports
the AI, downloads llama.cpp + the model itself, and serves on $PORT
with an API key required. The user only clicks Deploy on the host and
pastes two env values into their frontend (Vercel): ODIN_API_URL and
ODIN_API_KEY. No manual command chain, PC can close afterwards.
"""
import argparse
import json
import sys
from pathlib import Path

PROVIDERS = {
    "render": ("Render", "https://dashboard.render.com/blueprints", [
        "Push this folder to a GitHub repo (one repo, nothing else needed).",
        "Open Render -> New -> Blueprint -> pick that repo. render.yaml does the rest.",
        "When it is live, copy the service URL and ODIN_API_KEY from the Environment tab.",
    ]),
    "railway": ("Railway", "https://railway.app/new", [
        "Push this folder to a GitHub repo.",
        "Open Railway -> New Project -> Deploy from GitHub repo -> pick it. The Dockerfile does the rest.",
        "In Variables add ODIN_API_KEY (any long secret). Copy the public URL from Settings -> Networking.",
    ]),
    "fly": ("Fly.io", "https://fly.io/dashboard", [
        "Install flyctl once from fly.io, then in this folder run: fly launch --no-deploy",
        "Run: fly secrets set ODIN_API_KEY=<your long secret>   then: fly deploy",
        "Your URL is https://<app-name>.fly.dev - check /health.",
    ]),
    "vps": ("VPS / Docker", "", [
        "Copy this folder to your server, put your long secret in .env (copy .env.example).",
        "Run one command: docker compose up -d --build",
        "Point your domain / reverse proxy at port 8765 for HTTPS. Check /health.",
    ]),
}


def _ram_gb(cli, model_name):
    m = cli.model_by_name(model_name or "")
    return int(m["ram_gb"]) if m else 8


def deploy_files(cli, name, topic, model):
    ram = _ram_gb(cli, model)
    start_py = '''#!/usr/bin/env python3
"""Odin online starter with immediate health checks.

The public HTTP server binds $PORT first, so Railway/Render/Fly health
checks pass in seconds. Importing the AI, installing llama.cpp and
downloading the model then happen in a background thread with progress
logs. GET /health is liveness (always 200 once bound, with ready/state);
GET /ready is 200 only when the real Odin API is answering internally.
API requests before ready get a clean 503, then are proxied to Odin.
"""
import http.client
import json
import os
import threading
import time
import traceback
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ.setdefault("ODIN_ENV", "production")
os.environ.setdefault("ODIN_NO_AUTO_SETUP", "1")
os.environ.setdefault("PYTHONUNBUFFERED", "1")

TOPIC = os.environ.get("ODIN_TOPIC", "__TOPIC__")
PUBLIC_PORT = int(os.environ.get("PORT", "8765"))
INTERNAL_PORT = int(os.environ.get("ODIN_INTERNAL_PORT", "18765"))
if INTERNAL_PORT == PUBLIC_PORT:
    INTERNAL_PORT += 1
STARTED = time.time()
LOCK = threading.Lock()
STATE = {"state": "starting", "ready": False,
         "detail": "HTTP server starting; AI bootstrap queued",
         "model": "", "downloaded_bytes": 0, "total_bytes": 0,
         "error": ""}


def log(message):
    print(f"[odin-deploy +{int(time.time() - STARTED)}s] {message}", flush=True)


def set_state(state, detail, **extra):
    with LOCK:
        STATE.update({"state": state, "detail": detail,
                      "ready": state == "ready"}, **extra)
    log(f"{state}: {detail}")


def snapshot():
    with LOCK:
        data = dict(STATE)
    total = int(data.get("total_bytes") or 0)
    done = int(data.get("downloaded_bytes") or 0)
    return {"ok": True, "ready": bool(data.get("ready")),
            "state": data.get("state", "starting"),
            "detail": data.get("detail", ""), "topic": TOPIC,
            "model": data.get("model", ""),
            "downloaded_bytes": done, "total_bytes": total,
            "download_percent": round(done * 100 / total, 1) if total else None,
            "elapsed_seconds": int(time.time() - STARTED),
            "error": data.get("error", "")}


def _watch_download(part, expected, stop):
    last_log = 0.0
    while not stop.wait(2):
        try:
            done = part.stat().st_size if part.exists() else 0
        except OSError:
            done = 0
        with LOCK:
            STATE["downloaded_bytes"] = done
            STATE["total_bytes"] = int(expected or 0)
        now = time.time()
        if expected and done and now - last_log >= 15:
            last_log = now
            log(f"downloading model: {done / 1e9:.2f}/{expected / 1e9:.2f} GB "
                f"({done * 100 / expected:.1f}%)")


def _internal_health():
    try:
        with urllib.request.urlopen(
                f"http://127.0.0.1:{INTERNAL_PORT}/health", timeout=3) as resp:
            return resp.status == 200
    except Exception:
        return False


def bootstrap():
    """Import + setup + model download + internal API, with retries.

    Runs in the background: the public /health endpoint is already live,
    so a multi-GB first-boot model download can no longer fail the
    host health check (Railway allows at most 300 seconds)."""
    attempt = 0
    while True:
        attempt += 1
        try:
            set_state("starting", f"bootstrap attempt {attempt}: loading Odin")
            import argparse
            from odin import cli

            project = cli.HOME / "topics" / TOPIC / "project.json"
            if not project.is_file():
                set_state("importing", "importing ai.odin (knowledge + adapter)")
                cli.import_ai("ai.odin", force=True)
            else:
                log("AI already imported; skipping ai.odin import")

            set_state("setup", "installing llama.cpp runtime and essentials")
            try:
                cli.cmd_setup(argparse.Namespace(
                    check=False, all=False, essential=True,
                    yes=True, dry_run=False))
            except Exception as exc:  # setup is best-effort; model may still run
                log(f"setup note: {exc}")

            cfg = cli.load_config()
            proj = cli.load_json(project, {})
            model_name = proj.get("model") or cfg.get("model", "")
            model = cli.model_by_name(model_name) or cli.MODELS[0]
            cfg["topic"] = TOPIC
            cfg["model"] = model["name"]
            path = Path(cfg.get("model_path") or
                        (cli.HOME / "models" / model["file"]))
            if not path.is_file():
                path = cli.HOME / "models" / model["file"]
            if not path.is_file():
                expected = int(model.get("bytes") or 0)
                part = path.with_name(path.name + ".part")
                set_state("downloading",
                          f"downloading {model['name']} in the background; "
                          "/health is live, /ready turns 200 when done",
                          model=model["name"], total_bytes=expected,
                          downloaded_bytes=part.stat().st_size if part.exists() else 0)
                stop = threading.Event()
                watcher = threading.Thread(
                    target=_watch_download, args=(part, expected, stop),
                    daemon=True)
                watcher.start()
                try:
                    model, path = cli.download_or_fallback(model)
                finally:
                    stop.set()
                cfg["model"] = model["name"]
            else:
                log(f"model already present: {path.name}")
            cfg["model_path"] = str(path)
            cli.save_config(cfg)

            if not _internal_health():
                set_state("starting-api",
                          f"starting Odin API internally on port {INTERNAL_PORT}",
                          model=model["name"],
                          downloaded_bytes=path.stat().st_size if path.exists() else 0,
                          total_bytes=path.stat().st_size if path.exists() else 0)

                def run_api():
                    try:
                        cli.cmd_serve(argparse.Namespace(
                            port=INTERNAL_PORT, host="127.0.0.1", topic=TOPIC,
                            api_key="", require_key=True))
                    except BaseException as exc:  # MenuExit on stop, etc.
                        log(f"internal API stopped: {exc!r}")

                threading.Thread(target=run_api, daemon=True).start()
            for _ in range(60):
                if _internal_health():
                    set_state("ready",
                              f"{TOPIC} is ready on port {PUBLIC_PORT} "
                              f"(model {model['name']})",
                              model=model["name"], error="")
                    return
                time.sleep(2)
            raise RuntimeError("internal Odin API did not answer /health in 120s")
        except Exception as exc:
            traceback.print_exc()
            set_state("retrying",
                      f"bootstrap failed ({exc}); retrying in 20s. "
                      "/health stays live so the host does not kill the deploy",
                      error=str(exc)[:300])
            time.sleep(20)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _json(self, code, payload, extra=None):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.send_header("cache-control", "no-store")
        self.send_header("access-control-allow-origin", "*")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _handle(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/health"):
            self._json(200, snapshot())
            return
        if path == "/ready":
            data = snapshot()
            self._json(200 if data["ready"] else 503, data,
                       None if data["ready"] else {"retry-after": "15"})
            return
        data = snapshot()
        if not data["ready"]:
            self._json(503, {"error": "Odin is still starting on the server. "
                                      "The model downloads in the background; "
                                      "retry shortly or watch GET /ready.",
                             **data}, {"retry-after": "15"})
            return
        self._proxy()

    def _proxy(self):
        length = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(length) if length else None
        headers = {k: v for k, v in self.headers.items()
                   if k.lower() not in ("host", "content-length", "connection")}
        conn = http.client.HTTPConnection("127.0.0.1", INTERNAL_PORT, timeout=900)
        try:
            conn.request(self.command, self.path, body=body, headers=headers)
            resp = conn.getresponse()
            self.send_response(resp.status, resp.reason)
            for key, value in resp.getheaders():
                if key.lower() not in ("content-length", "transfer-encoding",
                                       "connection"):
                    self.send_header(key, value)
            self.send_header("connection", "close")
            self.end_headers()
            while True:
                chunk = resp.read1(8192)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
        except Exception as exc:
            log(f"proxy error: {exc!r}")
            try:
                self._json(502, {"error": "Odin API is restarting; retry shortly."})
            except Exception:
                pass
        finally:
            conn.close()
            self.close_connection = True

    do_GET = _handle
    do_HEAD = _handle
    do_POST = _handle
    do_OPTIONS = _handle
    do_PUT = _handle
    do_DELETE = _handle


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", PUBLIC_PORT), Handler)
    log(f"health server live on 0.0.0.0:{PUBLIC_PORT} "
        f"(/health now, /ready when the model is downloaded)")
    threading.Thread(target=bootstrap, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log("stopping")
'''.replace("__TOPIC__", topic)
    dockerfile = f"""FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends git curl ca-certificates \\
    && rm -rf /var/lib/apt/lists/* \\
    && pip install --no-cache-dir "git+https://github.com/srijeetcoder/odin.build.git"
COPY ai.odin start.py ./
ENV ODIN_ENV=production ODIN_TOPIC={topic} PYTHONUNBUFFERED=1
EXPOSE 8765
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \\
  CMD curl -fsS "http://127.0.0.1:${{PORT:-8765}}/health" || exit 1
CMD ["python", "start.py"]
"""
    render = f"""services:
  - type: web
    name: odin-{topic}
    runtime: docker
    plan: standard
    healthCheckPath: /health
    envVars:
      - key: ODIN_ENV
        value: production
      - key: ODIN_TOPIC
        value: {topic}
      - key: ODIN_API_KEY
        generateValue: true
    disk:
      name: odin-data
      mountPath: /root/.odin
      sizeGB: 10
# RAM note: this AI ({model or "model"}) wants about {ram} GB RAM.
# Slow or OOM on this plan? Upgrade the instance size - nothing else
# changes. Free 512 MB tiers cannot run a real model.
"""
    railway = json.dumps({
        "$schema": "https://railway.com/railway.schema.json",
        "build": {"builder": "DOCKERFILE", "dockerfilePath": "Dockerfile"},
        "deploy": {"healthcheckPath": "/health", "healthcheckTimeout": 300,
                   "restartPolicyType": "ON_FAILURE",
                   "restartPolicyMaxRetries": 10}}, indent=2) + "\n"
    fly = f"""app = "odin-{topic}"
primary_region = "sin"

[build]

[env]
  ODIN_ENV = "production"
  ODIN_TOPIC = "{topic}"

[http_service]
  internal_port = 8765
  force_https = true
  auto_stop_machines = "off"
  min_machines_running = 1

  [[http_service.checks]]
    grace_period = "10s"
    interval = "30s"
    method = "GET"
    path = "/health"
    timeout = "5s"

[[vm]]
  memory = "{max(2, ram)}gb"
  cpu_kind = "shared"
  cpus = 2

[[mounts]]
  source = "odin_data"
  destination = "/root/.odin"
"""
    compose = """services:
  odin:
    build: .
    restart: unless-stopped
    ports:
      - "8765:8765"
    env_file:
      - .env
    environment:
      ODIN_ENV: production
    volumes:
      - odin-data:/root/.odin
volumes:
  odin-data:
"""
    env_example = f"""# Copy to .env on your server / host variables. Never commit the real key.
ODIN_ENV=production
ODIN_TOPIC={topic}
ODIN_API_KEY=replace-with-a-long-random-secret
"""
    guide = f"""# Deploy {name} online - the simple way

One command made this folder: `odin deploy online {name}`
Inside: your AI (ai.odin - knowledge + adapter, no keys, no base
weights), a Dockerfile and start.py. On the server Odin imports the
AI, downloads llama.cpp + the model ({model or "your model"}, about
{ram} GB RAM wanted) by itself, then serves the API on $PORT with an
API key required. Health check: GET /health answers immediately
while the model downloads in the background; GET /ready turns 200
only when the AI can answer (asks before that get a clean 503).

## Automated (default)
`odin deploy online {name}` then pick a host: Odin checks your
GitHub account, reuses this folder's existing origin repo when there
is one (otherwise creates <ai>.odin.build) and pushes to it (Git LFS
automatically when ai.odin is over 95 MB; a repo-create failure falls
back to pushing to the existing origin), deploys via the provider API/CLI when
credentials exist (otherwise opens the exact prefilled page),
generates ODIN_API_KEY, polls /health, and updates your Vercel
frontend env + redeploys with `--frontend <folder>`. Finish a
browser deploy with `--url https://your-service-url`.

## Pick ONE host manually (2-3 clicks each)
"""
    for label, url, steps in PROVIDERS.values():
        guide += f"\n### {label}" + (f" - {url}" if url else "") + "\n"
        guide += "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1)) + "\n"
    guide += f"""
## Connect your frontend (Vercel / any site)
Vercel -> Project -> Settings -> Environment Variables, add:
    ODIN_API_URL=https://your-odin-server-url
    ODIN_API_KEY=<the same key as on the server>
Redeploy the frontend. The key stays server-side (your /api route
proxies to Odin) - never put it in browser code. Your PC can then be
closed; {name} answers from the server.

## Test it
    curl https://your-odin-server-url/health
Ask from your app: POST /ask {{"question": "...", "history": [...]}}
with header Authorization: Bearer <ODIN_API_KEY>. OpenAI-style tools:
base URL https://your-odin-server-url/v1, model = odin.

## Honest sizing
{model or "This model"} wants about {ram} GB RAM online. Free 512 MB
tiers will fail or crawl - physics, not a bug. Free hackathon demo:
`odin share {name} --public` from your PC. First boot downloads the
model once (a few minutes) in the background - /health is live from
the first seconds, so the host health check cannot time out on it;
watch progress in the deploy logs or GET /health (state/percent).
The persistent volume keeps the model for later boots.
"""
    return {"Dockerfile": dockerfile, "start.py": start_py,
            "render.yaml": render, "railway.json": railway,
            "fly.toml": fly, "docker-compose.yml": compose,
            ".env.example": env_example, ".gitignore": ".env\n__pycache__/\n",
            "DEPLOY.md": guide}


def cmd_deploy(cli, args):
    """Guided one-command deployment. `odin deploy online THOR` asks
    where, writes the ready folder, prints only the clicks left.
    `odin deploy THOR` works the same way."""
    raw = getattr(args, "ai", "")
    words = raw if isinstance(raw, list) else [raw] if raw else []
    words = [str(w).strip() for w in words if str(w).strip()]
    if words and words[0].lower() == "online":
        words = words[1:]
    wanted = " ".join(words)
    cfg = cli.load_config()
    topic = cli.resolve_ai_topic(wanted) if wanted else cfg.get("topic", "")
    if wanted and not topic:
        cli.ui_warn(f"No AI named '{wanted}' on this PC. Your AIs: "
                    + (", ".join(cli.ai_display_name(t)
                                 for t in cli.list_ai_topics()) or "none yet"))
        cli.ui_note("Build one with menu option 1, or check My AIs (option 4).")
        return
    if not topic:
        topic = cli.choose_ai_topic("deploy") if sys.stdin.isatty() else ""
    if not topic:
        cli.ui_heading("Deploy your AI online")
        cli.ui_note("One command, guided:")
        print("    odin deploy online THOR\n")
        cli.ui_note("Odin asks where (Render / Railway / Fly / VPS), writes a")
        cli.ui_note("ready folder, prints only the 2-3 clicks left. Frontend")
        cli.ui_note("(Vercel) then needs just ODIN_API_URL + ODIN_API_KEY.")
        return
    name = cli.ai_display_name(topic)
    proj = cli.load_json(cli.HOME / "topics" / topic / "project.json", {})
    model = proj.get("model") or cfg.get("model", "")
    provider = str(getattr(args, "provider", "") or "").lower()
    if provider and provider not in PROVIDERS:
        cli.ui_warn(f"Unknown provider '{provider}'. Pick: render, railway, fly, vps.")
        return
    if not provider and not getattr(args, "yes", False) and sys.stdin.isatty():
        cli.ui_heading(f"Deploy {name} online - where?")
        cli.ui_note(f"Model {model or 'not set'} wants about {_ram_gb(cli, model)} GB RAM on the server.")
        cli.ui_note("Free 512 MB tiers cannot run it; a small paid instance can.")
        for i, (key, (label, _u, _s)) in enumerate(PROVIDERS.items(), 1):
            cli.ui_option(i, label, "guided, ready folder" if key != "vps"
                          else "Docker on your own server")
        cli.ui_option(5, "Share link from this PC instead", "free demo, PC stays on")
        pick = cli.ask_input("Select 1-5 [Enter = 1 Render]: ").strip() or "1"
        if pick == "5":
            cli.cmd_share(argparse.Namespace(topic=topic, port=8765,
                                             public=True, choose=False))
            return
        keys = list(PROVIDERS)
        provider = keys[int(pick) - 1] if pick.isdigit() and 1 <= int(pick) <= 4 else "render"
    provider = provider or "render"
    label, url, steps = PROVIDERS[provider]
    out = Path(getattr(args, "out", "") or f"odin-online-{topic}")
    out.mkdir(parents=True, exist_ok=True)
    managed = {"Dockerfile", "start.py", "render.yaml", "railway.json",
               "fly.toml", "docker-compose.yml", "DEPLOY.md"}
    for fname, content in deploy_files(cli, name, topic, model).items():
        target = out / fname
        if target.exists() and fname not in managed and not getattr(args, "force", False):
            cli.ui_warn(f"Kept existing {target} (use --force to overwrite)")
            continue
        if target.exists() and target.read_text(encoding="utf-8", errors="ignore") != content:
            cli.ui_info(f"Updated managed deploy file: {target}")
        target.write_text(content, encoding="utf-8")
    exported = cli.export_ai(topic, str(out / "ai.odin"))
    if not exported:
        cli.ui_warn("Could not export this AI - deployment folder is incomplete.")
        return
    cli.ui_heading(f"{name} is ready to go online on {label}")
    cli.ui_ok(f"Folder: {out}  (your AI + Dockerfile + start.py inside)")
    cli.ui_note("The server imports the AI and downloads llama.cpp + the model itself.")
    if not getattr(args, "no_auto", False):
        # Selection made -> automate: GitHub account check, repo
        # create/push (Git LFS for a large ai.odin), provider deploy,
        # API key env, /health check, frontend env update.
        from .deploy_auto import automate
        automate(cli, args, provider, out, name, topic, model)
        cli.ui_note(f"Simple guide: {out / 'DEPLOY.md'}")
        return
    for i, step in enumerate(steps, 1):
        cli.ui_option(i, step)
    cli.ui_note("Then connect your frontend (Vercel env): "
                "ODIN_API_URL=<server URL> and ODIN_API_KEY=<same key>.")
    cli.ui_note(f"Simple guide: {out / 'DEPLOY.md'} | After deploy check: <server URL>/health")
    if url:
        if getattr(args, "open", False):
            try:
                import webbrowser
                webbrowser.open(url)
                cli.ui_info(f"Opened {label}: {url}")
            except Exception:
                cli.ui_info(f"Open {label}: {url}")
        else:
            cli.ui_info(f"{label}: {url}  (add --open to open it for you)")
