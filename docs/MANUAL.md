# Odin manual - when to select which option, step by step

## The strong-teacher rule (read this first)

Odin has NO weak fallback. Making or training an AI requires a
working strong teacher API (Gemini, Groq or OpenRouter - your own
free key, saved locally, never printed). If the teacher quota is
reached, Odin checkpoints your progress, PAUSES the job
(paused-teacher), tells you which teacher hit its quota, and asks
you for another teacher API key - and keeps asking. If no teacher
is available at all, Odin does not make the AI; work starts when a
teacher is available. When you add a new key, or the quota resets
(auto-run checks hourly), the paused job resumes from its
checkpoint by itself. A paused AI is clearly NOT finished yet.
Your finished AI answers locally with no teacher API and no bill -
the teacher is only for making and teaching, never for answering.

Odin is the teacher. You give one topic, Odin builds your own AI on
your PC. No API key is needed to USE your AI. Teacher APIs
(Gemini/Groq/OpenRouter) only help during training.

Start here (recommended): in the main menu select 0. Manual.
Odin saves this manual as a PDF (Odin-Manual.pdf in your Downloads
folder) and opens it for you automatically.
Read it in the terminal any time with: odin manual.
Save and open the PDF any time with: odin manual --pdf

## Quick map - the main menu (type odin, then a number)

0. Manual - start here (recommended) - select when: first time, or you do not know which option to pick. Saves and opens this manual as a PDF.
1. Make your own AI - select when: first time, or a new topic.
2. Connect / share / integrate your AI (try-link, API, MCP, database) - select when: your AI is ready and others/apps must use it.
3. Test your AI - select when: you want to chat, voice-chat or auto-test it.
4. My AIs (name, model, topic, fine-tuned status) - select when: checking status or fine-tuning.
5. Account (Google sign-in, API keys) - select when: sign-in, keys, logout, open the manual PDF.
6. Ongoing jobs (fine-tuning status) - select when: a job is running or stuck.
7. How your AI is made (visual) - select when: you want to understand or explain Odin.
8. Detailed overview (bullet tech info + judge questions) - select when: judges, viva, or a full report.
9. Self-learning (AI studies new topics itself, auto fine-tune) - select when: your AI should keep getting smarter.
10. Auto-run (everything automatic: hourly sync, merge, deploy, self-update) - select once: turn it ON and forget manual updates.
11. Power tools (optional: parallel scrape, data checks, agent guide, Blood) - select when: teaching lots of web knowledge or checking data.
12. Exit - select when: you are done. Typing exit in any panel also returns to the main menu.
13. Teacher Connector (add strong teacher APIs, grouped, no fallback) - select when: Odin asks for a teacher, quota ended, or you want more teachers. A small black-and-white desktop popup window opens (900x640, like software, not a browser tab; --web forces the web UI): sign in with Google on the provider's own site, create a key in its API section, paste it in the window. Teachers are grouped: Strong (Gemini, Grok, OpenRouter, NVIDIA) for exam/grading/schema/coding; Bulk (Groq, Cloudflare, Cerebras, Cohere) for training data; Search (Tavily, Exa, Brave) for research. No weak fallback: quota end = pause + ask.
14. Odin Lab (experiment: hardware fit, data review, adapter versions, Ollama, flywheel) - select when: you want to check which model fits this PC, approve/reject training rows, save or roll back adapter versions, export your AI to Ollama, or teach from weak real answers.

## Step 1 - First time / no AI yet

Situation: Odin just opened, no AI made yet.
Select: 1. Make your own AI
What happens: Odin checks your PC (RAM/CPU/GPU), recommends a
model that fits, asks for a teacher API key only if none is saved
(masked entry, saved keys are never re-asked), asks ONE topic,
downloads the model, researches the topic, builds RAG memory,
training data and the neural schema, names your AI, and auto-tests
it with a judge report.
Topic tip: be specific. Good: "Offline exam doubt solver for CBSE
students with formulas, solved examples and practice questions."
Bad: "AI".
Model tip: weak laptop (4 GB RAM) -> Qwen3 0.6B or 1.7B.
4B needs about 8 GB RAM and answers stronger but slower.
Done when: you see "Your AI is ready" and it answers a question.
Next step: Step 2 (teach more) or Step 5 (test it).

## Step 2 - AI is made, teach it more knowledge

Situation: your AI exists but answers are thin on its topic.
Select: 11. Power tools -> 1. Parallel web scrape for training
Then: choose WHICH AI -> 1. Teacher finds links for me ->
how many links -> training rows YES -> Enter to run.
What happens: the teacher writes search queries (never fake
links), Odin hunts real links from search + Wikipedia + sitemaps
+ crawl, scrapes pages in parallel, and pushes everything INTO
your AI: RAG chunks (usable in answers immediately), training
rows in train.jsonl, and neural-schema concepts. Ctrl+C pauses;
run again and it resumes - finished pages are never refetched.
How many links?
  100   = quick test, a few minutes. First try.
  500   = good teaching round. Recommended for most AIs.
  1000  = strong round, roughly 9-20 minutes.
  5000  = deep round, about an hour. Let auto-run continue it.
  10000 = maximum, 1.5-3.5 hours, 100-600 MB text. Overnight job.
Your own notes/PDFs: add them from Menu 1 or Menu 2 (connect),
or: odin rag add file.pdf
Done when: odin power scrape status <AI> shows chunks and
training rows growing, and a topic question uses the new knowledge.
Next step: Step 3 (check data), then Step 4 (fine-tune).

## Step 3 - Check the data before training

