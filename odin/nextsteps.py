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


def _count(value, default=0):
    """Safe non-negative count from state that may hold strings,
    floats, negatives or junk from older project files."""
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return default


def build_checklist(topic, name, state):
    """state: integration + job + hunt + deploy facts (all optional)."""
    s = state or {}
    chunks = _count(s.get("chunks"))
    rows = _count(s.get("train_rows"))
    pending = _count(s.get("pending_training_rows"))
    threshold = _count(s.get("finetune_threshold"), 50) or 50
    steps = []

    def add(title, done, action):
        steps.append({"title": title, "done": bool(done),
                      "action": action})

    if s.get("teacher_paused"):
        pause = s.get("teacher_pause") or {}
        add(f"PAUSED (paused-teacher): {pause.get('stage', 'making')} - "
            "AI is NOT finished yet", False,
            "Add another strong teacher (Menu 13 Teacher Connector window, or: odin teacher setup) or wait for "
            "quota reset"
            + (f" ({pause['reset_at']})" if pause.get("reset_at") else "")
            + "; work resumes from the checkpoint automatically "
              "(auto-run checks hourly). Odin never builds a weak AI "
              "with a fallback.")
        add(f"AI made ({name})", False,
            "Finishes only with strong-teacher data + teacher exam/audit")
    else:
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



