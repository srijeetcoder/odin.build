# Odin Lab — competitor features + Blood benchmark

Built on branch `experiment/competitor-features-blood`, merged
into main on 2027-01-02 after Srijeet approved. Odin Lab is
menu 16 (14 is tools, 15 is the website dashboard).
Checked 2027-01-02 against the 2027-01-01 competitor research.

## Competitor comparison (refresh, 2027-01-02)

No exact Odin equivalent found. December 2026 movement was polish and
governance around Odin, not closing the topic-to-owned-local-model loop.

| Competitor | What it has that Odin lacked | Odin Lab answer |
|---|---|---|
| LM Studio | Best hardware-fit checker UX | `odin lab fit` |
| AnythingLLM | RBAC, scoped API keys, workspaces | not yet (ranked gap) |
| Ollama | Huge runtime ecosystem | `odin lab ollama` Modelfile export |
| Unsloth | Local-AI workstation: discovery + inference + LoRA + export (fastest encroachment, still assumes dataset/GPU) | watch monthly |
| LLaMA-Factory | No-code training UI | building block |
| Dify | Visual builder, MCP publishing, collaboration | not yet |
| Chatbase | Helpdesk, human handoff, WhatsApp/voice channels | not yet |
| Argilla / Dataforge | Human review of synthetic data | `odin lab review` |
| Predibase / MLflow | Adapter registry, versioning, rollback | `odin lab adapters` |
| OpenPipe / data-flywheel | Learn from real prod chats | `odin lab flywheel` |
| Promptfoo / Inspect | Eval CI gate + scorecard | `.github/workflows/eval-ci.yml` |
| FreeLLMAPI / LiteLLM | Teacher-router quota dashboard, signed catalog | Odin already embeds the pattern (Teacher Connector, no weak fallback) |

Ranked remaining gaps: one-click installer, teacher-router quota
dashboard, share channels + handoff + auto-resync, scoped keys/RBAC,
visual builder.

## New features (menu 16, `odin lab ...`)

1. **Hardware fit** — RAM + free disk + GPU VRAM verdict per model
   (fits / tight / does-not-fit) and a balanced recommendation.
2. **Data review queue** — approve/reject training rows; decisions
   persist by content hash; rejected rows never enter fine-tuning;
   held-out eval rows are never reviewed into train.
3. **Adapter registry** — register adapter versions with hash + note,
   list them, roll back the live adapter to any version.
4. **Ollama export** — writes a Modelfile for the local GGUF; same
   model, no API key.
5. **Prod-log flywheel** — weak real answers from the QnA log are
   queued for a correct answer (human or strong teacher); weak
   answers are never trained on as-is.
6. **Eval CI** — planned GitHub Actions workflow (unit tests,
   held-out audit, benchmark, secret scan). Not in the repo yet:
   the GitHub App used for pushes has no workflows permission,
   so the file is kept out until that is granted.

Rules kept: no weak fallback, core is the local model (never a
teacher API at runtime), proprietary licence unchanged.

## Blood runtime benchmark

Blood is real and installable today (Anomaly, `anomalyco/blood`,
v0.0.30 on 2027-01-01, MIT, pre-alpha: no backward compatibility
before 1.0, unaudited crypto). It was installed in the VM and the
crucial Odin runtimes were implemented in Blood
(`bench/blood/src/app.blood`) and Python (`bench/workloads.py`) with
identical input (20,000 lines, 9.5 MB, deterministic seed) and
byte-identical outputs. Median of 5 runs, 4-core VM, Python 3.12.3,
Blood 0.0.30 release build. See `bench/RESULTS.md`.

| workload | Python initial | Blood 0.0.30 | speedup |
|---|---|---|---|
| chunk (180-word RAG chunks) | 205 ms | 42 ms | 4.9x |
| dedupe (FNV-1a hash + unique) | 1409 ms | 40 ms | 35.5x |
| check (property checks) | 1410 ms | 43 ms | 32.8x |
| rag (term scoring over chunks) | 141 ms | 38 ms | 3.8x |
| parallel (hash across workers) | 1712 ms | 29 ms | 60.0x |

Honest limits: Python FNV-1a is a per-byte Python loop (the initial
implementation), so hash-heavy speedups flatter Blood; chunk/RAG are
the fairer comparison. Network scraping itself was not benchmarked
(parallel = processing, not fetching). Blood stays optional and
experimental in Odin: pre-alpha, Windows support experimental, Odin
never requires or auto-installs it. A future Odin could ship these
hot paths as an optional Blood/native helper with the Python path as
the always-available route.
