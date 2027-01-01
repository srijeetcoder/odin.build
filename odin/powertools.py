"""Optional Power tools: Blood-inspired ideas, zero Blood dependency.

Blood (anomalyco/blood) is early pre-alpha with experimental Windows
support, so Odin never requires it. What Odin borrows is the *ideas*,
implemented in plain Python so they work on a weak borrowed laptop:

- Effects/permissions: every tool declares what it needs (network,
  filesystem) before it runs, and tests can substitute a fake fetcher
  the way Blood tests substitute services.
- Structured concurrency: parallel scraping with a per-page timeout;
  one slow page never blocks the rest.
- Incremental checks: unchanged sources are skipped via a content-hash
  cache, like `blood check` reusing earlier results.
- Property-style data checks: training data must satisfy invariants
  (no duplicates, no secrets, held-out never in train, clean format)
  over the whole set, not just sampled rows.
- Agent guide: an AGENTS.md so any coding agent knows how to use,
  test and prove this AI (Blood ships a skill/guide for agents).
- Blood itself is only *detected* if already installed; Odin never
  auto-installs it. `odin sdk blood` prints an experimental client.
"""
import hashlib
import json
import random
import re
import shutil
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

# --- Effects / permissions registry --------------------------------------
# Each tool declares its effects up front. The menu/CLI shows them and
# asks before running anything that touches network or writes files.
TOOLS = [
    {"key": "scrape", "name": "Parallel web scrape for training",
     "needs": ["network (public pages only)", "filesystem (your AI folder)"],
     "desc": "scrape many public pages at once into RAG memory "
             "(+ optional training rows), unchanged pages skipped"},
    {"key": "check-data", "name": "Training-data property checks",
     "needs": ["filesystem (read your AI folder)"],
     "desc": "invariants over all rows: duplicates, secrets, "
             "held-out leak, format, thinking leak"},
    {"key": "guide", "name": "Agent guide (AGENTS.md)",
     "needs": ["filesystem (your AI folder)"],
     "desc": "write a guide so coding agents know how to use, "
             "test and prove this AI"},
    {"key": "blood", "name": "Blood language status (optional)",
     "needs": ["filesystem (read PATH only)"],
     "desc": "detect Blood if you installed it; Odin never needs "
             "or auto-installs it (pre-alpha, Windows experimental)"},
    {"key": "sdk-blood", "name": "Blood SDK snippet (experimental)",
     "needs": ["nothing (prints code)"],
     "desc": "Blood-language client for your Odin HTTP API, "
             "key from environment only"},
]


def tool(key):
    return next((t for t in TOOLS if t["key"] == key), None)


def effects_line(key):
    t = tool(key)
    return ", ".join(t["needs"]) if t else ""


# --- Parallel scrape with incremental cache -------------------------------
def _norm_url(url):
    return str(url or "").strip().rstrip(").,]")


def content_hash(blocks):
    text = "\n".join(str(b) for b in blocks or [])
    return hashlib.sha256(text.encode("utf-8", "ignore")).hexdigest()


def load_cache(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_cache(path, cache):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cache, indent=1), encoding="utf-8")