MANUAL = r"""# Odin manual - simple steps

Odin makes your own AI on your PC. You give one topic.
Odin does the rest.

Three words first, in simple language:
- Teacher key: a free key (Gemini, Groq, OpenRouter) that helps
  Odin teach your AI. Needed only to MAKE and TRAIN an AI.
  Your finished AI answers on your PC with no key and no bill.
- Train more (fine-tune): putting knowledge permanently into
  your AI's brain. Until then it answers from its notes, which
  also works.
- Notes and practice examples: what your AI learned. Bigger
  numbers = it studied more. You never edit these by hand.

One rule: Odin never uses a weak teacher. If the teacher's
free limit ends, Odin pauses, keeps your progress safe, and
asks you for another teacher key. Add a key (menu 13) and the
work continues from where it stopped. A paused AI is NOT
finished yet.

This manual as a PDF: press 0 in the menu. It saves
Odin-Manual.pdf in Downloads and opens it.
Any time in terminal: odin manual --pdf

## The menu - which number, when

Type odin. You see this menu. Type a number, press Enter.
Typing exit anywhere brings you back to this menu.

0. Manual - start here (recommended) - first time, or lost.
1. Make your own AI - first time, or a new topic.
2. Share your AI (link for friends, API for apps) - AI is ready
   and others or apps must use it.
3. Talk to your AI (chat and test) - ask it questions.
4. My AIs (see all, train more) - see your AIs, train them.
14. Use your AI's tools (real work, not just chat) - your AI
   does jobs: for a tutor AI, make an answer key, check answer
   sheets, keep a doubt list, make a progress report.
5. Account and keys - sign in, add or remove keys.
6. Work in progress (is training running?) - a job is running
   or stuck.
7. How Odin makes your AI - understand or explain Odin.
8. Full report (for judges) - full details and judge questions.
9. Keep learning (Odin teaches it every hour) - turn on once.
10. Auto-run (everything automatic) - turn on once, forget it.
11. Teach more from the web (advanced) - teach a lot of web
   knowledge, or check training data.
13. Add teacher keys (needed to make/train an AI) - Odin asks
   for a teacher, or the free limit ended. A small black-and-
   white window opens. Sign in with Google on the provider's
   own site, copy the key from its API page, paste it there.
15. Website dashboard (connect this PC) - see your AIs and
   training on the website. Odin works fully without it.
16. Odin Lab (check PC fit, review data, versions, Ollama) -
   advanced: which model fits this PC, approve training
   data, save or go back to an older trained version,
   export to Ollama, teach from weak answers.
12. Exit - you are done.

At the top of the menu Odin always writes one line:
"Next step: ..." - if you are confused, just do that.

## Step 1 - Make your first AI

Situation: no AI yet.
Select: 1. Make your own AI
Then, one by one:
  1. If Odin asks for a teacher key, add one (menu 13 helps).
     A saved key is never asked again.
  2. Odin asks: "Your topic:" - write what your AI should DO.
     Good: "a tutor helper - students ask doubts, teacher gives
     questions, AI makes the answer key and checks answer sheets"
     Bad: "AI"
  3. Name your AI, or just press Enter.
  4. Pick a brain size, or just press Enter. Enter is best for
     your PC. Bigger brain = smarter, slower. Weak laptop:
     small brain. (Type s only if you want a comparison table.)
  5. Wait. Odin downloads the brain, studies your topic, and
     gives your AI its tools. One gold bar shows progress.
Done when: you see "is ready" and how many notes it learned.
Next step: press 3 and ask it a question.
If stuck: read the last line on screen. It says what to do.
Quota ended? Add another teacher key in menu 13, run 1 again.
Your progress is saved, nothing is lost.

## Step 2 - Talk to your AI

Situation: your AI is made.
Select: 3. Talk to your AI (chat and test)
Then: type a question, press Enter. Ask a follow-up too,
like "what is conductance of NaCl?" then "what is it?"
Voice: choose voice chat inside menu 3.
Done when: answers are about your topic and make sense.
Next step: if answers are weak, Step 4 (teach more).
If stuck: type exit to go back to the menu.

## Step 3 - Use your AI's tools (real work)

Situation: your AI should do a job, not only chat.
Select: 14. Use your AI's tools (real work, not just chat)
Then: pick your AI, pick a tool, follow the one question it
asks. Example, tutor AI:
  - Make answer key: paste the questions with answers.
  - Check answer sheet: paste or give the student's sheet
    (a photo/scan works if OCR is installed; Odin tells you
    how if it is not). You get marks per question and a total.
  - Doubt list: save student doubts, mark them solved.
  - Progress report: a simple report you can share.
Other topics get their own tools automatically - a shop AI
gets bill and stock tools, a document AI gets reading and
summary tools. Odin decides from your topic.
Done when: the tool shows its result and saves a report.
Next step: Step 5 (train more) so tools get smarter too.
If stuck: a tool asking for a file wants the full file path,
like C:\Users\you\sheet.jpg - or paste the text instead.

## Step 4 - Teach it more

Situation: answers are thin, or you want deeper knowledge.
Select: 11. Teach more from the web (advanced)
Then: pick WHICH AI, then "Teacher finds links for me", then
how many links:
  100   = quick try, a few minutes
  500   = good round, recommended
  1000  = strong round, about 9-20 minutes
  5000  = deep round, about an hour
  10000 = maximum, overnight job
Press Enter to run. Ctrl+C pauses safely; run again to resume.
Your own notes or PDFs: odin rag add file.pdf
Done when: it says how many new notes and examples were added.
Next step: Step 5.
If stuck: check menu 6. Work in progress (is training running?)

## Step 5 - Train more (make knowledge permanent)

Situation: menu 4 says "new examples still to train", or your
AI is "not trained into its brain yet".
Select: 4. My AIs (see all, train more), then option 1, then
your AI number.
Then: pick where training runs. Colab is recommended and
automatic. If a browser opens, press Runtime, then Run all.
Wait. The trained brain comes back to your PC by itself.
Odin checks it is really better before using it.
Done when: menu 4 says "trained into its brain".
Next step: Step 2 (talk and check), then Step 6 (share).
If stuck: menu 6 shows the job. Keep the laptop open during
upload. Old training downloaded but not applied? odin merge

## Step 6 - Share your AI

Situation: your AI answers well, others must use it.
Select: 2. Share your AI (link for friends, API for apps)
Then pick one:
  - Link for friends: they chat in a browser, no install.
    Your PC must stay on.
  - API for apps: for your own website or app code.
  - Online 24x7 (PC off also works): odin deploy online <AI>
    Warning: a big-brain AI needs a big server. Small brain
    fits small free servers.
Done when: the link answers from your phone.
Next step: Step 7, so it keeps improving alone.
Updates: online AI - odin deploy update <AI> (auto-run does
this hourly). Local AI - nothing to do, auto-run updates it.

## Step 7 - Let Odin keep teaching it

Situation: your AI is made and shared.
Select once: 9. Keep learning (Odin teaches it every hour)
Then select once: 10. Auto-run (everything automatic)
What happens: every hour Odin teaches your AIs again, trains
new knowledge into the brain, checks it is better, and
updates the online copy. PC off? Cloud keeps learning; the
rest finishes when your PC is on again.
Done when: odin auto status shows Enabled: True.
Next step: nothing daily. Talk to it sometimes (Step 2).

## Step 8 - Check quality like a judge

Situation: before a demo, viva, or sharing widely.
Select: 8. Full report (for judges)
Or run:
  odin audit --topic <AI>     tests + weak areas, named
  odin teacher-exam run <AI>  teacher examines, teaches weak
                              spots, retests with new questions
  odin proof <AI>             proves it needs no API key
  odin power check-data <AI>  checks training data is clean
Done when: tests pass and weak areas are named, not hidden.
If weak: Step 4 teach that area, then Step 5. Never patch one
single question; teach the topic.
Select: 7. How Odin makes your AI - to explain Odin itself.

## Step 9 - Keys, account, problems

Situation: sign-in or key problem, or Odin asks for a teacher.
Select: 13. Add teacher keys (needed to make/train an AI)
or 5. Account and keys for sign-in and removing keys.
Keys stay on your PC, hidden, never printed, never uploaded.
Free limit ended is normal. Add one more free teacher key;
Odin continues from the same place. No key = work pauses.
That is by design: Odin never makes a weak AI quietly.
Done when: the key shows "ready" in menu 13.
Next step: run the same step again. Progress was saved.

## Step 10 - Finished checklist

Your AI is fully ready when all are true:
[ ] It talks well about its topic        (menu 3)
[ ] Its tools do real work               (menu 14)
[ ] Menu 4 says "trained into its brain" (Step 5)
[ ] Tests pass, weak areas named         (Step 8)
[ ] Shared link answers from a phone     (Step 6)
[ ] Keep learning + auto-run are ON      (Step 7)
After every job Odin prints "Next steps to finish your AI"
with exactly what is left. Follow that one list.
This manual any time: press 0, or odin manual, or
odin manual --pdf to save Odin-Manual.pdf and open it.

## Licence (simple words)

Odin is proprietary software, Copyright (c) 2026-2027 Srijeet
Chatterjee, all rights reserved. You may use Odin and you own
the AIs and outputs you create with it. You may not copy,
redistribute, sell or modify-and-distribute Odin itself, or
build a competing product from its code, without prior written
permission. Full terms: LICENSE file. Third-party models and
libraries keep their own licences. This note is not legal advice.
"""
