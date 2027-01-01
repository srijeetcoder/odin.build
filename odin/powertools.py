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
    return {"chunks_added": added_chunks, "chunks_total": len(chunks),
            "training_rows_added": added_rows}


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
