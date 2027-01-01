"""Deployed-AI auto-update: accepted self-learning reaches the live AI.

When cloud sync on the PC merges an adapter and the audit accepts the
new model/state for an AI that already has a saved deployment (e.g.
THOR on Railway, repo srijeetcoder/thor.odin.build), Odin re-exports
the updated .odin (chunked parts when large), pushes it to the
existing deploy repo - the push is what triggers the Railway/Render
redeploy - polls /health until ready with the expected model and the
new version hash, and verifies the Vercel frontend env is unchanged
(backend URL + key do not change on an update, so the frontend needs
no redeploy). If health/audit fails, the update commit is reverted
and pushed, so the previous version keeps serving.

Deployment state lives in ~/.odin/deployments/<topic>.json (local,
0600, may hold the API key). Nothing secret is ever committed: the
version file and every staged text file are secret-scanned first.
"""
import hashlib
import json
import os
import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

try:
    from . import cloudlearn as _cl
    from . import deploy_auto as _da
    from . import procutil
except ImportError:  # plain-script use
    import cloudlearn as _cl
    import deploy_auto as _da
    import procutil

VERSION_FILE = "odin-version.json"
_HASH_FILES = ("project.json", "rag.json", "knowledge-graph.json",
               "train.jsonl", "judge-report.md", "detailed-overview.md")
_TEXT_SUFFIXES = {".json", ".md", ".py", ".yml", ".yaml", ".toml",
                  ".txt", ".gitignore", ".dockerignore"}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _home(cli=None, home=None):
    if home:
        return Path(home)
    if cli is not None and getattr(cli, "HOME", None):
        return Path(cli.HOME)
    return Path(os.environ.get("ODIN_HOME") or Path.home() / ".odin")


# ------------------------------------------------------------------- state
def state_path(topic, cli=None, home=None):
    return _home(cli, home) / "deployments" / f"{topic}.json"


