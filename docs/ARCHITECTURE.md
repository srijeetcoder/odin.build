# Odin architecture

Odin makes a local AI from one topic. The finished AI answers from its
own local model plus retrieval; teacher APIs are used only while
making, training, and testing it, and there is no weak fallback - if
no strong teacher is available, the job pauses at a checkpoint.

## Flow

```text
topic
  -> system detection + compatible model recommendation
  -> teacher research (strong teacher only, quota = pause)
  -> RAG chunks + neural schema + synthetic training rows
  -> automated fine-tune (Colab default, Kaggle second)
  -> adapter download, merge on this PC, audit accept/rollback
  -> local chat / share link / API / deploy, hourly teaching
```

## Modules (`odin/`)

| Module | Responsibility |
| --- | --- |
| `cli.py` | Menu, commands, make/test/share/voice flows, local API server |
| `basics.py` | Exact-task planner and answer-format repair for small models |
| `curriculum.py` | Baked-in general basics every AI is taught |
| `schema.py` | Universal neural schema: typed graph, memory, freshness |
| `layers.py` | The 8 AI-building layers taught to every AI |
| `teacherconnector.py` | Grouped Strong/Bulk/Search teacher providers, probe, quota |
| `teacherwindow.py` | Black-and-white Teacher Connector desktop popup |
| `strongteacher.py` | No-fallback gate, pause records, checkpoints |
| `teacherexam.py` | Pillar questions, conceptual teaching, unseen retest |
| `powertools.py` | Optional parallel scrape and data property checks |
| `linkhunt.py` | Teacher-guided link hunting for training data |
| `selflearn.py` | Gap discovery, web study, quality-gated self-learning |
| `cloudlearn.py` | Hourly cloud teaching state, secret-free sync |
| `autorun.py` | Hourly + logon scheduler, self-update, run lock |
| `improve.py` | Failure mining into SFT/DPO rows with privacy gates |
| `audit.py` | Eval dataset, graders, regression report |
| `proof.py` | Offline no-teacher-at-runtime judge proof |
| `deploy_online.py` | Guided deploy folder and provider automation |
| `deploy_auto.py` | One-command deploy orchestration |
| `deploy_update.py` | Deploy update with health check and rollback |
| `nextsteps.py` | Finish-your-AI checklist and the manual text |
| `manualpdf.py` | Zero-dependency manual PDF writer |
| `progress.py` | One gold progress bar with ETA for long processes |
| `procutil.py` | UTF-8-safe subprocess helpers for legacy Windows |

## Invariants

- Core AI is the local model plus RAG, never a teacher API.
- No teacher fallback: quota pauses, it never downgrades.
- Keys are masked on entry, encrypted at rest, and never exported.
- Product text is English; menu options are vertical and numbered.
- A model is called fine-tuned only after the adapter is merged and
  the local model itself answers basic, topic, and random questions.
