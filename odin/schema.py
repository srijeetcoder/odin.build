"""Odin neural schema v2: a typed, weighted knowledge graph per AI.

This is the AI's long-term memory structure (not model weights):
  typed nodes   concept / entity / formula / process / example / mistake /
                question, each in semantic, episodic or procedural memory
  typed edges   is-a / part-of / causes / requires / contrasts /
                example-of / formula-for / increases / decreases /
                depends-on / used-for, weighted by evidence + feedback
  aliases       English + Hinglish names resolve to one node
  provenance    every node/edge knows its sources, first/last seen,
                confidence and freshness (decays with age, by node type)
  contradictions kept, then resolved by evidence x confidence x freshness;
                the loser stays as a superseded version, never deleted
  communities   label-propagation clusters with extractive summaries
  vectors       64-dim hashed embeddings (no model download, weak-laptop
                safe) for entity resolution and similarity search
  reasoning     weighted multi-hop path finding between concepts, used to
                ground answers ("A requires B, B causes C, so ...")
  feedback      audit passes / user corrections strengthen edges, failures
                weaken them (Hebbian-style), bounded so nothing explodes
  pruning       hard caps on nodes/edges; stale low-value memory fades out

v1 graphs ({nodes: {...}, edges: [{subject, relation, object}]}) migrate
in place via migrate(); export/import and cloud sync carry the same JSON,
so old .odin files and old cloud state keep working.

Standard library only.
"""
import hashlib
import heapq
import html
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone

SCHEMA_VERSION = 2
NODE_TYPES = ("concept", "entity", "formula", "process", "example",
              "mistake", "question")
EDGE_TYPES = ("is-a", "part-of", "causes", "requires", "contrasts",
              "example-of", "formula-for", "increases", "decreases",
              "depends-on", "used-for", "related-to")
MEMORY_KINDS = ("semantic", "episodic", "procedural")
MAX_NODES = 4000
MAX_EDGES = 12000
VECTOR_DIM = 64
# Freshness half-life in days per node type: facts about processes and
# formulas age slowly, examples/questions faster, episodic fastest.
_HALF_LIFE = {"concept": 365, "entity": 365, "formula": 720, "process": 540,
              "example": 180, "mistake": 270, "question": 120}
_RELATION_ALIASES = {"is_a": "is-a", "is": "is-a", "part_of": "part-of",
                     "depends_on": "depends-on", "used_for": "used-for",
                     "example_of": "example-of", "formula_for": "formula-for",
                     "needs": "requires", "require": "requires",
                     "vs": "contrasts", "versus": "contrasts",
                     "related": "related-to", "related_to": "related-to"}
# Hinglish <-> English aliases for common study/science words, so a node
# learned as "photosynthesis" is found by "prakash sanshleshan" too.
HINGLISH_ALIASES = {
    "photosynthesis": ["prakash sanshleshan", "prakash-sanshleshan"],
    "gravity": ["gurutvakarshan", "gurutva"],
    "force": ["bal"], "energy": ["urja"], "heat": ["garmi", "taap"],
    "electricity": ["bijli", "vidyut"], "current": ["dhara"],
    "water": ["paani", "jal"], "cell": ["koshika"],
    "triangle": ["tribhuj"], "circle": ["vritt", "gola"],
    "equation": ["samikaran"], "fraction": ["bhinn"],
    "velocity": ["veg"], "acceleration": ["tvaran"],
    "exam": ["pariksha"], "question": ["sawal", "prashn"],
    "answer": ["jawab", "uttar"], "chapter": ["adhyay"],
    "formula": ["sutra"], "example": ["udaharan", "misaal"],
    "mistake": ["galti"], "process": ["prakriya"],
    "atom": ["parmanu"], "molecule": ["anu"],
    "temperature": ["taapmaan"], "pressure": ["daab"],
    "light": ["roshni", "prakash"], "sound": ["awaaz", "dhwani"],
    "plant": ["paudha"], "earth": ["dharti", "prithvi"],
    "sun": ["suraj", "surya"], "moon": ["chaand", "chandrama"],
}
_REVERSE_ALIASES = {alias: canon for canon, aliases in HINGLISH_ALIASES.items()
                    for alias in aliases}


def _now():
    return datetime.now(timezone.utc)


def normalize(label):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ",
                                      str(label or "").lower())).strip()


def canonical_label(label):
    """Resolve Hinglish aliases to the canonical (English) label."""
    return _REVERSE_ALIASES.get(normalize(label), str(label or "").strip())


def node_id(label):
    return hashlib.sha1(normalize(canonical_label(label)).encode()
                        ).hexdigest()[:12]


def empty_graph():
    return {"schema_version": SCHEMA_VERSION, "nodes": {}, "edges": [],
            "communities": [], "updated_at": _now().isoformat()}


# ------------------------------------------------------------------ typing
def classify_node(label, context=""):
    text = f"{label} {context}".strip()
    low = text.lower()
    if str(label).strip().endswith("?"):
        return "question"
    if re.search(r"=\s*[^=]|[a-z]\s*=\s*[a-z0-9]|\\frac|\bformula\b.*=", low) \
            or re.fullmatch(r"[A-Za-z0-9_+\-*/^(). =]{3,40}", str(label)) \
            and "=" in str(label):
        return "formula"
    if re.search(r"\b(common mistake|mistake|error|galti|wrong|avoid)\b", low):
        return "mistake"
    if re.search(r"\b(for example|e\.g\.|example|udaharan)\b", low):
        return "example"
    if re.search(r"\b(step \d|steps|process|prakriya|how to|procedure|"
                 r"mechanism|method)\b", low):
        return "process"
    words = str(label).split()
    if words and all(w[:1].isupper() for w in words if w.isalpha()) \
            and len(words) <= 4 and not re.search(
                r"\b(the|of|and|in)\b", low):
        return "entity"
    return "concept"


def memory_kind(node_type, label="", context=""):
    if node_type in ("process", "formula"):
        return "procedural"
    if re.search(r"\b(19|20)\d{2}\b|\b(yesterday|today|last|event|"
                 r"happened|discovered in)\b", f"{label} {context}".lower()):
        return "episodic"
    return "semantic"