def load_state(topic, cli=None, home=None):
    path = state_path(topic, cli, home)
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_state(topic, state, cli=None, home=None):
    path = state_path(topic, cli, home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return state


def has_deployment(topic, cli=None, home=None):
    state = load_state(topic, cli, home)
    return bool(state.get("repo") or state.get("url") or state.get("folder"))


def auto_deploy_enabled(topic, cli=None, home=None):
    """Default ON once a deployment exists; explicit off wins."""
    state = load_state(topic, cli, home)
    if "auto_deploy" in state:
        return bool(state["auto_deploy"])
    return has_deployment(topic, cli, home)


def set_auto_deploy(topic, enabled, cli=None, home=None):
    state = load_state(topic, cli, home)
    state.update(topic=topic, auto_deploy=bool(enabled))
    save_state(topic, state, cli, home)
    return {"topic": topic, "auto_deploy": bool(enabled),
            "has_deployment": has_deployment(topic, cli, home)}


# ----------------------------------------------------------------- version
def local_version(topic, cli=None, home=None):
    """Content hash of everything that makes this AI itself: knowledge,
    graph, training data, adapter files and the pinned model. Same
    content -> same version, so no-op updates are skipped."""
    folder = _home(cli, home) / "topics" / topic
    digest = hashlib.sha256()
    model = ""
    proj_file = folder / "project.json"
    if proj_file.is_file():
        try:
            model = json.loads(proj_file.read_text(
                encoding="utf-8", errors="ignore")).get("model", "") or ""
        except Exception:
            pass
    digest.update(f"topic={topic}\nmodel={model}\n".encode())
    def _hash_into(label, path):
        digest.update(label.encode() + b"\0")
        try:
            with open(path, "rb") as fh:  # streamed: adapter is 100+ MB
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    digest.update(chunk)
        except OSError:
            digest.update(b"<unreadable>")
        digest.update(b"\0")
    for name in _HASH_FILES:
        path = folder / name
        if path.is_file():
            _hash_into(name, path)
    for sub in ("adapter", "adapter-cloud"):
        base = folder / sub
        if base.is_dir():
            for path in sorted(base.rglob("*")):
                if path.is_file() and path.name != "odin-adapter.zip":
                    _hash_into(str(path.relative_to(folder)), path)
    full = digest.hexdigest()
    return {"topic": topic, "model": model, "hash": full,
            "version": full[:12]}


def status(topic, cli=None, home=None):
    state = load_state(topic, cli, home)
    local = local_version(topic, cli, home)
    deployed_hash = state.get("deployed_hash", "")
    return {
        "topic": topic,
        "has_deployment": has_deployment(topic, cli, home),
        "provider": state.get("provider", ""),
        "repo": state.get("repo", ""),
        "url": state.get("url", ""),
        "folder": state.get("folder", ""),
        "auto_deploy": auto_deploy_enabled(topic, cli, home),
        "local_version": local["version"], "local_hash": local["hash"],
        "model": local["model"],
        "deployed_version": state.get("deployed_version", ""),
        "deployed_hash": deployed_hash,
        "deployed_commit": state.get("deployed_commit", ""),
        "up_to_date": bool(deployed_hash) and deployed_hash == local["hash"],
        "last_update_at": state.get("last_update_at"),
        "last_update_result": state.get("last_update_result", ""),
    }


# --------------------------------------------------------------------- git
def _git(folder, *args, timeout=1800):
    return procutil.run(["git", *args], cwd=str(folder),
                        capture_output=True, text=True, timeout=timeout)


def _head(folder):
    r = _git(folder, "rev-parse", "HEAD", timeout=60)
    return (r.stdout or "").strip() if r.returncode == 0 else ""


def _ensure_folder(cli, topic, state, folder=None):
    folder = Path(folder or state.get("folder")
                  or f"odin-online-{topic}").expanduser()
    if not (folder / ".git").exists() and state.get("repo"):
        repo = state["repo"]
        url = repo if "://" in repo or repo.startswith("git@") \
            else f"https://github.com/{repo}.git"
        folder.parent.mkdir(parents=True, exist_ok=True)
        r = procutil.run(["git", "clone", url, str(folder)],
                         capture_output=True, text=True, timeout=1800)
        if r.returncode != 0:
            raise RuntimeError(f"Could not clone deploy repo {url}: "
                               f"{(r.stderr or r.stdout).strip()[-300:]}")
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / ".git").exists():
        _git(folder, "init", "-b", "main", timeout=120)
        if state.get("repo"):
            repo = state["repo"]
            url = repo if "://" in repo or repo.startswith("git@") \
                else f"https://github.com/{repo}.git"
            _git(folder, "remote", "add", "origin", url, timeout=60)
    if _git(folder, "config", "user.email", timeout=60).returncode != 0:
        _git(folder, "config", "user.email",
             "odin-deploy@users.noreply.github.com", timeout=60)
        _git(folder, "config", "user.name", "Odin", timeout=60)
    return folder


def _commit_push(cli, folder, message):
    """Stage everything, secret-scan text, commit, rebase-sync, push.
    Returns (commit, pushed). No changes -> ('', False)."""
    _git(folder, "add", "-A", timeout=600)
    staged = _git(folder, "diff", "--cached", "--name-only", timeout=120)
    names = [n for n in (staged.stdout or "").splitlines() if n.strip()]
    for name in names:
        path = folder / name
        if path.is_file() and path.suffix.lower() in _TEXT_SUFFIXES \
                and path.stat().st_size < 5 * 1024 * 1024:
            _cl.assert_no_secrets(
                path.read_text(encoding="utf-8", errors="ignore"),
                f"deploy file {name}")
    if _git(folder, "diff", "--cached", "--quiet", timeout=120).returncode == 0:
        return "", False
    r = _git(folder, "commit", "-m", message, timeout=600)
    if r.returncode != 0:
        raise RuntimeError(f"Deploy commit failed: "
                           f"{(r.stderr or r.stdout).strip()[-300:]}")
    commit = _head(folder)
    if _git(folder, "remote", "get-url", "origin", timeout=60).returncode != 0:
        return commit, False  # local-only folder: nothing to trigger
    if cli is not None and hasattr(cli, "ui_info"):
        if not _da._sync_with_remote(cli, folder):
            raise RuntimeError("Could not sync with the deploy repo remote.")
    r = _git(folder, "push", "-u", "origin", "HEAD:main")
    if r.returncode != 0 and cli is not None and hasattr(cli, "ui_info") \
            and _da._sync_with_remote(cli, folder):
        r = _git(folder, "push", "-u", "origin", "HEAD:main")
    if r.returncode != 0:
        raise RuntimeError(f"Deploy push failed: "
                           f"{(r.stderr or r.stdout).strip()[-300:]}")
    return _head(folder), True


