"""Odin Self-Learning mode: per-AI continuous learning loop.

Like the Zeus auto-training idea, but inside Odin for one built AI:

  discover gaps (audit failures, weakest scorecard areas, topic syllabus,
                 user-approved topics/sources)
    -> fetch public sources safely (caller supplies search/scrape callables
       that already enforce public-URL + robots rules; this module adds
       rate limits, source/date provenance and an approved-source list)
    -> study: chunk, extractive summary, concepts/entities/relations into
       a neural-schema knowledge graph (nodes/edges, confidence, freshness,
       versioning, conflict handling) + RAG memory (rag.json, deduped)
    -> generate quality-gated SFT + DPO preference examples
       (held-out cases are never trained on, private chats never mined)
    -> threshold: ready_to_finetune; the caller merges examples into
       train.jsonl and runs the existing Colab/Kaggle fine-tune + merge,
       then audit before/after decides accept vs rollback.

Honest mechanics: learned knowledge lands in RAG memory immediately, so
answers can use it at once. Model weights change only after a fine-tune
run finishes and is accepted. Opt-in only: nothing runs until the user
starts self-learning for that AI, and stop() halts future runs.

Standard library only. Secrets/PII are redacted before anything is stored.
"""
import hashlib
import json
import os
import re
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

try:
    from . import improve as _improve
except ImportError:  # plain-script use
    import improve as _improve

DEFAULT_THRESHOLD = 50        # new SFT examples before auto fine-tune
DEFAULT_INTERVAL_HOURS = 24   # schedule cadence when enabled
MAX_SOURCES_PER_RUN = 6
MAX_TOPICS_PER_RUN = 4
RATE_LIMIT_SECONDS = 2.0      # minimum gap between fetches to one domain

# Assistant scorecard lives in audit.py (single source); re-exported here.
try:
    from .audit import SCORECARD_AREAS, SCORECARD_NOTE, scorecard
except ImportError:
    from audit import SCORECARD_AREAS, SCORECARD_NOTE, scorecard


# ------------------------------------------------------------------- state
def _home(home=None):
    if home:
        return Path(home).expanduser()
    env = os.environ.get("ODIN_HOME")
    return Path(env).expanduser() if env else Path.home() / ".odin"


def _safe_topic(topic):
    safe = re.sub(r"[^A-Za-z0-9_.\-]+", "-", str(topic or "general")).strip(".-")
    return safe or "general"


def _state_path(topic, home=None):
    return _home(home) / "self-learn" / f"{_safe_topic(topic)}.json"


def _now():
    return datetime.now(timezone.utc)


def _default_state(topic):
    return {
        "topic": _safe_topic(topic),
        "config": {"enabled": False, "interval_hours": DEFAULT_INTERVAL_HOURS,
                   "threshold": DEFAULT_THRESHOLD, "approved_sources": [],
                   "approved_topics": []},
        "queue": [],            # gap topics waiting to be studied
        "learned_topics": [],   # {topic, at, sources, chunks, examples}
        "graph": {"nodes": {}, "edges": []},
        "examples": [],         # gated SFT rows not yet fine-tuned on
        "preference": [],       # DPO pairs
        "sources_seen": {},     # url -> {fetched_at, version, fingerprint}
        "finetune": {"state": "idle", "pending_examples": 0,
                     "last_decision": None},
        "last_run_at": None, "next_run_at": None, "history": [],
    }


def load_state(topic, home=None):
    path = _state_path(topic, home)
    if path.is_file():
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            state = _default_state(topic)
            for key in state:
                if key in saved:
                    state[key] = saved[key]
            state["config"] = {**_default_state(topic)["config"],
                               **(saved.get("config") or {})}
            return state
        except Exception:
            pass  # corrupt state must not crash the CLI
    return _default_state(topic)


