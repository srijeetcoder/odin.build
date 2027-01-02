# Odin — Heavy Unknown-User Test Workflow (paste to Claude)

> Purpose: Srijeet pastes this whole file to Claude and Claude runs a heavy,
> honest test of Odin **as an unknown first-time user** — someone who has
> never seen Odin, does not know the menus, and only has the screen in front
> of them. The goal is to find every place a new user gets stuck, confused,
> or misled, and every place Odin claims success it did not earn.
>
> This is a test workflow only. It does not authorise pushing code, changing
> the licence, or recording anyone's keys. Fixes are a separate decision by
> Srijeet after reading the report.

---

## 0. Paste-ready prompt (Srijeet: copy from here)

```text
You are testing Odin, a CLI tool that makes a user's own local AI from just
a topic. Test it as an UNKNOWN first-time user: pretend you have never seen
Odin, never read its code, and do not know what any menu does until the
screen tells you. Follow docs/CLAUDE_TEST_WORKFLOW.md exactly, section by
section, in order. Do not skip sections; if a section cannot run, record
why in the report instead of silently skipping it.

Hard rules:
1. No fake success. "Fine-tuned", "trained", "ready", "deployed", or a
   perfect test score is only true if the LOCAL model itself answered real
   questions and you show the exact question + exact answer. Counts, loss,
   a finished cloud job, or a status label alone prove nothing.
2. Exact evidence. For every step record the exact screen text (copy it,
   do not paraphrase), what you typed, and what happened. Screenshots or
   terminal transcripts where possible.
3. Never print, paste, screenshot, or commit any API key/secret. Masked
   entry only. If a key becomes visible anywhere, stop, record it as a
   Critical bug (without the value), and tell Srijeet to rotate it.
4. No weak fallback is correct behaviour: if teacher quota ends or no
   strong teacher is available, Odin must PAUSE and ask for another
   teacher. If it silently switches to a weaker teacher/model, that is a
   Critical bug. If it pauses correctly, that is a PASS — record it.
5. Core AI must be local. If answers come from a cloud API instead of the
   local model + RAG (or you cannot tell which answered), record it.
6. General fixes only in your suggestions: never propose a patch that
   hard-codes one test question/answer. Every suggestion must work for any
   random question and any AI.
7. Simplicity is a feature. Every confusing word, dead end, or step where
   an unknown user would quit is a bug — log it with the exact text.
8. Do not push to GitHub, publish packages, or change the licence. Test,
   record, report. Srijeet decides fixes.
9. State live vs local for everything: what ran on this PC, what ran in
   cloud (Colab/Kaggle), what was only simulated/mocked. A VM/mock result
   must never be reported as a real-PC result.
10. If Odin asks for something you do not have (key, account, GPU), do not
    invent it. Record the exact screen, mark the step Blocked, and move on.

Deliver the report in the exact format in section 12 of the workflow.
Lead with: overall verdict, top 5 blockers for an unknown user, then the
full section-by-section results.
```

---

## 1. Test setup (record all of this first)

Record in the report header:

- Date/time, tester (Claude session), Odin version (`odin --version` or as
  shown on screen), install method used, OS + version, shell (PowerShell /
  CMD / bash — name it exactly), PC specs Odin detects (RAM/CPU/GPU) vs
  actual specs if known.
- Starting state: clean machine / fresh user profile / existing install?
  Were old AIs, keys, or config present? For a true unknown-user test,
  start clean (fresh `ODIN_HOME` or equivalent if Odin supports it) and
  say exactly how.
- Network: online/offline for each section. Teacher keys available: yes/no
  per provider group (Strong / Bulk / Search) — **names only, never
  values**.
- Which sections were run for real, which were blocked, and why.

Pass condition for setup: the report header lets Srijeet reproduce the test
exactly. Missing environment detail = report defect.

---

## 2. Clean install

As an unknown user following only public instructions (README / install
guide / website if present):

1. Follow the documented install command exactly (pip / npm / install
   script — whichever a new user is told to use). Record exact command,
   exact output, time taken, any error verbatim.