def hashed_vector(text, dim=VECTOR_DIM):
    """Sparse hashed embedding: word + trigram features, L2-normalised.
    No model download; good enough for entity resolution/similarity."""
    if not isinstance(dim, int) or dim <= 0:
        raise ValueError("vector dimension must be a positive integer")
    vec = {}
    norm = normalize(text)
    features = norm.split() + [norm[i:i + 3] for i in range(len(norm) - 2)]
    for feat in features:
        if not feat.strip():
            continue
        digest = hashlib.md5(feat.encode()).digest()
        index = int.from_bytes(digest[:2], "little") % dim
        sign = 1.0 if digest[2] % 2 == 0 else -1.0
        vec[index] = vec.get(index, 0.0) + sign
    length = math.sqrt(sum(v * v for v in vec.values())) or 1.0
    return {str(k): round(v / length, 4) for k, v in vec.items() if v}


def cosine(a, b):
    if not a or not b:
        return 0.0
    small, big = (a, b) if len(a) < len(b) else (b, a)
    return sum(v * big.get(k, 0.0) for k, v in small.items())


def aliases_for(label):
    canon = normalize(canonical_label(label))
    out = {normalize(label)}
    out.update(HINGLISH_ALIASES.get(canon, []))
    if canon in _REVERSE_ALIASES:
        out.add(_REVERSE_ALIASES[canon])
    words = canon.split()
    if len(words) > 1:  # acronym alias: "molar conductance" -> "mc"
        out.add("".join(w[0] for w in words if w))
    return sorted(a for a in out if a and a != canon)


