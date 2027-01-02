"""Odin Lab (experiment): competitor-inspired features Odin lacked.

Inspired by gaps vs LM Studio (hardware-fit), Argilla/Dataforge (human
data review), Predibase/MLflow (adapter registry + rollback), Ollama
(Modelfile export) and OpenPipe/data-flywheel (prod-log flywheel).
Everything is local, offline and dependency-free. Product English only.
No teacher API is used here; the local model stays the core.
"""
import hashlib
import json
import re
import shutil
import time
from pathlib import Path

# --- 1. Hardware fit (LM Studio-style) ------------------------------------

def hardware_fit(models, ram_gb, free_disk_gb=None, gpu_vram_gb=None,
                 downloaded=None):
    """Verdict per catalogue model for THIS pc: fits / tight / no.

    ram_gb is total RAM; a model needs its run RAM plus headroom for the
    OS/browser. Disk: download size + 20% working space. GPU is a bonus
    (CPU always works), reported, never required.
    """
    downloaded = set(downloaded or [])
    rows = []
    for m in models:
        need = float(m.get("ram_gb") or 0)
        dl_gb = float(m.get("bytes") or 0) / 1e9
        if ram_gb is None:
            verdict = "unknown-ram"
        elif need + 2 <= ram_gb:
            verdict = "fits"
        elif need <= ram_gb:
            verdict = "tight"
        else:
            verdict = "does-not-fit"
        disk_ok = None
        if free_disk_gb is not None:
            disk_ok = m.get("file") in downloaded or \
                free_disk_gb >= dl_gb * 1.2
        rows.append({
            "model": m["name"], "params_b": m.get("params_b"),
            "download_gb": round(dl_gb, 2), "run_ram_gb": need,
            "verdict": verdict, "disk_ok": disk_ok,
            "downloaded": m.get("file") in downloaded,
            "gpu_vram_gb": gpu_vram_gb,
            "train_vram_gb": m.get("train_vram_gb"),
            "note": m.get("note", ""),
        })
    fits = [r for r in rows if r["verdict"] == "fits"
            and r["disk_ok"] is not False]
    # Balanced pick: strongest that fits with headroom, cap 4B on CPU
    # (bigger is slower, not automatically better on a weak laptop).
    sweet = [r for r in fits if (r["params_b"] or 0) <= 4.0] or fits
    recommended = max(sweet, key=lambda r: r["params_b"] or 0)["model"] \
        if sweet else None
    return {"ram_gb": ram_gb, "free_disk_gb": free_disk_gb,
            "gpu_vram_gb": gpu_vram_gb, "models": rows,
            "recommended": recommended}


