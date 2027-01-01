"""Next steps to finish your AI + the simple Odin manual.

After every major process Odin prints this checklist, built from the
AI's real state, so there is never a dead end: every pending step has
the exact menu number or command, and a finished AI says so with the
proof command. Two update paths are kept separate:

  deployed AI -> GitHub deploy repo push -> provider redeploy ->
                 health check -> rollback on failure (auto-update)
  local AI    -> update on this PC (Odin self-update, adapter merge,
                 RAG/schema refresh, restart share/serve)
"""


def build_checklist(topic, name, state):
    """state: integration + job + hunt + deploy facts (all optional)."""
    s = state or {}
    chunks = int(s.get("chunks") or 0)
    rows = int(s.get("train_rows") or 0)
    pending = int(s.get("pending_training_rows") or 0)
    threshold = int(s.get("finetune_threshold") or 50)
    steps = []

    def add(title, done, action):
        steps.append({"title": title, "done": bool(done),
                      "action": action})

    add(f"AI made ({name})", True, "Menu 1 makes a new AI")
    add(f"Taught knowledge ({chunks} RAG chunks)", chunks >= 20,
        f"Menu 11 -> 1 (teacher scrape) or: odin power scrape {topic} "
        "--teacher --count 1000 --train")
    if s.get("hunt_pending"):
        add(f"Link hunt finished ({s.get('hunt_found', 0)} of "
            f"{s.get('hunt_target', 0)} links)", False,
            f"Run again to continue hunting: odin power scrape "
            f"{topic} --teacher --count {s.get('hunt_target', 1000)}")
    if s.get("job_pending"):
        add(f"Scraping finished ({s['job_pending']} pages pending)",
            False, f"odin power scrape {topic} --resume "
                   "(auto-run also continues it hourly)")
    add(f"Training data ready ({rows} rows)", rows >= 50,
        f"Menu 11 -> 1 with training rows ON, then check: "
        f"odin power check-data {topic}")
    if pending and not s.get("finetuned"):
        add(f"Fine-tune ({pending} new rows pending, "
            f"threshold {threshold})", pending < threshold and rows < 50,
            "Menu 4 -> 1 Fine-tune (Colab automatic), or: "
            "odin fine-tune")
    elif pending >= threshold:
        add(f"Re-fine-tune ({pending} new rows since last fine-tune)",
            False, "Menu 4 -> 1, or odin fine-tune; cloud self-learn "
                   "also queues it and the adapter merges on this PC")
    else:
        add("Fine-tuned (adapter merged into local model)",
            s.get("finetuned"),
            "Menu 4 -> 1 Fine-tune; if an adapter is downloaded but "
            "not merged, run: odin merge")
    add("Tested (audit + teacher exam)", s.get("audited"),
        f"odin audit --topic {topic}  and  odin teacher-exam run "
        f"{topic}  (proof: odin proof {topic})")
    add("Self-learning + auto-run ON", s.get("auto_run"),
        "Menu 9 Self-learning, then Menu 10 Auto-run -> ON "
        "(hourly: Odin teaches its AIs again)")
    if s.get("has_deployment"):
        add(f"Deployed AI up to date ({s.get('provider') or 'online'})",
            s.get("deploy_up_to_date"),
            f"odin deploy update {topic}  (pushes to the GitHub "
            "deploy repo, provider redeploys, health check runs, "
            "automatic rollback if it fails)")
    else:
        add("Shared or deployed (optional)", s.get("shared"),
            f"Menu 2 Connect/share, or: odin deploy online {topic} "
            "(Railway/Render/Fly; a 4B AI needs about 8 GB RAM online)")
    return steps


def render_checklist(topic, name, state):
    steps = build_checklist(topic, name, state)
    lines = [f"Next steps to finish {name}:"]
    pending = 0
    for i, step in enumerate(steps, 1):
        mark = "done" if step["done"] else "TODO"
        if not step["done"]:
            pending += 1
        lines.append(f"  {i}. [{mark}] {step['title']}")
        if not step["done"]:
            lines.append(f"       -> {step['action']}")
    if pending == 0:
        lines.append(f"  Finished. Proof any time: odin proof {topic} "
                     f"and odin audit --topic {topic}")
    else:
        lines.append("  Full guide: odin manual")
    return "\n".join(lines)