def save_state(state, home=None):
    path = _state_path(state["topic"], home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return path


def start(topic, home=None, interval_hours=None, threshold=None,
          approved_sources=None, approved_topics=None):
    """Opt in: enable self-learning for this AI. Returns status()."""
    state = load_state(topic, home)
    config = state["config"]
    config["enabled"] = True
    if interval_hours is not None:
        config["interval_hours"] = max(1, int(interval_hours))
    if threshold is not None:
        config["threshold"] = max(1, int(threshold))
    for url in approved_sources or []:
        if url not in config["approved_sources"]:
            config["approved_sources"].append(url)
    for name in approved_topics or []:
        if name not in config["approved_topics"]:
            config["approved_topics"].append(name)
            _queue_topic(state, name, "user-approved topic")
    state["next_run_at"] = _now().isoformat()
    save_state(state, home)
    return status(state, home)


def stop(topic, home=None):
    """Opt out: no future self-learning runs for this AI."""
    state = load_state(topic, home)
    state["config"]["enabled"] = False
    state["next_run_at"] = None
    save_state(state, home)
    return status(state, home)


def schedule(topic, home=None, interval_hours=None, threshold=None):
    """Set cadence/threshold and enable scheduled runs."""
    return start(topic, home, interval_hours=interval_hours,
                 threshold=threshold)


def status(topic, home=None):
    state = topic if isinstance(topic, dict) else load_state(topic, home)
    graph = state.get("graph", {})
    return {
        "topic": state.get("topic"),
        "enabled": bool(state["config"].get("enabled")),
        "interval_hours": state["config"].get("interval_hours"),
        "threshold": state["config"].get("threshold"),
        "approved_sources": list(state["config"].get("approved_sources", [])),
        "queued_topics": [q["topic"] for q in state.get("queue", [])],
        "learned_topics": [t["topic"] for t in state.get("learned_topics", [])],
        "graph_nodes": len(graph.get("nodes", {})),
        "graph_edges": len(graph.get("edges", [])),
        "conflicts": sum(1 for e in graph.get("edges", []) if e.get("conflict")),
        "examples_pending": len(state.get("examples", [])),
        "preference_pairs": len(state.get("preference", [])),
        "ready_to_finetune": _ready(state),
        "finetune_state": state.get("finetune", {}).get("state", "idle"),
        "last_decision": state.get("finetune", {}).get("last_decision"),
        "last_run_at": state.get("last_run_at"),
        "next_run_at": state.get("next_run_at"),
        "runs": len(state.get("history", [])),
        "state_file": str(_state_path(state.get("topic", "general"), home)),
    }


def _ready(state):
    return len(state.get("examples", [])) >= int(
        state["config"].get("threshold", DEFAULT_THRESHOLD))


# ------------------------------------------------------------- gap finding
def _queue_topic(state, topic, reason, priority=5):
    name = re.sub(r"\s+", " ", str(topic or "")).strip()
    if not name:
        return False
    known = {q["topic"].lower() for q in state["queue"]}
    known |= {t["topic"].lower() for t in state["learned_topics"]}
    if name.lower() in known:
        return False
    state["queue"].append({"topic": name, "reason": reason,
                           "priority": int(priority),
                           "queued_at": _now().isoformat()})
    state["queue"].sort(key=lambda q: q["priority"])
    return True


def discover_gaps(state, audit_report=None, syllabus=None, weak_areas=None):
    """Queue study topics from audit failures (weakest scorecard areas
    first), the topic syllabus and explicit weak areas. Held-out failures
    only raise the area priority - their inputs are never queued verbatim.
    Returns the newly queued topic names."""
    queued = []
    if audit_report:
        card = scorecard(audit_report)
        weakest = card["weakest"]
        results = {r.get("id"): r for r in audit_report.get("results", [])}
        for failure in audit_report.get("failures", []):
            result = results.get(failure.get("test_id")) or {}
            if result.get("split") == "heldout":
                continue  # measure only; never study the held-out input
            category = result.get("category", "")
            area = next((a for a, cats in SCORECARD_AREAS.items()
                         if category in cats), category)
            priority = weakest.index(area) if area in weakest else 5
            question = str(result.get("input") or "").strip()
            # Study the subject of the failed question, not a memorised copy:
            # queue a short topic phrase derived from its content words.
            phrase = _topic_phrase(question)
            if phrase and _queue_topic(state, phrase,
                                       f"audit failure ({area})", priority):
                queued.append(phrase)
    for index, chapter in enumerate(syllabus or []):
        if _queue_topic(state, chapter, "topic syllabus", 6 + index):
            queued.append(str(chapter))
    for index, area in enumerate(weak_areas or []):
        if _queue_topic(state, area, "weak area", index):
            queued.append(str(area))
    return queued


_STOP = {"what", "is", "the", "a", "an", "of", "to", "in", "on", "for",
         "and", "or", "how", "why", "when", "where", "which", "who",
         "explain", "define", "give", "me", "about", "with", "please",
         "tell", "does", "do", "did", "kya", "hai", "kaise", "kyun",
         "batao", "samjhao", "step", "by", "including", "example"}


def _topic_phrase(question):
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9\-]+", str(question))
             if w.lower() not in _STOP]
    return " ".join(words[:6]).strip()


