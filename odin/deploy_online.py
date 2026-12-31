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
"""Odin online starter: import the AI, fetch llama.cpp + model, serve.
Runs by itself on Render/Railway/Fly/VPS - nothing to type."""
import argparse, os
os.environ.setdefault("ODIN_ENV", "production")
os.environ.setdefault("ODIN_NO_AUTO_SETUP", "1")
from odin import cli

TOPIC = os.environ.get("ODIN_TOPIC", "__TOPIC__")
if not (cli.HOME / "topics" / TOPIC / "project.json").is_file():
    cli.import_ai("ai.odin", force=True)
try:
    cli.cmd_setup(argparse.Namespace(check=False, all=False, essential=True,
                                     yes=True, dry_run=False))
except Exception as e:
    print("setup note:", e)
cfg = cli.load_config(); cfg["topic"] = TOPIC
model = cli.model_by_name(cfg.get("model", "")) or cli.MODELS[0]
path = cli.HOME / "models" / model["file"]
if not path.is_file():
    _, path = cli.download_or_fallback(model)
cfg["model_path"] = str(path); cli.save_config(cfg)
print(f"Odin online: {TOPIC} on port {os.environ.get('PORT', '8765')} (health: /health)")
cli.cmd_serve(argparse.Namespace(port=None, host="0.0.0.0", topic=TOPIC,
                                 api_key="", require_key=True))
'''.replace("__TOPIC__", topic)
    dockerfile = f"""FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends git curl ca-certificates \\
    && rm -rf /var/lib/apt/lists/* \\
    && pip install --no-cache-dir "git+https://github.com/srijeetcoder/odin.build.git"
COPY ai.odin start.py ./
ENV ODIN_ENV=production ODIN_TOPIC={topic} PYTHONUNBUFFERED=1
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s \\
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
                   "restartPolicyMaxRetries": 3}}, indent=2) + "\n"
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
    grace_period = "120s"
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
API key required. Health check: GET /health.

## Automated (default)
`odin deploy online {name}` then pick a host: Odin checks your
GitHub account, creates/pushes the repo (Git LFS automatically when
ai.odin is over 95 MB), deploys via the provider API/CLI when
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
model once (a few minutes); the persistent volume keeps it.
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
    for fname, content in deploy_files(cli, name, topic, model).items():
        target = out / fname
        if target.exists() and not getattr(args, "force", False):
            cli.ui_warn(f"Kept existing {target} (use --force to overwrite)")
            continue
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