def _rollback(cli, folder, commit):
    """Revert the update commit and push: previous version redeploys."""
    if not commit:
        return False
    r = _git(folder, "revert", "--no-edit", commit, timeout=600)
    if r.returncode != 0:
        _git(folder, "revert", "--abort", timeout=120)
        return False
    if _git(folder, "remote", "get-url", "origin", timeout=60).returncode != 0:
        return True
    if cli is not None and hasattr(cli, "ui_info"):
        _da._sync_with_remote(cli, folder)
    return _git(folder, "push", "-u", "origin", "HEAD:main").returncode == 0


# ------------------------------------------------------------------ health
def poll_health(url, version="", model="", minutes=30, health_fn=None,
                sleep_fn=None, poll_seconds=10):
    """Wait for /health ready + expected model + new version hash.

    During a redeploy the old container may still answer with the old
    version; that is not success yet, keep polling. A health body
    without a version (old start.py) is accepted only when no version
    was requested."""
    if not url:
        return {"ok": False, "reason": "no service URL saved"}
    fetch = health_fn or (lambda u: _da._http_json(
        "GET", u.rstrip("/") + "/health", timeout=15))
    sleep = sleep_fn or time.sleep
    deadline = time.time() + max(0, minutes) * 60
    last = {}
    while True:
        status_code, body = fetch(url)
        last = body or {}
        if status_code == 200 and last.get("ok") and last.get("ready", True):
            seen_version = str(last.get("version") or "")
            seen_hash = str(last.get("hash") or "")
            version_ok = (not version or seen_version == version
                          or seen_hash.startswith(version)
                          or version.startswith(seen_version) and seen_version)
            expected = str(last.get("expected_model") or
                           last.get("model") or "")
            model_ok = not model or not expected or expected == model
            if version_ok and model_ok:
                return {"ok": True, "health": last}
            last = {**last, "_waiting_for": version, "_model": model}
        if time.time() >= deadline:
            return {"ok": False, "health": last,
                    "reason": f"not ready with version {version or '-'} / "
                              f"model {model or '-'} after {minutes} min"}
        sleep(poll_seconds)


def verify_frontend_env(state, frontend=""):
    """Backend URL + key never change on an update, so the Vercel
    frontend env must stay exactly as it is. Verify what we can
    without reading secret values: the saved URL is unchanged and,
    when the frontend folder is known, its Vercel link still exists
    and ODIN_API_URL/ODIN_API_KEY are still listed (names only)."""
    result = {"checked": False, "unchanged": True,
              "url": state.get("url", ""), "note": ""}
    folder = frontend or state.get("frontend", "")
    if folder and Path(folder).is_dir():
        result["checked"] = True
        result["vercel_linked"] = (Path(folder) / ".vercel").exists()
        if shutil.which("vercel") and result["vercel_linked"]:
            r = procutil.run(["vercel", "env", "ls", "production"],
                             cwd=str(folder), capture_output=True,
                             text=True, timeout=120)
            listing = (r.stdout or "") + (r.stderr or "")
            result["env_names_present"] = (
                "ODIN_API_URL" in listing and "ODIN_API_KEY" in listing)
            result["unchanged"] = bool(result["env_names_present"])
        result["note"] = ("Frontend env untouched: backend URL and key "
                          "are the same as before the update.")
    else:
        result["note"] = ("No frontend folder saved; backend URL/key "
                          "unchanged, so Vercel env needs no edit.")
    return result



# ------------------------------------------------------------------ export
def _diagnose_export(cli, topic, folder, home=None):
    """Exact, friendly reason an export produced nothing."""
    exact = getattr(cli, "LAST_EXPORT_ERROR", "") if cli is not None else ""
    if exact:
        return exact
    ai_folder = _home(cli, home) / "topics" / topic
    if not ai_folder.is_dir():
        return (f"no AI folder for '{topic}' at {ai_folder}; check the AI "
                "name with 'odin' option 4 (My AIs)")
    if not (ai_folder / "rag.json").is_file() and \
            not (ai_folder / "project.json").is_file():
        return (f"'{topic}' has no rag.json/project.json in {ai_folder} "
                "yet; build or sync it first")
    if not Path(folder).is_dir():
        return f"deploy folder {folder} does not exist"
    if not os.access(folder, os.W_OK):
        return (f"deploy folder {folder} is not writable; check its "
                "permissions or move it, then run sync again")
    return ("export returned no file and gave no reason; run "
            f"'odin export {topic}' to see the exact error")


