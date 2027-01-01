"""Strong-teacher gate: Odin never builds a weak AI by falling back.

Srijeet's rule: no fallback that makes a weak, vulnerable, unstable
system. Making or training an AI requires a working strong teacher
API (Gemini / Groq / OpenRouter - keys the user saved themselves).
If the teacher quota is reached, Odin checkpoints, PAUSES the job
(state: paused-teacher), and asks the user for another teacher API
key - and keeps asking. If no teacher is available at all, Odin does
not make the AI; work starts when a teacher is available. A paused
AI is clearly NOT finished.

Runtime answering is untouched: a finished AI answers locally with
no teacher API, exactly as before. This gate only guards creation,
training-data generation, teacher exam and self-learn teaching.
"""

import json
import time
from pathlib import Path

PAUSED_NAME = "teacher-paused.json"
CHECKPOINT_NAME = "teacher-checkpoint.json"

PROVIDERS = (
    {"id": "gemini", "label": "Gemini (Google AI Studio)",
     "env": "GEMINI_API_KEY", "key_file": "teacher_key",
     "get_key": "https://aistudio.google.com/apikey"},
    {"id": "groq", "label": "Groq",
     "env": "GROQ_API_KEY", "key_file": "groq_key",
     "get_key": "https://console.groq.com/keys"},
    {"id": "openrouter", "label": "OpenRouter",
     "env": "OPENROUTER_API_KEY", "key_file": "openrouter_key",
     "get_key": "https://openrouter.ai/keys"},
)


class TeacherPaused(Exception):
    """Raised when a making/training job must pause for a teacher.

    Carries the pause record so callers can show exactly what is
    needed. The job is checkpointed on disk before this is raised;
    nothing degraded was written and the AI is not finished."""

    def __init__(self, record):
        self.record = record or {}
        super().__init__(self.record.get("message")
                         or "Paused: a strong teacher API is required.")


def provider_by_id(pid):
    for p in PROVIDERS:
        if p["id"] == pid:
            return p
    return None


def pause_record(topic, stage, reason, providers_tried=None,
                 reset_at=None, checkpoint=None):
    tried = ", ".join(providers_tried or []) or "none saved"
    msg = (f"PAUSED (paused-teacher): {stage} for '{topic}' stopped "
           f"because no strong teacher API is available ({reason}). "
           f"Teachers tried: {tried}. Odin will not build a weak AI "
           "with a fallback. Add another teacher API key (Menu 5 "
           "Account, or run the same step again and Odin will ask), "
           "or wait for the quota to reset"
           + (f" (about {reset_at})" if reset_at else "")
           + ". Work resumes from the checkpoint automatically. "
           "This AI is NOT finished yet.")
    return {"state": "paused-teacher", "topic": topic, "stage": stage,
            "reason": reason, "providers_tried": list(providers_tried or []),
            "reset_at": reset_at, "checkpoint": checkpoint or {},
            "paused_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "finished": False, "message": msg}


def write_pause(folder, record):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / PAUSED_NAME).write_text(
        json.dumps(record, indent=2), encoding="utf-8")
    proj_file = folder / "project.json"
    proj = {}
    if proj_file.exists():
        try:
            proj = json.loads(proj_file.read_text(
                encoding="utf-8", errors="ignore"))
        except Exception:
            proj = {}
    proj.update({"topic": record.get("topic") or proj.get("topic"),
                 "finished": False, "teacher_paused": True,
                 "teacher_pause_stage": record.get("stage"),
                 "teacher_pause_reason": record.get("reason")})
    proj_file.write_text(json.dumps(proj, indent=2), encoding="utf-8")
    return record


def read_pause(folder):
    f = Path(folder) / PAUSED_NAME
    if not f.exists():
        return None
    try:
        return json.loads(f.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return None


def clear_pause(folder):
    folder = Path(folder)
    try:
        (folder / PAUSED_NAME).unlink(missing_ok=True)
    except Exception:
        pass
    proj_file = folder / "project.json"
    if proj_file.exists():
        try:
            proj = json.loads(proj_file.read_text(
                encoding="utf-8", errors="ignore"))
            proj.pop("teacher_paused", None)
            proj.pop("teacher_pause_stage", None)
            proj.pop("teacher_pause_reason", None)
            proj_file.write_text(json.dumps(proj, indent=2),
                                 encoding="utf-8")
        except Exception:
            pass


def write_checkpoint(folder, checkpoint):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / CHECKPOINT_NAME).write_text(
        json.dumps(checkpoint, ensure_ascii=False), encoding="utf-8")


def read_checkpoint(folder):
    f = Path(folder) / CHECKPOINT_NAME
    if not f.exists():
        return {}
    try:
        data = json.loads(f.read_text(encoding="utf-8", errors="ignore"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def clear_checkpoint(folder):
    try:
        (Path(folder) / CHECKPOINT_NAME).unlink(missing_ok=True)
    except Exception:
        pass


def paused_jobs(home):
    """Every paused-teacher job under home/topics, for Ongoing jobs,
    status and auto-run resume checks."""
    out = []
    topics = Path(home) / "topics"
    if topics.is_dir():
        for folder in sorted(topics.iterdir()):
            if folder.is_dir():
                rec = read_pause(folder)
                if rec:
                    out.append(rec)
    return out