2. Open a **new** terminal (as a real user would) and run `odin`. Record:
   does it start? Is it the new version or a stale cached/PATH version?
   Record the exact first screen.
3. Repeat install/upgrade once (reinstall over itself). Record whether
   version, PATH, and existing data survive correctly.
4. Check auto-installed libraries: did everything needed install at install
   time, or did first use trigger surprise installs/errors? Record exact
   text.
5. Uninstall/reinstall sanity (if documented): record what is removed,
   what remains, and whether the docs said so.

Fail examples: command not found after "successful" install; old version
served from cache; encoding/crash on startup; instructions that assume
knowledge an unknown user does not have.

---

## 3. First run (unknown user, no guidance)

1. Start `odin` with no AI, no keys, no sign-in. Record the **exact** full
   first screen, including header/logo/spear rendering, spacing, colours,
   and whether the header scrolls or is fixed.
2. Answer in the report, as the unknown user: What is this? What do I do
   first? Which number do I press and why? If the screen does not make
   that obvious, log a simplicity bug with the exact text.
3. Check: vertical numbered options, one clear recommended first step,
   `exit` explained, no chunky blocks, no emoji/AI-looking patterns,
   readable on a small terminal window (resize and record).
4. Type wrong things first, like a real user: blank Enter, `abc`, `99`,
   `-1`, `1.5`, spaces, `EXIT`, `quit`, Ctrl+C. Record exact response to
   each. Odin must never crash, hang silently, or lose the menu.
5. From every panel you enter in later sections, type `exit` and confirm
   it returns to the main menu (record any panel where it does not).

---

## 4. Every menu option 0–14

Visit **every** option in order. For each: exact menu label, exact first
screen, what an unknown user thinks it does vs what it actually does, every
sub-option listed, `exit` behaviour, and pass/fail. Do not summarise a menu
you did not open.

| # | Option (expected) | Must verify |
|---|---|---|
| 0 | Manual (recommended) | Saves + opens `Odin-Manual.pdf`; `odin manual` and `odin manual --pdf` also work; PDF is readable, step-by-step, matches the real menus; never appears as a sudden screen after login |
| 1 | Make your own AI | Full flow in §5 |
| 2 | Connect / share / integrate | Try-link, API, library, MCP, database, deploy options each explained in plain words; share lets user choose **which** AI; deployed model named honestly (size actually serving) |
| 3 | Test your AI | Chat, automated test, voice chat (§8) |
| 4 | My AIs | Name, model, topic, fine-tuned status, rename; status honesty (§5.4) |
| 5 | Account | Google sign-in first (recommended), account shown, logout, API keys masked, specific-key deletion, manual PDF access |
| 6 | Ongoing jobs | Every running/paused job visible with status; auto-fetch on completion; stuck job shows next step |
| 7 | How your AI is made | Visual walkthrough understandable to a non-technical user; no false claims |
| 8 | Detailed overview | Bullet tech info + judge Q&A; bullets accurate, not inflated |
| 9 | Self-learning | §10 |
| 10 | Auto-run | §10; ON/OFF state obvious; scheduler actually created |
| 11 | Power tools | §11; optional/Blood features labelled optional and actually work or say so |
| 12 | Exit | Closes cleanly; `exit` works in every panel |
| 13 | Teacher Connector | §6; black-and-white software-like popup (not a browser tab, not gold/black), providers grouped by task |
| 14 | AI tools / capabilities | §7. **If option 14 does not exist yet, record that exactly** ("menu ends at 13; AI tools menu missing") as a finding — do not invent it, and check whether tools are reachable any other way |

Also verify: menu numbers in the manual, help text, and on-screen menu all
agree. Any mismatch is a bug with exact quotes of both.

---

## 5. Make an AI — tutor topic (main flow)

Use this exact topic so results are comparable:
**"Tuition tutor for Class 9–10 Maths and Science"** (name the AI something
clear, e.g. `Tutor AI`). Also note: the AI must still answer general/study
questions somewhat correctly, with a specialisation note — a tutor that
cannot answer basic general questions fails §8.

