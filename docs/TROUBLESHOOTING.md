# Odin troubleshooting

Start with these three checks; most problems name themselves there:

```bash
odin version          # which Odin is actually running
odin setup --check    # which features/libraries are ready or missing
odin manual           # step-by-step guide, also menu option 0
```

## "odin" is not recognised / old version keeps opening

An old install earlier on your PATH can shadow the new one. Check
`odin version` first. If it is older than you installed, reinstall and
open a fresh terminal:

```powershell
# Windows PowerShell
py -m pip install --upgrade --force-reinstall git+https://github.com/srijeetcoder/odin.build.git
```

```bash
# macOS / Linux
python3 -m pip install --upgrade --force-reinstall git+https://github.com/srijeetcoder/odin.build.git
```

Odin needs Python 3.9 or newer. On Windows, tick
"Add python.exe to PATH" in the Python installer.

## A teacher key is rejected, or work paused

- A valid key is never rejected because one model retired: Odin checks
  the key itself and picks an available strong model.
- "Quota full" means the key is valid but its free limit ended. Odin
  pauses the job at a checkpoint and asks for another strong teacher
  (menu 13). It never downgrades to a weak fallback, and work resumes
  from the checkpoint when a key is added or quota resets.
- Saved keys are never asked again. Remove one specific key from the
  Teacher Connector window (menu 13), or forget all keys from the
  account panel.

## Fine-tune seems stuck or rows stay pending

Pending training rows after a fine-tune are normal: hourly teaching
keeps adding new rows. Check status where you already look:

- Menu 6 (Ongoing jobs) shows the running job and its stage.
- Menu 4 (My AIs) shows model, topic, and fine-tuned status. An AI is
  only "fine-tuned" once the adapter is downloaded, merged into the
  local model, and answering; `odin merge` finishes a downloaded
  adapter that is not merged yet.
- With the PC off, cloud teaching continues; merge and deploy finish
  on the next auto-run pass when the PC is on again.

## Answers look wrong or off-topic

- Ask a basic question, a topic question, and a random question. Note
  the exact question and exact answer; that pair is what a fix needs.
- Run `odin audit --topic <AI>` and `odin proof <AI>`: weak areas are
  named, not hidden, and proof confirms no teacher API is used at
  runtime.
- Teach the weak area (menu 11) instead of patching one question.

## Share link or deployed AI does not answer

- A share try-link needs the host PC on and Odin running; closing it
  ends the link. For always-on, deploy instead:
  `odin deploy online <AI>`.
- A 4B AI needs roughly 8 GB RAM online; small free servers fit the
  small model. The health endpoint names the model actually serving -
  if it names a smaller model than you deployed, redeploy with
  `odin deploy update <AI>` and check health again.

## Still stuck

Open an issue with `odin version`, your operating system, the exact
menu/command you ran, and the exact output or answer. Never paste API
keys into an issue; see SECURITY.md for private reporting.