# ------------------------------------------------------------------ study
def chunk_text(text, words=180):
    tokens = str(text or "").split()
    return [" ".join(tokens[i:i + words])
            for i in range(0, len(tokens), words) if tokens[i:i + words]]


def summarize(blocks, topic="", limit=3):
    """Extractive summary: definition-style, topic-covering sentences."""
    topic_words = {w.lower() for w in re.findall(r"[a-z0-9]+", topic.lower())
                   if w not in _STOP and len(w) > 2}
    scored = []
    for order, block in enumerate(blocks or []):
        for sent in re.split(r"(?<=[.!?])\s+", str(block).replace("\n", " ")):
            sent = re.sub(r"\[\s*\d+\s*\]", "", sent)
            sent = re.sub(r"\s+", " ", sent).strip(" -*")
            if not 40 <= len(sent) <= 340 or sent.endswith("?"):
                continue
            words = set(re.findall(r"[a-z0-9]+", sent.lower()))
            score = 2 * len(topic_words & words)
            if re.search(r"\b(is|are|means|refers to)\b", sent.lower()[:120]):
                score += 2
            scored.append((score * 100 - order, sent))
    out, seen = [], set()
    for _score, sent in sorted(scored, reverse=True):
        key = sent.lower()[:80]
        if key in seen:
            continue
        seen.add(key)
        out.append(sent)
        if len(out) >= limit:
            break
    return out


def extract_concepts(text, limit=24):
    """Entities/concepts: capitalised phrases, acronyms, frequent terms."""
    found = []
    for match in re.finditer(
            r"\b(?:[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3}|[A-Z]{2,}(?:\d+)?)\b",
            str(text or "")):
        ent = " ".join(match.group(0).split())
        if ent.lower() not in _STOP and len(ent) > 2 and ent not in found:
            found.append(ent)
    counts = Counter(w for w in re.findall(r"[a-z][a-z\-]{4,}",
                                           str(text or "").lower())
                     if w not in _STOP)
    for word, count in counts.most_common(limit):
        if count >= 3 and word.title() not in found and word not in found:
            found.append(word)
        if len(found) >= limit:
            break
    return found[:limit]


_RELATION_PATTERNS = [
    (re.compile(r"^(.{2,60}?)\s+is\s+(?:a|an|the)\s+(.{2,80}?)[.!]?$"), "is_a"),
    (re.compile(r"^(.{2,60}?)\s+causes?\s+(.{2,80}?)[.!]?$"), "causes"),
    (re.compile(r"^(.{2,60}?)\s+(?:increases|raises)\s+(.{2,80}?)[.!]?$"),
     "increases"),
    (re.compile(r"^(.{2,60}?)\s+(?:decreases|lowers|reduces)\s+(.{2,80}?)[.!]?$"),
     "decreases"),
    (re.compile(r"^(.{2,60}?)\s+depends on\s+(.{2,80}?)[.!]?$"), "depends_on"),
    (re.compile(r"^(.{2,60}?)\s+is used (?:for|to)\s+(.{2,80}?)[.!]?$"),
     "used_for"),
]