# --------------------------------------------------------------- freshness
def _parse_time(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(
            tzinfo=timezone.utc)
    except Exception:
        return None


def freshness(item, now=None):
    """1.0 fresh -> decays by half-life of the node/edge type."""
    seen = _parse_time(item.get("last_seen") or item.get("updated_at")
                       or item.get("learned_at"))
    if seen is None:
        return 0.5
    age_days = max(0.0, ((now or _now()) - seen).total_seconds() / 86400)
    half = _HALF_LIFE.get(item.get("type", "concept"), 365)
    if item.get("memory") == "episodic":
        half = min(half, 90)
    return round(0.5 ** (age_days / half), 4)


def effective_confidence(item, now=None):
    return round(float(item.get("confidence", 0.5)) * (
        0.5 + 0.5 * freshness(item, now)), 4)


# ----------------------------------------------------------------- migrate
def _edge_id(frm, relation, to):
    return hashlib.sha1(f"{frm}|{relation}|{to}".encode()).hexdigest()[:12]


def _typed_relation(relation):
    rel = str(relation or "related-to").strip().lower()
    rel = _RELATION_ALIASES.get(rel, rel.replace("_", "-"))
    return rel if rel in EDGE_TYPES else "related-to"


def migrate(graph):
    """v1 (or partial/foreign) graph -> v2, in place-safe (returns new).
    Idempotent: migrating a v2 graph only fills missing fields."""
    graph = graph if isinstance(graph, dict) else {}
    out = empty_graph()
    out["updated_at"] = graph.get("updated_at") or out["updated_at"]
    raw_nodes = graph.get("nodes") or {}
    if isinstance(raw_nodes, list):  # some exporters use a list
        raw_nodes = {n.get("id") or node_id(n.get("label", "")): n
                     for n in raw_nodes if isinstance(n, dict)}
    for raw in raw_nodes.values():
        if not isinstance(raw, dict) or not raw.get("label"):
            continue
        node = _make_node(raw["label"], raw.get("sources") or
                          ([raw["source"]] if raw.get("source") else []),
                          confidence=raw.get("confidence", 0.6),
                          node_type=raw.get("type"), context=raw.get("context", ""))
        for key in ("first_seen", "last_seen", "version", "aliases",
                    "memory", "community"):
            if raw.get(key) is not None:
                node[key] = raw[key]
        existing = out["nodes"].get(node["id"])
        if existing:  # entity resolution during migration
            _merge_node_into(existing, node)
        else:
            out["nodes"][node["id"]] = node
    for raw in graph.get("edges") or []:
        if not isinstance(raw, dict):
            continue
        subject = raw.get("subject") or raw.get("from_label") or ""
        obj = raw.get("object") or raw.get("to_label") or ""
        if not subject and raw.get("from") in out["nodes"]:
            subject = out["nodes"][raw["from"]]["label"]
        if not obj and raw.get("to") in out["nodes"]:
            obj = out["nodes"][raw["to"]]["label"]
        if not subject or not obj:
            continue
        edge, _conflict = _upsert_edge(
            out, subject, raw.get("relation") or raw.get("type"), obj,
            (raw.get("sources") or [""])[0],
            confidence=raw.get("confidence"), weight=raw.get("weight"),
            evidence=raw.get("evidence_count") or raw.get("evidence") or 1)
        for key in ("learned_at", "updated_at", "status", "feedback"):
            if raw.get(key) is not None:
                edge[key] = raw[key]
        if raw.get("conflict"):
            edge["conflict"] = True
    out["communities"] = graph.get("communities") or []
    resolve_contradictions(out)
    return out


def _make_node(label, sources, confidence=0.6, node_type=None, context=""):
    label = canonical_label(label)
    ntype = node_type if node_type in NODE_TYPES else classify_node(
        label, context)
    now = _now().isoformat()
    return {"id": node_id(label), "label": label, "type": ntype,
            "memory": memory_kind(ntype, label, context),
            "aliases": aliases_for(label),
            "confidence": round(min(0.98, max(0.05, float(confidence))), 4),
            "version": 1, "first_seen": now, "last_seen": now,
            "sources": list(dict.fromkeys(s for s in sources if s))[:8],
            "vector": hashed_vector(label + " " + context),
            "community": None}


def _merge_node_into(target, other):
    target["confidence"] = round(min(0.98, max(target["confidence"],
                                               other["confidence"]) + 0.02), 4)
    target["version"] = target.get("version", 1) + other.get("version", 1)
    target["aliases"] = sorted(set(target.get("aliases", [])) |
                               set(other.get("aliases", [])) |
                               {normalize(other["label"])})
    target["sources"] = list(dict.fromkeys(
        target.get("sources", []) + other.get("sources", [])))[:8]
    if (other.get("last_seen") or "") > (target.get("last_seen") or ""):
        target["last_seen"] = other["last_seen"]
    if (other.get("first_seen") or "9999") < (target.get("first_seen") or ""):
        target["first_seen"] = other["first_seen"]
    return target


def find_node(graph, label):
    """Entity resolution: exact id, alias, then vector similarity."""
    nodes = graph.get("nodes", {})
    nid = node_id(label)
    if nid in nodes:
        return nodes[nid]
    wanted = normalize(label)
    for node in nodes.values():
        if wanted in node.get("aliases", []) or \
                normalize(node["label"]) == wanted:
            return node
    vec = hashed_vector(label)
    best, best_score = None, 0.0
    for node in nodes.values():
        score = cosine(vec, node.get("vector", {}))
        if score > best_score:
            best, best_score = node, score
    return best if best_score >= 0.92 else None


def upsert_node(graph, label, source="", confidence=0.6, node_type=None,
                context=""):
    existing = find_node(graph, label)
    if existing is not None:
        existing["last_seen"] = _now().isoformat()
        existing["version"] = existing.get("version", 1) + 1
        existing["confidence"] = round(min(
            0.98, existing["confidence"] + 0.05), 4)
        if source and source not in existing["sources"]:
            existing["sources"] = (existing["sources"] + [source])[-8:]
        alias = normalize(label)
        if alias != normalize(existing["label"]) and \
                alias not in existing["aliases"]:
            existing["aliases"].append(alias)
        return existing
    node = _make_node(label, [source] if source else [], confidence,
                      node_type, context)
    graph.setdefault("nodes", {})[node["id"]] = node
    return node


def _upsert_edge(graph, subject, relation, obj, source="", confidence=None,
                 weight=None, evidence=1):
    relation = _typed_relation(relation)
    frm = upsert_node(graph, subject, source)
    to = upsert_node(graph, obj, source)
    now = _now().isoformat()
    conflict = False
    for edge in graph.setdefault("edges", []):
        if edge["from"] == frm["id"] and edge["type"] == relation:
            if edge["to"] == to["id"]:
                edge["evidence_count"] += int(evidence)
                edge["confidence"] = round(min(
                    0.98, edge["confidence"] + 0.08), 4)
                edge["weight"] = round(min(1.0, edge["weight"] + 0.1), 4)
                edge["updated_at"] = now
                if source and source not in edge["sources"]:
                    edge["sources"] = (edge["sources"] + [source])[-8:]
                return edge, False
            if relation in ("is-a", "formula-for", "part-of"):
                conflict = True
                edge["conflict"] = True
    conf = confidence if confidence is not None else (0.45 if conflict else 0.65)
    edge = {"id": _edge_id(frm["id"], relation, to["id"]),
            "from": frm["id"], "to": to["id"],
            "subject": frm["label"], "object": to["label"],
            "type": relation, "relation": relation,
            "weight": round(min(1.0, float(weight)) if weight else
                            0.4 + 0.5 * float(conf), 4),
            "confidence": round(min(0.98, max(0.05, float(conf))), 4),
            "evidence_count": int(evidence), "conflict": conflict,
            "status": "active", "feedback": 0,
            "sources": [source] if source else [],
            "learned_at": now, "updated_at": now}
    graph["edges"].append(edge)
    if conflict:
        resolve_contradictions(graph)
    return edge, conflict


def upsert_edge(graph, subject, relation, obj, source=""):
    return _upsert_edge(graph, subject, relation, obj, source)


def resolve_contradictions(graph):
    """For same from+type with different targets: highest
    evidence x confidence x freshness wins; losers become 'superseded'
    (kept for history, excluded from reasoning). Returns resolved count."""
    groups = defaultdict(list)
    for edge in graph.get("edges", []):
        if edge.get("type") in ("is-a", "formula-for", "part-of"):
            groups[(edge["from"], edge["type"])].append(edge)
    resolved = 0
    for edges in groups.values():
        targets = {e["to"] for e in edges}
        if len(targets) < 2:
            continue
        ranked = sorted(edges, key=lambda e: (
            e.get("evidence_count", 1) * effective_confidence(e) *
            e.get("weight", 0.5)), reverse=True)
        winner = ranked[0]
        for edge in edges:
            edge["conflict"] = True
            new_status = "active" if edge is winner else "superseded"
            if edge.get("status") != new_status:
                edge["status"] = new_status
                resolved += 1
    return resolved


# ---------------------------------------------------------------- feedback
def feedback(graph, subject, relation, obj, positive=True, amount=0.15):
    """Hebbian update from audit/user correction: strengthen or weaken."""
    frm, to = find_node(graph, subject), find_node(graph, obj)
    if not frm or not to:
        return None
    relation = _typed_relation(relation)
    for edge in graph.get("edges", []):
        if edge["from"] == frm["id"] and edge["to"] == to["id"] and \
                edge["type"] == relation:
            delta = amount if positive else -amount
            edge["weight"] = round(min(1.0, max(0.02,
                                                edge["weight"] + delta)), 4)
            edge["confidence"] = round(min(0.98, max(0.05,
                                                      edge["confidence"] +
                                                      delta / 2)), 4)
            edge["feedback"] = edge.get("feedback", 0) + (1 if positive else -1)
            edge["updated_at"] = _now().isoformat()
            if positive and edge.get("status") == "superseded":
                edge["status"] = "active"
                resolve_contradictions(graph)
            return edge
    return None


# -------------------------------------------------------------- communities
def build_communities(graph, rounds=6):
    """Bounded label propagation; each cluster gets an extractive summary
    (its strongest nodes + dominant relation)."""
    nodes = graph.get("nodes", {})
    neighbours = defaultdict(list)
    for edge in graph.get("edges", []):
        if edge.get("status") == "superseded":
            continue
        neighbours[edge["from"]].append((edge["to"], edge["weight"]))
        neighbours[edge["to"]].append((edge["from"], edge["weight"]))
    labels = {nid: nid for nid in nodes}
    for _ in range(rounds):
        changed = False
        for nid in sorted(nodes):
            votes = Counter()
            for other, weight in neighbours.get(nid, []):
                votes[labels[other]] += weight
            if votes:
                best = max(sorted(votes), key=lambda k: votes[k])
                if labels[nid] != best:
                    labels[nid] = best
                    changed = True
        if not changed:
            break
    clusters = defaultdict(list)
    for nid, label in labels.items():
        clusters[label].append(nid)
    communities = []
    for index, (_label, members) in enumerate(sorted(
            clusters.items(), key=lambda kv: -len(kv[1]))):
        members.sort(key=lambda nid: -nodes[nid]["confidence"])
        for nid in members:
            nodes[nid]["community"] = index
        relations = Counter(e["type"] for e in graph.get("edges", [])
                            if e["from"] in members and e["to"] in members)
        top = [nodes[nid]["label"] for nid in members[:5]]
        communities.append({
            "id": index, "size": len(members), "members": members[:200],
            "top_concepts": top,
            "dominant_relation": relations.most_common(1)[0][0]
            if relations else None,
            "summary": ("Cluster around " + ", ".join(top[:3]) +
                        (f"; mostly {relations.most_common(1)[0][0]} links."
                         if relations else "."))})
    graph["communities"] = communities
    return communities


# ------------------------------------------------------------------ prune
def prune(graph, max_nodes=MAX_NODES, max_edges=MAX_EDGES):
    """Weak-laptop bounds: drop stale/weak edges first, then orphan weak
    nodes. Strong, fresh, well-connected memory always survives."""
    edges = graph.get("edges", [])
    edges.sort(key=lambda e: (e.get("status") != "superseded",
                              e.get("weight", 0) * effective_confidence(e)),
               reverse=True)
    kept_edges = [e for e in edges
                  if e.get("weight", 0) >= 0.03 or
                  e.get("status") == "superseded"][:max_edges]
    graph["edges"] = kept_edges
    nodes = graph.get("nodes", {})
    if len(nodes) > max_nodes:
        degree = Counter()
        for edge in kept_edges:
            degree[edge["from"]] += 1
            degree[edge["to"]] += 1
        ranked = sorted(nodes.values(), key=lambda n: (
            degree[n["id"]] * 2 + effective_confidence(n) * 3 +
            freshness(n)), reverse=True)
        keep = {n["id"] for n in ranked[:max_nodes]}
        graph["nodes"] = {nid: n for nid, n in nodes.items() if nid in keep}
        graph["edges"] = [e for e in kept_edges
                          if e["from"] in keep and e["to"] in keep]
    graph["updated_at"] = _now().isoformat()
    return graph


def dedupe(graph):
    """Merge nodes that entity-resolution now sees as the same."""
    merged = 0
    nodes = list(graph.get("nodes", {}).values())
    alias_owner = {}
    remap = {}
    for node in nodes:
        keys = [normalize(node["label"])] + node.get("aliases", [])
        owner = next((alias_owner[k] for k in keys if k in alias_owner), None)
        if owner and owner != node["id"]:
            remap[node["id"]] = owner
            _merge_node_into(graph["nodes"][owner], node)
            merged += 1
        else:
            for key in keys:
                alias_owner.setdefault(key, node["id"])
    if remap:
        for nid in remap:
            graph["nodes"].pop(nid, None)
        seen = {}
        edges = []
        for edge in graph.get("edges", []):
            edge["from"] = remap.get(edge["from"], edge["from"])
            edge["to"] = remap.get(edge["to"], edge["to"])
            if edge["from"] == edge["to"]:
                continue
            key = (edge["from"], edge["type"], edge["to"])
            if key in seen:
                seen[key]["evidence_count"] += edge.get("evidence_count", 1)
                continue
            seen[key] = edge
            edges.append(edge)
        graph["edges"] = edges
    return merged


# --------------------------------------------------------------- reasoning
def _adjacency(graph):
    adj = defaultdict(list)
    for edge in graph.get("edges", []):
        if edge.get("status") == "superseded":
            continue
        cost = -math.log(max(0.02, edge.get("weight", 0.5) *
                               effective_confidence(edge)))
        adj[edge["from"]].append((edge["to"], edge, cost))
        adj[edge["to"]].append((edge["from"], edge, cost + 0.3))
    return adj


def find_path(graph, start_label, end_label, max_hops=5):
    """Weighted multi-hop path (Dijkstra). Returns steps or None."""
    start, end = find_node(graph, start_label), find_node(graph, end_label)
    if not start or not end:
        return None
    if start["id"] == end["id"]:
        return {"path": [start["label"]], "steps": [], "hops": 0,
                "strength": 1.0}
    adj = _adjacency(graph)
    dist = {start["id"]: 0.0}
    prev = {}
    queue = [(0.0, 0, start["id"])]
    while queue:
        cost, hops, nid = heapq.heappop(queue)
        if nid == end["id"]:
            break
        if cost > dist.get(nid, 1e18) or hops >= max_hops:
            continue
        for other, edge, step_cost in adj.get(nid, []):
            new_cost = cost + step_cost
            if new_cost < dist.get(other, 1e18):
                dist[other] = new_cost
                prev[other] = (nid, edge)
                heapq.heappush(queue, (new_cost, hops + 1, other))
    if end["id"] not in prev:
        return None
    steps, cursor = [], end["id"]
    while cursor != start["id"]:
        before, edge = prev[cursor]
        steps.append({"from": graph["nodes"][before]["label"],
                      "relation": edge["type"],
                      "to": graph["nodes"][cursor]["label"],
                      "weight": edge["weight"],
                      "confidence": effective_confidence(edge)})
        cursor = before
    steps.reverse()
    return {"path": [start["label"]] + [s["to"] for s in steps],
            "steps": steps, "hops": len(steps),
            "strength": round(math.exp(-dist[end["id"]]), 4)}


def explain(graph, label, limit=12):
    node = find_node(graph, label)
    if not node:
        return None
    outgoing, incoming = [], []
    for edge in graph.get("edges", []):
        row = {"relation": edge["type"], "weight": edge["weight"],
               "confidence": effective_confidence(edge),
               "status": edge.get("status", "active"),
               "evidence": edge.get("evidence_count", 1)}
        if edge["from"] == node["id"]:
            row["to"] = graph["nodes"].get(edge["to"], {}).get("label", "?")
            outgoing.append(row)
        elif edge["to"] == node["id"]:
            row["from"] = graph["nodes"].get(edge["from"], {}).get("label", "?")
            incoming.append(row)
    outgoing.sort(key=lambda r: -r["weight"])
    incoming.sort(key=lambda r: -r["weight"])
    community = next((c for c in graph.get("communities", [])
                      if c["id"] == node.get("community")), None)
    return {"label": node["label"], "type": node["type"],
            "memory": node.get("memory"), "aliases": node.get("aliases", []),
            "confidence": effective_confidence(node),
            "freshness": freshness(node), "sources": node.get("sources", []),
            "outgoing": outgoing[:limit], "incoming": incoming[:limit],
            "community_summary": community["summary"] if community else None}


def mentioned_nodes(graph, question, limit=4):
    q = " " + normalize(question) + " "
    hits = []
    for node in graph.get("nodes", {}).values():
        names = [normalize(node["label"])] + node.get("aliases", [])
        for name in names:
            if len(name) >= 3 and f" {name} " in q:
                hits.append((len(name), node))
                break
    hits.sort(key=lambda pair: -pair[0])
    return [node for _len, node in hits[:limit]]


def reason_context(graph, question, max_lines=8):
    """Multi-hop grounding lines for the answer prompt: direct facts about
    mentioned concepts + paths connecting them. Empty when graph is thin."""
    if not graph or not graph.get("edges"):
        return ""
    mentioned = mentioned_nodes(graph, question)
    if not mentioned:
        return ""
    lines = []
    for node in mentioned[:3]:
        info = explain(graph, node["label"], limit=4)
        for row in info["outgoing"][:3]:
            if row["status"] != "superseded":
                lines.append(f"{node['label']} {row['relation']} {row['to']}.")
    for i in range(len(mentioned)):
        for j in range(i + 1, len(mentioned)):
            path = find_path(graph, mentioned[i]["label"],
                             mentioned[j]["label"])
            if path and path["hops"] >= 2:
                chain = " -> ".join(
                    f"{s['from']} [{s['relation']}] {s['to']}"
                    for s in path["steps"])
                lines.append(f"Connection: {chain}.")
    lines = list(dict.fromkeys(lines))[:max_lines]
    return ("Knowledge graph (learned memory):\n" + "\n".join(lines)
            if lines else "")


def similar(graph, label, limit=5):
    vec = hashed_vector(label)
    scored = [(cosine(vec, n.get("vector", {})), n["label"])
              for n in graph.get("nodes", {}).values()
              if normalize(n["label"]) != normalize(label)]
    return [{"label": name, "score": round(score, 4)}
            for score, name in sorted(scored, reverse=True)[:limit]
            if score > 0.1]


# ------------------------------------------------------------------ ingest
_PATTERNS = [
    (re.compile(r"^(.{2,60}?)\s+is\s+(?:a|an|the)\s+(.{2,80}?)[.!]?$"), "is-a"),
    (re.compile(r"^(.{2,60}?)\s+is\s+(?:a\s+)?part of\s+(.{2,80}?)[.!]?$"),
     "part-of"),
    (re.compile(r"^(.{2,60}?)\s+(?:requires|needs|depends on)\s+(.{2,80}?)[.!]?$"),
     "requires"),
    (re.compile(r"^(.{2,60}?)\s+(?:causes|leads to|results in)\s+(.{2,80}?)[.!]?$"),
     "causes"),
    (re.compile(r"^(.{2,60}?)\s+(?:increases|raises)\s+(.{2,80}?)[.!]?$"),
     "increases"),
    (re.compile(r"^(.{2,60}?)\s+(?:decreases|lowers|reduces)\s+(.{2,80}?)[.!]?$"),
     "decreases"),
    (re.compile(r"^(.{2,60}?)\s+(?:is used for|is used to)\s+(.{2,80}?)[.!]?$"),
     "used-for"),
    (re.compile(r"^(.{2,60}?)\s+(?:differs from|is different from|unlike)\s+(.{2,80}?)[.!]?$"),
     "contrasts"),
    (re.compile(r"^(.{2,60}?)\s+is an example of\s+(.{2,80}?)[.!]?$"),
     "example-of"),
]


def extract_typed_relations(text):
    triples = []
    for sent in re.split(r"(?<=[.!?])\s+", str(text or "").replace("\n", " ")):
        sent = re.sub(r"\s+", " ", sent).strip()
        if not 15 <= len(sent) <= 220:
            continue
        formula = re.match(r"^(.{2,50}?)\s+formula is\s+(.{2,60}?)[.!]?$", sent)
        if formula:
            triples.append((formula.group(2).strip(" ,"), "formula-for",
                            formula.group(1).strip(" ,")))
            continue
        for pattern, relation in _PATTERNS:
            match = pattern.match(sent)
            if match:
                subject = re.sub(r"\[\s*\d+\s*\]", "", match.group(1)).strip(" ,")
                obj = re.sub(r"\[\s*\d+\s*\]", "", match.group(2)).strip(" ,")
                bad = ("," in subject or re.search(
                    r"(?i)\b(these|those|this|that|some|many|most|it|they|"
                    r"although|however|overall)\b", subject))
                if (not bad and 1 <= len(subject.split()) <= 6
                        and subject[:1].isupper()
                        and 2 <= len(obj.split()) <= 12):
                    triples.append((subject, relation, obj))
                break
    return triples


def ingest(graph, text, source="", concepts=None):
    """Learn typed nodes/edges from studied text. Returns (nodes, edges,
    conflicts) added/refreshed."""
    graph = migrate(graph) if graph.get("schema_version") != SCHEMA_VERSION \
        else graph
    added_nodes = 0
    for concept in concepts or []:
        before = len(graph["nodes"])
        upsert_node(graph, concept, source, context=str(text)[:200])
        added_nodes += len(graph["nodes"]) - before
    added_edges = conflicts = 0
    for subject, relation, obj in extract_typed_relations(text):
        before = len(graph["edges"])
        _edge, conflict = _upsert_edge(graph, subject, relation, obj, source)
        added_edges += len(graph["edges"]) - before
        conflicts += 1 if conflict else 0
    dedupe(graph)
    prune(graph)
    build_communities(graph)
    graph["updated_at"] = _now().isoformat()
    return graph, added_nodes, added_edges, conflicts


# ------------------------------------------------------------ merge / sync
def merge_graphs(a, b):
    """Cloud-sync union of two graphs (either version): nodes merge by
    entity resolution, edges by identity, evidence adds up."""
    out = migrate(a)
    other = migrate(b)
    for node in other["nodes"].values():
        merged = upsert_node(out, node["label"],
                             (node.get("sources") or [""])[0],
                             confidence=node["confidence"],
                             node_type=node["type"])
        _merge_node_into(merged, node)
    for edge in other["edges"]:
        subject = other["nodes"].get(edge["from"], {}).get("label")
        obj = other["nodes"].get(edge["to"], {}).get("label")
        if subject and obj:
            _upsert_edge(out, subject, edge["type"], obj,
                         (edge.get("sources") or [""])[0],
                         confidence=edge["confidence"],
                         weight=edge["weight"],
                         evidence=edge.get("evidence_count", 1))
    dedupe(out)
    prune(out)
    build_communities(out)
    return out


def stats(graph):
    graph = migrate(graph) if graph.get("schema_version") != SCHEMA_VERSION \
        else graph
    nodes, edges = graph.get("nodes", {}), graph.get("edges", [])
    return {
        "schema_version": SCHEMA_VERSION,
        "nodes": len(nodes), "edges": len(edges),
        "node_types": dict(Counter(n["type"] for n in nodes.values())),
        "edge_types": dict(Counter(e["type"] for e in edges)),
        "memory": dict(Counter(n.get("memory", "semantic")
                               for n in nodes.values())),
        "conflicts": sum(1 for e in edges if e.get("conflict")),
        "superseded": sum(1 for e in edges
                          if e.get("status") == "superseded"),
        "communities": len(graph.get("communities", [])),
        "avg_confidence": round(sum(effective_confidence(n)
                                    for n in nodes.values()) /
                                max(1, len(nodes)), 4),
        "avg_freshness": round(sum(freshness(n) for n in nodes.values()) /
                               max(1, len(nodes)), 4),
        "strongest": [n["label"] for n in sorted(
            nodes.values(), key=lambda n: -effective_confidence(n))[:5]],
    }


# -------------------------------------------------------------------- html
_TYPE_COLORS = {"concept": "#f5c518", "entity": "#ffd95e", "formula": "#ff9f1a",
                "process": "#ffe08a", "example": "#c9a227",
                "mistake": "#e05252", "question": "#9db2ce"}


def render_html(graph, title="Odin neural schema", max_nodes=220):
    """Self-contained visual graph (inline SVG, no CDN): circular layout,
    node size = confidence, colour = type, edge width = weight."""
    graph = migrate(graph) if graph.get("schema_version") != SCHEMA_VERSION \
        else graph
    nodes = sorted(graph.get("nodes", {}).values(),
                   key=lambda n: -effective_confidence(n))[:max_nodes]
    keep = {n["id"] for n in nodes}
    edges = [e for e in graph.get("edges", [])
             if e["from"] in keep and e["to"] in keep][:600]
    size, centre, radius = 960, 480, 400
    pos = {}
    for i, node in enumerate(nodes):
        angle = 2 * math.pi * i / max(1, len(nodes))
        ring = radius if i % 3 else radius * 0.62
        pos[node["id"]] = (centre + ring * math.cos(angle),
                           centre + ring * math.sin(angle))
    parts = [f'<svg viewBox="0 0 {size} {size}" width="100%">']
    for edge in edges:
        x1, y1 = pos[edge["from"]]
        x2, y2 = pos[edge["to"]]
        opacity = 0.12 + 0.5 * edge.get("weight", 0.5)
        dash = ' stroke-dasharray="4 4"' if edge.get("status") == \
            "superseded" else ""
        parts.append(f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" '
                     f'y2="{y2:.0f}" stroke="#f5c518" '
                     f'stroke-opacity="{opacity:.2f}" '
                     f'stroke-width="{0.5 + 2 * edge.get("weight", 0.5):.1f}"'
                     f'{dash}><title>{html.escape(edge["subject"])} '
                     f'{edge["type"]} {html.escape(edge["object"])}</title>'
                     f'</line>')
    for node in nodes:
        x, y = pos[node["id"]]
        r = 4 + 9 * effective_confidence(node)
        parts.append(
            f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r:.1f}" '
            f'fill="{_TYPE_COLORS.get(node["type"], "#f5c518")}">'
            f'<title>{html.escape(node["label"])} ({node["type"]}, '
            f'{node.get("memory", "semantic")})</title></circle>'
            f'<text x="{x + r + 3:.0f}" y="{y + 3:.0f}" fill="#e8e3d5" '
            f'font-size="10">{html.escape(node["label"][:28])}</text>')
    parts.append("</svg>")
    legend = " ".join(
        f'<span style="color:{color}">●</span> {name}'
        for name, color in _TYPE_COLORS.items())
    st = stats(graph)
    return ("<!DOCTYPE html><html><head><meta charset='utf-8'>"
            f"<title>{html.escape(title)}</title></head>"
            "<body style='background:#0b0b0f;color:#e8e3d5;"
            "font-family:system-ui,sans-serif;margin:24px'>"
            f"<h1 style='color:#f5c518'>{html.escape(title)}</h1>"
            f"<p>{st['nodes']} nodes · {st['edges']} edges · "
            f"{st['communities']} communities · schema v{SCHEMA_VERSION}</p>"
            f"<p>{legend}</p>" + "".join(parts) + "</body></html>")