def _verify_export(path, topic):
    """A real .odin zip: manifest parses, topic matches, entries sane."""
    import zipfile
    path = Path(path)
    if not path.is_file() or path.stat().st_size == 0:
        return "export file is missing or empty"
    try:
        with zipfile.ZipFile(path) as z:
            manifest = json.loads(z.read("manifest.json").decode(
                "utf-8", "ignore"))
            names = z.namelist()
    except Exception as exc:
        return f"export file is not a valid .odin zip ({exc})"
    if manifest.get("format") != "odin-ai":
        return "export manifest format is not odin-ai"
    if manifest.get("topic") not in ("", topic):
        return (f"export is for topic '{manifest.get('topic')}', "
                f"not '{topic}'")
    if not any(n.startswith("ai/") for n in names):
        return "export contains no AI data entries"
    return ""


def _export_updated_ai(cli, topic, folder, home=None, attempts=3,
                       sleep_fn=None):
    """Export to a fresh temp name (never over the possibly read-only /
    locked live ai.odin), verify it, then move it into place. Retries
    transient locks. Returns (ok, exact_reason)."""
    folder = Path(folder)
    target = folder / "ai.odin"
    sleep = sleep_fn or time.sleep
    reason = "export did not run"
    for attempt in range(attempts):
        tmp = folder / f"ai-update-{os.getpid()}-{attempt}.odin"
        try:
            exported = cli.export_ai(topic, str(tmp)) \
                if cli is not None and hasattr(cli, "export_ai") else None
        except Exception as exc:  # locked file, disk full, ...
            exported = None
            reason = f"export raised {type(exc).__name__}: {exc}"
        if exported:
            problem = _verify_export(tmp, topic)
            if not problem:
                try:
                    if target.exists():
                        try:
                            os.chmod(target, 0o644)  # git-lfs read-only
                        except OSError:
                            pass
                    os.replace(tmp, target)
                    return True, ""
                except OSError as exc:
                    reason = (f"exported fine but could not replace "
                              f"{target} ({exc}); close anything holding "
                              "that file and run sync again")
            else:
                reason = problem
        elif "export raised" not in reason:
            reason = _diagnose_export(cli, topic, folder, home)
        try:
            tmp.unlink()
        except OSError:
            pass
        if attempt < attempts - 1:
            sleep(1.0 * (attempt + 1))
    return False, reason