def extract_relations(text):
    """(subject, relation, object) triples from definition-style sentences."""
    triples = []
    for sent in re.split(r"(?<=[.!?])\s+", str(text or "").replace("\n", " ")):
        sent = re.sub(r"\s+", " ", sent).strip()
        if not 15 <= len(sent) <= 220:
            continue
        for pattern, relation in _RELATION_PATTERNS:
            match = pattern.match(sent)
            if match:
                subject = re.sub(r"\[\s*\d+\s*\]", "", match.group(1)).strip(" ,")
                obj = re.sub(r"\[\s*\d+\s*\]", "", match.group(2)).strip(" ,")
                bad_subject = ("," in subject or re.search(
                    r"(?i)\b(these|those|this|that|some|many|most|it|they|"
                    r"although|however|overall)\b", subject))
                if (not bad_subject and 1 <= len(subject.split()) <= 6
                        and subject[:1].isupper()
                        and 2 <= len(obj.split()) <= 12):
                    triples.append((subject, relation, obj))
                break
    return triples


def _node_id(label):
    return hashlib.sha1(_improve.normalize(label).encode()).hexdigest()[:12]


def _upsert_node(state, label, source_url, confidence=0.6):
    nodes = state["graph"]["nodes"]
    node_id = _node_id(label)
    now = _now().isoformat()
    node = nodes.get(node_id)
    if node is None:
        node = {"id": node_id, "label": label, "type": "concept",
                "confidence": confidence, "version": 1,
                "first_seen": now, "last_seen": now, "sources": []}
        nodes[node_id] = node
    else:
        node["last_seen"] = now
        node["version"] += 1
        node["confidence"] = min(0.98, node["confidence"] + 0.05)
    if source_url and source_url not in node["sources"]:
        node["sources"].append(source_url)
    return node


def _upsert_edge(state, subject, relation, obj, source_url):
    """Add/refresh an edge; a different object for the same subject+relation
    is kept as a conflicting version with lowered confidence, never silently
    overwriting what was learned before."""
    _upsert_node(state, subject, source_url)
    _upsert_node(state, obj, source_url)
    edges = state["graph"]["edges"]
    now = _now().isoformat()
    conflict = False
    for edge in edges:
        if (_improve.normalize(edge["subject"]) == _improve.normalize(subject)
                and edge["relation"] == relation):
            if _improve.normalize(edge["object"]) == _improve.normalize(obj):
                edge["evidence_count"] += 1
                edge["confidence"] = min(0.98, edge["confidence"] + 0.08)
                edge["updated_at"] = now
                if source_url and source_url not in edge["sources"]:
                    edge["sources"].append(source_url)
                return edge, False
            conflict = True
            edge["conflict"] = True
            edge["confidence"] = max(0.2, edge["confidence"] - 0.15)
    edge = {"subject": subject, "relation": relation, "object": obj,
            "confidence": 0.45 if conflict else 0.65,
            "evidence_count": 1, "conflict": conflict,
            "sources": [source_url] if source_url else [],
            "learned_at": now, "updated_at": now}
    edges.append(edge)
    return edge, conflict


def _rag_path(topic, home=None):
    return _home(home) / "topics" / _safe_topic(topic) / "rag.json"