Situation: after any scrape/teaching round, before fine-tuning.
Select: 11. Power tools -> 2. Training-data property checks
Or command: odin power check-data <AI>
What happens: Odin checks every training row for duplicates,
leaked secrets/API keys, held-out exam questions leaking into
training, bad format and thinking-text leaks.
Done when: "All checks passed".
If it fails: read which rows failed, scrape/teach cleaner sources,
check again. Never fine-tune on failed data.
Next step: Step 4.

## Step 4 - When to fine-tune (make knowledge permanent)

Situation: status says new training rows are pending (about 50+
is the auto threshold), or your AI is not fine-tuned yet.
Select: 4. My AIs -> choose your AI -> 1. Fine-tune
What happens: Colab (recommended, automatic) or Kaggle trains a
LoRA adapter on a free cloud GPU - your PC only uploads data.
The adapter downloads back and merges on YOUR PC into a local
model file. Audit must improve, otherwise Odin rolls back.
Old adapter downloaded but not merged? Run: odin merge
Job running or stuck? Select: 6. Ongoing jobs - it shows status
and auto-fetches the adapter when the job finishes.
Done when: Menu 4 shows "fine-tuned" and answers still work
offline with no API key.
Common mistake: closing the laptop mid-upload. Keep it open once.
Next step: Step 5 (test like a judge).

## Step 5 - When to test (chat, audit, teacher exam)

Situation: after making, teaching or fine-tuning your AI.
Select: 3. Test your AI - chat with it, voice chat, or run the
automated test. Ask basic, topic, Hinglish and follow-up
questions ("what is conductance of NaCl?" then "what is it?").
Deeper proof, run these commands:
  odin audit --topic <AI>       general + topic tests, weak areas named
  odin teacher-exam run <AI>    teacher asks pillar questions,
                                teaches weak spots conceptually,
                                retests with unseen questions
  odin proof <AI>               proves runtime needs no API key
Done when: audit passes and weak topics are named, not hidden.
If answers are weak: back to Step 2 (teach that weak area),
then Step 4. Do not patch single questions.
Next step: Step 6 (share/deploy) or Step 7 (keep learning).

## Step 6 - When to share / integrate / deploy

Situation: your AI answers well and others must use it.
Select: 2. Connect / share / integrate your AI
Inside it you can: make a try-link (friends chat in a browser,
no install, YOUR PC must stay on), create an API key, get MCP
config for Claude Desktop/Cursor, connect a database, and get
SDK code for JavaScript, Python, Rust, PHP and more languages.
Online 24x7 (works with your PC off): odin deploy online <AI>
Pick Railway/Render/Fly; Odin creates the GitHub deploy repo,
pushes, sets keys and health-checks automatically.
Warning: a 4B AI needs about 8 GB RAM online - free 512 MB
tiers cannot run it. A 0.6B AI fits small servers.
Done when: the link answers from your phone/another device.
Next step: Step 7, and Step 8 for updates.

## Step 7 - When to turn ON self-learning and auto-run

Situation: your AI is made; you want it to keep improving alone.
Select once: 9. Self-learning -> cloud setup for your AI.
Then select once: 10. Auto-run -> ON.
What happens: every hour Odin teaches its AIs again. Cloud
learns new topics and fine-tunes an adapter at threshold; your
PC downloads and merges it; audit decides accept or rollback;
deployed AIs update themselves. PC off? Cloud keeps learning,
merge/deploy happens at the next PC auto pass.
Done when: odin auto status shows Enabled: True.
Next step: nothing daily. Just test sometimes (Step 5).

## Step 8 - How updates happen (two paths, do not mix them)

Deployed AI (online on Railway/Render/Fly):
  odin deploy update <AI>
  -> push to the GitHub deploy repo -> provider redeploys ->
  health check -> automatic rollback if unhealthy.
  Auto-run (Step 7) does this hourly when knowledge changes.
  Status: odin deploy status <AI>
Local AI (only on this PC):
  Nothing manual. Auto-run self-updates Odin hourly, new
  knowledge is usable immediately, new adapters merge on your
  PC (odin merge for an old one). Restart share/serve from
  Menu 2 after a big update so friends get the new version.

## Step 9 - When you want to understand or explain to judges

Select: 7. How your AI is made (visual) - general AI layers
(Backend -> LLM -> RAG -> Agents -> Evals -> System Design ->
Security -> Deployment) plus how Odin trains your AI.
Select: 0. Manual - start here (recommended) - this manual as a
PDF, saved to Downloads and opened automatically.
Select: 8. Detailed overview - bullet tech info + judge
questions with answers, saved as detailed-overview.md.
Account/keys problem? Select: 5. Account - Google sign-in,
add/change/forget API keys, voice overview, logout, and
opening the manual PDF.

## Step 10 - Finished checklist (your AI is fully ready when)

[ ] Answers offline, no API key        (odin proof <AI>)
[ ] Audit passes                       (odin audit --topic <AI>)
[ ] Data checks pass                   (odin power check-data <AI>)
[ ] Fine-tuned and merged              (Menu 4 shows fine-tuned)
[ ] Shared/deployed link answers from another device (Menu 2)
[ ] Self-learning + auto-run ON        (odin auto status)
After every process Odin prints "Next steps to finish your AI"
with exactly what is left and the exact menu/command for it.
Full status any time: odin power scrape status <AI>
This manual any time: select 0 in the main menu (recommended),
or run odin manual in the terminal, or odin manual --pdf to save
Odin-Manual.pdf to Downloads and open it automatically.

## Licence (simple words)

Odin is proprietary software, Copyright (c) 2026-2027 Srijeet
Chatterjee, all rights reserved. You may use Odin and you own the
AIs and outputs you create with it. You may not copy, redistribute,
sell or modify-and-distribute Odin itself, or build a competing
product from its code, without prior written permission. Full terms:
LICENSE file in the Odin repository. Third-party models and
libraries keep their own licences. This note is not legal advice.