### 5.1 Creation

1. Menu 1 → record PC check, recommended model + why, model choices offered
   (compatible models only), strength cards only if asked for.
2. Teacher key step: asked only if none saved; masked/starred entry; saved
   key never re-asked; exact text recorded. (Key handling detail in §6.)
3. Topic-only input: how little can the user type and still succeed? Try
   the full topic, then note what happens with a very short topic (`maths`)
   in a second throwaway AI if time permits.
4. Record every question Odin asks, in order, verbatim. Flag any question
   an unknown user cannot answer.
5. Watch the whole build: one clear progress bar with ETA for long steps,
   sub-logs hidden by default, stage names in plain words, no silent hangs
   (record longest silent gap), no question-specific behaviour.
6. Record total time, where time went, and the exact "done" screen —
   including the **required next steps** Odin states (local vs deployed).
   Missing next steps = bug.

### 5.2 What was actually built

- Model name/size actually downloaded and used (exact), RAG/chunks count if
  shown, training rows count if shown — recorded as reported, labelled
  "as reported by Odin", not as proof of quality.
- Capability proposal: did Odin propose tutor tools (§7)? Exact list shown.

### 5.3 Fine-tune flow

1. Start fine-tuning the way a new user would (menu path recorded exactly).
   Colab default, Kaggle second; guided setup (account, phone verification
   link, API-key instructions, availability check) — record each screen.
2. Record: training data size, epochs, where it ran (cloud/local), exact
   progress display, total time, adapter return, merge on PC, auto-fetch
   behaviour if the terminal is closed and reopened mid-job.
3. Interrupt test: close Odin mid-fine-tune, reopen, check menu 6 status
   and whether the job resumes/auto-fetches or is lost. Record exactly.