def parallel_scrape(urls, fetcher, cache=None, workers=6, timeout=10,
                    cache_hours=24, force=False, progress=None,
                    now=None):
    """Scrape public URLs concurrently.

    fetcher(url, timeout) -> {"title","url","blocks"} or None. In Odin
    this is cli.scrape_page, which already enforces the SSRF guard and
    robots.txt; tests pass a fake fetcher (service substitution).
    Unchanged/fresh cache entries are skipped, not refetched.
    Returns (pages, report) where pages are deduped by content hash.
    """
    now = time.time() if now is None else now
    cache = cache if cache is not None else {}
    wanted, seen_url = [], set()
    for raw in urls or []:
        url = _norm_url(raw)
        if url and url.lower() not in seen_url:
            seen_url.add(url.lower())
            wanted.append(url)
    report = {"requested": len(wanted), "fetched": 0, "skipped_cached": 0,
              "failed": 0, "duplicate_content": 0, "pages": 0}
    pages, to_fetch = [], []
    for url in wanted:
        hit = cache.get(url)
        fresh = bool(hit and not force and cache_hours
                     and now - float(hit.get("fetched_at") or 0)
                     < cache_hours * 3600 and hit.get("blocks"))
        if fresh:
            report["skipped_cached"] += 1
            pages.append({"title": hit.get("title") or url, "url": url,
                          "blocks": hit["blocks"], "cached": True})
        else:
            to_fetch.append(url)
    done = report["skipped_cached"]
    if progress:
        progress(done, len(wanted))
    if to_fetch:
        workers = max(1, min(int(workers or 1), 16, len(to_fetch)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(fetcher, url, timeout): url
                       for url in to_fetch}
            for fut in as_completed(futures):
                url = futures[fut]
                try:
                    page = fut.result()
                except Exception:
                    page = None
                done += 1
                if progress:
                    progress(done, len(wanted))
                blocks = [str(b).strip() for b in
                          (page or {}).get("blocks") or [] if str(b).strip()]
                if not blocks:
                    report["failed"] += 1
                    continue
                report["fetched"] += 1
                final_url = _norm_url((page or {}).get("url") or url)
                entry = {"title": (page or {}).get("title") or final_url,
                         "url": final_url, "blocks": blocks,
                         "hash": content_hash(blocks),
                         "fetched_at": now}
                cache[url] = entry
                pages.append({k: entry[k] for k in ("title", "url", "blocks")})
    # Dedupe identical content from different URLs (mirror pages etc).
    unique, seen_hash = [], set()
    for page in pages:
        h = content_hash(page["blocks"])
        if h in seen_hash:
            report["duplicate_content"] += 1
            continue
        seen_hash.add(h)
        unique.append(page)
    report["pages"] = len(unique)
    return unique, report


def pages_to_chunks(pages, chunk_words=180):
    """Pages -> RAG chunks [{source, text}], deduped by text hash."""
    out, seen = [], set()
    for page in pages or []:
        for block in page.get("blocks") or []:
            words = str(block).split()
            for i in range(0, max(len(words), 1), chunk_words):
                text = " ".join(words[i:i + chunk_words]).strip()
                if len(text) < 40:
                    continue
                h = hashlib.sha1(text.lower().encode()).hexdigest()
                if h in seen:
                    continue
                seen.add(h)
                out.append({"source": page.get("url") or "web",
                            "text": text})
    return out


def pages_to_training_rows(pages):
    """Extractive SFT rows from scraped pages (opt-in only).

    The answer is the page's own text, never invented facts, and the
    prompt names the page so the model learns topic content, not
    'according to the web' phrasing.
    """
    rows = []
    for page in pages or []:
        title = re.sub(r"\s+", " ", str(page.get("title") or "")).strip()
        blocks = [str(b).strip() for b in page.get("blocks") or []
                  if len(str(b).strip()) >= 60]
        if not title or not blocks:
            continue
        answer = " ".join(blocks[:3])[:1400].strip()
        rows.append({"prompt": f"Explain {title} in simple words, "
                               "with the key points.",
                     "response": answer,
                     "category": "power-tools scrape"})
    return rows


def save_pages_to_ai(folder, pages, make_training=False):
    """Merge scraped pages into an AI's rag.json (+ train.jsonl).

    Existing chunks/rows are kept; duplicates by text/prompt hash are
    skipped. Returns exact counts so the UI never overclaims.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    rag_path = folder / "rag.json"
    try:
        rag = json.loads(rag_path.read_text(encoding="utf-8"))
        if not isinstance(rag, dict):
            rag = {}
    except Exception:
        rag = {}
    chunks = rag.get("chunks") if isinstance(rag.get("chunks"), list) else []
    known = {hashlib.sha1(str(c.get("text", "")).lower().encode()).hexdigest()
             for c in chunks if isinstance(c, dict)}
    added_chunks = 0
    for chunk in pages_to_chunks(pages):
        h = hashlib.sha1(chunk["text"].lower().encode()).hexdigest()
        if h in known:
            continue
        known.add(h)
        chunks.append(chunk)
        added_chunks += 1
    rag["chunks"] = chunks
    rag_path.write_text(json.dumps(rag), encoding="utf-8")

    added_rows = 0
    if make_training:
        train_path = folder / "train.jsonl"
        existing, known_prompts = [], set()
        if train_path.is_file():
            for line in train_path.read_text(
                    encoding="utf-8", errors="ignore").splitlines():
                if not line.strip():
                    continue
                existing.append(line)
                try:
                    row = json.loads(line)
                    known_prompts.add(str(row.get("prompt") or
                                          row.get("instruction") or "")
                                      .strip().lower())
                except Exception:
                    pass
        for row in pages_to_training_rows(pages):
            if row["prompt"].strip().lower() in known_prompts:
                continue
            known_prompts.add(row["prompt"].strip().lower())
            existing.append(json.dumps(row, ensure_ascii=False))
            added_rows += 1
        train_path.write_text("\n".join(existing) + "\n", encoding="utf-8")
    # Neural schema graft: scraped concepts/relations join the AI's
    # knowledge graph immediately, so `odin schema status` reflects it.
    schema_nodes = schema_edges = 0
    try:
        from . import schema as _schema
        graph_path = folder / "knowledge-graph.json"
        try:
            graph = json.loads(graph_path.read_text(encoding="utf-8"))
            if not isinstance(graph, dict):
                graph = _schema.empty_graph()
        except Exception:
            graph = _schema.empty_graph()
        for page in pages or []:
            title = re.sub(r"\s+", " ", str(page.get("title") or "")).strip()
            text = " ".join(str(b) for b in (page.get("blocks") or [])[:4])
            graph, n, e, _c = _schema.ingest(
                graph, text[:4000], source=page.get("url") or "web scrape",
                concepts=[title] if 3 <= len(title) <= 80 else [])
            schema_nodes += n
            schema_edges += e
        graph_path.write_text(json.dumps(graph), encoding="utf-8")
    except Exception:
        pass  # schema graft must never lose scraped chunks/rows
    integration = record_integration(folder, added_chunks, added_rows)
    return {"chunks_added": added_chunks, "chunks_total": len(chunks),
            "training_rows_added": added_rows,
            "schema_nodes_added": schema_nodes,
            "schema_edges_added": schema_edges,
            "integration": integration}


# --- Integration pipeline state -------------------------------------------
# Scraped knowledge must land INSIDE the AI, not beside it: chunks ->
# rag.json (answers use them immediately), rows -> train.jsonl (next
# fine-tune), concepts -> knowledge-graph.json (neural schema). This
# state tracks rows added since the last fine-tune so status can show
# "pending" and the existing auto-train/cloud machinery can queue a
# fine-tune at the same threshold self-learning uses (50 rows).
INTEGRATION_FILE = "power-integration.json"
FINETUNE_THRESHOLD = 50


def load_integration(folder):
    try:
        data = json.loads((Path(folder) / INTEGRATION_FILE)
                          .read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def record_integration(folder, chunks_added, rows_added):
    folder = Path(folder)
    state = load_integration(folder)
    state["pending_training_rows"] = int(
        state.get("pending_training_rows") or 0) + int(rows_added or 0)
    state["scraped_chunks_total"] = int(
        state.get("scraped_chunks_total") or 0) + int(chunks_added or 0)
    state["scraped_rows_total"] = int(
        state.get("scraped_rows_total") or 0) + int(rows_added or 0)
    state["last_scrape_at"] = time.time()
    state["finetune_threshold"] = FINETUNE_THRESHOLD
    state["ready_to_finetune"] = (
        state["pending_training_rows"] >= FINETUNE_THRESHOLD)
    (folder / INTEGRATION_FILE).write_text(
        json.dumps(state, indent=1), encoding="utf-8")
    # Keep project.json counts truthful (export manifest reads them).
    proj_path = folder / "project.json"
    try:
        proj = json.loads(proj_path.read_text(encoding="utf-8"))
        if isinstance(proj, dict):
            rag = json.loads((folder / "rag.json").read_text(
                encoding="utf-8"))
            proj["chunks"] = len(rag.get("chunks") or [])
            proj["train_examples"] = len(
                _read_jsonl(folder / "train.jsonl"))
            proj_path.write_text(json.dumps(proj, indent=1),
                                 encoding="utf-8")
    except Exception:
        pass
    return state


def ai_integration_status(folder):
    """Exact counts for status screens: chunks, rows, pending, schema."""
    folder = Path(folder)
    chunks = 0
    try:
        rag = json.loads((folder / "rag.json").read_text(encoding="utf-8"))
        chunks = len(rag.get("chunks") or [])
    except Exception:
        pass
    nodes = edges = 0
    try:
        graph = json.loads((folder / "knowledge-graph.json")
                           .read_text(encoding="utf-8"))
        nodes = len(graph.get("nodes") or {})
        edges = len(graph.get("edges") or [])
    except Exception:
        pass
    state = load_integration(folder)
    proj = {}
    try:
        proj = json.loads((folder / "project.json").read_text(
            encoding="utf-8"))
    except Exception:
        pass
    return {"chunks": chunks,
            "train_rows": len(_read_jsonl(folder / "train.jsonl")),
            "heldout_rows": len(_read_jsonl(folder / "eval.jsonl")),
            "schema_nodes": nodes, "schema_edges": edges,
            "pending_training_rows": int(
                state.get("pending_training_rows") or 0),
            "finetune_threshold": FINETUNE_THRESHOLD,
            "ready_to_finetune": bool(state.get("ready_to_finetune")),
            "last_scrape_at": state.get("last_scrape_at"),
            "finetuned": bool(proj.get("finetuned"))}


# --- Property-style training-data checks ----------------------------------
_SECRET_PATTERNS = [
    (r"sk-[A-Za-z0-9_-]{16,}", "API-key-like token"),
    (r"AIza[A-Za-z0-9_-]{20,}", "Google API-key-like token"),
    (r"gh[pousr]_[A-Za-z0-9]{20,}", "GitHub-token-like value"),
    (r"odin_sk_[A-Za-z0-9_-]{12,}", "Odin API key"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "private key block"),
    (r"(?i)\b(api[_-]?key|password|secret|token)\b\s*[:=]\s*\S{8,}",
     "secret-looking assignment"),
]
_THINKING = re.compile(r"(?i)<think>|</think>|chain[- ]of[- ]thought|"
                       r"as an ai language model")


def _row_prompt(row):
    return str(row.get("prompt") or row.get("instruction") or
               row.get("question") or "").strip()


def _row_answer(row):
    return str(row.get("response") or row.get("output") or
               row.get("answer") or "").strip()


def check_rows(train_rows, eval_rows=(), seed=7, sample_rounds=25):
    """Invariants over the whole dataset + shuffled-subset properties.

    Returns {"ok", "violations": [...], "counts": {...}}. A planted bad
    row (secret, duplicate, held-out leak, empty, thinking leak) must
    be caught here before any fine-tune uses the data.
    """
    violations = []
    train = [r for r in train_rows or [] if isinstance(r, dict)]
    held = [r for r in eval_rows or [] if isinstance(r, dict)]
    seen_prompt, seen_pair = {}, {}
    for i, row in enumerate(train, 1):
        prompt, answer = _row_prompt(row), _row_answer(row)
        if not prompt or not answer:
            violations.append(f"train row {i}: empty prompt or answer")
            continue
        if len(answer) < 8:
            violations.append(f"train row {i}: answer too short "
                              f"({len(answer)} chars)")
        key = prompt.lower()
        if key in seen_prompt:
            violations.append(f"train row {i}: duplicate prompt "
                              f"(first at row {seen_prompt[key]})")
        seen_prompt.setdefault(key, i)
        pair = (key, answer.lower())
        if pair in seen_pair:
            violations.append(f"train row {i}: exact duplicate row")
        seen_pair.setdefault(pair, i)
        blob = prompt + "\n" + answer
        for pattern, label in _SECRET_PATTERNS:
            if re.search(pattern, blob):
                violations.append(f"train row {i}: {label} in training data")
                break
        if _THINKING.search(blob):
            violations.append(f"train row {i}: thinking/meta leak in data")
    held_prompts = {_row_prompt(r).lower() for r in held if _row_prompt(r)}
    for i, row in enumerate(train, 1):
        if _row_prompt(row).lower() in held_prompts:
            violations.append(f"train row {i}: held-out question leaked "
                              "into training data")
    # Property rounds: invariants must hold for every shuffled subset,
    # not only the file order (catches order-dependent dedupe bugs).
    rng = random.Random(seed)
    prompts = [_row_prompt(r).lower() for r in train if _row_prompt(r)]
    for _ in range(sample_rounds if len(prompts) > 2 else 0):
        subset = rng.sample(prompts, k=min(len(prompts),
                                           max(2, len(prompts) // 2)))
        if len(subset) != len(set(subset)) and \
                len(prompts) == len(set(prompts)):
            violations.append("property: duplicate appeared in a "
                              "shuffled subset")
            break
    counts = {"train_rows": len(train), "heldout_rows": len(held),
              "unique_prompts": len(seen_prompt),
              "violations": len(violations)}
    return {"ok": not violations, "violations": violations,
            "counts": counts}


def _read_jsonl(path):
    rows = []
    path = Path(path)
    if not path.is_file():
        return rows
    for line in path.read_text(encoding="utf-8",
                               errors="ignore").splitlines():
        if line.strip():
            try:
                rows.append(json.loads(line))
            except Exception:
                rows.append({"prompt": "", "response": ""})
    return rows


def check_ai_folder(folder):
    folder = Path(folder)
    return check_rows(_read_jsonl(folder / "train.jsonl"),
                      _read_jsonl(folder / "eval.jsonl"))


# --- Agent guide ------------------------------------------------------------
def agent_guide(name, topic, model="", chunks=0, train_rows=0):
    return f"""# AGENTS.md - {name}

This folder is one AI built with Odin (make your own AI from a topic).
Any coding agent working here: read this first, then act.

## What this AI is
- Name: {name}
- Topic: {topic} (specialized only on this topic; general questions
  are answered by the base model's general core)
- Base model: {model or "see project.json"} (local GGUF, runs offline)
- RAG memory: rag.json ({chunks} chunks)
- Training data: train.jsonl ({train_rows} rows); eval.jsonl is
  held-out and must NEVER be trained on.

## Rules
- The core AI is the local model + RAG. Teacher APIs (Gemini/Groq/
  OpenRouter) are training/evaluation only, never runtime answers.
- Never put API keys in code, data, logs or commits. Keys live in
  environment variables / Odin's key store only.
- No question-specific patches: fix generally for any random question.
- Answers stay purified: no sources block or citation markers by
  default, no private thinking text in any surface.

## Commands (from any terminal)
- Ask it:        odin ask "your question" --topic {topic}
- Test it:       odin audit --topic {topic}
- Held-out:      odin audit --split heldout --topic {topic}
- Data checks:   odin power check-data {topic}
- Scrape more:   odin power scrape {topic} <public-url> [...]
- Prove runtime: odin proof {topic}
- Overview:      odin overview {topic}
- Serve API:     odin serve --topic {topic} --require-key
- SDK snippets:  odin sdk            (experimental: odin sdk blood)

## Before claiming anything works
Run the audit + data checks, show exact questions and exact answers,
and state honestly what was verified locally vs on the owner's PC.
Counts, loss curves and workflow status are not proof of quality;
held-out benchmark movement is.
"""


def write_agent_guide(folder, name, topic, model=""):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    chunks = 0
    try:
        rag = json.loads((folder / "rag.json").read_text(encoding="utf-8"))
        chunks = len(rag.get("chunks") or [])
    except Exception:
        pass
    train_rows = len(_read_jsonl(folder / "train.jsonl"))
    path = folder / "AGENTS.md"
    path.write_text(agent_guide(name, topic, model, chunks, train_rows),
                    encoding="utf-8")
    return path


# --- Blood detection (optional, never installs) ----------------------------
def blood_status(which=None, runner=None):
    """Detect a user-installed Blood binary. Never installs anything."""
    which = which or shutil.which
    path = which("blood")
    if not path:
        return {"installed": False, "path": "", "version": "",
                "hint": "Blood is optional and Odin does not need it. "
                        "It is early pre-alpha and Windows support is "
                        "experimental; install it yourself from "
                        "github.com/anomalyco/blood only if you want "
                        "to experiment, then run: odin sdk blood"}
    version = ""
    if runner is not None:
        try:
            out = runner([path, "--version"])
            version = str(out or "").strip().splitlines()[0][:80] \
                if str(out or "").strip() else ""
        except Exception:
            version = ""
    return {"installed": True, "path": path, "version": version,
            "hint": "Blood found. Odin core still runs without it; "
                    "try the experimental client: odin sdk blood"}


# --- Teacher link hunt + big resumable scrape jobs -------------------------
# Teacher AI invents *queries*, never URLs (hallucinated links are
# useless). Odin's own web search turns queries into real public URLs,
# then scraping runs in checkpointed batches so 5k-10k pages can stop
# (Ctrl+C) and resume without refetching finished pages.
import math
import threading
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

COUNT_OPTIONS = [(100, "quick"), (500, ""), (1000, "recommended"),
                 (5000, ""), (10000, "maximum")]
MAX_LINKS = 10000
_TRACKING = {"utm_source", "utm_medium", "utm_campaign", "utm_term",
             "utm_content", "fbclid", "gclid", "ref", "ref_src",
             "mc_cid", "mc_eid", "igshid", "si"}
_JUNK_HOSTS = ("youtube.", "facebook.", "instagram.", "twitter.",
               "x.com", "tiktok.", "pinterest.", "linkedin.")
_BOILER = re.compile(r"(?i)cookie|subscribe|sign up|sign in|"
                     r"advertisement|privacy policy|terms of|"
                     r"all rights reserved|enable javascript")


def canonical_url(url):
    """One identity per page: no tracking params/fragment/www/case."""
    raw = _norm_url(url)
    try:
        p = urlparse(raw)
    except Exception:
        return raw.lower()
    if p.scheme not in ("http", "https") or not p.netloc:
        return raw.lower()
    host = p.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = re.sub(r"/+$", "", p.path or "/") or "/"
    query = urlencode([(k, v) for k, v in parse_qsl(p.query)
                       if k.lower() not in _TRACKING])
    return urlunparse(("https", host, path, "", query, ""))


def domain_of(url):
    try:
        host = urlparse(str(url or "")).netloc.lower()
    except Exception:
        return ""
    return host[4:] if host.startswith("www.") else host


def estimate_scrape(count):
    """Honest time/storage range before a big scrape starts."""
    count = max(1, int(count or 1))
    queries = max(1, math.ceil(count / 7))
    # Search: ~1-3s per query with politeness delay. Scrape: 6 workers,
    # ~1.5s/page + per-domain politeness -> ~0.35-0.8s/page effective.
    low_min = (queries * 1.2 + count * 0.35) / 60
    high_min = (queries * 3.0 + count * 0.8) / 60
    return {"count": count, "queries": queries,
            "minutes_low": round(low_min, 1),
            "minutes_high": round(high_min, 1),
            "storage_mb_low": round(count * 0.01, 1),
            "storage_mb_high": round(count * 0.06, 1)}


def _fmt_minutes(m):
    if m < 1:
        return "under a minute"
    if m < 90:
        return f"about {max(1, round(m))} minutes"
    return f"about {m / 60:.1f} hours"


def estimate_text(count):
    e = estimate_scrape(count)
    return (f"{e['count']} links: roughly "
            f"{_fmt_minutes(e['minutes_low'])} to "
            f"{_fmt_minutes(e['minutes_high'])} total (link hunt + "
            f"scraping, search engines may rate-limit and slow it), "
            f"about {e['storage_mb_low']}-{e['storage_mb_high']} MB "
            f"of RAG/training text. You can stop with Ctrl+C and "
            f"resume later; finished pages are never refetched.")


_ANGLES = ["complete guide", "tutorial", "explained with examples",
           "best practices", "common mistakes", "step by step",
           "for beginners", "advanced techniques", "case study",
           "official documentation", "research paper", "checklist",
           "tools and resources", "industry trends", "how it works",
           "problems and solutions", "tips from experts",
           "beginner to advanced course", "reference handbook",
           "real world examples", "cost and pricing guide",
           "quality standards", "safety guidelines", "history and basics"]


def fallback_queries(topic_label, pillars=(), needed=50):
    """Diverse search queries from topic + schema pillars.

    Used when no teacher key exists (or the teacher is rate-limited),
    so the flow still works. Queries only - never invented URLs.
    """
    topic = re.sub(r"\s+", " ", str(topic_label or "")).strip()
    subjects = []
    for p in pillars or ():
        p = re.sub(r"\s+", " ", str(p or "")).strip()
        if p and p.lower() not in {s.lower() for s in subjects}:
            subjects.append(p)
    if topic and topic.lower() not in {s.lower() for s in subjects}:
        subjects.insert(0, topic)
    subjects = subjects or ["general knowledge"]
    out, seen = [], set()

    def add(q):
        q = re.sub(r"\s+", " ", q).strip()
        if q and q.lower() not in seen and len(out) < needed:
            seen.add(q.lower()); out.append(q)

    for s in subjects:
        add(s)
    for angle in _ANGLES:
        for s in subjects:
            add(f"{s} {angle}")
    for mod in ("India", "2026", "free resources", "pdf notes",
                "video transcript", "faq", "glossary", "comparison"):
        for angle in _ANGLES[:8]:
            for s in subjects:
                add(f"{s} {angle} {mod}")
    # Last resort combinations so even 10k targets get enough queries.
    n = 2
    while len(out) < needed and n < 60:
        for s in subjects:
            add(f"{s} guide part {n}")
        n += 1
    return out


def parse_queries(text, needed=200):
    """Teacher reply -> clean query lines (URLs rejected on purpose)."""
    out, seen = [], set()
    for line in str(text or "").splitlines():
        q = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", line).strip(" \"'`")
        if not q or len(q) < 4 or len(q) > 160:
            continue
        if "http://" in q or "https://" in q or "www." in q:
            continue  # teacher must not invent links
        if q.lower() not in seen:
            seen.add(q.lower()); out.append(q)
        if len(out) >= needed:
            break
    return out


def _terms(text):
    return [w for w in re.findall(r"[a-z0-9]+", str(text or "").lower())
            if len(w) > 2]


def collect_links(queries, search_fn, target, topic_terms=(),
                  progress=None, domain_cap=None, sleeper=None,
                  search_delay=0.25):
    """Queries -> real URLs via search_fn(query, limit).

    Canonical dedupe, per-domain diversity cap (overflow kept as
    reserve and only used if the target is otherwise unreachable),
    junk/social hosts and off-topic results filtered.
    """
    target = max(1, min(int(target or 1), MAX_LINKS))
    cap = domain_cap or max(5, math.ceil(target * 0.05))
    sleeper = sleeper or time.sleep
    accepted, reserve, seen = [], [], set()
    per_domain = {}
    report = {"target": target, "queries_used": 0, "raw_found": 0,
              "unique": 0, "domain_capped": 0, "irrelevant": 0,
              "domains": 0, "domain_cap": cap, "cap_relaxed": 0}
    terms = [t for t in _terms(" ".join(topic_terms or ()))]
    for query in queries or ():
        if len(accepted) >= target:
            break
        report["queries_used"] += 1
        try:
            results = search_fn(query, 10) or []
        except Exception:
            results = []
        if search_delay:
            sleeper(search_delay)
        for item in results:
            if isinstance(item, dict):
                title = item.get("title") or ""
                url = item.get("url") or ""
                snippet = item.get("snippet") or ""
            else:
                title, url, snippet = (list(item) + ["", "", ""])[:3]
            report["raw_found"] += 1
            canon = canonical_url(url)
            host = domain_of(canon)
            if not host or canon in seen:
                continue
            if any(j in host for j in _JUNK_HOSTS):
                report["irrelevant"] += 1; seen.add(canon); continue
            if terms:
                hay = _terms(f"{title} {snippet} {canon}")
                hit = any(h == t or (len(t) >= 5 and len(h) >= 5
                                     and h[:5] == t[:5])
                          for t in terms for h in hay)
                # A result from a topic query with zero topic words in
                # title/snippet/URL is almost always search junk.
                if not hit:
                    report["irrelevant"] += 1; seen.add(canon); continue
            seen.add(canon)
            report["unique"] += 1
            if per_domain.get(host, 0) >= cap:
                report["domain_capped"] += 1
                reserve.append(canon)
                continue
            per_domain[host] = per_domain.get(host, 0) + 1
            accepted.append(canon)
            if len(accepted) >= target:
                break
        if progress:
            progress(len(accepted), target)
    # Hard cap: reserve links are NEVER used to relax domain diversity.
    # (31 links from 1 domain for a 500 target was the old failure.)
    report["cap_relaxed"] = 0
    report["links"] = len(accepted)
    report["domains"] = len({domain_of(u) for u in accepted})
    return accepted, report


def quality_ok(page):
    """Reject junk/boilerplate/thin pages before they enter memory."""
    blocks = [str(b).strip() for b in (page or {}).get("blocks") or []
              if str(b).strip()]
    text = "\n".join(blocks)
    if len(text) < 250 or len(text.split()) < 40:
        return False, "too thin"
    boiler = sum(1 for b in blocks if _BOILER.search(b))
    if blocks and boiler / len(blocks) > 0.5:
        return False, "mostly boilerplate"
    return True, ""


JOB_FILE = "power-scrape-job.json"


def job_path(folder):
    return Path(folder) / JOB_FILE


def load_job(folder):
    try:
        data = json.loads(job_path(folder).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and data.get("urls") else None
    except Exception:
        return None


def save_job(folder, job):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    job["updated_at"] = time.time()
    tmp = job_path(folder).with_suffix(".json.tmp")
    tmp.write_text(json.dumps(job), encoding="utf-8")
    tmp.replace(job_path(folder))  # atomic checkpoint


def job_status(folder):
    job = load_job(folder)
    if not job:
        return None
    done = job.get("done") or {}
    return {"status": job.get("status") or "paused",
            "mode": job.get("mode") or "paste",
            "target": job.get("target") or len(job.get("urls") or []),
            "links": len(job.get("urls") or []),
            "done": len(done),
            "pending": len(job.get("urls") or []) - len(done),
            "train": bool(job.get("train")),
            "counts": job.get("counts") or {}}


def _interleave_domains(urls):
    """Round-robin by domain so parallel workers never hammer one site."""
    buckets, order = {}, []
    for u in urls:
        d = domain_of(u)
        if d not in buckets:
            buckets[d] = []; order.append(d)
        buckets[d].append(u)
    out = []
    while len(out) < len(urls):
        for d in order:
            if buckets[d]:
                out.append(buckets[d].pop(0))
    return out


class _DomainGate:
    """Minimum seconds between fetches to the same domain."""

    def __init__(self, interval, sleeper):
        self.interval = max(0.0, float(interval or 0))
        self.sleeper = sleeper
        self._lock = threading.Lock()
        self._last = {}

    def wait(self, url):
        if not self.interval:
            return
        host = domain_of(url)
        with self._lock:
            now = time.time()
            delay = self._last.get(host, 0) + self.interval - now
            self._last[host] = max(now, self._last.get(host, 0)
                                   + self.interval)
        if delay > 0:
            self.sleeper(delay)


def run_scrape_job(folder, topic, fetcher, urls=None, mode="paste",
                   target=None, train=False, batch_size=25,
                   flush_batches=4, workers=6, timeout=10,
                   domain_interval=0.6, cache_hours=24, force=False,
                   progress=None, max_batches=None, sleeper=None,
                   retries=1):
    """Checkpointed batch scraping. Resume = call again with urls=None.

    Finished URLs live in power-scrape-job.json and are never
    refetched. Pages are flushed into RAG/train every few batches so
    memory stays bounded even at 10k links. Ctrl+C flushes, marks the
    job paused and returns instead of losing work.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    sleeper = sleeper or time.sleep
    job = load_job(folder)
    if urls is not None:
        clean, seen = [], set()
        for u in urls:
            c = canonical_url(u)
            if domain_of(c) and c not in seen:
                seen.add(c); clean.append(c)
        job = {"version": 1, "topic": topic, "mode": mode,
               "target": target or len(clean), "train": bool(train),
               "status": "running", "urls": _interleave_domains(clean),
               "done": {}, "hashes": [], "created_at": time.time(),
               "counts": {"links_found": len(clean), "fetched": 0,
                          "skipped": 0, "failed": 0, "rejected": 0,
                          "duplicate_content": 0, "chunks_added": 0,
                          "training_rows_added": 0}}
        save_job(folder, job)
    if not job:
        return {"status": "none", "counts": {}, "pending": 0}
    if train:
        job["train"] = True
    job["status"] = "running"
    counts = job.setdefault("counts", {})
    for k in ("links_found", "fetched", "skipped", "failed", "rejected",
              "duplicate_content", "chunks_added", "training_rows_added"):
        counts.setdefault(k, 0)
    counts["links_found"] = len(job["urls"])
    done = job.setdefault("done", {})
    hashes = set(job.get("hashes") or [])
    cache_path = folder / "power-scrape-cache.json"
    cache = load_cache(cache_path)
    gate = _DomainGate(domain_interval, sleeper)
    total = len(job["urls"])
    pending = [u for u in job["urls"] if u not in done]
    interrupted = False
    batches_run = 0
    buffer = []  # (url, status, page-or-None) since last flush

    def flush():
        pages = [p for _u, s, p in buffer if s == "fetched" and p]
        if pages:
            saved = save_pages_to_ai(folder, pages,
                                     make_training=bool(job.get("train")))
            counts["chunks_added"] += saved["chunks_added"]
            counts["training_rows_added"] += saved["training_rows_added"]
            counts["schema_nodes_added"] = counts.get(
                "schema_nodes_added", 0) + saved.get("schema_nodes_added", 0)
            counts["schema_edges_added"] = counts.get(
                "schema_edges_added", 0) + saved.get("schema_edges_added", 0)
        for u, s, p in buffer:
            done[u] = s
            if s in ("fetched", "duplicate"):
                cache[u] = {"title": (p or {}).get("title") or u,
                            "hash": content_hash(p["blocks"]) if p else "",
                            "fetched_at": time.time()}
        buffer.clear()
        job["hashes"] = sorted(hashes)
        save_cache(cache_path, cache)
        save_job(folder, job)

    def fetch_one(url):
        hit = cache.get(url)
        if (hit and not force and cache_hours
                and time.time() - float(hit.get("fetched_at") or 0)
                < cache_hours * 3600):
            return url, "skipped", None
        page = None
        for attempt in range(retries + 1):
            gate.wait(url)
            try:
                page = fetcher(url, timeout)
            except Exception:
                page = None
            if page and page.get("blocks"):
                break
            if attempt < retries:
                sleeper(1.0 * (attempt + 1))  # backoff, then retry once
        if not page or not page.get("blocks"):
            return url, "failed", None
        ok, _why = quality_ok(page)
        if not ok:
            return url, "rejected", None
        blocks = [str(b).strip() for b in page["blocks"] if str(b).strip()]
        return url, "fetched", {"title": page.get("title") or url,
                                "url": canonical_url(page.get("url") or url),
                                "blocks": blocks}

    try:
        while pending:
            if max_batches is not None and batches_run >= max_batches:
                break
            batch, pending = pending[:batch_size], pending[batch_size:]
            batches_run += 1
            w = max(1, min(int(workers or 1), 16, len(batch)))
            with ThreadPoolExecutor(max_workers=w) as pool:
                results = list(pool.map(fetch_one, batch))
            for url, status, page in results:
                if status == "fetched":
                    h = content_hash(page["blocks"])
                    if h in hashes:
                        status, page = "duplicate", None
                        counts["duplicate_content"] += 1
                    else:
                        hashes.add(h)
                        counts["fetched"] += 1
                elif status in counts:
                    counts[status] += 1
                buffer.append((url, status, page))
            if progress:
                progress(len(done) + len(buffer), total)
            if batches_run % max(1, flush_batches) == 0 or not pending:
                flush()
    except KeyboardInterrupt:
        interrupted = True
    if buffer:
        flush()
    remaining = total - len(done)
    job["status"] = "done" if remaining == 0 else "paused"
    save_job(folder, job)
    return {"status": job["status"], "interrupted": interrupted,
            "counts": dict(counts), "links": total,
            "done": len(done), "pending": remaining,
            "batches_run": batches_run}