def dumps(graph):
    return json.dumps(migrate(graph), ensure_ascii=False, indent=2)


def loads(text):
    return migrate(json.loads(text))


# ------------------------------------------------------- universal core v1
# One successful schema injected into EVERY Odin AI: the same reasoning /
# study / coding / language / context / instruction / tool / honesty core,
# with the topic schema grafted on top. Depth adapts to model size so a
# 0.6B gets the compact core and 4B/8B get the deep core. The core hash is
# identical across AIs of the same depth - that is the proof of injection.
UNIVERSAL_VERSION = 2
_CORE_AREAS = {
    "reasoning": [
        ("Break problem into parts", "process"),
        ("Check each step", "process"),
        ("Estimate before calculating", "process"),
        ("Common mistake: skipping units", "mistake"),
        ("Verify final answer", "process")],
    "study": [
        ("Active recall", "process"), ("Spaced revision", "process"),
        ("Previous year question patterns", "concept"),
        ("Weak chapter first", "process"),
        ("Common mistake: only reading notes", "mistake")],
    "coding": [
        ("Read the error message", "process"),
        ("Small test case", "example"),
        ("Time complexity", "concept"),
        ("Common mistake: off by one", "mistake"),
        ("Debug step by step", "process")],
    "language": [
        ("Answer in user language", "process"),
        ("Hinglish simple words", "concept"),
        ("Explain simply first", "process")],
    "context": [
        ("Remember previous question", "process"),
        ("Resolve pronoun follow-up", "process"),
        ("Do not repeat previous answer", "process")],
    "instruction": [
        ("Follow exact format", "process"),
        ("Answer every part asked", "process"),
        ("Short answer when asked short", "process")],
    "tool": [
        ("Search web when unsure", "process"),
        ("Use calculator for exact maths", "process"),
        ("Read documents before answering", "process")],
    "honesty": [
        ("Say unknown honestly", "process"),
        ("Never invent facts", "process"),
        ("State specialization limits", "process")],
    # The 8 basic layers of building an AI, in learning order
    # (odin/layers.py): every AI knows the stack it is built from.
    "ai-building": [(f"Layer {i + 1} {name}", "concept")
                    for i, name in enumerate(
                        ["Backend", "LLM", "RAG", "AI Agents", "Evals",
                         "AI System Design", "AI Security",
                         "Deployment"])],
}
_CORE_EDGES = [
    ("Break problem into parts", "requires", "Check each step"),
    ("Estimate before calculating", "contrasts", "Common mistake: skipping units"),
    ("Verify final answer", "requires", "Check each step"),
    ("Active recall", "causes", "Spaced revision"),
    ("Weak chapter first", "requires", "Previous year question patterns"),
    ("Read the error message", "requires", "Debug step by step"),
    ("Small test case", "example-of", "Debug step by step"),
    ("Answer in user language", "requires", "Explain simply first"),
    ("Hinglish simple words", "example-of", "Answer in user language"),
    ("Remember previous question", "requires", "Resolve pronoun follow-up"),
    ("Follow exact format", "requires", "Answer every part asked"),
    ("Search web when unsure", "requires", "Say unknown honestly"),
    ("Never invent facts", "contrasts", "Say unknown honestly"),
    ("Use calculator for exact maths", "example-of", "Verify final answer"),
]
# Deep core (4B/8B): second ring per area.
_CORE_DEEP = {
    "reasoning": [("Counterexample search", "process"),
                  ("Edge case analysis", "process")],
    "study": [("Teach back method", "process"), ("Mock test analysis", "process")],
    "coding": [("Space complexity", "concept"), ("Write tests first", "process")],
    "language": [("Tone matching", "concept")],
    "context": [("Long conversation summary", "process")],
    "instruction": [("Constraint checklist", "process")],
    "tool": [("Compare multiple sources", "process")],
    "honesty": [("Confidence calibration", "concept")],
}
_CORE_DEEP_EDGES = [
    ("Counterexample search", "requires", "Edge case analysis"),
    ("Teach back method", "requires", "Active recall"),
    ("Mock test analysis", "requires", "Weak chapter first"),
    ("Write tests first", "requires", "Small test case"),
    ("Constraint checklist", "requires", "Follow exact format"),
    ("Compare multiple sources", "requires", "Search web when unsure"),
    ("Confidence calibration", "requires", "Never invent facts"),
]