def add_to_rag_memory(topic, chunks, home=None):
    """Append deduped chunks to the AI's rag.json (immediate memory).
    A re-fetched source replaces its older chunks (versioning)."""
    path = _rag_path(topic, home)
    data = {"topic": _safe_topic(topic), "chunks": []}
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("chunks"), list):
                data = loaded
        except Exception:
            pass
    new_sources = {c.get("source") for c in chunks if c.get("source")}
    kept = [c for c in data["chunks"]
            if not (isinstance(c, dict) and c.get("source") in new_sources
                    and c.get("self_learned"))]
    fingerprints = {hashlib.sha1(str(c.get("text", "")).lower().encode()).hexdigest()
                    for c in kept if isinstance(c, dict)}
    added = 0
    for chunk in chunks:
        text = re.sub(r"\s+", " ", str(chunk.get("text", ""))).strip()
        if len(text) < 40:
            continue
        fingerprint = hashlib.sha1(text.lower().encode()).hexdigest()
        if fingerprint in fingerprints:
            continue
        fingerprints.add(fingerprint)
        kept.append({"source": chunk.get("source", "self-learn"),
                     "text": _improve.redact(text), "self_learned": True,
                     "learned_at": chunk.get("learned_at"),
                     "confidence": chunk.get("confidence", 0.6)})
        added += 1
    data["chunks"] = kept
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return added


def generate_examples(topic_name, summary_sentences, relations, guard):
    """Quality-gated SFT + DPO examples from what was just studied."""
    sft, pairs = [], []
    candidates = []
    if summary_sentences:
        candidates.append((f"Explain {topic_name}.",
                           " ".join(summary_sentences)))
    for subject, relation, obj in relations[:6]:
        verb = {"is_a": "is", "causes": "causes", "increases": "increases",
                "decreases": "decreases", "depends_on": "depends on",
                "used_for": "is used for"}.get(relation, relation)
        candidates.append((f"What is {subject}?",
                           f"{subject} {verb} {obj}."))
    for question, answer in candidates:
        answer = _improve.redact(answer).strip()
        if _improve._is_heldout({"question": question}, guard):
            continue
        ok, _reason = _improve.quality_gate(question, answer)
        if not ok or len(answer) < 30:
            continue
        sft.append(_improve.build_sft_row(question, answer,
                                          category="self-learn",
                                          source="self-learn"))
        pairs.append(_improve.build_preference_pair(
            question, answer,
            "I don't know about that yet; it is not in my knowledge.",
            source="self-learn"))
    sft, _ = _improve.dedupe_examples(sft, key="prompt")
    pairs, _ = _improve.dedupe_examples(pairs, key="prompt")
    return sft, pairs


# -------------------------------------------------------------------- loop
def _public_http_url(url):
    """First-line guard; the CLI scraper adds DNS/SSRF + robots checks."""
    try:
        import ipaddress
        parsed = urlparse(str(url or "").strip())
        if (parsed.scheme not in ("http", "https") or not parsed.hostname
                or parsed.username or parsed.password):
            return False
        host = parsed.hostname.lower().rstrip(".")
        if host == "localhost" or host.endswith(
                (".local", ".internal", ".lan", ".home")):
            return False
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            return True
        return not (ip.is_private or ip.is_loopback or ip.is_link_local
                    or ip.is_reserved or ip.is_multicast or ip.is_unspecified)
    except Exception:
        return False


