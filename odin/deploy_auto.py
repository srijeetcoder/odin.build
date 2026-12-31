"""Automatic deployment after provider selection.

`odin deploy online THOR` -> pick Render/Railway/Fly/VPS -> Odin does
the rest it safely can: GitHub account check, repo create/reuse, Git
LFS for a large ai.odin (>95 MB, e.g. THOR's 118 MB adapter export),
commit + push, provider deploy (API/CLI when credentials exist,
otherwise the exact prefilled browser page), ODIN_API_KEY generation
+ env set, /health polling, and Vercel frontend env update + redeploy
when the Vercel CLI is linked. Secrets live only in
~/.odin/deployments/<topic>.json (local) and provider env - never in
the pushed repo.
"""
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

LFS_THRESHOLD = 95 * 1024 * 1024  # GitHub hard limit is 100 MB/file


def _run(cmd, cwd=None, timeout=600, input_text=None, check=False):
    try:
        return subprocess.run(cmd, cwd=str(cwd) if cwd else None,
                              capture_output=True, text=True,
                              input=input_text, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        class R:  # minimal CompletedProcess stand-in
            returncode, stdout, stderr = 1, "", str(e)
        return R()


def _out(r):
    return (r.stdout or "").strip()


def repo_slug(name, topic):
    base = re.sub(r"[^a-z0-9._-]+", "-", (name or topic or "odin").lower()).strip("-.")
    return f"{base}.odin.build"


def needs_lfs(path):
    try:
        return Path(path).stat().st_size > LFS_THRESHOLD
    except OSError:
        return False


def ensure_lfs(cli, out):
    """Track *.odin in Git LFS when the export is large. Returns ok."""
    ai = Path(out) / "ai.odin"
    if not needs_lfs(ai):
        return True
    attrs = Path(out) / ".gitattributes"
    line = "*.odin filter=lfs diff=lfs merge=lfs -text\n"
    if not attrs.exists() or "*.odin" not in attrs.read_text(encoding="utf-8", errors="ignore"):
        with attrs.open("a", encoding="utf-8") as f:
            f.write(line)
    cli.ui_info(f"ai.odin is {ai.stat().st_size // (1024*1024)} MB (>100 MB GitHub limit) - using Git LFS.")
    if shutil.which("git-lfs") or _run(["git", "lfs", "version"]).returncode == 0:
        _run(["git", "lfs", "install"], cwd=out)
        _run(["git", "lfs", "track", "*.odin"], cwd=out)
        return True
    # Try one automatic install, then guide.
    for cmd in (["winget", "install", "--id", "GitHub.GitLFS", "-e", "--silent"],
                ["brew", "install", "git-lfs"],
                ["sudo", "apt-get", "install", "-y", "git-lfs"]):
        if shutil.which(cmd[0]):
            cli.ui_info(f"Installing Git LFS: {' '.join(cmd)}")
            _run(cmd, timeout=300)
            if _run(["git", "lfs", "version"]).returncode == 0:
                _run(["git", "lfs", "install"], cwd=out)
                _run(["git", "lfs", "track", "*.odin"], cwd=out)
                return True
            break
    cli.ui_warn("Git LFS is not installed. Install it once (git-lfs.com), then rerun "
                "odin deploy online - Odin will push automatically.")
    return False


def github_login(cli):
    if not shutil.which("gh"):
        return ""
    r = _run(["gh", "api", "user", "--jq", ".login"], timeout=30)
    return _out(r) if r.returncode == 0 else ""


def _remote_owner(out):
    r = _run(["git", "remote", "get-url", "origin"], cwd=out)
    m = re.search(r"github\.com[:/]([^/]+)/([^/.]+)", _out(r))
    return (m.group(1), m.group(2)) if m else ("", "")


def github_push(cli, out, name, topic, repo_arg="", visibility="private"):
    """Init/commit/push the deploy folder. Returns repo URL or ''."""
    out = Path(out)
    if not shutil.which("git"):
        cli.ui_warn("Git is not installed - install Git, then rerun odin deploy online.")
        return ""
    if not ensure_lfs(cli, out):
        return ""
    if not (out / ".git").exists():
        _run(["git", "init", "-b", "main"], cwd=out)
    # A previous plain commit may contain the >100 MB file: rewrite the
    # deploy folder's history so LFS pointers replace it.
    head = _run(["git", "rev-parse", "HEAD"], cwd=out)
    if head.returncode == 0 and needs_lfs(out / "ai.odin"):
        show = _run(["git", "show", "HEAD:ai.odin"], cwd=out)
        if "git-lfs.github.com" not in (show.stdout or "")[:200]:
            cli.ui_info("Rewriting the earlier non-LFS commit so the large file pushes via LFS.")
            _run(["git", "update-ref", "-d", "HEAD"], cwd=out)
    login = github_login(cli)
    if shutil.which("gh") and not login and sys.stdin.isatty():
        cli.ui_info("GitHub sign-in needed once - opening the browser flow...")
        subprocess.run(["gh", "auth", "login", "--web", "--git-protocol", "https"])
        login = github_login(cli)
    owner, repo = _remote_owner(out)
    if repo_arg:
        owner, _, repo = repo_arg.partition("/")
        repo = repo or repo_slug(name, topic)
    elif not repo:
        owner, repo = login, repo_slug(name, topic)
    if not owner:
        cli.ui_warn("No GitHub account found. Install GitHub CLI (cli.github.com), "
                    "run `gh auth login`, then rerun - or pass --repo owner/name.")
        return ""
    if login and owner.lower() != login.lower():
        cli.ui_warn(f"GitHub account check: signed in as {login}, repo owner is {owner}.")
        sw = _run(["gh", "auth", "switch", "--user", owner], timeout=30)
        if sw.returncode == 0 and github_login(cli).lower() == owner.lower():
            cli.ui_ok(f"Switched GitHub account to {owner}.")
        else:
            cli.ui_warn(f"Sign in as {owner} (`gh auth login`) or pass --repo {login}/{repo}, then rerun.")
            return ""
    # Identity for the commit (local to this folder only).
    if _run(["git", "config", "user.email"], cwd=out).returncode != 0:
        email = _out(_run(["gh", "api", "user", "--jq", ".email"], timeout=30)) \
            or f"{owner}@users.noreply.github.com"
        _run(["git", "config", "user.email", email], cwd=out)
        _run(["git", "config", "user.name", owner], cwd=out)
    _run(["git", "add", "-A"], cwd=out, timeout=300)
    if _run(["git", "diff", "--cached", "--quiet"], cwd=out).returncode != 0:
        _run(["git", "commit", "-m", f"Deploy {name} with Odin"], cwd=out, timeout=300)
    url = f"https://github.com/{owner}/{repo}"
    exists = _run(["gh", "repo", "view", f"{owner}/{repo}"], timeout=30).returncode == 0 \
        if shutil.which("gh") else bool(_remote_owner(out)[1])
    if not exists and shutil.which("gh"):
        cli.ui_info(f"Creating GitHub repo {owner}/{repo} ({visibility})...")
        r = _run(["gh", "repo", "create", f"{owner}/{repo}",
                  f"--{visibility}", "--source", str(out), "--remote", "origin"],
                 timeout=120)
        if r.returncode != 0:
            cli.ui_warn(f"Repo create failed: {(r.stderr or r.stdout).strip()[:200]}")
            return ""
    elif not _remote_owner(out)[1]:
        _run(["git", "remote", "add", "origin", url + ".git"], cwd=out)
    cli.ui_info(f"Pushing to {url} (LFS upload can take a few minutes)...")
    r = _run(["git", "push", "-u", "origin", "main"], cwd=out, timeout=1800)
    if r.returncode != 0:
        err = (r.stderr or r.stdout).strip()
        cli.ui_warn(f"Push failed: {err[-300:]}")
        if "403" in err or "denied" in err.lower():
            cli.ui_note(f"Wrong saved account? Clear it, then rerun: "
                        f"cmdkey /delete:LegacyGeneric:target=git:https://github.com  (Windows) "
                        f"and sign in as {owner}.")
        return ""
    cli.ui_ok(f"Pushed: {url}")
    return url


def _http_json(method, url, token="", payload=None, timeout=30):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "content-type": "application/json", "accept": "application/json",
        **({"authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return res.status, json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"error": str(e)}


def provider_deploy(cli, provider, out, name, topic, repo_url, api_key):
    """Deploy via API/CLI when possible. Returns service URL or ''."""
    out = Path(out)
    if provider == "render":
        token = os.environ.get("RENDER_API_KEY", "")
        if token and repo_url:
            _, owners = _http_json("GET", "https://api.render.com/v1/owners?limit=1", token)
            owner_id = ""
            try:
                owner_id = owners[0]["owner"]["id"]
            except Exception:
                pass
            if owner_id:
                cli.ui_info("Creating the Render service via API...")
                status, svc = _http_json("POST", "https://api.render.com/v1/services", token, {
                    "type": "web_service", "name": f"odin-{topic}", "ownerId": owner_id,
                    "repo": repo_url, "branch": "main", "autoDeploy": "yes",
                    "serviceDetails": {"runtime": "docker", "plan": "standard",
                                       "healthCheckPath": "/health",
                                       "envSpecificDetails": {"dockerCommand": ""}},
                    "envVars": [{"key": "ODIN_API_KEY", "value": api_key},
                                {"key": "ODIN_ENV", "value": "production"},
                                {"key": "ODIN_TOPIC", "value": topic}]})
                url = ((svc.get("service") or {}).get("serviceDetails") or {}).get("url", "")
                if status < 300 and url:
                    cli.ui_ok(f"Render service created: {url}")
                    return url
                cli.ui_warn(f"Render API create returned {status}; falling back to Blueprint page.")
        if repo_url:
            link = "https://render.com/deploy?repo=" + urllib.parse.quote(repo_url, safe="")
            cli.ui_info(f"One click left on Render (Blueprint, ODIN_API_KEY is generated for you): {link}")
            _open(link)
        return ""
    if provider == "railway":
        if shutil.which("railway"):
            cli.ui_info("Deploying with the Railway CLI...")
            _run(["railway", "init", "--name", f"odin-{topic}"], cwd=out, timeout=120)
            _run(["railway", "variables", "--set", f"ODIN_API_KEY={api_key}",
                  "--set", "ODIN_ENV=production", "--set", f"ODIN_TOPIC={topic}"],
                 cwd=out, timeout=120)
            r = _run(["railway", "up", "--detach"], cwd=out, timeout=900)
            d = _run(["railway", "domain"], cwd=out, timeout=120)
            m = re.search(r"https://\S+", d.stdout or "")
            if r.returncode == 0 and m:
                cli.ui_ok(f"Railway deployed: {m.group(0)}")
                return m.group(0)
            cli.ui_warn("Railway CLI deploy did not finish - check `railway status` in the folder.")
        else:
            cli.ui_info("Railway: New Project -> Deploy from GitHub repo -> pick "
                        f"{repo_url or 'the pushed repo'}, add variable ODIN_API_KEY, "
                        "then Settings -> Networking -> Generate Domain.")
            _open("https://railway.app/new")
        return ""
    if provider == "fly":
        fly = shutil.which("flyctl") or shutil.which("fly")
        if fly:
            cli.ui_info("Deploying with flyctl (app, secret, deploy)...")
            _run([fly, "launch", "--no-deploy", "--copy-config", "--yes"], cwd=out, timeout=300)
            _run([fly, "secrets", "set", f"ODIN_API_KEY={api_key}"], cwd=out, timeout=120)
            r = _run([fly, "deploy"], cwd=out, timeout=1800)
            toml = (out / "fly.toml").read_text(encoding="utf-8", errors="ignore") \
                if (out / "fly.toml").exists() else ""
            m = re.search(r'app\s*=\s*"([^"]+)"', toml)
            if r.returncode == 0 and m:
                url = f"https://{m.group(1)}.fly.dev"
                cli.ui_ok(f"Fly deployed: {url}")
                return url
            cli.ui_warn("fly deploy did not finish - rerun `fly deploy` in the folder to see why.")
        else:
            cli.ui_info("Install flyctl (fly.io/docs/flyctl/install), then rerun "
                        "odin deploy online - Odin will launch, set the secret and deploy.")
        return ""
    cli.ui_info("VPS: copy the folder to the server, put ODIN_API_KEY in .env, "
                "run `docker compose up -d --build`, point HTTPS at port 8765.")
    return ""


def _open(url):
    if sys.stdin.isatty():
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception:
            pass


def health_check(cli, url, minutes=30):
    """Wait until the AI is READY, not merely alive.

    /health answers immediately during first boot (state + download
    percent) so the host health check passes; this poller keeps going
    until ready=true, logging progress instead of declaring victory
    while the model is still downloading."""
    if not url:
        return False
    deadline = time.time() + minutes * 60
    cli.ui_info(f"Waiting for {url}/health to report ready "
                "(first boot downloads the model in the background)...")
    last = ""
    while time.time() < deadline:
        status, body = _http_json("GET", url.rstrip("/") + "/health", timeout=15)
        if status == 200 and body.get("ok"):
            if body.get("ready", True):
                cli.ui_ok(f"Ready: {url}/health  (AI: {body.get('ai', body.get('topic', ''))}, "
                          f"state {body.get('state', 'ready')})")
                return True
            note = (f"{body.get('state', 'starting')}: {body.get('detail', '')}"
                    + (f" [{body.get('download_percent')}%]"
                       if body.get("download_percent") is not None else ""))
            if note != last:
                cli.ui_info(f"  server {note}")
                last = note
        time.sleep(10)
    cli.ui_warn(f"Not ready yet after {minutes} min - check the provider logs, "
                f"then open {url}/health. Rerun odin deploy online to re-check.")
    return False


def frontend_update(cli, url, api_key, frontend=""):
    """Point the Vercel frontend at the new backend and redeploy."""
    if not url:
        return
    path = Path(frontend) if frontend else None
    if path and shutil.which("vercel") and (path / ".vercel").exists():
        cli.ui_info(f"Updating Vercel env in {path} and redeploying...")
        for key, value in (("ODIN_API_URL", url), ("ODIN_API_KEY", api_key)):
            _run(["vercel", "env", "rm", key, "production", "--yes"], cwd=path, timeout=120)
            _run(["vercel", "env", "add", key, "production"], cwd=path,
                 input_text=value + "\n", timeout=120)
        r = _run(["vercel", "--prod", "--yes"], cwd=path, timeout=900)
        m = re.search(r"https://\S+\.vercel\.app", r.stdout or "")
        cli.ui_ok(f"Frontend redeployed{m.group(0) and ': ' + m.group(0) or ''} - it now talks to {url}")
        return
    cli.ui_note("Frontend (Vercel) env to set, then redeploy:")
    cli.ui_note(f"    ODIN_API_URL={url}")
    cli.ui_note("    ODIN_API_KEY=<the key Odin generated - saved in ~/.odin/deployments/>")
    cli.ui_note("Tip: pass --frontend <vercel project folder> and Odin sets + redeploys it for you.")


def automate(cli, args, provider, out, name, topic, model):
    """Full post-selection automation. Never raises; guides on gaps."""
    state_path = cli.HOME / "deployments" / f"{topic}.json"
    state = cli.load_json(state_path, {}) if hasattr(cli, "load_json") else {}
    api_key = state.get("api_key") or ("odin_sk_" + secrets.token_urlsafe(32))
    state.update({"provider": provider, "api_key": api_key, "topic": topic})
    repo_url = ""
    if not getattr(args, "skip_push", False):
        repo_url = github_push(cli, out, name, topic,
                               repo_arg=getattr(args, "repo", "") or state.get("repo", "").replace("https://github.com/", ""),
                               visibility="public" if getattr(args, "public", False) else "private")
        if repo_url:
            state["repo"] = repo_url
    url = getattr(args, "url", "") or ""
    if not url:
        url = provider_deploy(cli, provider, out, name, topic,
                              repo_url or state.get("repo", ""), api_key)
    if url:
        state["url"] = url
        health_check(cli, url, minutes=int(getattr(args, "health_minutes", 30) or 30))
        frontend_update(cli, url, api_key, getattr(args, "frontend", "") or "")
    else:
        cli.ui_note("After the provider gives you the service URL, finish with:")
        cli.ui_note(f"    odin deploy online {name} --provider {provider} --url https://your-service-url"
                    + (f" --frontend {args.frontend}" if getattr(args, "frontend", "") else ""))
        cli.ui_note("Odin will health-check it and update your frontend env automatically.")
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    try:
        os.chmod(state_path, 0o600)
    except OSError:
        pass
    return state