def depth_for_model(model=""):
    """0.6B/1B compact, 1.7B standard, 4B/8B deep."""
    text = str(model or "").lower()
    match = re.search(r"(\d+(?:\.\d+)?)\s*b\b", text)
    size = float(match.group(1)) if match else 1.7
    if size <= 1.0:
        return "compact"
    if size <= 2.5:
        return "standard"
    return "deep"


def universal_core(depth="standard"):
    """The universal schema template as a fresh v2 graph."""
    graph = empty_graph()
    graph["universal"] = {"version": UNIVERSAL_VERSION, "depth": depth}
    for area, nodes in _CORE_AREAS.items():
        area_node = upsert_node(graph, f"{area} skill", "odin-universal",
                                confidence=0.95, node_type="concept",
                                context=f"universal {area}")
        area_node["universal"] = True
        area_node["area"] = area
        chosen = nodes if depth != "compact" or area == "ai-building" else nodes[:4]
        for label, ntype in chosen:
            node = upsert_node(graph, label, "odin-universal",
                               confidence=0.92, node_type=ntype,
                               context=f"universal {area}")
            node["universal"] = True
            node["area"] = area
            _upsert_edge(graph, label, "part-of", f"{area} skill",
                         "odin-universal")
        if depth == "deep":
            for label, ntype in _CORE_DEEP.get(area, []):
                node = upsert_node(graph, label, "odin-universal",
                                   confidence=0.9, node_type=ntype,
                                   context=f"universal {area} deep")
                node["universal"] = True
                node["area"] = area
                _upsert_edge(graph, label, "part-of", f"{area} skill",
                             "odin-universal")
    for subject, relation, obj in _CORE_EDGES:
        if find_node(graph, subject) and find_node(graph, obj):
            _upsert_edge(graph, subject, relation, obj, "odin-universal")
    if depth == "deep":
        for subject, relation, obj in _CORE_DEEP_EDGES:
            _upsert_edge(graph, subject, relation, obj, "odin-universal")
    _layers = [label for label, _ in _CORE_AREAS["ai-building"]]
    for prev, nxt in zip(_layers, _layers[1:]):
        _upsert_edge(graph, nxt, "requires", prev, "odin-universal")
    for edge in graph["edges"]:
        edge["universal"] = True
        edge["weight"] = max(edge["weight"], 0.85)
    build_communities(graph)
    graph["universal"]["hash"] = core_hash(graph)
    return graph


