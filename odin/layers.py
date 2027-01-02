"""The 8 basic layers of building an AI, in learning order.

Every Odin AI is taught this stack (universal schema + curriculum
training rows) and the "How your AI is made" overview shows it, with
each layer mapped to the Odin component that already does that job
and the honest gap that remains. Basics only - no copied content.
"""

# (name, basics, odin component, honest gap)
LAYERS = [
    ("Backend",
     "The server side: APIs (HTTP/REST), databases, auth, queues and "
     "caching that every AI feature sits on.",
     "Odin local API server (odin serve), API keys, SQLite/Postgres/"
     "MySQL connector, MCP tools.",
     "No managed multi-user backend or rate-limit dashboard yet."),
    ("LLM",
     "How a large language model works: tokens, context window, "
     "embeddings, sampling, and prompting it well.",
     "Local GGUF model via llama.cpp (Qwen/Llama/Gemma/Phi), "
     "model-first prompting with planner/verifier.",
     "Small local models are weaker than frontier cloud models; "
     "quality depends on size chosen."),
    ("RAG",
     "Retrieval-Augmented Generation: chunk documents, index them, "
     "retrieve the right pieces and answer grounded in them.",
     "Advanced local RAG: multi-query, hybrid BM25 + semantic, "
     "reranking, graph multi-hop, self/corrective retry.",
     "Hashed vectors, not a trained embedding model; very large "
     "corpora are capped for weak laptops."),
    ("AI Agents",
     "Agents plan, call tools, observe results and loop until the "
     "task is done, with guardrails on each step.",
     "Self-learning loop, teacher exam loop, auto-run hourly pass, "
     "web search/scrape tools with visible process.",
     "No general multi-agent orchestration; tool set is fixed, "
     "not user-extensible plugins yet."),
    ("Evals",
     "Measuring quality: held-out test sets, graders, hallucination "
     "checks and regression tests before shipping changes.",
     "odin audit (public/held-out), benchmark, teacher exam pillar "
     "scores, accept-only-if-improves rollback.",
     "Judge grading needs a teacher API; offline graders are "
     "rule-based and can miss subtle wrong answers."),
    ("AI System Design",
     "Designing the whole system: model routing, latency, cost, "
     "caching, fallbacks and scaling under real load.",
     "Model-size planning (odin model-plan), cloud train + PC "
     "merge split, hourly workflow, deploy health checks.",
     "No load balancing or multi-region serving; one AI, one "
     "instance by design."),
    ("AI Security",
     "Prompt injection, data leakage, secret handling, tool "
     "permissions and output validation.",
     "Keys never in exports/deploys, SSRF/robots guards on "
     "scraping, secret scans, odin proof runtime-independence.",
     "No formal penetration test or compliance certification; "
     "security is engineered, not audited externally."),
    ("Deployment",
     "Shipping it: packaging, hosting, health checks, updates and "
     "rollback when a release goes wrong.",
     "One-command deploy to Render/Railway/Fly/VPS, share links, "
     "auto-update with health-check rollback.",
     "Free tiers cannot hold big models; real cloud fine-tune "
     "return path still needs end-to-end confirmation."),
]

LAYER_NAMES = [name for name, _, _, _ in LAYERS]


def layer_label(index):
    """Schema node label for a layer, e.g. 'Layer 3 RAG'."""
    if not isinstance(index, int) or not 0 <= index < len(LAYERS):
        raise IndexError("layer index out of range: %r" % (index,))
    return f"Layer {index + 1} {LAYERS[index][0]}"


def training_rows():
    """SFT rows teaching the stack: order, each layer, Odin mapping."""
    order = " -> ".join(LAYER_NAMES)
    rows = [{
        "prompt": "In what order should I learn to build an AI?",
        "response": (f"Learn the 8 basic layers in this order: {order}. "
                     "Backend first because every AI feature needs a "
                     "server; deployment last because you ship only "
                     "after evals and security pass."),
        "category": "ai-building layers", "source": "odin-layers"}]
    for i, (name, basics, component, gap) in enumerate(LAYERS):
        nxt = (f" Next layer: {LAYERS[i + 1][0]}."
               if i + 1 < len(LAYERS) else " It is the final layer.")
        rows.append({
            "prompt": f"What is the {name} layer in building an AI?",
            "response": (f"Layer {i + 1} of 8 is {name}. {basics} "
                         f"In Odin this is: {component} "
                         f"Honest limit: {gap}{nxt}"),
            "category": "ai-building layers", "source": "odin-layers"})
    rows.append({
        "prompt": "How is an AI made in Odin, layer by layer?",
        "response": ("Odin follows the 8 layers: " + "; ".join(
            f"{i + 1}. {name} - {component}"
            for i, (name, _, component, _) in enumerate(LAYERS)) +
            " Teacher APIs only help during training; the finished "
            "AI answers locally or deployed with no external API."),
        "category": "ai-building layers", "source": "odin-layers"})
    return rows


def overview_steps():
    """(title, desc, note) rows for the How your AI is made screen."""
    return [(f"{i + 1}. {name.upper()}", basics,
             f"In Odin: {component}")
            for i, (name, basics, component, _) in enumerate(LAYERS)]


def coverage(graph):
    """Audit measure: all 8 layer nodes present, chain edges in order."""
    from . import schema as _schema
    graph = graph if isinstance(graph, dict) else {}
    present = [bool(_schema.find_node(graph, layer_label(i)))
               for i in range(len(LAYERS))]
    chained = 0
    edges = {(e.get("subject", "").lower(), e.get("object", "").lower())
             for e in graph.get("edges", [])
             if e.get("status") != "superseded"}
    for i in range(len(LAYERS) - 1):
        if (layer_label(i + 1).lower(), layer_label(i).lower()) in edges:
            chained += 1
    return {"layers_present": sum(present), "layers_total": len(LAYERS),
            "layers": dict(zip(LAYER_NAMES, present)),
            "order_links": chained, "order_links_total": len(LAYERS) - 1,
            "score": round((sum(present) / len(LAYERS)) * 0.7 +
                           (chained / (len(LAYERS) - 1)) * 0.3, 4)}