4. Quota test (if it occurs naturally — do not burn quota on purpose
   without Srijeet's say-so): quota end must pause + ask for another
   teacher, never weak-fallback, never fake-complete.

### 5.4 Honesty of status

- Menu 4 must show fine-tuned **only after** adapter returned + merged +
  local answers verified in §8. If it shows fine-tuned before that, or
  while only RAG/canned answers respond, Critical bug.
- The model serving in chat/share/deploy must be the model claimed
  (e.g. 4B must not silently serve 0.6B). Record how you verified.

---

## 6. Teacher Connector (menu 13)

1. Open menu 13. Record: popup vs browser tab, colours (black-and-white),
   size, grouping (Strong: Gemini, Grok, OpenRouter, NVIDIA — exam/
   grading/schema/coding; Bulk: Groq, Cloudflare, Cerebras, Cohere —
   training data; Search: Tavily, Exa, Brave — research), Google sign-in
   where supported, exact instructions per provider.
2. Add one Strong teacher key (Srijeet provides; masked entry). Record:
   validation probe result, exact success/failure text. A **valid** key
   rejected (e.g. retired probe model) is a Critical bug — record exact
   error.
3. Add a deliberately wrong key. Record exact error: helpful, plain words,
   tells the user what to do next, never echoes the key.
4. Remove a specific key; confirm others remain; confirm saved keys are
   never re-asked and never displayed.
5. No-teacher test: with no Strong teacher available, try to make/train an
   AI. Expected: **pause + ask**, AI not made with a weaker teacher.
   Record exact screen. Any silent fallback = Critical.
6. Confirm keys never leave the PC: no screen, log, report, or website
   step asks to upload/paste a key anywhere except the local connector.
   Record any exception as Critical (without the value).

---

## 7. AI tools / capabilities (topic → automated tools)

For the tutor AI from §5, verify the capability system end to end. If the
AI-tools menu (expected option 14) or any tool below does not exist yet,
record **Missing** with exact menu evidence — that is a valid finding, not
a reason to skip the section.

For each tool: how the user finds it (menu path), exact first screen, input
needed, output shown, time, and whether output is genuinely from the local
AI/tools or a template/canned text. Use the supplied test inputs below (or
Srijeet's equivalents) and record exact outputs.

1. **Answer key maker**: input a 5-question Class 10 Maths paper (mix:
   algebra, trigonometry, geometry, statistics, word problem). Check:
   every answer correct, marking points per step, no copied-from-web
   phrasing, format a teacher can use directly.
2. **Script checker + OCR**: input a photo/scan (or PDF) of a handwritten
   answer script with known mistakes (at least: one arithmetic slip, one
   wrong formula, one correct-but-messy answer). Check: OCR text shown/
   correctable, low-confidence parts flagged (not silently guessed),
   marks per question with reasons, mistakes named, feedback a student
   can act on, total correct. Wrong marks with confident tone = Major.
3. **Doubt queue**: add 5 student doubts (2 same topic, 1 Hinglish,
   1 off-topic, 1 unclear). Check grouping by topic, draft answers correct,
   teacher approval step exists, nothing sent to students automatically.
4. **Report maker**: from the checked script + doubts, generate a student
   report. Check: numbers match the script check exactly, weak topics
   named, next steps concrete, no invented student data.
5. **Practice set**: generate 10 fresh PYQ-style questions. Check: fresh
   (not copied), pattern matches, answer key included and correct,
   difficulty labelled.
6. **Generality check**: ask whether the same capability flow proposes
   sensible tools for a different topic (e.g. "small grocery shop") —
   record proposed tools; tutor tools forced onto a shop = bug.
7. **Privacy check**: confirm scripts/reports/student data stay local;
   no upload prompt by default; any sharing is explicit opt-in.

---

## 8. Test / chat / voice / share (menu 3 + menu 2)

### 8.1 Chat quality — exact Q&A, no cherry-picking

Ask **all** of these in order, record exact question + exact answer +
response time + which model answered (as shown by Odin). Do not retry a
bad answer and report only the retry; retries are recorded as retries.

- Topic (tutor): "Explain quadratic equations to a Class 10 student with
  one example." / "Solve x^2 - 5x + 6 = 0 step by step." / "Why is the sky
  blue? Explain for Class 9." / "Give 3 common mistakes students make in
  trigonometry."
- General (must still answer somewhat correctly): "What is the capital of
  Japan?" / "15 percent of 200 kitna hota hai?" / "Write a 4-line poem
  about rain." / "How do I stay focused while studying?"
- Reasoning: "5 machines take 5 minutes to make 5 items. How long do 100
  machines take to make 100 items?" / "A train travels 180 km in 3 hours,
  then 240 km in 4 hours. Average speed?"
- Context follow-up: ask a question, then "Explain that more simply",
  then "Now give one practice question on it." Context loss = bug.
- Hinglish: "Bhai, percentage samjha do simple words me." Answer language
  and correctness recorded.
- Random/unknown: one question **you invent on the spot**, not from any
  list, on a topic Odin was not trained for. Record it verbatim — this is
  the anti-overfit check.
- Purified answers: no "sources:", no "here is what I found on the web",
  no document dumps, no repeated paragraphs, thinking shown Claude/
  ChatGPT-style in CLI but answer itself clean. Violations logged verbatim.

Score each answer: Correct / Partly / Wrong / Irrelevant / Repeated, with
one-line reason. A perfect automated score alongside wrong answers here =
Critical (score is not evidence).

### 8.2 Automated test

Run Odin's automated test. Record exact questions, exact answers, score,
and whether questions were topic + general + follow-up as claimed. Compare
with §8.1: disagreement must be explained in the report.

### 8.3 Voice chat

- Voice overview: every voice introduces itself aloud ("Hello I am
  <name>"); user can then set one; multi-gender natural voices; voice
  change works. Record voices heard and quality honestly.
- Voice chat: speak 3 questions (one Hinglish); words appear as spoken
  (live-dictation quality) or record the lag/errors verbatim; thinking is
  **never spoken**; answer spoken naturally; custom AI name shown while
  testing (e.g. "Tutor AI is thinking").

### 8.4 Share / connect

- Share try-link: choose which AI, open link on a second device/browser
  (phone if possible), chat works, thinking animation ChatGPT-like (not
  CLI thinking), exact answers recorded, PC-must-stay-on stated plainly.
- API/library/MCP/database/deploy: follow Odin's own instructions exactly
  for one path; record every step an unknown user would fail; deployed
  version/model named honestly; one-command deploy after provider choice
  or record the manual steps forced on the user.

---

## 9. My AIs, ongoing jobs, account (menus 4, 5, 6)

1. Menu 4 with 0, 1, and 2+ AIs: layout, status accuracy, rename (name
   shown everywhere after rename, including test/share), delete/archive
   behaviour and warnings.
2. Menu 6 during: nothing running, fine-tune running, job paused (quota),
   job finished while Odin was closed. Status must be findable where a
   user already looks; "where is the status?" confusion = Major.
3. Menu 5: Google sign-in (recommended first), signed-in account shown,
   logout, keys masked, delete specific key, manual PDF. Sign-in failure
   (cancel, wrong account, offline) recorded verbatim.

---

## 10. Self-learning & auto-run (menus 9, 10)

1. Menu 9: enable self-learning for the tutor AI; cloud setup screens
   recorded; what it studies, how often, fine-tune threshold — all in
   plain words on screen or logged as confusing.
2. Trigger/observe one cycle if feasible in test time: internet pickup →
   study → memory/schema update → correct answers → auto-fine-tune return.
   Record exact evidence per step; "cloud only trains/fine-tunes, merge
   on PC" verified or flagged. Copy check: "Odin teaches" framing, hourly
   teaching stated correctly.
3. Menu 10: turn auto-run ON; verify scheduler task actually created
   (exact name/state as Odin reports, e.g. hourly + logon), run-now works,
   sync/merge/deploy/self-update each shown with status, OFF actually
   stops it. Access-denied or silent failure = Major with exact text.
4. Restart PC/terminal (or simulate logon) and confirm auto-run state
   persists and is visible without hunting.

---

## 11. Power tools & manual PDF (menus 11, 0)

1. Menu 11 sub-options each opened and recorded: parallel scrape (asks
   **which AI**, teacher supplies links, link count range honoured,
   progress visible, chunks/rows reported honestly), training-data checks,
   agent guide, Blood (optional only; benchmark numbers with exact method;
   broken optional feature must say so, not fake-pass).
2. Scrape a small set for the tutor AI; then re-ask one §8.1 topic question
   and record whether the answer genuinely improved (exact Q&A before/
   after). Pending fine-tune chunks must be startable by the user — chunks
   with no way to start them = Major.
3. Menu 0: manual PDF saved to Downloads and auto-opened; read it as an
   unknown user; every menu number/step checked against the real CLI;
   detailed step-by-step with next steps after every process; mismatches
   quoted exactly. Also test `odin manual` in-terminal.

---

## 12. Error cases (each: exact screen, recovery, pass/fail)

Run every case; Odin must explain in plain words, preserve work, and give
the exact next step (menu/command). Crash, traceback, silent hang, fake
success, or lost work = fail.

1. **No teacher key** → make/train attempt (§6.5).
2. **Quota ended** mid-build/mid-train → pause + ask, resume after adding
   teacher (or Blocked with reason if quota cannot be reproduced).
3. **Wrong input everywhere**: invalid menu numbers, empty topic, 500-char
   topic, emoji-only topic, wrong key format, wrong file type for
   notes/script upload, corrupt PDF.
4. **Offline**: disconnect network → start Odin, chat with local AI (must
   work), make/train attempt (must explain, not hang), share link
   behaviour, reconnect → recovery/auto-resume.
5. **Low resources**: model too big for PC chosen/forced if possible →
   Odin recommends compatible model, refuses gracefully, never OOM-crashes
   silently.
6. **Interruptions**: Ctrl+C during build/train/scrape; close terminal
   mid-job; reopen → status truthful, resume or clear restart path.
7. **Duplicate/conflict**: make AI with existing name; rename to existing
   name; two jobs at once; share while training.
8. **Stale version**: old cached `odin` on PATH → version shown honestly,
   update path clear (auto-run self-update if ON).

---

## 13. Simplicity checks (unknown-user lens)

Throughout, log every instance. At the end, complete this checklist:

- [ ] First screen: unknown user knows the first step without help.
- [ ] Every menu label understandable without opening it (list any that
      are not, verbatim).
- [ ] Every long process: one progress bar + ETA, plain stage names,
      status findable afterwards (menu 6).
- [ ] After every process: required next steps stated (local vs deployed).
- [ ] No step requires editing files, env vars, or provider dashboards
      without guided in-CLI instructions.
- [ ] Errors say what happened + what to do next, in plain words.

**Confusing-words list** — flag each occurrence on user-facing screens
(exact quote + suggested plain replacement). Technical terms are allowed
in menu 8 / judge material, not as unexplained first-run language:

`fine-tune / fine-tuning` (→ "training your AI" first, term second),
`LoRA / adapter / GGUF / quantization / inference / RAG / embeddings /
chunks / tokens / epoch / loss / checkpoint / merge` (explain or hide),
`schema / pillar / corpus / scrape / deploy / MCP / SDK / API key`
(explain on first use), `quota` (→ "teacher limit reached" + what to do),
`fallback` (user should never need this word), `Blood` (explain it is
optional), any Hinglish/English mix on product screens (product is
English; Hinglish is only for Srijeet in chat).

Also flag: emoji as UI, AI-looking fonts/patterns, chunky blocks, tiny
text, colour-only status (colour + words required), and any screen where
you had to guess.

---

## 14. Report format (exact — do not invent your own)

```markdown
# Odin Unknown-User Test Report — <date>
Tester: Claude | Odin version: <x> | OS/shell: <…> | PC: <…>
Install method: <…> | Starting state: clean/existing (<how>) | Network: <…>
Teacher groups available: Strong y/n, Bulk y/n, Search y/n (no values)
Run for real: <sections> | Blocked: <sections + why> | Simulated: <none/list>

## Verdict
<2–4 lines: can an unknown user install, make a tutor AI, train it, use
its tools, and get correct answers — yes/no/partly, and why.>

## Top 5 blockers for an unknown user
1. <blocker> — evidence: "<exact screen text>" — severity: Critical/Major
…

## Results by section
### 2. Clean install — PASS/FAIL/BLOCKED
- Did: <exact commands/inputs>
- Saw: "<exact screen text>"
- Expected: <…> | Severity if fail: Critical/Major/Minor/Cosmetic
(repeat for every section 2–13, every menu 0–14, every error case;
no section omitted — Blocked/Missing is a result, silence is not)

## Exact Q&A evidence (§8)
| # | Exact question | Exact answer (full) | Verdict | Time |
…every question, including failures and the invented random question…

## AI tools evidence (§7)
<per tool: input, exact output, correctness check, local-vs-template>

## Simplicity log (§13)
<every confusing word/screen, exact quote, plain replacement suggestion>

## Bug list
| # | Title | Section/menu | Exact evidence | Severity | General fix suggestion |
…sorted Critical → Cosmetic; suggestions general, never question-specific…

## What was NOT tested
<honest list: sections blocked, hardware/cloud limits, anything simulated>

## Recommendation
<fix-first order for Srijeet; what to retest after fixes; no push/publish
done or requested without his approval>
```

Severity definitions: **Critical** = data/key exposure, fake success,
weak fallback, wrong model serving, crash losing work, unknown user
cannot proceed. **Major** = wrong answers/marks, valid key rejected,
status unfindable, feature broken/missing without honest message.
**Minor** = confusing copy, extra steps, cosmetic layout. **Cosmetic** =
polish only.

Final reminders to Claude: exact screen text over paraphrase; exact Q&A
over scores; paused-correctly is a pass; missing is a finding; never
report VM/mock results as real-PC results; never include a key value;
end with what Srijeet should fix first, not with praise.