# ------------------------------------------------------------------ update
def update_deployment(cli, topic, home=None, folder=None, health_fn=None,
                      sleep_fn=None, minutes=30, audit_fn=None,
                      force=False, frontend=""):
    """Export -> chunk -> push to existing deploy repo -> poll health
    -> accept, or revert-push rollback on failure. Returns a summary
    dict; never raises for expected failures."""
    state = load_state(topic, cli, home)
    local = local_version(topic, cli, home)
    result = {"topic": topic, "version": local["version"],
              "hash": local["hash"], "model": local["model"],
              "updated": False, "rolled_back": False}
    if not has_deployment(topic, cli, home) and not folder:
        result["reason"] = ("no saved deployment for this AI; run "
                            f"'odin deploy online {topic}' first")
        return result
    if not force and state.get("deployed_hash") == local["hash"]:
        result.update(up_to_date=True,
                      reason="deployed version already matches local")
        return result
    if audit_fn is not None:
        report = audit_fn()
        passed = report.get("passed", report.get("pass")) \
            if isinstance(report, dict) else report
        result["audit_passed"] = bool(passed)
        if not passed:
            result["reason"] = "local audit failed; deploy not updated"
            return result
    name = cli.ai_display_name(topic) if cli is not None and \
        hasattr(cli, "ai_display_name") else topic
    try:
        folder = _ensure_folder(cli, topic, state, folder)
    except Exception as exc:
        result["reason"] = str(exc)
        return result
    result["folder"] = str(folder)
    previous_commit = _head(folder)
    previous_version = state.get("deployed_version", "")
    # Refresh managed deploy files so /health reports the new version.
    try:
        from .deploy_online import deploy_files
        for fname, content in deploy_files(
                cli, name, topic, local["model"]).items():
            if fname in {"Dockerfile", "start.py", "render.yaml",
                         "railway.json", "fly.toml", "docker-compose.yml",
                         "DEPLOY.md", ".env.example"}:
                (folder / fname).write_text(content, encoding="utf-8")
    except Exception:
        pass  # existing deploy files still serve; version file carries it
    exported, export_reason = _export_updated_ai(
        cli, topic, folder, home=home, sleep_fn=sleep_fn)
    if not exported:
        result["reason"] = f"could not export the updated AI: {export_reason}"
        return result
    version_doc = {"format": "odin-deployed-version", "topic": topic,
                   "name": name, "version": local["version"],
                   "hash": local["hash"], "model": local["model"],
                   "build": getattr(cli, "BUILD", "") if cli else "",
                   "updated_at": _now(),
                   "note": "No secrets in this file. Health reports this "
                           "version once the redeploy is live."}
    _cl.assert_no_secrets(json.dumps(version_doc), VERSION_FILE)
    (folder / VERSION_FILE).write_text(
        json.dumps(version_doc, indent=2), encoding="utf-8")
    split = _da.split_ai_export(cli, folder) if cli is not None else \
        {"parts": []}
    result["parts"] = len(split.get("parts") or [])
    if result["parts"]:
        _git(folder, "rm", "--cached", "--ignore-unmatch", "ai.odin",
             timeout=120)
    try:
        commit, pushed = _commit_push(
            cli, folder,
            f"Update {name} to Odin version {local['version']} "
            f"(self-learn accepted)")
    except Exception as exc:
        result["reason"] = str(exc)
        return result
    result.update(commit=commit, pushed=pushed,
                  previous_commit=previous_commit,
                  previous_version=previous_version)
    if not commit:
        result.update(up_to_date=True,
                      reason="deploy folder already has this version")
        state.update(deployed_version=local["version"],
                     deployed_hash=local["hash"],
                     deployed_commit=previous_commit,
                     folder=str(folder), last_update_at=_now(),
                     last_update_result="up-to-date")
        save_state(topic, state, cli, home)
        return result
    # The push triggers Railway/Render redeploy. Poll the live health.
    url = state.get("url", "")
    health = poll_health(url, version=local["version"],
                         model=local["model"], minutes=minutes,
                         health_fn=health_fn, sleep_fn=sleep_fn) \
        if url else {"ok": True, "reason": "no URL saved; push only"}
    result["health"] = health
    result["frontend"] = verify_frontend_env(state, frontend)
    if health.get("ok") and result["frontend"].get("unchanged", True):
        state.update(deployed_version=local["version"],
                     deployed_hash=local["hash"],
                     deployed_commit=commit, folder=str(folder),
                     frontend=frontend or state.get("frontend", ""),
                     last_update_at=_now(), last_update_result="accepted")
        save_state(topic, state, cli, home)
        result["updated"] = True
        result["note"] = (f"{name} updated online to version "
                          f"{local['version']}; frontend env unchanged.")
        return result
    # Health/audit/frontend failed: revert-push so the old version
    # redeploys and keeps serving.
    result["rolled_back"] = _rollback(cli, folder, commit)
    if url and result["rolled_back"]:
        result["rollback_health"] = poll_health(
            url, version=previous_version, model=local["model"],
            minutes=min(minutes, 10), health_fn=health_fn,
            sleep_fn=sleep_fn)
    state.update(folder=str(folder), last_update_at=_now(),
                 last_update_result="rolled-back" if result["rolled_back"]
                 else "rollback-failed")
    save_state(topic, state, cli, home)
    result["reason"] = (health.get("reason") or
                        "frontend env check failed") + \
        ("; update reverted, previous version redeploying"
         if result["rolled_back"] else "; ROLLBACK PUSH FAILED - check repo")
    return result


def maybe_auto_deploy(cli, topic, home=None, force=False, **kwargs):
    """After an accepted sync: update the deployment when forced
    (--deploy) or auto-deploy is on and a deployment exists."""
    if not force and not auto_deploy_enabled(topic, cli, home):
        return {"skipped": True, "reason": "auto-deploy off"}
    if not has_deployment(topic, cli, home):
        return {"skipped": True, "reason": "no saved deployment"}
    return update_deployment(cli, topic, home=home, **kwargs)
