# Changelog

All notable changes to Odin are recorded here. Versions before 0.3.0
were released under MIT; 0.3.0 and later use the Odin Proprietary
License (see LICENSE).

## 0.3.0 - 2027-01-01

- Proprietary licence replacing MIT for new versions, with NOTICE for
  third-party models, libraries, and services.
- Teacher Connector (menu 13): black-and-white desktop popup grouping
  Strong, Bulk, and Search teacher providers, Google sign-in on the
  provider site, masked key entry, probe-before-save.
- Strong-teacher gate with no weak fallback: quota exhaustion pauses
  the job at a checkpoint and asks for another strong teacher; no
  teacher means the AI is not made.
- Teacher probe validates the key itself (auth/models endpoints), so a
  retired probe model no longer rejects a valid key; a quota-full key
  is saved as waiting.
- Manual at menu 0 (recommended) with auto-opened PDF; fresh-window
  startup redraws the menu cleanly.
- Power Tools (menu 11): parallel teacher-guided scrape, training-data
  property checks, Blood status (optional, never auto-installed).
- Universal neural schema v2, Teacher Exam Loop with per-model pillar
  caps, self-learning with hourly cloud teaching and PC-side merge,
  auto-run (hourly + logon), and `odin proof` for the offline,
  no-teacher-at-runtime guarantee.

## 0.2.0 - 2026-12-31

- Publishable package layout: npm and pip packages both named
  `odin-ai`, JavaScript `OdinClient`, Python library import, SDK
  snippets, share try-links, voice chat, one-command deploy.

## 0.1.0 - 2026-12-30

- First CLI: topic-only AI creation, compatible-model recommendation,
  local GGUF runtime, RAG, automated fine-tuning, test-your-AI flow.
