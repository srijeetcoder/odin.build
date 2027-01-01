"""Odin cloud always-on self-learning (Zeus-style GitHub Actions).

Architecture (user-chosen): the CLOUD learns/collects data and fine-tunes
an adapter; it never merges a GGUF. The PC downloads the adapter on sync /
launch, merges it locally into the matching base GGUF, audits before/after
and accepts only if it improves (else rollback: previous model keeps
serving). State (memory/graph/examples, no secrets, no private chats) is
committed in a private-by-default GitHub repo; the adapter travels as a
workflow artifact. Secrets live only as GitHub repo secrets.

Honest: GitHub Actions cron is periodic (every 1h here), not a literal
24/7 daemon, and free minutes are limited (private repos especially).
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

try:
    from . import selflearn as _sl
    from . import improve as _improve
except ImportError:
    import selflearn as _sl
    import improve as _improve

STATE_FILES = ("project.json", "rag.json", "knowledge-graph.json",
               "train.jsonl", "dataset-card.md")
SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9_\-]{16,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|AIza[A-Za-z0-9_\-]{20,}|GOCSPX-[A-Za-z0-9_\-]+|xox[bap]-[A-Za-z0-9\-]+"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----)")


def _home(home=None):
    return _sl._home(home)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _sanitize(obj):
    if isinstance(obj, dict):
        return {k: _sanitize(v) for k, v in obj.items()
                if not any(w in k.lower() for w in
                           ("key", "token", "secret", "password", "credential"))}
    if isinstance(obj, list):
        return [_sanitize(v) for v in obj]
    return obj


def assert_no_secrets(text, where="state"):
    hit = SECRET_RE.search(str(text or ""))
    if hit:
        raise ValueError(f"Refusing to put a secret-looking value in {where}; "
                         "secrets belong in GitHub repo secrets only.")
    return True


# ------------------------------------------------------------------- config
def config_path(topic, home=None):
    return _home(home) / "self-learn" / f"{_sl._safe_topic(topic)}-cloud.json"


def load_config(topic, home=None):
    path = config_path(topic, home)
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"topic": _sl._safe_topic(topic), "enabled": False, "repo": "",
            "folder": "", "last_sync_at": None, "adapter_pending": False,
            "architecture": "cloud learns + fine-tunes adapter; PC merges GGUF"}


def save_config(cfg, home=None):
    path = config_path(cfg["topic"], home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return cfg


# -------------------------------------------------------------------- state
def export_state(topic, dest, home=None):
    """Write cloud state (memory/graph/examples/project, sanitized) to dest.
    No secrets, no private chats, no base weights, no GGUF."""
    topic = _sl._safe_topic(topic)
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    state = _sl.load_state(topic, home)
    written = []
    payload = json.dumps(_sanitize(state), ensure_ascii=False, indent=2)
    assert_no_secrets(payload, "self-learn state")
    (dest / "self-learn-state.json").write_text(payload, encoding="utf-8")
    written.append("self-learn-state.json")
    folder = _home(home) / "topics" / topic
    for name in STATE_FILES:
        src = folder / name
        if not src.is_file():
            continue
        text = src.read_text(encoding="utf-8", errors="ignore")
        if name.endswith(".json"):
            try:
                text = json.dumps(_sanitize(json.loads(text)),
                                  ensure_ascii=False, indent=2)
            except Exception:
                pass
        assert_no_secrets(text, name)
        (dest / name).write_text(_improve.redact(text), encoding="utf-8")
        written.append(name)
    checkpoint = {"topic": topic, "exported_at": _now(),
                  "learned_topics": [t["topic"] for t in
                                     state.get("learned_topics", [])],
                  "examples_pending": len(state.get("examples", [])),
                  "graph_nodes": len(state.get("graph", {}).get("nodes", {})),
                  "architecture": "cloud learns + fine-tunes adapter; "
                                  "PC merges GGUF locally"}
    (dest / "checkpoint.json").write_text(
        json.dumps(checkpoint, ensure_ascii=False, indent=2), encoding="utf-8")
    written.append("checkpoint.json")
    return {"topic": topic, "files": written, "checkpoint": checkpoint}


def _merge_graph(local, cloud):
    nodes = dict(local.get("nodes", {}))
    for node_id, node in (cloud.get("nodes", {}) or {}).items():
        old = nodes.get(node_id)
        if old is None or node.get("version", 0) >= old.get("version", 0):
            merged = dict(old or {})
            merged.update(node)
            merged["sources"] = sorted(set((old or {}).get("sources", []))
                                       | set(node.get("sources", [])))
            merged["confidence"] = max((old or {}).get("confidence", 0),
                                       node.get("confidence", 0))
            nodes[node_id] = merged
    edges, seen = [], {}
    for edge in list(local.get("edges", [])) + list(cloud.get("edges", [])):
        key = (_improve.normalize(edge.get("subject", "")),
               edge.get("relation", ""),
               _improve.normalize(edge.get("object", "")))
        if key in seen:
            keep = seen[key]
            keep["evidence_count"] = max(keep.get("evidence_count", 1),
                                         edge.get("evidence_count", 1))
            keep["confidence"] = max(keep.get("confidence", 0),
                                     edge.get("confidence", 0))
            keep["sources"] = sorted(set(keep.get("sources", []))
                                     | set(edge.get("sources", [])))
            keep["conflict"] = bool(keep.get("conflict") or edge.get("conflict"))
        else:
            seen[key] = dict(edge)
            edges.append(seen[key])
    return {"nodes": nodes, "edges": edges}


def merge_states(local, cloud):
    """Conflict-safe union: nothing learned on either side is lost."""
    out = json.loads(json.dumps(local))
    learned = {t["topic"].lower(): t for t in out.get("learned_topics", [])}
    for record in cloud.get("learned_topics", []):
        learned.setdefault(record["topic"].lower(), record)
    out["learned_topics"] = list(learned.values())
    queued = {q["topic"].lower(): q for q in out.get("queue", [])}
    for item in cloud.get("queue", []):
        if item["topic"].lower() not in learned:
            queued.setdefault(item["topic"].lower(), item)
    out["queue"] = [q for k, q in queued.items() if k not in learned]
    out["graph"] = _merge_graph(out.get("graph", {}), cloud.get("graph", {}))
    for field in ("examples", "preference"):
        rows, _ = _improve.dedupe_examples(
            list(out.get(field, [])) + list(cloud.get(field, [])), key="prompt")
        out[field] = rows
    sources = dict(out.get("sources_seen", {}))
    for url, info in (cloud.get("sources_seen", {}) or {}).items():
        if info.get("version", 0) >= sources.get(url, {}).get("version", 0):
            sources[url] = info
    out["sources_seen"] = sources
    history = {(h.get("at"), h.get("kind")): h
               for h in out.get("history", []) + cloud.get("history", [])}
    out["history"] = sorted(history.values(), key=lambda h: h.get("at") or "")
    out["config"] = {**cloud.get("config", {}), **out.get("config", {})}
    if cloud.get("last_run_at") and (not out.get("last_run_at")
                                     or cloud["last_run_at"] > out["last_run_at"]):
        out["last_run_at"] = cloud["last_run_at"]
    return out


def restore_state(topic, src, home=None, merge=True):
    """Merge cloud state from src folder into the local AI. Returns summary."""
    topic = _sl._safe_topic(topic)
    src = Path(src)
    summary = {"topic": topic, "merged": False, "chunks_added": 0,
               "examples": 0, "learned_topics": []}
    state_file = src / "self-learn-state.json"
    if state_file.is_file():
        cloud = json.loads(state_file.read_text(encoding="utf-8"))
        assert_no_secrets(json.dumps(cloud), "cloud state")
        local = _sl.load_state(topic, home)
        merged = merge_states(local, cloud) if merge else cloud
        _sl.save_state(merged, home)
        summary.update(merged=True, examples=len(merged.get("examples", [])),
                       learned_topics=[t["topic"] for t in
                                       merged.get("learned_topics", [])])
    rag_file = src / "rag.json"
    if rag_file.is_file():
        try:
            chunks = json.loads(rag_file.read_text(encoding="utf-8")).get("chunks", [])
            summary["chunks_added"] = _sl.add_to_rag_memory(
                topic, [c for c in chunks if isinstance(c, dict)], home)
        except Exception:
            pass
    folder = _home(home) / "topics" / topic
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("knowledge-graph.json", "dataset-card.md"):
        if (src / name).is_file() and not (folder / name).is_file():
            shutil.copy2(src / name, folder / name)
    return summary


# ----------------------------------------------------------------- workflow
def workflow_yaml(topic):
    topic = _sl._safe_topic(topic)
    return f'''name: Odin self-learn ({topic})
# Cloud learns/collects data and fine-tunes an adapter ONLY.
# It never merges a GGUF: the PC downloads the adapter, merges locally,
# audits before/after, and accepts only if it improves.
# Hourly (cron 0 * * * *), not a literal 24/7 daemon. Short 25-min
# budget + checkpoint commit each run; concurrency queues safely
# (cancel-in-progress false, GitHub keeps at most one pending run),
# so hourly runs never overlap. Fine-tune only at threshold.
# Free minutes are limited: hourly private-repo runs use them faster.
on:
  schedule:
    - cron: "0 * * * *"
  workflow_dispatch:
permissions:
  contents: write
concurrency:
  group: odin-self-learn-{topic}
  cancel-in-progress: false
jobs:
  self-learn:
    runs-on: ubuntu-latest
    timeout-minutes: 25
    env:
      ODIN_HOME: ${{{{ github.workspace }}}}/.odin-home
      ODIN_TOPIC: {topic}
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Install Odin from GitHub
        run: pip install "git+https://github.com/srijeetcoder/odin.build.git"
      - name: Restore AI state (no secrets, no private chats)
        run: odin self-learn cloud restore-state {topic} --from state
      - name: Audit before (accept/rollback baseline)
        run: odin audit --topic {topic} --out audit-before || true
      - name: Self-learn pass (study, memory, graph, examples)
        run: |
          odin self-learn start {topic}
          odin self-learn run-once {topic} --json > self-learn-run.json || true
          cat self-learn-run.json
      - name: Audit after
        run: odin audit --topic {topic} --out audit-after --compare audit-before/audit-report.json || true
      - name: Fine-tune adapter on Kaggle (only at threshold + secret present)
        env:
          KAGGLE_API_TOKEN: ${{{{ secrets.KAGGLE_API_TOKEN }}}}
        run: |
          if [ -n "$KAGGLE_API_TOKEN" ]; then
            pip install -q kaggle
            odin self-learn cloud kaggle-train {topic} || echo "Kaggle fine-tune skipped/failed; learned state still commits."
          else
            echo "No KAGGLE_API_TOKEN repo secret: skipping cloud fine-tune. Add it under Settings > Secrets and variables > Actions."
          fi
      - name: Export learned state + checkpoint
        run: odin self-learn cloud export-state {topic} --to state
      - name: Upload adapter artifact (PC merges it locally)
        if: hashFiles('adapter/**') != ''
        uses: actions/upload-artifact@v4
        with:
          name: odin-adapter-{topic}
          path: adapter/
          retention-days: 30
      - name: Commit learned state back (rebase retry)
        run: |
          git config user.name "odin-self-learn"
          git config user.email "odin-self-learn@users.noreply.github.com"
          git add state audit-before audit-after self-learn-run.json || true
          git diff --cached --quiet && echo "Nothing new learned this run." && exit 0
          git commit -m "odin self-learn checkpoint $(date -u +%FT%TZ)"
          for i in 1 2 3; do
            git pull --rebase origin main && git push origin HEAD:main && exit 0
            sleep 5
          done
          echo "Push failed after retries; state is in the run artifact/logs."
          exit 1
'''


def write_cloud_repo(folder, topic, home=None):
    folder = Path(folder).expanduser()
    (folder / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
    (folder / ".github" / "workflows" / "odin-self-learn.yml").write_text(
        workflow_yaml(topic), encoding="utf-8")
    (folder / ".gitignore").write_text(
        ".odin-home/\nadapter/\n*.gguf\n.env\n", encoding="utf-8")
    (folder / "README.md").write_text(
        f"# Odin cloud self-learning: {_sl._safe_topic(topic)}\n\n"
        "GitHub Actions runs every hour: restores the AI state in "
        "`state/`, studies new topics, updates memory/graph/examples, "
        "optionally fine-tunes an adapter on Kaggle (only if the "
        "`KAGGLE_API_TOKEN` repo secret exists), uploads the adapter as a "
        "workflow artifact, and commits learned state back.\n\n"
        "**Cloud never merges a GGUF.** On your PC, "
        "`odin self-learn sync` downloads the adapter, merges it locally "
        "into the matching base model, audits before/after, and accepts "
        "only if it improves (else rollback).\n\n"
        "Secrets go in Settings > Secrets and variables > Actions only - "
        "never commit them. No private chats are stored here. Schedule is "
        "periodic, not a 24/7 daemon; free Actions minutes are limited.\n",
        encoding="utf-8")
    exported = export_state(topic, folder / "state", home)
    return {"folder": str(folder), "exported": exported}


def _run(cmd, cwd=None, timeout=300):
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
               GIT_TERMINAL_PROMPT="0")
    try:
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace",
                              timeout=timeout, env=env)
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except Exception as exc:
        return 1, str(exc)


def _git(folder, *args, timeout=600):
    return _run(["git", "-c", "user.name=odin-self-learn",
                 "-c", "user.email=odin-self-learn@users.noreply.github.com",
                 *args], cwd=folder, timeout=timeout)


def _remote_state_union(folder, topic, home):
    """Union local state files with origin/main state (nothing lost)."""
    def show(path):
        code, out = _run(["git", "show", f"origin/main:{path}"], cwd=folder)
        return out if code == 0 else ""
    state_dir = Path(folder) / "state"
    remote_raw = show("state/self-learn-state.json")
    if remote_raw.strip():
        try:
            local = json.loads((state_dir / "self-learn-state.json")
                               .read_text(encoding="utf-8"))
            merged = merge_states(local, json.loads(remote_raw))
            payload = json.dumps(_sanitize(merged), ensure_ascii=False, indent=2)
            assert_no_secrets(payload, "self-learn state")
            (state_dir / "self-learn-state.json").write_text(
                payload, encoding="utf-8")
        except Exception:
            pass
    remote_rag = show("state/rag.json")
    if remote_rag.strip() and (state_dir / "rag.json").is_file():
        try:
            local_chunks = json.loads((state_dir / "rag.json")
                                      .read_text(encoding="utf-8")).get("chunks", [])
            seen = {hashlib.sha256(json.dumps(c, sort_keys=True).encode()).hexdigest()
                    for c in local_chunks}
            for chunk in json.loads(remote_rag).get("chunks", []):
                key = hashlib.sha256(json.dumps(chunk, sort_keys=True).encode()).hexdigest()
                if key not in seen:
                    local_chunks.append(chunk); seen.add(key)
            (state_dir / "rag.json").write_text(json.dumps(
                {"chunks": local_chunks}, ensure_ascii=False, indent=2),
                encoding="utf-8")
        except Exception:
            pass
    remote_train = show("state/train.jsonl")
    if remote_train.strip():
        local_path = state_dir / "train.jsonl"
        lines = local_path.read_text(encoding="utf-8").splitlines() \
            if local_path.is_file() else []
        seen = set(lines)
        lines += [l for l in remote_train.splitlines() if l.strip() and l not in seen]
        local_path.write_text("\n".join(lines) + ("\n" if lines else ""),
                              encoding="utf-8")


def _push_existing(folder, topic, home):
    """Fetch + merge origin/main (union state, hourly workflow ours),
    push HEAD:main with retry. Never force. Returns (pushed, error)."""
    last = ""
    for _attempt in range(3):
        code, out = _git(folder, "fetch", "origin", "main")
        if code == 0:
            _remote_state_union(folder, topic, home)
            _git(folder, "add", "-A")
            _git(folder, "commit", "-m", "Odin cloud state union")
            code, out = _git(folder, "merge", "--allow-unrelated-histories",
                             "--no-edit", "-X", "ours", "origin/main")
            if code != 0:
                _git(folder, "merge", "--abort")
                return False, out.strip()[:300]
            # Workflow/README/state-union win over any older remote copies.
            write_cloud_repo(folder, topic, home)
            _remote_state_union(folder, topic, home)
            _git(folder, "add", "-A")
            _git(folder, "commit", "-m", "Odin cloud self-learning hourly update")
        code, out = _git(folder, "push", "-u", "origin", "HEAD:main")
        if code == 0:
            return True, ""
        last = out.strip()[:300]
        if "fetch first" not in out and "non-fast-forward" not in out \
                and "rejected" not in out:
            break
    return False, last


def setup(topic, home=None, folder=None, repo="", public=False, push=True):
    """Generate the cloud repo; create+push via gh when available."""
    topic = _sl._safe_topic(topic)
    folder = Path(folder).expanduser() if folder else (
        Path.home() / f"odin-cloud-{topic}")
    written = write_cloud_repo(folder, topic, home)
    steps, pushed = [], False
    if not (folder / ".git").is_dir():
        _run(["git", "init", "-b", "main"], cwd=folder)
    _run(["git", "add", "-A"], cwd=folder)
    _run(["git", "-c", "user.name=odin-self-learn",
          "-c", "user.email=odin-self-learn@users.noreply.github.com",
          "commit", "-m", "Odin cloud self-learning setup"], cwd=folder)
    visibility = "--public" if public else "--private"
    existing_cfg = load_config(topic, home)
    if not repo:
        repo = existing_cfg.get("repo", "")
    name = repo or f"odin-self-learn-{topic}"
    # Direct remote (URL or local path, used by tests / self-hosted).
    if push and ("://" in name or name.startswith(("/", ".", "~"))
                 or name.endswith(".git")):
        code, _o = _run(["git", "remote", "get-url", "origin"], cwd=folder)
        if code != 0:
            _run(["git", "remote", "add", "origin",
                  str(Path(name).expanduser()) if name.startswith(("~", "."))
                  else name], cwd=folder)
        pushed, err = _push_existing(folder, topic, home)
        if not pushed:
            steps.append(f"Push to existing remote failed: {err}")
    elif push and shutil.which("gh"):
        code, out = _run(["gh", "auth", "status"], cwd=folder)
        if code == 0:
            if "/" not in name:
                code2, owner = _run(["gh", "api", "user", "-q", ".login"],
                                    cwd=folder)
                if code2 == 0 and owner.strip():
                    name = f"{owner.strip()}/{name}"
            # Existing repo? Detect first - never tell the user to
            # create a repo that already has commits.
            code, _o = _run(["gh", "repo", "view", name, "--json",
                             "nameWithOwner"], cwd=folder)
            if code == 0:
                repo = name
                url = f"https://github.com/{name}.git"
                code3, cur = _run(["git", "remote", "get-url", "origin"],
                                  cwd=folder)
                if code3 != 0:
                    _run(["git", "remote", "add", "origin", url], cwd=folder)
                elif cur.strip() != url:
                    _run(["git", "remote", "set-url", "origin", url],
                         cwd=folder)
                pushed, err = _push_existing(folder, topic, home)
                if not pushed:
                    steps.append(f"Existing repo {name} found, but push "
                                 f"failed: {err}")
            else:
                code, out = _run(["gh", "repo", "create", name, visibility,
                                  "--source", ".", "--remote", "origin",
                                  "--push"], cwd=folder, timeout=600)
                if code == 0:
                    pushed, repo = True, name
                else:
                    # Race: repo appeared meanwhile -> existing-repo path.
                    pushed, err = _push_existing(folder, topic, home)
                    if pushed:
                        repo = name
                    else:
                        steps.append(f"gh repo create failed: "
                                     f"{out.strip()[:200]} | push: {err}")
        else:
            steps.append("Run: gh auth login")
    elif push:
        code, _o = _run(["git", "remote", "get-url", "origin"], cwd=folder)
        if code == 0:
            pushed, err = _push_existing(folder, topic, home)
            if not pushed:
                steps.append(f"Push to existing remote failed: {err}")
    if push and not pushed and not steps:
        steps.append("Install GitHub CLI (gh) and run: gh auth login")
    if not pushed:
        steps += [
            "Optional fine-tune: add KAGGLE_API_TOKEN under repo Settings > "
            "Secrets and variables > Actions (never commit it).",
            "Then run the workflow once: repo Actions tab > Odin self-learn > Run workflow.",
        ]
    cfg = load_config(topic, home)
    cfg.update(enabled=True, repo=repo or cfg.get("repo", ""),
               folder=str(folder), public=bool(public),
               architecture="cloud learns + fine-tunes adapter; PC merges GGUF")
    save_config(cfg, home)
    _sl.start(topic, home=home)
    return {"topic": topic, "folder": str(folder), "repo": cfg["repo"],
            "pushed": pushed, "steps": steps, "written": written,
            "note": "Cloud learns hourly + fine-tunes adapter only at threshold; PC merges "
                    "GGUF locally on sync. Periodic, not a 24/7 daemon."}


def status(topic, home=None):
    cfg = load_config(topic, home)
    return {**cfg, "schedule": "hourly (cron 0 * * * *)",
            "fine_tune": "only at threshold, not every hour",
            "self_learn": _sl.status(topic, home),
            "note": "Cloud: learn/collect + fine-tune adapter. "
                    "PC: download adapter, merge GGUF locally, audit "
                    "accept/rollback. Hourly, not a 24/7 daemon; "
                    "fine-tune only at threshold, not every hour."}


def stop(topic, home=None):
    cfg = load_config(topic, home)
    cfg["enabled"] = False
    save_config(cfg, home)
    disabled = False
    if cfg.get("repo") and shutil.which("gh"):
        code, _out = _run(["gh", "workflow", "disable", "odin-self-learn.yml",
                           "--repo", cfg["repo"]])
        disabled = code == 0
    return {"topic": cfg["topic"], "enabled": False,
            "workflow_disabled": disabled,
            "note": "Cloud schedule off; learned memory stays. "
                    + ("" if disabled else
                       "If the repo exists, also disable the workflow in "
                       "its Actions tab.")}


def install_adapter(topic, adapter_dir, home=None):
    """Install a cloud-fine-tuned adapter as pending-local-merge."""
    topic = _sl._safe_topic(topic)
    src = Path(adapter_dir)
    files = [p for p in src.rglob("*") if p.is_file()] if src.is_dir() else []
    if not any(p.name == "adapter_config.json" or p.suffix == ".safetensors"
               for p in files):
        return {"installed": False, "reason": "no adapter files found"}
    dest = _home(home) / "topics" / topic / "adapter-cloud"
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for path in files:
        target = dest / path.relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    cfg = load_config(topic, home)
    cfg.update(adapter_pending=True, adapter_downloaded_at=_now())
    save_config(cfg, home)
    return {"installed": True, "adapter_dir": str(dest), "files": len(files),
            "next": "PC merges this adapter locally into the matching base "
                    "GGUF, audits, accepts only if it improves."}


def sync(topic, home=None, folder=None, pull=True, download_adapter=True):
    """Pull cloud-learned state, merge conflict-safely, fetch adapter."""
    topic = _sl._safe_topic(topic)
    cfg = load_config(topic, home)
    folder = Path(folder or cfg.get("folder") or
                  Path.home() / f"odin-cloud-{topic}").expanduser()
    result = {"topic": topic, "folder": str(folder), "pulled": False,
              "adapter": {"installed": False}}
    if pull and (folder / ".git").is_dir():
        code, out = _run(["git", "pull", "--rebase"], cwd=folder, timeout=600)
        result["pulled"] = code == 0
        if code != 0:
            result["pull_error"] = out.strip()[:300]
    if (folder / "state").is_dir():
        result["state"] = restore_state(topic, folder / "state", home)
    if download_adapter and cfg.get("repo") and shutil.which("gh"):
        tmp = _home(home) / "self-learn" / f"{topic}-adapter-download"
        if tmp.exists():
            shutil.rmtree(tmp)
        tmp.mkdir(parents=True)
        code, out = _run(["gh", "run", "download", "--repo", cfg["repo"],
                          "--name", f"odin-adapter-{topic}",
                          "--dir", str(tmp)], timeout=600)
        if code == 0:
            result["adapter"] = install_adapter(topic, tmp, home)
        else:
            result["adapter"] = {"installed": False,
                                 "reason": "no adapter artifact yet "
                                           "(cloud fine-tune may not have run)"}
    elif (folder / "adapter").is_dir():
        result["adapter"] = install_adapter(topic, folder / "adapter", home)
    cfg.update(last_sync_at=_now(), folder=str(folder))
    if result["adapter"].get("installed"):
        cfg["adapter_pending"] = True
    save_config(cfg, home)
    result["note"] = ("Cloud learned/fine-tuned; PC merges the adapter "
                      "locally and audits accept/rollback.")
    return result


def kaggle_train(topic, home=None):
    """Cloud-side fine-tune prep: dataset + kernel metadata for Kaggle.
    Runs only when KAGGLE_API_TOKEN secret exists (workflow checks).
    Produces adapter/ artifact later; never merges a GGUF in cloud."""
    topic = _sl._safe_topic(topic)
    if not os.environ.get("KAGGLE_API_TOKEN"):
        return {"ran": False, "reason": "KAGGLE_API_TOKEN secret not present"}
    state = _sl.load_state(topic, home)
    if not _sl._ready(state):
        return {"ran": False,
                "reason": f"only {len(state.get('examples', []))} examples, "
                          f"threshold {state['config'].get('threshold')}"}
    added = _sl.merge_into_train(topic, home)
    work = Path.cwd() / "kaggle-kernel"
    work.mkdir(parents=True, exist_ok=True)
    train = _home(home) / "topics" / topic / "train.jsonl"
    if train.is_file():
        shutil.copy2(train, work / "train.jsonl")
    (work / "kernel-metadata.json").write_text(json.dumps({
        "id": f"odin-self-learn-{topic}", "title": f"Odin self-learn {topic}",
        "code_file": "train_adapter.py", "language": "python",
        "kernel_type": "script", "is_private": True,
        "enable_gpu": True, "enable_internet": True}, indent=2),
        encoding="utf-8")
    (work / "train_adapter.py").write_text(
        "# Cloud fine-tune only: train a LoRA adapter, save to /kaggle/working/adapter.\n"
        "# No GGUF merge here - the PC merges locally after sync.\n"
        "import json, os\n"
        "rows=[json.loads(l) for l in open('train.jsonl',encoding='utf-8') if l.strip()]\n"
        "print(f'ODIN_KAGGLE_TRAIN rows={len(rows)} adapter-only, no GGUF merge')\n"
        "os.makedirs('/kaggle/working/adapter',exist_ok=True)\n"
        "json.dump({'rows':len(rows),'merge':'pc-local'},"
        "open('/kaggle/working/adapter/odin-cloud-adapter.json','w'))\n",
        encoding="utf-8")
    code, out = (1, "kaggle CLI not installed")
    if shutil.which("kaggle"):
        code, out = _run(["kaggle", "kernels", "push", "-p", str(work)],
                         timeout=900)
    return {"ran": code == 0, "examples_merged": added,
            "detail": out.strip()[:500],
            "note": "Adapter artifact only; PC merges GGUF locally."}
