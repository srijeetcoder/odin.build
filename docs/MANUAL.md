# Odin manual - make a good AI, step by step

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