def run_once(topic, home=None, search_fn=None, scrape_fn=None,
             audit_report=None, syllabus=None, weak_areas=None,
             max_topics=MAX_TOPICS_PER_RUN, max_sources=MAX_SOURCES_PER_RUN,
             sleep_fn=time.sleep, rate_limit=RATE_LIMIT_SECONDS):
    """One self-learning pass. Requires opt-in (start() first).

    search_fn(query) -> [(title, url, snippet)]; scrape_fn(url) ->
    {title, url, blocks} or None. The CLI wires these to Odin's safe web
    search/scraper (public URLs only, robots respected); tests inject fake
    sources. Approved source URLs are fetched directly. Returns a summary.
    """
    state = load_state(topic, home)
    if not state["config"].get("enabled"):
        return {"topic": _safe_topic(topic), "ran": False,
                "reason": "self-learning is off for this AI (opt-in: "
                          "odin self-learn start)", **status(state, home)}
    queued = discover_gaps(state, audit_report=audit_report,
                           syllabus=syllabus, weak_areas=weak_areas)
    guard = _improve.heldout_guard(topic, home)
    last_fetch_by_domain = {}
    learned, total_chunks, total_examples, conflicts = [], 0, 0, 0
    sources_fetched = 0

    def fetch(url):
        nonlocal sources_fetched
        if sources_fetched >= max_sources or not _public_http_url(url):
            return None
        domain = urlparse(url).netloc
        wait = rate_limit - (time.time() - last_fetch_by_domain.get(domain, 0))
        if wait > 0 and domain in last_fetch_by_domain:
            sleep_fn(wait)
        page = None
        try:
            page = scrape_fn(url) if scrape_fn else None
        except Exception:
            page = None
        last_fetch_by_domain[domain] = time.time()
        if page:
            sources_fetched += 1
        return page

    study_plan = []
    for url in state["config"].get("approved_sources", []):
        study_plan.append((urlparse(url).netloc or url, [url]))
    while state["queue"] and len(study_plan) < max_topics + len(
            state["config"].get("approved_sources", [])):
        item = state["queue"].pop(0)
        urls = []
        if search_fn:
            try:
                urls = [hit[1] for hit in search_fn(item["topic"])[:3]
                        if _public_http_url(hit[1])]
            except Exception:
                urls = []
        study_plan.append((item["topic"], urls))

    for topic_name, urls in study_plan[:max_topics + len(
            state["config"].get("approved_sources", []))]:
        if sources_fetched >= max_sources:
            break
        blocks, used_urls = [], []
        for url in urls:
            page = fetch(url)
            if page and page.get("blocks"):
                blocks.extend(page["blocks"])
                used_urls.append(page.get("url") or url)
                seen = state["sources_seen"].get(url, {})
                fingerprint = hashlib.sha1(
                    " ".join(page["blocks"]).lower().encode()).hexdigest()
                state["sources_seen"][url] = {
                    "fetched_at": _now().isoformat(),
                    "version": seen.get("version", 0) + (
                        0 if seen.get("fingerprint") == fingerprint else 1),
                    "fingerprint": fingerprint,
                    "title": page.get("title", "")}
        if not blocks:
            continue
        text = _improve.redact(" ".join(blocks))
        summary_sentences = summarize(blocks, topic_name)
        concepts = extract_concepts(text)
        relations = extract_relations(text)
        for concept in concepts:
            _upsert_node(state, concept, used_urls[0] if used_urls else "")
        for subject, relation, obj in relations:
            _edge, conflict = _upsert_edge(
                state, subject, relation, obj,
                used_urls[0] if used_urls else "")
            conflicts += 1 if conflict else 0
        chunks = [{"source": used_urls[0] if used_urls else "self-learn",
                   "text": chunk, "learned_at": _now().isoformat(),
                   "confidence": 0.65}
                  for chunk in chunk_text(text)[:16]]
        added_chunks = add_to_rag_memory(topic, chunks, home)
        sft, pairs = generate_examples(topic_name, summary_sentences,
                                       relations, guard)
        known = {_improve.normalize(_improve._row_question(r))
                 for r in state["examples"]}
        fresh = [r for r in sft
                 if _improve.normalize(r["prompt"]) not in known]
        state["examples"].extend(fresh)
        state["preference"].extend(pairs[:len(fresh)])
        total_chunks += added_chunks
        total_examples += len(fresh)
        record = {"topic": topic_name, "at": _now().isoformat(),
                  "sources": used_urls, "chunks": added_chunks,
                  "concepts": len(concepts), "relations": len(relations),
                  "examples": len(fresh),
                  "summary": " ".join(summary_sentences)}
        state["learned_topics"].append(record)
        learned.append(record)

    now = _now()
    state["last_run_at"] = now.isoformat()
    state["next_run_at"] = (now + timedelta(
        hours=int(state["config"].get("interval_hours",
                                       DEFAULT_INTERVAL_HOURS)))).isoformat()
    state["finetune"]["pending_examples"] = len(state["examples"])
    if _ready(state):
        state["finetune"]["state"] = "ready"
    summary = {"topic": _safe_topic(topic), "ran": True,
               "queued_new": queued,
               "learned_topics": [r["topic"] for r in learned],
               "sources_fetched": sources_fetched,
               "chunks_added": total_chunks,
               "examples_added": total_examples,
               "conflicts_found": conflicts,
               "ready_to_finetune": _ready(state),
               "scorecard": scorecard(audit_report) if audit_report else None}
    state["history"].append({"at": now.isoformat(), "kind": "run_once",
                             **{k: summary[k] for k in
                                ("learned_topics", "sources_fetched",
                                 "chunks_added", "examples_added",
                                 "ready_to_finetune")}})
    save_state(state, home)
    graph_path = (_home(home) / "topics" / _safe_topic(topic)
                  / "knowledge-graph.json")
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(json.dumps(
        {"topic": _safe_topic(topic), "updated_at": now.isoformat(),
         **state["graph"]}, ensure_ascii=False, indent=2), encoding="utf-8")
    export_examples(topic, home)
    summary.update(status(state, home))
    return summary