def probe_pc(home):
    """Best-effort free disk + GPU VRAM; never raises."""
    free = None
    for candidate in (home, Path(home).parent, Path.home()):
        try:
            free = round(shutil.disk_usage(str(candidate)).free / 1e9, 1)
            break
        except Exception:
            continue
    vram = None
    exe = shutil.which("nvidia-smi")
    if exe:
        try:
            import subprocess
            out = subprocess.run(
                [exe, "--query-gpu=memory.total",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5)
            mib = int(out.stdout.strip().splitlines()[0])
            vram = round(mib / 1024, 1)
        except Exception:
            vram = None
    return free, vram


# --- 2. Human data review queue (Argilla/Dataforge-style) ------------------

def row_id(row):
    text = json.dumps(row, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8", "ignore")).hexdigest()[:16]


def _read_jsonl(path):
    rows = []
    if Path(path).is_file():
        for line in Path(path).read_text(
                encoding="utf-8", errors="ignore").splitlines():
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
    return rows


def review_state(folder):
    """Pending/approved/rejected counts for one AI's training rows.

    Decisions live in review.json next to train.jsonl, keyed by a stable
    content hash, so re-generating data never loses past decisions and
    held-out eval rows are never reviewable into train.
    """
    folder = Path(folder)
    train = _read_jsonl(folder / "train.jsonl")
    decisions = {}
    f = folder / "review.json"
    if f.is_file():
        try:
            decisions = json.loads(f.read_text(encoding="utf-8")) or {}
        except Exception:
            decisions = {}
    counts = {"total": len(train), "pending": 0, "approved": 0,
              "rejected": 0}
    pending = []
    for r in train:
        d = decisions.get(row_id(r), {}).get("decision")
        if d in ("approved", "rejected"):
            counts[d] += 1
        else:
            counts["pending"] += 1
            pending.append(r)
    return {"counts": counts, "pending": pending, "decisions": decisions}


def review_decide(folder, row, decision, note=""):
    if decision not in ("approved", "rejected"):
        raise ValueError("decision must be approved or rejected")
    folder = Path(folder)
    state = review_state(folder)
    decisions = state["decisions"]
    decisions[row_id(row)] = {"decision": decision, "note": note,
                              "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    (folder / "review.json").write_text(
        json.dumps(decisions, indent=1), encoding="utf-8")
    return review_state(folder)["counts"]


def approved_rows(folder):
    """Rows allowed into fine-tuning: approved + not-yet-reviewed are
    reported separately; rejected rows are always excluded."""
    folder = Path(folder)
    state = review_state(folder)
    out, rejected = [], 0
    for r in _read_jsonl(folder / "train.jsonl"):
        d = state["decisions"].get(row_id(r), {}).get("decision")
        if d == "rejected":
            rejected += 1
        else:
            out.append(r)
    return out, rejected


# --- 3. Adapter registry + rollback (Predibase/MLflow-style) ---------------

def _registry_file(folder):
    return Path(folder) / "adapter-registry.json"


def registry_load(folder):
    f = _registry_file(folder)
    if f.is_file():
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(
                    data.get("versions"), list):
                return data
        except Exception:
            pass
    return {"versions": [], "active": None}


def registry_register(folder, adapter_dir, base_model="", score=None,
                      note=""):
    """Snapshot an adapter folder as a new version (copy, hash, meta).

    The copy lives in adapters/v<N>/ so rollback never depends on the
    cloud or on the current adapter/ folder surviving.
    """
    folder = Path(folder)
    src = Path(adapter_dir)
    if not src.is_dir() or not any(src.iterdir()):
        raise ValueError("adapter folder is empty or missing")
    reg = registry_load(folder)
    version = len(reg["versions"]) + 1
    dest = folder / "adapters" / f"v{version}"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest)
    digest = hashlib.sha256()
    total = 0
    for p in sorted(dest.rglob("*")):
        if p.is_file():
            data = p.read_bytes()
            total += len(data)
            digest.update(p.name.encode())
            digest.update(data)
    entry = {"version": version, "base_model": base_model,
             "score": score, "note": note, "bytes": total,
             "sha256": digest.hexdigest(),
             "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    reg["versions"].append(entry)
    reg["active"] = version
    _registry_file(folder).write_text(
        json.dumps(reg, indent=1), encoding="utf-8")
    return entry


def registry_rollback(folder, version):
    """Make a registered version the live adapter/ again."""
    folder = Path(folder)
    reg = registry_load(folder)
    if version not in [v["version"] for v in reg["versions"]]:
        raise ValueError(f"no adapter version v{version} registered")
    src = folder / "adapters" / f"v{version}"
    if not src.is_dir():
        raise ValueError(f"adapter v{version} files are missing")
    live = folder / "adapter"
    if live.exists():
        shutil.rmtree(live)
    shutil.copytree(src, live)
    reg["active"] = version
    _registry_file(folder).write_text(
        json.dumps(reg, indent=1), encoding="utf-8")
    return reg


# --- 4. Ollama export (Modelfile) ------------------------------------------

def ollama_modelfile(ai_name, topic, gguf_path, system_prompt=""):
    """A Modelfile so the user's AI also runs in Ollama's ecosystem.

    Only the local GGUF is referenced; no keys, no teacher API. The
    system prompt carries the specialization note, nothing secret.
    """
    name = re.sub(r"[^a-z0-9._-]+", "-", str(ai_name or topic).lower())
    name = name.strip("-") or "odin-ai"
    system = system_prompt or (
        f"You are {ai_name or topic}, a local AI built with Odin, "
        f"specialized in {topic}. Answer helpfully and honestly; "
        "if you do not know, say so instead of guessing.")
    system = system.replace('"""', "'''")
    return name, (
        f"# {ai_name or topic} - built with Odin (local model, no API key)\n"
        f"# Run: ollama create {name} -f Modelfile && ollama run {name}\n"
        f"FROM {gguf_path}\n"
        f'SYSTEM """{system}"""\n'
        "PARAMETER temperature 0.7\n"
        "PARAMETER num_ctx 4096\n")


# --- 5. Prod-log flywheel (OpenPipe/data-flywheel-style) -------------------

_WEAK = ("i don't know", "i do not know", "not sure", "cannot answer",
         "no information", "mujhe nahi pata", "pata nahi",
         "sorry, i", "as an ai")


def parse_qna_log(text):
    """Parse ~/.odin/logs/qna.log entries into {ai, topic, q, a}."""
    out = []
    for block in re.split(r"(?m)^=== session ", text or ""):
        m = re.search(
            r"AI: (.+?) \(topic: (.+?)\)\nQ: (.+?)\nA: (.*?)\s*$",
            block, re.S)
        if m:
            out.append({"ai": m.group(1).strip(),
                        "topic": m.group(2).strip(),
                        "question": m.group(3).strip(),
                        "answer": m.group(4).strip()})
    return out


def weak_answers(entries):
    """Failed/low-confidence answers worth teaching again.

    Weak = abstained, apologised, or suspiciously short. These become
    review candidates, never auto-training rows: a human (or the strong
    teacher) writes the correct answer first.
    """
    out = []
    for e in entries:
        a = e["answer"].lower()
        if len(e["answer"]) < 40 or any(w in a for w in _WEAK):
            out.append(e)
    return out


def flywheel_queue(folder, entries):
    """Save weak Q&A as review candidates in flywheel.json (deduped)."""
    folder = Path(folder)
    f = folder / "flywheel.json"
    queue = []
    if f.is_file():
        try:
            queue = json.loads(f.read_text(encoding="utf-8")) or []
        except Exception:
            queue = []
    seen = {row_id({"q": q.get("question", "")}) for q in queue}
    added = 0
    for e in weak_answers(entries):
        key = row_id({"q": e["question"]})
        if key not in seen:
            queue.append({"question": e["question"],
                          "weak_answer": e["answer"],
                          "status": "needs-correct-answer",
                          "at": time.strftime("%Y-%m-%d %H:%M:%S")})
            seen.add(key)
            added += 1
    folder.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(queue, indent=1), encoding="utf-8")
    return {"queued_total": len(queue), "added": added}