def update_path(topic, state):
    """Which update path applies to this AI, in one clear block."""
    s = state or {}
    if s.get("has_deployment"):
        return (
            f"{topic} is DEPLOYED ({s.get('provider') or 'online'}"
            f"{', ' + s['url'] if s.get('url') else ''}).\n"
            "Update path: local change -> odin deploy update "
            f"{topic} -> push to GitHub deploy repo "
            f"({s.get('repo') or 'deploy repo'}) -> provider "
            "redeploys -> health check -> automatic rollback if "
            "unhealthy. Auto-run does this hourly when knowledge "
            "changes. Status: odin deploy status " + topic)
    return (
        f"{topic} is LOCAL (this PC only).\n"
        "Update path: auto-run self-updates Odin hourly; new "
        "knowledge lands in RAG/schema immediately; a new adapter "
        "merges on this PC (odin merge) and only goes live if the "
        "audit improves; restart share/serve after updating "
        "(Menu 2). To put it online later: odin deploy online "
        + topic)


MANUAL = """# Odin manual - make a good AI, step by step

Odin is the teacher. You give one topic, Odin builds your own AI on
your PC. No API key is needed to USE your AI. Teacher APIs
(Gemini/Groq/OpenRouter) only help during training.

## 1. Make your AI (5-15 minutes)
Menu 1, or just run: odin
Give one clear topic, for example:
"Offline exam doubt solver for CBSE students with formulas, solved
examples and practice questions."
Odin checks your PC and recommends a model that fits. A weak laptop
(4 GB RAM) should take Qwen3 0.6B or 1.7B. 4B needs about 8 GB RAM.
Worked when: you see "Your AI is ready" and it answers a question.
Common mistake: a vague topic like "AI". Be specific.

## 2. Teach it more (10-60 minutes, optional but powerful)
Menu 11 Power tools -> 1 Parallel scrape -> choose your AI ->
1 Teacher finds links -> 1000 links -> training rows YES.
Odin hunts real links (search + Wikipedia + sitemaps + crawl),
scrapes them, and pushes everything INTO your AI: RAG memory,
training rows and neural schema. Ctrl+C pauses; run again to resume.
Also add your own notes/PDFs from Menu 1 or the connect menu.
Worked when: status shows chunks and training rows growing:
odin power scrape status <AI>
Common mistake: 10000 links first time. Start with 500-1000.

## 3. Check the data (1 minute)
Menu 11 -> 2, or: odin power check-data <AI>
It catches duplicates, leaked secrets and held-out questions.
Worked when: "All checks passed".

## 4. Fine-tune (15-60 minutes on free cloud GPU)
Menu 4 My AIs -> 1 Fine-tune. Colab is automatic and recommended.
Your PC only uploads data; training runs on a free GPU.
Worked when: an adapter downloads and Odin says fine-tuned.
Common mistake: closing the laptop mid-upload. Keep it open once.

## 5. Merge (automatic; old adapters: one command)
New fine-tunes merge automatically into a local model file.
For an older downloaded adapter run: odin merge
Worked when: My AIs shows "fine-tuned" and answers still work
offline with no API key.

## 6. Test it like a judge (5-15 minutes)
odin audit --topic <AI>          (general + topic tests)
odin teacher-exam run <AI>       (teacher asks pillar questions,
                                  teaches weak spots, retests unseen)
odin proof <AI>                  (proves runtime needs no API)
Worked when: audit passes and weak topics are named, not hidden.

## 7. Share or deploy (5-20 minutes)
Menu 2: try-link for friends (your PC must stay on), API key,
MCP, database, SDKs for every language.
Online 24x7: odin deploy online <AI>  (Railway/Render/Fly)
Warning: a 4B AI needs about 8 GB RAM online; free 512 MB tiers
cannot run it. A 0.6B AI fits small servers.
Worked when: the link answers from your phone.

## 8. Keep it learning (one-time setup)
Menu 9 Self-learning -> cloud setup, then Menu 10 Auto-run -> ON.
Every hour Odin teaches its AIs again: cloud learns and
fine-tunes, your PC merges, audit decides accept or rollback,
deployed AIs update themselves.
Worked when: odin auto status shows Enabled: True.

## 9. Update - two paths, do not mix them
Deployed AI: odin deploy update <AI>
  (GitHub deploy repo push -> provider redeploy -> health check ->
  automatic rollback if it fails. Auto-run does this for you.)
Local AI: nothing manual. Auto-run self-updates Odin, new
  knowledge is usable immediately, new adapters merge on your PC.
  Restart share/serve (Menu 2) after a big update.

## 10. Finished checklist
[ ] Answers offline, no API key (odin proof <AI>)
[ ] Audit passes (odin audit --topic <AI>)
[ ] Data checks pass (odin power check-data <AI>)
[ ] Fine-tuned and merged (Menu 4 shows fine-tuned)
[ ] Shared/deployed link answers from another device
[ ] Auto-run ON (odin auto status)
After every process Odin prints "Next steps to finish your AI"
with exactly what is left. Full status any time:
odin power scrape status <AI>   and   odin manual
"""
