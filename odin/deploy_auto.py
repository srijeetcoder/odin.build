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

try:
    from . import procutil
except ImportError:  # running as a plain script
    import procutil

LFS_THRESHOLD = 95 * 1024 * 1024  # GitHub hard limit is 100 MB/file
PART_SIZE = 64 * 1024 * 1024  # chunked ai.odin parts: plain git, no LFS
# Railway/Docker builds from GitHub do NOT fetch Git LFS objects, so an
# LFS-tracked ai.odin arrives in the image as a 130-byte pointer and the
# import fails. Chunked parts (<64 MB each) are ordinary git blobs that
# every host build context contains; start.py reassembles + verifies.


def _run(cmd, cwd=None, timeout=600, input_text=None, check=False):
    try:
        return procutil.run(cmd, cwd=str(cwd) if cwd else None,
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


def split_ai_export(cli, out):
    """Ship a large ai.odin as chunked parts instead of Git LFS.

    Returns dict with parts list (empty when the export is small enough
    to push as one plain file). Idempotent; stale parts are removed."""
    import hashlib
    out = Path(out); ai = out / "ai.odin"
    for stale in list(out.glob("ai.odin.part*")) + [out / "ai.odin.parts.json"]:
        try: stale.unlink()
        except OSError: pass
    if not ai.is_file() or ai.stat().st_size <= LFS_THRESHOLD:
        _gitignore_line(out, "ai.odin", remove=True)
        return {"parts": [], "size": ai.stat().st_size if ai.is_file() else 0}
    data_hash = hashlib.sha256(); parts = []; index = 0
    with ai.open("rb") as src:
        while True:
            chunk = src.read(PART_SIZE)
            if not chunk:
                break
            index += 1
            name = f"ai.odin.part{index:03d}"
            (out / name).write_bytes(chunk)
            data_hash.update(chunk)
            parts.append({"name": name, "size": len(chunk)})
    manifest = {"format": "odin-ai-parts", "version": 1,
                "size": ai.stat().st_size, "sha256": data_hash.hexdigest(),
                "parts": parts}
    (out / "ai.odin.parts.json").write_text(json.dumps(manifest, indent=2),
                                            encoding="utf-8")
    _gitignore_line(out, "ai.odin")          # real file stays local only
    _dockerignore_line(out, "ai.odin")       # image gets parts, not both
    attrs = out / ".gitattributes"
    if attrs.exists() and "*.odin" in attrs.read_text(encoding="utf-8", errors="ignore"):
        keep = [ln for ln in attrs.read_text(encoding="utf-8", errors="ignore").splitlines()
                if "*.odin" not in ln]
        if keep: attrs.write_text("\n".join(keep) + "\n", encoding="utf-8")
        else: attrs.unlink()
    cli.ui_info(f"ai.odin is {ai.stat().st_size // (1024*1024)} MB - shipping as "
                f"{len(parts)} chunked parts (plain git, no Git LFS: Railway/Docker "
                f"builds do not fetch LFS, the server reassembles the real file).")
    return {"parts": parts, "size": manifest["size"], "sha256": manifest["sha256"]}


def _gitignore_line(out, line, remove=False):
    f = Path(out) / ".gitignore"
    lines = f.read_text(encoding="utf-8", errors="ignore").splitlines() if f.exists() else []
    if remove:
        lines = [ln for ln in lines if ln.strip() != line]
    elif line not in [ln.strip() for ln in lines]:
        lines.append(line)
    f.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def _dockerignore_line(out, line):
    f = Path(out) / ".dockerignore"
    lines = f.read_text(encoding="utf-8", errors="ignore").splitlines() if f.exists() else []
    if line not in [ln.strip() for ln in lines]:
        lines.append(line)
    f.write_text("\n".join(lines) + "\n", encoding="utf-8")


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
        # --local installs the LFS filters/hooks in this repo even when
        # the global git config was never set up (fresh Windows install).
        if _run(["git", "lfs", "install", "--local"], cwd=out).returncode != 0:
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
                if _run(["git", "lfs", "install", "--local"], cwd=out).returncode != 0:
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


def parse_github_remote(url):
    """(owner, repo) from any GitHub remote/URL form, else ("", "").

    Repo names may contain dots - thor.odin.build is ONE repo, not
    "thor". Only a trailing .git suffix is stripped. Handles https,
    ssh:// and scp-style git@github.com:owner/repo.git remotes."""
    url = (url or "").strip()
    m = re.search(r"github\.com[:/]([^/\s]+)/([^\s/]+?)(?:\.git)?/?$", url)
    if not m:
        return "", ""
    return m.group(1), m.group(2)


def _origin_url(out):
    return _out(_run(["git", "remote", "get-url", "origin"], cwd=out))


def _remote_owner(out):
    return parse_github_remote(_origin_url(out))


def _set_origin(out, url):
    """Add origin, or point the existing one at url. Never fails on
    "remote origin already exists" - that was the thor.odin.build bug."""
    if _origin_url(out):
        return _run(["git", "remote", "set-url", "origin", url], cwd=out)
    return _run(["git", "remote", "add", "origin", url], cwd=out)


def _parse_repo_arg(value, name, topic, login=""):
    """--repo / saved state: owner/repo, a bare repo, or a full URL."""
    value = (value or "").strip()
    if not value:
        return "", ""
    owner, repo = parse_github_remote(value)
    if repo:
        return owner, repo
    if "/" in value:
        owner, _, repo = value.partition("/")
        return owner.strip(), repo.strip().removesuffix(".git")
    return login, value.removesuffix(".git") or repo_slug(name, topic)


def _is_lfs_pointer(text):
    return "git-lfs.github.com" in (text or "")[:200]


def _sync_with_remote(cli, out):
    """Fetch origin/main and fold it in before pushing.

    Reusing an existing repo (e.g. thor.odin.build, already connected
    to Railway) means the remote may hold commits this folder does not
    have yet. Fast-forward when behind; rebase the fresh deploy commit
    on top when diverged, keeping the newly generated deploy files.
    Returns False only on a rebase conflict Odin could not resolve."""
    if _run(["git", "fetch", "origin", "main"], cwd=out, timeout=600).returncode != 0:
        return True  # empty/new repo or offline: the push will tell us
    remote = _out(_run(["git", "rev-parse", "FETCH_HEAD"], cwd=out))
    head = _out(_run(["git", "rev-parse", "HEAD"], cwd=out))
    if not remote or not head or remote == head:
        return True
    if _run(["git", "merge-base", "--is-ancestor", remote, head], cwd=out).returncode == 0:
        return True  # already up to date / ahead
    if _run(["git", "merge-base", "--is-ancestor", head, remote], cwd=out).returncode == 0:
        cli.ui_info("Remote has newer commits - fast-forwarding this folder first.")
        return _run(["git", "merge", "--ff-only", "FETCH_HEAD"], cwd=out).returncode == 0
    cli.ui_info("Remote and this folder diverged - rebasing the deploy commit on top.")
    # During a rebase the replayed local commit is "theirs", so
    # -X theirs keeps the freshly generated deploy files on conflict.
    r = _run(["git", "rebase", "-X", "theirs", "FETCH_HEAD"], cwd=out, timeout=600)
    if r.returncode != 0:
        _run(["git", "rebase", "--abort"], cwd=out)
        cli.ui_warn("Could not merge the remote history automatically. "
                    "Run `git pull --rebase origin main` in the deploy folder, "
                    "resolve any conflict, then rerun odin deploy online.")
        return False
    return True


def github_push(cli, out, name, topic, repo_arg="", visibility="private",
                state_repo=""):
    """Init/commit/push the deploy folder. Returns repo URL or ''.

    Repo resolution order: explicit --repo, then the folder's existing
    origin (thor.odin.build already connected to Railway must be
    reused, never recreated), then the repo saved from a previous
    deploy, then a fresh <ai>.odin.build under the signed-in account.
    A `gh repo create` failure is never fatal by itself: Odin falls
    back to pushing to the existing origin/repo."""
    out = Path(out)
    if not shutil.which("git"):
        cli.ui_warn("Git is not installed - install Git, then rerun odin deploy online.")
        return ""
    if not (out / ".git").exists():
        _run(["git", "init", "-b", "main"], cwd=out)
    split = split_ai_export(cli, out)
    if split["parts"]:
        # A previous deploy may have tracked ai.odin (LFS pointer) in
        # this repo; untrack it so only the chunked parts ship. The
        # pointer blob in history is tiny, no history rewrite needed.
        _run(["git", "rm", "--cached", "-q", "--ignore-unmatch", "ai.odin"], cwd=out)
    login = github_login(cli)
    if shutil.which("gh") and not login and sys.stdin.isatty():
        cli.ui_info("GitHub sign-in needed once - opening the browser flow...")
        procutil.run(["gh", "auth", "login", "--web", "--git-protocol", "https"])
        login = github_login(cli)
    origin_url = _origin_url(out)
    origin_owner, origin_repo = parse_github_remote(origin_url)
    explicit_owner, explicit_repo = _parse_repo_arg(repo_arg, name, topic, login)
    saved_owner, saved_repo = _parse_repo_arg(state_repo, name, topic, login)
    if explicit_repo:
        owner, repo = explicit_owner, explicit_repo
    elif origin_repo:
        owner, repo = origin_owner, origin_repo
        cli.ui_info(f"Reusing existing GitHub repo {owner}/{repo} (this folder's origin).")
    elif saved_repo:
        owner, repo = saved_owner, saved_repo
        cli.ui_info(f"Reusing GitHub repo {owner}/{repo} from the previous deploy.")
    elif origin_url:
        # A non-GitHub origin (self-hosted git): push there as-is.
        owner = repo = ""
        cli.ui_info(f"Reusing this folder's existing origin: {origin_url}")
    else:
        owner, repo = login, repo_slug(name, topic)
    if repo and not owner:
        cli.ui_warn("No GitHub account found. Install GitHub CLI (cli.github.com), "
                    "run `gh auth login`, then rerun - or pass --repo owner/name.")
        return ""
    if repo and login and owner.lower() != login.lower():
        cli.ui_warn(f"GitHub account check: signed in as {login}, repo owner is {owner}.")
        sw = _run(["gh", "auth", "switch", "--user", owner], timeout=30)
        if sw.returncode == 0 and github_login(cli).lower() == owner.lower():
            cli.ui_ok(f"Switched GitHub account to {owner}.")
            login = owner
        else:
            # Not fatal: the git credential may already be the right
            # account even when gh is not. The push result decides.
            cli.ui_warn(f"Could not switch gh to {owner}; trying the push anyway "
                        f"(sign in as {owner} with `gh auth login` if it is denied).")
    # Identity for the commit (local to this folder only).
    if _run(["git", "config", "user.email"], cwd=out).returncode != 0:
        email = _out(_run(["gh", "api", "user", "--jq", ".email"], timeout=30)) \
            or f"{owner or 'odin'}@users.noreply.github.com"
        _run(["git", "config", "user.email", email], cwd=out)
        _run(["git", "config", "user.name", owner or "Odin"], cwd=out)
    _run(["git", "add", "-A"], cwd=out, timeout=300)
    if _run(["git", "diff", "--cached", "--quiet"], cwd=out).returncode != 0:
        _run(["git", "commit", "-m", f"Deploy {name} with Odin"], cwd=out, timeout=300)
    url = f"https://github.com/{owner}/{repo}" if repo else origin_url
    if repo:
        if not origin_url:
            _set_origin(out, url + ".git")
        elif explicit_repo and (origin_owner, origin_repo) != (owner, repo):
            cli.ui_info(f"Pointing origin at {owner}/{repo} (--repo).")
            _set_origin(out, url + ".git")
        # Create only when missing, WITHOUT --source/--remote: origin
        # is already handled above, and gh adding it again is exactly
        # what failed with "Unable to add remote origin".
        if shutil.which("gh"):
            exists = _run(["gh", "repo", "view", f"{owner}/{repo}"],
                          timeout=30).returncode == 0
            if not exists:
                cli.ui_info(f"Creating GitHub repo {owner}/{repo} ({visibility})...")
                r = _run(["gh", "repo", "create", f"{owner}/{repo}",
                          f"--{visibility}"], timeout=120)
                if r.returncode != 0:
                    err = (r.stderr or r.stdout).strip()[:200]
                    if _run(["gh", "repo", "view", f"{owner}/{repo}"],
                            timeout=30).returncode == 0:
                        cli.ui_info(f"Repo {owner}/{repo} already exists - reusing it.")
                    else:
                        # Fallback, not abort: the repo may exist under
                        # the git credential, or origin may already be
                        # the connected deploy repo. Try the push.
                        cli.ui_warn(f"Repo create failed: {err}")
                        cli.ui_info("Trying to push to the existing origin anyway...")
    if not _sync_with_remote(cli, out):
        return ""
    cli.ui_info(f"Pushing to {url} (chunked ai.odin parts can take a few minutes)...")
    r = _run(["git", "push", "-u", "origin", "HEAD:main"], cwd=out, timeout=1800)
    if r.returncode != 0 and ("non-fast-forward" in (r.stderr or "")
                              or "fetch first" in (r.stderr or "")):
        if _sync_with_remote(cli, out):
            r = _run(["git", "push", "-u", "origin", "HEAD:main"],
                     cwd=out, timeout=1800)
    if r.returncode != 0:
        err = (r.stderr or r.stdout).strip()
        cli.ui_warn(f"Push failed: {err[-300:]}")
        if "403" in err or "denied" in err.lower():
            cli.ui_note(f"Wrong saved account? Clear it, then rerun: "
                        f"cmdkey /delete:LegacyGeneric:target=git:https://github.com  (Windows) "
                        f"and sign in as {owner}.")
        if "100" in err and "MB" in err:
            cli.ui_note("A file exceeded GitHub's 100 MB limit. Rerun odin deploy "
                        "online with the current Odin - it ships ai.odin as chunked "
                        "parts (no Git LFS), then pushes again.")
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


def provider_deploy(cli, provider, out, name, topic, repo_url, api_key, model=""):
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
                                {"key": "ODIN_HOME", "value": "/data/.odin"},
                                {"key": "ODIN_MODEL", "value": model},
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
                  "--set", "ODIN_ENV=production", "--set", f"ODIN_TOPIC={topic}",
                  "--set", "ODIN_HOME=/data/.odin", "--set", f"ODIN_MODEL={model}"],
                 cwd=out, timeout=120)
            cli.ui_note("Railway volume: service -> Settings -> Volumes -> mount path "
                        "/data, 10 GB+ (model + AI live there across redeploys). "
                        "A small/old volume causes 'No space left on device'.")
            r = _run(["railway", "up", "--detach"], cwd=out, timeout=900)
            d = _run(["railway", "domain"], cwd=out, timeout=120)
            m = re.search(r"https://\S+", d.stdout or "")
            if r.returncode == 0 and m:
                cli.ui_ok(f"Railway deployed: {m.group(0)}")
                return m.group(0)
            cli.ui_warn("Railway CLI deploy did not finish - check `railway status` in the folder.")
        else:
            cli.ui_info("Railway: if a service is already connected to "
                        f"{repo_url or 'the pushed repo'}, this push redeploys it "
                        "automatically - do not create a new project. Otherwise: "
                        "New Project -> Deploy from GitHub repo -> pick it, add "
                        "variable ODIN_API_KEY, attach a Volume mounted at /data "
                        "(10 GB+; resize any small old volume - 'No space left' "
                        "means it is too small), then Settings -> Networking -> "
                        "Generate Domain.")
            _open("https://railway.app/new")
        return ""
    if provider == "fly":
        fly = shutil.which("flyctl") or shutil.which("fly")
        if fly:
            cli.ui_info("Deploying with flyctl (app, secret, deploy)...")
            _run([fly, "launch", "--no-deploy", "--copy-config", "--yes"], cwd=out, timeout=300)
            _run([fly, "secrets", "set", f"ODIN_API_KEY={api_key}", f"ODIN_MODEL={model}", "ODIN_HOME=/data/.odin"], cwd=out, timeout=120)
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
    state.update({"provider": provider, "api_key": api_key, "topic": topic,
                  "folder": str(out), "model": model,
                  "frontend": getattr(args, "frontend", "") or state.get("frontend", "")})
    repo_url = ""
    if not getattr(args, "skip_push", False):
        # Explicit --repo wins; otherwise github_push reuses the
        # folder's existing origin first (e.g. thor.odin.build already
        # connected to Railway), then the repo saved last deploy.
        repo_url = github_push(cli, out, name, topic,
                               repo_arg=getattr(args, "repo", "") or "",
                               state_repo=state.get("repo", ""),
                               visibility="public" if getattr(args, "public", False) else "private")
        if repo_url:
            state["repo"] = repo_url
    url = getattr(args, "url", "") or ""
    if not url:
        url = provider_deploy(cli, provider, out, name, topic,
                              repo_url or state.get("repo", ""), api_key, model)
    if url:
        state["url"] = url
        health_check(cli, url, minutes=int(getattr(args, "health_minutes", 30) or 30))
        frontend_update(cli, url, api_key, getattr(args, "frontend", "") or "")
    else:
        cli.ui_note("After the provider gives you the service URL, finish with:")
        cli.ui_note(f"    odin deploy online {name} --provider {provider} --url https://your-service-url"
                    + (f" --frontend {args.frontend}" if getattr(args, "frontend", "") else ""))
        cli.ui_note("Odin will health-check it and update your frontend env automatically.")
    try:
        from . import deploy_update as _du
        _local = _du.local_version(topic, cli=cli)
        state.update(deployed_version=_local["version"],
                     deployed_hash=_local["hash"],
                     last_update_at=_du._now(),
                     last_update_result="deployed")
        state.setdefault("auto_deploy", True)
    except Exception:
        pass
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    try:
        os.chmod(state_path, 0o600)
    except OSError:
        pass
    return state