def core_hash(graph):
    """Hash of universal nodes/edges only: same core -> same hash,
    whatever topic is grafted on top."""
    labels = sorted(normalize(n["label"]) for n in graph.get("nodes", {}).values()
                    if n.get("universal"))
    edges = sorted(f"{normalize(e['subject'])}|{e['type']}|"
                   f"{normalize(e['object'])}"
                   for e in graph.get("edges", []) if e.get("universal"))
    return hashlib.sha256(("\n".join(labels + edges)).encode()).hexdigest()[:16]


def graft(graph, topic="", model=""):
    """Inject/refresh the universal core into an AI's graph and graft the
    topic schema on top (topic node linked to study/reasoning skills)."""
    depth = depth_for_model(model)
    out = merge_graphs(graph or empty_graph(), universal_core(depth))
    # merge_graphs may drop universal flags; restore from core labels.
    core_labels = {normalize(n["label"])
                   for n in universal_core(depth)["nodes"].values()}
    for node in out["nodes"].values():
        if normalize(node["label"]) in core_labels:
            node["universal"] = True
    for edge in out["edges"]:
        if normalize(edge["subject"]) in core_labels and \
                normalize(edge["object"]) in core_labels:
            edge["universal"] = True
    if topic:
        topic_label = str(topic).replace("-", " ").strip().title()
        node = upsert_node(out, topic_label, "odin-topic", confidence=0.9,
                           node_type="concept", context="AI topic")
        node["topic_root"] = True
        for skill in ("study skill", "reasoning skill", "honesty skill"):
            if find_node(out, skill):
                _upsert_edge(out, topic_label, "requires", skill, "odin-topic")
    out["universal"] = {"version": UNIVERSAL_VERSION, "depth": depth,
                        "hash": core_hash(out)}
    prune(out)
    build_communities(out)
    return out