def export_examples(topic, home=None):
    """Write pending SFT/preference JSONL beside the state file."""
    state = load_state(topic, home)
    folder = _home(home) / "self-learn"
    folder.mkdir(parents=True, exist_ok=True)
    sft_path = folder / f"{_safe_topic(topic)}-sft.jsonl"
    pref_path = folder / f"{_safe_topic(topic)}-preference.jsonl"
    sft_path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n"
                                for r in state["examples"]), encoding="utf-8")
    pref_path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n"
                                 for r in state["preference"]),
                         encoding="utf-8")
    return {"sft_path": str(sft_path), "preference_path": str(pref_path),
            "sft_count": len(state["examples"]),
            "preference_count": len(state["preference"])}


def merge_into_train(topic, home=None):
    """Merge pending self-learned examples into train.jsonl (deduped,
    held-out re-checked). Returns how many rows were added."""
    state = load_state(topic, home)
    guard = _improve.heldout_guard(topic, home)
    train_path = _home(home) / "topics" / _safe_topic(topic) / "train.jsonl"
    existing, known = [], set()
    if train_path.is_file():
        for line in train_path.read_text(encoding="utf-8",
                                         errors="ignore").splitlines():
            try:
                row = json.loads(line)
            except Exception:
                continue
            existing.append(row)
            known.add(_improve.normalize(_improve._row_question(row)))
    added = 0
    for row in state["examples"]:
        question = row.get("prompt", "")
        if (_improve.normalize(question) in known
                or _improve._is_heldout({"question": question}, guard)
                or not _improve.quality_gate(
                    question, row.get("response", ""))[0]):
            continue
        existing.append(row)
        known.add(_improve.normalize(question))
        added += 1
    train_path.parent.mkdir(parents=True, exist_ok=True)
    train_path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n"
                                  for r in existing), encoding="utf-8")
    return added


def record_finetune_decision(topic, home=None, before=None, after=None):
    """Accept only if the after-audit improves (improve.evaluate_candidate);
    on accept the pending examples are consumed, on rollback they stay
    pending and the previous model keeps serving."""
    decision = _improve.evaluate_candidate(before, after)
    state = load_state(topic, home)
    state["finetune"]["last_decision"] = decision["decision"]
    state["finetune"]["state"] = ("accepted" if decision["decision"] == "accept"
                                  else "rolled-back")
    if decision["decision"] == "accept":
        state["examples"] = []
        state["preference"] = []
        state["finetune"]["pending_examples"] = 0
    state["history"].append({"at": _now().isoformat(),
                             "kind": "finetune_decision", **decision})
    save_state(state, home)
    return decision