def schema_examples(graph, topic="", limit=40):
    """SFT + DPO rows generated from schema paths: teach the model to
    reason along the graph, not just store it."""
    sft, pairs = [], []
    edges = [e for e in graph.get("edges", [])
             if e.get("status") != "superseded"]
    edges.sort(key=lambda e: -e.get("weight", 0))
    verb = {"is-a": "is", "part-of": "is part of", "causes": "causes",
            "requires": "requires", "contrasts": "differs from",
            "example-of": "is an example of", "formula-for": "is the formula for",
            "increases": "increases", "decreases": "decreases",
            "depends-on": "depends on", "used-for": "is used for",
            "related-to": "is related to"}
    for edge in edges[:limit]:
        question = f"How is {edge['subject']} connected to {edge['object']}?"
        answer = (f"{edge['subject']} {verb.get(edge['type'], edge['type'])} "
                  f"{edge['object']}.")
        path = find_path(graph, edge["subject"], edge["object"])
        if path and path["hops"] >= 2:
            answer += " Path: " + " -> ".join(path["path"]) + "."
        sft.append({"prompt": question, "response": answer,
                    "category": "universal-schema", "source": "odin-schema"})
        pairs.append({"prompt": question, "chosen": answer,
                      "rejected": "I don't know about that yet.",
                      "source": "odin-schema"})
    if topic:
        label = str(topic).replace("-", " ").title()
        sft.append({"prompt": f"What are you specialized in?",
                    "response": (f"I am specialized in {label}. I also use a "
                                 "universal reasoning, study, coding and "
                                 "honesty schema for general questions."),
                    "category": "universal-schema", "source": "odin-schema"})
    return sft[:limit], pairs[:limit]


def coverage(graph):
    """Audit measure: universal area coverage + reasoning path strength."""
    graph = migrate(graph) if graph.get("schema_version") != SCHEMA_VERSION \
        else graph
    areas = {}
    for area in _CORE_AREAS:
        areas[area] = bool(find_node(graph, f"{area} skill"))
    probes = [("Break problem into parts", "Verify final answer"),
              ("Active recall", "Weak chapter first"),
              ("Search web when unsure", "Never invent facts"),
              ("Read the error message", "Small test case")]
    paths = [find_path(graph, a, b) for a, b in probes]
    found = [p for p in paths if p]
    return {"universal_version": UNIVERSAL_VERSION,
            "depth": (graph.get("universal") or {}).get("depth"),
            "core_hash": core_hash(graph),
            "areas_covered": sum(areas.values()), "areas_total": len(areas),
            "areas": areas,
            "reasoning_paths": len(found), "reasoning_probes": len(probes),
            "avg_path_strength": round(sum(p["strength"] for p in found) /
                                       max(1, len(found)), 4),
            "ai_layers": _layer_coverage(graph),
            "score": round((sum(areas.values()) / len(areas)) * 0.5 +
                           (len(found) / len(probes)) * 0.3 +
                           _layer_coverage(graph)["score"] * 0.2, 4)}


def _layer_coverage(graph):
    from . import layers as _layers
    return _layers.coverage(graph)
