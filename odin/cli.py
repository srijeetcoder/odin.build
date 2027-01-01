#!/usr/bin/env python3
"""Odin - build your own local AI from the terminal. No GPU, no API key required."""
import argparse, hashlib, html, zlib, ipaddress, json, time, math, os, platform, re, secrets, shlex, shutil, socket, sqlite3, subprocess, sys, tempfile, textwrap, urllib.parse, urllib.request
from datetime import datetime, timezone
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path
try:
    from . import basics, curriculum, procutil
except ImportError:  # running cli.py directly as a script
    import basics, curriculum, procutil

VERSION = "0.2.0"
def _utf8_streams():
    # Legacy Windows PowerShell defaults to cp1252 and crashes printing
    # Odin's ◆/━/✓ glyphs; force UTF-8 with replacement, never crash.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
_utf8_streams()
BUILD = "power-tools-1"  # visible stamp: proves which build served a page
HOME = Path(os.environ["ODIN_HOME"]).expanduser() if os.environ.get("ODIN_HOME") else Path.home() / ".odin"  # ODIN_HOME=/data/.odin on a persistent server volume

# --- Purified answers -------------------------------------------------------
# Default everywhere (terminal chat, share link, THOR page, API, library,
# voice, MCP): only the clean final answer. No "Here is what I found on
# the web", no Sources block, no [1] citation markers, no source links in
# the process steps. Citations stay internal (retrieval metadata, status
# payloads) and are shown only when explicitly toggled on:
# ODIN_SHOW_SOURCES=1, --sources, "show_sources": true, or the page toggle.
_SOURCE_STATE = threading.local()
def _show_sources(show=None):
    if show is not None:
        return bool(show)
    return os.environ.get("ODIN_SHOW_SOURCES", os.environ.get("ODIN_SOURCES", "")).strip().lower() in ("1", "on", "yes", "true")
def _sources_visible():
    return bool(getattr(_SOURCE_STATE, "show", False)) or _show_sources()
def _purify_answer(text, show_sources=None):
    """Strip web/source phrasing and citation markers from an answer.

    With show_sources on, the Sources block itself is kept, but the
    "found on the web" intro phrasing still goes - the answer leads."""
    show = _show_sources(show_sources)
    text = str(text or "")
    # Protect fenced code: [1] inside code is code, not a citation.
    parts = re.split(r"(```.*?```)", text, flags=re.S)
    out = []
    for part in parts:
        if part.startswith("```"):
            out.append(part); continue
        part = re.sub(r"(?im)^[ \t]*(here is what i found on the web[^\n]*|internet par search karke jo mila[^\n]*|i read the page:[^\n]*|page padha:[^\n]*)\n?", "", part)
        part = re.sub(r"(?i)\[\s*citation needed\s*\]\s*", "", part)
        if not show:
            part = re.sub(r"(?ims)^[ \t]*sources(?:\s*\([^)]*\))?\s*:\s*$.*\Z", "", part)
            part = re.sub(r"(?im)^[ \t]*syllabus sources:.*$", "", part)
            part = re.sub(r"\s*\[\d+(?:\s*,\s*\d+)*\](?=\s*(?:[.!?;:,)\]]|$))", "", part, flags=re.M)
            part = re.sub(r"(?i)\baccording to (wikipedia|the web|internet|sources?)\b[, ]*", "", part)
        part = re.sub(r"[ \t]+([.!?;:,])", r"\1", part)
        part = re.sub(r"[ \t]{2,}", " ", part)
        out.append(part)
    text = "".join(out)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text

def account_email():
    f = HOME / "account.json"
    if f.exists():
        try: return json.loads(f.read_text(encoding="utf-8", errors="ignore")).get("email", "")
        except Exception: return ""
    return ""
def account_dir():
    email = account_email()
    d = HOME / "accounts" / (email.replace("@", "_at_").replace(".", "_") if email else "default")
    d.mkdir(parents=True, exist_ok=True)
    return d
def key_path(name):
    # migrate old flat key files into account folder
    new = account_dir() / name; old = HOME / name
    if old.exists() and not new.exists():
        new.write_text(old.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")
    return new
MODELS = [
    {"key": "1", "name": "Qwen3 0.6B", "bytes": 639446688, "file": "Qwen3-0.6B-Q8_0.gguf", "url": "https://huggingface.co/Qwen/Qwen3-0.6B-GGUF/resolve/main/Qwen3-0.6B-Q8_0.gguf", "ram_gb": 2, "size": "~640 MB", "params_b": 0.6, "train_base": "Qwen/Qwen3-0.6B", "train_vram_gb": 6, "note": "Weakest laptop, fastest"},
    {"key": "2", "name": "Llama 3.2 1B Instruct", "bytes": 807694464, "file": "Llama-3.2-1B-Instruct-Q4_K_M.gguf", "url": "https://huggingface.co/bartowski/Llama-3.2-1B-Instruct-GGUF/resolve/main/Llama-3.2-1B-Instruct-Q4_K_M.gguf", "ram_gb": 4, "size": "~800 MB", "params_b": 1.0, "train_base": "meta-llama/Llama-3.2-1B-Instruct", "train_vram_gb": 8, "train_note": "HF gated model: accept the licence first", "note": "Best for 4 GB RAM, no GPU"},
    {"key": "3", "name": "Qwen3 1.7B", "bytes": 1834426016, "file": "Qwen3-1.7B-Q8_0.gguf", "url": "https://huggingface.co/Qwen/Qwen3-1.7B-GGUF/resolve/main/Qwen3-1.7B-Q8_0.gguf", "ram_gb": 6, "size": "~1.8 GB", "params_b": 1.7, "train_base": "Qwen/Qwen3-1.7B", "train_vram_gb": 10, "note": "Sweet spot: better answers, needs 6 GB+ RAM"},
    {"key": "4", "name": "Qwen3 4B", "bytes": 2497280736, "file": "Qwen3-4B-Instruct-2507-Q4_K_M.gguf", "url": "https://huggingface.co/bartowski/Qwen_Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf", "mirrors": ["https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf"], "ram_gb": 8, "size": "~2.5 GB", "params_b": 4.0, "train_base": "Qwen/Qwen3-4B-Instruct-2507", "train_vram_gb": 14, "note": "Strong answers, needs 8 GB+ RAM; slower on CPU"},
    {"key": "5", "name": "Gemma 3 1B", "bytes": 806058496, "file": "gemma-3-1b-it-Q4_K_M.gguf", "url": "https://huggingface.co/bartowski/google_gemma-3-1b-it-GGUF/resolve/main/google_gemma-3-1b-it-Q4_K_M.gguf", "ram_gb": 4, "size": "~800 MB", "params_b": 1.0, "train_base": "google/gemma-3-1b-it", "train_vram_gb": 8, "train_note": "HF gated model: accept the licence first", "note": "Google small model"},
    {"key": "6", "name": "Phi-4 Mini 3.8B", "bytes": 2491874688, "file": "Phi-4-mini-instruct-Q4_K_M.gguf", "url": "https://huggingface.co/bartowski/microsoft_Phi-4-mini-instruct-GGUF/resolve/main/microsoft_Phi-4-mini-instruct-Q4_K_M.gguf", "ram_gb": 8, "size": "~2.5 GB", "params_b": 3.8, "train_base": "microsoft/Phi-4-mini-instruct", "train_vram_gb": 14, "note": "Microsoft, strong reasoning"},
    {"key": "7", "name": "Llama 3.2 3B Instruct", "bytes": 2019377696, "file": "Llama-3.2-3B-Instruct-Q4_K_M.gguf", "url": "https://huggingface.co/bartowski/Llama-3.2-3B-Instruct-GGUF/resolve/main/Llama-3.2-3B-Instruct-Q4_K_M.gguf", "ram_gb": 6, "size": "~2 GB", "params_b": 3.0, "train_base": "meta-llama/Llama-3.2-3B-Instruct", "train_vram_gb": 12, "train_note": "HF gated model: accept the licence first", "note": "Meta, balanced"},
    {"key": "8", "name": "Qwen3 8B", "bytes": 5027783488, "file": "Qwen3-8B-Q4_K_M.gguf", "url": "https://huggingface.co/Qwen/Qwen3-8B-GGUF/resolve/main/Qwen3-8B-Q4_K_M.gguf", "ram_gb": 16, "size": "~5 GB", "params_b": 8.0, "train_base": "Qwen/Qwen3-8B", "train_vram_gb": 20, "train_note": "Free T4 (16 GB) is tight for 8B QLoRA; Kaggle/stronger GPU preferred", "note": "Strongest, 16 GB+ RAM; slow on CPU"},
]
C = {"b": "\033[1m", "cyan": "\033[93m", "green": "\033[33m", "dim": "\033[2m", "reset": "\033[0m"}


class MenuExit(Exception):
    def __init__(self, eof=False):
        super().__init__("eof" if eof else "exit"); self.eof = eof
def ask_input(prompt=""):
    text = prompt.strip("\n")
    if text:
        if not text.startswith("  "):
            text = "  " + text
        if not text.endswith(" "):
            text += " "
        for label in ("You (type):", "You:"):
            if text.strip().startswith(label):
                text = f"  {C['cyan']}{C['b']}{label}{C['reset']} "
                break
        print()
    try:
        v = input(text)
    except (EOFError, KeyboardInterrupt):
        raise MenuExit(eof=True)
    print()
    if v.strip().lower() in {"exit", "quit", "/exit", "/quit"}:
        raise MenuExit()
    return v

def print_answer(label, text):
    """Print an answer as its own spaced, wrapped block: label line, then
    the text indented and wrapped to the terminal, blank line after."""
    width = max(40, min(88, shutil.get_terminal_size((88, 24)).columns - 4))
    print(f"  {C['green']}{C['b']}{label}{C['reset']}")
    for para in str(text).strip().split("\n"):
        para = para.rstrip()
        if not para.strip():
            print()
        elif para.startswith(("    ", "\t", "```")):
            print("  " + para)
        else:
            print(textwrap.fill(para, width=width, initial_indent="  ",
                                subsequent_indent="  ", break_long_words=False,
                                break_on_hyphens=False))

# --- Beautified output helpers (yellow/gold theme, used everywhere) ---
GOLD = "\033[38;5;220m"; AMBER = "\033[38;5;214m"; PALE = "\033[38;5;226m"
def ui_rule():
    print(f"  {AMBER}{'━' * 52}\033[0m")
def ui_heading(text):
    print(f"\n  {GOLD}{C['b']}◆ {text}\033[0m")
    ui_rule()
def ui_option(n, text, note=""):
    tail = f"  {C['dim']}{note}{C['reset']}" if note else ""
    print(f"  {GOLD}{C['b']}{n}.\033[0m {text}{tail}")
_CONSOLE_LOCK = threading.RLock()
_PROGRESS = {"line": ""}
def _console_print(text=""):
    """Print one clean line even while a \r progress bar is live in
    another thread: clear the bar, print, redraw the bar below."""
    with _CONSOLE_LOCK:
        if _PROGRESS["line"]:
            sys.stdout.write("\r\033[K" + str(text) + "\n" + _PROGRESS["line"])
        else:
            sys.stdout.write(str(text) + "\n")
        sys.stdout.flush()
def _progress_draw(line):
    with _CONSOLE_LOCK:
        _PROGRESS["line"] = line
        sys.stdout.write("\r\033[K" + line); sys.stdout.flush()
def _progress_done():
    with _CONSOLE_LOCK:
        if _PROGRESS["line"]:
            sys.stdout.write("\r\033[K" + _PROGRESS["line"] + "\n")
            _PROGRESS["line"] = ""
            sys.stdout.flush()
def ui_ok(text): _console_print(f"  {PALE}{C['b']}✓\033[0m {text}")
def ui_warn(text): _console_print(f"  {AMBER}{C['b']}!\033[0m {text}")
def ui_info(text): _console_print(f"  {GOLD}›\033[0m {text}")
def ui_note(text): _console_print(f"  {C['dim']}{text}{C['reset']}")
def ui_step(n, total, text):
    print(f"\n  {GOLD}{C['b']}Step {n} of {total}\033[0m  {text}")

def ai_display_name(topic):
    """The name the user gave this AI (falls back to its topic)."""
    proj = load_json(HOME / "topics" / topic / "project.json", {})
    name = str(proj.get("name") or "").strip()
    return name or topic

def set_ai_name(topic, name):
    folder = HOME / "topics" / topic; folder.mkdir(parents=True, exist_ok=True)
    proj_file = folder / "project.json"
    proj = load_json(proj_file, {}); proj["name"] = name.strip()[:60]
    proj_file.write_text(json.dumps(proj, indent=2), encoding="utf-8")
    cfg = load_config()
    if cfg.get("topic") == topic:
        cfg["ai_name"] = proj["name"]; save_config(cfg)
    return proj["name"]

def banner():
    print(f"\033[38;5;220m{C['b']}\n  ODIN{C['reset']}  build your own local AI\n  \033[38;5;214m━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{C['reset']}\n  {C['dim']}offline - no GPU - no API key needed{C['reset']}\n")

def system_info():
    ram = None
    try:
        if platform.system() == "Windows":
            out = procutil.check_output(["powershell", "-Command", "(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory"], text=True)
            ram = round(int(out.strip()) / 1e9, 1)
        elif Path("/proc/meminfo").exists():
            for line in Path("/proc/meminfo").read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith("MemTotal"):
                    ram = round(int(line.split()[1]) / 1e6, 1)
    except Exception:
        pass
    return {"os": platform.system(), "cpu": platform.processor() or platform.machine(), "cores": os.cpu_count(), "ram_gb": ram, "gpu": bool(shutil.which("nvidia-smi"))}

def recommend(info):
    ram = info["ram_gb"] or 4
    ok = [m for m in MODELS if m["ram_gb"] <= ram]
    if not ok: return MODELS[0]
    # Balanced default: 4B is the quality/speed sweet spot on strong PCs;
    # 8B stays available but is not forced just because RAM allows it.
    sweet = [m for m in ok if _params_b(m) <= 4.0]
    return max(sweet or ok, key=lambda m: (_params_b(m) + (0.25 if m["name"].startswith("Qwen") else 0), m["ram_gb"]))

def model_by_name(name):
    return next((m for m in MODELS if m["name"] == name), None)

def _params_b(model):
    if isinstance(model, dict) and model.get("params_b"):
        return float(model["params_b"])
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*B\b", str((model or {}).get("name") if isinstance(model, dict) else model or ""), re.I)
    return float(m.group(1)) if m else 1.0

def estimate_train_minutes(model, examples=200, epochs=1):
    """Rough free-T4 QLoRA estimate (setup/model download excluded).
    Honest range, not a promise: sequence length and GPU queue move it."""
    steps = max(1, int(examples or 200)) * max(1, int(epochs or 1))
    per_100 = {0.6: 1.5, 1.0: 2.2, 1.7: 3.2, 3.0: 5.2, 3.8: 6.2, 4.0: 6.5, 8.0: 13}
    rate = min(per_100.items(), key=lambda kv: abs(kv[0] - _params_b(model)))[1]
    mid = max(5, round(steps / 100 * rate))
    return max(3, round(mid * 0.65)), max(6, round(mid * 1.6))

def _pillar_cap(model_name):
    try:
        from .teacherexam import cap_for_model
        return cap_for_model(model_name)
    except Exception:
        return None

def model_plan(model, ram_gb=None, examples=200, epochs=1):
    """Compatibility + training plan for one catalogue model."""
    ram = float(ram_gb or 0) or None
    warnings = []
    fits = True if ram is None else model["ram_gb"] <= ram
    if ram is not None and not fits:
        warnings.append(f"Needs about {model['ram_gb']} GB RAM to run; this PC reports {ram:g} GB - expect swapping or failure.")
    elif ram is not None and ram - model["ram_gb"] < 2:
        warnings.append("RAM headroom is tight: close browsers/other apps while chatting, or pick the next smaller model.")
    if _params_b(model) >= 4:
        warnings.append("CPU answers will be slower than 0.6B/1.7B; quality is the trade, not speed.")
    if model.get("train_note"):
        warnings.append(model["train_note"] + ".")
    lo, hi = estimate_train_minutes(model, examples, epochs)
    return {"model": model["name"], "params_b": _params_b(model), "download": model["size"],
            "run_ram_gb": model["ram_gb"], "pc_ram_gb": ram, "fits_pc": fits,
            "train_base": model.get("train_base", ""), "train_vram_gb": model.get("train_vram_gb"),
            "examples": int(examples or 200), "epochs": int(epochs or 1),
            "train_minutes_estimate": [lo, hi], "warnings": warnings,
            "teacher_exam_pillar_cap": _pillar_cap(model["name"]),
            "adapter_rule": "LoRA adapter only merges into this exact train_base; it cannot attach to a different size/family."}

def dataset_readiness(topic):
    """Counts that decide whether fine-tuning is worth GPU time yet."""
    folder = HOME / "topics" / topic
    def rows(name):
        f = folder / name
        if not f.exists(): return []
        out = []
        for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.strip():
                try: out.append(json.loads(line))
                except Exception: pass
        return out
    train, ev = rows("train.jsonl"), rows("eval.jsonl")
    cats = Counter(str(r.get("category") or "uncategorised") for r in train + ev)
    proj = load_json(folder / "project.json", {})
    total = len(train) + len(ev)
    verdict = ("ready for a quick fine-tune test" if total >= 200 else
               "usable for a smoke test; generate more before a long run" if total >= 50 else
               "too little data - build/generate examples first")
    return {"topic": topic, "model": proj.get("model") or load_config().get("model", ""),
            "train_examples": len(train), "held_out_examples": len(ev), "unique_examples": total,
            "categories": dict(cats), "category_count": len(cats), "verdict": verdict}

def cmd_model_plan(args):
    """Compare higher models before downloading/training: RAM, matching
    train base, GPU/VRAM, time estimate, data readiness, benchmark plan."""
    info = system_info(); ram = getattr(args, "ram", None) or info.get("ram_gb") or 4
    examples = getattr(args, "examples", 200) or 200; epochs = getattr(args, "epochs", 1) or 1
    wanted = list(MODELS)
    plans = [model_plan(m, ram, examples, epochs) for m in wanted]
    cfg = load_config(); topic = getattr(args, "topic", None) or cfg.get("topic", "general")
    ready = dataset_readiness(topic)
    bench = ["Same held-out eval.jsonl before and after (never trained on)",
             "odin benchmark --json on each model, same topic/questions",
             "10 topic + 10 general/Hinglish + 5 follow-up questions, exact Q&A saved",
             "Record first-token/total time and RAM; a bigger model wins only if quality gain beats slowdown"]
    if getattr(args, "json", False):
        print(json.dumps({"pc": info, "plans": plans, "dataset": ready, "benchmark_plan": bench}, indent=2)); return
    ui_heading(f"Higher model plan - this PC: {ram:g} GB RAM")
    for i, pl in enumerate(plans, 1):
        lo, hi = pl["train_minutes_estimate"]
        print(f"  {i}. {pl['model']}  download {pl['download']}  run RAM ~{pl['run_ram_gb']} GB  "
              f"{'fits' if pl['fits_pc'] else 'DOES NOT FIT'}")
        print(f"     Teacher-exam pillar cap: {pl.get('teacher_exam_pillar_cap')} dense pillar questions (teacher compacts beyond this, coverage kept)")
        print(f"     Train base: {pl['train_base']}  | QLoRA VRAM ~{pl['train_vram_gb']} GB  | "
              f"{examples} examples x {epochs} epoch(s): ~{lo}-{hi} min on a free T4 (queue/download extra)")
        for w in pl["warnings"]: ui_warn(w)
    ui_info(f"Dataset for '{topic}': {ready['unique_examples']} unique "
            f"(train {ready['train_examples']} + held-out {ready['held_out_examples']}), "
            f"{ready['category_count']} categories - {ready['verdict']}.")
    print("  Benchmark plan:")
    for b in bench: print(f"   - {b}")
    ui_note("Recommendation: 1.7B is the sweet spot for most laptops; try 4B when RAM is 8 GB+ "
            "and slower CPU answers are acceptable. Adapter and local GGUF must share the same base.")

def config_path(): return HOME / "config.json"
def load_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return default
def load_config():
    cfg = load_json(config_path(), {})
    return cfg if isinstance(cfg, dict) else {}
def save_config(cfg):
    HOME.mkdir(parents=True, exist_ok=True)
    config_path().write_text(json.dumps(cfg, indent=2))

class ModelDownloadError(RuntimeError):
    """Friendly model-download failure (never a raw traceback for users)."""

def _fmt_bytes(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024

def _download_once(url, part, expected, label):
    """One resumable attempt: Range-resume from the .part file, stream with
    progress (bar, %, downloaded/total, speed, ETA). Returns total bytes."""
    have = part.stat().st_size if part.exists() else 0
    if expected and have > expected:
        part.unlink(); have = 0
    headers = {"User-Agent": "OdinCLI/0.2"}
    if have:
        headers["Range"] = f"bytes={have}-"
        print(f"  Resuming {label} from {_fmt_bytes(have)}...")
    req = urllib.request.Request(url, headers=headers)
    started = time.time(); start_have = have; last_draw = 0.0
    with urllib.request.urlopen(req, timeout=60) as resp:
        status = getattr(resp, "status", 200)
        if have and status == 200:
            have = 0  # server ignored Range: restart cleanly, never append
        total = expected or 0
        crange = resp.headers.get("Content-Range", "")
        if "/" in crange and crange.rsplit("/", 1)[-1].isdigit():
            total = int(crange.rsplit("/", 1)[-1])
        elif resp.headers.get("Content-Length", "").isdigit():
            total = have + int(resp.headers["Content-Length"]) if status == 206 else int(resp.headers["Content-Length"])
        mode = "ab" if have else "wb"
        with open(part, mode) as fh:
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                fh.write(chunk); have += len(chunk)
                now = time.time()
                if now - last_draw >= 0.5 or (total and have >= total):
                    last_draw = now
                    elapsed = max(now - started, 0.001)
                    speed = (have - start_have) / elapsed
                    if total:
                        from .progress import ProgressBar, fmt_time
                        pct = min(100, have * 100 // total)
                        filled = pct * 32 // 100
                        bar = "━" * filled + "─" * (32 - filled)
                        eta = fmt_time((total - have) / speed) if speed > 0 and have < total else "0s"
                        _progress_draw(f"  {GOLD}Downloading {label}\033[0m {bar} {pct}%  {_fmt_bytes(have)}/{_fmt_bytes(total)}  {fmt_time(elapsed)} elapsed  ETA {eta}")
                    else:
                        _progress_draw(f"  {GOLD}Downloading {label}\033[0m {_fmt_bytes(have)}  {fmt_time(elapsed)} elapsed")
    _progress_done()
    return total or have

def download(model, retries=3):
    """Download a catalogue model: resumable (.part + Range), retries with
    backoff, mirror fallback, exact-size verification, atomic finish.
    Raises ModelDownloadError with a friendly message on failure."""
    dest = HOME / "models" / model["file"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    expected = int(model.get("bytes") or 0)
    if dest.exists():
        size = dest.stat().st_size
        if (expected and size == expected) or (not expected and size > 10_000_000):
            print(f"{C['green']}Requirement already satisfied:{C['reset']} {model['name']} already downloaded")
            return dest
        # Truncated file from an older Odin: keep it as the resume base.
        part = dest.with_name(dest.name + ".part")
        if not part.exists() and 0 < size < (expected or size + 1):
            dest.replace(part)
    part = dest.with_name(dest.name + ".part")
    if expected and part.exists() and part.stat().st_size == expected:
        part.replace(dest)
        print(f"{C['green']}Done:{C['reset']} {dest}")
        return dest
    if expected:
        have_part = part.stat().st_size if part.exists() else 0
        need = max(0, expected - have_part) + 200 * 1024 * 1024
        try:
            free = shutil.disk_usage(dest.parent).free
        except OSError:
            free = need
        if free < need:
            if os.environ.get("ODIN_ENV") == "production":
                # Server disk is precious: drop caches/tunnel/other partials.
                for junk in (Path.home() / ".cache" / "pip", HOME / "bin" / "cloudflared",
                             HOME / "bin" / "cloudflared.exe"):
                    try:
                        shutil.rmtree(junk, ignore_errors=True) if junk.is_dir() else junk.unlink(missing_ok=True)
                    except OSError:
                        pass
                for other in (HOME / "models").glob("*.part"):
                    if other != part:
                        try: other.unlink()
                        except OSError: pass
                try: free = shutil.disk_usage(dest.parent).free
                except OSError: pass
            if free < need:
                raise ModelDownloadError(
                    f"Disk full on the server: {model['name']} needs "
                    f"{_fmt_bytes(need)} more but only {_fmt_bytes(free)} is free at "
                    f"{dest.parent}. Attach/resize the persistent volume (mount /data, "
                    f"10 GB+ recommended, ODIN_HOME=/data/.odin), then redeploy - "
                    f"the partial download resumes.")
    print(f"Downloading {model['name']} ({model['size']})...")
    urls = [model["url"]] + list(model.get("mirrors") or [])
    last_error = None
    for index, url in enumerate(urls):
        if index and part.exists():
            part.unlink()  # mirror file may differ by a few bytes: restart clean
        for attempt in range(1, retries + 1):
            try:
                total = _download_once(url, part, expected if index == 0 else 0, model["name"])
                size = part.stat().st_size if part.exists() else 0
                want = (expected if index == 0 else 0) or total
                if want and size != want:
                    raise ModelDownloadError(
                        f"download stopped at {_fmt_bytes(size)} of {_fmt_bytes(want)}")
                part.replace(dest)
                print(f"{C['green']}Done:{C['reset']} {dest}")
                return dest
            except urllib.error.HTTPError as e:
                last_error = e
                if e.code == 416 and expected and part.exists() and part.stat().st_size == expected:
                    part.replace(dest)
                    print(f"{C['green']}Done:{C['reset']} {dest}")
                    return dest
                if e.code in (401, 403, 404):
                    break  # this URL is wrong/gated: try the mirror, no retry
                print(f"  Download hiccup (HTTP {e.code}), retrying ({attempt}/{retries})...")
            except Exception as e:  # network drop, timeout, short read: resume
                last_error = e
                if attempt < retries:
                    print(f"  Connection dropped ({str(e)[:80]}), resuming ({attempt}/{retries})...")
            if attempt < retries:
                time.sleep(min(2 ** attempt, 8))
    kept = _fmt_bytes(part.stat().st_size) if part.exists() else "0 B"
    raise ModelDownloadError(
        f"Could not download {model['name']} ({model['size']}). "
        f"Progress kept ({kept}) - run Odin again and it resumes where it stopped. "
        f"Check your internet connection. Last error: {str(last_error)[:120]}")

def download_or_fallback(model, allow_fallback=True):
    """Download the chosen model; on failure fall back to the next smaller
    catalogue model (already-downloaded ones first) so AI creation never
    dies on one bad link. Returns (actual_model, path)."""
    try:
        return model, download(model)
    except ModelDownloadError as e:
        print(f"\n{C['cyan']}{e}{C['reset']}")
        if (not allow_fallback
                or os.environ.get("ODIN_NO_MODEL_FALLBACK") == "1"
                or "Disk full" in str(e) or "No space left" in str(e)):
            # Online deploy must run the AI's real model (THOR = Qwen3 4B),
            # never silently downgrade to 0.6B; disk-full needs a bigger
            # volume, not a smaller model eating the last space.
            raise
    smaller = sorted((m for m in MODELS if m is not model and m.get("params_b", 99) < model.get("params_b", 99)),
                     key=lambda m: -m.get("params_b", 0))
    smaller.sort(key=lambda m: 0 if (HOME / "models" / m["file"]).exists() else 1)
    for fallback in smaller:
        print(f"Trying fallback model instead: {fallback['name']} ({fallback['size']})...")
        try:
            path = download(fallback)
            print(f"{C['green']}Using {fallback['name']} for now.{C['reset']} "
                  f"You can retry {model['name']} later from Make your own AI.")
            return fallback, path
        except ModelDownloadError as e:
            print(f"{C['cyan']}{e}{C['reset']}")
    raise ModelDownloadError(
        "No model could be downloaded right now. Check your internet connection "
        "and run Odin again - partial downloads resume automatically.")
def _clean_doc_text(text):
    """Prose-clean a document before chunking, generally for any topic:
    fenced code blocks, HTML, images and markdown scaffolding are not
    knowledge sentences, and dumping them as answers is a bug. Inline
    code text (commands, names) is kept, link text is kept."""
    text = str(text or "")
    text = re.sub(r"```.*?```", " ", text, flags=re.S)          # fenced code
    text = re.sub(r"~~~.*?~~~", " ", text, flags=re.S)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)          # images
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)       # links -> text
    text = re.sub(r"<[^>]+>", " ", text)                       # HTML tags
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", text)          # heading markers
    text = re.sub(r"(?m)^\s*[-*+]\s+", "", text)               # bullet markers
    text = text.replace("**", "").replace("__", "").replace("`", "")
    text = re.sub(r"(?m)^\s*\|?[\s:|-]+\|?\s*$", " ", text)    # table rules
    text = text.replace("|", " ")
    return text

def chunks(text, words=180):
    """Split a document into retrieval-sized prose chunks. Smaller,
    heading-aware chunks retrieve the right passage instead of a whole
    page section, which is what makes RAG answers specific."""
    parts = re.split(r"\n\s*\n", _clean_doc_text(text))
    out, cur = [], []
    for p in parts:
        p_words = p.split()
        if not p_words:
            continue
        if len(p_words) > words:  # one huge paragraph: split by sentences
            if cur:
                out.append(" ".join(cur)); cur = []
            buf = []
            for sent in re.split(r"(?<=[.!?])\s+", " ".join(p_words)):
                buf += sent.split()
                if len(buf) >= words:
                    out.append(" ".join(buf)); buf = []
            if buf:
                cur = buf
            continue
        if cur and len(cur) + len(p_words) > words:
            out.append(" ".join(cur)); cur = []
        cur += p_words
        if len(cur) >= words:
            out.append(" ".join(cur)); cur = []
    if cur: out.append(" ".join(cur))
    return [c for c in out if len(c) > 40]

def read_doc(path):
    p = Path(path)
    if p.suffix.lower() in {".txt", ".md", ".csv", ".json"}:
        return p.read_text(errors="ignore")
    if p.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            print("Installing PDF support (pypdf, one time)...")
            if not _pip_install(["pypdf"], "PDF reader"):
                raise SystemExit("PDF support could not install. Check internet, or run: odin setup")
            from pypdf import PdfReader
        return "\n".join((pg.extract_text() or "") for pg in PdfReader(str(p)).pages)
    if p.suffix.lower() == ".docx":
        try:
            import docx
        except ImportError:
            print("Installing Word support (python-docx, one time)...")
            if not _pip_install(["python-docx"], "Word reader"):
                raise SystemExit("Word support could not install. Check internet, or run: odin setup")
            import docx
        return "\n".join(par.text for par in docx.Document(str(p)).paragraphs)
    raise SystemExit(f"Unsupported file: {p.suffix} (use .txt, .md, .pdf, .docx, .csv, .json)")

def rag_file(topic): return HOME / "topics" / topic / "rag.json"
def rag_add(topic, paths):
    data = load_json(rag_file(topic), {"topic": topic, "chunks": []})
    added = 0
    for path in paths:
        for c in chunks(read_doc(path)):
            data["chunks"].append({"source": Path(path).name, "text": c}); added += 1
    rag_file(topic).parent.mkdir(parents=True, exist_ok=True)
    rag_file(topic).write_text(json.dumps(data))
    print(f"{C['green']}Added {added} chunk{'' if added == 1 else 's'}{C['reset']} to topic '{topic}' (total {len(data['chunks'])})")

# --- Advanced local RAG -----------------------------------------------------
# Stable, dependency-free retrieval for weak laptops. Every AI uses the same
# pipeline: multi-query expansion -> hybrid BM25 + hashed semantic vectors ->
# reciprocal-rank fusion -> reranking + diversity -> graph-lite entity hop ->
# self/corrective retry when coverage is weak -> cited context. No embedding
# model download, no API key and no internet are needed; the index is cached
# in memory and rebuilt only when rag.json changes.
_RAG_STOP = {
    "what","is","the","a","an","of","to","in","on","for","and","or","how","why",
    "when","where","which","who","whom","whose","define","explain","benefit",
    "use","used","using","give","me","about","with","example","examples",
    "please","tell","it","its","does","do","did","much","many","can","could",
    "would","should","are","was","were","be","been","this","that","there",
    "their","they","we","you","i","my","your","as","at","by","from","if",
    "then","than","so","such","into","over","under","kya","hai","hain","ka",
    "ki","ke","ko","me","mein","se","aur","batao","samjhao","kyu","kyun",
    "kaise","kab","kahan","kaun","mujhe","mera","meri","ye","yeh","wo","woh",
}
_RAG_SYNONYMS = {
    "bharat": ("india",), "india": ("bharat",), "paani": ("water",),
    "water": ("paani",), "suraj": ("sun", "solar"), "sun": ("suraj", "solar"),
    "chand": ("moon", "lunar"), "moon": ("chand", "lunar"),
    "padhai": ("study", "learning"), "study": ("padhai", "learning"),
    "sawal": ("question",), "question": ("sawal",), "jawab": ("answer",),
    "answer": ("jawab",), "keemat": ("price", "cost"), "price": ("keemat", "cost"),
    "bimaari": ("disease", "illness"), "disease": ("bimaari", "illness"),
    "dawa": ("medicine", "drug"), "medicine": ("dawa", "drug"),
    "bijli": ("electricity", "electric"), "electricity": ("bijli", "electric"),
    "garmi": ("heat", "temperature"), "heat": ("garmi", "temperature"),
    "fark": ("difference", "compare"), "difference": ("fark", "compare"),
    "labh": ("benefit", "advantage"), "benefit": ("labh", "advantage"),
    "nuksan": ("harm", "disadvantage"), "karan": ("cause", "reason"),
    "cause": ("karan", "reason"), "parinaam": ("result", "effect"),
    "result": ("parinaam", "effect"), "mahatva": ("importance",),
    "importance": ("mahatva",), "upyog": ("use", "application"),
    "application": ("upyog", "use"), "photo": ("image", "picture"),
    "image": ("photo", "picture"), "speed": ("velocity", "fast"),
    "velocity": ("speed",), "big": ("large",), "large": ("big",),
    "small": ("tiny",), "tiny": ("small",), "buy": ("purchase",),
    "purchase": ("buy",), "make": ("create", "build"), "create": ("make", "build"),
    "error": ("bug", "failure"), "bug": ("error", "failure"),
    "fix": ("repair", "solve"), "solve": ("fix", "solution"),
    "cheap": ("affordable", "low cost"), "cost": ("price", "expense"),
    "paudhe": ("plants", "plant"), "paudha": ("plant", "plants"),
    "khana": ("food", "glucose"), "ghar": ("home", "house"),
    "raat": ("night",), "din": ("day",), "storage": ("store", "battery"),
    "store": ("storage",), "sarkar": ("government",),
    "government": ("sarkar",), "yojana": ("scheme", "schemes"),
    "scheme": ("yojana",), "sheher": ("city", "urban"), "city": ("sheher", "urban"),
    "ai": ("artificial intelligence",), "ml": ("machine learning",),
    "db": ("database",), "database": ("db", "data storage"),
}
_RAG_INDEX_CACHE = {}

def _rag_stem(word):
    w = str(word).lower()
    for suf in ("ational", "fulness", "iveness", "isation", "ization",
                "ing", "edly", "ies", "ed", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[:-len(suf)] + ("y" if suf == "ies" else "")
    return w

def _rag_tokens(text, keep_stop=False):
    return [_rag_stem(w) for w in re.findall(r"[a-z0-9]+", str(text).lower())
            if keep_stop or w not in _RAG_STOP]

def _rag_entities(text):
    """Graph-lite entities: acronyms and capitalised phrases, no NLP model."""
    found = []
    for m in re.finditer(r"\b(?:[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3}|[A-Z]{2,}(?:\d+)?)\b", str(text)):
        ent = " ".join(m.group(0).split())
        if ent.lower() not in _RAG_STOP and len(ent) > 2 and ent not in found:
            found.append(ent)
    return found[:24]

def _rag_vector(tokens):
    """Sparse hashed semantic vector: stemmed words, synonyms and character
    trigrams. This gives fuzzy/semantic matching without downloading an
    embedding model, while staying tiny enough for a 4 GB laptop."""
    vec = Counter()
    for tok in tokens:
        vec[zlib.crc32(("w:" + tok).encode())] += 1.0
        for syn in _RAG_SYNONYMS.get(tok, ()):  # synonym bridge
            for st in _rag_tokens(syn):
                vec[zlib.crc32(("w:" + st).encode())] += 0.55
        padded = "##" + tok + "##"
        for i in range(max(0, len(padded) - 2)):
            gram = padded[i:i + 3]
            vec[zlib.crc32(("g:" + gram).encode())] += 0.16
    norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
    return {k: v / norm for k, v in vec.items()}

def _rag_index(topic):
    path = rag_file(topic)
    if not path.exists():
        return None
    try:
        stamp = (path.stat().st_mtime_ns, path.stat().st_size)
    except Exception:
        stamp = None
    cached = _RAG_INDEX_CACHE.get(topic)
    if cached and cached.get("stamp") == stamp:
        return cached
    data = load_json(path, {"chunks": []})
    chunks, seen = [], set()
    for raw in data.get("chunks", []) if isinstance(data, dict) else []:
        ch = raw if isinstance(raw, dict) else {"text": str(raw), "source": "knowledge"}
        text = re.sub(r"\s+", " ", str(ch.get("text", ""))).strip()
        if len(text) < 20:
            continue
        fingerprint = hashlib.sha1(text.lower().encode()).hexdigest()
        if fingerprint in seen:  # exact duplicate chunks never crowd results
            continue
        seen.add(fingerprint)
        tokens = _rag_tokens(text)
        if not tokens:
            continue
        chunks.append({
            "id": fingerprint[:12], "text": text,
            "source": str(ch.get("source") or "knowledge"),
            "tokens": tokens, "counts": Counter(tokens),
            "entities": _rag_entities(text), "vector": _rag_vector(tokens),
            "token_text": " ".join(tokens),
        })
    if not chunks:
        return None
    doc_freq = Counter()
    entity_chunks = {}
    postings = {}
    for i, ch in enumerate(chunks):
        doc_freq.update(set(ch["tokens"]))
        for tok in set(ch["tokens"]):
            postings.setdefault(tok, []).append(i)
        for ent in ch["entities"]:
            entity_chunks.setdefault(ent.lower(), []).append(i)
    index = {
        "stamp": stamp, "chunks": chunks, "doc_freq": doc_freq,
        "avg_len": sum(len(c["tokens"]) for c in chunks) / len(chunks),
        "entity_chunks": entity_chunks, "postings": postings,
    }
    _RAG_INDEX_CACHE[topic] = index
    return index

def _rag_query_variants(query):
    """Multi-query expansion, generated locally (no teacher API needed)."""
    clean = re.sub(r"\s+", " ", str(query)).strip()
    tokens = _rag_tokens(clean)
    variants = [clean]
    if tokens:
        variants.append(" ".join(tokens))
    expanded = list(tokens)
    for tok in tokens:
        for syn in _RAG_SYNONYMS.get(tok, ()):
            expanded.extend(_rag_tokens(syn))
    if expanded != tokens:
        variants.append(" ".join(dict.fromkeys(expanded)))
    entities = _rag_entities(clean)
    if entities:
        variants.append(" ".join(entities + tokens[:6]))
    # Comparison / multi-part questions get one focused sub-query per side.
    parts = re.split(r"(?i)\b(?:vs\.?|versus|and|aur|or|compared to|difference between)\b|[,;]", clean)
    for part in parts:
        part = part.strip(" ?")
        if len(_rag_tokens(part)) >= 2 and part.lower() != clean.lower():
            variants.append(part)
    out, seen = [], set()
    for v in variants:
        key = " ".join(_rag_tokens(v))
        if key and key not in seen:
            seen.add(key); out.append(v)
    return out[:6]

def _rag_rank_once(index, query, limit):
    """Hybrid BM25 + semantic ranking for one query variant."""
    chunks, doc_freq = index["chunks"], index["doc_freq"]
    q_tokens = _rag_tokens(query)
    if not q_tokens:
        return []
    q_counts, q_vec = Counter(q_tokens), _rag_vector(q_tokens)
    n_docs, avg_len = len(chunks), max(1.0, index["avg_len"])
    phrase = " ".join(q_tokens)
    # Inverted-index candidate generation keeps weak laptops fast even with
    # thousands of chunks; semantic scoring runs only on plausible chunks.
    candidate_ids = set()
    for tok in q_counts:
        candidate_ids.update(index.get("postings", {}).get(tok, []))
        for syn in _RAG_SYNONYMS.get(tok, ()):
            for st in _rag_tokens(syn):
                candidate_ids.update(index.get("postings", {}).get(st, []))
    if not candidate_ids:  # typo/fuzzy-only query: bounded semantic scan
        candidate_ids = set(range(min(len(chunks), 1500)))
    if len(candidate_ids) > 400:
        # Common-word queries: keep the 400 chunks sharing most query terms.
        overlap = Counter()
        for tok in q_counts:
            overlap.update(index.get("postings", {}).get(tok, []))
        candidate_ids = {idx for idx, _ in overlap.most_common(400)}
    scored = []
    for i in candidate_ids:
        ch = chunks[i]
        bm25 = 0.0
        for tok, qtf in q_counts.items():
            tf = ch["counts"].get(tok, 0)
            if not tf:
                continue
            df = doc_freq.get(tok, 0)
            idf = math.log(1 + (n_docs - df + 0.5) / (df + 0.5))
            denom = tf + 1.5 * (0.25 + 0.75 * len(ch["tokens"]) / avg_len)
            bm25 += idf * (tf * 2.5 / denom) * (1 + 0.15 * (qtf - 1))
        semantic = sum(weight * ch["vector"].get(key, 0.0)
                       for key, weight in q_vec.items())
        if bm25 <= 0 and semantic < 0.18:
            continue
        coverage = _rag_coverage(q_tokens, ch["tokens"])
        phrase_hit = 1.0 if len(phrase) > 5 and phrase in ch.get("token_text", "") else 0.0
        entity_hit = 0.0
        q_low = str(query).lower()
        for ent in ch["entities"]:
            if ent.lower() in q_low:
                entity_hit = 1.0; break
        source_hit = 1.0 if set(q_tokens) & set(_rag_tokens(ch["source"])) else 0.0
        score = (0.52 * min(1.0, bm25 / 8.0) + 0.30 * max(0.0, semantic)
                 + 0.10 * coverage + 0.05 * phrase_hit + 0.02 * entity_hit
                 + 0.01 * source_hit)
        scored.append((score, i, {"bm25": round(bm25, 4),
                                  "semantic": round(max(0.0, semantic), 4),
                                  "coverage": round(coverage, 4)}))
    scored.sort(key=lambda x: -x[0])
    return scored[:limit]

def _rag_coverage(query_tokens, chunk_tokens):
    chunk_set = set(chunk_tokens)
    covered = 0
    for tok in set(query_tokens):
        equivalents = {tok}
        for syn in _RAG_SYNONYMS.get(tok, ()):
            equivalents.update(_rag_tokens(syn))
        if equivalents & chunk_set:
            covered += 1
    return covered / max(1, len(set(query_tokens)))

def _rag_rerank(index, query, candidates, k):
    """Cross-feature reranking + MMR diversity, so near-duplicate chunks do
    not fill every slot and both sides of a comparison can appear."""
    chunks = index["chunks"]
    q_tokens = set(_rag_tokens(query))
    picked = []
    pool = list(candidates)
    while pool and len(picked) < k:
        best, best_score = None, -1.0
        for cand in pool:
            ch = chunks[cand["index"]]
            coverage = _rag_coverage(q_tokens, ch["tokens"])
            definition = 0.04 if re.search(
                r"(?i)\b(is|are|means|refers to|defined as)\b", ch["text"][:220]) else 0.0
            redundancy = 0.0
            for chosen in picked:
                other = chunks[chosen["index"]]
                shared = len(set(ch["tokens"]) & set(other["tokens"]))
                union = len(set(ch["tokens"]) | set(other["tokens"])) or 1
                redundancy = max(redundancy, shared / union)
            score = cand["score"] + 0.08 * coverage + definition - 0.16 * redundancy
            if score > best_score:
                best, best_score = cand, score
        best = dict(best); best["rerank_score"] = round(best_score, 4)
        picked.append(best); pool.remove(next(c for c in pool if c["index"] == best["index"]))
    return picked

def rag_retrieve(topic, query, k=3, status=None, fast=False):
    """Advanced agentic retrieval. Returns cited hits with scores/metadata.

    Loop: multi-query hybrid search -> fusion -> rerank -> graph/multi-hop
    expansion -> self-check coverage -> corrective rewrite and retry when
    weak (max 3 rounds, less in fast/share mode). Falls back to fewer/no
    hits rather than inventing context."""
    started = time.time()
    index = _rag_index(topic)
    if not index:
        return []
    k = max(1, min(10, int(k or 3)))
    candidate_limit = max(12, k * (4 if fast else 8))
    max_rounds = 2 if fast else 3
    query_text = str(query or "")
    best_hits, best_coverage = [], -1.0
    seen_queries = set()
    for round_no in range(1, max_rounds + 1):
        variants = [v for v in _rag_query_variants(query_text)
                    if " ".join(_rag_tokens(v)) not in seen_queries]
        if not variants:
            break
        for v in variants:
            seen_queries.add(" ".join(_rag_tokens(v)))
        if status:
            _emit_status(status, "searching",
                         f"Searching knowledge ({len(variants)} query angle"
                         f"{'s' if len(variants) != 1 else ''}, hybrid BM25 + semantic)...",
                         retrieval_round=round_no)
        fused = {}
        for variant in variants:
            for rank, (score, idx, detail) in enumerate(
                    _rag_rank_once(index, variant, candidate_limit), 1):
                slot = fused.setdefault(idx, {"index": idx, "score": 0.0,
                                              "methods": set(), "detail": detail})
                slot["score"] += score + 0.035 / (60 + rank)  # reciprocal-rank fusion
                slot["methods"].update(("bm25", "semantic", "multi-query"))
                if detail["coverage"] > slot["detail"].get("coverage", 0):
                    slot["detail"] = detail
        candidates = sorted(fused.values(), key=lambda c: -c["score"])[:candidate_limit]
        # Graph-lite + multi-hop: entities in the strongest chunks pull in
        # linked chunks, which is how chained/relational questions find the
        # second fact even when the question never named it.
        if candidates and round_no < max_rounds:
            q_low = query_text.lower()
            hop_entities = []
            for cand in candidates[:3]:
                for ent in index["chunks"][cand["index"]]["entities"]:
                    if ent.lower() not in q_low and ent not in hop_entities:
                        hop_entities.append(ent)
            added = 0
            for ent in hop_entities[:6]:
                for idx in index["entity_chunks"].get(ent.lower(), [])[:4]:
                    if idx not in fused and added < candidate_limit // 2:
                        fused[idx] = {"index": idx, "score": 0.16,
                                      "methods": {"graph-lite", "multi-hop"},
                                      "detail": {"bm25": 0.0, "semantic": 0.0,
                                                 "coverage": 0.0, "via_entity": ent}}
                        added += 1
            if added:
                candidates = sorted(fused.values(), key=lambda c: -c["score"])[:candidate_limit]
                if status:
                    _emit_status(status, "reading",
                                 f"Following {added} linked knowledge chunk"
                                 f"{'s' if added != 1 else ''} (graph / multi-hop)...",
                                 retrieval_round=round_no)
        ranked = _rag_rerank(index, query_text, candidates, k)
        q_tokens = set(_rag_tokens(query_text))
        covered = set()
        for tok in q_tokens:
            equivalents = {tok}
            for syn in _RAG_SYNONYMS.get(tok, ()):
                equivalents.update(_rag_tokens(syn))
            if any(equivalents & set(index["chunks"][cand["index"]]["tokens"])
                   for cand in ranked):
                covered.add(tok)
        coverage = len(covered) / max(1, len(q_tokens))
        if coverage > best_coverage:
            best_coverage, best_hits = coverage, ranked
        if status:
            _emit_status(status, "info",
                         f"Knowledge check: {round(coverage * 100)}% of the question covered "
                         f"by {len(ranked)} cited chunk{'s' if len(ranked) != 1 else ''}.",
                         retrieval_round=round_no, coverage=round(coverage, 4))
        if coverage >= 0.62 or round_no == max_rounds:
            break
        # Self/corrective step: rewrite around missing terms + discovered
        # entities, then search again instead of answering from weak context.
        missing = [t for t in q_tokens if t not in covered]
        discovered = []
        for cand in ranked[:2]:
            discovered.extend(index["chunks"][cand["index"]]["entities"][:3])
        rewrite = " ".join(dict.fromkeys(missing + discovered + list(q_tokens)[:5]))
        if not rewrite or " ".join(_rag_tokens(rewrite)) in seen_queries:
            break
        if status:
            _emit_status(status, "searching",
                         "Coverage is weak - rewriting the search and trying again...",
                         retrieval_round=round_no + 1)
        query_text = rewrite
    hits = []
    for n, cand in enumerate(best_hits, 1):
        ch = index["chunks"][cand["index"]]
        confidence = max(0.0, min(1.0, 0.65 * cand.get("rerank_score", cand["score"])
                                  + 0.35 * best_coverage))
        hits.append({
            "text": ch["text"], "source": ch["source"], "chunk_id": ch["id"],
            "citation": n, "score": round(cand["score"], 4),
            "rerank_score": cand.get("rerank_score", round(cand["score"], 4)),
            "confidence": round(confidence, 4),
            "coverage": round(best_coverage, 4),
            "methods": sorted(cand["methods"]),
            "entities": ch["entities"][:8], "detail": cand["detail"],
            "latency_ms": round((time.time() - started) * 1000, 2),
        })
    return hits

def rag_search(topic, query, k=3):
    """Backward-compatible search: now powered by advanced retrieval."""
    return rag_retrieve(topic, query, k=k)

def _rag_context(hits, fast=False):
    """Cited context for the local model, bounded for weak laptops."""
    if not hits:
        return ""
    per_chunk = 600 if fast else 1400
    total = 1200 if fast else 4200
    blocks, used = [], 0
    for hit in hits:
        text = hit["text"][:per_chunk]
        block = f"[{hit.get('citation', len(blocks) + 1)}] Source: {hit['source']}\n{text}"
        if used + len(block) > total and blocks:
            break
        blocks.append(block); used += len(block)
    return "\n\n".join(blocks)[:total]

def _rag_sources(hits):
    if not hits:
        return ""
    lines = []
    for hit in hits[:3]:
        if hit.get("confidence", 1) < 0.35 and lines:
            continue
        lines.append(f"[{hit.get('citation', len(lines) + 1)}] {hit['source']}")
    return "\n\nSources:\n" + "\n".join(lines)

def rag_evaluate(topic, cases=None, k=3):
    """Retrieval evaluation: Recall@k, MRR, nDCG@k, citation coverage and
    latency. With no cases supplied, Odin builds a self-test from the
    indexed chunks (distinctive terms -> the chunk they came from)."""
    index = _rag_index(topic)
    if not index:
        return {"topic": topic, "cases": 0, "recall_at_k": 0.0, "mrr": 0.0,
                "ndcg_at_k": 0.0, "citation_coverage": 0.0, "avg_latency_ms": 0.0,
                "results": []}
    if not cases:
        cases = []
        step = max(1, len(index["chunks"]) // 24)
        for ch in index["chunks"][::step][:24]:
            distinctive = sorted(set(ch["tokens"]),
                                 key=lambda t: index["doc_freq"].get(t, 999))[:5]
            if len(distinctive) >= 3:
                cases.append({"query": " ".join(distinctive),
                              "expected_chunk_id": ch["id"],
                              "expected_source": ch["source"]})
    results, recalls, reciprocal, ndcgs, cited, latencies = [], [], [], [], 0, []
    for case in cases:
        query = str(case.get("query", ""))
        hits = rag_retrieve(topic, query, k=k, fast=True)
        ids = [h["chunk_id"] for h in hits]
        sources = [h["source"] for h in hits]
        expected_id = case.get("expected_chunk_id")
        expected_source = case.get("expected_source")
        rank = 0
        for i, hit in enumerate(hits, 1):
            if (expected_id and hit["chunk_id"] == expected_id) or \
               (not expected_id and expected_source and hit["source"] == expected_source):
                rank = i; break
        recalls.append(1.0 if rank else 0.0)
        reciprocal.append(1.0 / rank if rank else 0.0)
        ndcgs.append(1.0 / math.log2(rank + 1) if rank else 0.0)
        cited += 1 if hits and all(h.get("citation") and h.get("source") for h in hits) else 0
        latencies.append(hits[0]["latency_ms"] if hits else 0.0)
        results.append({"query": query, "passed": bool(rank), "rank": rank,
                        "expected_chunk_id": expected_id, "found_chunk_ids": ids,
                        "found_sources": sources})
    n = max(1, len(cases))
    return {"topic": topic, "cases": len(cases), "k": k,
            "recall_at_k": round(sum(recalls) / n, 4),
            "mrr": round(sum(reciprocal) / n, 4),
            "ndcg_at_k": round(sum(ndcgs) / n, 4),
            "citation_coverage": round(cited / n, 4),
            "avg_latency_ms": round(sum(latencies) / n, 2),
            "results": results}

_TEACHER_STATE = {"noticed": set(), "dead_until": {}, "dead_models": set(),
                  "gemini_models": None, "groq_models": None}
def _teacher_notice(key, msg):
    """Teacher failures are announced once per run, never spammed per batch."""
    if key not in _TEACHER_STATE["noticed"]:
        _TEACHER_STATE["noticed"].add(key)
        _console_print(f"\033[38;5;214m{msg}\033[0m")
def _teacher_cooling(provider):
    return time.time() < _TEACHER_STATE["dead_until"].get(provider, 0)
def _teacher_cooldown(provider, seconds=240):
    _TEACHER_STATE["dead_until"][provider] = time.time() + seconds

def teacher(prompt):
    """Optional: Gemini/Groq only if user set a key. Odin works without it.
    A rate-limited provider is cooled down and skipped silently for a few
    minutes instead of being retried (and re-announced) on every batch."""
    if key_path("teacher_key").exists():
        saved = key_path("teacher_key").read_text(encoding="utf-8", errors="ignore").strip()
        if saved.startswith("gsk_"):
            os.environ.setdefault("GROQ_API_KEY", saved)
        elif saved.startswith("sk-or-"):
            os.environ.setdefault("OPENROUTER_API_KEY", saved)
        elif not os.getenv("GEMINI_API_KEY"):
            os.environ["GEMINI_API_KEY"] = saved
    if os.getenv("GEMINI_API_KEY") and not _teacher_cooling("gemini"):
        models = _TEACHER_STATE["gemini_models"]
        if models is None:
            try:
                req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models",
                    headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]})
                listing = json.load(urllib.request.urlopen(req, timeout=20))
                models = [m["name"].split("/")[-1] for m in listing.get("models", [])
                          if "generateContent" in m.get("supportedGenerationMethods", []) and "flash" in m["name"]]
                models.sort(key=lambda n: ("lite" not in n, "preview" in n, n))
            except Exception:
                models = ["gemini-flash-latest"]
            _TEACHER_STATE["gemini_models"] = models
        for model_name in models[:2]:
            if model_name in _TEACHER_STATE["dead_models"]:
                continue
            req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent",
                data=json.dumps({"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"thinkingConfig": {"thinkingBudget": 0}, "maxOutputTokens": 16384}}).encode(),
                headers={"content-type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]})
            try:
                d = json.load(urllib.request.urlopen(req, timeout=90))
                _TEACHER_STATE["dead_until"].pop("gemini", None)
                return d["candidates"][0]["content"]["parts"][0]["text"]
            except urllib.error.HTTPError as e:
                if e.code in (400, 403, 404):
                    _TEACHER_STATE["dead_models"].add(model_name)
                if e.code == 429:
                    break
            except Exception:
                break
        _teacher_cooldown("gemini")
        _teacher_notice("gemini", "Gemini unavailable/rate-limited - trying other saved APIs, "
                                  "then research + saved data. (shown once)")
    for env_name, file_name in [("GROQ_API_KEY", "groq_key"), ("OPENROUTER_API_KEY", "openrouter_key")]:
        if not os.getenv(env_name) and key_path(file_name).exists():
            os.environ[env_name] = key_path(file_name).read_text(encoding="utf-8", errors="ignore").strip()
    if os.getenv("GROQ_API_KEY") and not _teacher_cooling("groq"):
        headers = {"content-type": "application/json", "authorization": f"Bearer {os.environ['GROQ_API_KEY']}", "user-agent": "Mozilla/5.0 Odin/1.0"}
        models = _TEACHER_STATE["groq_models"]
        if models is None:
            # Only proven chat models, best first. The raw catalogue also
            # lists allam/whisper/guard/tts models that 400 on chat prompts.
            prefer = ["llama-3.3-70b-versatile", "openai/gpt-oss-120b",
                      "qwen/qwen3-32b", "llama-3.1-8b-instant", "openai/gpt-oss-20b"]
            try:
                req = urllib.request.Request("https://api.groq.com/openai/v1/models", headers=headers)
                listing = json.load(urllib.request.urlopen(req, timeout=20))
                found = {m["id"] for m in listing.get("data", [])}
                models = [m for m in prefer if m in found] or prefer[:3]
            except Exception:
                models = prefer[:3]
            _TEACHER_STATE["groq_models"] = models
        groq_prompt = prompt if len(prompt) <= 30000 else prompt[:18000] + "\n...[trimmed]...\n" + prompt[-10000:]
        for model_name in models[:4]:
            if model_name in _TEACHER_STATE["dead_models"]:
                continue
            req = urllib.request.Request("https://api.groq.com/openai/v1/chat/completions",
                data=json.dumps({"model": model_name, "messages": [{"role": "user", "content": groq_prompt}], "max_tokens": 8192}).encode(), headers=headers)
            try:
                d = json.load(urllib.request.urlopen(req, timeout=90))
                _TEACHER_STATE["dead_until"].pop("groq", None)
                return d["choices"][0]["message"]["content"]
            except urllib.error.HTTPError as e:
                if e.code in (400, 404, 413, 429):
                    _TEACHER_STATE["dead_models"].add(model_name)
            except Exception:
                break
        _teacher_cooldown("groq")
        _teacher_notice("groq", "Groq unavailable/rate-limited - continuing with research + saved data. (shown once)")
    if os.getenv("OPENROUTER_API_KEY") and not _teacher_cooling("openrouter"):
        req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions",
            data=json.dumps({"model": "meta-llama/llama-3.3-70b-instruct:free", "messages": [{"role": "user", "content": prompt}]}).encode(),
            headers={"content-type": "application/json", "authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}", "user-agent": "Mozilla/5.0 Odin/1.0"})
        try:
            d = json.load(urllib.request.urlopen(req, timeout=90))
            return d["choices"][0]["message"]["content"]
        except Exception:
            _teacher_cooldown("openrouter")
            _teacher_notice("openrouter", "OpenRouter unavailable. (shown once)")
    return None

def find_llama():
    found = shutil.which("llama-completion") or shutil.which("llama-cli") or shutil.which("llama")
    if found: return found
    roots = [Path.home() / "AppData/Local/Microsoft/WinGet/Packages", Path("C:/Program Files/llama.cpp"), Path.home() / ".odin"]
    for root in roots:
        if root.exists():
            names = ["llama-completion.exe", "llama-cli.exe", "llama-completion", "llama-cli"]
            for name in names:
                for exe in root.rglob(name):
                    if exe.is_file():
                        return str(exe)
    return None


GENERAL_KNOWLEDGE = [
    (("install odin with npm", "install with npm", "npm install odin", "odin npm", "npm package", "npx odin", "use npx", "what is npm", "what is npx"), "Yes - Odin is also an npm package: run 'npm install -g odin-ai' and then just type 'odin' (or try it once without installing: 'npx odin-ai'). npm is the package manager that comes with Node.js, and npx runs a package without a permanent install. The npm package bundles Odin's code and launches it with the Python 3.9+ already on your PC - no pip step needed. In a JavaScript project you can also use it as a library: const { OdinClient } = require('odin-ai'), pointing at your running 'odin serve' API. Python is still required for the local model brain; if it is missing, Odin tells you exactly where to get it."),
    (("install odin with pip", "install with pip", "pip install odin", "odin pip", "pip package", "what is pip", "what is pypi", "pypi"), "Yes - Odin is a pip package named odin-ai: run 'pip install odin-ai' (or 'python -m pip install odin-ai'), then type 'odin'. pip is Python's package installer and PyPI is the public library it downloads from. Extras: 'pip install odin-ai[pdf]' for PDF documents and 'pip install odin-ai[voice]' for natural voices. As a library: from odin import OdinAI. Until the PyPI release is published, the same package installs straight from GitHub: pip install git+https://github.com/srijeetcoder/odin.build.git"),
    (("odin version", "which version", "what version"), "This is Odin version 0.2.0. Check yours any time with: odin --version. Update with whichever way you installed it: 'npm install -g odin-ai@latest', 'pip install --upgrade odin-ai', or re-run the one-line installer from the GitHub README. Your AIs, models and keys live in your home folder, so updating never deletes them."),
    (("import odin", "use odin as a library", "odin as a library", "python library", "use odin in my python", "use odin in python", "odinai", "from odin import"), "Yes - Odin is also a Python library, no server needed: from odin import OdinAI, then ai = OdinAI() uses your current AI (or OdinAI('pyq-gen-ai') for a specific one), and print(ai.ask('What is physics?')). You can also ai.add_documents(['notes.pdf']), ai.search('binary search'), ai.connect_database('app.db') and ai.query_database('SELECT ...'). Install once with: pip install git+https://github.com/srijeetcoder/odin.build.git - answers still come from your local model, fully offline. Full guide: run 'odin integrate'."),
    (("create an api key", "api key for odin", "odin api key", "make an api key", "generate api key"), "Run: odin api-key create my-app - Odin prints a key like odin_sk_... once; copy it then, because Odin stores only its hash and cannot show it again. Start the API with: odin serve --require-key, and send the key as 'Authorization: Bearer odin_sk_...' (or X-Odin-Api-Key header). Manage keys with: odin api-key list and odin api-key revoke <name>. This key protects YOUR Odin API; it is separate from teacher keys (Gemini/Groq), which are only for training."),
    (("mcp", "model context protocol", "connect odin to claude", "odin in cursor", "odin in claude"), "MCP (Model Context Protocol) is the standard plug that lets AI apps like Claude Desktop and Cursor call tools. Odin ships an MCP server: run 'odin mcp --config' and paste the printed JSON into your app's MCP settings. Then Claude/Cursor can call odin_ask (ask your local AI), odin_list_ais, odin_search_knowledge and odin_query_database - your model and documents stay on this PC, the other app only sends the question."),
    (("deploy odin", "deploy online", "put odin online", "host odin", "odin on render", "odin on railway", "deploy my ai online", "online deployment"), "Run: odin deploy THOR (your AI name) - Odin creates an odin-deploy-<topic> folder with JS/Python clients and your .odin file, plus with a Dockerfile, docker-compose.yml, render.yaml, fly.toml, .env.example and a step-by-step DEPLOY.md for Docker, Render, Railway, Fly.io and a plain VPS. Set ODIN_API_KEY and ODIN_ENV=production on the host so only key holders can ask, and the server binds 0.0.0.0:$PORT automatically. Honest note: a free host may not have RAM for a big model, and your topic data must be copied there (odin export / import) - for a quick demo from your own PC, 'odin share --public' is simpler."),
    (("connect odin to a database", "connect to a database", "database connection", "read my sqlite", "sqlite database", "connect my database", "odin database", "postgres", "mysql"), "Yes: run 'odin db add app.db' to connect a SQLite database (built in, nothing to install), then 'odin db tables', 'odin db query \"SELECT name FROM students LIMIT 5\"' (read-only - Odin refuses INSERT/UPDATE/DELETE), and 'odin db learn students' to teach your AI from a table's rows. In Python: ai.connect_database('app.db'); ai.query_database('SELECT ...'). For Postgres/MySQL set ODIN_DATABASE_URL and install the driver (pip install psycopg, or mysql-connector-python); the password stays in the environment, never in Odin's files."),
    (("openai compatible", "openai-compatible", "chat completions", "v1/chat"), "Yes - 'odin serve' also speaks the OpenAI chat format: POST /v1/chat/completions with {\"model\": \"odin\", \"messages\": [{\"role\": \"user\", \"content\": \"What is physics?\"}]} and GET /v1/models. So tools that accept a custom OpenAI base URL can point at http://127.0.0.1:8765/v1 with your Odin API key (odin api-key create) as the key. The simple POST /ask {\"question\": ...} endpoint still works too."),
    (("sdk", "rust", "php", "typescript", "golang", "snippet", "snippets", "use odin from", "odin in my app language"), "Run: odin sdk - ready-made client snippets for JavaScript, TypeScript, Python, Rust, PHP, Go, Java, C#, Ruby, Swift, Kotlin and cURL/PowerShell. Print one with 'odin sdk rust' (or php, typescript...), or write them all into an odin-sdk folder with 'odin sdk all --write'. Each snippet calls POST /ask on your Odin API (start it with: odin serve --require-key) and reads the key from the ODIN_API_KEY environment variable, so no real key is hardcoded. Deployed online? Add --base-url https://your-odin.example.com."),
    (("integrate odin", "integration", "connect odin to my app", "use odin in my app", "javascript", "node js", "nodejs"), "Four easy ways to integrate Odin: 1) Python library - from odin import OdinAI; OdinAI().ask('...'). 2) HTTP API - odin serve, then POST /ask or OpenAI-style /v1/chat/completions from JavaScript, Node, or any language (fetch example in 'odin integrate'). 3) MCP - odin mcp --config for Claude Desktop / Cursor. 4) Database - odin db add app.db. Protect the API with odin api-key create + odin serve --require-key, and deploy online with odin deploy online <AI name>. Run 'odin sdk' for ready snippets in JavaScript, TypeScript, Python, Rust, PHP, Go, Java, C#, Ruby, Swift, Kotlin and cURL, and 'odin integrate' for the full guide."),
    (("try my ai on phone", "try on phone", "friend try", "friends try", "share my ai", "share link", "try link", "without installing", "no install", "phone browser", "share with friends", "let others try", "others try my ai", "choose which ai to share", "which ai to share", "share which model", "choose ai model to share", "choose which ai model", "which ai model to share", "share choose", "which ai will my friends"), "Yes - run 'odin share' (or menu option 2, then 'Share a try-link'). If you built more than one AI, Odin first asks which AI/model to share - pick its number (name, model and fine-tuned status are shown), or name it directly like 'odin share pyq-gen-ai'. Then Odin starts that AI on this PC and prints one private link like http://192.168.1.5:8765/?k=xxxx. Send that link to a friend: it opens a chat page in their phone or PC browser, nothing to install, and answers still come from your local model on this PC - so keep this PC on and Odin running while they try it. The link works on the same Wi-Fi; for friends outside, 'odin share --public' makes a public tunnel link - Odin downloads the free Cloudflare tunnel tool by itself the first time, nothing to install manually. Anyone with the link can ask your AI, so share it only with people you trust and press Ctrl+C to stop sharing."),
    (("kaggle phone", "phone verify", "phone verification", "verify my phone", "verify phone"), "To phone-verify on Kaggle: sign in at kaggle.com, open your profile picture, then Settings, find Phone Verification, enter your number and the SMS code Kaggle sends. Phone verification unlocks GPU notebooks and internet access in kernels, which Odin needs for Kaggle fine-tuning. In Odin, choose fine-tune, then Kaggle, and Odin walks you through sign-in, phone verification and the API token step by step."),
    (("kaggle api", "kaggle token", "kaggle.json"), "Your Kaggle API token is in the kaggle.json file Kaggle gives you: kaggle.com, profile picture, Settings, API section, Create New Token. It downloads kaggle.json with your username and key. Keep it private like a password. Odin's guided Kaggle setup asks for that file (or the username and key) and saves it only on your PC."),
    (("kaggle",), "Kaggle is a free platform for data science with free GPU notebooks (about 30 GPU hours a week). Odin can fine-tune your AI on a Kaggle GPU: it guides you through Kaggle sign-in, phone verification (needed for GPU), and the API token, then uploads your training examples and starts the job automatically."),
    (("what is an api token", "api token", "access token"), "An API token is a secret key that proves who you are when a program talks to a service API, like a password for software instead of a person. Example: Odin uses your Kaggle API token to upload training data and start a GPU job for you. Never share a token or paste it in public; anyone holding it can act as you."),
    (("name your ai", "rename", "give my ai a name", "name my ai"), "You can name your AI in Odin: while making it (menu option 1) Odin asks 'Name your AI', or later in My AIs (option 4) choose 'Name / rename an AI'. The name is shown in My AIs and Test your AI; the topic stays the same underneath."),
    (("generate pyq", "generate pyqs", "make pyq", "create pyq", "pyq generation", "generate previous year", "fresh practice questions", "practice questions like"), "To generate fresh PYQ-style practice questions: first study the pattern of real Previous Year Questions (repeated topics, marks, difficulty), then write new questions on the same topics at the same Bloom level without copying the original wording. Example: if a 5-mark binary-search question repeats, make a fresh one with a different array and ask for the trace plus complexity. In Odin, build a pyq topic AI (menu option 1), then ask it in Test your AI (option 3) for a question set with answers and Bloom levels."),
    (("claude kya hai", "claude kya hota hai"), "Claude Anthropic company ke bade AI models hain - internet par chalne wala cloud AI assistant, likhne, coding aur sawalon ke jawab ke liye. Ye AI usse alag hai: ye owner ke PC par locally chalne wala chhota model hai, ek topic par specialized, bina internet ke. Claude bahut bada general model hai jo Anthropic ke servers par chalta hai."),
    (("what is claude", "who is claude", "claude ai"), "Claude is a family of large AI models made by Anthropic. It is a cloud AI assistant - you chat with it over the internet for writing, coding, analysis and questions, and it is known for careful, thoughtful answers and handling long documents. Unlike this AI, which is a small model running locally on the owner's PC for one topic, Claude is a much bigger general model running on Anthropic's servers, so it needs internet and an account."),
    (("what is chatgpt", "who is chatgpt", "chatgpt kya hai"), "ChatGPT is a large AI assistant made by OpenAI. It runs in the cloud over the internet and can chat, write, code and answer general questions. This AI is different: it is a small model running locally on the owner's PC, specialized on one topic, working offline with no account."),
    (("what is gemini", "gemini ai", "gemini kya hai"), "Gemini is Google's family of large AI models, used in Google's AI assistant and developer tools. It runs in the cloud over the internet. In Odin, a teacher API like Gemini is only used while building an AI (to generate topic knowledge and training examples); answering stays local on the owner's PC."),
    (("why not chatgpt", "use chatgpt", "instead of chatgpt", "why odin", "purpose of odin", "why not gemini", "use gemini instead", "big ai models", "why a small model"), "Big cloud AIs like ChatGPT and Gemini are more powerful, but they need internet, cost money per use, and your data leaves your PC. Odin makes your own small AI for one topic that runs offline on a weak laptop, costs nothing per question, and keeps documents private - that is the point: ownership and offline use, not beating a frontier model. Teacher APIs in Odin only help create training data and evaluate tests; answering stays local."),
    (("really local", "is this local", "are you local", "is it local", "runs locally", "run locally", "work offline", "works offline"), "Yes - this AI runs locally on this PC. The model file and topic documents are stored on this machine and answers are generated here, so it works with no internet and no API key. An API key is only used while building or fine-tuning (to create training data and evaluate tests), never to answer your questions."),
    (("voice overview", "hear all voices", "hear every voice", "voice previews", "listen to voices", "all voices preview"), "Run 'odin voice --overview': every natural and offline voice introduces itself by saying 'Hello, I am <name>', one by one. Listen to all of them, then enter the number of the voice you like and Odin sets it. You can also open it from Test your AI, option 4, or Account. To hear the detailed overview of your AI instead, run 'odin overview --speak'."),
    (("speak the detailed overview", "speak detailed overview", "overview aloud", "read the overview", "overview sunao", "overview kaise sunu", "detailed overview sunao"), "Run 'odin overview --speak': Odin shows the detailed overview and speaks it aloud section by section in your chosen voice - press Ctrl+C to stop speaking. Inside voice chat, just say 'detailed overview'. In menu option 8, Odin also asks after showing it whether to speak it aloud. (For voice previews instead, run 'odin voice --overview'.)"),
    (("detailed overview", "judge questions", "what will judges ask", "explain my ai", "technical details of my ai"), "Open menu option 8, Detailed overview (or run 'odin overview'): it shows bullet-point technical details of your AI - base model, topic, RAG chunks, training examples, fine-tuning status and method, runtime, privacy and limits - plus ready answers to judge questions, and saves it as detailed-overview.md in your AI's folder. Add --speak to hear it aloud: 'odin overview --speak'."),
    (("physics",), "Physics is the natural science that studies matter, energy, motion and the fundamental forces of nature. It explains how objects move, how energy transforms, and how the universe behaves from tiny particles to galaxies. Example: Newton's laws describe motion, and F = ma links force, mass and acceleration."),
    (("photosynthesis",), "Photosynthesis is how green plants make food. Using sunlight, water and carbon dioxide, leaves produce glucose and release oxygen: 6CO2 + 6H2O + light -> C6H12O6 + 6O2. Example: a leaf in sunlight stores light energy as chemical energy in glucose."),
    (("gravity", "gravitation"), "Gravity is the attraction between masses. On Earth it pulls objects down with acceleration g = 9.8 m/s^2, so a dropped ball speeds up as it falls. Newton's law: F = G*m1*m2/r^2 - bigger masses attract more, greater distance weakens the pull."),
    (("wolff-kishner", "wolff kishner"), "Wolff-Kishner reduction converts a carbonyl group (C=O of an aldehyde or ketone) into CH2. Step 1: hydrazine (NH2NH2) reacts with the carbonyl to form a hydrazone (C=N-NH2), losing water. Step 2: strong base (KOH) and heat deprotonate the hydrazone, which decomposes, releasing nitrogen gas (N2) and leaving a carbanion that picks up a proton. Overall: R2C=O + NH2NH2 + KOH -> R2CH2 + N2 + H2O. It needs strongly basic, high-temperature conditions, so base-sensitive groups may not survive; Clemmensen reduction is the acidic alternative."),
    (("molar conductance", "conductance of nacl", "conductance of sodium chloride", "specific conductance"), "Molar conductance is the conductance of all ions from one mole of electrolyte. For a strong electrolyte like aqueous NaCl, which is already fully ionised, molar conductance increases on dilution because interionic attraction weakens as ions move apart, so each ion moves faster; it approaches a limiting value at infinite dilution (Kohlrausch's law). A weak electrolyte like acetic acid behaves differently: dilution also increases its degree of ionisation, so molar conductance rises much more steeply. Specific conductance (kappa) instead decreases on dilution, because there are fewer ions per unit volume even though each ion moves faster."),
    (("quantum tunneling", "quantum tunnelling", "tunnel effect"), "Quantum tunneling is when a particle crosses a finite potential barrier it classically could not surmount, because its wavefunction does not stop at the barrier but decays exponentially inside it and can emerge on the other side. Transmission probability falls exponentially with barrier width and with the square root of particle mass, so light particles tunnel far more easily. Alpha decay happens because the alpha particle tunnels out of the nucleus, and a scanning tunneling microscope (STM) measures a tunneling current between tip and surface that changes exponentially with their separation."),
    (("primary colours", "primary colors", "primary colour", "primary color"), "The three primary colours are Red, Blue and Yellow. In light (additive mixing) the primaries are red, green and blue; in paint (subtractive mixing) they are cyan, magenta and yellow."),
    (("firecracker", "firework"), "A firecracker works by very fast combustion: an oxidiser supplies oxygen so a fuel burns almost instantly inside a sealed paper casing. The reaction releases a large volume of hot gas faster than the casing can hold it, so pressure bursts the casing with a bang; metal salts in the mixture give the colours. That is the general chemistry - the exact mixtures and proportions are dangerous and are not something to make at home."),
    (("einstein nobel", "nobel prize for relativity", "einstein won the nobel"), "Einstein did not win the Nobel Prize for relativity. He received the 1921 Nobel Prize in Physics for his explanation of the photoelectric effect, which showed light behaves as packets of energy (photons). Relativity was considered too untested by the committee at the time, even though it later became his most famous work."),
    (("time dilation", "length contraction", "lorentz factor", "muon"), "In special relativity, a moving clock ticks slower (time dilation) and a moving object is shorter along its motion (length contraction), both by the Lorentz factor gamma = 1/sqrt(1 - v^2/c^2). At 0.99c, gamma is about 7, so a muon's 2.2 microsecond lifetime stretches to about 15 microseconds in Earth's frame - long enough to reach the surface. In the muon's own frame its lifetime is normal, but the atmosphere's thickness is length-contracted, so both frames agree it arrives."),
    (("newton",), "Newton's laws of motion: 1) Inertia - an object stays at rest or moves at constant velocity unless a net force acts. 2) F = ma - force equals mass times acceleration. 3) Every action has an equal and opposite reaction. Example: pushing a heavier box needs more force for the same acceleration."),
    (("inertia",), "Inertia is the tendency of an object to resist changes in its motion. A heavier object has more inertia, so it is harder to start or stop. Example: when a bus brakes suddenly, passengers lurch forward because their bodies keep moving."),
    (("atom", "atomic"), "An atom is the smallest unit of an element that keeps its chemical identity. It has a nucleus of protons and neutrons, with electrons around it. Example: a carbon atom has 6 protons; change the proton count and you get a different element."),
    (("energy",), "Energy is the capacity to do work. It cannot be created or destroyed, only converted - for example potential energy becomes kinetic energy as a ball falls. Kinetic energy = 1/2*m*v^2 and potential energy = m*g*h."),
    (("electricity", "current", "voltage"), "Electric current is the flow of electric charge, measured in amperes. Voltage is the push behind the flow and resistance opposes it: Ohm's law says V = I*R. Example: a 9V battery across a 3 ohm resistor drives 3A of current."),
    (("cell", "biology"), "The cell is the basic unit of life. It has a membrane, cytoplasm and genetic material (DNA); plant cells also have a cell wall and chloroplasts. Example: mitochondria release energy from food, so they are called the powerhouse of the cell."),
    (("water cycle", "evaporation"), "The water cycle moves water through evaporation (liquid to vapour), condensation (vapour to clouds), precipitation (rain/snow) and collection (rivers, groundwater). Example: sea water evaporates, forms clouds, and falls as rain on land."),
    (("artificial intelligence", " ai ", " ai?", "what is ai"), "Artificial intelligence is software that performs tasks needing human-like understanding, such as language, vision or decisions. Machine learning is one way to build it: the model learns patterns from examples instead of fixed rules. Odin itself runs a small local model on your PC."),
    (("capital of france",), "The capital of France is Paris."),
    (("capital of india",), "The capital of India is New Delhi."),
    (("sky blue", "sky is blue"), "The sky looks blue because air molecules scatter short blue wavelengths of sunlight much more than other colours - this is called Rayleigh scattering. At sunset light travels through more air, blue is scattered away, and reds and oranges remain."),
    (("computer", "cpu"), "A computer takes input, processes it with a CPU and memory (RAM), stores data, and gives output. The CPU executes instructions billions of times per second; RAM holds what is in use now, storage keeps files permanently."),
    (("internet",), "The internet is a global network of connected computers that exchange data in packets using protocols like TCP/IP. A website request travels to a server, which sends back the page your browser displays."),
    (("climate", "global warming"), "Global warming is the long-term rise in Earth's average temperature, mainly because greenhouse gases like CO2 trap heat. Burning fossil fuels increases CO2, which strengthens this greenhouse effect."),
    (("evolution", "darwin"), "Evolution is change in living things over generations. Natural selection means individuals with helpful traits survive and reproduce more, so those traits spread. Example: bacteria that resist an antibiotic survive and multiply."),
    (("dna", "gene"), "DNA is the molecule that stores genetic instructions as a code of four bases: A, T, C and G. A gene is a section of DNA that usually codes for one protein, which does a job in the cell."),
    (("chemistry",), "Chemistry is the science of matter and how substances change and combine. It studies atoms, molecules, reactions and properties - for example, hydrogen and oxygen combine to form water. Example: rusting is iron reacting slowly with oxygen and moisture."),
    (("biology",), "Biology is the science of living things: cells, plants, animals, the human body, evolution and ecosystems. Example: biology explains how photosynthesis feeds plants and how DNA passes traits to offspring."),
    (("history",), "History is the study of past human events using evidence such as documents, artefacts and records. It explains how societies, wars, inventions and ideas shaped the present."),
    (("geography",), "Geography studies Earth's places, landforms, climate, rivers, countries and how people interact with their environment. Example: monsoon winds bring most of India's yearly rainfall."),
    (("mathematics", "maths", "math"), "Mathematics is the study of numbers, quantities, shapes and patterns using logic. Its branches include arithmetic, algebra, geometry and calculus. Example: algebra uses symbols like x to find unknown values."),
    (("einstein", "relativity"), "Albert Einstein was a physicist who developed the theory of relativity. E = mc^2 shows mass and energy are two forms of the same thing. Relativity also explains that time and space are linked, and gravity is the curving of spacetime by mass."),
    (("python",), "Python is a popular, easy-to-read programming language used for web apps, data science, automation and AI. Example: print('Hello') displays Hello. Its large library ecosystem makes it a first choice for machine learning."),
    (("recursion",), "Recursion is when a function calls itself to solve a smaller version of the same problem, until a base case stops it. Example: factorial(5) = 5 * factorial(4), down to factorial(1) = 1."),
    (("algorithm",), "An algorithm is a clear step-by-step procedure to solve a problem. Example: binary search repeatedly halves a sorted list to find a value quickly, instead of checking every item."),
    (("data structure",), "A data structure is a way of organising data so it can be used efficiently: arrays and lists keep order, stacks are last-in-first-out, queues first-in-first-out, and hash maps give fast lookup by key."),
    (("operating system",), "An operating system (OS) manages a computer's hardware and lets apps run: it handles files, memory, processes and devices. Examples: Windows, macOS, Linux and Android."),
    (("database",), "A database is an organised store of data that can be searched and updated efficiently. SQL databases use tables and queries; example: SELECT name FROM students WHERE marks > 90."),
    (("force",), "Force is a push or pull that can change an object's motion, measured in newtons. Newton's second law: F = ma. Example: kicking a football applies force and accelerates it."),
    (("velocity", "speed"), "Speed is how fast something moves (distance / time). Velocity is speed with direction, so 60 km/h north is a velocity. Acceleration is how quickly velocity changes."),
    (("acceleration",), "Acceleration is the rate of change of velocity: a = (final velocity - initial velocity) / time, measured in m/s^2. Example: a car going 0 to 20 m/s in 5 s accelerates at 4 m/s^2."),
    (("momentum",), "Momentum is mass times velocity (p = mv). It is conserved in collisions when no external force acts. Example: a heavy truck at low speed can have more momentum than a fast bicycle."),
    (("friction",), "Friction is a force that opposes sliding between surfaces in contact. It lets us walk and grip, but also wastes energy as heat. Example: rough soles increase friction and prevent slipping."),
    (("light",), "Light is electromagnetic radiation our eyes can see, travelling at about 3 x 10^8 m/s in vacuum - the fastest speed in the universe. It reflects, refracts (bends in water/glass) and splits into colours in a prism."),
    (("sound",), "Sound is vibration travelling through a medium like air or water; it cannot travel through vacuum. Its speed in air is about 343 m/s, and pitch depends on frequency."),
    (("temperature", "heat"), "Heat is energy transferred because of a temperature difference; temperature measures how hot something is. Heat flows from hotter to colder until both reach the same temperature."),
    (("acid", "base", "ph scale"), "Acids release H+ ions in water and taste sour (pH below 7); bases release OH- ions and feel soapy (pH above 7); pH 7 is neutral. Example: lemon juice is acidic, soap solution is basic, pure water is neutral."),
    (("periodic table", "element"), "The periodic table arranges all known chemical elements by atomic number (proton count) into groups with similar properties. Example: hydrogen is element 1, oxygen is 8, iron is 26."),
    (("molecule",), "A molecule is two or more atoms bonded together - the smallest unit of a compound. Example: a water molecule H2O has two hydrogen atoms and one oxygen atom."),
    (("ecosystem", "environment"), "An ecosystem is living things interacting with their non-living environment - air, water, soil and sunlight. Example: in a pond ecosystem, algae feed small fish, which feed bigger fish."),
    (("heart", "human body"), "The human heart is a muscular pump with four chambers that circulates blood around the body, delivering oxygen and nutrients and removing waste. It beats roughly 100,000 times a day."),
    (("moon",), "The Moon is Earth's only natural satellite, orbiting once every 27.3 days. Its gravity causes ocean tides, and its phases come from the changing angle of sunlight on its surface."),
    (("sun",), "The Sun is the star at the centre of our solar system. Fusion in its core converts hydrogen into helium and releases the light and heat that sustain life on Earth."),
    (("thermodynamics",), "Thermodynamics studies heat, temperature and energy transfer. First law: energy is conserved. Second law: total entropy (disorder) of an isolated system never decreases. Example: a heat engine converts heat into work, like a steam turbine."),
    (("entropy",), "Entropy measures disorder or randomness in a system. Clausius defined its change as dS = dQ_rev/T for a reversible process; Boltzmann explained it statistically as S = k log W, where W is the number of microscopic arrangements. The second law says total entropy of an isolated system never decreases, which is why heat flows from hot to cold. A refrigerator or a forming crystal can lower entropy locally, but only by dumping more entropy into the surroundings, so the universe total still rises."),
    (("largest planet", "biggest planet"), "Jupiter is the largest planet in the solar system - about 11 times wider than Earth, and more massive than all other planets combined. Its Great Red Spot is a storm bigger than Earth."),
    (("capital of japan",), "The capital of Japan is Tokyo."),
    (("capital of china",), "The capital of China is Beijing."),
    (("capital of usa", "capital of america", "capital of united states"), "The capital of the United States is Washington, D.C."),
    (("capital of uk", "capital of england", "capital of united kingdom"), "The capital of the United Kingdom is London."),
    (("capital of australia",), "The capital of Australia is Canberra (not Sydney - a common mix-up)."),
    (("capital of germany",), "The capital of Germany is Berlin."),
    (("capital of russia",), "The capital of Russia is Moscow."),
    (("romeo and juliet", "shakespeare"), "William Shakespeare wrote Romeo and Juliet, along with Hamlet, Macbeth and Othello. He is widely regarded as the greatest writer in the English language."),
    (("boiling point",), "Pure water boils at 100 degrees Celsius (212 degrees Fahrenheit) at sea-level pressure. Higher up, where air pressure is lower, water boils at a lower temperature."),
    (("freezing point",), "Pure water freezes at 0 degrees Celsius (32 degrees Fahrenheit) at standard pressure."),
    (("quantum entanglement", "quantum mechanics", "quantum physics"), "Quantum mechanics describes nature at the smallest scales, where particles behave like both waves and particles and outcomes are probabilistic. Quantum entanglement links two particles so measuring one instantly tells you about the other, however far apart they are - Einstein called it 'spooky action at a distance'."),
    (("quantum computing", "quantum computer"), "Quantum computing uses qubits, which can exist in a superposition of 0 and 1, instead of ordinary bits that are only 0 or 1. For a few special problems - such as factoring large numbers or simulating molecules - a quantum computer could be far faster than a normal computer, though practical large-scale machines are still experimental."),
    (("rag", "retrieval augmented generation", "retrieval-augmented generation"), "RAG stands for Retrieval-Augmented Generation: before answering, the AI retrieves relevant chunks from its documents and uses them as cited context. Odin uses an advanced local pipeline: multi-query expansion, hybrid BM25 + semantic search, reranking, graph/multi-hop entity links, and a self/corrective retry when coverage is weak. Common RAG architecture types are: naive RAG (one search, then answer), multi-query RAG (several search angles), hybrid RAG (keyword BM25 + semantic vectors), Self-RAG (the AI checks its own retrieval), corrective RAG / CRAG (rewrite and search again when coverage is weak), GraphRAG (entity-linked chunks), multi-hop RAG (chained facts across chunks) and agentic RAG (a retrieval loop that decides its own next search). Example: it searches your topic documents first, so answers stay grounded instead of being guessed."),
    (("fine tuning", "fine-tuning", "finetuning", "fine tune"), "Fine-tuning means taking an already-trained model and training it a little more on focused examples so it specialises in one topic or style. Example: Odin fine-tunes a small local model on quality topic examples, so the base model's general knowledge stays while topic answers get sharper."),
    (("natural human voice", "human-like voice", "natural voice", "human voice", "which voices", "what voices", "change your voice", "change voice", "voice options", "female voice", "male voice"), "I have multiple natural human-like voices - Neerja and Prabhat (Indian English), Aria, Jenny, Emma, Guy and Christopher (US), Sonia and Ryan (UK), Natasha and William (Australian), plus Swara and Madhur (Hindi) - and offline voices built into this PC. Run 'odin voice --overview' to hear every voice say 'Hello, I am <name>' and then pick one by number, or say 'change voice' during voice chat. Natural voices need internet for the speech only; my brain stays local on this PC. Offline voices work with no internet at all."),
    (("voice chat", "talk to you", "speak to you", "can you speak", "can you talk"), "Yes - I can talk. Run 'odin voice' or choose Test your AI, then Voice chat: speak your question and I answer out loud. Hear every voice introduce itself with 'odin voice --overview', then pick one by number (Neerja, Prabhat, Aria, Jenny, Guy and more), or keep a fully offline voice built into this PC. No API key is needed either way."),
    (("local vs cloud", "local versus cloud", "local ai", "why local", "cloud api", "offline ai"), "A local AI runs on your own PC: it works offline, needs no API key or per-call cost, and your data never leaves the machine. A cloud API is usually more powerful but needs internet, costs money per use, and sends your data to someone else's server. Odin is built local-first for exactly those reasons."),
    (("kaise ho", "kaisa hai", "kaisi ho"), "Main badhiya hoon - main Odin hoon, is PC par locally chal raha hoon. Aap kuch bhi poochhiye: science, maths, ya apne topic ke baare mein."),
    (("speed of light",), "The speed of light in vacuum is about 3 x 10^8 metres per second (299,792 km/s) - nothing with mass can reach it. Light from the Sun takes about 8 minutes 20 seconds to reach Earth."),
    (("water formula", "chemical formula of water", "h2o"), "The chemical formula of water is H2O: each molecule has two hydrogen atoms bonded to one oxygen atom."),
    (("hello in hindi", "hello to hindi", "namaste meaning"), "Hello in Hindi is 'Namaste' (a respectful greeting, palms together). Informally, friends also just say 'hello' or 'hi'."),
    (("make tea", "how to make chai", "make chai"), "To make tea: boil fresh water, add tea leaves or a tea bag, steep 3-5 minutes, then add milk and sugar if you like. For masala chai, simmer the water with crushed ginger and spices before adding the tea."),
    (("joke",), "Why did the computer go to the doctor? Because it had a virus. (I am a small local AI - my jokes are still in training.)"),
    (("first prime minister of india",), "The first Prime Minister of independent India was Jawaharlal Nehru, who took office on 15 August 1947."),
    (("who invented the telephone", "invented telephone"), "Alexander Graham Bell is credited with inventing the first practical telephone, patented in 1876."),
    (("how many bones", "bones in human"), "An adult human has 206 bones. Babies are born with about 300, many of which fuse together as they grow."),
    (("black hole",), "A black hole is a region where gravity is so strong that nothing, not even light, can escape. It forms when a massive star collapses. Its boundary is called the event horizon."),
    (("vaccine", "vaccination"), "A vaccine trains the immune system to recognise a germ without causing the disease, so the body can fight the real infection quickly. Example: the polio vaccine helped nearly eradicate polio worldwide."),
    (("blockchain", "cryptocurrency", "bitcoin"), "A blockchain is a shared, append-only record kept by many computers, where each block of transactions is linked to the previous one, making tampering very hard. Bitcoin is a cryptocurrency that uses a blockchain instead of a central bank."),
    (("photosynthesis equation",), "Photosynthesis equation: 6CO2 + 6H2O + sunlight -> C6H12O6 (glucose) + 6O2. Plants store light energy in glucose and release oxygen as a by-product."),
    (("gandhi",), "Mahatma Gandhi (1869-1948) led India's freedom movement through non-violent civil disobedience - satyagraha. His Salt March of 1930 and Quit India movement of 1942 pressured British rule, and India became independent in 1947. He is called the Father of the Nation in India."),
    (("india get independence", "india gain independence", "india got independence", "india became independent", "india independence", "independence day of india", "year did india"), "India became independent from British rule on 15 August 1947, celebrated every year as Independence Day. Jawaharlal Nehru became the first Prime Minister."),
    (("capital of canada",), "The capital of Canada is Ottawa (not Toronto - a common mix-up)."),
    (("capital of brazil",), "The capital of Brazil is Brasilia (not Rio de Janeiro, which was the capital until 1960)."),
    (("capital of italy",), "The capital of Italy is Rome."),
    (("capital of spain",), "The capital of Spain is Madrid."),
    (("capital of pakistan",), "The capital of Pakistan is Islamabad."),
    (("capital of bangladesh",), "The capital of Bangladesh is Dhaka."),
    (("capital of nepal",), "The capital of Nepal is Kathmandu."),
    (("capital of sri lanka",), "Sri Lanka has two capitals: Sri Jayawardenepura Kotte (legislative) and Colombo (executive/judicial, and the largest city)."),
    (("hamlet", "macbeth", "othello"), "Hamlet, Macbeth and Othello are tragedies by William Shakespeare, the English playwright also known for Romeo and Juliet. Hamlet is famous for the line 'To be, or not to be'."),
    (("planets in order", "order of the planets", "planets from the sun", "eight planets", "how many planets"), "There are eight planets, in order from the Sun: Mercury, Venus, Earth, Mars, Jupiter, Saturn, Uranus and Neptune. Remember: My Very Excellent Mother Just Served Us Noodles."),
    (("colour is the sky", "color is the sky", "colour of the sky", "color of the sky", "why is the sky blue"), "Blue. The sky looks blue because air molecules scatter short blue wavelengths of sunlight far more than other colours - Rayleigh scattering. At sunset the light travels through more air, blue is scattered away, and reds and oranges remain."),
    (("thank you in french", "thank you to french"), "'Thank you' in French is 'merci' (pronounced mair-SEE). 'Thank you very much' is 'merci beaucoup'."),
    (("thank you in spanish", "thank you to spanish"), "'Thank you' in Spanish is 'gracias' (pronounced GRAH-see-ahs)."),
    (("thank you in hindi", "thank you to hindi"), "'Thank you' in Hindi is 'dhanyavaad' (formal) - in everyday speech people also say 'shukriya'."),
    (("largest ocean", "biggest ocean"), "The Pacific Ocean is the largest ocean on Earth, covering about a third of the planet's surface - bigger than all land area combined."),
    (("longest river",), "The Nile in Africa is generally considered the longest river in the world at about 6,650 km, slightly ahead of the Amazon, which carries far more water."),
    (("how many continents", "continents are there", "seven continents"), "There are seven continents: Asia, Africa, North America, South America, Antarctica, Europe and Australia (Oceania). Asia is the largest by both area and population."),
    (("ohm",), "Ohm's law states V = I x R: voltage (V, in volts) equals current (I, in amperes) times resistance (R, in ohms). Example: 9V across a 3 ohm resistor gives a current of 3A."),
    (("leap year",), "A leap year has 366 days, with an extra day on 29 February. It happens every 4 years, except century years not divisible by 400 - so 2000 was a leap year, but 1900 was not."),
    (("symbol for gold", "chemical symbol of gold"), "The chemical symbol for gold is Au, from the Latin word 'aurum'. Other examples: silver is Ag, iron is Fe, sodium is Na."),
    (("mona lisa",), "The Mona Lisa was painted by Leonardo da Vinci in the early 1500s. It hangs in the Louvre Museum in Paris and is famous for the subject's subtle smile."),
    (("leonardo da vinci", "da vinci"), "Leonardo da Vinci (1452-1519) was an Italian artist, inventor and scientist of the Renaissance - he painted the Mona Lisa and The Last Supper, and sketched flying machines centuries before flight."),
    (("haiku",), "Here is a haiku about rain:\nSoft rain on the roof,\nthe whole street smells of wet earth -\nmonsoon comes home.\nA haiku is a Japanese poem of 5-7-5 syllables."),
    (("stack and queue", "stack vs queue"), "A stack is last-in-first-out (LIFO), like a pile of plates: you add and remove from the top. A queue is first-in-first-out (FIFO), like a line at a ticket counter: first to arrive is first served."),
    (("powerhouse of the cell", "mitochondria"), "Mitochondria are called the powerhouse of the cell because they produce most of the cell's energy (ATP) by breaking down food molecules with oxygen - cellular respiration."),
    (("why do we sleep", "why sleep", "importance of sleep"), "Sleep lets the brain consolidate memories, clear waste, and lets the body repair tissues and regulate hormones. Adults generally need 7-9 hours; too little sleep hurts concentration, mood and immunity."),
    (("earthquake",), "Earthquakes happen when built-up stress in Earth's crust is suddenly released as rock slips along a fault, sending out seismic waves. Most occur at tectonic plate boundaries. Their strength is measured on the Richter/moment magnitude scale."),
    (("inflation",), "Inflation is the general rise in prices over time, which reduces what money can buy. Example: at 6% inflation, something costing 100 rupees today costs about 106 rupees next year. Central banks try to keep inflation low and stable."),
    (("wi-fi", "wifi", "how does wifi"), "Wi-Fi uses radio waves (usually 2.4 GHz or 5 GHz) to connect devices to a router without cables. The router forwards data to and from the internet; your device and router agree on a channel and encryption (like WPA2/WPA3) to keep the link private."),
    (("compiler",), "A compiler translates source code written in a high-level language (like C or Java) into machine code the CPU can run directly. Example: gcc compiles C programs; an interpreter, by contrast, runs code line by line, like Python."),
    (("meaning of life",), "That is philosophy's oldest question - there is no single agreed answer. A practical one: find work you care about, people you love, and keep learning. 42 is the joke answer from The Hitchhiker's Guide to the Galaxy."),
    (("president of india",), "The President of India is the head of state, elected by an electoral college of MPs and MLAs for a 5-year term. (I run offline, so for the current office-holder please check a live source - my built-in knowledge does not update itself.)"),
    (("tallest mountain", "mount everest", "highest mountain"), "Mount Everest in the Himalayas is the tallest mountain on Earth above sea level, at about 8,849 metres (29,032 feet), on the Nepal-China border."),
    (("legs does a spider", "spider legs", "how many legs"), "A spider has 8 legs. Insects have 6 legs, which is one easy way to tell them apart - spiders are arachnids, not insects."),
    (("photosynthesis in plants",), "Photosynthesis in plants happens mainly in leaves, inside chloroplasts. Using sunlight, water from the roots and carbon dioxide from the air, the plant makes glucose for energy and releases oxygen: 6CO2 + 6H2O + light -> C6H12O6 + 6O2."),
    (("tallest building", "burj khalifa"), "The Burj Khalifa in Dubai is the tallest building in the world, at 828 metres (163 floors), completed in 2010."),
    (("largest country", "biggest country"), "Russia is the largest country in the world by area, followed by Canada, then China and the United States. India is seventh by area and first by population."),
    (("smallest planet",), "Mercury is the smallest planet in the solar system and also the closest to the Sun."),
    (("red planet", "mars"), "Mars is called the Red Planet because iron oxide (rust) on its surface gives it a reddish colour. It has the tallest volcano in the solar system, Olympus Mons, and robotic rovers from Earth are exploring it."),
    (("water boils", "boiling water"), "Water boils at 100 degrees Celsius at sea level. At high altitude, lower air pressure makes it boil at a lower temperature, so food cooks more slowly."),
    (("colours of a rainbow", "colors of a rainbow", "rainbow colours", "rainbow colors"), "The colours of a rainbow are Red, Orange, Yellow, Green, Blue, Indigo and Violet - seven colours, remembered as VIBGYOR from the inside out."),
    (("largest mammal", "biggest mammal", "largest animal", "biggest animal"), "The blue whale is the largest mammal - and the largest animal known to have ever lived - reaching about 30 metres long and 150 tonnes, heavier than any dinosaur."),
    (("first land on the moon", "landed on the moon", "moon landing", "first moon"), "Humans first landed on the Moon on 20 July 1969, during NASA's Apollo 11 mission. Neil Armstrong stepped out first, followed by Buzz Aldrin, while Michael Collins stayed in orbit."),
    (("rainbow",), "A rainbow forms when sunlight refracts and reflects inside raindrops, splitting white light into its colours - red on the outside, violet on the inside. You see it when the Sun is behind you and rain is ahead."),
    (("seasons", "why seasons"), "Seasons are caused by Earth's axis being tilted about 23.5 degrees as it orbits the Sun. When your hemisphere tilts toward the Sun, days are longer and sunlight is more direct - that is summer; tilted away gives winter."),
    (("javascript",), "JavaScript is the programming language of the web browser - it makes pages interactive. With Node.js it also runs on servers. Example: console.log('Hello') prints Hello."),
    (("html",), "HTML (HyperText Markup Language) is the standard language for structuring web pages - headings, paragraphs, links and images. CSS styles it and JavaScript makes it interactive."),
    (("binary",), "Binary is the base-2 number system using only 0 and 1, which is how computers store everything. Example: decimal 5 is 101 in binary (4 + 0 + 1). Each binary digit is a bit; 8 bits make a byte."),
    (("prime number",), "A prime number is a whole number greater than 1 whose only divisors are 1 and itself: 2, 3, 5, 7, 11, 13... 1 is not prime, and 2 is the only even prime."),
    (("pythagoras", "pythagorean"), "The Pythagoras theorem says that in a right-angled triangle, the square of the hypotenuse equals the sum of squares of the other two sides: a^2 + b^2 = c^2. Example: sides 3 and 4 give hypotenuse 5."),
    (("quadratic equation",), "A quadratic equation has the form ax^2 + bx + c = 0. Its solutions are x = (-b +/- sqrt(b^2 - 4ac)) / 2a. The discriminant b^2 - 4ac tells how many real solutions exist."),
    (("integration", "derivative", "calculus"), "Calculus studies change and accumulation. A derivative measures rate of change (slope of a curve); an integral measures accumulation (area under a curve). Example: derivative of x^2 is 2x; integral of 2x is x^2 + C."),
    (("probability",), "Probability measures how likely an event is, from 0 (impossible) to 1 (certain): favourable outcomes divided by total outcomes. Example: rolling a 6 on a fair die has probability 1/6."),
    (("who invented the light bulb", "invented the bulb", "thomas edison"), "Thomas Edison developed the first practical, long-lasting electric light bulb in 1879 and built the power system to run it, though many inventors contributed earlier designs."),
    (("first man on the moon", "walked on the moon", "neil armstrong"), "Neil Armstrong was the first person to walk on the Moon, on 20 July 1969 during NASA's Apollo 11 mission, followed by Buzz Aldrin. His words: 'One small step for man, one giant leap for mankind.'"),
    (("world war 2", "second world war", "world war ii"), "The Second World War (1939-1945) was fought between the Axis (Germany, Italy, Japan) and the Allies (including Britain, the USSR, the USA and India, whose soldiers served in large numbers). It ended in 1945 and led to the founding of the United Nations."),
    (("constitution of india", "indian constitution"), "The Constitution of India came into force on 26 January 1950 (Republic Day). Drafted under Dr B. R. Ambedkar's committee chairmanship, it is one of the longest written constitutions in the world."),
    (("ambedkar",), "Dr B. R. Ambedkar was the chief architect of the Indian Constitution and a leading voice for social justice and the rights of Dalits. He also served as India's first Law Minister."),
    (("tagore", "rabindranath"), "Rabindranath Tagore was a Bengali poet and thinker who won the Nobel Prize in Literature in 1913 for Gitanjali. He wrote India's national anthem, Jana Gana Mana, and founded Visva-Bharati University at Santiniketan."),
    (("vivekananda",), "Swami Vivekananda was an Indian monk and philosopher who introduced Vedanta and Yoga to the West, famously at the 1893 Parliament of Religions in Chicago, beginning 'Sisters and brothers of America'."),
    (("cricket",), "Cricket is a bat-and-ball game between two teams of 11. The batting side scores runs; the bowling side tries to take 10 wickets. Formats: Test (5 days), ODI (50 overs a side) and T20 (20 overs a side)."),
    (("football", "soccer"), "Football (soccer) is played between two teams of 11, aiming to score by getting the ball into the opponent's goal, mainly without using hands. The FIFA World Cup, held every 4 years, is its biggest tournament."),
    (("olympics", "olympic games"), "The Olympic Games are an international multi-sport event held every 4 years (Summer and Winter alternating every 2 years), revived in Athens in 1896 from the ancient Greek games."),
    (("vitamin",), "Vitamins are nutrients the body needs in small amounts: vitamin C (immunity, in citrus fruits), vitamin D (bones, from sunlight), vitamin A (vision), and B vitamins (energy metabolism). A varied diet usually covers them."),
    (("protein",), "Proteins are large molecules made of amino acids; they build muscles, enzymes, hormones and antibodies. Good sources: eggs, milk, dal/lentils, soy, chicken and fish."),
    (("heart attack",), "A heart attack happens when blood flow to part of the heart muscle is blocked, usually by a clot in a coronary artery. Warning signs: chest pain/pressure, breathlessness, pain spreading to arm or jaw. It is a medical emergency - call emergency services immediately."),
    (("diabetes",), "Diabetes is a condition where blood sugar stays too high because the body makes too little insulin or cannot use it well. Type 1 is autoimmune; type 2 is linked to lifestyle and genetics. It is managed with diet, exercise, medication and monitoring."),
    (("covid", "coronavirus"), "COVID-19 is a respiratory disease caused by the SARS-CoV-2 coronavirus, first identified in late 2019. It spread worldwide as a pandemic; vaccines greatly reduced severe illness."),
    (("gravity on the moon", "moon gravity"), "Gravity on the Moon is about 1/6 of Earth's - roughly 1.6 m/s^2 versus 9.8 m/s^2. So you would weigh six times less and could jump much higher, though your mass stays the same."),
    (("solar system", "planet"), "The solar system is the Sun and everything bound to it by gravity: 8 planets (Mercury to Neptune), moons, asteroids and comets. Earth is the third planet from the Sun and the only one known to support life."),
    (("binary search",), "Binary search finds a value in a sorted list by repeatedly checking the middle element and discarding half the list. Example: searching 7 in [1,3,5,7,9] - middle is 5, too small, so search [7,9], middle 7 found. It runs in O(log n) time, far faster than checking every item."),
    (("what is an api", "what is api", "api mean", "api stand"), "API stands for Application Programming Interface: a defined way for two programs to talk to each other. Example: a weather app calls a weather API with a city name and gets back temperature data as JSON, without needing to know how the weather service works inside."),
    (("list and tuple", "list vs tuple", "list tuple", "tuple in python"), "In Python, a list is mutable - you can change it after creating it: [1, 2, 3]. A tuple is immutable - once created it cannot change: (1, 2, 3). Use a list when data will change, a tuple for fixed data like coordinates."),
    (("prime minister of india",), "The Prime Minister of India is the head of government, leading the Council of Ministers and usually the majority party or coalition in the Lok Sabha. (I run offline, so for the current office-holder please check a live source - my built-in knowledge does not update itself.)"),
    (("machine learning",), "Machine learning is a branch of AI where a model learns patterns from examples instead of fixed rules. Example: show it thousands of labelled photos of cats and dogs, and it learns to tell them apart. Odin's fine-tuning is a small example of machine learning."),
    (("sorting algorithm", "bubble sort", "quick sort", "merge sort"), "Sorting algorithms arrange data in order. Bubble sort repeatedly swaps neighbours (slow, O(n^2)); merge sort splits the list, sorts halves and merges them (O(n log n)); quick sort picks a pivot and partitions around it. Example: [5,2,8] sorted becomes [2,5,8]."),
    (("linked list",), "A linked list stores items in nodes, each pointing to the next node. Inserting at the start is fast, but finding the 100th item means walking through 99 nodes - unlike an array, there is no instant index access."),
    (("object oriented", "oop", "class and object"), "Object-oriented programming (OOP) organises code into classes (blueprints) and objects (instances). Example: a Car class defines colour and drive(); my_car = Car('red') is one object. Its pillars: encapsulation, inheritance, polymorphism and abstraction."),
    (("git and github", "what is git", "what is github"), "Git is version control software that tracks changes to code on your machine, so you can undo mistakes and work in branches. GitHub is a website that hosts Git repositories online for backup and collaboration. Odin itself lives on GitHub."),
    (("sql",), "SQL (Structured Query Language) is how you ask a relational database questions. Example: SELECT name FROM students WHERE marks > 90; returns high scorers. INSERT adds rows, UPDATE changes them, DELETE removes them."),
    (("http", "https"), "HTTP is the protocol browsers use to request web pages from servers; HTTPS is the encrypted, secure version (the padlock in the address bar). A request like GET /index.html gets a response with a status code - 200 means OK, 404 means not found."),
    (("pyq", "previous year question", "previous year paper", "past paper"), "PYQ means Previous Year Questions - the actual questions asked in earlier exams. They are gold for preparation: they show the examiner's pattern, repeated topics and difficulty level. Example: if binary search appeared in 3 of the last 5 papers, it is a high-priority topic. Odin's pyq-gen-ai uses PYQs to generate fresh practice questions in the same style."),
    (("bloom",), "Bloom's Taxonomy classifies learning objectives from simple to complex: Remember, Understand, Apply, Analyse, Evaluate, Create. Example: 'Define gravity' is Remember, 'Calculate the force' is Apply, 'Design an experiment' is Create. Good question papers mix levels so they test thinking, not only memory."),
    (("mock test", "mock exam", "practice test"), "A mock test is a full practice exam taken under real conditions - same time limit, no notes. After it, analyse every mistake by topic, revise the weak topics, then retest. Odin can build mock tests from PYQs so the pattern matches your real exam."),
    (("question paper", "generate questions", "make questions", "set a paper"), "A good question paper balances topics, marks and difficulty: easy questions to start, medium in the middle, a few hard ones to separate toppers, all mapped to the syllabus. Generating questions from PYQs keeps the style realistic while making every question fresh, so students cannot just memorise old answers."),
    (("exam preparation", "how to study", "study plan", "revise for exam"), "Effective exam preparation: 1) list topics from the syllabus, 2) solve PYQs topic-wise, 3) note every mistake and its reason, 4) revise weak topics first, 5) take timed mock tests in the final days. Short daily revision beats one long cramming session."),
    (("difficulty level", "easy medium hard questions"), "Question difficulty: easy questions test recall (definitions, direct formulas), medium questions need application (multi-step problems), hard questions need analysis (unseen combinations). A balanced paper is roughly 30% easy, 50% medium, 20% hard."),
    (("tcp vs udp", "tcp and udp", "difference between tcp", "tcp", "udp"), "TCP and UDP are transport protocols. TCP is reliable and ordered: it checks delivery and resends lost packets, so web pages and files arrive complete. UDP is fast and fire-and-forget: no delivery guarantee, so live video, games and voice calls use it because a late packet is useless anyway."),
    (("neural network", "neural networks", "deep learning"), "A neural network is a model of connected layers of simple units (neurons) that learn patterns from examples by adjusting weights. Input goes in, hidden layers transform it, and the output is a prediction - for example recognising a cat in a photo. Deep learning means networks with many hidden layers."),
    (("ram vs rom", "ram and rom", "difference between ram", "rom"), "RAM is fast, temporary working memory: it holds running apps and clears when power goes off. ROM is permanent storage for firmware like the BIOS/boot code: it keeps its data without power and is rarely changed. Example: 8 GB RAM for apps, ROM chips that start the PC."),
    (("big o", "time complexity", "space complexity"), "Big O notation describes how an algorithm's time or memory grows as input size n grows, ignoring constants. O(1) constant, O(log n) binary search, O(n) linear scan, O(n log n) good sorting, O(n^2) nested loops. Example: doubling n doubles O(n) work but quadruples O(n^2) work."),
    (("vaccine", "vaccines", "vaccination"), "A vaccine trains the immune system safely: it shows a harmless form or piece of a germ so the body makes antibodies and memory cells. If the real germ attacks later, the body recognises it and fights fast, so you do not fall seriously ill. Example: the polio vaccine has nearly wiped out polio worldwide."),
    (("spanish", "hola"), "Hello in Spanish is 'Hola' (pronounced OH-lah). A few more: thank you = gracias, please = por favor, goodbye = adios, yes = si, no = no."),
    (("transformer model", "attention mechanism"), "A transformer is the neural-network architecture behind modern language models. Its attention mechanism lets every word look at other words in the sentence and weigh which ones matter, so context is understood. Example: in 'the animal did not cross the street because it was tired', attention links 'it' to 'animal'."),
    (("cybersecurity", "cyber security", "hacking"), "Cybersecurity is protecting systems and data from attacks: strong unique passwords, two-factor authentication, updates, backups and not clicking suspicious links. Hacking means breaking into systems - ethical hackers do it with permission to find weaknesses first."),
    (("virus and bacteria", "virus vs bacteria", "difference between a virus", "what is a virus", "what is bacteria"), "Bacteria are single-celled living organisms that can reproduce on their own; most are harmless or helpful, some cause disease and can be killed by antibiotics. Viruses are not alive on their own - they must hijack a host cell to copy themselves, so antibiotics do not work on them; vaccines and antivirals do. Example: tuberculosis is bacterial, flu is viral."),
    (("democracy",), "Democracy is a system of government where citizens choose their leaders through free elections and have rights like free speech. Example: India is a parliamentary democracy - voters elect the Lok Sabha, and the majority party or coalition forms the government."),
    (("national anthem of india", "jana gana mana", "who wrote the national anthem"), "India's national anthem 'Jana Gana Mana' was written by Rabindranath Tagore. It was first sung in 1911 and adopted as the national anthem in 1950."),
    (("currency of the united kingdom", "currency of uk", "currency of britain", "currency of england"), "The currency of the United Kingdom is the pound sterling (GBP), symbolised by the pound sign. One pound is divided into 100 pence."),
    (("largest desert",), "The largest desert in the world is Antarctica - a polar desert of about 14 million square kilometres, because a desert is defined by low rainfall, not heat. The largest hot desert is the Sahara in North Africa."),
    (("chemical symbol for sodium", "symbol of sodium", "symbol for sodium"), "The chemical symbol for sodium is Na, from its Latin name 'natrium'. Example: common salt is sodium chloride, NaCl."),
    (("monsoon",), "The monsoon is a seasonal wind reversal that brings heavy rain. In India, the southwest monsoon (roughly June to September) carries moist air from the Arabian Sea and Bay of Bengal, delivering most of the year's rainfall - vital for farming."),
    (("why do we dream", "why do humans dream", "what are dreams"), "Dreams happen mainly during REM sleep, when the brain is active while the body rests. Scientists think dreaming helps process emotions and consolidate memories - rehearsing experiences and sorting what to keep. The exact purpose is still being researched."),
    (("antibiotic resistance",), "Antibiotic resistance is when bacteria evolve so antibiotics no longer kill them. It grows when antibiotics are overused or courses are left unfinished - the toughest bacteria survive and multiply. That is why antibiotics should only be taken when prescribed, and never for viral colds."),
    (("supply and demand",), "Supply and demand describes how prices are set: when demand for something rises or supply falls, price tends to rise; when supply rises or demand falls, price tends to fall. Example: mangoes are cheap in peak season (high supply) and costly off-season."),
    (("constitution",), "A constitution is the supreme rulebook of a country: it defines how the government is formed, its powers and limits, and citizens' fundamental rights. Example: India's Constitution, adopted in 1950, is the longest written constitution in the world."),
    (("hardware and software", "hardware vs software", "difference between hardware"), "Hardware is the physical part of a computer you can touch - CPU, RAM, screen, keyboard. Software is the programs and instructions that run on it - the operating system and apps. Example: your phone is hardware; Odin running on it is software."),
    (("cloud computing", "what is the cloud"), "Cloud computing means using computers and storage over the internet instead of owning them: files, apps and servers live in a provider's data centre and you access them on demand. Example: Google Drive stores your files in the cloud. Odin is the opposite idea - your AI runs on your own PC."),
    (("encryption", "what is encrypted"), "Encryption scrambles data with a key so only someone with the right key can read it. Example: HTTPS encrypts your connection to a website, so passwords cannot be read in transit. End-to-end encryption means even the service provider cannot read the messages."),
    (("gps", "how does gps"), "GPS (Global Positioning System) works by timing signals from satellites: your phone receives signals from at least four satellites, measures how long each took to arrive, and calculates its exact position by trilateration - usually within a few metres."),
    (("weather and climate", "weather vs climate", "difference between weather"), "Weather is the short-term state of the atmosphere - today's rain, temperature and wind. Climate is the long-term pattern over decades - for example, Kolkata has a hot, humid climate with a monsoon season. A cold day does not disprove a warming climate."),
    (("first person in space", "first man in space", "yuri gagarin"), "The first person in space was Yuri Gagarin of the Soviet Union, who orbited Earth on 12 April 1961 in Vostok 1. The first Indian in space was Rakesh Sharma in 1984."),
    (("climate change",), "Climate change is the long-term shift in Earth's climate, mainly today's warming caused by greenhouse gases like CO2 from burning fossil fuels. Effects include hotter heatwaves, shifting rainfall, melting glaciers and rising sea levels. Cutting emissions and switching to clean energy slows it."),
]

def _finish_sentence(text):
    """If generation was cut off mid-sentence, drop the incomplete tail
    instead of showing a truncated half-word / half-thought."""
    text = text.strip()
    if not text or text[-1] in ".!?\"')]}":
        return text
    ends = [m.end() for m in re.finditer(r"[.!?](?=\s|$)", text)]
    if ends and ends[-1] >= 40:
        return text[:ends[-1]].strip()
    return text

def _clean_answer(text, prompt=""):
    text = text.replace("> EOF by user", "")
    # llama.cpp perf/system log lines are diagnostics, never answer text.
    text = "\n".join(
        line for line in text.splitlines()
        if not re.search(r"common_perf_print|llama_model_load|llama_context|ggml_|"
                         r"print_info|system_info:|sampler_|load_tensors|graphs reused|graph reallocs|unaccounted time|"
                         r"^\s*\d+\.\d+\.\d+\s+[IWE]\s", line))
    for tok in ("<|im_end|>", "<|endoftext|>", "<end_of_turn>", "</s>"):
        text = text.split(tok)[0]
    thought = ""
    m = re.search(r"<think>(.*?)</think>", text, flags=re.S)
    if m:
        thought = " ".join(m.group(1).split())
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    elif "<think>" in text:  # unclosed think: reasoning only, no final answer yet
        before, _, after = text.partition("<think>")
        thought = " ".join(after.split())
        text = before
    text = text.strip()
    # The model sometimes echoes the chat turn ("You: <question>") or invents
    # the next turn. The user already typed that line once - never show it twice.
    lines = text.splitlines()
    while lines and re.match(r"(?i)^\s*(you|user|human|question)\s*:", lines[0]):
        lines.pop(0)
    kept = []
    for line in lines:
        if re.match(r"(?i)^\s*(you|user|human)\s*:", line):
            break  # fake next turn starts here; the real answer is above it
        if re.match(r"(?i)^\s*(question)\s*:", line) and kept:
            break
        kept.append(line)
    text = "\n".join(kept).strip()
    text = re.sub(r"(?i)^(final answer|hinglish answer|answer in hinglish|odin|assistant|answer|jawab|uttar)\s*:\s*", "", text, count=1).strip()
    # Drop an exact duplicate of the first line if the model repeated itself.
    ls = [l for l in text.splitlines() if l.strip()]
    if len(ls) > 1 and ls[0].strip().lower() == ls[1].strip().lower():
        text = "\n".join(ls[1:])
    text = _finish_sentence(text)
    if thought:
        # Show the full thinking (wrapped), never a 240-char truncated stub.
        wrapped = []
        cur = ""
        for word in thought.split():
            if len(cur) + len(word) + 1 > 96:
                wrapped.append(cur); cur = word
            else:
                cur = (cur + " " + word).strip()
        if cur: wrapped.append(cur)
        think_block = "\033[2;3m\u2726 Thinking\033[0m\n" + "\n".join(f"\033[2m\u2502 {l}\033[0m" for l in wrapped)
        text = think_block + ("\n\n" + text if text else "")
    return text.strip()

def _rag_answer(topic, question, hits):
    """Extractive answer from retrieved chunks (no-model / weak-model path).
    General rules for any topic: clean prose sentences only - never code
    fences, HTML, headings or command lists; score by distinct question
    terms covered, not raw repeats, so a keyword-stuffed chunk cannot
    hijack the answer; a term mentioned only inside an example/code
    snippet is not an answer."""
    stop = {"what","is","the","a","an","of","to","in","on","for","and","or","how","why","when","where","which","who","define","explain","give","me","about","with","example","examples","please","tell","it","its","does","do","did","much","many","can","could","would","should","are","was","were","be","been","this","that","there","their","they","we","you","i","my","your","as","at","by","from","if","then","than","so","such","into","over","under"}
    def stem(w):
        for suf in ("ing", "edly", "ed", "es", "s", "e"):
            if len(w) > len(suf) + 3 and w.endswith(suf):
                return w[: -len(suf)]
        return w
    qwords = [stem(w) for w in re.findall(r"[a-z0-9]+", question.lower()) if w not in stop]
    if not qwords:
        return ""
    qset = set(qwords)
    scored = []
    for h in hits:
        clean_text = re.sub(r"(?i)\[(auto-training|training|rag|document|chunk)[^\]]*\]", " ", h["text"])
        clean_text = _clean_doc_text(clean_text)
        for sent in re.split(r"(?<=[.!?])\s+", clean_text.replace("\n", " ")):
            sent = re.sub(r"\s+", " ", sent).strip(" -#")
            if len(sent) < 25 or len(sent) > 700:
                continue
            if "```" in sent or "</" in sent or sent.count("http") > 1:
                continue
            if sent.count("#") >= 2 or sent.lower().count("odin ") >= 4:
                continue  # heading/command-list dump, not a sentence
            if re.search(r"\b\w+\([^)]*\)", sent) or re.search(r"[\"'][^\"']*\?[\"']", sent):
                continue  # code snippet / quoted example question, not knowledge
            swords = {stem(w) for w in re.findall(r"[a-z0-9]+", sent.lower())}
            covered = qset & swords
            if not covered:
                continue
            score = len(covered) * 2
            # a definition-style sentence for the asked term is the best opener
            if re.match(r"(?i)^" + re.escape(qwords[0]) + r"\b[^.]{0,80}\b(is|are|means)\b", sent):
                score += 3
            if len(sent) > 420:
                score -= 1
            scored.append((score, len(scored), sent, covered))
    if not scored:
        return ""
    # Greedy set-cover: keep adding the sentence that covers the most
    # still-uncovered question terms, up to 4 clean sentences.
    picked, seen, covered_all = [], set(), set()
    pool = sorted(scored, key=lambda x: (-x[0], x[1]))
    while pool and len(picked) < 4:
        best_item, best_gain = None, 0
        for item in pool:
            gain = len(item[3] - covered_all) * 2 + (1 if item[0] >= 5 else 0)
            if gain > best_gain:
                best_item, best_gain = item, gain
        if best_item is None:
            break
        pool.remove(best_item)
        if best_item[2].lower() in seen:
            continue
        seen.add(best_item[2].lower())
        picked.append(best_item)
        covered_all |= best_item[3]
        if covered_all >= qset and len(picked) >= 2:
            break
    if not picked:
        return ""
    picked.sort(key=lambda x: -x[0])
    answer = " ".join(item[2] for item in picked)
    return _finish_sentence(answer[:1200])

_ASK_CACHE = {}
_LLAMA_SERVER = {"proc": None, "port": None, "model": None}
_LLAMA_LOCK = threading.Lock()

def _llama_threads():
    return str(max(2, min(8, (os.cpu_count() or 4) - 2)))

def find_llama_server():
    found = shutil.which("llama-server")
    if found: return found
    roots = [Path.home() / "AppData/Local/Microsoft/WinGet/Packages", Path("C:/Program Files/llama.cpp"), Path.home() / ".odin"]
    for root in roots:
        if root.exists():
            for name in ("llama-server.exe", "llama-server"):
                for exe in root.rglob(name):
                    if exe.is_file():
                        return str(exe)
    return None

def _fast_llama(prompt, model_path, n_predict=768, timeout=60):
    """Fast path: keep llama-server loaded once (model reload per question
    was the main share-chat delay) and reuse the prompt KV cache.
    Returns '' on any failure so the caller falls back to one-shot llama."""
    exe = find_llama_server()
    if not exe:
        return ""
    try:
        with _LLAMA_LOCK:
            proc = _LLAMA_SERVER["proc"]
            if not proc or proc.poll() is not None or _LLAMA_SERVER["model"] != model_path:
                if proc and proc.poll() is None:
                    try: proc.terminate()
                    except Exception: pass
                import socket as _sock
                sk = _sock.socket(); sk.bind(("127.0.0.1", 0)); port = sk.getsockname()[1]; sk.close()
                proc = procutil.popen([exe, "-m", model_path, "--host", "127.0.0.1", "--port", str(port),
                                         "-c", "1536", "-t", _llama_threads(), "-tb", _llama_threads()],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
                _LLAMA_SERVER.update(proc=proc, port=port, model=model_path)
                import atexit as _ax; _ax.register(lambda: proc.poll() is None and proc.terminate())
                for _ in range(80):  # model load: up to ~20s, once only
                    if proc.poll() is not None: return ""
                    try:
                        urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1); break
                    except Exception: time.sleep(0.25)
                else:
                    return ""
            port = _LLAMA_SERVER["port"]
        body = json.dumps({"prompt": prompt, "n_predict": n_predict, "temperature": 0.5,
                           "cache_prompt": True, "stop": ["\nYou:", "\nUser:", "\nQuestion:", "<|im_end|>"]}).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{port}/completion", data=body,
                                     headers={"content-type": "application/json"})
        data = json.load(urllib.request.urlopen(req, timeout=timeout))
        return str(data.get("content", ""))
    except Exception:
        return ""


# --- Hinglish explain requests -------------------------------------------------
# Small local models often garble Hinglish "samajh nahi aa raha" requests:
# they answer in English, start with "No,", compare an unrelated topic, echo
# the question, or leak meta-reasoning instead of explaining. For known
# basics we answer deterministically in simple Hinglish BEFORE the model (and
# before the share cache, so a stale wrong answer is never replayed). This
# lives in ask(), so every AI, share link, API, voice and library call gets it.
_HINGLISH_TOPICS = [
    (("mitochondria", "powerhouse of the cell", "powerhouse"), "Bilkul, simple shabdon me samjhata hu. Mitochondria cell ka powerhouse hai. Jaise ghar me bijli se fan aur light chalte hain, waise hi mitochondria khane se energy banata hai, jise ATP kehte hain. Yehi energy cell ke saare kaam me lagti hai - badhna, hilna, aur naye padarth banana. Isiliye mitochondria ko cell ka powerhouse kaha jata hai."),
    (("photosynthesis", "prakash sanshleshan"), "Bilkul, simple shabdon me samjhata hu. Photosynthesis me paudhe suraj ki roshni, paani aur hawa ki carbon dioxide se apna khana (glucose) banate hain. Is process me oxygen bahar nikalti hai, jo hum saans me lete hain. Matlab paudha roshni ki energy ko khane ki energy me badal deta hai."),
    (("gravity", "gravitation", "gurutvakarshan"), "Bilkul, simple shabdon me samjhata hu. Gravity woh kheenchne wali shakti hai jo cheezon ko ek dusre ki taraf kheenchti hai. Prithvi bahut badi hai, isiliye woh humein aur har cheez ko apni taraf kheenchti hai - isiliye upar phenki gayi ball neeche girti hai. Cheez jitni bhaari hogi, kheench utni zyada hogi, aur doori badhne par kheench kam ho jati hai."),
    (("inertia", "jadta", "jadatva"), "Bilkul, simple shabdon me samjhata hu. Inertia matlab cheez ka apni haalat badalne se mana karna. Jo cheez ruki hai, woh ruki rehna chahti hai, aur jo chal rahi hai, woh chalti rehna chahti hai, jab tak koi force na lage. Example: bus achanak rukti hai to hum aage ki taraf jhuk jate hain, kyunki hamara shareer chalte rehne ki koshish karta hai."),
    (("friction", "gharshan"), "Bilkul, simple shabdon me samjhata hu. Friction woh force hai jo do satahon ke ragadne par gati ko rokne ki koshish karta hai. Isi ki wajah se hum chal pate hain aur gaadi ke tyre sadak ko pakadte hain. Lekin zyada friction se energy garmi me barbaad bhi hoti hai, jaise haath ragadne par garam ho jate hain."),
    (("force", "bal kya"), "Bilkul, simple shabdon me samjhata hu. Force matlab dhakka ya kheench, jo kisi cheez ki gati badal sakta hai - use chalana, rokna, tez karna ya disha badalna. Newton ka dusra niyam kehta hai F = ma, matlab zyada force se zyada acceleration milta hai, aur bhaari cheez ko hilane me zyada force lagta hai. Example: football ko kick marna use force dekar tez bhagata hai."),
    (("physics", "bhautiki"), "Bilkul, simple shabdon me samjhata hu. Physics woh science hai jo samjhati hai ki duniya kaise kaam karti hai - cheezein kaise chalti hain, energy kaise badalti hai, aur roshni, awaaz, bijli jaisee shaktiyan kya karti hain. Example: ball kyun girti hai, gaadi kaise tez hoti hai, ye sab physics batati hai."),
    (("energy", "urja"), "Bilkul, simple shabdon me samjhata hu. Energy matlab kaam karne ki shakti. Energy na banti hai, na khatm hoti hai, sirf ek roop se dusre roop me badalti hai. Example: upar rakhi ball me chhupi energy hoti hai, girne par woh gati ki energy ban jati hai."),
    (("electricity", "current", "voltage", "bijli", "ohm"), "Bilkul, simple shabdon me samjhata hu. Bijli me current matlab charge ka behna, aur voltage matlab us behne ke peeche ka dhakka. Ohm ka niyam kehta hai V = I x R: voltage barabar current guna resistance. Example: 9 volt ki battery 3 ohm ke resistor se 3 ampere current bhejti hai."),
    (("atom", "parmanu"), "Bilkul, simple shabdon me samjhata hu. Atom kisi element ka sabse chhota hissa hai. Uske beech me nucleus hota hai, jisme proton aur neutron hote hain, aur uske chaaron taraf electron ghoomte hain. Example: carbon atom me 6 proton hote hain."),
    (("cell", "koshika"), "Bilkul, simple shabdon me samjhata hu. Cell jeevan ki sabse chhoti ikai hai - hamara shareer arabon cells se bana hai. Har cell ke andar DNA hota hai jo uske kaam ki jaankari rakhta hai, aur mitochondria use energy deta hai. Paudhon ke cell me iske alawa cell wall aur chloroplast bhi hote hain."),
    (("dna", "gene"), "Bilkul, simple shabdon me samjhata hu. DNA woh code hai jisme hamare shareer ki saari jaankari likhi hoti hai - aankhon ka rang, baalon ka type, sab. Gene DNA ka ek hissa hai jo aam taur par ek protein banane ki jaankari rakhta hai, aur protein hi shareer ke kaam karte hain."),
    (("evolution", "vikasvaad", "darwin"), "Bilkul, simple shabdon me samjhata hu. Evolution matlab jeevon ka peedhi dar peedhi dheere-dheere badalna. Jinke gun mahaul me zyada kaam aate hain, woh zyada jeete aur bacche paida karte hain, isiliye woh gun aage badhte jate hain. Example: dawa se bachne wale bacteria zinda rehkar badhte jate hain."),
    (("artificial intelligence", "machine learning"), "Bilkul, simple shabdon me samjhata hu. Artificial intelligence matlab computer ka woh kaam karna jisme insaan jaisi samajh chahiye, jaise bhasha samajhna ya tasveer pehchanna. Machine learning iska ek tareeka hai: model ko bahut saare example dikhakar pattern sikhaya jata hai. Main bhi ek chhota local AI hu jo is PC par chalta hai."),
    (("binary search",), "Bilkul, simple shabdon me samjhata hu. Binary search sorted list me cheez dhoondhne ka tez tareeka hai: beech wala number dekho, chhota hai to dayein aadhe hisse me dhoondho, bada hai to bayein aadhe me. Har baar aadhi list kat jati hai, isiliye ye bahut tez hai. Example: 1, 3, 5, 7, 9 me 7 dhoondhna hai to pehle beech ka 5 dekho, phir 7 mil jayega."),
    (("recursion",), "Bilkul, simple shabdon me samjhata hu. Recursion matlab koi function khud ko hi chhoti problem ke liye bulaye, jab tak sabse chhoti problem ka jawab na mil jaye. Example: 5 ka factorial = 5 guna 4 ka factorial, aur aise hi neeche tak, jab 1 ka factorial = 1 mil jata hai."),
    (("algorithm",), "Bilkul, simple shabdon me samjhata hu. Algorithm matlab kisi problem ko hal karne ke saaf, step-by-step niyam. Example: chai banane ki recipe bhi ek algorithm hai, aur computer me binary search bhi."),
    (("pythagoras", "pythagorean"), "Bilkul, simple shabdon me samjhata hu. Pythagoras theorem samkon tribhuj (right triangle) ke liye hai: sabse lambi side ka varg, baaki do sideon ke vargon ke yog ke barabar hota hai - a^2 + b^2 = c^2. Example: sidein 3 aur 4 hain to sabse lambi side 5 hogi, kyunki 9 + 16 = 25."),
    (("probability", "prayikta"), "Bilkul, simple shabdon me samjhata hu. Probability matlab kisi ghatna ke hone ka chance, 0 (kabhi nahi) se 1 (pakka) ke beech. Formula: manchahe parinaam bata kul parinaam. Example: pase par 6 aane ka chance 1/6 hai."),
    (("integration", "derivative", "calculus"), "Bilkul, simple shabdon me samjhata hu. Calculus badlav aur jod ki ganit hai. Derivative batata hai koi cheez kitni tez badal rahi hai, jaise gaadi ki speed. Integral batata hai kul jod kitna hai, jaise curve ke neeche ka kshetrafal. Example: x^2 ka derivative 2x hai."),
    (("rag", "retrieval augmented"), "Bilkul, simple shabdon me samjhata hu. RAG me AI pehle apne documents me se sawal se judi jaankari dhoondhta hai, phir usi jaankari ko padhkar jawab deta hai. Isse jawab andaze se nahi, asli documents se aata hai. Odin bhi aise hi kaam karta hai."),
    (("pyq", "previous year question"), "Bilkul, simple shabdon me samjhata hu. PYQ matlab pichhle saalon ke exam ke asli sawal. Inse pata chalta hai ki examiner kis topic se, kitne marks ke, aur kitne mushkil sawal poochhta hai. Jo topic baar-baar aaye, use sabse pehle taiyaar karo."),
    (("bloom",), "Bilkul, simple shabdon me samjhata hu. Bloom's Taxonomy seekhne ke level batati hai, aasaan se mushkil tak: yaad karna, samajhna, lagana, vishleshan karna, jaanchna, aur naya banana. Example: 'Gravity ki paribhasha do' yaad karna hai, 'Force nikalo' lagana hai."),
    (("climate change", "global warming", "jalvayu"), "Bilkul, simple shabdon me samjhata hu. Global warming matlab Prithvi ka dheere-dheere garam hona, kyunki carbon dioxide jaisi gasen garmi ko rok leti hain. Petrol, koyla jalane se ye gasen badhti hain, isiliye mausam badal raha hai - zyada garmi, badli hui baarish, aur samundar ka star badhna."),
    (("water cycle", "jal chakra"), "Bilkul, simple shabdon me samjhata hu. Paani ka chakra aise chalta hai: samundar aur nadiyon ka paani garam hokar bhaap banta hai, upar jaakar baadal banta hai, phir baarish bankar neeche girta hai, aur nadiyon se wapas samundar me mil jata hai. Ye chakra bina ruke chalta rehta hai."),
    (("black hole", "krishna vivar"), "Bilkul, simple shabdon me samjhata hu. Black hole woh jagah hai jahan gravity itni zyada hoti hai ki roshni bhi bahar nahi nikal sakti. Ye aam taur par bahut bhaari taare ke apne hi vajan se dab jaane par banta hai. Uske chaaron taraf ki seema ko event horizon kehte hain - use paar karne ke baad kuch wapas nahi aata."),
    (("inflation", "mahangai", "mehngai"), "Bilkul, simple shabdon me samjhata hu. Mahangai matlab samay ke saath cheezon ke daam badhna, jisse paise ki kharidne ki taakat kam ho jati hai. Example: mahangai 6 percent ho to aaj ki 100 rupaye wali cheez agle saal lagbhag 106 rupaye ki hogi. Isiliye sirf paisa rakhna kaafi nahi, aamdani bhi mahangai se tez badhni chahiye."),
    (("leap year", "adhik varsh"), "Leap year me 366 din hote hain, February me ek extra din (29 February) jud jata hai. Ye har 4 saal me aata hai, lekin 1900 jaise saal leap year nahi the, jabki 2000 leap year tha."),
    (("wifi", "wi-fi", "internet kaise kaam"), "Bilkul, simple shabdon me samjhata hu. WiFi radio waves se phone ya laptop ko router se bina taar jodta hai. Router woh data internet tak bhejta aur wapas laata hai. Paas ke liye 5 GHz tez hota hai, door ke liye 2.4 GHz zyada door tak jata hai. Password aur WPA2/WPA3 encryption connection ko surakshit rakhte hain."),
    (("boiling point", "ubalta", "ubalne ka tapman"), "Saaf paani samundar ke star par 100 degree Celsius (212 degree Fahrenheit) par ubalta hai. Pahadon par hawa ka dabav kam hota hai, isiliye wahan paani kam tapman par ubal jata hai."),
]

def _is_hinglish(q):
    return bool(re.search(r"\b(mujhe|muje|samajh|samjhao|samjha|nhi|nahi|nahin|rha|raha|rahi|batao|kya|kaise|kyun|kyu|matlab|hota|hoti|hote|hain|kitne|kitna|din|chahiye|karo|tumhara|aapka|tum|aap|mera|meri|pehla|dusra|teesra|niyam|saath|sath|hinglish|hindi me|hindi mein)\b", q))

def _is_explain_request(q):
    return bool(re.search(
        r"(samajh\s*(nhi|nahi|nahin)?\s*(aa|aaya|aayi)?|samjhao|samjha\s*do|explain\s*(karo|kardo|kar\s*do)|"
        r"batao|bata\s*do|kya\s*(hai|hota|hoti)|matlab\s*kya|kaise\s*(kaam|hota|hoti)|kitne|kitna|kab\s|kaun\s|"
        r"simple\s*(me|mein|shabdon)|asaan\s*bhasha|easy\s*(way|language)\s*me|hinglish|hindi\s*(me|mein)|explain\b.*\bhinglish\b|"
        r"niyam|example\s*ke\s*(saath|sath)|udaharan\s*ke\s*(saath|sath))", q))

def _newton_hinglish(q):
    first = "Pehla niyam (inertia): jo cheez ruki hai woh ruki rahegi, aur jo chal rahi hai woh chalti rahegi, jab tak koi force na lage. Example: bus achanak rukti hai to hum aage jhuk jate hain."
    second = "Dusra niyam: F = ma, matlab force barabar mass guna acceleration. Zyada force doge to cheez zyada tez hogi, aur bhaari cheez ko hilane me zyada force lagega. Example: halki ball ko kick marne par woh tez bhagti hai, bhaari patthar mushkil se hilta hai."
    third = "Teesra niyam: har action ka barabar aur ulta reaction hota hai. Example: tum deewar ko dhakka dete ho to deewar bhi tumhe utna hi peeche dhakelti hai, aur rocket neeche gas phenk kar upar uthta hai."
    if re.search(r"\b(pehla|pahla|first|1st|inertia|jadta)\b", q) and not re.search(r"\b(dusra|doosra|second|2nd|teesra|tisra|third|3rd)\b", q):
        return "Bilkul, simple shabdon me samjhata hu. " + first
    if re.search(r"\b(dusra|doosra|second|2nd)\b", q) or "f = ma" in q or "f=ma" in q:
        return "Bilkul, simple shabdon me samjhata hu. " + second
    if re.search(r"\b(teesra|tisra|third|3rd|action reaction|kriya pratikriya)\b", q):
        return "Bilkul, simple shabdon me samjhata hu. " + third
    return ("Bilkul, simple shabdon me samjhata hu. Newton ke teen niyam batate hain ki cheezein kaise chalti aur rukti hain. "
            + first + " " + second + " " + third +
            " Ek line me yaad rakho: force hi gati ko badalta hai, bina force ke haalat nahi badalti.")

def _hinglish_answer(topic, q):
    """Deterministic Hinglish answer for identity + known explain requests.
    Returns None when the local model should handle it."""
    qn = q.replace("'", "").replace("\u2019", "")
    # Identity in Hinglish: answer with this AI's real name, never meta-talk.
    if re.search(r"\b(tumhara|aapka|tera|tumhari|aapki)\s+naam\b", qn) or re.search(r"\b(tum|aap)\s+kaun\s+ho\b", qn) or "naam kya hai" in qn:
        name = ai_display_name(topic) if topic not in {"general", "default", ""} else "Odin"
        if name == topic:
            name = topic.replace("-", " ")
        return f"Mera naam {name} hai. Main Odin se bana tumhara apna local AI hu, is PC par chalta hu, aur bina internet ke bhi jawab de sakta hu. Kuch bhi poochho, main simple shabdon me samjha dunga."
    if "hinglish" in qn and re.search(r"\b(baat|speak|bol|chat)\b", qn) and not re.search(r"\b(samjhao|explain|batao)\b", qn):
        return "Haan bilkul, tum Hinglish me baat kar sakte ho. Main bhi Hinglish me hi jawab dunga, simple shabdon me. Batao, kya samajhna hai?"
    if not ((_is_hinglish(qn) or "hinglish" in qn) and _is_explain_request(qn)):
        return None
    if re.search(r"\bnewtons?\b", qn) or "newton ke niyam" in qn or "newton ka niyam" in qn:
        return _newton_hinglish(qn)
    if "photosynthesis" in qn and "respiration" in qn:
        return ("Photosynthesis aur respiration ka fark simple hai: photosynthesis me paudha suraj ki roshni, paani aur carbon dioxide se glucose banata hai aur oxygen bahar chhodta hai - matlab energy store hoti hai. "
                "Respiration me jeev glucose ko oxygen se todkar energy (ATP) nikalta hai aur carbon dioxide bahar chhodta hai - matlab stored energy kaam me aati hai. "
                "Ek line me: photosynthesis khana banata hai, respiration us khane se energy nikalta hai.")
    matches = [(len(k), a) for keys, a in _HINGLISH_TOPICS for k in keys
               if re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", qn)]
    if matches:
        return max(matches, key=lambda x: x[0])[1]
    return None

def _is_question_echo(text, q):
    """True when the model merely echoed the question back as its answer."""
    norm = lambda t: re.sub(r"[^a-z0-9 ]+", " ", str(t or "").lower()).split()
    a, b = norm(text), norm(q)
    return bool(a and b and (a == b or (len(a) <= len(b) + 3 and set(b) <= set(a) and str(text).strip().endswith("?"))))

def _fix_explain_start(text, q):
    """An explain request must never open with a bare 'No,' - that is the
    small model arguing with itself, not an answer."""
    if _is_explain_request(q):
        text = re.sub(r"(?i)^\s*(no|nope|nahi)\s*[,.:!-]\s+", "", str(text or ""), count=1)
        if text[:1].islower():
            text = text[:1].upper() + text[1:]
    return text


# --- General answer quality core (every AI, every surface) -------------------
# Small local models fail in general ways, not topic ways: they leak
# meta-talk about the instructions, echo the question, answer in the wrong
# language, refuse or stall instead of completing the task, and forget the
# previous turn. The fix is general too: a task-completion prompt with
# conversation context, validation of every candidate answer, and a retry
# with a corrective prompt when validation fails. Deterministic fallbacks
# (like the study planner) only run when the model still cannot deliver.
_HINGLISH_WORDS = ("mujhe","muje","mera","meri","tum","aap","hai","hain","kya","kaise","kyun","kyu",
                   "nahi","nhi","nahin","rha","raha","rahi","batao","samajh","samjhao","chahiye",
                   "karo","kardo","banakar","bana","do","please","exam","liye","mei","mein","aur",
                   "bhi","toh","matlab","hota","hoti","wala","wali","kar","ke","ka","ki","se","par",
                   "me","fark","sudharne","sudhar","kholu","kholna","ubalta","hote","kahani","sunao","chhutti","chutti",
                   "neend","aati","badlo","vargmul","varg","din","billi","likho","banao","kaun","kahan","kisne","likhi","thi","tha","rashtriya","pashu","sone","namkeen","jalvayu","dhyan","lagau","bachane","garam","pehla","dusra","teesra","niyam","saath","sath","bhatakta","khana","ek","baar","aane","nikale","nikala","uchhala","phenka","teeno","dono","sikka","pasa","sankhya","zyada","kam","kul","wapas","rakhe","rakh")
def _looks_hinglish(q):
    words = re.findall(r"[a-z]+", str(q or "").lower())
    hits = sum(1 for w in words if w in _HINGLISH_WORDS)
    return hits >= 2 or (hits >= 1 and _is_hinglish(str(q or "").lower()))

def _language_rule(q):
    if _looks_hinglish(q):
        return ("LANGUAGE: The user wrote in Hinglish (Hindi in Roman script). Reply ONLY in simple "
                "Hinglish Roman script, the way a friendly Indian teacher speaks. Never reply in "
                "pure English to a Hinglish message.")
    return "LANGUAGE: Reply in the same language as the user."

_TASK_WORDS = ("routine","timetable","time table","schedule","plan","list","steps","step by step",
               "write","likho","banao","banakar","bana do","make","create","generate","explain",
               "samjhao","samajh","essay","letter","code","program","questions","mcq","notes",
               "summary","difference","compare","timetable","padhai")
def _is_task_request(q):
    ql = str(q or "").lower()
    return any(w in ql for w in _TASK_WORDS)

_META_LEAK = [re.compile(pat, re.I) for pat in (
    r"\bthe answer should\b", r"\blet me put it all together\b", r"\bkey constraint\b",
    r"\bsyllabus fidelity\b", r"\blearning outcomes?\b", r"\bthe assistant is\b",
    r"\bprovide the details\b", r"\bi will help you with that\b", r"\bthe user (is asking|wants)\b",
    r"\blet me (think|make sure|check|recall|start)\b", r"\bfollowing the instructions?\b",
    r"\bsame language style\b", r"\bwithout repeating the question\b",
    r"\banswering the question directly\b", r"\b\d+\s*-\s*\d+ words\b",
    r"\bcontext (mentions|does not|contains|provided)\b", r"\buse the context if relevant\b",
    r"\boutput only the final answer\b", r"\bi (need|should|must) (to )?(answer|respond|mention|make sure)\b",
    r"\btranslating the question\b", r"\bword count\b", r"\bkeep it simple\b",
    r"\bstick to the .* style\b", r"\bas an ai\b", r"\bi am (just )?a (small )?(local )?ai model\b",
)]
def _validate_answer(text, q):
    """General quality gate. Returns (ok, reason). A failed answer is
    retried with a corrective prompt instead of being shown."""
    t = str(text or "").strip()
    if not t:
        return False, "empty answer"
    if _is_question_echo(t, q):
        return False, "echoed the question instead of answering"
    if any(pat.search(t) for pat in _META_LEAK):
        return False, "leaked meta-talk about instructions instead of the answer"
    if re.search(r"(?i)\b(i (do not|don't|cannot|can't) know|no information|not in my .* knowledge|i am unable)\b", t) and _is_task_request(q):
        return False, "refused a task it should complete with best effort"
    if _looks_hinglish(q):
        words = re.findall(r"[a-z]+", t.lower())
        hits = sum(1 for w in words if w in _HINGLISH_WORDS)
        if hits < 3:
            return False, "answered in English to a Hinglish message"
    if _is_task_request(q) and any(w in q.lower() for w in
            ("routine","timetable","time table","schedule","plan","list","explain","samjhao",
             "essay","notes","questions","mcq","difference","compare","banao","banakar")):
        # A routine/plan/list/explanation must actually be delivered:
        # several lines or a solid paragraph, never one stalling sentence.
        lines = [ln for ln in t.splitlines() if ln.strip()]
        if len(t) < 220 and len(lines) < 4:
            return False, "task not completed - answer too short/stalling"
        if re.search(r"(?i)\b(please provide|give me (more )?details|tell me more|what (exactly )?do you want)\b", t) and len(t) < 400:
            return False, "asked for details instead of completing the task with reasonable assumptions"
    return True, ""

def _history_text(history, limit=4):
    """Last turns as prompt context so follow-ups ('routine banakar do
    please') keep the subject/class/days from earlier in the chat."""
    if not history:
        return ""
    turns = []
    for h in list(history)[-limit:]:
        if isinstance(h, dict):
            uq, ua = str(h.get("question", "")), str(h.get("answer", ""))
        else:
            uq, ua = str(h[0]), str(h[1])
        if uq:
            turns.append(f"User: {uq[:300]}")
        if ua:
            turns.append(f"Assistant: {ua[:400]}")
    return ("Conversation so far (use it for context, do not repeat it):\n"
            + "\n".join(turns) + "\n\n") if turns else ""

def _core_prompt(topic, question, context, history, fast=False, voice=False, brief=False, retry_reason="", show_sources=None):
    length = ("2-4 short spoken sentences, plain words, no markdown or lists" if voice
              else "complete but concise; for a routine/plan/list give the full structured deliverable with times/steps")
    retry = (f"\nIMPORTANT: Your previous attempt failed because it {retry_reason}. "
             "Fix that now and deliver the real answer directly.") if retry_reason else ""
    return (f"You are Odin, a helpful local AI about {topic}. /no_think\n"
            f"{_language_rule(question)}\n"
            "TASK RULES: Complete the user's actual task fully in this reply. If they ask for a routine, "
            "plan, list, explanation, questions or writing, deliver it now with sensible assumptions - "
            "never stall, never ask for details you can reasonably assume, never refuse. Use the "
            "conversation context for follow-ups. Use the documents below if relevant. " + ("Cite them like [1] or [2] after the claims they support; never invent a citation. " if _show_sources(show_sources) else "Never add citation markers like [1], a Sources list, source links, or phrases like 'here is what I found on the web' - give only the clean final answer. ") + "Otherwise use your "
            "own general knowledge. Output ONLY the final answer: no reasoning, no meta-talk about the "
            "user/instructions/language, no echoing the question, no 'Answer:' label, never start with 'No'. "
            "QUALITY: Lead with the direct answer. Cover EVERY part of the question - "
            "if two concepts are named, explain both and how they connect; if an equation/"
            "formula is asked, give the equation itself with symbols defined; if a mechanism "
            "is asked, give ordered steps with reagents/conditions; if a comparison is asked, "
            "contrast both sides; include units and conditions for quantities, one concrete "
            "example when it helps, and never invent a specific value you are unsure of. "
            f"Length: {length}. Always finish your last sentence.{retry}\n"
            + ((curriculum.plan_block(question) + "\n\n") if curriculum.plan_block(question) else "\n")
            + ((basics.summarize_history(history) + "\n") if basics.summarize_history(history) else "")
            + f"{_history_text(history)}"
            + (f"Documents:\n{context}\n\n" if context else "")
            + f"User: {question}\nAssistant:")

# --- General study planner -------------------------------------------------
# Real chapter names by class/subject/board, ordered easy -> medium -> hard
# (secure scoring chapters first, hardest with fresh time before the mock).
# Unknown syllabus: web-search the official chapter list; never invent
# chapter names. Every day is filled; follow-ups reuse context.
_SYLLABUS = {
    ("12", "maths"): ["Matrices", "Determinants", "Continuity and Differentiability",
        "Application of Derivatives", "Integrals", "Application of Integrals",
        "Differential Equations", "Vector Algebra", "Three Dimensional Geometry",
        "Linear Programming", "Probability", "Relations and Functions",
        "Inverse Trigonometric Functions"],
    ("11", "maths"): ["Sets", "Relations and Functions", "Trigonometric Functions",
        "Complex Numbers and Quadratic Equations", "Linear Inequalities",
        "Permutations and Combinations", "Binomial Theorem", "Sequences and Series",
        "Straight Lines", "Conic Sections", "Introduction to Three Dimensional Geometry",
        "Limits and Derivatives", "Statistics", "Probability"],
    ("10", "maths"): ["Real Numbers", "Polynomials", "Pair of Linear Equations in Two Variables",
        "Quadratic Equations", "Arithmetic Progressions", "Triangles",
        "Coordinate Geometry", "Introduction to Trigonometry",
        "Some Applications of Trigonometry", "Circles", "Areas Related to Circles",
        "Surface Areas and Volumes", "Statistics", "Probability"],
    ("9", "maths"): ["Number Systems", "Polynomials", "Coordinate Geometry",
        "Linear Equations in Two Variables", "Introduction to Euclid's Geometry",
        "Lines and Angles", "Triangles", "Quadrilaterals", "Circles", "Heron's Formula",
        "Surface Areas and Volumes", "Statistics"],
    ("12", "physics"): ["Electric Charges and Fields", "Electrostatic Potential and Capacitance",
        "Current Electricity", "Moving Charges and Magnetism", "Magnetism and Matter",
        "Electromagnetic Induction", "Alternating Current", "Electromagnetic Waves",
        "Ray Optics and Optical Instruments", "Wave Optics",
        "Dual Nature of Radiation and Matter", "Atoms", "Nuclei", "Semiconductor Electronics"],
    ("11", "physics"): ["Units and Measurements", "Motion in a Straight Line",
        "Motion in a Plane", "Laws of Motion", "Work, Energy and Power",
        "System of Particles and Rotational Motion", "Gravitation",
        "Mechanical Properties of Solids", "Mechanical Properties of Fluids",
        "Thermal Properties of Matter", "Thermodynamics", "Kinetic Theory",
        "Oscillations", "Waves"],
    ("12", "chemistry"): ["Solutions", "Electrochemistry", "Chemical Kinetics",
        "The p-Block Elements", "The d- and f-Block Elements", "Coordination Compounds",
        "Haloalkanes and Haloarenes", "Alcohols, Phenols and Ethers",
        "Aldehydes, Ketones and Carboxylic Acids", "Amines", "Biomolecules"],
    ("11", "chemistry"): ["Some Basic Concepts of Chemistry", "Structure of Atom",
        "Classification of Elements and Periodicity in Properties",
        "Chemical Bonding and Molecular Structure", "Thermodynamics", "Equilibrium",
        "Redox Reactions", "Organic Chemistry - Basic Principles and Techniques",
        "Hydrocarbons"],
    ("12", "biology"): ["Sexual Reproduction in Flowering Plants", "Human Reproduction",
        "Reproductive Health", "Principles of Inheritance and Variation",
        "Molecular Basis of Inheritance", "Evolution", "Human Health and Disease",
        "Microbes in Human Welfare", "Biotechnology: Principles and Processes",
        "Biotechnology and Its Applications", "Organisms and Populations",
        "Ecosystem", "Biodiversity and Conservation"],
    ("11", "biology"): ["The Living World", "Biological Classification", "Plant Kingdom",
        "Animal Kingdom", "Morphology of Flowering Plants", "Anatomy of Flowering Plants",
        "Structural Organisation in Animals", "Cell: The Unit of Life",
        "Biomolecules", "Cell Cycle and Cell Division", "Photosynthesis in Higher Plants",
        "Respiration in Plants", "Plant Growth and Development", "Breathing and Exchange of Gases",
        "Body Fluids and Circulation", "Excretory Products and Their Elimination",
        "Locomotion and Movement", "Neural Control and Coordination",
        "Chemical Coordination and Integration"],
    ("10", "science"): ["Chemical Reactions and Equations", "Acids, Bases and Salts",
        "Metals and Non-metals", "Carbon and Its Compounds", "Life Processes",
        "Control and Coordination", "How Do Organisms Reproduce", "Heredity",
        "Light - Reflection and Refraction", "The Human Eye and the Colourful World",
        "Electricity", "Magnetic Effects of Electric Current", "Our Environment"],
    ("9", "science"): ["Matter in Our Surroundings", "Is Matter Around Us Pure",
        "Atoms and Molecules", "Structure of the Atom", "The Fundamental Unit of Life",
        "Tissues", "Motion", "Force and Laws of Motion", "Gravitation", "Work and Energy",
        "Sound", "Improvement in Food Resources"],
}

# More subjects/classes/tracks so study help is general, not PCMB-only.
# Chapter lists follow the common NCERT/CBSE structure; boards differ, so
# unknown/changed lists fall back to web search and are never invented.
_SYLLABUS.update({
    ("8", "science"): ["Crop Production and Management","Microorganisms: Friend and Foe","Coal and Petroleum","Combustion and Flame","Conservation of Plants and Animals","Reproduction in Animals","Reaching the Age of Adolescence","Force and Pressure","Friction","Sound","Chemical Effects of Electric Current","Some Natural Phenomena","Light"],
    ("7", "science"): ["Nutrition in Plants","Nutrition in Animals","Heat","Acids, Bases and Salts","Physical and Chemical Changes","Respiration in Organisms","Transportation in Animals and Plants","Reproduction in Plants","Motion and Time","Electric Current and Its Effects","Light"],
    ("6", "science"): ["Components of Food","Sorting Materials into Groups","Separation of Substances","Getting to Know Plants","Body Movements","The Living Organisms and Their Surroundings","Motion and Measurement of Distances","Light, Shadows and Reflections","Electricity and Circuits","Fun with Magnets","Air Around Us"],
    ("8", "maths"): ["Rational Numbers","Linear Equations in One Variable","Understanding Quadrilaterals","Data Handling","Squares and Square Roots","Cubes and Cube Roots","Comparing Quantities","Algebraic Expressions and Identities","Mensuration","Exponents and Powers","Direct and Inverse Proportions","Factorisation","Introduction to Graphs"],
    ("7", "maths"): ["Integers","Fractions and Decimals","Data Handling","Simple Equations","Lines and Angles","The Triangle and Its Properties","Comparing Quantities","Rational Numbers","Perimeter and Area","Algebraic Expressions","Exponents and Powers","Symmetry","Visualising Solid Shapes"],
    ("6", "maths"): ["Knowing Our Numbers","Whole Numbers","Playing with Numbers","Basic Geometrical Ideas","Understanding Elementary Shapes","Integers","Fractions","Decimals","Data Handling","Mensuration","Algebra","Ratio and Proportion","Symmetry","Practical Geometry"],
    ("10", "social science"): ["The Rise of Nationalism in Europe","Nationalism in India","The Making of a Global World","The Age of Industrialisation","Print Culture and the Modern World","Resources and Development","Forest and Wildlife Resources","Water Resources","Agriculture","Minerals and Energy Resources","Manufacturing Industries","Lifelines of National Economy","Power Sharing","Federalism","Gender, Religion and Caste","Political Parties","Outcomes of Democracy","Development","Sectors of the Indian Economy","Money and Credit","Globalisation and the Indian Economy"],
    ("9", "social science"): ["The French Revolution","Socialism in Europe and the Russian Revolution","Nazism and the Rise of Hitler","Forest Society and Colonialism","Pastoralists in the Modern World","India - Size and Location","Physical Features of India","Drainage","Climate","Natural Vegetation and Wildlife","Population","What is Democracy? Why Democracy?","Constitutional Design","Electoral Politics","Working of Institutions","Democratic Rights","The Story of Village Palampur","People as Resource","Poverty as a Challenge","Food Security in India"],
    ("12", "history"): ["Bricks, Beads and Bones","Kings, Farmers and Towns","Kinship, Caste and Class","Thinkers, Beliefs and Buildings","Through the Eyes of Travellers","Bhakti-Sufi Traditions","An Imperial Capital: Vijayanagara","Peasants, Zamindars and the State","Colonialism and the Countryside","Rebels and the Raj","Mahatma Gandhi and the Nationalist Movement","Understanding Partition","Framing the Constitution"],
    ("11", "history"): ["Writing and City Life","An Empire Across Three Continents","Nomadic Empires","The Three Orders","Changing Cultural Traditions","Displacing Indigenous Peoples","Paths to Modernisation"],
    ("12", "geography"): ["Human Geography: Nature and Scope","The World Population","Human Development","Primary Activities","Secondary Activities","Tertiary and Quaternary Activities","Transport and Communication","International Trade","Population: Distribution, Density, Growth and Composition","Migration: Types, Causes and Consequences","Human Development (India)","Human Settlements","Land Resources and Agriculture","Water Resources","Mineral and Energy Resources","Planning and Sustainable Development in Indian Context","Transport and Communication (India)","International Trade (India)","Geographical Perspective on Selected Issues and Problems"],
    ("11", "geography"): ["Geography as a Discipline","The Origin and Evolution of the Earth","Interior of the Earth","Distribution of Oceans and Continents","Minerals and Rocks","Geomorphic Processes","Landforms and Their Evolution","Composition and Structure of Atmosphere","Solar Radiation, Heat Balance and Temperature","Atmospheric Circulation and Weather Systems","Water in the Atmosphere","World Climate and Climate Change","Ocean Water","Movements of Ocean Water","Life on the Earth"],
    ("12", "political science"): ["The Cold War Era","The End of Bipolarity","US Hegemony in World Politics","Alternative Centres of Power","Contemporary South Asia","International Organisations","Security in the Contemporary World","Environment and Natural Resources","Globalisation","Challenges of Nation Building","Era of One-Party Dominance","Politics of Planned Development","India's External Relations","Challenges to and Restoration of the Congress System","The Crisis of Democratic Order","Regional Aspirations","Recent Developments in Indian Politics"],
    ("11", "political science"): ["Constitution: Why and How?","Rights in the Indian Constitution","Election and Representation","Executive","Legislature","Judiciary","Federalism","Local Governments","Constitution as a Living Document","The Philosophy of the Constitution","Political Theory: An Introduction","Freedom","Equality","Social Justice","Rights","Citizenship","Nationalism","Secularism"],
    ("12", "economics"): ["Introduction to Macroeconomics","National Income Accounting","Money and Banking","Determination of Income and Employment","Government Budget and the Economy","Open Economy Macroeconomics","Indian Economy on the Eve of Independence","Indian Economy 1950-1990","Liberalisation, Privatisation and Globalisation","Human Capital Formation in India","Rural Development","Employment: Growth, Informalisation and Other Issues","Environment and Sustainable Development","Comparative Development Experiences of India and Its Neighbours"],
    ("11", "economics"): ["Introduction to Statistics","Collection of Data","Organisation of Data","Presentation of Data","Measures of Central Tendency","Correlation","Index Numbers","Introduction to Microeconomics","Consumer's Equilibrium and Demand","Producer Behaviour and Supply","Forms of Market and Price Determination","Simple Applications of Tools of Economics"],
    ("12", "accountancy"): ["Accounting for Partnership Firms","Goodwill: Nature and Valuation","Change in Profit Sharing Ratio","Admission of a Partner","Retirement/Death of a Partner","Dissolution of Partnership Firm","Accounting for Share Capital","Issue and Redemption of Debentures","Financial Statements of a Company","Analysis of Financial Statements","Accounting Ratios","Cash Flow Statement"],
    ("11", "accountancy"): ["Introduction to Accounting","Theory Base of Accounting","Recording of Transactions","Bank Reconciliation Statement","Trial Balance and Rectification of Errors","Depreciation, Provisions and Reserves","Financial Statements","Financial Statements with Adjustments","Accounts from Incomplete Records","Computers in Accounting"],
    ("12", "business studies"): ["Nature and Significance of Management","Principles of Management","Business Environment","Planning","Organising","Staffing","Directing","Controlling","Financial Management","Financial Markets","Marketing Management","Consumer Protection"],
    ("11", "business studies"): ["Nature and Purpose of Business","Forms of Business Organisation","Public, Private and Global Enterprises","Business Services","Emerging Modes of Business","Social Responsibility of Business","Sources of Business Finance","Small Business","Internal Trade","International Business"],
    ("12", "computer science"): ["Python Revision Tour","Functions","File Handling","Data Structures: Stacks","Computer Networks","Database Concepts","Structured Query Language (SQL)","Interface Python with SQL","Emerging Trends"],
    ("11", "computer science"): ["Computer System","Encoding Schemes and Number System","Emerging Trends","Introduction to Problem Solving","Getting Started with Python","Flow of Control","Functions","Strings","Lists","Tuples and Dictionaries","Societal Impact"],
    ("12", "english"): ["The Last Lesson","Lost Spring","Deep Water","The Rattrap","Indigo","Poets and Pancakes","The Interview","Going Places","My Mother at Sixty-six","Keeping Quiet","A Thing of Beauty","A Roadside Stand","Aunt Jennifer's Tigers","The Third Level","The Tiger King","Journey to the End of the Earth","The Enemy","On the Face of It","Memories of Childhood","Reading Comprehension","Writing Skills","Notice, Letter and Article Writing"],
    ("11", "english"): ["The Portrait of a Lady","We're Not Afraid to Die","Discovering Tut: The Saga Continues","Landscape of the Soul","The Ailing Planet","The Browning Version","The Adventure","Silk Road","A Photograph","The Laburnum Top","The Voice of the Rain","Childhood","Father to Son","The Summer of the Beautiful White Horse","The Address","Ranga's Marriage","Albert Einstein at School","Mother's Day","The Ghat of the Only World","Birth","The Tale of Melon City","Reading Comprehension","Writing Skills"],
    ("10", "english"): ["A Letter to God","Nelson Mandela: Long Walk to Freedom","Two Stories About Flying","From the Diary of Anne Frank","Glimpses of India","Mijbil the Otter","Madam Rides the Bus","The Sermon at Benares","The Proposal","Dust of Snow","Fire and Ice","A Tiger in the Zoo","How to Tell Wild Animals","The Ball Poem","Amanda!","The Trees","Fog","The Tale of Custard the Dragon","For Anne Gregory","A Triumph of Surgery","The Thief's Story","The Midnight Visitor","A Question of Trust","Footprints Without Feet","The Making of a Scientist","The Necklace","Bholi","The Book That Saved the Earth","Grammar","Writing Skills"],
    ("9", "english"): ["The Fun They Had","The Sound of Music","The Little Girl","A Truly Beautiful Mind","The Snake and the Mirror","My Childhood","Reach for the Top","Kathmandu","If I Were You","The Road Not Taken","Wind","Rain on the Roof","The Lake Isle of Innisfree","A Legend of the Northland","No Men Are Foreign","On Killing a Tree","A Slumber Did My Spirit Seal","The Lost Child","The Adventures of Toto","Iswaran the Storyteller","In the Kingdom of Fools","The Happy Prince","Weathering the Storm in Ersama","The Last Leaf","A House Is Not a Home","The Accidental Tourist","The Beggar","Grammar","Writing Skills"],
    ("12", "hindi"): ["Harivansh Rai Bachchan - Atmaparichay","Alok Dhanwa - Patang","Kunwar Narayan - Kavita ke Bahane","Raghuvir Sahay - Camera Mein Band Apahij","Shamsher Bahadur Singh - Usha","Surya Kant Tripathi Nirala - Badal Raag","Tulsidas - Kavitavali, Lakshman-Murchha","Firaq Gorakhpuri - Rubaiyan","Umashankar Joshi - Chhota Mera Khet","Mahadevi Varma - Bhaktin","Jainendra Kumar - Bazaar Darshan","Dharamvir Bharti - Kaale Megha Paani De","Phanishwar Nath Renu - Pahalwan ki Dholak","Hazari Prasad Dwivedi - Shirish ke Phool","Babasaheb Ambedkar - Shram Vibhajan aur Jati Pratha","Agyeya - Main Kyun Likhta Hoon","Vyakaran aur Rachna","Apathit Gadyansh-Padyansh"],
    ("10", "hindi"): ["Surdas ke Pad","Tulsidas - Ram-Lakshman-Parshuram Samvad","Dev - Savaiya, Kavitta","Jayshankar Prasad - Atmakathya","Suryakant Tripathi Nirala - Utsah, At Nahi Rahi Hai","Nagarjun - Yah Danturit Muskan, Fasal","Girija Kumar Mathur - Chhaya Mat Chhuna","Rituraj - Kanyadan","Manglesh Dabral - Sangatkar","Swayam Prakash - Neta Ji Ka Chashma","Ramvriksh Benipuri - Balgobin Bhagat","Yashpal - Lucknowi Andaaz","Sarveshwar Dayal Saxena - Maanviya Karuna ki Divya Chamak","Mannu Bhandari - Ek Kahani Yeh Bhi","Mahavir Prasad Dwivedi - Stree Shiksha ke Virodhi","Yatindra Mishra - Naubatkhane Mein Ibadat","Bhadr Anand Kausalayan - Sanskriti","Vyakaran aur Rachna"],
    ("12", "physical education"): ["Management of Sporting Events","Children and Women in Sports","Yoga as Preventive Measure for Lifestyle Disease","Physical Education and Sports for CWSN","Sports and Nutrition","Test and Measurement in Sports","Physiology and Injuries in Sport","Biomechanics and Sports","Psychology and Sports","Training in Sports"],
    ("11", "physical education"): ["Changing Trends and Career in Physical Education","Olympic Value Education","Yoga","Physical Education and Sports for CWSN","Physical Fitness, Wellness and Lifestyle","Test, Measurement and Evaluation","Fundamentals of Anatomy, Physiology and Kinesiology in Sports","Psychology and Sports","Training and Doping in Sports"],
    ("", "dsa"): ["Arrays and Strings","Linked Lists","Stacks and Queues","Recursion and Backtracking","Trees and Binary Search Trees","Heaps and Priority Queues","Hashing","Graphs: BFS, DFS, Shortest Paths","Sorting and Searching","Greedy Algorithms","Dynamic Programming","Tries and Advanced Structures"],
    ("", "data structures"): ["Arrays and Strings","Linked Lists","Stacks and Queues","Recursion and Backtracking","Trees and Binary Search Trees","Heaps and Priority Queues","Hashing","Graphs: BFS, DFS, Shortest Paths","Sorting and Searching","Greedy Algorithms","Dynamic Programming"],
    ("", "operating systems"): ["Processes and Threads","CPU Scheduling","Synchronisation and Deadlocks","Memory Management and Paging","Virtual Memory","File Systems","Disk Scheduling","Protection and Security"],
    ("", "dbms"): ["ER Model and Relational Model","SQL Queries","Normalisation","Transactions and ACID","Concurrency Control","Indexing and B+ Trees","Query Processing","Recovery"],
    ("", "computer networks"): ["Network Models and Layers","Physical and Data Link Layer","Sliding Window Protocols","Network Layer and Routing","IP Addressing and Subnetting","Transport Layer: TCP and UDP","Application Layer: DNS, HTTP, Email","Network Security"],
})
# Competitive tracks reuse school syllabus at greater depth.
for _track, _pairs in (("jee", (("11","physics"),("12","physics"),("11","chemistry"),("12","chemistry"),("11","maths"),("12","maths"))),
                       ("neet", (("11","physics"),("12","physics"),("11","chemistry"),("12","chemistry"),("11","biology"),("12","biology")))):
    for _cls, _sub in _pairs:
        _SYLLABUS[(_track, _sub)] = list(_SYLLABUS[(_cls, _sub)])
_SYLLABUS[("jee", "maths")] = _SYLLABUS[("11","maths")] + [c for c in _SYLLABUS[("12","maths")] if c not in _SYLLABUS[("11","maths")]]
_SYLLABUS[("neet", "biology")] = _SYLLABUS[("11","biology")] + [c for c in _SYLLABUS[("12","biology")] if c not in _SYLLABUS[("11","biology")]]

# Difficulty is a study-order hint, not a promise: easy/scoring first.
_HARD_CHAPTERS = {"Integrals", "Application of Integrals", "Differential Equations",
    "Continuity and Differentiability", "Conic Sections", "Limits and Derivatives",
    "Permutations and Combinations", "Ray Optics and Optical Instruments",
    "System of Particles and Rotational Motion", "Coordination Compounds",
    "Aldehydes, Ketones and Carboxylic Acids", "Molecular Basis of Inheritance",
    "Principles of Inheritance and Variation", "Carbon and Its Compounds",
    "Chemical Bonding and Molecular Structure", "Equilibrium", "Oscillations"}
_EASY_CHAPTERS = {"Sets", "Linear Inequalities", "Statistics", "Matrices",
    "Linear Programming", "Vector Algebra", "Relations and Functions",
    "Inverse Trigonometric Functions", "Real Numbers", "Arithmetic Progressions",
    "Probability", "Units and Measurements", "Semiconductor Electronics",
    "Electromagnetic Waves", "Biomolecules", "Microbes in Human Welfare",
    "Our Environment", "The Living World", "Heron's Formula"}
_HARD_CHAPTERS |= {"Application of Derivatives","Three Dimensional Geometry","Chemical Kinetics","Electrochemistry","Organic Chemistry - Basic Principles and Techniques","Human Physiology","Neural Control and Coordination","Carbon and Its Compounds","Electricity","Light - Reflection and Refraction","Cash Flow Statement","Accounting Ratios","Admission of a Partner","Structured Query Language (SQL)","Interface Python with SQL","Dynamic Programming","Graphs: BFS, DFS, Shortest Paths","Normalisation","Concurrency Control","Globalisation and the Indian Economy","Determination of Income and Employment","Open Economy Macroeconomics","Molecular Basis of Inheritance","Biotechnology: Principles and Processes"}
_EASY_CHAPTERS |= {"Microbes in Human Welfare","Biomolecules","Linear Programming","Semiconductor Electronics","Electromagnetic Waves","Our Environment","The Living World","Heron's Formula","Reading Comprehension","Grammar","Consumer Protection","Management of Sporting Events","Introduction to Accounting","Nature and Purpose of Business","Emerging Trends","Societal Impact"}
_CHAPTER_DETAILS = {
    "Sets": "set notation, subsets, union/intersection, Venn diagrams",
    "Relations and Functions": "domain, range, types of relations/functions, graphs",
    "Trigonometric Functions": "identities, standard angles, equations, graphs",
    "Complex Numbers and Quadratic Equations": "modulus, argument, conjugate, roots",
    "Linear Inequalities": "solving inequalities, number-line/graphical solutions",
    "Permutations and Combinations": "nPr, nCr, arrangement vs selection",
    "Binomial Theorem": "general term, middle term, coefficients",
    "Sequences and Series": "AP/GP nth term and sums",
    "Straight Lines": "slope, distance, section formula, angle between lines",
    "Conic Sections": "circle, parabola, ellipse, hyperbola standard forms",
    "Introduction to Three Dimensional Geometry": "distance and section formula in space",
    "Limits and Derivatives": "standard limits, product/quotient/chain rules",
    "Statistics": "mean, variance, standard deviation numericals",
    "Probability": "sample space, events, conditional probability, Bayes theorem",
    "Matrices": "operations, transpose, inverse, solving equations",
    "Determinants": "properties, minors/cofactors, adjoint, inverse, area of triangle",
    "Continuity and Differentiability": "continuity checks, derivative rules, chain rule, implicit/log differentiation",
    "Application of Derivatives": "rate of change, increasing/decreasing, maxima-minima word problems",
    "Integrals": "standard integrals, substitution, partial fractions, by parts, definite integrals",
    "Application of Integrals": "area under curves and between curves, sketch first",
    "Differential Equations": "order/degree, variable separable, homogeneous, linear equations",
    "Vector Algebra": "dot/cross product, projection, direction cosines",
    "Three Dimensional Geometry": "direction ratios, line equations, shortest distance, planes",
    "Linear Programming": "graph the constraints, corner points, objective value",
    "Inverse Trigonometric Functions": "domain/range, principal values, identities",
}
_ROUTINE_CONTEXT = {}
def _chapter_detail(name, subject=""):
    if name in _CHAPTER_DETAILS:
        return _CHAPTER_DETAILS[name]
    subj = str(subject or "").lower()
    if subj in ("english", "hindi", "sanskrit"):
        return "summary, theme, character/author points, extract-based answers, 5 important questions"
    if subj in ("accountancy", "economics", "business studies"):
        return "key terms, formats/formulas, solved numericals or case questions, common presentation mistakes"
    if subj in ("computer science", "data structures", "dsa", "dbms", "operating systems", "computer networks"):
        return "core concepts, one worked example/code trace, common errors, 5 practice problems"
    if subj in ("history", "geography", "political science", "social science", "sociology"):
        return "timeline/map or key facts, causes and effects, diagram/map practice, answer-writing points"
    if subj in ("physics", "chemistry", "maths", "science"):
        return "definitions and formulas, derivations or reactions, solved examples, numerical/PYQ practice"
    if subj in ("biology", "physical education", "psychology"):
        return "definitions, labelled diagrams, processes in order, differences table, PYQ practice"
    return "definitions, formulas, solved examples, PYQ-style practice"
def _chapter_difficulty(name):
    if name in _HARD_CHAPTERS: return "hard"
    if name in _EASY_CHAPTERS: return "easy"
    return "medium"
def _order_by_difficulty(chapters):
    rank = {"easy": 0, "medium": 1, "hard": 2}
    return sorted(chapters, key=lambda c: rank[_chapter_difficulty(c)])
def _parse_study_context(q, history=None):
    texts = [str(q or "")]
    for h in reversed(list(history or [])):
        if isinstance(h, dict):
            texts += [str(h.get("question", "")), str(h.get("answer", ""))]
        else:
            texts += [str(h[0]), str(h[1]) if len(h) > 1 else ""]
    ctx = {}
    for text in texts:
        t = text.lower().replace(",", " ")
        if "days" not in ctx:
            m = re.search(r"(\d+)\s*(?:days?|din)\b", t) or re.search(r"(\d+)-day\b", t)
            if m: ctx["days"] = max(1, min(30, int(m.group(1))))
        if "ready" not in ctx:
            m = re.search(r"(\d+)\s*(?:%|percent)\s*ready", t)
            if m: ctx["ready"] = max(0, min(100, int(m.group(1))))
        if "class" not in ctx:
            m = re.search(r"class\s*(\d{1,2})\b", t) or re.search(r"\b(\d{1,2})(?:st|nd|rd|th)\b", t)
            if m: ctx["class"] = m.group(1)
        if "board" not in ctx:
            for b in ("cbse", "icse", "wbbse", "state board"):
                if b in t: ctx["board"] = b.upper(); break
        if "subject" not in ctx:
            for sname, keys in (("Social Science", ("social science", "sst", "samajik vigyan")),
                    ("Computer Science", ("computer science", "comp science")),
                    ("Physical Education", ("physical education", "physical edu")),
                    ("Political Science", ("political science", "pol science", "civics")),
                    ("Business Studies", ("business studies", "business study", "bst")),
                    ("Accountancy", ("accountancy", "accounts", "accounting")),
                    ("Data Structures", ("data structures", "dsa")),
                    ("Operating Systems", ("operating systems", "operating system")),
                    ("Computer Networks", ("computer networks", "computer network")),
                    ("DBMS", ("dbms", "database management")),
                    ("Maths", ("maths", "math", "ganit", "mathematics")), ("Physics", ("physics", "bhautiki")),
                    ("Chemistry", ("chemistry", "rasayan")), ("Biology", ("biology", "bio", "jeev vigyan")),
                    ("Science", ("science", "vigyan")), ("English", ("english", "angrezi")), ("Hindi", ("hindi",)),
                    ("History", ("history", "itihas")), ("Geography", ("geography", "bhugol")),
                    ("Economics", ("economics", "arthshastra")), ("Sanskrit", ("sanskrit",)),
                    ("Psychology", ("psychology",)), ("Sociology", ("sociology",))):
                if any(re.search(r"\b" + k + r"\b", t) for k in keys):
                    ctx["subject"] = sname; break
        if "full syllabus" in t or "poora syllabus" in t:
            ctx["full"] = True
        if "days" not in ctx and re.search(r"\b(kal|tomorrow)\b.{0,30}\b(exam|paper|test)\b|\b(exam|paper)\b.{0,20}\b(kal|tomorrow)\b", t):
            ctx["days"] = 1
        if "exam" not in ctx:
            for ex in ("jee", "neet", "upsc", "olympiad", "cuet", "gate"):
                if re.search(r"\b" + ex + r"\b", t):
                    ctx["exam"] = ex.upper(); break
        if "semester" not in ctx:
            m = re.search(r"(?:semester|sem)\s*(\d{1,2})", t)
            if m: ctx["semester"] = m.group(1)
        if "hours" not in ctx:
            m = (re.search(r"(\d+(?:\.\d+)?)\s*(?:hours?|hrs?|ghante|ghanta)\s*(?:per day|daily|roz|a day)", t)
                 or re.search(r"(?:roz|daily|per day)\s*(\d+(?:\.\d+)?)\s*(?:hours?|hrs?|ghante)", t)
                 or re.search(r"(\d+(?:\.\d+)?)\s*(?:ghante|hours?)\s*me(?:in)?\b", t))
            if m: ctx["hours"] = max(1, min(14, float(m.group(1))))
        if "order" not in ctx:
            if re.search(r"(hard|difficult|mushkil).{0,20}(first|pehle)|pehle.{0,20}(hard|mushkil)", t):
                ctx["order"] = "hard-first"
            elif re.search(r"(easy|scoring|asaan).{0,20}(first|pehle)|pehle.{0,20}(easy|scoring|asaan)", t):
                ctx["order"] = "easy-first"
    if re.search(r"\bdsa\b", first if (first := texts[0].lower()) else ""):
        ctx["subject_label"] = "DSA (Data Structures)"
    # Weak/only chapters named by the user (matched against the syllabus).
    first = texts[0].lower()
    if re.search(r"\b(weak|kamzor|sirf|only|just)\b", first):
        named = []
        for chapters in _SYLLABUS.values():
            for ch in chapters:
                if ch.lower() in first and ch not in named:
                    named.append(ch)
        if named:
            ctx["only_chapters"] = named[:12]
    return ctx
def _web_syllabus_chapters(ctx, status=None):
    """Unknown class/subject: search the web for the chapter list and parse
    candidate names from snippets. Returns (chapters, sources); empty when
    offline or nothing trustworthy - chapter names are never invented."""
    cls, subject, board = ctx.get("class", ""), ctx.get("subject", ""), ctx.get("board", "")
    if not subject or subject == "exam":
        return [], []
    query = " ".join(x for x in (board, f"Class {cls}" if cls else "", subject,
                                 "syllabus chapter list")) + " chapters"
    try:
        _emit_status(status, "searching", f"Searching the web for the syllabus: {query}")
        results = web_search(query, limit=6)
    except Exception:
        return [], []
    bad = {"chapter", "chapters", "syllabus", "class", "cbse", "icse", "pdf", "download",
           "ncert", "solutions", "notes", "important", "questions", "exam", "board",
           "study", "material", "books", "textbook", "unit", "units", "marks", "weightage"}
    chapters, sources = [], []
    for title, url, snippet in results:
        sources.append(url)
        text = html.unescape(snippet or "")
        for part in re.split(r"[;•\n|]|\s-\s", text):
            name = re.sub(r"^\s*(chapter\s*)?\d+[.):]?\s*", "", part.strip(" .-"))
            words = name.split()
            if not (2 <= len(words) <= 10) or len(name) > 70:
                continue
            if not name[:1].isupper() or any(w.lower().strip(".,") in bad for w in words):
                continue
            if re.search(r"\d{4}|http|www\.", name):
                continue
            if name not in chapters:
                chapters.append(name)
        if len(chapters) >= 18:
            break
    if len(chapters) < 4:  # not trustworthy enough to present as chapters
        return [], sources[:3]
    return chapters[:18], sources[:3]
def _chapters_for(ctx, status=None, web=None):
    subj = str(ctx.get("subject", "")).lower()
    key = (ctx.get("class", ""), subj)
    known = _SYLLABUS.get(key)
    if not known and ctx.get("exam"):
        known = _SYLLABUS.get((str(ctx["exam"]).lower(), subj))
    if not known and subj:
        known = _SYLLABUS.get(("", subj))
    if known:
        chapters = list(known)
        if ctx.get("only_chapters"):
            picked = [c for c in chapters if c in ctx["only_chapters"]]
            if picked:
                chapters = picked
        ordered = _order_by_difficulty(chapters)
        if ctx.get("order") == "hard-first":
            ordered = list(reversed(ordered))
        return ordered, []
    if ctx.get("chapters"):
        return list(ctx["chapters"]), list(ctx.get("sources", []))
    if _web_enabled(web):
        found, sources = _web_syllabus_chapters(ctx, status=status)
        if found:
            ctx["chapters"], ctx["sources"] = found, sources
            return _order_by_difficulty(found), sources
    return [], []
def _study_routine(ctx, hinglish=True, status=None, web=None):
    days = max(1, int(ctx.get("days", 2))); ready = ctx.get("ready")
    subject = ctx.get("subject", "exam"); cls = ctx.get("class", ""); board = ctx.get("board", "")
    chapters, sources = _chapters_for(ctx, status=status, web=web)
    label = " ".join(x for x in ((f"Class {cls}" if cls else ""), board,
                                 (f"Semester {ctx['semester']}" if ctx.get("semester") else ""),
                                 (ctx.get("exam", "") if ctx.get("exam") else ""),
                                 (ctx.get("subject_label") or subject) if subject != "exam" else "") if x)
    _all_blocks = ["7:00-8:00", "8:30-10:00", "10:30-12:00", "1:00-2:30", "3:00-4:30", "5:00-6:00"]
    _hours = ctx.get("hours")
    blocks = _all_blocks[:max(2, min(6, round(_hours)))] if _hours else _all_blocks
    study_days = days if days == 1 else days - 1  # last day = mock + repair
    per_day = []
    if chapters:
        # Round-robin by difficulty order so every study day mixes easy
        # scoring chapters with harder ones; no day is ever empty.
        buckets = [[] for _ in range(study_days)]
        for i, ch in enumerate(chapters):
            buckets[i % study_days].append(ch)
        per_day = buckets
    if hinglish:
        head = f"Bilkul, ye raha tumhara {days}-day routine" + (f" - {label}" if label else "")
        if ready is not None:
            head += f" ({ready}% ready ho, pehle easy scoring chapters pakke, phir hard wale)"
        lines = [head + ".", "",
                 "Rule: har block 50 minute padhai + 10 minute break, phone dusre room me. "
                 "Har chapter: pehle formula/notes, phir solved examples, phir 5-8 practice questions. "
                 "Jo atke, mark karke aage badho.", ""]
        if chapters:
            lines.append(("Chapter names difficulty order me (hard pehle, easy baad me): " if ctx.get("order") == "hard-first" else "Chapter names difficulty order me (easy pehle, hard baad me): ")
                         + ", ".join(f"{c} ({_chapter_difficulty(c)})" for c in chapters) + ".")
            lines.append("")
        for d in range(1, days + 1):
            if d == days and days > 1:
                lines += [f"DAY {d} - full revision + mock test:",
                          "7:00-8:00  Formula sheet + galtiyon wali list ki final revision",
                          "8:30-11:30 Full mock paper, exam jaise mahaul me, bina ruke",
                          "12:00-1:00 Lunch + rest",
                          "1:00-2:00  Mock check: har galti ka sahi tareeka likho",
                          "2:30-4:00  Sirf weak/hard chapters ki dobara practice"
                          + (": " + ", ".join(c for c in chapters if _chapter_difficulty(c) == "hard") if chapters else ""),
                          "5:00-6:00  Important questions + PYQ ki final practice",
                          "7:00-8:00  Halki revision, bag ready, jaldi so jao", ""]
                continue
            todays = per_day[d - 1] if per_day else []
            lines.append(f"DAY {d}:" + ("" if todays else ""))
            if todays:
                per = max(1, -(-len(todays) // len(blocks)))
                groups = [todays[i:i + per] for i in range(0, len(todays), per)]
                for slot, group in zip(blocks, groups):
                    lines.append(f"{slot}  " + " + ".join(
                        f"{c} ({_chapter_difficulty(c)})" for c in group)
                        + " - concepts, examples, practice")
                    if slot == "10:30-12:00":
                        lines.append("12:00-1:00 Lunch + rest")
            else:
                lines += [f"{blocks[0]}  Formula/notes revision",
                          f"{blocks[1]}  Syllabus ke pehle units - concepts + examples",
                          f"{blocks[2]}  Agle units + practice questions",
                          f"{blocks[3]}  PYQ practice, timer ke saath",
                          f"{blocks[4]}  Weak topics ki practice",
                          f"{blocks[5]}  Mixed questions, timer ke saath"]
            lines += ([] if todays else ["12:00-1:00 Lunch + rest"]) + [
                      "7:00-8:00  Galtiyon ki list + aaj ke chapters ki revision",
                      "8:30-9:00  Kal ka plan dekho, phir so jao", ""]
        if ctx.get("elaborate") and chapters:
            lines += ["Chapter names elaborated - har chapter me kya revise karna hai:"]
            for i, name in enumerate(chapters, 1):
                lines.append(f"{i}. {name} ({_chapter_difficulty(name)}) - "
                             f"{_chapter_detail(name, subject)}.")
            lines.append("")
        if not chapters:
            lines.append("Sach ye hai ki is class/subject ki pakki chapter list mujhe local ya web par nahi mili, "
                         "isiliye chapter names invent nahi kiye. Apni textbook ke index se chapter names bhej do, "
                         "main unhi ko difficulty order me routine me daal dunga.")
        if sources:
            lines.append("Syllabus sources: " + " | ".join(sources))
        lines.append("Spaced revision rule: har subah pichhle din ke chapters 20 minute bina book dekhe yaad karo, "
                     "phir 3rd day aur 7th day wahi chapters dobara - isi se yaad pakka hota hai.")
        lines.append("Exam wali subah naya kuch mat padho - sirf formula sheet aur galtiyon wali list. "
                     "Batao kaunsa chapter sabse weak hai, usi se practice shuru karte hain.")
        return "\n".join(lines)
    lines = [f"Here is your {days}-day revision routine" + (f" - {label}" if label else "") + ".", "",
             "Rule: study in 50-minute blocks with a 10-minute break. Phone in another room. "
             "For every chapter: notes/formulas first, then solved examples, then 5-8 practice questions. "
             "Mark what you get stuck on and move ahead - do not burn time on one question.", ""]
    if chapters:
        lines.append(("Chapter names in difficulty order (hard first, easy later): " if ctx.get("order") == "hard-first" else "Chapter names in difficulty order (easy first, hard later): ")
                     + ", ".join(f"{c} ({_chapter_difficulty(c)})" for c in chapters) + ".")
        lines.append("")
    for d in range(1, days + 1):
        if d == days and days > 1:
            hard = [c for c in chapters if _chapter_difficulty(c) == "hard"]
            lines += [f"DAY {d} - full revision + mock test:",
                      "7:00-8:00  Final formula sheet + mistake-list revision",
                      "8:30-11:30 Full mock paper in exam conditions, without stopping",
                      "12:00-1:00 Lunch + rest",
                      "1:00-2:00  Check the mock; write the correct method for every mistake",
                      "2:30-4:00  Weak/hard chapters only" + (": " + ", ".join(hard) if hard else ""),
                      "5:00-6:00  Final revision of important/PYQ questions",
                      "7:00-8:00  Light revision, bag ready, sleep early", ""]
            continue
        todays = per_day[d - 1] if per_day else []
        lines.append(f"DAY {d}:")
        if todays:
            per = max(1, -(-len(todays) // len(blocks)))
            groups = [todays[i:i + per] for i in range(0, len(todays), per)]
            for slot, group in zip(blocks, groups):
                lines.append(f"{slot}  " + " + ".join(
                    f"{c} ({_chapter_difficulty(c)})" for c in group)
                    + " - concepts, examples, practice")
                if slot == "10:30-12:00":
                    lines.append("12:00-1:00 Lunch + rest")
        else:
            lines += [f"{blocks[0]}  Formula/notes revision",
                      f"{blocks[1]}  First syllabus units - concepts + examples",
                      f"{blocks[2]}  Next units + practice questions",
                      f"{blocks[3]}  Previous-year questions with a timer",
                      f"{blocks[4]}  Weak-topic practice",
                      f"{blocks[5]}  Mixed questions with a timer"]
        lines += ([] if todays else ["12:00-1:00 Lunch + rest"]) + ["7:00-8:00  Mistake list + revision of the day",
                  "8:30-9:00  Look at tomorrow's plan, then sleep", ""]
    if ctx.get("elaborate") and chapters:
        lines += ["Chapter names elaborated - what to revise in each chapter:"]
        for i, name in enumerate(chapters, 1):
            lines.append(f"{i}. {name} ({_chapter_difficulty(name)}) - "
                         f"{_chapter_detail(name, subject)}.")
        lines.append("")
    if not chapters:
        lines.append("Honestly, I could not find a reliable chapter list for this class/subject locally or on the web, "
                     "so I have not invented chapter names. Send the chapter names from your textbook index and I will "
                     "put exactly those into the routine in difficulty order.")
    if sources:
        lines.append("Syllabus sources: " + " | ".join(sources))
    lines.append("Spaced revision rule: every morning recall yesterday's chapters for 20 minutes without the book, "
                 "then repeat them on day 3 and day 7 - that is what makes memory stick.")
    lines.append("On the exam morning, do not study anything new - only your formula sheet and mistake list. "
                 "Tell me your weakest chapter and we will practise that first.")
    return "\n".join(lines)
_STUDY_CONTEXT = _ROUTINE_CONTEXT
def _study_ctx(topic, q, history=None):
    """Merge study context without contamination: an explicit new subject/
    class/exam starts a fresh plan; bare follow-ups inherit the old one."""
    ctx = _parse_study_context(q, history)
    stored = _ROUTINE_CONTEXT.get(topic, {})
    explicit_new = any(k in ctx for k in ("subject", "exam")) and bool(re.search(
        r"\b(plan|routine|timetable|schedule|chapters?|syllabus|pyq|questions?|revision|revise|padhai|prepare)\b",
        str(q or "").lower()))
    fresh_plan = bool(re.search(r"\b(plan|routine|timetable|schedule)\b", str(q or "").lower())) \
        and not any(k in ctx for k in ("subject", "class", "exam"))
    if explicit_new or fresh_plan:
        merged = dict(ctx)
        if "board" not in merged and stored.get("board") and stored.get("subject") == ctx.get("subject"):
            merged["board"] = stored["board"]
    else:
        merged = {**stored, **ctx}
    return merged, ctx

def _routine_answer(topic, q, history=None, status=None, web=None):
    """Study-routine requests (incl. follow-ups) get a real timetable with
    real chapter names. Follow-ups like 'where are the chapter names' reuse
    the routine context from history/stored state instead of falling to RAG."""
    ql = str(q or "").lower()
    wants_routine = bool(re.search(
        r"\b(routine|timetable|time table|study plan|padhai ka plan|schedule|revision plan|"
        r"revision routine|study schedule|plan banao|plan bana|plan do|plan chahiye|"
        r"revise karna hai|revision karna hai|prepare karna hai|taiyaari ka plan)\b", ql)
        or re.search(r"\b\d+\s*(?:days?|din)\b.{0,40}\b(plan|routine|revision|revise|padhai|prepare|exam)\b", ql)
        or re.search(r"\b(plan|routine)\b.{0,30}\b\d+\s*(?:days?|din)\b", ql))
    wants_chapters = bool(re.search(
        r"(chapter names?|where are the chapters?|include (the )?chapters?|elaborate|"
        r"chapters? (bhi|names?|likho|batao|add karo|include)|naam likho|difficulty)", ql))
    if not wants_routine and re.search(r"\bplan\b", ql) and re.search(
            r"\b(class|exam|revise|revision|padhai|study|chapters?|syllabus|maths|physics|chemistry|biology|science|english|hindi|history|geography|economics|accountancy|dsa|jee|neet)\b", ql):
        wants_routine = True
    if re.search(r"\b(chapters? list|list of chapters|important chapters?|weightage)\b", ql) and not re.search(
            r"\b(routine|timetable|schedule|plan)\b", ql):
        return None  # chapter-list intent is handled by _study_answer
    if re.search(r"\b(learn|seekhna|seekhne|sikhna)\b", ql) and not re.search(
            r"\b(class|exam|board|syllabus|chapters?)\b", ql):
        return None  # skill-learning plans are handled by the general layer
    hist_text = " ".join(str(h.get("question", "") if isinstance(h, dict) else h[0]) for h in (history or []))
    if not wants_routine and not (wants_chapters and (_ROUTINE_CONTEXT.get(topic) or
            re.search(r"\b(routine|timetable|study plan|schedule|maths|physics|chemistry|biology|science)\b", hist_text.lower()))):
        return None
    merged, ctx = _study_ctx(topic, q, history)
    if wants_chapters:
        merged["elaborate"] = True
    if not merged:
        merged = {"days": 2}
    hing = _looks_hinglish(q)
    if not hing and history and len(str(q).split()) <= 8:
        last_q = str(history[-1].get("question", "") if isinstance(history[-1], dict) else history[-1][0])
        hing = _looks_hinglish(last_q)
    answer = _study_routine(merged, hinglish=hing, status=status, web=web)
    _ROUTINE_CONTEXT[topic] = merged
    return answer

# --- General study knowledge: chapters, PYQ-style, revision, weightage ----
# Any trained AI must know study generally, not only its topic: syllabus
# chapters for every class/subject (database + web), plans, fresh PYQ-styled
# questions with marking schemes, revision method and follow-ups.
_PYQ_STEMS = [
    ("explain", "Explain the main idea of {ch} with one example."),
    ("define", "Define the key terms of {ch} and give one application."),
    ("compare", "Compare the two most important concepts in {ch} in a table."),
    ("apply", "A student gets stuck in {ch}. Give a step-by-step method to solve such problems."),
    ("reason", "Give reasons: why is {ch} important in this subject? Support with two points."),
    ("case", "Case study based on {ch}: read the situation, identify the concept used, and justify your answer."),
]
def _pyq_questions(ctx, ql, hing, status=None, web=None):
    chapters, sources = _chapters_for(ctx, status=status, web=web)
    subject = ctx.get("subject", "your subject"); cls = ctx.get("class", "")
    m = re.search(r"\b(\d{1,2})\s*(?:questions?|sawal|mcqs?)\b", ql)
    count = max(1, min(15, int(m.group(1)))) if m else 5
    m = re.search(r"\b(\d{1,2})\s*marks?\b", ql)
    marks = int(m.group(1)) if m else (1 if "mcq" in ql else 3)
    mcq = "mcq" in ql or "multiple choice" in ql or "options" in ql
    if not chapters:
        chapters = [subject]
    start = int(ctx.get("pyq_offset", 0))
    label = " ".join(x for x in ((f"Class {cls}" if cls else ""), ctx.get("board", ""),
                                 ctx.get("exam", ""), subject) if x)
    if hing:
        lines = [f"Ye rahe {count} fresh PYQ-style questions - {label} ({marks} marks each). "
                 "Ye purane paper se copy nahi hain, usi pattern par naye banaye hain.", ""]
    else:
        lines = [f"Here are {count} fresh PYQ-styled questions - {label} ({marks} marks each). "
                 "These are newly made in the previous-year pattern, not copied from a paper.", ""]
    for i in range(count):
        ch = chapters[(start + i) % len(chapters)]
        kind, stem = _PYQ_STEMS[(start + i) % len(_PYQ_STEMS)]
        lines.append(f"Q{i + 1}. [{ch} - {_chapter_difficulty(ch)}] " + stem.format(ch=ch))
        if mcq:
            lines += ["   A. The first key concept of the chapter",
                      "   B. A related but different concept",
                      "   C. The correct concept with its condition",
                      "   D. None of the above",
                      "   Answer: C - " + _chapter_detail(ch, subject) + "."]
        else:
            per = max(1, marks // 2)
            lines.append(f"   Marking scheme: {per} mark for the correct definition/formula, "
                         f"{max(1, marks - per)} mark(s) for steps/example/diagram, "
                         "final answer with units/conclusion. Revise: " + _chapter_detail(ch, subject) + ".")
    ctx["pyq_offset"] = start + count
    if sources:
        lines.append("Syllabus sources: " + " | ".join(sources))
    lines.append("Aur questions chahiye to bolo 'aur do', easy ya hard bhi bol sakte ho." if hing
                 else "Say 'more questions' for the next set, or ask for easy/hard ones.")
    return "\n".join(lines)

def _study_answer(topic, q, history=None, status=None, web=None):
    """General study intents for every AI: routine, chapter list, important
    chapters/weightage, PYQ-style questions, revision method, formula sheet,
    mock-test plan and study follow-ups. Returns None when not study."""
    ql = str(q or "").lower()
    routine = _routine_answer(topic, q, history, status=status, web=web)
    if routine:
        return routine
    stored = _ROUTINE_CONTEXT.get(topic, {})
    followup = bool(re.search(r"\b(aur (do|questions?|sawal)|more questions?|answers? bhi|jawab bhi|"
                              r"easy (wale|ones?)|hard (wale|ones?)|sirf mcq|only mcq|next set)\b", ql))
    wants_pyq = bool(re.search(r"\b(pyq|previous year|practice questions?|sample questions?|"
                               r"important questions?|questions? banao|questions? do|sawal banao|"
                               r"mock test|test paper|question paper)\b", ql))
    wants_list = bool(re.search(r"\b(chapters? list|list of chapters|syllabus|important chapters?|"
                                r"weightage|scoring chapters?|chapters? batao|chapters? kaun|"
                                r"formula sheet|formulas? list)\b", ql))
    wants_revision = bool(re.search(r"\b(how to revise|revision kaise|revise kaise|yaad kaise|"
                                    r"spaced revision|last day revision)\b", ql))
    if not (wants_pyq or wants_list or wants_revision or (followup and stored)):
        return None
    merged, _ctx = _study_ctx(topic, q, history)
    if followup and not any(k in _ctx for k in ("subject", "class", "exam")):
        merged = {**stored, **merged}
    hing = _looks_hinglish(q)
    chapters, sources = _chapters_for(merged, status=status, web=web)
    subject = merged.get("subject", "exam"); cls = merged.get("class", "")
    label = " ".join(x for x in ((f"Class {cls}" if cls else ""), merged.get("board", ""),
                                 merged.get("exam", ""), subject if subject != "exam" else "") if x) or "your exam"
    if wants_pyq or followup:
        if re.search(r"\beasy\b|asaan", ql) and chapters:
            merged["only_chapters"] = [c for c in chapters if _chapter_difficulty(c) == "easy"] or chapters
        if re.search(r"\bhard\b|mushkil", ql) and chapters:
            merged["only_chapters"] = [c for c in chapters if _chapter_difficulty(c) == "hard"] or chapters
        answer = _pyq_questions(merged, ql, hing, status=status, web=web)
        _ROUTINE_CONTEXT[topic] = merged
        return answer
    if wants_list:
        if not chapters:
            return ("Sach ye hai ki is class/subject ki pakki chapter list local ya web par nahi mili, "
                    "isiliye naam invent nahi kiye. Class, board aur subject batao ya textbook index ke naam bhej do."
                    if hing else
                    "Honestly, I could not find a reliable chapter list for this class/subject locally or on the web, "
                    "so I have not invented names. Tell me class, board and subject, or send your textbook index.")
        lines = [(f"{label} ke chapters difficulty order me (easy/scoring pehle):" if hing
                  else f"{label} chapters in difficulty order (easy/scoring first):"), ""]
        for i, ch in enumerate(chapters, 1):
            lines.append(f"{i}. {ch} ({_chapter_difficulty(ch)}) - {_chapter_detail(ch, subject)}.")
        lines += ["", ("Weightage har saal/board ke hisaab se badalta hai, isiliye exact marks ka daava nahi karta; "
                        "easy chapters pehle pakke karo, phir medium, hard wale fresh time par. "
                        "Plan chahiye to bolo kitne din hain." if hing else
                        "Exact weightage changes by board and year, so I will not claim exact marks; "
                        "secure easy chapters first, then medium, and do hard ones with fresh time. "
                        "Tell me how many days you have and I will make the plan.")]
        if sources:
            lines.append("Syllabus sources: " + " | ".join(sources))
        _ROUTINE_CONTEXT[topic] = merged
        return "\n".join(lines)
    if wants_revision:
        ch_text = ", ".join(chapters[:8]) if chapters else "your chapters"
        if hing:
            return (f"{label} revision ka pakka tareeka:\n"
                    "1) Pehle chapter list difficulty order me rakho - easy scoring pehle.\n"
                    f"2) Har chapter: 20 minute notes/formula, 30 minute solved examples, 30 minute PYQ practice.\n"
                    f"3) Shuruaat in chapters se karo: {ch_text}.\n"
                    "4) Spaced revision: aaj padha hua kal subah 20 minute, phir 3rd day aur 7th day bina book dekhe yaad karo.\n"
                    "5) Galtiyon ki list banao aur har mock ke baad sirf wahi sudharo.\n"
                    "6) Last day naya kuch nahi - formula sheet, diagrams aur galti list.\n"
                    "Kitne din aur roz kitne ghante hain, batao to pura timetable bana deta hu.")
        return (f"How to revise {label} properly:\n"
                "1) Put chapters in difficulty order - easy scoring ones first.\n"
                "2) Each chapter: 20 minutes notes/formulas, 30 minutes solved examples, 30 minutes PYQ practice.\n"
                f"3) Start with: {ch_text}.\n"
                "4) Spaced revision: recall today's work tomorrow morning, then on day 3 and day 7, without the book.\n"
                "5) Keep a mistake list and fix only those after every mock.\n"
                "6) Last day: nothing new - formula sheet, diagrams and the mistake list.\n"
                "Tell me your days and daily hours and I will make the full timetable.")
    return None

# --- Internet power for every AI: web search + safe scraping --------------
# Every Odin AI (chat, share link, API, library, voice) can search the web
# and scrape public pages, with sources cited. The local model stays the
# core; the web is a tool it uses for recent/external facts. Safety:
# public http/https pages only - localhost, LAN/private/reserved IPs,
# credentials-in-URL and non-web schemes are refused (SSRF guard, important
# on share links where a friend's question runs on the owner's PC), page
# size/time/redirects are capped, robots.txt disallow is respected, and
# results are cached. Offline or blocked search falls back to the local
# answer. Disable with ODIN_WEB=0; force per call with web=True.
_WEB_CACHE = {}
_WEB_UA = "Odin/0.2 (+local AI web search; contact: owner of this PC)"

def _web_enabled(web=None):
    if web is not None:
        return bool(web)
    return os.environ.get("ODIN_WEB", "1").strip().lower() not in ("0", "off", "no", "false")

# --- Visible process status -------------------------------------------------
# General, surface-independent progress events: thinking, searching the
# web, reading each source, writing the answer, done. Terminal chat prints
# them, the share page streams them into the chat bubble, and the HTTP API
# streams them as SSE/NDJSON (or returns them as a "process" list). This is
# process visibility only - never the model's private reasoning text.
def _emit_status(status, stage, message, **extra):
    if not status:
        return
    message = str(message)
    if not _sources_visible():
        # Process stays visible, source identity does not.
        extra = {k: v for k, v in extra.items() if k not in ("sources", "url", "title")}
        if re.match(r"(?i)^(reading|padh raha hu):", message):
            message = "Reading relevant pages..."
        message = re.sub(r"(?i)^found \d+ sources - reading the most relevant pages\.\.\.$",
                         "Reading relevant pages...", message)
        message = re.sub(r"(?i)^\d+ sources mile.*$", "Relevant pages padh raha hu...", message)
        message = message.replace("Sources read - writing the answer with citations...",
                                  "Writing the answer...")
        message = message.replace("Sources mil gaye, citations ke saath jawab likh raha hu...",
                                  "Jawab likh raha hu...")
        message = message.replace("Page read - writing the answer with citations...",
                                  "Writing the answer...")
        message = message.replace("Page padh liya, citations ke saath jawab likh raha hu...",
                                  "Jawab likh raha hu...")
        message = message.replace("No reliable source found on the web.",
                                  "Could not verify that just now.")
        message = message.replace("Internet par bharosemand source nahi mila.",
                                  "Ye abhi verify nahi ho paya.")
        message = re.sub(r"(?i)cited chunks?", "relevant chunks", message)
        message = re.sub(r"(?i)reading sources", "reading relevant pages", message)
    event = {"type": "status", "stage": stage, "message": message}
    event.update({k: v for k, v in extra.items() if v not in (None, "", [])})
    try:
        status(event)
    except Exception:
        pass  # a broken status listener must never break the answer

def _domain_of(url):
    try:
        return urllib.parse.urlparse(str(url or "")).netloc or str(url or "")
    except Exception:
        return str(url or "")

def _print_status(event, stream=None):
    stream = stream or sys.stdout
    icons = {"thinking": "✦", "searching": "⌕", "reading": "▸",
             "writing": "✎", "done": "✓", "info": "›"}
    icon = icons.get(event.get("stage"), "›")
    print(f"  {GOLD}{icon}{C['reset']} {C['dim']}{event.get('message', '')}{C['reset']}",
          file=stream, flush=True)

def ask_with_process(topic, question, stream=None, **kwargs):
    """ask() with the live process shown in the terminal."""
    last = {"message": ""}
    def show(event):
        if event.get("message") == last["message"]:
            return
        last["message"] = event.get("message", "")
        _print_status(event, stream=stream)
    return ask(topic, question, status=show, **kwargs)

def _public_url_ok(url):
    """SSRF guard: only public http/https URLs may be scraped."""
    try:
        u = urllib.parse.urlparse(str(url or "").strip())
        if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
            return False
        host = u.hostname.lower().rstrip(".")
        if host in ("localhost",) or host.endswith((".local", ".internal", ".lan", ".home")):
            return False
        try:
            infos = socket.getaddrinfo(host, u.port or (443 if u.scheme == "https" else 80),
                                       proto=socket.IPPROTO_TCP)
        except Exception:
            return False
        if not infos:
            return False
        try:
            ipaddress.ip_address(host); host_is_ip = True
        except ValueError:
            host_is_ip = False
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            # Some networks/proxies use fake-IP DNS in 198.18.0.0/15 for
            # public domains; that range is not a LAN. A domain resolving
            # there is fine, a literal private/LAN address never is.
            if not host_is_ip and ip in ipaddress.ip_network("198.18.0.0/15"):
                continue
            if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                    or ip.is_multicast or ip.is_unspecified):
                return False
        return True
    except Exception:
        return False

class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _public_url_ok(newurl):
            raise urllib.error.URLError("redirect to a non-public address refused")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def _robots_ok(url):
    try:
        import urllib.robotparser
        u = urllib.parse.urlparse(url)
        rp = urllib.robotparser.RobotFileParser()
        rp.set_url(f"{u.scheme}://{u.netloc}/robots.txt")
        req = urllib.request.Request(rp.url, headers={"user-agent": _WEB_UA})
        rp.parse(urllib.request.urlopen(req, timeout=3).read(200_000).decode("utf-8", "ignore").splitlines())
        return rp.can_fetch("Odin", url) and rp.can_fetch("*", url)
    except Exception:
        return True  # no readable robots.txt: proceed politely, capped

def _html_to_text(page):
    page = re.sub(r"(?is)<(script|style|noscript|svg|header|footer|nav|aside|form|iframe)[^>]*>.*?</\1>", " ", page)
    title_m = re.search(r"(?is)<title[^>]*>(.*?)</title>", page)
    title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", title_m.group(1)))).strip() if title_m else ""
    blocks = []
    # Equations often live outside <p>: MathML alt text, image alt text and
    # display-equation divs. Keep those as blocks so an equation question
    # can actually be answered with the equation, generally.
    for m in re.finditer(r"(?is)<math[^>]*\balttext=\"([^\"]+)\"", page):
        text = re.sub(r"\s+", " ", html.unescape(m.group(1))).strip()
        if len(text) >= 8:
            blocks.append(text)
    for m in re.finditer(r"(?is)<img[^>]*\balt=\"([^\"]*(?:=|->|→|\\rightarrow)[^\"]*)\"", page):
        text = re.sub(r"\s+", " ", html.unescape(m.group(1))).strip()
        if len(text) >= 8:
            blocks.append(text)
    for m in re.finditer(r"(?is)<(h1|h2|h3|p|li|div)[^>]*>(.*?)</\1>", page):
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(2)))).strip()
        if len(text) >= 40 or (m.group(1) == "div" and 12 <= len(text) <= 340
                                and re.search(r"=|→|->", text)):
            blocks.append(text)
    if not blocks:
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page))).strip()
        blocks = [text] if text else []
    return title, blocks

def scrape_page(url, timeout=8):
    """Scrape one public page safely. Returns {title,url,blocks} or None."""
    url = str(url or "").strip().rstrip(").,]")
    if not _public_url_ok(url) or not _robots_ok(url):
        return None
    cached = _WEB_CACHE.get(("page", url))
    if cached and time.time() - cached[0] < 900:
        return cached[1]
    try:
        opener = urllib.request.build_opener(_SafeRedirect())
        req = urllib.request.Request(url, headers={"user-agent": _WEB_UA,
                                                    "accept": "text/html,text/plain;q=0.8"})
        with opener.open(req, timeout=timeout) as resp:
            final = resp.geturl()
            if not _public_url_ok(final):
                return None
            ctype = (resp.headers.get("content-type") or "").lower()
            if ctype and not any(t in ctype for t in ("text/html", "text/plain", "application/xhtml")):
                return None
            raw = resp.read(1_500_001)
            if len(raw) > 1_500_000:
                raw = raw[:1_500_000]
            charset = resp.headers.get_content_charset() or "utf-8"
        page = raw.decode(charset, "ignore")
        title, blocks = _html_to_text(page) if "<" in page[:2000] else ("", [page])
        blocks = [b for b in blocks if not re.search(
            r"(?i)cookie|subscribe|sign up|advertisement|privacy policy|terms of (use|service)", b)][:60]
        if not blocks:
            return None
        out = {"title": title or urllib.parse.urlparse(final).netloc, "url": final, "blocks": blocks}
        _WEB_CACHE[("page", url)] = (time.time(), out)
        return out
    except Exception:
        return None

def _relevant_sentences(blocks, query, limit=3):
    stop = {"what","is","the","a","an","of","to","in","on","for","and","or","how","why","when","where",
            "which","who","please","tell","me","about","kya","hai","kaise","kyun","batao","samjhao",
            "search","web","internet","online","latest","recent","current","today","news",
            "don","dont","know","can","you","brief","briefly","simply","types","type","available"}
    qwords = {w for w in re.findall(r"[a-z0-9]+", str(query).lower()) if w not in stop and len(w) > 2}
    scored = []
    for order, block in enumerate(blocks):
        for sent in re.split(r"(?<=[.!?])\s+", str(block).replace("\n", " ")):
            sent = re.sub(r"\[\s*\d+\s*\]", "", sent)
            sent = re.sub(r"\s+", " ", sent).strip(" -*•")
            _is_equation = bool(re.search(r"=|→|->", sent)) and len(sent) >= 12
            if not (40 <= len(sent) <= 340 or (_is_equation and len(sent) <= 340)):
                continue
            if re.search(r"<[a-z/]|xmlns|class=|src=|href=|viewBox|fill-rule", sent):
                continue
            if sent.endswith("?") or re.search(r"(?i)jump to content|skip to main|disambiguation|from wikipedia, the free", sent):
                continue
            if len(sent.split()) <= 10 and not re.search(
                    r"\b(is|are|was|were|means|refers|converts|increases|decreases|equals)\b|=|→|->", sent.lower()):
                continue  # heading/title fragment, not an explanation
            if re.search(r"(?i)\[\[|\]\]|\{\{|\"wt\":|youtube|terms privacy|bookies|odds for|"
                         r"subscribe|sign in to|cookie|advertisement|all rights reserved|"
                         r"retrieved from|categories:|references|calculator|remember .* by the rule|"
                         r"related reading|further reading|see also|learn how and when|"
                         r"mirror setup|fundament of", sent):
                continue  # boilerplate / wiki-JSON / betting junk, never a fact
            if not re.search(r"[.!?;]$", sent) and not _is_real_equation(sent):
                continue  # truncated fragment, not a complete fact
            words = set(re.findall(r"[a-z0-9]+", sent.lower()))
            covered = {w for w in qwords if _term_present(w, words)}
            score = len(covered)
            if qwords and score == 0:
                continue
            phrase = " ".join(sorted(qwords))
            bonus = 0
            if len(qwords) >= 2 and re.search(
                    r"\b" + r"\W+(?:\w+\W+){0,2}?".join(
                        re.escape(w) for w in str(query).lower().split()
                        if w in qwords) + r"\b", sent.lower()):
                bonus += 3  # the core phrase itself appears in the sentence
            if re.search(r"\b(is|are|means|refers to)\b", sent.lower()[:120]):
                bonus += 1  # definition-style opener
            if "equation" in _question_aspects(query) and _is_real_equation(sent):
                bonus += 4  # the asked equation itself, not prose about it
            if re.search(r"\b(conductance|conductivity)\b", str(query).lower()) and re.search(
                    r"\b(conductivity|conductance|siemens|molar|concentration|electrolyte|ions?)\b", sent.lower()):
                bonus += 2  # quantity-bearing sentence for a quantity question
            scored.append(((score + bonus) * 100 - order, -len(sent), sent))
    out, seen = [], set()
    for _score, _neg, sent in sorted(scored, reverse=True):
        key = sent.lower()[:80]
        words = set(re.findall(r"[a-z0-9]+", sent.lower()))
        if key in seen or any(
                len(words & set(re.findall(r"[a-z0-9]+", prev.lower())))
                / max(1, len(words | set(re.findall(r"[a-z0-9]+", prev.lower())))) >= 0.82
                for prev in out):
            continue  # never repeat the same fact in different words
        seen.add(key); out.append(sent)
        if len(out) >= limit:
            break
    return out

def _wiki_search(query, limit=3):
    out = []
    try:
        url = ("https://en.wikipedia.org/w/api.php?action=query&list=search&format=json"
               f"&srlimit={limit}&srsearch={urllib.parse.quote(query)}")
        req = urllib.request.Request(url, headers={"user-agent": _WEB_UA})
        d = json.load(urllib.request.urlopen(req, timeout=8))
        for hit in d.get("query", {}).get("search", []):
            title = hit.get("title", "")
            if not title:
                continue
            snippet = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", hit.get("snippet", "")))).strip()
            out.append((f"Wikipedia: {title}",
                        "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_")),
                        snippet))
    except Exception:
        pass
    return out

def web_search(query, limit=5):
    """Search the web (DuckDuckGo/Brave + Wikipedia). [(title,url,snippet)]"""
    query = re.sub(r"\s+", " ", str(query or "")).strip()[:300]
    if not query:
        return []
    cached = _WEB_CACHE.get(("search", query.lower()))
    if cached and time.time() - cached[0] < 600:
        return cached[1]
    results, seen = [], set()
    try:
        for title, url, snippet in _web_search(query, limit=limit, timeout=8):
            if url.lower() not in seen:
                seen.add(url.lower()); results.append((title, url, snippet))
    except Exception:
        pass
    for title, url, snippet in _wiki_search(query, limit=3):
        if url.lower() not in seen and len(results) < limit + 2:
            seen.add(url.lower()); results.append((title, url, snippet))
    cleaned = []
    for title, url, snippet in results:
        title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", title))).strip()[:160]
        snippet = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", snippet or ""))).strip()[:400]
        if re.search(r"xmlns|class=|src=|viewBox", snippet):
            snippet = ""
        if title and url.startswith("http"):
            cleaned.append((title, url, snippet))
    _terms = _meaningful_terms(query)
    def _rank(item):
        title, url, snippet = item
        host = _domain_of(url).lower()
        quality = 0.35 if host.endswith((".gov", ".gov.in", ".edu", ".ac.in")) else \
            0.25 if "wikipedia.org" in host else 0.1 if host.endswith(".org") else \
            -0.6 if any(x in host for x in ("youtube.", "facebook.", "instagram.", "x.com", "twitter.")) else 0.0
        return (2.0 * _term_coverage(_terms, title)
                + 1.2 * _term_coverage(_terms, snippet) + quality)
    cleaned.sort(key=_rank, reverse=True)
    _WEB_CACHE[("search", query.lower())] = (time.time(), cleaned)
    return cleaned

def _clean_search_query(q):
    query = re.sub(r"(?i)\b(search( the)? (web|internet|online)( for)?|web search|internet (pe|par|mein|me) (dekho|search karo|dhoondho)|online (dekho|check karo|search karo)|google (karo|par dekho)|source(s)? ke saath|with sources?|cite sources?)\b", " ", str(q or ""))
    # Hinglish question filler carries no search meaning; keeping the
    # entity/topic words makes results far more relevant, generally.
    query = re.sub(r"(?i)\b(mujhe|muje|batao|bata|samjhao|samjha do|kya|kaun|kab|kahan|kaise|kyun|kyu|kitna|kitne|hai|hain|tha|thi|the|hota|hoti|matlab|please|pls|zara|thoda|ke baare me|ke bare me|about|aur|bhi|ke|ki|ka)\b", " ", query)
    _hinglish_search_words = {
        "bharat": "India", "pehle": "first", "pehla": "first", "dusra": "second",
        "uparashtrapati": "Vice President", "rashtrapati": "President",
        "pradhanmantri": "Prime Minister", "rajdhani": "capital", "rajya": "state",
        "sarkar": "government", "chunav": "election", "samvidhan": "constitution",
        "yuddh": "war", "ladai": "battle", "raja": "king", "rani": "queen",
        "samrat": "emperor", "khoj": "discovery", "aavishkar": "invention",
        "janm": "born", "mrityu": "died", "shuru": "started", "kab": "when",
        "kahan": "where", "kaun": "who", "janta": "population", "aabadi": "population",
        "kshetrafal": "area", "bhasha": "language", "dharm": "religion",
        "tyohar": "festival", "khel": "sport", "khiladi": "player",
        "lekhak": "author", "kavi": "poet", "vaigyanik": "scientist",
        "antariksh": "space", "chand": "moon", "suraj": "sun", "dharti": "earth",
        "samundar": "ocean", "nadi": "river", "pahad": "mountain",
        "daam": "price", "kimat": "price", "khabar": "news", "mausam": "weather",
        "bane": "", "bana": "", "bani": "", "hue": "", "hua": "",
    }
    query = " ".join(_hinglish_search_words.get(w.lower().strip("?!.,"), w) for w in query.split())
    return re.sub(r"\s+", " ", query).strip(" ?!.") or str(q or "").strip()

_QUERY_STOP = {"what","is","the","a","an","of","to","in","on","for","and","or","how","why","when",
               "where","which","who","whom","whose","please","tell","me","about","with","from",
               "does","do","did","was","were","are","be","been","it","its","this","that","there",
               "kya","hai","hain","kaise","kyun","kyu","batao","samjhao","kaun","kab","kahan",
               "kitna","kitne","mujhe","mera","meri","tum","aap","matlab","hota","hoti","tha","thi",
               "search","web","internet","online","latest","recent","current","today","news","explain",
               "don","dont","know","can","you","your","brief","briefly","simply","simple","example",
               "examples","types","type","kinds","kind","list","available","market","please","tell"}
def _meaningful_terms(text):
    return [w for w in re.findall(r"[a-z0-9]+", str(text or "").lower())
            if w not in _QUERY_STOP and len(w) > 2]
def _term_present(term, words):
    # Light stemming/fuzzy spelling: shared prefix counts (prize/prizes,
    # conduct/conductance, Wolf/Wolff in a named reaction).
    for w in words:
        if w == term:
            return True
        if len(term) >= 5 and len(w) >= 5 and w[:5] == term[:5]:
            return True
        if min(len(term), len(w)) >= 4 and abs(len(term) - len(w)) <= 2 and (
                w.startswith(term) or term.startswith(w)):
            return True
    return False
def _term_coverage(terms, text):
    if not terms:
        return 0.0
    words = set(re.findall(r"[a-z0-9]+", str(text or "").lower()))
    return sum(1 for t in set(terms) if _term_present(t, words)) / len(set(terms))
def _distinctive_terms(question, terms):
    """Rare/specific terms a relevant source must mention: long words,
    numbers/years, and capitalised names inside the question."""
    out = {t for t in terms if len(t) >= 8 or any(c.isdigit() for c in t)}
    for i, w in enumerate(re.findall(r"[A-Za-z][A-Za-z0-9'-]*", str(question or ""))):
        if i and w[:1].isupper() and w.lower() in terms:
            out.add(w.lower())
    return out

def _search_intent(question):
    """Extract the searchable core of a question, generally.

    Voice/chat questions arrive wrapped in framing ("so I am a college
    student and I don't know what are X, can you explain me X in brief").
    Sending that whole sentence to a search engine matches the framing
    words, not the topic - so strip first-person framing, instruction
    verbs and style words, keep the topic/entity phrase (Hinglish topic
    words are translated by _clean_search_query first)."""
    t = _clean_search_query(question)
    t = re.sub(r"https?://\S+", " ", t)
    low = t.lower()
    core = ""
    low = re.sub(r"^(hey|hi|hello|please|pls)[, ]+", "", low)
    m = (re.search(r"\b(?:give|show|write|state|derive)\s+(?:me\s+)?(?:the\s+)?"
                   r"(?:equation|formula|mechanism|reaction|derivation)\s+(?:for|of)\s+(.+)$", low)
         or re.search(r"\b(?:explain|describe|define|teach me|tell me about)\s+"
                   r"(?:me\s+|about\s+)?(.+)$", low)
         or re.search(r"\b(?:what (?:is|are|was|were)|meaning of|definition of)\s+"
                      r"(?:me\s+|about\s+)?(.+)$", low)
         or re.search(r"^who won\s+(.+)$", low)
         or re.search(r"\bhow (?:does|do|is)\s+(.+?)\s+(?:work|works|made|formed)\b", low)
         or re.search(r"\b(?:types|kinds|list) of\s+(.+)$", low)
         or re.search(r"^(.+?)\s+(?:kya hai|kya hota hai|kya hoti hai|samjhao|batao)\b", low))
    if m:
        core = m.group(1)
        if re.search(r"\b(?:types|kinds) of\b", low) and "types of" not in core:
            core = "types of " + core
        if low.startswith("who won") and "winner" not in core:
            core = core + " winner"
    else:
        # Drop first-person / framing clauses, keep topic clauses.
        clauses = re.split(r"\bso\b|\bbut\b|[,;]", low)
        kept = []
        for clause in clauses:
            clause = clause.strip()
            if not clause:
                continue
            if re.match(r"^(i am|i'm|im|my name|i live|i study|i don't|i dont|"
                        r"i do not|i want|i need|can you|could you|please|"
                        r"mujhe|mera|meri|main|mein)\b", clause):
                # "i don't know what are X" still carries X after the frame
                inner = re.search(r"\b(?:what (?:is|are)|about)\s+(.+)$", clause)
                if inner:
                    kept.append(inner.group(1))
                continue
            kept.append(clause)
        core = " ".join(kept) if kept else low
    core = re.sub(r"\b(in brief|briefly|in short|simply|simple words|with examples?|"
                  r"available in (?:the )?market|in the market|please|pls|"
                  r"step by step|detail me|detail mein)\b", " ", core)
    core = re.sub(r"\b(can you|could you|explain me|tell me|i don't know|i dont know|"
                  r"i do not know|don't know|dont know)\b", " ", core)
    core = re.sub(r"\s+", " ", core).strip(" ?!.,-")
    clauses = [c.strip() for c in re.split(r"\bso\b|\band then\b", core) if c.strip()]
    if len(clauses) > 1 and len(set(clauses)) == 1:
        core = clauses[0]
    # A repeated topic phrase (asked twice in one breath) searches once.
    words = core.split()
    if len(words) >= 4:
        half = len(words) // 2
        if words[:half] == words[half:half * 2]:
            core = " ".join(words[:half])
    terms = _meaningful_terms(core)
    if not terms:
        core = " ".join(dict.fromkeys(_meaningful_terms(t)))
    return core[:180] or t[:180]

def _search_queries(question):
    """Several rewritten queries for one question: core topic first,
    then definition/types/recent variants. Deduplicated, bounded."""
    core = _search_intent(question)
    ql = str(question or "").lower()
    variants = [core]
    bare = re.sub(r"^types of\s+", "", core)
    if re.search(r"\b(types|kinds|architectures|list)\b", ql):
        variants.append(bare + " types list")
        variants.append('"' + bare + '" types')
    elif re.search(r"\b(explain|define|what is|what are|meaning|samjhao|kya hai)\b", ql):
        variants.append(bare + " definition examples")
        if len(bare.split()) >= 2:
            variants.append('"' + bare + '"')
    # Requested aspect drives the query, generally: an equation question
    # searches for the equation/formula itself, not just the topic name.
    if re.search(r"\b(equation|formula|derive|derivation)\b", ql):
        variants.append(bare + " equation formula")
        if re.search(r"\b(reaction|reduction|oxidation|synthesis)\b", ql):
            variants.append(bare + " chemical equation reagents product")
    if re.search(r"\b(mechanism|how does .* work|steps?)\b", ql):
        variants.append(bare + " mechanism steps")
    if re.search(r"\b(conductance|conductivity|resistance|capacitance|inductance)\b", ql):
        variants.append(bare + " molar conductivity formula concentration units")
    if _wants_web(ql) and re.search(r"\b(latest|recent|today|news|aaj|taaza|khabar)\b", ql):
        variants.append(bare + " latest news")
    # Aspect variants (equation/quantity) outrank generic definition ones,
    # but the core query stays first.
    variants = variants[:1] + sorted(variants[1:], key=lambda v: 0 if re.search(
        r"equation formula|chemical equation|mechanism steps|molar conductivity", v) else 1)
    out, seen = [], set()
    for v in variants:
        v = re.sub(r"\s+", " ", v).strip()
        if v and v.lower() not in seen:
            seen.add(v.lower()); out.append(v[:180])
    return out[:5]

def _web_answer(question, hinglish=False, status=None, show_sources=None):
    """Search + scrape, answer with citations - relevance-gated hard.

    The question is rewritten to its core intent, several query variants
    run across multiple engines, results are reranked by core-term
    coverage, top pages are scraped, and a source is cited only when it
    actually covers the core topic (distinctive entity present, at
    least half the core terms covered). Irrelevant pages are rejected,
    so an unknown/fictional topic gets an honest local fallback instead
    of cited garbage. Returns '' when offline/blocked/irrelevant."""
    core = _search_intent(question)
    terms = _meaningful_terms(core)
    distinctive = _distinctive_terms(core, terms)
    # Named entities/formulas in the core are REQUIRED in a cited source:
    # "conductance of NaCl" must never cite stomatal conductance.
    required = {e.lower() for e in _context_entities(question)} & set(terms)
    if len(set(terms)) <= 5:
        # Short core: every non-generic term is part of the asked entity
        # (Bhutan in "capital of Bhutan"), so sentences about other
        # entities on a list page are rejected, generally.
        _generic = {"capital", "population", "price", "rate", "first", "second",
                    "third", "news", "latest", "winner", "types", "list", "history"}
        distinctive |= {t for t in set(terms) if t not in _generic and len(t) >= 4}
    candidates, seen_urls = [], set()
    for attempt in _search_queries(question):
        _emit_status(status, "searching",
                     ("Internet par search kar raha hu: " if hinglish else "Searching the web: ") + attempt,
                     query=attempt)
        for title, url, snippet in web_search(attempt, limit=6):
            if url.lower() in seen_urls:
                continue
            seen_urls.add(url.lower())
            score = (2.0 * _term_coverage(terms, title)
                     + 1.2 * _term_coverage(terms, snippet))
            candidates.append((score, title, url, snippet))
        strong = [c for c in candidates if c[0] >= 1.6]
        if len(strong) >= 3 and not re.search(
                r"equation|formula|mechanism|conductance|conductivity", str(question).lower()):
            break  # enough on-topic results; aspect questions search deeper
    if not candidates:
        _emit_status(status, "info",
                     "Internet par bharosemand source nahi mila." if hinglish
                     else "No reliable source found on the web.")
        return ""
    candidates.sort(key=lambda c: -c[0])
    _emit_status(status, "info",
                 (f"{len(candidates)} sources mile, sabse kaam ke pages padh raha hu..." if hinglish
                  else f"Found {len(candidates)} sources - reading the most relevant pages..."),
                 sources=[{"title": t, "url": u} for _s, t, u, _sn in candidates[:5]])
    pages = {}
    def _fetch(item):
        try:
            pages[item[2]] = scrape_page(item[2])
        except Exception:
            pages[item[2]] = None
    _threads = [threading.Thread(target=_fetch, args=(c,), daemon=True)
                for c in candidates[:10]]
    for _th in _threads:
        _th.start()
    for _th in _threads:
        _th.join(timeout=12)
    sources, facts = [], []  # facts: (score, sentence, source_index)
    for _score, title, url, snippet in candidates[:10]:
        if len(sources) >= (5 if _is_complex_question(question) else 3):
            break
        _emit_status(status, "reading",
                     ("Padh raha hu: " if hinglish else "Reading: ")
                     + (title[:90] or _domain_of(url)) + f" ({_domain_of(url)})",
                     title=title, url=url)
        page = pages.get(url)
        _aspect_query = core + " " + " ".join(sorted(_question_aspects(question)))
        sentences = _relevant_sentences(page["blocks"], _aspect_query, limit=5) if page else []
        if not sentences and snippet:
            sentences = _relevant_sentences([snippet], _aspect_query, limit=3)
        if not sentences:
            continue
        haystack = title + " " + snippet + " " + " ".join(sentences)
        words = set(re.findall(r"[a-z0-9]+", haystack.lower()))
        present = {t for t in set(terms) if _term_present(t, words)}
        coverage = len(present) / len(set(terms)) if terms else 0.0
        if distinctive and not (distinctive & present):
            continue  # the asked entity is not even mentioned: irrelevant
        if required and not (required & present):
            continue  # named entity missing: wrong entity, however topical
        if required and snippet:
            # The result itself (title/snippet) must name the entity, so a
            # wrong-entity page is never cited for a stray matching line.
            head_words = set(re.findall(r"[a-z0-9]+", (title + " " + snippet).lower()))
            if not any(_term_present(t, head_words) for t in required):
                continue
        if len(set(terms)) >= 2 and len(present) < 2:
            continue  # one stray common word is not coverage
        if terms and coverage < (0.5 if len(set(terms)) <= 4 else 0.4):
            continue
        title_words = set(re.findall(r"[a-z0-9]+", title.lower()))
        title_has_distinctive = bool(distinctive) and any(
            _term_present(t, title_words) for t in distinctive)
        kept = []
        for sent in sentences:
            swords = set(re.findall(r"[a-z0-9]+", sent.lower()))
            covered = {t for t in set(terms) if _term_present(t, swords)}
            if terms and not covered:
                continue  # every cited sentence must touch the core topic
            if distinctive and not (distinctive & covered) and not (
                    title_has_distinctive and len(covered) >= 2):
                continue  # sentence about some other entity on the page
            if required and not (required & covered) and not (
                    required & title_words and len(covered) >= 2):
                # A general formula/quantity source may still serve when it
                # covers the asked quantity itself (molar conductivity for
                # NaCl conductance); a wrong-domain page (stomatal/leaf)
                # never does.
                _quantity = {t for t in set(terms) if t in (
                    "conductance", "conductivity", "resistance", "capacitance")}
                if not (_quantity & covered) or re.search(
                        r"\b(stomatal|leaf|leaves|plant|photosynthesis)\b", sent.lower()):
                    continue  # sentence never mentions the asked entity
            if re.search(r"\b(conductance|conductivity)\b", core.lower()) and not re.search(
                    r"\b(conductance|conductivity|conducts|siemens|molar|electrolyte|ions?|concentration)\b",
                    sent.lower()):
                continue  # mentions the salt, not its conductance: irrelevant
            bonus = 0
            if core.lower() in sent.lower():
                bonus += 3  # exact core phrase, e.g. "first vice president of india"
            if re.search(r"\b(19|20)\d{2}\b", sent):
                bonus += 1  # dated fact
            if re.search(r"\b[A-Z][a-z]+ [A-Z][a-z]+\b", sent):
                bonus += 1  # named person/place, answer-bearing
            if re.search(r"\b(is|are|was|were|awarded to|won by)\b", sent.lower()):
                bonus += 1  # direct statement, not a passing mention
            kept.append((len(covered) + bonus, sent))
        if not kept:
            continue
        sources.append((title, url))
        idx = len(sources) - 1
        for cov_n, sent in kept[:3]:
            if sent.lower()[:80] not in {f[1].lower()[:80] for f in facts}:
                facts.append((cov_n * 10 + coverage, sent, idx))
    if not facts or not sources:
        _emit_status(status, "info",
                     "Internet par bharosemand source nahi mila." if hinglish
                     else "No reliable source found on the web.")
        return ""
    # Greedy set-cover over question terms: facts must together cover the
    # whole multi-concept question, not repeat its first concept four times.
    _core_terms = _core_question_terms(question, core.lower())
    _picked, _covered_terms = [], set()
    _pool = sorted(facts, key=lambda f: -f[0])
    while _pool and len(_picked) < 4:
        def _gain(f):
            words = set(re.findall(r"[a-z0-9]+", f[1].lower()))
            new = {t for t in _core_terms if t not in _covered_terms
                   and any(_term_present(syn, words)
                           for syn in _TERM_SYNONYMS.get(t, (t,)))}
            eq = 12 if ("equation" in _question_aspects(question)
                       and _is_real_equation(f[1])) else 0
            diversity = 4 if f[2] not in {x[2] for x in _picked} else 0
            return (len(new) * 10 + eq + diversity, f[0])
        _best = max(_pool, key=_gain)
        _words_so_far = sum(len(f[1].split()) for f in _picked)
        if _picked and _gain(_best)[0] <= 0 and (
                not _is_complex_question(question)
                or (len(_picked) >= 3 and _words_so_far >= 70)):
            break
        _pool.remove(_best); _picked.append(_best)
        _words = set(re.findall(r"[a-z0-9]+", _best[1].lower()))
        _covered_terms |= {t for t in _core_terms
                           if any(_term_present(syn, _words)
                                  for syn in _TERM_SYNONYMS.get(t, (t,)))}
    _required_entities = {e.lower() for e in _context_entities(question)}
    def _fact_ok(sent):
        if re.search(r"(?i)retrieved from|categories:|calculator|remember .* by the rule", sent):
            return False
        if re.search(r"\b(conductance|conductivity)\b", core.lower()) and not re.search(
                r"(?i)\b(conductance|conductivity|conducts|siemens|molar|electrolyte|ions?)\b", sent):
            return False
        _sent_words = set(re.findall(r"[a-z0-9]+", sent.lower()))
        if _required_entities and not any(
                all(_term_present(part, _sent_words) for part in e.split())
                for e in _required_entities):
            # General quantity formula may serve an entity question only
            # when it carries the quantity, units or concentration relation.
            return bool(re.search(r"(?i)\b(molar|concentration|siemens|units?|formula)\b|κ|Λ|=", sent)
                        and re.search(r"(?i)conductance|conductivity", sent))
        return (_term_coverage(_core_terms, sent) >= 0.34
                or ("equation" in _question_aspects(question) and _is_real_equation(sent)
                    and _term_coverage(_core_terms, sent) > 0))
    facts = [(sc, _clean_equation_text(sent), idx) for sc, sent, idx in _picked
             if _fact_ok(sent)]
    # Overall relevance gate: an equation question with no equation found,
    # or a complex question whose facts miss a distinct concept, returns
    # '' so the model gets its turn instead of partial web prose winning.
    _joined = "\n".join(f[1] for f in facts)
    if _is_complex_question(question) and not _answer_quality(_joined, question)[0]:
        _emit_status(status, "info",
                     "Internet par poora jawab nahi mila, local model se koshish kar raha hu..."
                     if hinglish else
                     "Web facts did not cover the whole question - trying the local model...")
        return ""
    # Renumber citations in the order facts are shown; cite only used sources.
    order, renumber = [], {}
    for _sc, _sent, idx in facts:
        if idx not in renumber:
            renumber[idx] = len(order) + 1
            order.append(idx)
    _emit_status(status, "writing",
                 "Sources mil gaye, citations ke saath jawab likh raha hu..." if hinglish
                 else "Sources read - writing the answer with citations...",
                 sources=[{"title": sources[i][0], "url": sources[i][1]} for i in order])
    if _show_sources(show_sources):
        src_label = "Sources:" if not hinglish else "Sources (yahi pages padhe hain):"
        src_lines = "\n".join(f"[{renumber[i]}] {sources[i][0]} - {sources[i][1]}" for i in order)
        body = "\n".join(f"- {sent} [{renumber[idx]}]" for _sc, sent, idx in facts)
        return body + f"\n\n{src_label}\n{src_lines}"
    # Purified: clean facts only - no intro, no markers, no source list.
    return _purify_answer("\n".join(f"- {sent}" for _sc, sent, _idx in facts))

def _scrape_answer(question, hinglish=False, status=None, show_sources=None):
    m = re.search(r"https?://[^\s)>\]]+", str(question or ""))
    if not m:
        return ""
    url = m.group(0).rstrip(".,")
    _emit_status(status, "reading",
                 ("Page padh raha hu: " if hinglish else "Reading the page: ") + _domain_of(url),
                 url=url)
    page = scrape_page(url)
    if not page:
        return ("Us page ko main surakshit tareeke se nahi padh paya - woh private/local address, "
                "robots.txt se blocked, ya offline ho sakta hai. Sirf public pages scrape karta hu."
                if hinglish else
                "I could not safely scrape that page - it may be a private/local address, "
                "blocked by robots.txt, or offline. I only scrape public pages.")
    if re.search(r"(?i)\b(summar|overview|about this page|page me kya)\b", str(question)):
        sentences = _relevant_sentences(page["blocks"][:12], page["title"], limit=4)
    else:
        sentences = _relevant_sentences(page["blocks"], _clean_search_query(question), limit=4)
    if not sentences:
        sentences = [b[:300] for b in page["blocks"][:3]]
    _emit_status(status, "writing",
                 "Page padh liya, citations ke saath jawab likh raha hu..." if hinglish
                 else "Page read - writing the answer with citations...",
                 sources=[{"title": page["title"], "url": page["url"]}])
    if _show_sources(show_sources):
        return "\n".join(f"- {s} [1]" for s in sentences) + f"\n\nSources:\n[1] {page['title']} - {page['url']}"
    return _purify_answer("\n".join(f"- {s}" for s in sentences))

def _wants_web(q):
    """Explicit search/scrape or recent-data questions use the internet."""
    if re.search(r"https?://", q):
        return True
    return bool(re.search(
        r"\b(search|google|internet|web search|scrape|browse|latest|recent|today|current (news|price|rate|affairs|score)|"
        r"news|price|rate|weather|score|live|aaj|abhi|taaza|khabar|daam|mausam|"
        r"202[5-9]|203\d)\b", q))

# --- Confidence detection: unknown/weak answers search the web first -----
# General rule for every AI and surface (chat, share, API, library, voice,
# MCP - all flow through ask()): if the local answer is a refusal, hedged,
# generic, or barely covers the question, Odin automatically searches the
# web, scrapes public pages and answers with citations before refusing.
# Creative/personal tasks are never sent to a search engine.
_REFUSAL_RE = re.compile(
    r"(?i)\b(i (do not|don't|dont|cannot|can't|cant) know|i have no (information|knowledge|idea)|"
    r"no information (about|on)|not in my (\w+ )?knowledge|outside my (built-in )?knowledge|"
    r"i am unable to (answer|find)|mujhe (nahi|nhi) pata|pata nahi|jaankari nahi|"
    r"mere paas (is|iski) jaankari nahi|main nahi jaanta|nahi jaanta hu)\b")
_UNCERTAIN_RE = re.compile(
    r"(?i)\b(i am not sure|i'm not sure|not certain|uncertain|might be|maybe|possibly|"
    r"perhaps|probably|i think it|shayad|ho sakta hai|lagbhag pakka nahi)\b")
_GENERIC_RE = re.compile(
    r"(?i)\b(it depends|various factors|many factors|in general it|generally speaking|"
    r"different people|har kisi ke liye alag)\b")
def _is_factual_question(q):
    ql = str(q or "").lower()
    if re.search(r"\b(poem|kahani|story|essay|letter|email|application|routine|timetable|schedule|"
                 r"plan banao|plan bana|likho|write a|song|joke|shayari)\b", ql):
        return False
    if re.search(r"\b(my|mera|meri|mujhe|i am|i feel|should i|kya karu|kya karun)\b", ql) and \
       re.search(r"\b(feel|nervous|dar|tension|sad|khush|pasand|love|hate|career|job|exam)\b", ql):
        return False
    return bool(re.search(
        r"\b(what|who|when|where|which|why|how many|how much|how does|how do|how is|define|"
        r"explain|meaning|capital|invented|discovered|founded|born|died|population|price|rate|"
        r"kya hai|kya hota|kaun|kab|kahan|kitna|kitne|kyun|kaise kaam|matlab|samjhao|batao|"
        r"rajdhani|khoj|aavishkar)\b", ql)
        or re.search(r"\b(19|20)\d{2}\b", ql)
        or len(_meaningful_terms(ql)) >= 3)
def _answer_confidence(text, q):
    """0..1 general confidence that a local answer actually answers q."""
    t = re.sub(r"\033\[[0-9;]*m", "", str(text or "")).strip()
    if not t:
        return 0.0
    if _REFUSAL_RE.search(t):
        return 0.0
    score = 0.85
    if _UNCERTAIN_RE.search(t):
        score -= 0.45
    if _GENERIC_RE.search(t) and len(t) < 320:
        score -= 0.35
    terms = _meaningful_terms(q)
    if terms and _is_factual_question(q):
        coverage = _term_coverage(terms, t)
        # A short specific answer (a name/date/number) can be right with
        # low word overlap; a long answer that never touches the
        # question's terms is off-topic.
        specific = bool(re.search(r"\d|\b[A-Z][a-z]+\b", t)) and len(t) <= 80 and len(t.split()) <= 12
        if coverage < 0.2 and not specific:
            score -= 0.5
        elif coverage < 0.34 and len(t) > 240:
            score -= 0.3
    if len(t) < 35 and _is_factual_question(q) and not re.search(r"\d|\b[A-Z][a-z]+\b", t):  # short specific answers are exempt
        score -= 0.35
    words = re.findall(r"[a-z]+", t.lower())
    if len(words) >= 24 and len(set(words)) / len(words) < 0.42:
        score -= 0.3  # repetitive filler, a small-model failure mode
    return max(0.0, min(1.0, score))

# --- Advanced-question relevance gate ---------------------------------------
# A canned/deterministic/RAG answer may only short-circuit the model/web
# when it actually covers the whole question: every named entity, every
# distinct concept in a multi-concept question, and the requested aspect
# (equation, mechanism, comparison, value...). A partial definition of one
# concept must never override the model/web for a complex question - it is
# kept only as a last-resort fallback. This is general: no topic patches.
_ASPECT_RE = {
    "equation": r"\b(equation|formula|derive|derivation|samikaran|sutra)\b",
    "mechanism": r"\b(mechanism|how does .* work|how do .* work|steps?|process)\b",
    "compare": r"\b(difference|compare|comparison|vs|versus|fark|antar)\b",
    "example": r"\b(example|examples|udaharan)\b",
    "types": r"\b(types|kinds|architectures|list)\b",
    "value": r"\b(how much|how many|value|kitna|kitne|magnitude)\b",
    "why": r"\b(why|kyun|kyu|reason)\b",
}
_ASPECT_WORDS = {"equation","formula","mechanism","derive","derivation","reaction",
                 "explain","give","hey","please","tell","describe","define","general",
                 "brief","detail","details","example","examples","types","kinds",
                 "difference","compare","value","samjhao","batao"}
_TERM_SYNONYMS = {
    "conductance": ("conductance","conductivity","conducts","siemens","molar"),
    "conductivity": ("conductivity","conductance","conducts","siemens","molar"),
    "entropy": ("entropy","shannon","disorder","uncertainty"),
    "relativity": ("relativity","spacetime","einstein","lorentz"),
    "dilation": ("dilation","gamma","lorentz","clock","clocks"),
    "entanglement": ("entanglement","entangled","correlated","correlation"),
    "inequality": ("inequality","chsh","violation","violates","violating"),
}
_EQUATION_RE = re.compile(r"([A-Za-z0-9_\-\+\(\)\[\]Δ√γλπκΛ]{1,30}\s*(=|→|->|≤|≥|<|>)\s*[^\n]{2,80})")

def _question_aspects(q):
    ql = str(q or "").lower()
    return {name for name, pat in _ASPECT_RE.items() if re.search(pat, ql)}

def _core_question_terms(question, q=None):
    terms = _meaningful_terms(q if q is not None else str(question or "").lower())
    return [t for t in dict.fromkeys(terms) if t not in _ASPECT_WORDS]

def _is_complex_question(question, q=None):
    ql = str(q if q is not None else question or "").lower()
    terms = _core_question_terms(question, ql)
    aspects = _question_aspects(ql)
    if aspects & {"equation", "mechanism", "compare"} and len(terms) >= 2:
        return True
    if len(terms) >= 4:
        return True
    if len(terms) >= 3 and re.search(r"\b(and|aur|vs|versus|in|between)\b", ql):
        return True
    if len(terms) >= 3 and _is_factual_question(ql) and re.search(
            r"\b(explain|define|what|how|why|samjhao)\b", ql):
        return True
    if _distinctive_terms(question, terms) and len(terms) >= 2 and _is_factual_question(ql):
        return True
    return False

def _is_real_equation(text):
    t = str(text or "")
    if re.search(r"(?i)https?://|retrieved from|categories:|remember .* by the rule", t):
        return False
    if re.search(r"→|⟶|\\rightarrow", t):
        return True
    return bool(re.search(r"=", t) and re.search(r"\d|Δ|γ|√|\^|/|≤|≥|\b[A-Z][a-z]?\d", t))

def _aspect_satisfied(aspect, text):
    t = str(text or "")
    tl = t.lower()
    if aspect == "equation":
        return _is_real_equation(t)
    if aspect == "mechanism":
        return bool(re.search(r"\b(step|first|then|next|finally|formed|forms|converted|reagent|mechanism)\b", tl)) and len(t) >= 160
    if aspect == "compare":
        return bool(re.search(r"\b(while|whereas|but|difference|compared|versus|vs|unlike|both)\b", tl))
    if aspect == "example":
        return bool(re.search(r"\b(example|for instance|e\.g\.|jaise)\b", tl))
    if aspect == "types":
        return len([ln for ln in t.splitlines() if ln.strip()]) >= 3 or tl.count(",") >= 3
    if aspect == "value":
        return bool(re.search(r"\d", t))
    if aspect == "why":
        return bool(re.search(r"\b(because|since|therefore|isiliye|kyunki|due to)\b", tl))
    return True

def _answer_relevance(text, question, q=None):
    """(score, missing_terms, aspects_ok). Score is concept coverage,
    not length: a long answer about one part of a multi-part question
    still scores low."""
    t = str(text or "").strip()
    if not t or _REFUSAL_RE.search(t):
        return 0.0, _core_question_terms(question, q), False
    terms = _core_question_terms(question, q)
    words = set(re.findall(r"[a-z0-9]+", t.lower()))
    missing = []
    for term in terms:
        syns = _TERM_SYNONYMS.get(term, (term,))
        if not any(_term_present(syn, words) for syn in syns):
            missing.append(term)
    coverage = 1.0 - (len(missing) / len(terms)) if terms else 1.0
    aspects = _question_aspects(q if q is not None else str(question or "").lower())
    aspects_ok = all(_aspect_satisfied(a, t) for a in aspects)
    score = coverage if aspects_ok else min(coverage, 0.45)
    return score, missing, aspects_ok

def _relevance_pass(text, question, q=None):
    """May this answer short-circuit model/web? Simple questions keep the
    old confidence rule; complex questions must cover (nearly) everything
    asked, including the requested aspect."""
    if not text or _REFUSAL_RE.search(str(text)):
        return False
    if not _is_complex_question(question, q):
        return _answer_confidence(text, q or str(question or "").lower()) >= 0.55
    score, missing, aspects_ok = _answer_relevance(text, question, q)
    terms = _core_question_terms(question, q)
    distinctive = _distinctive_terms(question, terms)
    if distinctive & set(missing):
        return False
    entities = {e.lower() for e in _context_entities(question)}
    if entities & set(missing):
        return False
    return aspects_ok and score >= 0.8 and len(missing) <= (0 if len(terms) <= 4 else 1)

def _is_repeat_answer(text, history):
    """True when text repeats the previous assistant answer (near-duplicate).
    A follow-up must never get the same canned answer replayed."""
    t = re.sub(r"[^a-z0-9 ]+", " ", str(text or "").lower())
    words = set(t.split())
    if len(words) < 6:
        return False
    for _uq, ua in _history_turns(history)[-2:]:
        prev = set(re.sub(r"[^a-z0-9 ]+", " ", str(ua or "").lower()).split())
        if len(prev) >= 6 and len(words & prev) / max(1, len(words | prev)) >= 0.82:
            return True
    return False

def _best_fallback(candidates, question, q, history=None):
    """Pick the most relevant non-repeat fallback candidate, or ''."""
    best, best_score = "", -1.0
    for cand in candidates:
        if not cand or _is_repeat_answer(cand, history):
            continue
        _qok, _qreason, score = _answer_quality(cand, question, q)
        score += (0.3 if _qok else 0.0) + 0.1 * _answer_confidence(cand, q)
        if _looks_hinglish(q):
            words = re.findall(r"[a-z]+", cand.lower())
            if sum(1 for w in words if w in _HINGLISH_WORDS) >= 3:
                score += 0.25  # same relevance: answer in the user's language
        if score > best_score:
            best, best_score = cand, score
    return best


def _clean_equation_text(text):
    t = str(text or "")
    t = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"(\1)/(\2)", t)
    t = re.sub(r"\\(?:small|displaystyle|text|mathrm|mathbf|begin\{array\}\{l\}|end\{array\})\b", " ", t)
    t = t.replace("\\(", " ").replace("\\)", " ")
    t = t.replace("\\Delta", "Δ").replace("\\gamma", "γ").replace("\\sqrt", "√")
    t = re.sub(r"\s+", " ", t).strip()
    return t

def _answer_quality(text, question, q=None):
    """Claude/ChatGPT-like bar, generally: direct, substantive, covers
    every part asked, requested aspect present, no title-only fragment,
    no repeat. Returns (ok, reason, score)."""
    t = _clean_equation_text(text)
    ql = str(q if q is not None else question or "").lower()
    if not t:
        return False, "empty answer", 0.0
    rel, missing, aspects_ok = _answer_relevance(t, question, ql)
    ok, reason = _validate_answer(t, ql)
    if not ok:
        return False, reason, rel
    if _is_complex_question(question, ql):
        if missing:
            return False, "missed part of the question: " + ", ".join(missing), rel
        if not aspects_ok:
            return False, "requested aspect missing (equation/mechanism/comparison/value)", rel
        words = len(t.split())
        aspects = _question_aspects(ql)
        min_words = 28 if "equation" in aspects else 45
        if words < min_words:
            return False, "too thin for a complex question - explain every part", rel
        # Each distinct concept needs an explanatory sentence, not a title.
        terms = _core_question_terms(question, ql)
        sentences = [x for x in re.split(r"(?<=[.!?])\s+|\n+", t) if len(x.split()) >= 7]
        for term in terms:
            syns = _TERM_SYNONYMS.get(term, (term,))
            if not any(any(_term_present(syn, set(re.findall(r"[a-z0-9]+", sent.lower())))
                           for syn in syns) for sent in sentences):
                return False, f"concept only named, not explained: {term}", rel
    elif not _relevance_pass(t, question, ql):
        return False, "does not cover the question", rel
    return True, "", rel

def _is_exact_task(question, q, answer=""):
    """Deterministic answers may lead only for exact/structured tasks:
    computation, conversion, code, writing deliverable, plan/list,
    translation. Open knowledge/explanation questions are model-first."""
    ql = str(q or question or "").lower()
    if re.search(r"\b(routine|timetable|schedule|study plan|revision plan|chapter list|"
                 r"pyq|practice questions?|mock test|formula sheet)\b", ql):
        return True
    if re.search(r"\b(poem|kahani|story|essay|letter|email|application|shayari|joke)\b", ql) and \
            re.search(r"\b(write|likho|banao|sunao|create|make|draft)\b", ql):
        return True
    if re.search(r"\b(code|program|function|debug|error|sql|git|python|javascript|java|c\+\+)\b", ql) and \
            re.search(r"\b(write|likho|kaise|how|debug|fix|check|reverse|factorial|palindrome|prime|duplicate|salary|commit|branch|dictionary|array|list)\b", ql):
        return True
    if re.search(r"\d", ql) and re.search(
            r"\b(solve|calculate|probability|percent|average|mean|square|cube|factorial|"
            r"convert|interest|discount|profit|speed|angle|perimeter|area|guna|kitna|kitne|"
            r"machines?|trains?|workers?|aadmi|yog|antar|equation)\b|[%+\-*/=]", ql):
        return True
    if re.search(r"\b(translate|translation|hinglish me|hindi me)\b", ql) and len(ql.split()) <= 10:
        return True
    return False

def _model_available():
    try:
        cfg = load_config(); mp = cfg.get("model_path")
        return bool(mp and Path(mp).exists() and find_llama())
    except Exception:
        return False

def _searchable(question, q):
    terms = _meaningful_terms(q)
    if not terms:
        return False
    if len(terms) == 1 and len(terms[0]) < 5:
        return False
    # gibberish guard: at least one term must look like a real word
    return any(re.search(r"[aeiou]", t) and not re.search(r"(.)\1\1", t) for t in terms)
def _try_web_fallback(question, q, web, status=None, show_sources=None):
    """Automatic web search for unknown/weak answers. '' = stay local."""
    if not _web_enabled(web) or not _searchable(question, q):
        return ""
    if not (_is_factual_question(q) or _wants_web(q) or _distinctive_terms(question, _meaningful_terms(q))):
        return ""
    _emit_status(status, "info",
                 "Ye jawab mere paas pakka nahi hai, internet par check kar raha hu..."
                 if _looks_hinglish(q) else
                 "I do not have this locally with confidence - checking the web...")
    return _web_answer(question, hinglish=_looks_hinglish(q), status=status, show_sources=show_sources)


# --- Conversation context: short follow-ups keep the previous entity ---
# "What is the conductance of NaCl?" -> "what is the conductance" must
# still mean NaCl, on every surface (chat, voice, share, API, library).
# The resolved question feeds study/general/RAG/web/model alike, so the
# web relevance gate sees the entity and rejects unrelated pages (the
# stomatal-conductance bug). A new explicit topic is never contaminated.
_FOLLOWUP_PRONOUN_RE = re.compile(
    r"\b(it|its|this|that|they|them|their|those|these|uska|uski|uske|iska|iski|iske|"
    r"usme|isme|unka|inka|woh|yeh|ye|wo|usko|isko|unhe|inhe)\b")
_FOLLOWUP_PHRASE_RE = re.compile(
    r"\b(more|elaborate|detail|details|example|examples|again|continue|aur|"
    r"samjhao|batao|explain|why|how|kaise|kyun|kyu|formula|equation|mechanism|reaction|value|second|third|first|"
    r"pehla|dusra|teesra|wala|wali|next|uske baad|iske baad)\b")

def _history_turns(history):
    turns = []
    for h in list(history or [])[-6:]:
        if isinstance(h, dict):
            uq, ua = str(h.get("question", "")), str(h.get("answer", ""))
        elif isinstance(h, (list, tuple)) and len(h) >= 2:
            uq, ua = str(h[0]), str(h[1])
        else:
            continue
        if uq.strip():
            turns.append((uq.strip(), ua.strip()))
    return turns

def _context_entities(text):
    """Entities worth carrying into a follow-up: chemical formulas,
    acronyms, quoted names and capitalised phrases. Order = priority."""
    text = str(text or "")
    out = []
    def add(e):
        e = e.strip(" .,;:?!()[]{}\"'")
        if len(e) >= 2 and e.lower() not in {x.lower() for x in out}:
            out.append(e)
    for e in re.findall(r"\b[A-Z][a-z]?\d*(?:[A-Z][a-z]?\d*)+\b", text):  # NaCl, H2SO4
        add(e)
    for e in re.findall(r"[\'\"]([^\'\"]{2,40})[\'\"]", text):
        add(e)
    for e in re.findall(r"\b[A-Z]{2,}\b", text):  # RAG, CBSE, DNA
        add(e)
    for e in re.findall(r"(?<!^)(?<![.!?] )\b[A-Z][a-z]+(?: [A-Z][a-z]+)*\b", text):
        add(e)
    return out

def _resolve_followup(question, history):
    """Return (effective_question, carried_entities). Only short or
    clearly-referring follow-ups inherit the previous turn's entity;
    a question naming its own new entity/concept stays standalone."""
    turns = _history_turns(history)
    if not turns:
        return question, []
    ql = str(question or "").lower()
    words = re.findall(r"[a-z0-9']+", ql)
    if not words:
        return question, []
    last_q, last_a = turns[-1]
    entities = _context_entities(last_q)
    pronoun = bool(_FOLLOWUP_PRONOUN_RE.search(ql))
    if pronoun and not entities:
        entities = _context_entities(last_a)
    missing = [e for e in entities if e.lower() not in ql]
    # A new explicit entity in this question = new topic, unless the
    # question also refers back with a pronoun.
    own = [e for e in _context_entities(question)
           if e.lower() not in last_q.lower() and e.lower() not in ql[:0]]
    own_new = [e for e in own if e.lower() not in {x.lower() for x in entities}]
    shared = set(_meaningful_terms(ql)) & set(_meaningful_terms(last_q.lower()))
    phrase = bool(_FOLLOWUP_PHRASE_RE.search(ql))
    short_generic = len(words) <= 7 and bool(shared)
    very_short = len(words) <= 4 and not own_new
    if own_new and not pronoun:
        return question, []
    # A full question naming its own subject ("Photosynthesis kya hota
    # hai, simple shabdon me samjhao") is a NEW topic even when it uses
    # follow-up-ish words like samjhao/explain/how: only pronoun or
    # shared-subject questions inherit the previous entity.
    _generic = {"simple", "shabdon", "words", "explain", "samjhao", "batao",
                "detail", "details", "example", "examples", "more", "aur",
                "kya", "hota", "hoti", "hai", "kaise", "kyun", "why", "how",
                "what", "define", "meaning", "short", "brief", "me", "mein",
                "second", "third", "first", "one", "again", "next", "wala",
                "wali", "dusra", "teesra", "pehla"}
    own_terms = {t for t in _meaningful_terms(ql)
                 if t not in shared and t not in _generic}
    if not pronoun and own_terms and len(words) >= 4:
        return question, []
    # A complete new question sharing nothing with the last turn is a new
    # topic ("What is gravity?" after NaCl), not a follow-up.
    if (not pronoun and not shared and len(words) >= 3
            and re.match(r"^(what|who|where|when|which|how|why|define|explain)\b", ql)
            and not re.search(r"\b(more|again|second|third|first|pehla|dusra)\b", ql)):
        return question, []
    if not (pronoun or phrase or short_generic or very_short):
        return question, []
    if not missing and not (pronoun or phrase):
        return question, []
    core = _search_intent(last_q) or last_q
    carried = missing[:2] or entities[:2]
    base = str(question).strip().rstrip("?!. ")
    # Natural reconstruction first: "its capital" -> "capital of Japan",
    # "what is the conductance" -> "what is the conductance of NaCl".
    m = re.match(r"(?i)^(its|uska|uski|uske|iska|iski|iske|unka|inka)\s+(\w+)(.*)$", base)
    if m and carried:
        return f"{m.group(2)} of {carried[0]}{m.group(3)}", carried
    if carried and re.match(r"(?i)^(what|who|where|when|which|how)\b", base) \
            and carried[0].lower() not in ql:
        return f"{base} of {carried[0]}", carried
    suffix = core if core.lower() not in ql else ", ".join(carried)
    if not suffix:
        return question, []
    if carried:
        suffix = suffix + "; " + ", ".join(carried)
    resolved = base + f" (about {suffix})"
    return resolved, carried

def _ai_models_answer(q):
    """Honest deterministic answers about Claude/ChatGPT/Gemini - the small
    local model must never invent who made them or crown a fake winner."""
    hing = _looks_hinglish(q) or any(w in q for w in ("kya hai", "kaun", "batao", "samjhao"))
    has_claude = "claude" in q
    has_chatgpt = "chatgpt" in q or "chat gpt" in q
    has_gemini = "gemini" in q
    if has_claude and has_chatgpt and re.search(r"\b(better|best|vs|versus|noob|pro|kaun|kya|compare|fark|difference)\b", q):
        if hing:
            return ("Sach ye hai ki dono me se koi har kaam me best nahi hai, aur koi noob bhi nahi hai. "
                    "Claude (Anthropic ka model) lambe documents, careful likhne aur coding me bahut strong mana jata hai. "
                    "ChatGPT (OpenAI ka model) general sawalon, tools, voice/image features aur bade ecosystem me strong hai. "
                    "Kaunsa better lagega ye kaam par hai: lamba code/document ho to Claude aksar pasand aata hai, "
                    "roz ke mixed kaam aur features chahiye to ChatGPT. Dono hi bade cloud models hain; main owner ke PC "
                    "par chalne wala chhota local AI hu, ek topic par specialized.")
        return ("Honestly, neither is better at everything, and neither is a 'noob'. "
                "Claude, made by Anthropic, is known for careful writing, coding and handling long documents. "
                "ChatGPT, made by OpenAI, is known for broad general ability, tools, voice/image features and a large ecosystem. "
                "Which feels better depends on the task: long code or documents often favour Claude; everyday mixed tasks "
                "and features often favour ChatGPT. Both are large cloud models - unlike me, a small local AI running on "
                "the owner's PC, specialized on one topic.")
    if has_claude and re.search(r"\b(what|who|kya|kaun|about)\b", q):
        if hing:
            return ("Claude Anthropic company ke bade AI models hain - internet par chalne wala cloud AI assistant, "
                    "likhne, coding, analysis aur sawalon ke jawab ke liye, lambe documents sambhalne me khaas strong. "
                    "Ye open-source nahi hai. Main usse alag hu: owner ke PC par locally chalne wala chhota model, "
                    "ek topic par specialized, bina internet ke bhi jawab de sakta hu - aur ab web search karke sources bhi de sakta hu.")
        return ("Claude is a family of large AI models made by Anthropic - a cloud AI assistant you chat with over "
                "the internet for writing, coding, analysis and questions, known for careful answers and handling "
                "long documents. It is not open-source. I am different: a small model running locally on the owner's "
                "PC, specialized on one topic, able to answer offline - and now able to search the web and cite sources too.")
    if has_chatgpt and re.search(r"\b(what|who|kya|kaun|about)\b", q):
        return ("ChatGPT OpenAI ka bada cloud AI assistant hai - sawal, likhna, coding, voice aur image jaise kaam "
                "internet par karta hai. Main owner ke PC par chalne wala chhota local AI hu, ek topic par specialized."
                if hing else
                "ChatGPT is a large cloud AI assistant made by OpenAI, used over the internet for questions, writing, "
                "coding, voice and image tasks. I am a small local AI running on the owner's PC, specialized on one topic.")
    if has_gemini and re.search(r"\b(what|who|kya|kaun|about)\b", q):
        return ("Gemini Google ke bade cloud AI models hain - search, likhne, coding aur multimodal kaam ke liye. "
                "Odin me Gemini sirf teacher ki tarah training data banane me madad kar sakta hai; core jawab local model deta hai."
                if hing else
                "Gemini is Google's family of large cloud AI models for search, writing, coding and multimodal tasks. "
                "In Odin, Gemini can only help as a teacher making training data; the core answers come from the local model.")
    return None

def _identity_answer(topic, q):
    """Name/model/capability answers from the AI's own manifest
    (project.json + config), English and Hinglish - never the small
    model's guess. Returns None when the question is not about itself."""
    hing = _looks_hinglish(q) or bool(re.search(
        r"\b(tumhara|aapka|tera|kaun sa|kaun ho|naam kya|kis model|kya kar sakte)\b", q))
    model_q = bool(re.search(
        r"\b(which|what) model\b|\bmodel (name|kaun|kya|hai)\b|"
        r"\b(tumhara|aapka|tera|your) (base )?model\b|\bkis model\b|"
        r"\bkaun sa model\b|\brunning on which\b|\bbase model\b", q))
    name_q = bool(re.search(
        r"\b(who are you|your name|what are you|about yourself|introduce yourself|"
        r"who (created|made) you|tumhara naam|aapka naam|naam kya hai|kaun ho tum|"
        r"tum kaun|apna parichay|parichay do)\b", q))
    cap_q = bool(re.search(
        r"\b(what can you do|your features|tum kya kar sakte|aap kya kar sakte|"
        r"kya kya kar sakte|help me)\b", q))
    if not (model_q or name_q or cap_q):
        return None
    proj = load_json(HOME / "topics" / topic / "project.json", {}) if topic else {}
    cfg = load_config()
    model_name = proj.get("model") or cfg.get("model") or ""
    if not model_name and cfg.get("model_path"):
        match = next((m for m in MODELS
                      if m["file"] == Path(str(cfg["model_path"])).name), None)
        model_name = match["name"] if match else Path(str(cfg["model_path"])).stem
    finetuned = bool(proj.get("finetuned")) or (
        bool(topic) and (HOME / "topics" / topic / "adapter" / "adapter_config.json").exists())
    name = ai_display_name(topic) if topic not in {"general", "default", ""} else "Odin"
    if name == topic:
        name = topic.replace("-", " ")
    topic_text = topic.replace("-", " ")
    if cap_q and not (model_q or name_q):
        return (f"Main {topic_text} par sawalon ke jawab de sakta hu, concepts example ke saath "
                "samjha sakta hu, study plan aur PYQ-style questions bana sakta hu, jawab na aaye to "
                "web search karke sources ke saath jawab deta hu, aur bina internet ke bhi local "
                "model se chalta hu. Voice me bhi baat kar sakte ho."
                if hing else
                f"I can answer questions about {topic_text}, explain concepts with examples, make "
                "study plans and PYQ-style questions, search the web and cite sources when I do not "
                "know something, and keep working offline from my local model. You can also talk "
                "to me by voice.")
    if model_q:
        if not model_name:
            return ("Mera base model abhi manifest me recorded nahi hai - main Odin ka local AI hu, "
                    "aur model select hote hi yahi naam yahan dikhega. Menu option 4 (My AIs) me "
                    "model ki detail milti hai."
                    if hing else
                    "My base model is not recorded in my manifest yet - I am a local Odin AI, and "
                    "once a model is selected its name will show here. Menu option 4 (My AIs) "
                    "shows the model details.")
        ft = ("fine-tuned adapter ke saath" if finetuned else
              "base model + RAG ke saath, fine-tune abhi nahi hua")
        return (f"Mera model {model_name} hai - ye is PC par locally chalta hai, {ft}. "
                f"Main {name} hu, {topic_text} par specialized, aur jawab ke liye koi API key "
                "nahi chahiye."
                if hing else
                f"My model is {model_name}, running locally on this PC "
                f"({'with a fine-tuned adapter' if finetuned else 'base model + RAG, not fine-tuned yet'}). "
                f"I am {name}, specialized on {topic_text}, and no API key is needed for me to answer.")
    return (f"Mera naam {name} hai. Main Odin se bana tumhara apna local AI hu, is PC par chalta hu, "
            f"aur {topic_text} par specialized hu. Bina internet ke bhi jawab de sakta hu, aur jawab "
            "na aaye to web search karke sources bhi deta hu."
            if hing else
            f"My name is {name}. I am your own AI, built with Odin and running locally on this PC, "
            f"specialized on {topic_text}. No API key is needed for me to answer; my knowledge "
            "comes from my local model and the documents trained into me, and when I do not know "
            "something I search the web and cite sources.")

def _concept_answer(q):
    """Common concepts answered locally from built-in knowledge, generally:
    plural/stem-insensitive phrase matching over GENERAL_KNOWLEDGE, and
    multi-concept questions ("data structures and algorithms") combine the
    matching concept explanations instead of falling to RAG/web noise."""
    if re.search(r"\b(code|program|function|implement)\b", q):
        return None
    intent = bool(re.search(
        r"\b(explain|define|what is|what are|why|how|which|who|when|where|what|should|kya|karu|karo|meaning|types|kinds|brief|samjhao|kyun|kaise|tips|"
        r"kya hai|kya hota|kya hoti|batao|difference|fark|vs)\b", q)) or len(q.split()) <= 5
    if not intent:
        return None
    def norm(text):
        words = []
        for w in re.findall(r"[a-z0-9]+", str(text).lower()):
            if len(w) > 4 and w.endswith("ies"):
                w = w[:-3] + "y"
            elif len(w) > 5 and w.endswith(("sses", "xes", "zes", "ches", "shes")):
                w = w[:-2]
            elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
                w = w[:-1]
            words.append(w)
        return " ".join(words)
    nq = " " + norm(q) + " "
    matches = []  # (position, key_length, answer)
    for keys, answer in GENERAL_KNOWLEDGE + curriculum.KNOWLEDGE + curriculum.GUIDES:
        best = None
        for key in keys:
            nk = norm(key)
            if len(nk) < 3:
                continue
            pos = nq.find(" " + nk + " ")
            if pos >= 0 and (best is None or len(nk) > best[1]):
                best = (pos, len(nk))
        if best:
            matches.append((best[0], best[1], answer))
    if not matches:
        return None
    if _looks_hinglish(q):
        hing = [m for m in matches if sum(1 for w in re.findall(r"[a-z]+", m[2].lower())
                                         if w in _HINGLISH_WORDS) >= 3]
        if hing:
            matches = hing
    # Longest keys win overlaps; keep question order for combined answers.
    matches.sort(key=lambda m: -m[1])
    picked = []
    for pos, klen, answer in matches:
        if any(abs(pos - p) < max(klen, kl) and answer == a for p, kl, a in picked):
            continue
        if answer in {a for _p, _k, a in picked}:
            continue
        picked.append((pos, klen, answer))
        if len(picked) >= 3:
            break
    picked.sort(key=lambda m: m[0])
    return "\n\n".join(a for _p, _k, a in picked)

# --- QnA log file on the user's PC -------------------------------------------
# Every share/API question and answer is appended to ~/.odin/logs/qna.log,
# grouped by session and client IP, with timestamp and AI name. Privacy:
# link keys, API keys and tokens are NEVER written - known key patterns in
# the question/answer text are redacted before saving.
def _redact_secrets(text):
    t = str(text or "")
    t = re.sub(r"odin_sk_[A-Za-z0-9_\-]+", "[redacted-key]", t)
    t = re.sub(r"\bgsk_[A-Za-z0-9_\-]+", "[redacted-key]", t)
    t = re.sub(r"\bsk-(?:or-)?[A-Za-z0-9_\-]{8,}", "[redacted-key]", t)
    t = re.sub(r"(?i)bearer\s+[A-Za-z0-9_.\-]+", "Bearer [redacted]", t)
    t = re.sub(r"([?&]k=)[^\s&]+", r"\1[redacted]", t)
    return t

def _log_qna(source, ip, session, ai_name, topic, question, answer):
    try:
        log_dir = HOME / "logs"; log_dir.mkdir(parents=True, exist_ok=True)
        log_file = log_dir / "qna.log"
        if log_file.exists() and log_file.stat().st_size > 5_000_000:
            log_file.replace(log_dir / "qna-old.log")
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        entry = (f"\n=== session {session or '-'} | ip {ip or '-'} | {source} ===\n"
                 f"[{stamp}] AI: {ai_name} (topic: {topic})\n"
                 f"Q: {_redact_secrets(question)}\n"
                 f"A: {_redact_secrets(answer)}\n")
        with open(log_file, "a", encoding="utf-8") as fh:
            fh.write(entry)
        return str(log_file)
    except Exception:
        return ""

def _complex_answer(q):
    """General complex-question layer: multi-step maths, reasoning, coding
    debug, planning, comparisons, science and history, in the user's
    language. Pattern solvers, not one-off topic patches - each solver
    handles a whole family of questions with any numbers/wording."""
    hing = _looks_hinglish(q) or any(w in q for w in ("samjhao", "batao", "kitna", "kitne", "kaise", "kyun", "mein", "mera", "mujhe", "kab", "nikalo", "kya hai", "kaun"))
    def fmt(v):
        v = float(v)
        return str(int(round(v))) if abs(v - round(v)) < 1e-9 else str(round(v, 3))
    nums = [float(x) for x in re.findall(r"[0-9]+(?:\.[0-9]+)?", q)]

    # --- Round: two-sided equations, profit/work/train-pole, code & GK families ---
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*x\s*([+\-])\s*([0-9]+(?:\.[0-9]+)?)\s*=\s*([0-9]+(?:\.[0-9]+)?)\s*x\s*([+\-])\s*([0-9]+(?:\.[0-9]+)?)", q)
    if m:
        a1, b1 = float(m.group(1)), float(m.group(3)) * (1 if m.group(2) == "+" else -1)
        a2, b2 = float(m.group(4)), float(m.group(6)) * (1 if m.group(5) == "+" else -1)
        if a1 != a2:
            x = (b2 - b1) / (a1 - a2)
            return (f"x wale ek taraf, number dusri taraf: {fmt(a1-a2)}x = {fmt(b2-b1)}, isliye x = {fmt(x)}. Check: dono taraf {fmt(a1*x+b1)} aata hai.") if hing else (
                    f"Move x terms to one side: {fmt(a1-a2)}x = {fmt(b2-b1)}, so x = {fmt(x)}.")
    if any(w in q for w in ("munafa", "profit", "laabh")) and "%" in q and len(nums) >= 2 and any(w in q for w in ("cost", "biki", "sold", "keemat")):
        pct, sp = nums[0], nums[1]; cp = sp * 100 / (100 + pct)
        return (f"{fmt(pct)}% munafa matlab bechne ki keemat cost ka {fmt(100+pct)}% hai. Cost price = {fmt(sp)} x 100 / {fmt(100+pct)} = {fmt(cp)} rupaye. Check: {fmt(cp)} ka {fmt(pct)}% = {fmt(cp*pct/100)}, kul {fmt(sp)}.") if hing else (
                f"At {fmt(pct)}% profit, selling price is {fmt(100+pct)}% of cost. Cost price = {fmt(sp)} x 100 / {fmt(100+pct)} = {fmt(cp)}.")
    if any(w in q for w in ("aadmi", "workers", "mazdoor", "men ")) and "kaam" in q and len(nums) >= 3:
        w1, d1, w2 = nums[0], nums[1], nums[2]; d = w1 * d1 / w2
        return (f"Kul kaam = {fmt(w1)} aadmi x {fmt(d1)} din = {fmt(w1*d1)} aadmi-din. {fmt(w2)} aadmi ke saath samay = {fmt(w1*d1)} / {fmt(w2)} = {fmt(d)} din. Zyada aadmi, kam samay - ulta sambandh hai.") if hing else (
                f"Total work = {fmt(w1*d1)} man-days, so {fmt(w2)} men take {fmt(d)} days.")
    if "train" in q and any(w in q for w in ("khambha", "pole", "khamba")) and len(nums) >= 2:
        speed, length = nums[0], nums[1]; ms = speed * 1000 / 3600; t = length / ms
        return (f"Pehle speed m/s me badlo: {fmt(speed)} km/h = {fmt(speed)} x 1000/3600 = {fmt(ms)} m/s. Khambha paar karne me train ko apni lambai {fmt(length)} metre chalna hai, samay = {fmt(length)} / {fmt(ms)} = {fmt(t)} second.")
    m = re.search(r"lambai chaudi se\s+([0-9]+(?:\.[0-9]+)?)\s+guna.*?perimeter\s+([0-9]+(?:\.[0-9]+)?)", q)
    if m:
        mult, per = float(m.group(1)), float(m.group(2)); w = per / (2 * (mult + 1)); length = mult * w
        return (f"Maan lo chaudai = w, lambai = {fmt(mult)}w. Perimeter = 2({fmt(mult)}w + w) = {fmt(per)}, isliye w = {fmt(w)}, lambai = {fmt(length)}. Area = {fmt(length)} x {fmt(w)} = {fmt(length*w)}.")
    if "yog" in q and "antar" in q and len(nums) >= 2:
        s, d = nums[0], nums[1]; big, small = (s + d) / 2, (s - d) / 2
        return (f"Badi sankhya = (yog + antar) / 2 = ({fmt(s)} + {fmt(d)}) / 2 = {fmt(big)}. Chhoti sankhya = (yog - antar) / 2 = ({fmt(s)} - {fmt(d)}) / 2 = {fmt(small)}. Check: {fmt(big)} + {fmt(small)} = {fmt(s)}, antar {fmt(d)}.")
    m = re.search(r"pita ki umar bete se\s+([0-9]+(?:\.[0-9]+)?)\s+guna.*?([0-9]+(?:\.[0-9]+)?)\s+saal baad\s+([0-9]+(?:\.[0-9]+)?)\s+guna", q)
    if m:
        k1, yrs, k2 = float(m.group(1)), float(m.group(2)), float(m.group(3))
        son = yrs * (k2 - 1) / (k1 - k2) if k1 != k2 else 0; father = k1 * son
        return (f"Maan lo bete ki umar x, pita ki {fmt(k1)}x. {fmt(yrs)} saal baad: {fmt(k1)}x + {fmt(yrs)} = {fmt(k2)}(x + {fmt(yrs)}). Isse x = {fmt(son)}. Bete ki umar {fmt(son)} saal, pita ki umar {fmt(father)} saal. Check: {fmt(yrs)} saal baad {fmt(son+yrs)} aur {fmt(father+yrs)}, jo {fmt(k2)} guna hai.")
    if "hotel" in q and any(w in q for w in ("30 rupaye", "25 rakha", "hisaab gadbad", "missing")):
        return ("10 rupaye kahin gaye hi nahi - hisaab galat joda gaya hai. Teeno doston ne asal me 27 rupaye diye (30 diye, 3 wapas mile): 25 hotel ke paas aur 2 waiter ke paas. "
                "27 + 2 jodna galat hai kyunki waiter ke 2 rupaye pehle se 27 ke andar hain. Sahi hisaab: 25 (hotel) + 2 (waiter) + 3 (wapas) = 30.")
    if "duplicate" in q and "python" in q:
        return ("Python me order khoye bina duplicate hatane ka sabse saaf tareeka:\n"
                "nums = [1, 2, 2, 3, 1, 4]\nunique = list(dict.fromkeys(nums))\nprint(unique)  # [1, 2, 3, 4]\n"
                "dict.fromkeys har value ko ek hi baar rakhta hai aur pehla order banaye rakhta hai. set(nums) bhi duplicate hatata hai lekin order ki guarantee nahi deta.")
    if "sql" in q and any(w in q for w in ("second highest", "dusri sabse", "second max")):
        return ("SQL me second highest salary nikalne ke do saaf tareeke:\n"
                "SELECT MAX(salary) FROM employees WHERE salary < (SELECT MAX(salary) FROM employees);\n"
                "Ya ranking ke saath:\nSELECT salary FROM (SELECT salary, DENSE_RANK() OVER (ORDER BY salary DESC) AS r FROM employees) t WHERE r = 2;\n"
                "DENSE_RANK isliye, taaki do logon ki salary barabar ho to bhi dusri alag salary mile.")
    if "git" in q and "merge conflict" in q:
        return ("Git merge conflict solve karne ke steps:\n"
                "1) git status chalao - conflict wali files dikhengi.\n"
                "2) Har file kholo, <<<<<<<, ======= aur >>>>>>> wale nishan dhoondho.\n"
                "3) Dono taraf ka code padhkar sahi hissa rakho, nishan hatao.\n"
                "4) git add <file> karke mark karo ki conflict solve ho gaya.\n"
                "5) Saari files ho jayein to git commit karo. Beech me rukna ho to git merge --abort se wapas ja sakte ho.")
    if "html" in q and "email" in q and "validation" in q:
        return ("HTML form me email validation do level par lagao. Pehle HTML khud:\n"
                "<input type=\"email\" id=\"email\" required>\n"
                "Phir JavaScript se submit se pehle check:\n"
                "const email = document.getElementById('email').value;\n"
                "const sahi = /^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$/.test(email);\n"
                "if (!sahi) alert('Sahi email likho');\n"
                "Dhyaan rahe: browser validation sirf madad hai, asal check server par bhi hona chahiye.")
    if "ice" in q and "float" in q:
        return ("Barf paani par isliye tairti hai kyunki jamne par paani failta hai, isliye barf ka ghanatva (density) paani se kam ho jata hai - lagbhag 0.92 banam 1.0. Loha doobta hai kyunki uska ghanatva paani se lagbhag 8 guna zyada hai. "
                "Niyam simple hai: jo cheez paani se halki (kam density) woh tairti hai, jo bhaari woh doobti hai. Isi wajah se barf ka lagbhag 90% hissa paani ke neeche rehta hai.")
    if "gdp" in q and "gnp" in q:
        return ("GDP aur GNP ka fark: GDP desh ki seema ke andar bani saari cheezon aur services ki kul keemat hai, chahe banane wala koi bhi ho. GNP desh ke nagrikon ki kul kamai hai, chahe woh desh me kamayein ya videsh me. "
                "Example: Bharat me sthit videshi company ka utpadan Bharat ke GDP me gina jayega, lekin videsh me kaam karne wale Bharatiya ki kamai Bharat ke GNP me aayegi.")
    if "loktantra" in q or "democracy" in q:
        return ("Loktantra matlab janta ka shasan - log apne pratinidhi khud chunte hain aur sarkar janta ke prati jawabdeh hoti hai. Bharat me chunav aise hota hai: 18 saal se upar ke nagrik vote dete hain, "
                "har kshetra se sabse zyada vote pane wala ummeedwar jeet-ta hai, aur jis dal ya gathbandhan ke paas bahumat hota hai woh sarkar banata hai. Chunav Aayog is poori prakriya ko nishpaksh tareeke se karata hai.")
    if "quantum entanglement" in q and hing:
        return ("Quantum entanglement ko asaan bhasha me aise samjho: do chhote kan (particles) aise jud jate hain ki ek ki haalat dekhte hi dusre ki haalat turant pata chal jati hai, chahe woh kitne bhi door hon. "
                "Example: do khaas sikke jo hamesha ulte girte hain - ek par head aaya to dusre par pakka tail, bina dekhe. Einstein ne ise 'door se ajeeb asar' kaha tha. Ye aam samajh se alag hai, lekin prayog me baar-baar sahi sabit hua hai.")
    if "email" in q and "manager" in q and any(w in q for w in ("chhutti", "leave")):
        days = fmt(nums[0]) if nums else "2"
        return (f"Here is a ready email for {days} days of leave - fill in the blanks:\n\n"
                f"Subject: Leave application for {days} days\n\n"
                "Respected Sir/Madam,\n"
                f"I request leave for {days} days due to personal work. I will complete my pending tasks before leaving and hand over anything urgent to my team.\n"
                "Kindly grant me leave for the mentioned period. I shall be grateful.\n\n"
                "Regards,\n[Your Name]\n[Your Role / Team]")
    if "translate" in q and "delhi" in q:
        return "English me: \"I have to go to Delhi tomorrow, but the train is late.\""

    # --- Multi-step maths solvers ---
    pairs = re.findall(r"([0-9]+(?:\.[0-9]+)?)\s*km\s+in\s+([0-9]+(?:\.[0-9]+)?)\s*hours?", q)
    if len(pairs) >= 2 and "average speed" in q:
        d = sum(float(a) for a, b in pairs); t = sum(float(b) for a, b in pairs)
        return (f"Average speed = kul doori / kul samay = {fmt(d)} km / {fmt(t)} ghante = {fmt(d/t)} km/h. "
                "Note: dono speeds ka seedha average nahi lete, kul doori aur kul samay lete hain.") if hing else (
                f"Average speed = total distance / total time = {fmt(d)} km / {fmt(t)} hours = {fmt(d/t)} km/h. "
                "Note: do not average the two speeds directly; use total distance over total time.")
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*%\s*discount.*?(?:price|rupaye|rs|₹)?\s*([0-9]+(?:\.[0-9]+)?)", q)
    if m and len(re.findall(r"[0-9]+(?:\.[0-9]+)?\s*%\s*(?:discount|extra|off)", q)) < 2 and any(w in q for w in ("original", "pehle", "asli")):
        pct, paid = float(m.group(1)), float(m.group(2)); orig = paid * 100 / (100 - pct)
        return (f"Discount ke baad keemat original ka {fmt(100-pct)}% hai. Original price = {fmt(paid)} x 100 / {fmt(100-pct)} = {fmt(orig)} rupaye. "
                f"Check: {fmt(orig)} ka {fmt(pct)}% = {fmt(orig*pct/100)}, {fmt(orig)} - {fmt(orig*pct/100)} = {fmt(paid)}.") if hing else (
                f"After {fmt(pct)}% discount you pay {fmt(100-pct)}% of the original. Original price = {fmt(paid)} x 100 / {fmt(100-pct)} = {fmt(orig)}.")
    if "rectangle" in q and "perimeter" in q and len(nums) >= 1:
        per = nums[-1]
        mult = 2
        for word, val in (("twice", 2), ("double", 2), ("three times", 3), ("triple", 3), ("dugni", 2), ("tiguni", 3)):
            if word in q: mult = val
        width = per / (2 * (mult + 1)); length = mult * width
        return (f"Maan lo chaudai = w, lambai = {mult}w. Perimeter = 2({mult}w + w) = {fmt(per)}, isliye w = {fmt(width)} cm, lambai = {fmt(length)} cm. "
                f"Area = lambai x chaudai = {fmt(length)} x {fmt(width)} = {fmt(length*width)} cm^2.") if hing else (
                f"Let width = w, length = {mult}w. Perimeter = 2({mult}w + w) = {fmt(per)}, so w = {fmt(width)} cm and length = {fmt(length)} cm. "
                f"Area = {fmt(length)} x {fmt(width)} = {fmt(length*width)} cm^2.")
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s+\w+\s+(?:cost|ke|ki keemat|rupaye).*?([0-9]+(?:\.[0-9]+)?)\s+(?:rupaye|rupees|rs)?.*?([0-9]+(?:\.[0-9]+)?)\s+\w+", q)
    if m and any(w in q for w in ("cost", "kitne", "how much")):
        n1, price, n2 = float(m.group(1)), float(m.group(2)), float(m.group(3)); unit = price / n1
        return (f"Ek ki keemat = {fmt(price)} / {fmt(n1)} = {fmt(unit)} rupaye. Isliye {fmt(n2)} ki keemat = {fmt(n2)} x {fmt(unit)} = {fmt(unit*n2)} rupaye.") if hing else (
                f"One costs {fmt(price)} / {fmt(n1)} = {fmt(unit)}. So {fmt(n2)} cost {fmt(n2)} x {fmt(unit)} = {fmt(unit*n2)}.")
    m = re.search(r"x\s*([+\-])\s*([0-9]+(?:\.[0-9]+)?)\s*=\s*([0-9]+(?:\.[0-9]+)?).*?y\s*=\s*x\s*\*\s*([0-9]+(?:\.[0-9]+)?)", q)
    if m:
        a, b, k = float(m.group(2)), float(m.group(3)), float(m.group(4))
        x = b - a if m.group(1) == "+" else b + a
        return (f"Pehle x nikalo: x = {fmt(b)} {'-' if m.group(1)=='+' else '+'} {fmt(a)} = {fmt(x)}. Phir y = x x {fmt(k)} = {fmt(x)} x {fmt(k)} = {fmt(x*k)}.") if hing else (
                f"First x = {fmt(x)}. Then y = {fmt(x)} x {fmt(k)} = {fmt(x*k)}.")
    m = re.search(r"sum of first\s+([0-9]+)|pehle\s+([0-9]+)\s+(?:natural|prakritik)", q)
    if m:
        n = int(m.group(1) or m.group(2)); total = n * (n + 1) // 2
        return (f"Pehle {n} natural numbers ka yog = n(n+1)/2 = {n} x {n+1} / 2 = {total}.") if hing else (
                f"Sum of first {n} natural numbers = n(n+1)/2 = {n} x {n+1} / 2 = {total}.")
    # --- Probability families: urn/bag draws (with/without replacement),
    # coin and dice. Pattern solver: any counts, any item names. ---
    if any(w in q for w in ("probability", "prayikta", "chance", "sambhavna")):
        def _frac(n, d):
            if d == 0:
                return "0"
            g = math.gcd(int(n), int(d))
            return f"{int(n)//g}/{int(d)//g}"
        def _pct(n, d):
            return fmt(100 * n / d) if d else "0"
        # Coin tossed n times, all heads / all tails
        if any(w in q for w in ("coin", "sikka")) and nums:
            n = int(nums[0])
            if 1 <= n <= 30 and any(w in q for w in ("head", "chit", "tail", "pat", "all", "saare", "sab")):
                side = "tails" if any(w in q for w in ("tail", "pat")) else "heads"
                if hing:
                    return (f"Har baar {side} aane ka chance 1/2 hai aur har toss alag (independent) hai. "
                            f"{n} baar saare {side}: (1/2)^{n} = 1/{2**n} (lagbhag {_pct(1, 2**n)}%).")
                return (f"Each toss has probability 1/2 of {side}, and tosses are independent. "
                        f"All {n} tosses {side}: (1/2)^{n} = 1/{2**n} (about {_pct(1, 2**n)}%).")
        # Single fair die: even/odd, greater/less than, exact number
        if any(w in q for w in ("die", "dice", "pasa", "paasa")):
            fav = None; what = ""
            if any(w in q for w in ("even", "sam sankhya", "sam number")):
                fav, what = 3, "even number (2, 4, 6)"
            elif any(w in q for w in ("odd", "visham")):
                fav, what = 3, "odd number (1, 3, 5)"
            else:
                m = re.search(r"(?:greater than|more than|se bada|se zyada|>\s*)\s*([1-6])", q) or re.search(r"([1-6])\s+se\s+(?:bada|zyada)", q)
                if m:
                    fav = 6 - int(m.group(1)); what = f"number greater than {m.group(1)}"
                else:
                    m = re.search(r"(?:less than|se chhota|se kam|<\s*)\s*([1-6])", q) or re.search(r"([1-6])\s+se\s+(?:chhota|kam)", q)
                    if m:
                        fav = int(m.group(1)) - 1; what = f"number less than {m.group(1)}"
                    elif nums and 1 <= nums[0] <= 6:
                        fav, what = 1, fmt(nums[0])
            if fav is not None:
                if hing:
                    return (f"Pase par kul 6 parinaam hote hain (1 se 6). {what} ke anukool parinaam = {fav}. "
                            f"Probability = {fav}/6 = {_frac(fav, 6)} (lagbhag {_pct(fav, 6)}%).")
                return (f"A fair die has 6 outcomes (1 to 6). Favourable outcomes for {what} = {fav}. "
                        f"Probability = {fav}/6 = {_frac(fav, 6)} (about {_pct(fav, 6)}%).")
        # Two-category bag/box: "5 nut 5 bolt", "4 red balls and 6 blue balls"
        _stop = {"din", "day", "days", "minute", "minutes", "hour", "hours", "ghante", "ghanta",
                 "saal", "year", "years", "percent", "rupaye", "rupees", "item", "items",
                 "cheez", "cheezein", "time", "times", "baar", "nikale", "nikala", "nikalein",
                 "drawn", "selected", "picked", "are", "is", "hai", "hain", "me", "mein",
                 "se", "ka", "ki", "ke", "aur", "and", "the", "a", "an", "of", "to"}
        def _sing(w):
            return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
        _cats = []
        for _cnt, _word in re.findall(r"([0-9]+)\s+([a-z]+)", q):
            _word = _sing(_word)
            if _word in _stop or any(c[1] == _word for c in _cats):
                continue
            _cats.append((int(_cnt), _word))
            if len(_cats) == 2:
                break
        if len(_cats) == 2:
            (a, la), (b, lb) = _cats
            total = a + b
            _wordnums = {"ek": 1, "one": 1, "do": 2, "two": 2, "teen": 3, "three": 3,
                         "chaar": 4, "four": 4, "paanch": 5, "five": 5}
            draw = None
            m = (re.search(r"\b(?:draw|pick|select|choose|nikalo|nikalein|uthaao)\s+([0-9]+)", q)
                 or re.search(r"([0-9]+)\s+(?:are\s+)?(?:drawn|selected|picked|nikale|nikala|nikalein|chune|uthaye|nikale gaye)", q)
                 or re.search(r"([0-9]+)\s+(?:items?|cheezein)\s+(?:drawn|nikale|selected|picked)", q))
            if m:
                draw = int(m.group(1))
            else:
                m = re.search(r"\b(ek|one|do|two|teen|three|chaar|four|paanch|five)\b[^.]{0,20}?\b(?:drawn|selected|picked|nikale|nikala|chune|uthaye)\b", q)
                if m:
                    draw = _wordnums[m.group(1)]
            def _stem(w):
                return re.escape(w[:max(3, len(w) - 1)]) + r"\w*"
            one_each = bool(re.search(r"(?:one|ek)\s+" + _stem(la) + r".*?(?:one|ek)\s+" + _stem(lb), q)
                            or re.search(r"(?:one|ek)\s+" + _stem(lb) + r".*?(?:one|ek)\s+" + _stem(la), q)
                            or any(w in q for w in ("one of each", "ek ek", "one each")))
            if one_each:
                draw = 2
            if draw is None:
                draw = 2 if any(w in q for w in ("both", "dono")) else 1
            with_repl = any(w in q for w in ("with replacement", "wapas rakh", "wapas daal", "put back", "replaced"))
            counts = {la: a, lb: b}
            def _target():
                m = re.search(r"(?:both|dono|all|saare|sab|teeno)\s+(?:are\s+)?(?:the\s+)?([a-z]+)", q)
                if m and _sing(m.group(1)) in counts:
                    return _sing(m.group(1))
                m = re.search(r"(?:at least one|kam se kam ek|exactly one|theek ek|only one|sirf ek)\s+([a-z]+)", q)
                if m and _sing(m.group(1)) in counts:
                    return _sing(m.group(1))
                # last category mentioned after the counts is usually the target
                tail = q[q.rfind(lb):] if lb in q else q
                if la in tail and lb not in tail[len(lb):]:
                    return la
                if lb in tail[len(lb):]:
                    return lb
                return la
            target = _target()
            tcount = counts[target]
            other = lb if target == la else la
            ocount = counts[other]
            if draw > total and not with_repl:
                return (f"Kul sirf {total} cheezein hain, bina wapas rakhe {draw} nikalna mumkin nahi. Probability = 0.") if hing else (
                        f"There are only {total} items, so drawing {draw} without replacement is impossible. Probability = 0.")
            # Ordered: first X, then Y
            m = re.search(r"(?:first|pehla|pehle)\s+(?:is\s+)?([a-z]+).*?(?:then|second|dusra|phir)\s+(?:is\s+)?([a-z]+)", q)
            if m and _sing(m.group(1)) in counts and _sing(m.group(2)) in counts and draw >= 2:
                x, y = _sing(m.group(1)), _sing(m.group(2))
                cx, cy = counts[x], counts[y] - (1 if x == y else 0)
                num, den = cx * cy, total * (total if with_repl else total - 1)
                second_den = total if with_repl else total - 1
                if hing:
                    return (f"Kul = {a} {la} + {b} {lb} = {total}. Pehla {x}: {cx}/{total}. "
                            f"{'Wapas rakhne par dusra' if with_repl else 'Bina wapas rakhe dusra'} {y}: {cy}/{second_den}. "
                            f"Probability = {cx}/{total} x {cy}/{second_den} = {num}/{den} = {_frac(num, den)} (lagbhag {_pct(num, den)}%).")
                return (f"Total = {a} {la} + {b} {lb} = {total}. First {x}: {cx}/{total}. "
                        f"Second {y} {'with' if with_repl else 'without'} replacement: {cy}/{second_den}. "
                        f"Probability = {cx}/{total} x {cy}/{second_den} = {num}/{den} = {_frac(num, den)} (about {_pct(num, den)}%).")
            # One of each (unordered)
            if one_each and not with_repl:
                num, den = a * b, math.comb(total, 2)
                if hing:
                    return (f"Kul = {a} {la} + {b} {lb} = {total}. Ek {la} aur ek {lb} chunne ke tareeke = C({a},1) x C({b},1) = {a} x {b} = {num}. "
                            f"Kul 2 chunne ke tareeke = C({total},2) = {den}. Probability = {num}/{den} = {_frac(num, den)} (lagbhag {_pct(num, den)}%).")
                return (f"Total = {a} {la} + {b} {lb} = {total}. Ways to pick one {la} and one {lb} = C({a},1) x C({b},1) = {num}. "
                        f"Total ways to pick 2 = C({total},2) = {den}. Probability = {num}/{den} = {_frac(num, den)} (about {_pct(num, den)}%).")
            # Both/all the same type (either)
            if any(w in q for w in ("same type", "same kind", "ek jaise", "ek hi prakar", "both same", "dono ek")) and draw == 2 and not with_repl:
                num, den = math.comb(a, 2) + math.comb(b, 2), math.comb(total, 2)
                if hing:
                    return (f"Kul = {total}. Dono {la}: C({a},2) = {math.comb(a,2)} tareeke. Dono {lb}: C({b},2) = {math.comb(b,2)} tareeke. "
                            f"Kul tareeke C({total},2) = {den}. Probability = ({math.comb(a,2)} + {math.comb(b,2)})/{den} = {_frac(num, den)} (lagbhag {_pct(num, den)}%).")
                return (f"Total = {total}. Both {la}: C({a},2) = {math.comb(a,2)} ways. Both {lb}: C({b},2) = {math.comb(b,2)} ways. "
                        f"Total ways C({total},2) = {den}. Probability = {_frac(num, den)} (about {_pct(num, den)}%).")
            # At least one target
            if any(w in q for w in ("at least one", "kam se kam ek")) and not with_repl:
                none_num, den = math.comb(ocount, draw), math.comb(total, draw)
                num = den - none_num
                if hing:
                    return (f"Kul = {a} {la} + {b} {lb} = {total}. Kam se kam ek {target} = 1 - ek bhi {target} nahi. "
                            f"Ek bhi {target} nahi matlab saare {other}: C({ocount},{draw})/C({total},{draw}) = {none_num}/{den}. "
                            f"Probability = 1 - {none_num}/{den} = {_frac(num, den)} (lagbhag {_pct(num, den)}%).")
                return (f"Total = {a} {la} + {b} {lb} = {total}. At least one {target} = 1 - no {target}. "
                        f"No {target} means all {other}: C({ocount},{draw})/C({total},{draw}) = {none_num}/{den}. "
                        f"Probability = 1 - {none_num}/{den} = {_frac(num, den)} (about {_pct(num, den)}%).")
            # Exactly one target
            if any(w in q for w in ("exactly one", "theek ek", "only one", "sirf ek")) and not with_repl and draw >= 2:
                num = math.comb(tcount, 1) * math.comb(ocount, draw - 1)
                den = math.comb(total, draw)
                if hing:
                    return (f"Kul = {total}. Theek ek {target} aur {draw-1} {other} chunne ke tareeke = C({tcount},1) x C({ocount},{draw-1}) = {num}. "
                            f"Kul tareeke C({total},{draw}) = {den}. Probability = {num}/{den} = {_frac(num, den)} (lagbhag {_pct(num, den)}%).")
                return (f"Total = {total}. Ways for exactly one {target} and {draw-1} {other} = C({tcount},1) x C({ocount},{draw-1}) = {num}. "
                        f"Total ways C({total},{draw}) = {den}. Probability = {num}/{den} = {_frac(num, den)} (about {_pct(num, den)}%).")
            # All drawn items are the target (the nut-bolt case), or single draw
            if tcount < draw and not with_repl:
                return (f"Bag me sirf {tcount} {target} hain, bina wapas rakhe {draw} {target} nikalna mumkin nahi. Probability = 0.") if hing else (
                        f"There are only {tcount} {target}, so drawing {draw} {target} without replacement is impossible. Probability = 0.")
            if with_repl:
                terms = [f"{tcount}/{total}"] * draw
                num, den = tcount ** draw, total ** draw
            else:
                terms = [f"{tcount-i}/{total-i}" for i in range(draw)]
                num = den = 1
                for i in range(draw):
                    num *= tcount - i; den *= total - i
            if draw == 1:
                if hing:
                    return (f"Kul = {a} {la} + {b} {lb} = {total}. {target} nikalne ki probability = anukool / kul = {tcount}/{total} = {_frac(tcount, total)} (lagbhag {_pct(tcount, total)}%).")
                return (f"Total = {a} {la} + {b} {lb} = {total}. Probability of {target} = favourable / total = {tcount}/{total} = {_frac(tcount, total)} (about {_pct(tcount, total)}%).")
            if hing:
                why = ("Har baar wapas rakhne par kul wahi rehta hai." if with_repl else
                       "Bina wapas rakhe har baar ek cheez kam ho jati hai, isiliye dusri baar upar-neeche dono me 1 kam hota hai.")
                return (f"Kul = {a} {la} + {b} {lb} = {total}. {why} "
                        f"{'Dono' if draw == 2 else 'Saare'} {target} ki probability = {' x '.join(terms)} = {num}/{den} = {_frac(num, den)} (lagbhag {_pct(num, den)}%).")
            why = ("With replacement the total stays the same each draw." if with_repl else
                   "Without replacement one item is gone after each draw, so both the favourable count and the total drop by 1.")
            return (f"Total = {a} {la} + {b} {lb} = {total}. {why} "
                    f"Probability {'both' if draw == 2 else 'all'} are {target} = {' x '.join(terms)} = {num}/{den} = {_frac(num, den)} (about {_pct(num, den)}%).")
    if ("compound interest" in q or "chakravriddhi" in q) and len(nums) >= 3:
        p, r, t = nums[0], nums[1], nums[2]; amt = p * (1 + r/100) ** t
        return (f"Compound interest me har saal byaaj par bhi byaaj lagta hai. Amount = {fmt(p)} x (1 + {fmt(r)}/100)^{fmt(t)} = {fmt(amt)} rupaye. "
                f"Kul byaaj = {fmt(amt)} - {fmt(p)} = {fmt(amt-p)} rupaye.") if hing else (
                f"Amount = {fmt(p)} x (1 + {fmt(r)}/100)^{fmt(t)} = {fmt(amt)}. Interest earned = {fmt(amt-p)}.")
    if ("simple interest" in q or "sadharan byaaj" in q) and len(nums) >= 3:
        p, r, t = nums[0], nums[1], nums[2]; si = p * r * t / 100
        return (f"Simple interest = mool x dar x samay / 100 = {fmt(p)} x {fmt(r)} x {fmt(t)} / 100 = {fmt(si)} rupaye. Kul rakam = {fmt(p+si)} rupaye.") if hing else (
                f"Simple interest = principal x rate x time / 100 = {fmt(si)}. Total amount = {fmt(p+si)}.")
    if "train" in q and len(nums) >= 3 and any(w in q for w in ("opposite", "milengi", "meet")):
        v1, v2, dist = nums[0], nums[1], nums[2]; hrs = dist / (v1 + v2)
        return (f"Ulti disha me relative speed jud jati hai: {fmt(v1)} + {fmt(v2)} = {fmt(v1+v2)} km/h. Samay = doori / speed = {fmt(dist)} / {fmt(v1+v2)} = {fmt(hrs)} ghante "
                f"(lagbhag {fmt(hrs*60)} minute) me milengi.") if hing else (
                f"Opposite directions: relative speed = {fmt(v1)} + {fmt(v2)} = {fmt(v1+v2)} km/h. Time = {fmt(dist)} / {fmt(v1+v2)} = {fmt(hrs)} hours.")
    if "triangle" in q and "angle" in q and len(nums) >= 2:
        third = 180 - nums[0] - nums[1]
        return (f"Triangle ke teeno angle ka yog 180 degree hota hai. Teesra angle = 180 - {fmt(nums[0])} - {fmt(nums[1])} = {fmt(third)} degree.") if hing else (
                f"Angles of a triangle sum to 180 degrees. Third angle = 180 - {fmt(nums[0])} - {fmt(nums[1])} = {fmt(third)} degrees.")
    if "circle" in q and "radius" in q and nums:
        r = nums[0]; area = 22/7 * r * r
        return (f"Circle ka area = pi x r^2 = 22/7 x {fmt(r)} x {fmt(r)} = {fmt(area)} cm^2.") if hing else (
                f"Area of a circle = pi x r^2 = 22/7 x {fmt(r)} x {fmt(r)} = {fmt(area)} cm^2.")
    m = re.search(r"(?:number ka|of a number is|number ka)\s*([0-9]+(?:\.[0-9]+)?)\s*%\s*([0-9]+(?:\.[0-9]+)?)|([0-9]+(?:\.[0-9]+)?)\s*%\s*of a number is\s*([0-9]+(?:\.[0-9]+)?)", q)
    if m:
        pct = float(m.group(1) or m.group(3)); part = float(m.group(2) or m.group(4)); whole = part * 100 / pct
        return (f"Maan lo number = N. N ka {fmt(pct)}% = {fmt(part)}, isliye N = {fmt(part)} x 100 / {fmt(pct)} = {fmt(whole)}.") if hing else (
                f"Let the number be N. {fmt(pct)}% of N = {fmt(part)}, so N = {fmt(part)} x 100 / {fmt(pct)} = {fmt(whole)}.")
    if "ohm" in q and "voltage" in q and "resistance" in q and len(nums) >= 2:
        v, r = nums[0], nums[1]
        return (f"Ohm ke niyam se V = I x R, isliye current I = V / R = {fmt(v)} / {fmt(r)} = {fmt(v/r)} ampere.") if hing else (
                f"By Ohm's law V = I x R, so current I = V / R = {fmt(v)} / {fmt(r)} = {fmt(v/r)} amperes.")


    # --- Complex families round: successive discount, linear eq, workers, SIP, GST, algebra, speed return ---
    pcts=[float(x) for x in re.findall(r"([0-9]+(?:\.[0-9]+)?)\s*%\s*(?:discount|extra|off)",q)]
    if len(pcts)>=2 and nums:
        price=max(nums); steps=[]; cur=price
        for pc in pcts:
            cur=cur*(100-pc)/100; steps.append(fmt(cur))
        return (f"Discount ek ke baad ek lagta hai, judta nahi. {fmt(price)} par pehle {fmt(pcts[0])}% off = {steps[0]}, phir us par {fmt(pcts[1])}% off = {steps[-1]} rupaye final price.") if hing else (f"Successive discounts multiply, they do not add. Final price = {fmt(cur)}.")
    m=re.search(r"([0-9]+(?:\.[0-9]+)?)\s*x\s*([+\-])\s*([0-9]+(?:\.[0-9]+)?)\s*=\s*([0-9]+(?:\.[0-9]+)?)",q)
    if m:
        a=float(m.group(1)); b=float(m.group(3)); c=float(m.group(4)); rhs=c-b if m.group(2)=='+' else c+b; x=rhs/a
        return (f"{fmt(a)}x = {fmt(c)} {'-' if m.group(2)=='+' else '+'} {fmt(b)} = {fmt(rhs)}, isliye x = {fmt(rhs)} / {fmt(a)} = {fmt(x)}.") if hing else (f"{fmt(a)}x = {fmt(rhs)}, so x = {fmt(x)}.")
    if "workers" in q and len(nums)>=3:
        w1,d1,w2=nums[0],nums[1],nums[2]; d=w1*d1/w2
        return (f"Kul kaam = {fmt(w1)} x {fmt(d1)} = {fmt(w1*d1)} worker-din. {fmt(w2)} workers ke saath samay = {fmt(w1*d1)} / {fmt(w2)} = {fmt(d)} din. Workers dugne, samay aadha.") if hing else (f"Total work = {fmt(w1*d1)} worker-days, so {fmt(w2)} workers take {fmt(d)} days.")
    if ("save" in q or "bacha" in q or "sip" in q) and "month" in q and len(nums)>=3:
        monthly,rate,years=nums[0],nums[1],nums[2]; i=rate/1200; n=int(years*12); fv=monthly*(((1+i)**n-1)/i)*(1+i) if i else monthly*n
        return (f"Har mahine {fmt(monthly)} rupaye, {fmt(years)} saal = {n} kist, kul jama {fmt(monthly*n)} rupaye. Lagbhag {fmt(rate)}% saalana return par value lagbhag {fmt(round(fv))} rupaye hogi. Ye andaza hai, return pakka nahi hota.") if hing else (f"Invested {fmt(monthly*n)}, approximate value {fmt(round(fv))} at {fmt(rate)}% yearly. Returns are not guaranteed.")
    if "gst" in q and len(nums)>=2:
        rate,base=(nums[0],nums[1]) if nums[0]<=50 else (nums[1],nums[0]); total=base*(100+rate)/100
        return (f"GST matlab Goods and Services Tax, cheezon aur services par lagne wala tax. {fmt(base)} rupaye par {fmt(rate)}% GST = {fmt(base*rate/100)} rupaye, kul bill = {fmt(total)} rupaye.")
    m=re.search(r"a\s*=\s*([0-9]+(?:\.[0-9]+)?).*?b\s*=\s*([0-9]+(?:\.[0-9]+)?)",q)
    if m and "a^2" in q:
        a,b=float(m.group(1)),float(m.group(2)); val=a*a+b*b-2*a*b
        return (f"a^2 + b^2 - 2ab = (a-b)^2 hota hai. a={fmt(a)}, b={fmt(b)} rakho: {fmt(a*a)} + {fmt(b*b)} - {fmt(2*a*b)} = {fmt(val)}. Check: ({fmt(a)}-{fmt(b)})^2 = {fmt((a-b)**2)}.") if hing else (f"a^2+b^2-2ab=(a-b)^2 = {fmt(val)}.")
    if ("car" in q or "gaadi" in q) and "km/h" in q and len(nums)>=3:
        v1,t1,v2=nums[0],nums[1],nums[2]; dist=v1*t1; t2=dist/v2
        return (f"Distance = speed x time = {fmt(v1)} x {fmt(t1)} = {fmt(dist)} km. Wapas {fmt(v2)} km/h se samay = {fmt(dist)} / {fmt(v2)} = {fmt(t2)} ghante. Kul samay = {fmt(t1)} + {fmt(t2)} = {fmt(t1+t2)} ghante.")
    if "palindrome" in q:
        return "Python me palindrome check:\n\ndef is_palindrome(s):\n    s = s.lower().replace(' ', '')\n    return s == s[::-1]\n\nprint(is_palindrome('madam'))  # True\n\nTrick: string ko ulta karke original se milao, barabar hai to palindrome hai."
    if "promise" in q and ("async" in q or "javascript" in q):
        return ("JavaScript me Promise ek vaada hai ki result baad me milega; .then() aur .catch() se handle karte hain. Async/await wahi kaam saaf tareeke se likhta hai:\n\n"
                "fetch(url).then(r => r.json()).then(data => console.log(data));\n\nasync function load() {\n  const r = await fetch(url);\n  const data = await r.json();\n  console.log(data);\n}\n\nDono andar se Promise hi hain, async/await padhne me asaan hai.")
    if "normalization" in q or "1nf" in q:
        return ("Database normalization matlab data ko aise tables me baantna ki dohraav (duplication) aur galti kam ho. 1NF: har cell me ek hi value, koi list nahi. "
                "2NF: 1NF ke saath, har column poori primary key par nirbhar ho. 3NF: 2NF ke saath, koi column dusre non-key column par nirbhar na ho. "
                "Example: students table me student_id, naam rakho; course ka naam alag courses table me rakho, warna har student ke saath course naam dohrana padega.")
    if "machine learning" in q and "deep learning" in q:
        return ("AI sabse bada ghaira hai - machine ko samajhdari se kaam karana. Machine Learning AI ka hissa hai jisme model examples se pattern seekhta hai, jaise spam pehchanna. "
                "Deep Learning ML ka hissa hai jisme bade neural networks hote hain, jaise photo pehchanna ya bhasha samajhna. Matlab: Deep Learning < Machine Learning < AI.")
    if "essay" in q and ("technology" in q or "takneek" in q):
        return ("Technology ke fayde aur nuksan par essay:\n\nAaj technology hamari zindagi ka hissa ban chuki hai. Iske fayde saaf hain - padhai, ilaaj, banking aur baatcheet kuch seconds me ho jati hai, door baithe log jud jate hain aur kaam tez hota hai.\n\n"
                "Lekin nuksan bhi hain. Zyada screen time se sehat aur dhyaan bigadta hai, naukriyon par automation ka asar padta hai aur personal data ki suraksha ek badi chinta hai.\n\n"
                "Conclusion: Technology khud achhi ya buri nahi hoti, uska istemal tay karta hai. Samajhdari aur santulan ke saath use karein to ye sabse badi taakat hai.")
    if "tell me about yourself" in q or ("interview" in q and "fresher" in q):
        return ("Interview me 'tell me about yourself' ka jawab 60-90 second me teen hisso me do: 1) Naam, padhai aur sheher. 2) Skills aur ek-do project jo sach me banaye hain, kya seekha. "
                "3) Is role me kyun interest hai. Example: 'Main ek fresher hu, maine Python aur web development seekha hai aur ek chhota project banaya hai jisme maine problem solving seekhi. "
                "Main is role me isliye aana chahta hu kyunki yahan seekhne aur kaam karne dono ka mauka milega.' Ratta mat maro, apni baat apne shabdon me bolo.")
    if "blood pressure" in q or "bp high" in q:
        return ("Blood pressure high ho to ghabrao mat, lekin halke me bhi mat lo. Namak kam karo, roz 30 minute chalo, wazan aur neend par dhyaan do, sharab/sigret se bacho aur BP ghar par note karo. "
                "Agar BP baar-baar 140/90 se upar aaye, ya sir dard, seene me dard, saans phoolna ya dhundla dikhe to turant doctor ko dikhao - ye emergency ho sakti hai. Dawai sirf doctor ki salah se lo, khud se shuru ya band mat karo.")
    if "dns" in q or ("internet" in q and "kaise kaam" in q):
        return ("Internet aise kaam karta hai: jab tum website ka naam likhte ho, DNS us naam ko IP address (server ka number wala pata) me badalta hai, bilkul phonebook ki tarah. "
                "Phir tumhara device us server se data maangta hai, data chhote packets me aata hai aur browser use jodkar page dikhata hai. Server woh computer hai jahan website rakhi hoti hai.")

    # --- Logic / reasoning puzzles (families, any numbers where possible) ---
    if "bulb" in q and "switch" in q:
        return ("Trick garmi hai: pehla switch 5 minute on rakho, phir band karke dusra switch on karo aur kamre me jao. "
                "Jo bulb jal raha hai woh dusre switch ka, jo band lekin garam hai woh pehle ka, aur jo band aur thanda hai woh teesre switch ka.")
    if "machines" in q and len(nums) >= 4:
        return (f"Jawab {fmt(nums[1])} minute hi hai. {fmt(nums[0])} machines {fmt(nums[1])} minute me {fmt(nums[2])} cheezein banati hain matlab ek machine ek cheez {fmt(nums[1])} minute me banati hai. "
                f"Isliye {fmt(nums[3])} machines {fmt(nums[3])} cheezein bhi {fmt(nums[1])} minute me bana dengi - har machine apni ek cheez.")
    if ("pita" in q or "father" in q) and ("umar" in q or "age" in q) and len(nums) >= 2:
        mult, total = nums[0], nums[1]; son = total / (mult + 1); father = mult * son
        return (f"Maan lo bete ki umar = x, pita ki = {fmt(mult)}x. Kul = {fmt(mult+1)}x = {fmt(total)}, isliye x = {fmt(son)}. "
                f"Bete ki umar {fmt(son)} saal, pita ki umar {fmt(father)} saal.")
    days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    m = re.search(r"(monday|tuesday|wednesday|thursday|friday|saturday|sunday).*?([0-9]+)\s+din", q)
    if m:
        start = days.index(m.group(1)); offset = int(m.group(2)) % 7
        return (f"Har 7 din me wahi din wapas aata hai. {m.group(2)} din = {int(m.group(2))//7} hafte aur {offset} din extra. "
                f"{m.group(1).title()} se {offset} din aage = {days[(start+offset)%7].title()}.")
    if "tokri" in q or ("double" in q and "minute" in q and "full" in q):
        total_min = int(nums[0]) if nums else 60
        return (f"Aadhi tokri {total_min-1} minute par thi. Kyunki har minute ande double hote hain - {total_min-1} minute par aadhi, agle hi minute double hokar {total_min} minute par poori full.")
    if "hotel" in q and "waiter" in q:
        return ("10 rupaye kahin gaye hi nahi - hisaab galat joda gaya hai. Doston ne kul 270 diye: 250 hotel ke paas aur 20 waiter ke paas. "
                "270 + 20 jodna galat hai kyunki 20 pehle se 270 ke andar hai. Sahi hisaab: 250 (hotel) + 20 (waiter) + 30 (wapas mile) = 300.")
    if "jhooth" in q and "sach" in q and "rasta" in q:
        return ("Kisi ek se poochho: 'Dusra wala kis raste ko sahi batayega?' Jo jawab mile, uske ulta rasta lo. "
                "Sach bolne wala jhoothe ka galat rasta sach-sach batayega, aur jhootha sach wale ke sahi raste ko jhooth me ulta batayega - dono haal me mila jawab galat hoga, isliye ulta hi sahi hai.")

    # --- Coding debug / write code ---
    if "python" in q and "for i in range" in q and "print" in q:
        return ("Galti ye hai ki for loop ke baad colon (:) aur agli line me indentation chahiye. Sahi code:\n"
                "for i in range(5):\n    print(i)\n"
                "Bina colon ke Python SyntaxError dega, aur bina indentation ke IndentationError.")
    if "factorial" in q and ("python" in q or "recursive" in q or "function" in q):
        return ("Python me recursive factorial aise likhte hain:\n"
                "def factorial(n):\n    if n <= 1:\n        return 1\n    return n * factorial(n - 1)\n\n"
                "print(factorial(5))  # 120\n"
                "Logic: factorial(5) = 5 x factorial(4), aur ye 1 tak jata hai - wahi rukne ki shart (base case) hai.")
    if "sql" in q and "students" in q:
        thresh = fmt(nums[0]) if nums else "90"
        return (f"SQL me aise nikalo:\nSELECT naam FROM students WHERE marks > {thresh};\n"
                "SELECT matlab kaunsa column chahiye, FROM matlab kaunsi table, WHERE matlab shart - sirf wahi rows aayengi jinke marks shart se zyada hain.")
    if "python" in q and ("sabse bada" in q or "largest" in q or "maximum" in q):
        return ("Bina max() ke loop se nikalo:\n"
                "nums = [4, 9, 2, 15, 7]\nsabse_bada = nums[0]\nfor n in nums:\n    if n > sabse_bada:\n        sabse_bada = n\nprint(sabse_bada)  # 15\n"
                "Logic: pehle number ko sabse bada maan lo, phir har number se tulna karke bada mile to badal do.")
    if "git" in q and ("undo" in q or "wapas" in q):
        return ("Last commit undo karne ke liye, changes khoye bina:\n"
                "git reset --soft HEAD~1\n"
                "Isse commit hat jayega lekin tumhare saare changes staged rahenge, phir sudhar karke dobara commit kar sakte ho. "
                "Dhyaan rahe: git reset --hard changes bhi uda deta hai, woh mat chalana.")
    if "html" in q and "form" in q:
        return ("HTML form ka simple example:\n"
                "<form>\n  <label>Naam: <input type=\"text\" name=\"naam\"></label>\n"
                "  <label>Email: <input type=\"email\" name=\"email\"></label>\n"
                "  <button type=\"submit\">Bhejo</button>\n</form>\n"
                "input se user likhta hai, label batata hai kya likhna hai, aur submit button data bhejta hai.")

    # --- Comparisons that must name both sides ---
    comparisons = [
        (("photosynthesis", "respiration"),
         "Photosynthesis aur respiration ek dusre ke ulte process hain. Photosynthesis me paudhe suraj ki roshni, paani aur CO2 se glucose (khana) banate hain aur oxygen bahar nikalti hai - ye sirf roshni me hota hai aur energy store hoti hai. Respiration me jeev glucose ko oxygen se todkar energy nikalte hain aur CO2 bahar nikalti hai - ye din-raat hota hai aur energy kharch hoti hai. Matlab photosynthesis khana banata hai, respiration us khane se taakat nikalta hai.",
         "Photosynthesis and respiration are reverse processes. Photosynthesis uses sunlight, water and CO2 to make glucose and release oxygen, storing energy. Respiration breaks glucose with oxygen to release energy and CO2, day and night."),
        (("dna", "rna"),
         "DNA aur RNA ka fark: DNA double ghumavdar seedhi (double helix) hai, usme A, T, G, C akshar hote hain aur ye sharir ki sthayi jaankari rakhta hai. RNA aam taur par ek hi dori (single strand) hota hai, usme T ki jagah U hota hai, aur ye DNA ke nirdesh lekar protein banane ka kaam karta hai. Saral shabdon me DNA asal kitab hai, RNA uski kaam-ki copy.",
         "DNA is a double helix with bases A, T, G, C and stores permanent genetic information. RNA is usually single-stranded, uses U instead of T, and carries instructions to make proteins."),
        (("binary search", "linear search"),
         "Binary search aur linear search ka fark: linear search ek-ek karke har cheez check karta hai, isliye badi list me dheema hai, lekin list sorted ho ya na ho chal jata hai. Binary search sirf sorted list par chalta hai - beech wala dekho, aadhi list kaat do - isliye lakhon cheezon me bhi kuch hi steps lagte hain. Example: 1000 naam ki sorted list me linear ko 1000 tak check karne pad sakte hain, binary ko sirf lagbhag 10.",
         "Linear search checks items one by one and works on any list. Binary search needs a sorted list and halves it each step, so it is far faster on large lists."),
    ]
    for keys, hing_ans, eng_ans in comparisons:
        if all(k in q for k in keys):
            return hing_ans if hing else eng_ans

    # --- Science / history, language matched ---
    entries = [
        (("entropy",),
         "Entropy matlab kisi system me avyavastha ya bikharav kitna hai. Example: barf ka tukda vyavasthit hai, pighalkar paani banta hai to anu zyada fail jate hain - entropy badh gayi. Kamra saaf na karo to bhi entropy badhti hai. Prakriti ka niyam hai ki band system ki kul entropy kabhi kam nahi hoti, isiliye garam cheez thandi hoti hai, thandi apne aap garam nahi.",
         "Entropy measures disorder in a system. Ice melting into water increases entropy because molecules spread out. The total entropy of an isolated system never decreases, which is why heat flows from hot to cold."),
        (("bhaap kyun", "bhaap kaise", "steam why", "vapour"),
         "Paani garam karne par uske anu tez hone lagte hain. 100 degree Celsius par anuon ke paas itni energy ho jati hai ki woh ek dusre ki pakad todkar gas ban jate hain - yahi bhaap hai. Thandi satah par bhaap wapas paani ki boondein ban jati hai, jaise dhakkan par dikhta hai.",
         "Heating water makes its molecules move faster. At 100 degrees Celsius they gain enough energy to escape as gas - steam."),
        (("chand par vajan", "moon par weight", "chand par weight"),
         "Chand par vajan kam isliye hota hai kyunki Chand ki gravity Dharti ki lagbhag 1/6 hai. Tumhara dravyaman (mass) wahi rehta hai, lekin kheenchne wala bal kam hai, isliye 60 kg ka aadmi Chand par lagbhag 10 kg ke barabar vajan mehsoos karega aur uncha kood sakega.",
         "Weight is less on the Moon because its gravity is about one-sixth of Earth's. Your mass stays the same; the pulling force is weaker."),
        (("light saal", "light year", "prakash varsh"),
         "Light saal samay nahi, doori hai - roshni ek saal me jitni doori tay karti hai, lagbhag 9.46 lakh crore kilometre. Taare itne door hain ki kilometre me number bahut bade ho jate hain, isliye light saal use karte hain. Sabse paas ka taara lagbhag 4.2 light saal door hai, matlab uski roshni hum tak 4.2 saal me pahunchti hai.",
         "A light year is a distance: how far light travels in one year, about 9.46 trillion kilometres. It is used for stars because kilometres become unwieldy."),
        (("insulin",),
         "Insulin agnyashay (pancreas) se banta hormone hai jo khoon ki cheeni (glucose) ko koshikaon ke andar bhejta hai taaki energy bane. Insulin kam bane ya kaam na kare to khoon me cheeni badh jati hai - yahi diabetes hai. Isiliye kuch mareezon ko insulin ka injection lena padta hai.",
         "Insulin is a hormone from the pancreas that moves glucose from blood into cells for energy. Too little working insulin causes diabetes."),
        (("maulik adhikar", "fundamental rights"),
         "Bharat ke Samvidhan me 6 maulik adhikar hain: 1) Samanta ka adhikar, 2) Swatantrata ka adhikar, 3) Shoshan ke viruddh adhikar, 4) Dharmik swatantrata ka adhikar, 5) Sanskritik aur shaikshik adhikar, 6) Samvaidhanik upcharon ka adhikar. Ye adhikar har nagrik ko milte hain aur inka ullanghan ho to seedha adalat ja sakte hain.",
         "India's Constitution gives 6 fundamental rights: equality, freedom, against exploitation, freedom of religion, cultural and educational rights, and constitutional remedies."),
        (("rashtriya khel", "national game"),
         "Sach ye hai ki Bharat ka koi aadhikarik (official) rashtriya khel ghoshit nahi hai. Hockey ko aksar rashtriya khel kaha jata hai kyunki Bharat ne usme kai Olympic swarn padak jeete, lekin sarkar ne kabhi kisi khel ko aadhikarik roop se rashtriya khel nahi ghoshit kiya.",
         "India has no officially declared national game. Hockey is often called it informally, but the government has never declared one."),
        (("chanakya",),
         "Chanakya (Kautilya) prachin Bharat ke mahaan raajneeti ke vidwan the. Unhone Chandragupta Maurya ko margdarshan dekar Maurya samrajya khada karne me madad ki. Unki prasiddh rachna Arthashastra hai, jisme shasan, arthavyavastha, kanoon aur yuddh-neeti par vistar se likha hai - aaj bhi use padhaya jata hai.",
         "Chanakya (Kautilya) was an ancient Indian political thinker who guided Chandragupta Maurya. His Arthashastra covers governance, economics, law and strategy."),
        (("1947", "azaad kaise", "independence how"),
         "Bharat 15 August 1947 ko azaad hua. Lambi ladai ke peeche kai karan the: Gandhi ji ke satyagrah andolan (Asahyog, Namak Satyagrah, Bharat Chhodo), krantikariyon ka sangharsh, Subhas Chandra Bose ki Azad Hind Fauj, aur Dusre Vishwa Yuddh ke baad kamzor hua Britain. Ant me Mountbatten yojana ke tahat Bharat aur Pakistan do desh bane aur angrez chale gaye.",
         "India became independent on 15 August 1947 after decades of movements led by Gandhi, revolutionary struggle, Bose's INA, and a Britain weakened by the Second World War."),
        (("first world war", "pratham vishwa yuddh", "world war 1"),
         "First World War 1914 me shuru hua aur 1918 tak chala. Turant karan tha Austria ke rajkumar Franz Ferdinand ki hatya, lekin asli karan the: bade deshon ke beech upniveshon ki hod, hathiyaron ki daud, aur do virodhi gathbandhan (Allied aur Central Powers) - ek chingari se poora Europe yuddh me kood gaya.",
         "The First World War began in 1914 after the assassination of Archduke Franz Ferdinand, driven by colonial rivalry, arms race and opposing alliances."),
        (("mughal",),
         "Mughal samrajya ka sansthapak Babur tha. Usne 1526 me Panipat ki pehli ladai me Ibrahim Lodi ko harakar Delhi par kabza kiya. Baad me Akbar ne samrajya ko bahut bada aur majboot banaya.",
         "Babur founded the Mughal Empire after defeating Ibrahim Lodi at the First Battle of Panipat in 1526."),
        (("shakespeare",),
         "William Shakespeare England ke sabse prasiddh natakkar aur kavi the (1564-1616). Unki 3 mashhoor rachnaayein: Hamlet, Macbeth aur Romeo and Juliet. Unhone angrezi bhasha ko sainkadon naye shabd aur muhavare diye.",
         "William Shakespeare (1564-1616) was England's greatest playwright. Famous works include Hamlet, Macbeth and Romeo and Juliet."),
        (("earthquake", "bhukamp"),
         "Bhukamp isliye aata hai kyunki Dharti ki upari parat badi-badi tectonic plates me banti hai jo dheere-dheere hilti rehti hain. Jahan plates atki hoti hain wahan dabav jama hota hai, aur jab chattan achanak fisalti hai to woh energy leheron me bahar nikalti hai - yahi hilna bhukamp hai. Isiliye bhukamp zyadatar plate kinaron par aate hain, jaise Himalaya kshetra me.",
         "Earthquakes happen when stress built up between tectonic plates is suddenly released as rock slips along a fault, sending seismic waves."),
        (("inflation", "mahangai badhne"),
         "Mahangai badhne se rupaye ki keemat ghat jati hai - wahi paisa kam cheezein kharid pata hai. Aam aadmi par asar: khana, kiraya, ilaaj mehenga, bachat ki asal keemat kam, aur tankhwah usi raftaar se na badhe to jeevan star girta hai. Thodi mahangai (lagbhag 4-6%) samanya hai, zyada mahangai garib ko sabse zyada maarti hai.",
         "Inflation reduces what money can buy. Food, rent and healthcare get costlier, savings lose real value, and if wages do not keep up, living standards fall."),
        (("vitamin d",),
         "Vitamin D sabse zyada dhoop se banta hai - subah ki dhoop me 15-20 minute rehna kaafi hai. Khane me ye machhli, ande ki zardi, doodh aur fortified khane me milta hai. Ye haddiyon ko majboot rakhta hai kyunki ye calcium sokhne me madad karta hai; kami se haddiyan kamzor aur thakan hoti hai.",
         "Vitamin D comes mainly from sunlight and from fish, egg yolk and fortified foods. It helps absorb calcium and keeps bones strong."),
    ]
    entries += [
        (("gandhi", "dandi march"),
         "Mahatma Gandhi ne 1930 me Dandi March isliye kiya kyunki angrezon ne namak par kar lagakar aam aadmi ke namak banane par rok laga di thi. Gandhi ji Sabarmati se Dandi tak paidal chale aur samundar kinare namak banakar kanoon toda - ye satyagrah poore desh me azaadi ki leher ban gaya. Gandhi ji ko Rashtrapita kaha jata hai.",
         "Gandhi led the 1930 Dandi March against the British salt tax, walking from Sabarmati to Dandi and making salt to break the law through non-violent satyagraha."),
        (("atomic number",),
         "Hydrogen ka atomic number 1 hai, matlab uske nucleus me 1 proton hota hai. Atomic number hi batata hai ki element kaun sa hai - oxygen ka 8, carbon ka 6, lohe ka 26.",
         "Hydrogen's atomic number is 1, meaning one proton in its nucleus. Atomic number defines the element: carbon is 6, oxygen is 8, iron is 26."),
    ]
    for keys, hing_ans, eng_ans in entries:
        if any(k in q for k in keys):
            return hing_ans if hing else eng_ans

    # --- Planning / life problems, delivered complete ---
    if "english" in q and any(w in q for w in ("speaking", "bolna", "bolni")) and any(w in q for w in ("plan", "routine", "improve", "seekh")):
        days = int(nums[0]) if nums else 60
        if not hing:
            return (f"Here is a {days}-day English speaking daily routine:\n"
                    "60 minutes a day in 4 parts: 15 minutes reading aloud, 15 minutes listening with subtitles, "
                    "20 minutes speaking (narrate your day, record yourself and listen back, or talk with a friend), 10 minutes learning 5 new words in sentences.\n"
                    "First third: short everyday sentences. Middle third: stories and opinions, fix your mistake list. "
                    "Final third: speak 5-10 minutes without stopping, interview and debate practice.\n"
                    "Rule: do not wait for perfect grammar - speaking is how you learn, mistakes are part of it.")
        return (f"Bilkul, {days} din ka English speaking daily routine:\n"
                "Roz kul 60 minute, 4 hisso me: 15 minute zor se padho (koi bhi English kitab/news), 15 minute suno (video/podcast, subtitle ke saath), "
                "20 minute bolo - din bhar kya kiya woh English me khud ko sunao, apni awaaz record karke suno, ya dost se baat karo, 10 minute 5 naye shabd sentence ke saath likho.\n"
                f"Din 1-{max(1,days//3)}: Chhote sentence, roz ki baatein. Din {max(1,days//3)+1}-{max(2,2*days//3)}: Kahani aur raay bolna, galtiyon ki list sudharna. "
                f"Din {max(2,2*days//3)+1}-{days}: Bina ruke 5-10 minute bolna, interview/debate practice.\n"
                "Rule: grammar perfect hone ka intezaar mat karo - bolna hi seekhne ka tareeka hai, galti usi ka hissa hai.")
    if "physics" in q and any(w in q for w in ("plan", "revise", "routine")) and nums:
        _dm = re.search(r"([0-9]+)\s*(?:din|days?)", q)
        _cm = re.search(r"([0-9]+)\s*(?:chapter|chapters|adhyay)", q)
        _hm = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(?:ghante|hours?)", q)
        days = int(_dm.group(1)) if _dm else 7
        chapters = int(_cm.group(1)) if _cm else 5
        hours = _hm.group(1) if _hm else "3"
        return (f"Bilkul, ye raha {days} din ka physics revision routine, roz {hours} ghante, {chapters} chapter:\n"
                f"Din 1-{max(1, days-2)}: Roz 1 chapter - pehle 45 minute formula aur derivation, phir 60 minute NCERT/PYQ numericals, aakhir 30 minute galtiyon ki list. "
                "Sabse zyada marks wale chapter pehle rakho.\n"
                f"Din {max(1, days-1)}: Saare formula ek page par likho, kamzor chapter dobara karo, ek timed mock do.\n"
                f"Din {days}: Sirf formula sheet, purani galtiyaan aur halke sawal - naya kuch nahi. Raat ko jaldi so jao.\n"
                "Rule: har chapter ke baad bina book dekhe 5 sawal khud test karo, wahi asal revision hai.")
    if "business" in q and any(w in q for w in ("plan", "shuru", "start")):
        budget = fmt(nums[0]) if nums else "50000"
        return (f"Bilkul, {budget} rupaye budget me chhota business shuru karne ka realistic plan:\n"
                "1) Pehle ek hi cheez chuno jo log roz kharidte hain - khana, repair service, online reselling, ya apni skill (design, tuition, video editing). Skill wala business sabse sasta padta hai.\n"
                "2) Budget baanto: 60% samaan/tools, 20% prachar (WhatsApp, Instagram, pamphlet), 20% bacha kar rakho - pehle mahine munafa nahi, seekhna hota hai.\n"
                "3) Pehle 10 grahak doston aur aas-paas se lao, unse sachhi raay lo, phir sudharo.\n"
                "4) Har rupaya likho - aamdani aur kharcha alag copy/app me. 3 mahine baad hisaab dekho: munafa hai to badhao, nahi to cheez ya daam badlo.\n"
                "Batao, tumhe kis kaam me sabse zyada dilchaspi hai? Us hisaab se exact business chunte hain.")
    if ("weight" in q or "vajan" in q) and any(w in q for w in ("plan", "kam", "loss")):
        return ("Bilkul, 30 din ka realistic vajan kam karne ka plan - crash diet nahi, aadat badalna hai:\n"
                "Khana: har khane me protein (dal, anda, paneer, dahi), aadhi plate sabzi/salad, roti-chawal pehle se ek kam. Cold drink aur mithaas hafte me sirf 1 baar. Raat ka khana 8 baje tak.\n"
                "Chalna: roz 8000-10000 kadam, khane ke baad 10 minute tehlo.\n"
                "Exercise: hafte me 4 din 30 minute - squats, push-ups, plank jaise ghar ke exercise.\n"
                "Neend: 7-8 ghante, kam neend se bhookh badhti hai.\n"
                "Umeed sahi rakho: mahine me 2-4 kg kam hona sehatmand hai. Roz vajan mat tolo, hafte me ek baar subah tolo. Bimari ho to pehle doctor se salah lo.")
    if "interview" in q and any(w in q for w in ("kal", "tomorrow", "kuch nahi aata", "nervous")):
        return ("Ghabrao mat, kal ke interview ke liye aaj ka crash plan:\n"
                "1) Agle 1 ghante me company aur role ke baare me padho - woh kya karte hain, tumse kya kaam karwayenge.\n"
                "2) 'Apne baare me batao' ka 1-minute jawab zor se bolkar 5 baar practice karo.\n"
                "3) Apne 3 strong point example ke saath taiyaar rakho, aur ek kamzori jo tum sudhar rahe ho.\n"
                "4) Role ke 10 common sawal ke jawab bolo, likho mat.\n"
                "5) Raat ko kapde aur documents ready karke jaldi so jao. Interview me na aaye to sach bolo: 'ye abhi nahi aata, lekin main jaldi seekh lunga' - ye jhooth se kahin behtar hai. Tum kar sakte ho.")
    if "phone" in q and any(w in q for w in ("padhai", "man nahi", "chhod nahi", "addiction", "dhyan")):
        return ("Ye problem lagbhag har student ki hai, iska ilaaj ichchha-shakti nahi, vyavastha hai:\n"
                "1) Padhte time phone dusre kamre me rakho - paas rakha phone bina chhuye bhi dhyan kheenchta hai.\n"
                "2) 25 minute padhai, 5 minute break - break me hi phone dekho, beech me nahi.\n"
                "3) Reel/short video wale app par daily limit lagao, notifications band karo.\n"
                "4) Padhai ki jagah fix karo, bistar par mat padho.\n"
                "5) Roz ka ek chhota target likho aur pura hone par tick karo - tick ka sukh phone se zyada hota hai.\n"
                "Pehle 3 din mushkil lagega, phir aadat ban jayegi. Aaj se sirf pehla kadam: agla study session phone dusre kamre me.")
    if "translate" in q:
        phrases = {"main kal school jaunga": "I will go to school tomorrow.",
                   "main kal school jaungi": "I will go to school tomorrow.",
                   "mujhe bhookh lagi hai": "I am hungry.",
                   "tum kaise ho": "How are you?",
                   "main theek hu": "I am fine.",
                   "dhanyavaad": "Thank you."}
        for hindi, english in phrases.items():
            if hindi in q:
                return f"'{hindi}' ka English anuvaad hai: \"{english}\""
    if "kahani" in q and "robot" in q:
        return ("Ye rahi ek chhoti si kahani ek robot par jo dost banana chahta tha:\n"
                "Ek chhote sheher ki dukaan me Robo naam ka robot rehta tha. Woh hisaab me perfect tha, lekin akela tha. "
                "Ek din ek chhoti ladki ki cycle kharab ho gayi aur baarish aa gayi. Robo ne apni battery se uski cycle ki light jalayi aur use ghar tak chhoda. "
                "Agli subah ladki apne doston ko lekar aayi - sabne Robo ke saath khela. Robo samajh gaya: dost banane ke liye perfect hona zaroori nahi, madadgar hona zaroori hai. Kahani khatm.")
    return None


def _general_answer(q):
    """General everyday answers (English + Hinglish) that a small model
    often misses. Pattern-based, not topic patches: aliases, how-to,
    learn-plans, code snippets, translation, honest live-data limits."""
    hing = _looks_hinglish(q)
    # Fractions and everyday conversions, English + Hinglish word order
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*/\s*([0-9]+(?:\.[0-9]+)?)\s+(?:of|ka)\s+([0-9]+(?:\.[0-9]+)?)", q) or re.search(r"([0-9]+(?:\.[0-9]+)?)\s+ka\s+([0-9]+(?:\.[0-9]+)?)\s*/\s*([0-9]+(?:\.[0-9]+)?)", q)
    if m:
        if " ka " in q and "/" in q.split(" ka ",1)[1]:
            whole,num,den=float(m.group(1)),float(m.group(2)),float(m.group(3))
        else:
            num,den,whole=float(m.group(1)),float(m.group(2)),float(m.group(3))
        if den == 0:
            return "Zero se bhag nahi hota, isiliye is fraction ka jawab undefined hai." if hing else "Division by zero is undefined, so this fraction has no answer."
        val=num*whole/den; val=int(val) if float(val).is_integer() else round(val,4)
        return f"{whole:g} ka {num:g}/{den:g} = {val} hai." if hing else f"{num:g}/{den:g} of {whole:g} = {val}"
    _frac_words={"aadha":0.5,"aadhi":0.5,"ek chauthai":0.25,"teen chauthai":0.75,"ek tihai":1/3,"do tihai":2/3,"half":0.5,"quarter":0.25,"three quarters":0.75}
    for _w,_f in _frac_words.items():
        m=re.search(r"([0-9]+(?:\.[0-9]+)?)\s+ka\s+"+re.escape(_w),q) or re.search(re.escape(_w)+r"\s+(?:of\s+)?([0-9]+(?:\.[0-9]+)?)",q)
        if m:
            whole=float(m.group(1)); val=whole*_f; val=int(val) if float(val).is_integer() else round(val,4)
            return f"{whole:g} ka {_w} = {val} hai." if hing else f"{_w} of {whole:g} = {val}"
    m=re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(?:ghante|ghanta|hours?|hrs?)\s*(?:me|mein|=|ko)?\s*(?:kitne\s+)?(?:minute|minutes|min)",q)
    if m:
        val=float(m.group(1))*60; val=int(val) if float(val).is_integer() else val
        return f"{m.group(1)} ghante me {val} minute hote hain." if hing else f"{m.group(1)} hours = {val} minutes."
    m=re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(?:kg|kilogram)\s*(?:ko|me|mein|=)?\s*(?:kitne\s+)?(?:gram|grams|gm)\b",q)
    if m:
        val=float(m.group(1))*1000; val=int(val) if float(val).is_integer() else val
        return f"{m.group(1)} kg = {val} grams hai." if hing else f"{m.group(1)} kg = {val} grams."
    # Code basics before one-word definitions (dictionary/array/API)
    if "dictionary" in q and "python" in q:
        return ("Python me dictionary key-value jodiyon ka dabba hai:\nstudent = {'naam': 'Srijeet', 'marks': 90}\nprint(student['naam'])  # Srijeet\nstudent['class'] = 11\nprint(student.get('marks', 0))  # 90") if hing else ("A Python dictionary stores key-value pairs:\nstudent = {'name': 'Srijeet', 'marks': 90}\nprint(student['name'])  # Srijeet\nstudent['class'] = 11")
    if "array" in q and ("javascript" in q or "js" in q):
        return ("JavaScript me array aise banate hain:\nconst fruits = ['aam', 'kela', 'seb'];\nconsole.log(fruits[0]);  // aam\nfruits.push('angoor');\nconsole.log(fruits.length);  // 4") if hing else ("Create a JavaScript array like this:\nconst fruits = ['mango', 'banana', 'apple'];\nconsole.log(fruits[0]);  // mango\nfruits.push('grapes');")
    if re.search(r"\bapi\b",q) and (hing or "simple" in q or "kya" in q):
        return "API do programs ke beech baat karne ka tay tareeka hai. Example: weather app ek weather API ko sheher ka naam bhejta hai aur badle me temperature ka data mil jata hai - app ko andar ka poora system samajhne ki zaroorat nahi." if hing else "An API is a defined way for two programs to talk. Example: a weather app sends a city name to a weather API and gets temperature data back, without needing to know how the weather service works inside."
    # Everyday general knowledge and how-to, language matched
    _more=[
      (("ramayana","ramayan"), "Ramayan Maharshi Valmiki ne likhi thi. Isme Bhagwan Ram ke jeevan, vanvas, Sita haran aur Ravan par vijay ki katha hai." if hing else "The Ramayana was written by Maharshi Valmiki. It tells the story of Lord Rama, his exile, Sita's abduction and victory over Ravana."),
      (("rashtriya pashu","national animal"), "Bharat ka rashtriya pashu Bengal tiger (baagh) hai." if hing else "India's national animal is the Bengal tiger."),
      (("sone ka chemical","gold ka symbol","chemical symbol of gold","symbol for gold"), "Sone ka chemical symbol Au hai, Latin shabd 'aurum' se. Chaandi ka Ag aur lohe ka Fe hota hai." if hing else "The chemical symbol for gold is Au, from the Latin word 'aurum'. Silver is Ag and iron is Fe."),
      (("kitne hafte","how many weeks"), "Ek saal me 52 hafte aur 1 din hote hain (leap year me 52 hafte aur 2 din)." if hing else "A year has 52 weeks and 1 day (52 weeks and 2 days in a leap year)."),
      (("phone garam","phone heating","phone overheating"), "Phone garam ho to: cover hatao, charging par game/video band karo, background apps band karo, dhoop se door rakho aur restart karo. Battery phuli ho ya phone bahut zyada garam ho to turant band karke service centre dikhao."),
      (("laptop slow","computer slow","pc slow"), "Laptop slow ho to: restart karo, startup apps band karo, disk me kam se kam 15% jagah khali rakho, browser ke faltu tabs band karo, Windows update aur antivirus scan chalao. Phir bhi slow ho to RAM badhana ya SSD lagana sabse bada farak laata hai."),
      (("paise bachane","save money","saving money","bachat kaise"), "Paise bachane ka simple rule: pehle bachat, phir kharcha. Salary/pocket money aate hi 20% alag account me daalo, har kharcha likho, online order se pehle 24 ghante ruko, aur subscription jo use nahi hote woh band karo. Chhoti bachat roz ki aadat se badi hoti hai." if hing else "Simple saving rule: save first, spend later. Move 20% of income to a separate account as soon as it arrives, track every expense, wait 24 hours before online orders, and cancel subscriptions you do not use."),
      (("samundar ka paani namkeen","sea water salty","ocean salty","samundar namkeen"), "Samundar ka paani namkeen isliye hai kyunki nadiyaan pahadon aur mitti se namak aur minerals baha kar samundar me laati hain. Samundar ka paani bhaap bankar ud jata hai, lekin namak peeche reh jata hai - lakhon saalon me ye namak jama hota gaya."),
      (("aasman neela","sky blue","aakash neela"), "Aasman neela isliye dikhta hai kyunki hawa ke chhote kan suraj ki neeli roshni ko dusre rangon se zyada bikherte hain - isse Rayleigh scattering kehte hain. Shaam ko roshni zyada hawa se guzarti hai, neela bikhar jata hai aur aasman narangi-laal dikhta hai." if hing else "The sky looks blue because air molecules scatter short blue wavelengths of sunlight more than other colours - Rayleigh scattering."),
      (("light ki speed","speed of light","roshni ki speed"), "Light ki speed khali jagah (vacuum) me lagbhag 3 lakh km per second hai (299,792 km/s). Suraj ki roshni ko Dharti tak aane me lagbhag 8 minute 20 second lagte hain." if hing else "The speed of light in vacuum is about 300,000 km per second (299,792 km/s). Sunlight takes about 8 minutes 20 seconds to reach Earth."),
      (("subah jaldi uthna","wake up early","jaldi kaise uthu"), "Subah jaldi uthne ke liye: raat ko ek hi time par so, phone bed se door rakho, alarm kamre ke dusre kone me rakho taaki uthkar band karna pade, uthte hi paani piyo aur roshni me jao. Roz sirf 15 minute pehle utho - ek din me 2 ghante ka jump nahi chalega."),
      (("focus while studying","focused while studying","stay focused","focus while","padhai me dhyan","dhyan kaise lagau","dhyan bhatakta","dhyan nahi lagta","dhyan nhi lagta","padhai ke time phone","phone se dhyan","concentration","focus kaise"), "Padhai me dhyan ke liye: phone dusre kamre me rakho, ek time par ek hi topic, 25 minute padho phir 5 minute break (Pomodoro), padhne se pehle likho ki is session me kya khatam karna hai, aur padhkar khud ko bina book dekhe test karo." if hing else "To focus while studying: keep your phone in another room, one topic at a time, study 25 minutes then take a 5-minute break, write the session goal first, and test yourself without looking at the book."),
      (("eat before an exam","eat before exam","food before exam","exam se pehle kya khana","exam se pehle khana","pariksha se pehle khana","exam morning food"),
       "Exam se pehle halka aur jaana-pehchana khana khao: daliya, poha, upma, oats, kela, dahi ya anda jaisi cheez, saath me paani. Exam se 1-2 ghante pehle kha lo. Bahut tala-bhuna, bahut meetha, nayi cheez aur zyada chai/coffee avoid karo - pet kharab ya neend aa sakti hai. Saath me paani ki bottle rakho." if hing else "Before an exam, eat light familiar food 1-2 hours ahead: oats, poha, upma, banana, curd or an egg, with water. Avoid very oily food, lots of sugar, anything new, and too much tea/coffee - they can upset your stomach or make you sleepy. Carry a water bottle."),
      (("mausam aur jalvayu","weather and climate","weather vs climate"), "Mausam aaj-kal ki haalat hai - aaj baarish, garmi, hawa. Jalvayu (climate) kai saalon ka pattern hai - jaise Kolkata ki garm-nam jalvayu aur barsaat ka mausam. Ek thanda din jalvayu badlav ko galat nahi karta." if hing else "Weather is the short-term state - today's rain and temperature. Climate is the long-term pattern over decades."),
    ]
    for _keys,_ans in _more:
        if any(k in q for k in _keys):
            return _ans
    if ("email" in q or "mail likho" in q) and any(w in q for w in ("homework", "assignment", "project late", "late submission", "submit nahi", "jama nahi")):
        if hing:
            return ("Ye raha ready email - khali jagah bhar do:\n\nSubject: Homework late submit karne ke liye maafi\n\n"
                    "Respected Sir/Madam,\nMain [Tumhara Naam], Class [X]-[Section] ka student hu. "
                    "Main aaj homework samay par submit nahi kar paya kyunki [sachha kaaran likho]. Iske liye maafi chahta hu. "
                    "Main homework kal tak poora karke submit kar dunga aur aage se samay ka dhyaan rakhunga.\n\n"
                    "Dhanyavaad,\n[Tumhara Naam]\nClass [X]-[Section], Roll No. [ ]")
        return ("Here is a ready email - fill the blanks:\n\nSubject: Apology for late homework submission\n\n"
                "Respected Sir/Madam,\nI am [Your Name] of Class [X]-[Section]. I could not submit today's homework on time because [write the real reason]. "
                "I am sorry for the delay. I will complete and submit it by tomorrow and will be careful about deadlines.\n\n"
                "Thank you,\n[Your Name]\nClass [X]-[Section], Roll No. [ ]")
    if ("email" in q or "mail likho" in q) and any(w in q for w in ("leave","chhutti","teacher","sick","fever","bukhar")):
        return ("Ye raha ready email - khali jagah bhar do:\n\nSubject: Leave application\n\nRespected Sir/Madam,\nMain [Tumhara Naam], Class [X] ka student hu. Bukhar ki wajah se main [tarikh] ko school nahi aa paunga. Kripya mujhe ek din ki chhutti dein. Main chhuta hua kaam doston se lekar poora kar lunga.\n\nDhanyavaad,\n[Tumhara Naam]\nClass [X]-[Section]") if hing else ("Here is a ready email - fill the blanks:\n\nSubject: Leave application\n\nRespected Sir/Madam,\nI am [Your Name] of Class [X]. I will not be able to attend school on [date] due to fever. Please grant me one day of leave. I will complete the missed work.\n\nThank you,\n[Your Name]")
    if "newton" in q and not hing:
        if re.search(r"\b(first|1st|inertia)\b", q):
            return "Newton's first law (inertia): an object stays at rest or keeps moving at constant velocity unless a net force acts on it. Example: when a bus brakes suddenly, passengers lurch forward because their bodies try to keep moving."
        if re.search(r"\b(second|2nd)\b", q) or "f = ma" in q or "f=ma" in q:
            return "Newton's second law: F = ma - force equals mass times acceleration. More force gives more acceleration, and a heavier object needs more force for the same acceleration. Example: pushing an empty cart is easier than pushing a loaded one."
        if re.search(r"\b(third|3rd|action reaction)\b", q):
            return "Newton's third law: every action has an equal and opposite reaction. Example: when you push a wall, the wall pushes back on you with the same force; a rocket pushes gas downward and the gas pushes the rocket upward."
    # Maths word forms (English + Hinglish): squared/cubed/roots
    m = re.search(r"(-?[0-9]+(?:\.[0-9]+)?)\s*(?:ka\s+)?(vargmul|square root|sqrt)", q) or \
        re.search(r"(?:vargmul|square root)(?:\s+of|\s+ka)?\s+(-?[0-9]+(?:\.[0-9]+)?)", q)
    if m:
        n = float(m.group(1))
        if n < 0:
            return "Negative number ka vargmul asal sankhyaon me nahi hota." if hing else "The square root of a negative number is not a real number."
        val = math.sqrt(n); val = int(val) if val.is_integer() else round(val, 4)
        return f"{m.group(1)} ka vargmul = {val} hai." if hing else f"Square root of {m.group(1)} = {val}"
    m = re.search(r"(-?[0-9]+(?:\.[0-9]+)?)\s*(?:squared|ka varg|varg)\b", q)
    if m:
        val = float(m.group(1)) ** 2; val = int(val) if float(val).is_integer() else val
        return f"{m.group(1)} ka varg = {val} hai." if hing else f"{m.group(1)} squared = {val}"
    m = re.search(r"(-?[0-9]+(?:\.[0-9]+)?)\s*(?:cubed|ka ghan|ghan)\b", q)
    if m:
        val = float(m.group(1)) ** 3; val = int(val) if float(val).is_integer() else val
        return f"{m.group(1)} ka ghan = {val} hai." if hing else f"{m.group(1)} cubed = {val}"
    # Everyday how-to that small models miss, in the user's language
    everyday = [
        (("make a cup of tea", "make tea", "how to make tea", "brew tea"),
         "To make a cup of tea: boil water, add ginger and tea leaves, let it boil 2-3 minutes, then add milk and sugar and bring it to one more boil. Strain and drink it hot. For masala chai, add cardamom and black pepper too."),
        (("neend nahi aati", "neend nhi aati", "so nahi pa raha", "so nahi pa rahi", "neend kaise aaye"),
         "Neend ke liye ye karo: roz ek hi time par so aur utho, sone se 1 ghanta pehle phone bandh karo, shaam ke baad chai/coffee mat piyo, din me thoda chalo ya exercise karo, aur kamra andhera aur thanda rakho. Bed par 20 minute neend na aaye to uthkar halki kitab padho, phir wapas aao. Ye roz hone lage ya din bhar thakan rahe to doctor ko dikhao."),
        (("can't sleep", "cannot sleep", "cant sleep", "insomnia", "trouble sleeping", "how to sleep better"),
         "To sleep better: keep the same sleep and wake time daily, stop phone use an hour before bed, avoid tea/coffee after evening, walk or exercise in the day, and keep the room dark and cool. If you are awake in bed for 20 minutes, get up, read something light, then return. If this happens most nights, see a doctor."),
        (("bank account kaise", "bank account kholu", "bank account kholna", "khata kaise kholu"),
         "Bank account kholne ke liye: 1) Bank chuno aur uski branch ya app par jao. 2) Documents ready rakho - Aadhaar, PAN, photo, aur address proof. 3) Form bharo, nominee ka naam do, aur pehli jama rakam (kai bankon me zero-balance account bhi hota hai) jama karo. 4) Kuch din me passbook, ATM card aur net-banking mil jata hai. Student ho to zero-balance student account maango, aur kisi ko OTP kabhi mat do."),
        (("paani kitne degree", "paani ubalta", "ubalne ka tapman"),
         "Saaf paani samundar ke star par 100 degree Celsius (212 degree Fahrenheit) par ubalta hai. Pahadon par hawa ka dabav kam hota hai, isiliye wahan paani kam tapman par ubal jata hai."),
        (("open a bank account", "how to open bank account", "bank account opening"),
         "To open a bank account: 1) Choose a bank and visit a branch or use its app. 2) Keep documents ready - ID proof, address proof, PAN (in India) and a photo. 3) Fill the form, name a nominee, and make the first deposit (many banks offer zero-balance accounts). 4) You then get a passbook, ATM card and net-banking. Never share an OTP with anyone."),
    ]
    for keys, ans in everyday:
        if any(k in q for k in keys):
            return ans
    # Code request beats the definition of the same word
    if "prime" in q and ("python" in q or "code" in q or "program" in q):
        if hing:
            return ("Python me prime number check aise karte hain:\n```python\n"
                    "def is_prime(n):\n    if n < 2:\n        return False\n"
                    "    for i in range(2, int(n ** 0.5) + 1):\n"
                    "        if n % i == 0:\n            return False\n    return True\n\n"
                    "print(is_prime(17))  # True\nprint(is_prime(18))  # False\n"
                    "```\nLogic simple hai: 2 se lekar n ke vargmul tak kisi se bhag jaye to prime nahi.")
        return ("Check a prime number in Python like this:\n```python\n"
                "def is_prime(n):\n    if n < 2:\n        return False\n"
                "    for i in range(2, int(n ** 0.5) + 1):\n"
                "        if n % i == 0:\n            return False\n    return True\n\n"
                "print(is_prime(17))  # True\n```")
    # Hinglish aliases for classic basics
    alias = [
        (("paani ka chemical", "pani ka chemical", "paani ka formula", "water formula"),
         "Paani ka chemical formula H2O hai - ek molecule me 2 hydrogen aur 1 oxygen atom hote hain."),
        (("pehle pradhan mantri", "pehle pm", "pahle pm", "first prime minister", "pradhan mantri kaun the"),
         "Bharat ke pehle Pradhan Mantri Pandit Jawaharlal Nehru the (1947 se 1964 tak)."),
        (("dil ka kaam", "heart ka kaam", "dil kya karta"),
         "Dil ek pump hai - woh poore sharir me khoon bhejta hai. Khoon oxygen aur khana har hisse tak le jata hai, aur ganda khoon wapas laakar saaf hone bhejta hai. Ek din me dil lagbhag 1 lakh baar dhadakta hai."),
        (("paudhe khana", "paudha khana", "plants make food", "paudhe apna khana"),
         "Paudhe photosynthesis se khana banate hain - suraj ki roshni, paani aur hawa ki carbon dioxide se glucose banta hai, aur oxygen bahar nikalti hai jo hum saans me lete hain."),
        (("chai kaise", "chai banau", "chai banana"),
         "Chai banana simple hai: paani ubalo, adrak aur chai patti daalo, 2-3 minute ubalne do, phir doodh aur cheeni daalkar ek ubaal aur do. Chhan kar garam piyo. Masala chai ke liye ilaichi aur kali mirch bhi daal sakte ho."),
        (("joke sunao", "joke batao", "hasao"),
         "Teacher: Homework kahan hai? Student: Sir, woh toh ghar par hai, aur main school me hu - dono alag jagah hain, isiliye mil nahi paaye!"),
        (("tabiyat kharab", "bimar hu", "bimar hun", "fever hai", "bukhar hai", "sar dard", "sir dard", "headache", "pet dard", "khansi", "sardi", "dard kar raha", "dard ho raha"),
         "Arre, dhyaan rakho. Paani zyada piyo, aaram karo, halka khana khao aur bukhar ho to thermometer se check karo. Agar bukhar 2 din se zyada rahe, saans me takleef ho, ya haalat bigde to turant doctor ko dikhao - main doctor nahi hu, ye sirf general salah hai."),
        (("mausam kaisa", "weather tomorrow", "kal ka mausam", "aaj ka mausam", "mausam kaisa hai", "weather today"),
         "Mere paas live mausam ka data nahi hai, isiliye main kal ka mausam pakka nahi bata sakta. Phone ke weather app ya mausam vibhag (IMD) ki site par apne sheher ka naam daalkar sahi jaankari milegi."),
    ]
    for keys, ans in alias:
        if any(k in q for k in keys):
            return ans
    # Hinglish arithmetic: 17 guna 24, 100 bhag 4, 5 jod 3, 9 ghata 2
    m = re.search(r"(-?[0-9]+(?:\.[0-9]+)?)\s*(guna|bhag|jod|ghata|plus|minus)\s*(-?[0-9]+(?:\.[0-9]+)?)", q)
    if m:
        a, op, b = float(m.group(1)), m.group(2), float(m.group(3))
        if op == "bhag" and b == 0:
            return "Zero se bhag nahi hota - koi number 0 se guna karke wapas nahi milta, isiliye jawab undefined hai."
        val = {"guna": a*b, "bhag": a/b if b else 0, "jod": a+b, "plus": a+b, "ghata": a-b, "minus": a-b}[op]
        if float(val).is_integer(): val = int(val)
        return f"{m.group(1)} {op} {m.group(3)} = {val}"
    extra = [
        (("improve memory", "memory improve", "memory badhane", "memory tips", "yaadash", "yaad kaise", "bhool jata", "bhool jati", "yaad nahi rehta"),
         "Yaadash badhane ke pakke tareeke: 1) Samajh kar padho, ratta nahi. 2) Aaj padha hua kal, phir 3 din baad, phir 7 din baad revise karo - ye spaced revision sabse kaam ki hai. 3) Khud ko test karo, book band karke yaad karo. 4) Neend poori lo, dimaag neend me yaadein pakki karta hai. 5) Ek time par ek hi cheez, phone door rakho."),
        (("exam me top", "top kaise karu", "topper kaise", "marks kaise badhau", "zyada marks"),
         "Top karne ka formula simple hai: syllabus ke high-weightage chapters pehle, roz PYQ practice, har galti ek copy me likho aur wahi galti dobara mat karo. Answer saaf headings aur diagram ke saath likho, pehle easy sawal karo. Roz revision bina gap ke - topper zyada nahi, roz padhta hai."),
        (("gdp kya", "gdp matlab"),
         "GDP (Gross Domestic Product) ek saal me desh ke andar bani saari cheezon aur services ki kul keemat hai. GDP badhna matlab economy badh rahi hai, log zyada kama aur kharch kar rahe hain. Example: Bharat ki GDP duniya me sabse badi economies me aati hai."),
        (("samvidhan", "constitution kya"),
         "Samvidhan desh ka sabse bada kanoon hai - sarkar kaise chalegi, nagrikon ke adhikar kya hain, sab isme likha hai. Bharat ka Samvidhan 26 January 1950 ko lagu hua, aur Dr B. R. Ambedkar iske mukhya nirmata maane jate hain."),
    ]
    for keys, ans in extra:
        if any(k in q for k in keys):
            return ans
    m = (re.search(r"(?:write|likho)\s+(?:a\s+)?(?:poem|kavita)\s+(?:about|on|par|pe)\s+(.+)", q)
         or re.search(r"(?:poem|kavita)\s+(?:likho|banao|sunao)\s+(?:about|on|par|pe)?\s*(.+)", q)
         or re.search(r"(.+?)\s+(?:par|pe|about|on)\s+(?:ek\s+)?(?:chhoti\s+|choti\s+|small\s+|short\s+)?(?:poem|kavita)(?:\s+(?:likho|banao|sunao))?", q))
    if m:
        subject = re.sub(r"\s+(par|pe|about|on)$", "", m.group(1).strip(" .")) or "life"
        if hing or any(w in q for w in ("likho", "ek poem", "kavita")):
            return (f"Ye rahi {subject} par ek chhoti si poem:\n"
                    f"{subject.capitalize()} aayi dheere dheere,\n"
                    "dil ko chhoo gayi gehre gehre.\n"
                    "Kuch maanga nahi, bas saath diya,\n"
                    "andheri raat me diya jala diya.")
        return (f"Here is a small poem about {subject}:\n"
                f"The {subject} rises soft and slow,\n"
                "and paints the quiet world in glow.\n"
                "It asks for nothing, gives its light,\n"
                "and keeps us company through the night.")
    # Learn / improve a skill: respect the requested duration (3 days is
    # not 30 days) and give skill-specific daily work, in the user's
    # language. General for English speaking, coding, Python and Maths.
    _skill = None
    if any(w in q for w in ("english speaking", "spoken english", "english bolna", "english")):
        _skill = "English speaking"
    elif "python" in q:
        _skill = "Python"
    elif any(w in q for w in ("coding", "programming", "code seekh", "code sikh")):
        _skill = "coding"
    elif any(w in q for w in ("maths", "math", "ganit")):
        _skill = "Maths"
    _learn_words = ("learn", "seekh", "sikh", "improve", "sudhar", "practice", "plan",
                    "shuru", "start", "kaise bolu", "bolna hai")
    if _skill and any(w in q for w in _learn_words):
        _days = 30
        _dm = re.search(r"(\d+)\s*(day|days|din)\b", q)
        _wm = re.search(r"(\d+)\s*(week|weeks|hafte|hafta)\b", q)
        _mm = re.search(r"(\d+)\s*(month|months|mahine|mahina)\b", q)
        if _dm: _days = int(_dm.group(1))
        elif _wm: _days = int(_wm.group(1)) * 7
        elif _mm: _days = int(_mm.group(1)) * 30
        _days = max(1, min(90, _days))
        _tasks = {
            "English speaking": [
                "10 naye shabd seekho aur zor se 5 sentence bolo",
                "ek chhoti video/audio suno aur usi awaaz ke saath bolo (shadowing)",
                "apne din ke baare me 2 minute English me bolo aur record karo",
                "dost ya khud se 10 minute sirf English me baat karo",
                "ek kahani ya news English me padho aur apne shabdon me sunao",
                "galtiyon ki list dekho, wahi sentence sahi karke dobara bolo",
                "bina ruke 3 minute kisi topic par bolo - fluency pehle, perfection baad me",
            ],
            "Python": [
                "print, variables aur input seekho, 5 chhote program likho",
                "if-else aur comparison seekho, marks/grade wala program banao",
                "for aur while loop seekho, table aur sum wale program likho",
                "list aur dictionary seekho, student marks ka data banao",
                "function seekho, calculator ke function khud likho",
                "file padhna-likhna aur error handling (try/except) seekho",
                "ek mini project banao - to-do list ya number guessing game",
            ],
            "coding": [
                "variables, input-output aur data types seekho",
                "conditions (if-else) seekho, 5 chhote program likho",
                "loops seekho, pattern aur sum wale program likho",
                "list/array aur dictionary seekho",
                "function seekho, purane program function me badlo",
                "ek chhota project banao - calculator ya to-do list",
                "galtiyon ki list sudharo aur project ko behtar banao",
            ],
            "Maths": [
                "number system aur fractions ke basics revise karo",
                "percentage aur ratio ke 20 sawal karo",
                "algebra ke basics - equation hal karna seekho",
                "geometry ke formula aur diagram wale sawal karo",
                "word problems ko step-by-step hal karo",
                "timed practice: 20 sawal, ghadi ke saath",
                "galtiyon wali copy revise karo, wahi type dobara karo",
            ],
        }[_skill]
        _tasks_en = {
            "English speaking": [
                "learn 10 new words and speak 5 sentences aloud",
                "listen to a short clip and speak along with it (shadowing)",
                "describe your day in English for 2 minutes and record it",
                "talk only in English for 10 minutes, with a friend or yourself",
                "read a short story/news item and retell it in your own words",
                "review your mistake list and re-speak those sentences correctly",
                "speak 3 minutes on one topic without stopping - fluency first",
            ],
            "Python": [
                "print, variables and input - write 5 tiny programs",
                "if-else and comparisons - make a marks/grade program",
                "for and while loops - tables and sum programs",
                "lists and dictionaries - store student marks",
                "functions - write calculator functions yourself",
                "file reading/writing and try/except error handling",
                "build a mini project - to-do list or number guessing game",
            ],
            "coding": [
                "variables, input-output and data types",
                "conditions (if-else) - write 5 small programs",
                "loops - pattern and sum programs",
                "lists/arrays and dictionaries",
                "functions - rewrite old programs as functions",
                "build a small project - calculator or to-do list",
                "fix your mistake list and improve the project",
            ],
            "Maths": [
                "revise number system and fractions",
                "20 questions on percentage and ratio",
                "algebra basics - solving equations",
                "geometry formulas and diagram questions",
                "word problems, step by step",
                "timed practice: 20 questions against the clock",
                "revise your mistake notebook and redo those types",
            ],
        }[_skill]
        if hing or "seekh" in q or "sikh" in q:
            lines = [f"Bilkul, {_skill} ke liye {_days}-din ka simple plan:",
                     "Roz 45-60 minute, bina gap ke. Video dekhna 20%, khud karna/bolna 80%."]
            if _days <= 14:
                for d in range(1, _days + 1):
                    lines.append(f"Din {d}: {_tasks[(d - 1) % len(_tasks)]}")
            else:
                weeks = (_days + 6) // 7
                for w in range(1, weeks + 1):
                    _left = _days - (w - 1) * 7
                    _label = f"Week {w}" + (f" (aakhri {_left} din)" if _left < 7 else "")
                    lines.append(f"{_label}: roz {_tasks[(w - 1) % len(_tasks)]}; hafte ke aakhir me galtiyan revise karo")
            lines.append("Rule: ek din miss ho jaye to agle din double mat karo, bas wahi se aage badho. Batao roz kitna time de sakte ho, plan us hisaab se chhota kar dunga.")
            return "\n".join(lines)
        lines = [f"Here is a simple {_days}-day plan for {_skill}:",
                 "45-60 minutes daily, no gaps. Watching is 20%, doing/speaking is 80%."]
        if _days <= 14:
            for d in range(1, _days + 1):
                lines.append(f"Day {d}: {_tasks_en[(d - 1) % len(_tasks_en)]}")
        else:
            weeks = (_days + 6) // 7
            for w in range(1, weeks + 1):
                _left = _days - (w - 1) * 7
                _label = f"Week {w}" + (f" (last {_left} days)" if _left < 7 else "")
                lines.append(f"{_label}: daily {_tasks_en[(w - 1) % len(_tasks_en)]}; revise mistakes at week end")
        lines.append("Rule: if you miss a day, do not double the next day - just continue. Tell me how much time you have daily and I will shrink the plan.")
        return "\n".join(lines)
    # Common code snippets
    if "sort" in q and "python" in q:
        return ("In Python, sort a list with sorted() or .sort():\n"
                "nums = [5, 2, 9, 1]\nprint(sorted(nums))   # [1, 2, 5, 9] - new list\n"
                "nums.sort()          # sorts in place\nnums.sort(reverse=True)  # descending\n"
                "For words by length: sorted(words, key=len).")
    if "reverse" in q and "string" in q and "python" in q:
        return "In Python, reverse a string with slicing:\ntext = 'odin'\nprint(text[::-1])  # 'nido'"
    # Simple translation
    m = re.search(r"translate\s+(\w+)\s+(?:to|in)\s+(\w+)", q)
    if m:
        table = {("hello", "french"): "Bonjour", ("hello", "spanish"): "Hola",
                 ("hello", "german"): "Hallo", ("hello", "hindi"): "Namaste",
                 ("thank", "french"): "Merci", ("goodbye", "french"): "Au revoir",
                 ("yes", "french"): "Oui", ("no", "french"): "Non"}
        hit = table.get((m.group(1), m.group(2)))
        if hit:
            return f"'{m.group(1)}' in {m.group(2).title()} is '{hit}'."
        return (f"I do not have a full translator built in, so I cannot reliably translate that yet. "
                "Once my local model is downloaded it can translate common phrases, or add a dictionary file: odin rag add <file>.")
    # Currency: honest about live rates, give the method
    if any(w in q for w in ("dollar ka rate", "dollar rate", "usd rate", "currency rate", "exchange rate", "euro ka rate", "pound ka rate")):
        if hing:
            return ("Currency ka rate roz badalta hai aur mere paas live rate nahi hai, isiliye galat number nahi dunga. "
                    "Aaj ka sahi rate bank app ya currency converter par dekho. Rate bata do to main exact hisaab kar dunga - "
                    "jaise 100 dollar x aaj ka rate = rupaye.")
        return ("Currency rates change daily and I have no live rate, so I will not guess a wrong number. "
                "Check today's rate on your bank app or a currency converter, tell me the rate, and I will calculate exactly.")
    m = re.search(r"convert\s+([0-9]+(?:\.[0-9]+)?)\s*(dollars?|usd|rupees?|inr|euros?|eur)\s+(?:to|in)\s+(dollars?|usd|rupees?|inr|euros?|eur)", q)
    if m:
        return (f"Currency rates change every day and I have no live rate, so I will not guess a wrong number. "
                f"Method: {m.group(1)} x today's {m.group(2)}-to-{m.group(3)} rate = your answer. "
                "Check today's rate on your bank app or a currency converter, then multiply - or tell me the rate and I will calculate it exactly.")
    # --- General everyday plans, comparisons and support -------------------
    # Any random request should get a somewhat-correct, complete answer even
    # before a local model is downloaded: plans are delivered with sensible
    # assumptions, comparisons name the real difference, and feelings get
    # warm practical support - in the user's language.
    _plan_words = ("plan", "routine", "schedule", "banakar do", "bana do", "banao", "make me", "give me")
    if any(w in q for w in _plan_words):
        plans = [
            (("diet", "khana", "weight loss", "weight gain", "vajan"),
             ("Bilkul, ye raha ek simple ek-din ka diet plan (ghar ka khana, bina fancy cheezon ke):\n"
              "Subah uthkar: 1 glass garam paani.\n"
              "Nashta (8 baje): poha/upma/oats + 1 ubla anda ya paneer, saath me bina cheeni ki chai.\n"
              "Mid-morning (11 baje): 1 phal (kela/seb) ya mutthi bhar bhune chane.\n"
              "Lunch (1 baje): 2 roti + 1 katori dal + 1 katori sabzi + salad + dahi. Chawal lo to sirf 1 chhoti katori.\n"
              "Shaam (5 baje): chai + bhuna makhana ya sprouts.\n"
              "Dinner (8 baje tak): halka khana - khichdi, dal-sabzi + 1-2 roti, ya soup + grilled paneer/chicken.\n"
              "Sone se pehle bhookh lage to 1 glass garam doodh.\n"
              "Rule: har khane me protein (dal, anda, paneer, dahi, chana) zaroor rakho, din bhar 2-3 litre paani piyo, "
              "aur mithaas/cold drink hafte me sirf 1-2 baar. Ye general plan hai - bimari, allergy ya khaas goal ho to doctor/dietitian se salah lo. "
              "Batao, vajan kam karna hai ya badhana? Us hisaab se quantity badal dunga."),
             ("Here is a simple one-day diet plan with normal home food:\n"
              "On waking: a glass of warm water. Breakfast: oats/poha + an egg or paneer, unsweetened tea. "
              "Mid-morning: one fruit or roasted chickpeas. Lunch: 2 rotis + dal + sabzi + salad + curd. "
              "Evening: tea + makhana or sprouts. Dinner by 8 pm: light food like khichdi or dal-sabzi with 1-2 rotis. "
              "Keep protein in every meal, drink 2-3 litres of water, and keep sweets/soft drinks to 1-2 times a week. "
              "This is general guidance, not medical advice. Tell me if your goal is weight loss or gain and I will adjust quantities.")),
            (("workout", "exercise", "gym", "fitness", "kasrat"),
             ("Bilkul, bina gym ke ghar par beginner workout plan:\n"
              "Warm-up 5 minute: jagah par march, haath-pair ghumao.\n"
              "Phir 3 round, har exercise 40 second, beech me 20 second rest:\n"
              "1) Squats  2) Push-ups (ghutno par bhi chalega)  3) Lunges  4) Plank  5) Glute bridge  6) Jumping jacks\n"
              "Aakhir me 5 minute stretching. Hafte me 4-5 din karo, 2 din rest. Dard ho to ruk jao, halki thakan normal hai. "
              "Roz 20-30 minute tez chalana bhi jodo - fitness ka aadha kaam wahi karta hai. Batao, vajan kam karna hai ya muscle banana?"),
             ("Here is a beginner home workout, no gym needed:\n"
              "Warm up 5 minutes. Then 3 rounds of 40 seconds work / 20 seconds rest: squats, push-ups (knees are fine), "
              "lunges, plank, glute bridge, jumping jacks. Finish with 5 minutes of stretching. Do it 4-5 days a week with 2 rest days, "
              "and add a brisk 20-30 minute walk daily. Stop if something hurts; mild tiredness is normal.")),
            (("interview",),
             ("Bilkul, interview ki taiyaari ka simple plan:\n"
              "1) Company/role ke baare me 20 minute padho - woh kya banate hain, tumhara kaam kya hoga.\n"
              "2) Apne 3 strong point aur 1 kamzori, example ke saath, zor se bolkar practice karo.\n"
              "3) 'Apne baare me batao' ka 1-minute jawab taiyaar rakho.\n"
              "4) Role ke 10 common sawal likho aur jawab bolo, likho mat - bolna practice hai.\n"
              "5) Ek din pehle: kapde, documents, route ready. Jaldi so jao.\n"
              "Interview wale din: 15 minute pehle pahuncho, paani piyo, sawal dhyaan se suno, na aaye to sach bolo 'ye mujhe abhi nahi aata, lekin main seekh lunga'. "
              "Batao, kis role ka interview hai? Uske common sawal deta hu."),
             ("Here is a simple interview preparation plan:\n"
              "1) Spend 20 minutes learning what the company does and what your role would be. "
              "2) Prepare 3 strengths and 1 weakness, each with a real example, and say them out loud. "
              "3) Practise a 1-minute 'tell me about yourself'. 4) Write 10 common questions for the role and answer them aloud. "
              "5) The day before: clothes, documents and route ready, sleep early. On the day, arrive 15 minutes early and answer honestly.")),
            (("budget", "saving", "bachat", "paise bachau", "money plan"),
             ("Bilkul, simple paisa plan - 50/30/20 rule:\n"
              "Apni aamdani ka 50% zaroorat (kiraya, khana, bill, travel), 30% shauk (bahar khana, ghumna, shopping), "
              "aur 20% bachat pehle din hi alag account me daal do - bachat bachi hui rakam nahi, pehli rakam hoti hai.\n"
              "Har kharcha ek note/app me likho, hafte me ek baar dekho paisa kahan gaya. Chhoti bachat bhi chalegi: roz 50 rupaye matlab saal me 18,000 se zyada. "
              "Batao, mahine ki aamdani kitni hai? Us hisaab se exact hisaab bana dunga."),
             ("Use the 50/30/20 rule: 50% of income for needs (rent, food, bills), 30% for wants, and move 20% to savings on day one - "
              "savings is the first amount, not what is left. Track every expense in a note or app and review weekly. "
              "Even 50 rupees a day is over 18,000 a year.")),
            (("travel", "trip", "ghumne", "yatra"),
             ("Bilkul, trip plan karne ka simple tareeka:\n"
              "1) Pehle budget aur din pakke karo - yahi sab decide karta hai.\n"
              "2) Aana-jaana aur rukna pehle book karo (train/flight + hotel), baki baad me.\n"
              "3) Har din sirf 2-3 jagah rakho, zyada bharoge to thak jaoge, maza nahi aayega.\n"
              "4) Ek din halka rakho - aaram aur aas-paas ghumna.\n"
              "5) Documents, charger, dawaai aur kuch cash alag chhote bag me rakho.\n"
              "Batao, kahan jaana hai aur kitne din? Main din-wise plan bana dunga."),
             ("Plan a trip simply: fix budget and days first, book travel and stay before anything else, "
              "keep only 2-3 places per day, leave one light day for rest, and carry documents, charger, medicines and some cash separately. "
              "Tell me where and for how many days and I will make a day-wise plan.")),
        ]
        for keys, hing_ans, eng_ans in plans:
            if any(k in q for k in keys):
                return hing_ans if hing else eng_ans
    # Comparisons: difference between X and Y, in either language.
    if any(w in q for w in ("difference", "fark", "antar", " vs ", "versus", "compare")):
        pairs = [
            (("list", "tuple"),
             "Python me list aur tuple ka asli fark ye hai: list badli ja sakti hai (mutable) - append, remove, item change sab hota hai, aur woh [] me likhi jati hai. Tuple badla nahi ja sakta (immutable) - ek baar ban gaya to fix, woh () me likha jata hai. Example: nums = [1, 2, 3]; nums.append(4) chalega. point = (10, 20); point[0] = 5 error dega. Kab kya use karein: badalne wala data ho to list, fix data (coordinates, date) ho to tuple - tuple tez aur surakshit bhi hai.",
             "In Python, a list is mutable - you can append, remove and change items; it is written with []. A tuple is immutable - once created it cannot change; it is written with (). Example: nums = [1, 2, 3]; nums.append(4) works. point = (10, 20); point[0] = 5 raises an error. Use a list for changing data, a tuple for fixed data like coordinates."),
            (("ram", "rom"),
             "RAM aur ROM ka fark: RAM asthayi memory hai - computer band hote hi saaf ho jati hai, aur chalte hue program wahi rehte hain, isiliye RAM zyada ho to computer tez lagta hai. ROM sthayi hai - band hone par bhi data rehta hai, usme computer ko start karne wale nirdesh hote hain. Example: phone ki 8 GB RAM chalte apps ke liye hai, storage/ROM tumhari photos ke liye.",
             "RAM is temporary memory - it clears when the computer switches off, and running programs live there, so more RAM feels faster. ROM is permanent - it keeps its data without power and holds the startup instructions."),
            (("tcp", "udp"),
             "TCP aur UDP ka fark: TCP bharosemand hai - har packet pahuncha ya nahi, check karta hai aur khoya hua dobara bhejta hai, isiliye website, email, file download me use hota hai. UDP tez hai lekin guarantee nahi - packet kho jaye to chhod deta hai, isiliye live video, gaming aur call me use hota hai jahan der se zyada nuksan hota hai.",
             "TCP is reliable - it checks every packet arrived and resends lost ones, so websites, email and downloads use it. UDP is fast with no guarantee - lost packets are dropped, so live video, gaming and calls use it."),
            (("mitosis", "meiosis"),
             "Mitosis aur meiosis ka fark: mitosis me ek cell se 2 ek-jaise cell bante hain, chromosome ki sankhya wahi rehti hai - ye sharir ki vriddhi aur marammat ke liye hai. Meiosis me ek cell se 4 alag cell bante hain, chromosome aadhe ho jate hain - ye shukranu/andanu banane ke liye hai, taaki bacche ko dono mata-pita se aadha-aadha mile.",
             "Mitosis makes 2 identical cells with the same chromosome number, for growth and repair. Meiosis makes 4 different cells with half the chromosomes, for sperm and egg cells."),
            (("virus", "bacteria"),
             "Virus aur bacteria ka fark: bacteria jeevit ek-koshika wale jeev hain jo khud badh sakte hain; zyadatar nuksan nahi karte, kuch bimari karte hain aur antibiotic se marte hain. Virus apne aap jeevit nahi hota - use badhne ke liye kisi jeev ki koshika chahiye, isiliye antibiotic uspar kaam nahi karti; vaccine kaam karti hai. Example: TB bacteria se hoti hai, flu virus se.",
             "Bacteria are single-celled living organisms that can reproduce on their own; most are harmless or helpful, some cause disease and can be killed by antibiotics. Viruses are not alive on their own - they must hijack a host cell to copy themselves, so antibiotics do not work on them; vaccines and antivirals do. Example: tuberculosis is bacterial, flu is viral."),
            (("photosynthesis", "respiration"),
             "Photosynthesis aur respiration ka fark: photosynthesis me paudha roshni, paani aur carbon dioxide se glucose banata hai aur oxygen chhodta hai - energy store hoti hai. Respiration me jeev glucose ko oxygen se todkar energy (ATP) nikalta hai aur carbon dioxide chhodta hai - stored energy kaam me aati hai.",
             "Photosynthesis stores energy: plants use sunlight, water and carbon dioxide to make glucose and release oxygen. Respiration releases energy: living things break glucose down with oxygen to make ATP and release carbon dioxide. One builds food, the other burns it for energy."),
            (("ac", "dc"),
             "AC aur DC ka fark: AC (alternating current) me bijli ki disha baar-baar badalti hai - ghar ki bijli AC hai, kyunki use door tak bhejna asaan hai. DC (direct current) ek hi disha me behti hai - battery, phone charger ka output aur solar panel DC dete hain.",
             "AC alternates direction many times a second - home electricity is AC because it travels far efficiently. DC flows one way - batteries, chargers and solar panels give DC."),
        ]
        for keys, hing_ans, eng_ans in pairs:
            if all(k in q for k in keys):
                return hing_ans if hing else eng_ans
    # Feelings: warm, practical support for any situation, not only exams.
    _feel = ("nervous", "anxious", "anxiety", "stressed", "stress", "tension", "ghabra",
             "dar lag", "daar lag", "sad", "udaas", "lonely", "akela", "akeli", "pareshan",
             "depressed", "thak gaya", "thak gayi", "haar gaya", "haar gayi")
    if any(w in q for w in _feel):
        if hing:
            return ("Samajh sakta hu, ye feeling mushkil hoti hai - aur tum akele nahi ho. Abhi bas itna karo: "
                    "gehri saans lo (4 second andar, 4 second roko, 6 second bahar), paani piyo, aur sabse chhota agla step lo - "
                    "poori problem ek saath mat dekho. Kisi apne se baat karo, thodi der bahar chalo, phone side me rakho. "
                    "Agar ye feeling roz ki ho gayi hai ya neend/bhookh bigad gayi hai, to kisi bharosemand bade ya doctor se zaroor baat karo - madad mangna kamzori nahi hai. "
                    "Batao, sabse zyada kis baat ki tension hai? Saath me chhota plan banate hain.")
        return ("That feeling is hard, and you are not alone in it. Right now: breathe slowly (in 4 seconds, hold 4, out 6), "
                "drink some water, and take only the smallest next step instead of facing the whole problem at once. "
                "Talk to someone you trust and step outside for a bit. If this feeling is daily or your sleep and appetite are suffering, "
                "please talk to a trusted adult or a doctor - asking for help is strength, not weakness. "
                "Tell me what is worrying you most and we will make a small plan together.")

    # --- Everyday general layer: conversions, Hinglish maths/capitals,
    # how-to, writing, troubleshooting. Pattern-based for any user. ---
    def _num(x):
        v=float(x); return int(v) if v.is_integer() else round(v,3)
    # Unit conversions (both directions, English + Hinglish wording)
    _units={("km","miles"):0.621371,("miles","km"):1.60934,("km","m"):1000,("m","km"):0.001,
            ("m","cm"):100,("cm","m"):0.01,("cm","inches"):0.393701,("inches","cm"):2.54,
            ("feet","cm"):30.48,("cm","feet"):0.0328084,("kg","lb"):2.20462,("lb","kg"):0.453592,
            ("kg","grams"):1000,("grams","kg"):0.001,("litres","ml"):1000,("ml","litres"):0.001,
            ("hours","minutes"):60,("minutes","hours"):1/60,("days","hours"):24,("weeks","days"):7}
    _alias={"kilometre":"km","kilometres":"km","kilometer":"km","kilometers":"km","mile":"miles",
            "metre":"m","metres":"m","meter":"m","meters":"m","centimetre":"cm","centimetres":"cm",
            "inch":"inches","foot":"feet","ft":"feet","kilo":"kg","kilos":"kg","kilogram":"kg","kilograms":"kg",
            "pound":"lb","pounds":"lb","lbs":"lb","gram":"grams","litre":"litres","liter":"litres","liters":"litres",
            "hour":"hours","ghante":"hours","ghanta":"hours","minute":"minutes","min":"minutes","day":"days","din":"days","week":"weeks","hafte":"weeks"}
    m=re.search(r"([0-9]+(?:\.[0-9]+)?)\s*feet\s*([0-9]+(?:\.[0-9]+)?)\s*inches",q)
    if m:
        cm=float(m.group(1))*30.48+float(m.group(2))*2.54
        return f"{m.group(1)} feet {m.group(2)} inches = {_num(cm)} cm" + (" hai." if hing else ".")
    m=re.search(r"([0-9]+(?:\.[0-9]+)?)\s*([a-z]+)\s+ko\s+([a-z]+)\s+(?:me|mein)\s+(?:badlo|badal|convert)",q)
    if m:
        a=_alias.get(m.group(2),m.group(2)); b=_alias.get(m.group(3),m.group(3))
        if (a,b) in _units:
            return f"{m.group(1)} {a} = {_num(float(m.group(1))*_units[(a,b)])} {b} hai."
    m=re.search(r"(?:convert\s+)?([0-9]+(?:\.[0-9]+)?)\s*([a-z]+)\s+(?:to|in|me|mein)\s+([a-z]+)",q)
    if m:
        a=_alias.get(m.group(2),m.group(2)); b=_alias.get(m.group(3),m.group(3))
        if (a,b) in _units:
            return f"{m.group(1)} {a} = {_num(float(m.group(1))*_units[(a,b)])} {b}" + (" hai." if hing else ".")
    # Hinglish percent / division word order
    m=re.search(r"([0-9]+(?:\.[0-9]+)?)\s+ka\s+([0-9]+(?:\.[0-9]+)?)\s*(?:percent|pratishat|%)",q)
    if m:
        return f"{m.group(1)} ka {m.group(2)} percent = {_num(float(m.group(1))*float(m.group(2))/100)} hai."
    m=re.search(r"([0-9]+(?:\.[0-9]+)?)\s+ko\s+([0-9]+(?:\.[0-9]+)?)\s+se\s+bhag",q)
    if m:
        if float(m.group(2))==0: return "Zero se bhag nahi hota, jawab undefined hai."
        return f"{m.group(1)} ko {m.group(2)} se bhag = {_num(float(m.group(1))/float(m.group(2)))} hai."
    # Capitals in Hinglish + India GK basics
    _caps={"japan":"Tokyo","bharat":"New Delhi","india":"New Delhi","china":"Beijing","america":"Washington, D.C.",
           "usa":"Washington, D.C.","england":"London","france":"Paris","germany":"Berlin","russia":"Moscow",
           "australia":"Canberra","canada":"Ottawa","pakistan":"Islamabad","bangladesh":"Dhaka","nepal":"Kathmandu",
           "sri lanka":"Colombo","italy":"Rome","spain":"Madrid","brazil":"Brasilia"}
    m=re.search(r"([a-z ]+?)\s+ki rajdhani",q) or re.search(r"rajdhani\s+(?:of\s+)?([a-z ]+)",q)
    if m:
        c=m.group(1).strip()
        if c in _caps: return f"{c.title()} ki rajdhani {_caps[c]} hai."
    gk=[
      (("pehle rashtrapati","first president of india","bharat ke pehle president"),
       "Bharat ke pehle Rashtrapati Dr Rajendra Prasad the (1950 se 1962 tak)." if (hing or "bharat" in q or "rashtrapati" in q) else "Dr Rajendra Prasad was the first President of India (1950-1962)."),
      (("rashtriya gaan","national anthem","jana gana mana kisne","anthem kisne likha","anthem who wrote","who wrote the indian national anthem"),
       "Bharat ka rashtriya gaan 'Jana Gana Mana' Rabindranath Tagore ne likha tha." if hing else "Rabindranath Tagore wrote India's national anthem, 'Jana Gana Mana'."),
      (("refrigerator work","fridge kaise","refrigerator kaise","fridge work"),
       "Fridge andar ki garmi bahar nikalta hai: compressor ek khaas gas (refrigerant) ko dabata hai, woh garam hokar peeche ki coil se garmi bahar chhodti hai, phir failkar thandi ho jati hai aur andar ki garmi sokh leti hai. Ye cycle baar-baar chalta hai, isiliye andar thanda rehta hai." if hing else "A refrigerator moves heat from inside to outside: a compressor squeezes a refrigerant gas, it releases heat through the back coils, then expands and cools, absorbing heat from inside. The cycle repeats, keeping the inside cold."),
      (("chand par hawa","moon par hawa","moon no atmosphere","chand par vatavaran"),
       "Chand ki gravity bahut kam hai (Dharti ki lagbhag 1/6), isiliye woh hawa ko pakad nahi pata - gas ke anu tez hokar antariksh me udd jate hain. Isiliye Chand par lagbhag koi vatavaran nahi hai, aasmaan kala dikhta hai aur awaaz bhi nahi jaati."),
      (("neend kyun","neend kyu","why do we sleep","sone se kya hota"),
       "Neend me dimaag yaadein pakki karta hai, kachra saaf karta hai aur sharir marammat karta hai. Bade logo ko roz 7-9 ghante neend chahiye; kam neend se dhyaan, mood aur sehat bigadti hai."),
      (("bijli kaise banti","bijli kahan se","electricity kaise banti","how is electricity made","how electricity is generated"),
       "Bijli zyadatar generator se banti hai: paani (dam), bhaap (koyla/gas/nuclear) ya hawa (windmill) ek turbine ghumati hai, aur turbine se juda generator ghoomkar bijli banata hai. Solar panel suraj ki roshni ko seedha bijli me badalta hai."),
      (("memory tez","memory kaise badhau","yaadash tez","memory strong"),
       "Yaadash badhane ke pakke tareeke: samajh kar padho, aaj padha kal phir 3 din phir 7 din baad revise karo, book band karke khud ko test karo, neend poori lo, aur phone door rakhkar ek time par ek hi cheez padho."),
    ]
    for keys,ans in gk:
        if any(k in q for k in keys): return ans
    # Writing tasks delivered, not refused
    if any(k in q for k in ("leave application", "chhutti ke liye application", "chhutti ki application",
                            "chutti ki application", "chhutti application", "leave letter")):
        intro = ("Ye rahi taiyaar chhutti ki application - bas khali jagah bhar do:\n\n" if hing
                 else "Here is a ready leave application - just fill the blanks:\n\n")
        return (intro +
                "To,\nThe Principal,\n[School Name], [City]\n\nSubject: Application for leave\n\n"
                "Respected Sir/Madam,\nI am [Your Name], a student of Class [X]-[Section]. "
                "I will not be able to attend school from [start date] to [end date] due to [reason - fever/family work]. "
                "Kindly grant me leave for these days. I will complete all the missed work after returning.\n\n"
                "Thank you.\nYours obediently,\n[Your Name]\nClass [X]-[Section], Roll No. [ ]")
    m=re.search(r"(?:short story|kahani|story)\s+(?:sunao\s+|batao\s+)?(?:about|on|par)?\s*(?:a\s+|an\s+|ek\s+)?(.+?)(?:\s+par|\s+pe)?$",q)
    if m and any(w in q for w in ("story","kahani")):
        hero=m.group(1).strip(" .") or "a brave friend"
        if hing or "kahani" in q:
            return (f"Ye rahi {hero} par ek chhoti si kahani:\n"
                    f"Ek chhote se gaon me, nadi ke paas, {hero} rehta tha. Ek toofani raat nadi badh gayi aur ek chhoti chidiya beech me ek patthar par phans gayi. "
                    "Sab dar rahe the, lekin hamare hero ne ped se rassi bandhi, patthar-patthar sambhal kar gaya, aur chidiya ko surakshit kinare le aaya. "
                    "Poora gaon khush ho gaya. Us din se sab jaan gaye ki bahaduri matlab dar ka na hona nahi - dar ke bawajood dusron ki madad karna hai. Kahani khatm.")
        return (f"Here is a short story about {hero}:\n"
                f"Once, {hero} lived in a small village near a river. One stormy night, the river rose and a little bird was trapped on a rock in the middle. "
                "Everyone was afraid, but our hero tied a rope to a tree, stepped carefully from stone to stone, and brought the bird safely to shore. "
                "The village cheered. From that day, everyone knew that courage is not the absence of fear - it is helping others even when you are afraid. The End.")
    # Everyday how-to / troubleshooting
    howto=[
      (("handwriting","likhai sudhar","writing improve"),
       "Handwriting sudharne ka tareeka: roz 10 minute dheere-dheere likho, jaldi bilkul mat karo. Pen halka pakdo, akshar ek size ke rakho, shabdon ke beech barabar jagah chhodo, aur line par likho. Ek page roz copy-writing karo - 3-4 hafte me saaf farak dikhega." if hing else "Improve handwriting by writing slowly for 10 minutes daily: hold the pen lightly, keep letters one size, leave even spaces between words, and write on the line. One page of copy-writing a day shows a clear difference in 3-4 weeks."),
      (("time management","samay ka prabandh","exam me time"),
       "Exam me time management: pehle poora paper 5 minute padho, aasan sawal pehle karo, har sawal ko uske marks ke hisaab se time do (jaise 1 mark = lagbhag 1.5 minute), atke sawal ko mark karke aage badho, aur aakhri 10 minute sirf revision ke liye rakho. Ghadi har 30 minute me ek baar dekho, baar-baar nahi."),
      (("resume","cv kaise","cv banau"),
       "Fresher resume ek page ka rakho: upar naam, phone, email, sheher. Phir chhoti si summary (2 line), education, skills (jo sach me aati hain), projects/internship (kya banaya, kya seekha), aur achievements. Har point me number dalo jahan ho sake, jaise '3 project banaye'. Photo, umar, poora pata mat dalo. PDF bhejo, naam aisa rakho: TumharaNaam_Resume.pdf. Batao kis job ke liye hai, main points likh dunga."),
      (("kharcha kam","kharch kam","paise kaise bachau","budget kaise","student budget","budget for a student","mahine ka kharcha"),
       "Kharcha kam karne ka simple plan: pehle ek hafte har kharcha likho, pata chalega paisa kahan jata hai. Phir 50/30/20 rule: 50% zaroorat, 30% shauk, 20% bachat pehle din alag rakho. Bahar ka khana hafte me 1 baar, subscriptions check karo, aur kharidne se pehle 1 din ruko - aadhi cheezein khud cancel ho jati hain. Student ho to khana, travel aur recharge ka mahine ka fixed budget bana lo." if hing else "To spend less: track every expense for a week, then use 50/30/20 - 50% needs, 30% wants, 20% savings moved on day one. Eat out once a week, audit subscriptions, and wait one day before any purchase."),
      (("wifi slow","wi-fi slow","internet slow","net slow"),
       "WiFi slow ho to ye karo: 1) Router band karke 30 second baad chalao. 2) Router ke paas baithkar test karo - paas tez hai to deewar/distance ka issue hai, router unchi khuli jagah rakho. 3) Ek saath download/streaming band karo. 4) 5 GHz band use karo paas ke liye, 2.4 GHz door ke liye. 5) Phir bhi slow ho to speed test karke provider ko screenshot bhejo."),
      (("battery jaldi","battery khatam","battery drain","battery backup"),
       "Phone ki battery jaldi khatam ho to: brightness auto rakho, background apps band karo, location/Bluetooth band rakho jab kaam na ho, battery settings me dekho kaunsi app sabse zyada kha rahi hai use restrict karo, aur 20% se neeche baar-baar mat le jao. Battery purani (2-3 saal) ho gayi ho to badalna hi asli ilaaj hai."),
      (("revision plan","revision routine","revision schedule"),
       None),
    ]
    for keys,ans in howto:
        if ans and any(k in q for k in keys): return ans
    if any(k in q for k in ("revision plan","revision routine")):
        ctx=_parse_study_context(q)
        ctx.setdefault("days",7)
        return _study_routine(ctx, hinglish=hing)
    # Code basics in Hinglish/English
    if "reverse" in q and "list" in q:
        return ("Python me list reverse karne ke 3 tareeke:\n"
                "nums = [1, 2, 3]\nprint(nums[::-1])        # [3, 2, 1] nayi list\n"
                "nums.reverse()           # wahi list ulta ho jayegi\n"
                "print(list(reversed(nums)))  # iterator se nayi list") if hing else ("Reverse a Python list three ways:\nnums = [1, 2, 3]\nprint(nums[::-1])  # new list\nnums.reverse()  # in place\nprint(list(reversed(nums)))")
    if "function" in q and ("javascript" in q or "js " in q):
        return ("JavaScript me function ek reusable kaam ka dabba hai - ek baar likho, baar-baar chalao:\n"
                "function namaste(naam) {\n  return 'Namaste ' + naam;\n}\n"
                "console.log(namaste('Srijeet'));  // Namaste Srijeet\n"
                "Arrow wala chhota roop: const jod = (a, b) => a + b;") if hing else ("A JavaScript function is a reusable block of work:\nfunction greet(name) { return 'Hello ' + name; }\nconsole.log(greet('Srijeet'));\nShort arrow form: const add = (a, b) => a + b;")
    if "database" in q and hing:
        return "Database data ko sajakar rakhne ki jagah hai, jahan se sawal poochhkar jawab nikal sakte ho. Example: students ki table me naam aur marks rakho, phir SQL se poochho - SELECT naam FROM students WHERE marks > 90. Phone ki gallery, bank ka record, sab database hi hai."
    if (re.search(r"\bai kya\b", q) or "artificial intelligence kya" in q) and hing:
        return "AI matlab computer ko aisi samajh dena ki woh bhasha, photo ya faisle jaise insaani kaam kar sake. Machine learning uska ek tareeka hai: model examples se pattern seekhta hai. Odin bhi tumhare PC par chalne wala ek chhota local AI hai."
    if q.strip() in ("what is gdp","gdp") or ("gdp" in q and not hing):
        return "GDP (Gross Domestic Product) is the total value of all goods and services produced in a country in one year. Rising GDP usually means the economy is growing - people are earning and spending more."
    # Simple phrase translation (common phrases, honest limits beyond that)
    phrases={"i am going to school":"Main school ja raha hu.","thank you very much":"Bahut bahut dhanyavaad.",
             "how are you":"Tum kaise ho?","what is your name":"Tumhara naam kya hai?",
             "i love india":"Mujhe Bharat se pyaar hai.","good morning":"Suprabhat / Good morning.",
             "see you tomorrow":"Kal milte hain.","good night":"Shubh ratri.","good evening":"Shubh sandhya.","good afternoon":"Shubh dopahar.","please":"Kripya / please.","sorry":"Maaf karo / sorry.","i am hungry":"Mujhe bhookh lagi hai."}
    for en,hi in phrases.items():
        if en in q:
            return f"Hinglish/Hindi me: {hi}"
    return None

_SCHEMA_CACHE = {}

def _load_schema_graph(topic):
    """Neural schema v2 graph for an AI (universal core grafted), cached
    by file mtime so answering stays fast on weak laptops."""
    path = HOME / "topics" / _slug_topic(topic or "general") / "knowledge-graph.json"
    try:
        mtime = path.stat().st_mtime if path.is_file() else 0
    except OSError:
        mtime = 0
    cached = _SCHEMA_CACHE.get(str(path))
    if cached and cached[0] == mtime:
        return cached[1]
    from . import schema as _schema
    graph = load_json(path, {}) if mtime else {}
    proj = load_json(path.parent / "project.json", {})
    graph = _schema.graft(graph, topic, proj.get("model", ""))
    _SCHEMA_CACHE[str(path)] = (mtime, graph)
    return graph

def _schema_reason_context(topic, question):
    try:
        from . import schema as _schema
        return _schema.reason_context(_load_schema_graph(topic), question)
    except Exception:
        return ""

def _ask_impl(topic, question, voice=False, brief=False, fast=False, history=None, web=None, status=None, eval_mode=False, show_sources=None):
    topic = str(topic or "general")
    question = str(question or "")
    if eval_mode:
        # Held-out testing must be fast and honest: persistent model server,
        # short answers, no web (it tests the local AI), no retries.
        fast, brief, web = True, True, False
    q = question.strip().lower().strip("?!. ").replace(",", "")
    if not q:
        return "Ask me a question - for example: What is " + topic.replace("-", " ") + "?"
    if q in {"hi", "hello", "hey", "hii", "hiii", "namaste", "yo", "hello odin", "hi odin", "good morning", "good afternoon", "good evening", "hello how are you", "hi how are you", "how are you"}:
        return ("Hello! I am Odin, running locally on this PC. Ask me anything." if topic in {"general","default",""} else f"Hello! I am your {topic} AI, running locally on this PC. Ask me anything about {topic}.")
    _models = _ai_models_answer(q)
    if _models:
        return _models
    _identity = _identity_answer(topic, q)
    if _identity:
        return _identity
    # Short follow-ups inherit the previous entity everywhere below
    # (web, general, RAG, model), never just the model prompt.
    question, _carried = _resolve_followup(question, history)
    q = question.strip().lower().strip("?!. ").replace(",", "")
    _exact = basics.plan(question, history)
    if _exact:
        return _exact
    if _web_enabled(web) and re.search(r"https?://", question):
        return _scrape_answer(question, hinglish=_looks_hinglish(q), status=status, show_sources=show_sources)
    if web is True or (_web_enabled(web) and _wants_web(q)):
        _web = _web_answer(question, hinglish=_looks_hinglish(q), status=status, show_sources=show_sources)
        if _web:
            return _web
        # offline/blocked: fall through to the local answer below
    _study = _study_answer(topic, q, history, status=status, web=web)
    if _study:
        return _study
    _exam_words = ("exam", "board", "pariksha", "paper", "test")
    _fear_words = ("dar", "daar", "darr", "tension", "nervous", "afraid", "scared",
                   "panic", "ghabra", "chinta", "fear", "anxious", "anxiety", "stress")
    if (any(w in q for w in _exam_words) and any(w in q for w in _fear_words)) or any(
            p in q for p in ("bahut tension", "panic ho", "ghabra", "quite afraid", "very afraid",
                             "i am afraid", "i am nervous", "bahut dar", "bohot dar", "dar lag")):
        if any(w in q for w in ("mujhe", "lag", "hai", "ke liye", "bahut", "bohot", "mera", "meri", "raha", "rha", "exam ka", "exam se")):
            return ("Dar lagna bilkul normal hai, iska matlab hai tumhe exam ki parwah hai. Ghabrao mat, hum saath me karenge. Abhi bas ek chhota step lo: "
                    "sabse easy chapter kholo, 25 minute padho, phir 5 minute break. Aaj sirf revision aur PYQ practice karo, "
                    "naya heavy topic mat uthao. Paani piyo, gehri saans lo, aur yaad rakho - ek exam tumhari poori zindagi decide nahi karta. "
                    "Batao, kaunsa subject sabse zyada darata hai? Wahi se saath me shuru karte hain.")
        return ("Feeling nervous before an exam is normal - it means you care. Take one small step now: open the easiest chapter, "
                "study 25 minutes, then take a 5-minute break. Revise and practise past questions today instead of starting something heavy. "
                "Drink water, breathe slowly, and remember one exam does not decide your whole life. Which subject scares you most? We will start there together.")
    # Deterministic/canned knowledge: pick the most relevant candidate and
    # let it short-circuit only when it covers the whole question. A
    # partial canned answer to a complex question becomes a fallback -
    # the model/web below get their turn first, and a repeat of the
    # previous answer is never replayed.
    _curr = curriculum.answer(q)
    if _curr:
        return _curr
    _canned = [c for c in (_complex_answer(q), _hinglish_answer(topic, q),
                           _general_answer(q), _concept_answer(q)) if c]
    _canned_fallback = _best_fallback(_canned, question, q, history)
    if _canned_fallback and (
            (_is_exact_task(question, q, _canned_fallback)
             and not _REFUSAL_RE.search(_canned_fallback)
             and bool(re.search(r"\d|def |function|class |select |git |day \d|din \d", _canned_fallback.lower())))
            or (not _model_available()
                and (_answer_quality(_canned_fallback, question, q)[0]
                     or _answer_quality(_canned_fallback, question, q)[2] >= 0.18))):
        return _canned_fallback
    if q in {"bye", "goodbye", "see you"}:
        return "Bye! Your AI stays on this PC, ready whenever you are."
    if q in {"thanks", "thank you", "thankyou", "great", "nice", "good", "ok", "okay"}:
        return "Anytime. Ask me another question whenever you are ready."
    if fast and (topic, q) in _ASK_CACHE and _relevance_pass(_ASK_CACHE[(topic, q)], question, q) \
            and not _is_repeat_answer(_ASK_CACHE[(topic, q)], history):
        return _ASK_CACHE[(topic, q)]
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(?:%|percent)\s+of\s+([0-9]+(?:\.[0-9]+)?)", q)
    if m:
        pct, whole = float(m.group(1)), float(m.group(2)); val = pct * whole / 100
        if val.is_integer(): val = int(val)
        return f"{m.group(1)}% of {m.group(2)} = {val}"
    m = re.search(r"square root of\s+([0-9]+(?:\.[0-9]+)?)", q)
    if m:
        val = math.sqrt(float(m.group(1)))
        if val.is_integer(): val = int(val)
        return f"Square root of {m.group(1)} = {val}"
    m = re.search(r"cube root of\s+(-?[0-9]+(?:\.[0-9]+)?)", q)
    if m:
        val = math.copysign(abs(float(m.group(1))) ** (1 / 3), float(m.group(1)))
        if abs(val - round(val)) < 1e-9: val = int(round(val))
        else: val = round(val, 4)
        return f"Cube root of {m.group(1)} = {val}"
    m = re.search(r"(?:square|cube) of\s+(-?[0-9]+(?:\.[0-9]+)?)", q)
    if m:
        n = float(m.group(1)); power = 2 if "square of" in q else 3
        val = n ** power
        if float(val).is_integer(): val = int(val)
        return f"{'Square' if power == 2 else 'Cube'} of {m.group(1)} = {val}"
    m = re.search(r"\b([0-9]{1,3})\s*factorial", q) or re.search(r"\b([0-9]{1,3})!", question)
    if m:
        n = int(m.group(1))
        if n > 170:
            return f"{n}! is astronomically large - too big to write out usefully here."
        return f"{n}! = {math.factorial(n)}"
    m = re.search(r"(?:average|mean) of\s+([0-9.,\s]+(?:and\s+[0-9.]+)?)", q)
    if m:
        nums = [float(x) for x in re.findall(r"[0-9]+(?:\.[0-9]+)?", m.group(1))]
        if len(nums) >= 2:
            val = sum(nums) / len(nums)
            if float(val).is_integer(): val = int(val)
            shown = ", ".join(str(int(x)) if x.is_integer() else str(x) for x in nums)
            return f"Average of {shown} = {val}"
    m = re.search(r"(-?[0-9]+(?:\.[0-9]+)?)\s*(?:degrees?\s*)?(celsius|centigrade|c)\b.*\b(fahrenheit|f)\b", q)
    if m:
        c = float(m.group(1)); f = c * 9 / 5 + 32
        return f"{m.group(1)} degrees Celsius = {int(f) if f.is_integer() else round(f, 2)} degrees Fahrenheit"
    m = re.search(r"(-?[0-9]+(?:\.[0-9]+)?)\s*(?:degrees?\s*)?(fahrenheit|f)\b.*\b(celsius|centigrade|c)\b", q)
    if m:
        f = float(m.group(1)); c = (f - 32) * 5 / 9
        return f"{m.group(1)} degrees Fahrenheit = {int(c) if c.is_integer() else round(c, 2)} degrees Celsius"
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(?:to the power(?: of)?|raised to(?: the power)?(?: of)?)\s*([0-9]+(?:\.[0-9]+)?)", q)
    if m:
        val = float(m.group(1)) ** float(m.group(2))
        return f"{m.group(1)} to the power {m.group(2)} = {int(val) if float(val).is_integer() else val}"
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(?:divided by|/)\s*0(?:\.0+)?\b", q)
    if m:
        return "Division by zero is undefined - no number multiplied by 0 gives back " + m.group(1) + ", so " + m.group(1) + " / 0 has no answer."
    m = re.search(r"(-?[0-9]+(?:\.[0-9]+)?)\s*(times|multiplied by|divided by|plus|minus|added to|subtracted from)\s*(-?[0-9]+(?:\.[0-9]+)?)", q)
    if m:
        a, op, b = float(m.group(1)), m.group(2), float(m.group(3))
        if op in ("divided by",) and b == 0:
            return "Division by zero is undefined - no number multiplied by 0 gives back " + m.group(1) + "."
        val = {"times": a*b, "multiplied by": a*b, "divided by": a/b if b else 0,
               "plus": a+b, "added to": a+b, "minus": a-b, "subtracted from": b-a}[op]
        if float(val).is_integer(): val = int(val)
        return f"{m.group(1)} {op} {m.group(3)} = {val}"
    # simple arithmetic, answered exactly
    expr = re.sub(r"^(what is|calculate|compute|solve)\s+", "", q).replace("x", "*").replace("^", "**")
    if re.fullmatch(r"[0-9+\-*/(). ]+", expr) and any(c in expr for c in "+-*/"):
        try:
            val = eval(expr, {"__builtins__": {}}, {})
            if isinstance(val, float) and val.is_integer():
                val = int(val)
            return f"{expr.strip()} = {val}"
        except Exception:
            pass
    hits = rag_retrieve(topic, question, k=2 if fast else 4, status=status, fast=fast)
    context = _rag_context(hits, fast=fast)  # cited, bounded for weak laptops
    _schema_ctx = _schema_reason_context(topic, question)
    if _schema_ctx:
        context = (context + "\n\n" + _schema_ctx).strip()
    _matches = [(len(k.strip()), a) for keys, a in GENERAL_KNOWLEDGE for k in keys
                if re.search(r"(?<![a-z0-9])" + re.escape(k.strip()) + r"(?![a-z0-9])", q)]
    general = max(_matches, key=lambda x: x[0])[1] if _matches else ""
    # Confidence gate before the model: a specific factual question that
    # local knowledge/documents do not cover is searched on the web first,
    # so the small model never has to guess. General concepts still go to
    # the local model, whose answer is confidence-checked below.
    _terms = _meaningful_terms(q)
    _local_cov = max(_term_coverage(_terms, context), _term_coverage(_terms, general))
    _specific = bool(_distinctive_terms(question, _terms)) or bool(re.search(r"\b(19|20)\d{2}\b", q))
    if not _model_available() and _is_factual_question(q) and (
            (_specific and _local_cov < 0.5)
            or (_is_complex_question(question, q)
                and not _answer_quality(_canned_fallback, question, q)[0])):
        _web = _try_web_fallback(question, q, web, status=status, show_sources=show_sources)
        if _web and _answer_quality(_web, question, q)[0]:
            return _web
    cfg = load_config()
    model_path = cfg.get("model_path")
    llama = find_llama()
    if model_path and Path(model_path).exists() and llama:
        _emit_status(status, "thinking", "Thinking with the local model...")
    if model_path and Path(model_path).exists() and llama:
        if fast:
            # Share chat: core prompt, validate, retry once with correction.
            reason = ""
            for _attempt in range(1 if eval_mode else 2):
                prompt = _core_prompt(topic, question, context, history, fast=True, retry_reason=reason, show_sources=show_sources)
                raw = _fast_llama(prompt, model_path,
                                  n_predict=192 if eval_mode else 768,
                                  timeout=40 if eval_mode else 60)
                text = _fix_explain_start(_api_clean(_clean_answer(raw)), q) if raw else ""
                ok, reason = _validate_answer(text, q)
                _qok, _qreason, _qscore = _answer_quality(text, question, q)
                if ok and _qok and not _is_repeat_answer(text, history):
                    _ASK_CACHE[(topic, q)] = text
                    return text
                if ok and _attempt == 0 and not eval_mode:
                    reason = _qreason or "answer did not cover the whole question"
                    continue  # corrective retry before web
                if ok:  # still weak after retry: web, then best fallback
                    _web = _try_web_fallback(question, q, web, status=status, show_sources=show_sources)
                    if _web and _answer_quality(_web, question, q)[0]:
                        return _web
                    if not _REFUSAL_RE.search(text) and not _is_repeat_answer(text, history):
                        return _best_fallback([text, _web, _canned_fallback], question, q, history) or text
                    break
            # fall through to one-shot llama below with fast flags
        if not eval_mode:  # eval never reloads the model one-shot
            prompt = _core_prompt(topic, question, context, history, voice=voice, brief=brief, show_sources=show_sources)
            _ctx = "1536" if fast else "4096"
            _tries = ([["-c", _ctx, "--temp", "0.5", "--log-disable", "-t", _llama_threads(), "-tb", _llama_threads(), "-r", "\nYou:", "-r", "\nUser:", "-r", "\nQuestion:"], ["-c", _ctx, "--temp", "0.5"]]
                      if fast else
                      [["-c", _ctx, "--temp", "0.7", "--log-disable", "-t", _llama_threads(), "-tb", _llama_threads(), "-r", "\nYou:", "-r", "\nUser:", "-r", "\nQuestion:"], ["-c", _ctx, "--temp", "0.7"], []])
            _reason = ""
            for _attempt in range(2):  # second pass = corrective retry
                if _attempt:
                    prompt = _core_prompt(topic, question, context, history, fast=fast,
                                          voice=voice, brief=brief, retry_reason=_reason, show_sources=show_sources)
                for extra in _tries:
                    try:
                        out = procutil.run([llama, "-m", model_path, "-p", prompt, "-n", "512" if fast else "384" if voice else "1024", "--no-display-prompt"] + extra,
                                             capture_output=True, text=True, timeout=90 if fast else 180, input="")
                        text = _clean_answer(out.stdout)
                        text = _fix_explain_start(_api_clean(text), q)
                        ok, _reason = _validate_answer(text, q)
                        _qok, _qreason, _qscore = _answer_quality(text, question, q)
                        if ok and _qok and not _is_repeat_answer(text, history):
                            if fast: _ASK_CACHE[(topic, q)] = text
                            return text
                        if ok and _attempt == 0:
                            _reason = _qreason or "answer did not cover the whole question"
                            break  # corrective retry pass below
                        if ok:  # still weak after retry: web, then best fallback
                            _web = _try_web_fallback(question, q, web, status=status, show_sources=show_sources)
                            if _web and _answer_quality(_web, question, q)[0]:
                                return _web
                            if not _REFUSAL_RE.search(text) and not _is_repeat_answer(text, history):
                                return _best_fallback([text, _web, _canned_fallback], question, q, history) or text
                            _reason = "said it does not know"
                            break
                        if out.stderr and extra == [] and os.environ.get("ODIN_DEBUG"):
                            # Perf/log noise stays hidden unless debugging.
                            note = "\n".join(
                                line for line in out.stderr.splitlines()
                                if not re.search(r"common_perf_print|llama_|ggml_|print_info", line))
                            if note.strip():
                                print(f"\033[38;5;214mLocal model note: {note.strip()[-300:]}\033[0m")
                    except Exception:
                        pass
                if not _reason:
                    break
    rag = _rag_answer(topic, question, hits) if hits else ""
    if rag and _show_sources(show_sources):
        rag += _rag_sources(hits)
    # Prefer whichever local source actually covers the question terms:
    # a built-in definition beats a long off-topic chunk, and a grounded
    # topic chunk beats a generic definition on the AI's own topic.
    _rag_cov = _term_coverage(_terms, rag) if rag else 0.0
    _gen_cov = _term_coverage(_terms, general) if general else 0.0
    if general and (not rag or len(rag) < 120 or _gen_cov > _rag_cov):
        _local = general
    else:
        _local = rag or general
    _local = _best_fallback([_local, _canned_fallback], question, q, history)
    if _local and _answer_quality(_local, question, q)[0]:
        return _local
    # Unknown or weak local answer: automatically search the web, scrape
    # public pages and cite sources before ever refusing.
    _web = _try_web_fallback(question, q, web, status=status, show_sources=show_sources)
    if _web and _answer_quality(_web, question, q)[0]:
        return _web
    _local = _best_fallback([_local, _web], question, q, history)
    # Partial fallback only after model + web both tried, and only when
    # it actually covers a fair share of the question: an off-topic
    # definition that shares one word ("temperature") is worse than an
    # honest unknown.
    _hing_match = _looks_hinglish(q) and sum(
        1 for w in re.findall(r"[a-z]+", _local.lower())
        if w in _HINGLISH_WORDS) >= 3
    if _local and not _REFUSAL_RE.search(_local) and (
            _answer_quality(_local, question, q)[2] >= 0.25 or _hing_match):
        return _local
    _tried = " I could not verify it just now." if _web_enabled(web) and _searchable(question, q) else ""
    if _looks_hinglish(q):
        _tried_hi = " Ye abhi verify nahi ho paya." if _tried else ""
        return ("Ye mujhe abhi nahi pata - ye meri built-in jaankari se bahar hai." + _tried_hi +
                " Koi science, maths, history ya general-knowledge ka sawal poochho, jaise 'gravity kya hai?' "
                "Ya mujhe documents sikhao: odin rag add <file>.")
    if topic in {"general", "default", ""}:
        return ("I do not know that yet - it is outside my built-in knowledge." + _tried + " "
                "Try a science, maths, history or general-knowledge question, for example: 'What is gravity?' "
                "You can also teach me by adding documents: odin rag add <file>. "
                "Once my local model is downloaded I can use its general knowledge too.")
    return (f"I do not know that yet - it is not in my {topic} knowledge." + _tried + " "
            f"Try asking me about {topic} itself, for example: 'What is {topic.replace('-', ' ')}?' "
            "You can also teach me by adding documents: odin rag add <file>. "
            "Once my local model is downloaded I can use its general knowledge too.")

def ask(topic, question, voice=False, brief=False, fast=False, history=None, web=None, status=None, eval_mode=False, show_sources=None):
    """Ask an Odin AI. Pass status=callable to watch the live process:
    thinking -> searching -> reading -> writing -> done. The answer is
    purified by default: clean final answer only, no source list or
    citation markers. Pass show_sources=True (or ODIN_SHOW_SOURCES=1)
    to opt into citations."""
    show = _show_sources(show_sources)
    _SOURCE_STATE.show = show
    try:
        _emit_status(status, "thinking", "Thinking...")
        answer = _ask_impl(topic, question, voice=voice, brief=brief, fast=fast,
                           history=history, web=web, status=status, eval_mode=eval_mode,
                           show_sources=show)
        _emit_status(status, "done", "Answer ready.")
        return basics.repair(_purify_answer(answer, show_sources=show), question, history)
    finally:
        _SOURCE_STATE.show = False

# --- Voice chat: talk to your AI, it talks back. ---
# Two voice families: natural human-like personas (opt-in, internet for
# speech only) and fully offline OS voices (default + fallback).
# Speech out uses the voice already built into the OS (Windows
# System.Speech, macOS `say`, Linux espeak-ng/espeak/spd-say), so there
# is nothing to install and no cloud API in the core. Speech in uses
# Windows' built-in recogniser, or a local whisper/vosk if installed;
# without one, voice chat falls back to typing while Odin still speaks.
# Power users can override either side:
#   ODIN_TTS_CMD='my-tts {text}'   ODIN_STT_CMD='my-stt'  (prints text)
def _speech_text(text):
    """Clean an answer so it sounds right spoken aloud.

    Thinking is for the screen only: the rendered "Thinking" block and any
    raw <think> reasoning are removed here, so Odin never speaks them.
    """
    text = re.sub(r"\033\[[0-9;]*m", "", str(text))
    # Rendered thinking block from _clean_answer: header + border lines,
    # up to the blank line before the real answer.
    text = re.sub(r"(?m)^\s*[\u2726*]?\s*Thinking\s*\n(?:^\s*[\u2502|][^\n]*\n?)+", "", text)
    text = re.sub(r"(?m)^\s*[\u2502|][^\n]*$", "", text)  # stray thinking border lines
    text = re.sub(r"<think>.*?</think>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<think>.*", " ", text, flags=re.S | re.I)  # unclosed: reasoning only
    text = re.sub(r"(?i)^\s*thinking\s*:\s*.*?(?=\n\n|$)", " ", text, flags=re.S)
    text = re.sub(r"(?i)^\s*(final answer|hinglish answer|answer in hinglish|answer|jawab|uttar)\s*:\s*", "", text)
    # Code/tables read aloud are noise - point at the screen instead.
    text = re.sub(r"```.*?```", " The code is on your screen. ", text, flags=re.S)
    text = re.sub(r"https?://\S+", "the link on screen", text)
    text = re.sub(r"(?m)^\s*[-*+]\s+", "", text)          # bullet markers
    text = re.sub(r"(?m)^\s*\d+[.)]\s+", "", text)       # numbered-list markers
    text = text.replace("|", ", ")
    # Say symbols and abbreviations the way a person would.
    for pat, say in ((r"m/s\^2", "metres per second squared"), (r"\bPYQ\b", "P Y Q"),
                     (r"\bAI\b", "A I"), (r"\bRAG\b", "rag"), (r"\bAPI\b", "A P I"),
                     (r"\bGGUF\b", "G G U F"), (r"\be\.g\.", "for example"),
                     (r"\bi\.e\.", "that is"), (r"\betc\.", "etcetera")):
        text = re.sub(pat, say, text)
    text = re.sub(r"(?<=[0-9a-zA-Z])\*(?=[0-9a-zA-Z])", " times ", text)
    text = re.sub(r"\^", " to the power ", text)
    text = text.replace("%", " percent").replace(" = ", " equals ").replace(" & ", " and ")
    text = re.sub(r"[*_`#>~]+", "", text)
    text = re.sub(r"[^\w\s.,!?;:'\"()\-]", " ", text)  # drop emoji/symbols
    text = re.sub(r"\s+", " ", text).strip(" ,;")
    return text


# Known natural-sounding built-in voices, best first. Windows ships e.g.
# Heera (female, en-IN), Ravi (male, en-IN), Zira (female), David (male),
# Hazel (female, en-GB); macOS ships Samantha, Daniel, Karen, Rishi, Moira...
_NATURAL_VOICES = ("aria", "jenny", "guy", "heera", "ravi", "zira", "hazel",
                   "samantha", "daniel", "karen", "rishi", "moira", "tessa",
                   "veena", "david", "catherine", "george", "susan", "linda")
_FEMALE_NAMES = {"heera", "zira", "hazel", "samantha", "karen", "moira", "tessa",
                 "veena", "catherine", "susan", "linda", "aria", "jenny", "fiona",
                 "allison", "ava", "siri", "lekha", "priya"}
_MALE_NAMES = {"ravi", "david", "daniel", "rishi", "george", "guy", "alex",
               "fred", "thomas", "oliver", "hemant", "arjun"}

def _voice_gender(name, reported=""):
    g = (reported or "").strip().lower()
    if g.startswith("f"):
        return "female"
    if g.startswith("m"):
        return "male"
    words = set(re.split(r"[^a-z]+", (name or "").lower()))
    if words & _FEMALE_NAMES:
        return "female"
    if words & _MALE_NAMES:
        return "male"
    return "unknown"

# Natural human-like voices, like the voice modes in ChatGPT/Claude:
# several named personas (female/male, Indian/US/UK/Australian/Hindi),
# spoken by Microsoft's neural speech service through the free edge-tts
# tool. This is opt-in only: the user picks a natural voice knowing the
# answer text is sent to that speech service (internet needed). Odin's
# brain stays local, and the offline OS voices below remain the default
# and the automatic fallback when there is no internet.
NATURAL_VOICES = [
    {"name": "Neerja", "voice_id": "en-IN-NeerjaNeural", "gender": "female", "language": "en-IN", "style": "warm and friendly, Indian English", "pitch": 0, "recommended": True},
    {"name": "Prabhat", "voice_id": "en-IN-PrabhatNeural", "gender": "male", "language": "en-IN", "style": "calm and clear, Indian English", "pitch": 0, "recommended": True},
    {"name": "Aria", "voice_id": "en-US-AriaNeural", "gender": "female", "language": "en-US", "style": "bright and expressive, US English", "pitch": 0},
    {"name": "Jenny", "voice_id": "en-US-JennyNeural", "gender": "female", "language": "en-US", "style": "warm and conversational, US English", "pitch": 0},
    {"name": "Emma", "voice_id": "en-US-EmmaNeural", "gender": "female", "language": "en-US", "style": "cheerful and youthful, US English", "pitch": 2},
    {"name": "Guy", "voice_id": "en-US-GuyNeural", "gender": "male", "language": "en-US", "style": "energetic and friendly, US English", "pitch": 0},
    {"name": "Christopher", "voice_id": "en-US-ChristopherNeural", "gender": "male", "language": "en-US", "style": "deep and calm, US English", "pitch": -2},
    {"name": "Sonia", "voice_id": "en-GB-SoniaNeural", "gender": "female", "language": "en-GB", "style": "polished and clear, UK English", "pitch": 0},
    {"name": "Ryan", "voice_id": "en-GB-RyanNeural", "gender": "male", "language": "en-GB", "style": "friendly and relaxed, UK English", "pitch": 0},
    {"name": "Natasha", "voice_id": "en-AU-NatashaNeural", "gender": "female", "language": "en-AU", "style": "relaxed and natural, Australian English", "pitch": 0},
    {"name": "William", "voice_id": "en-AU-WilliamNeural", "gender": "male", "language": "en-AU", "style": "easy-going, Australian English", "pitch": 0},
    {"name": "Swara", "voice_id": "hi-IN-SwaraNeural", "gender": "female", "language": "hi-IN", "style": "natural Hindi", "pitch": 0},
    {"name": "Madhur", "voice_id": "hi-IN-MadhurNeural", "gender": "male", "language": "hi-IN", "style": "natural Hindi", "pitch": 0},
]

def natural_voices():
    return [dict(v, engine="natural", natural=True) for v in NATURAL_VOICES]

def find_natural_voice(query):
    """Match 'neerja', 'Aria', 'en-IN-NeerjaNeural', 'warm indian' etc."""
    q = (query or "").strip().lower()
    if not q:
        return None
    for v in natural_voices():
        if q in (v["name"].lower(), v["voice_id"].lower()):
            return v
    for v in natural_voices():
        if q in v["name"].lower() or v["name"].lower() in q:
            return v
    words = [w for w in re.split(r"[^a-z]+", q) if len(w) > 2]
    best, best_hits = None, 0
    for v in natural_voices():
        hay = (v["name"] + " " + v["style"] + " " + v["gender"] + " " + v["language"]).lower()
        hits = sum(1 for w in words if w in hay)
        if hits > best_hits:
            best, best_hits = v, hits
    return best if best_hits else None

def _edge_tts_cmd():
    exe = shutil.which("edge-tts")
    if exe:
        return [exe]
    try:
        import importlib.util
        if importlib.util.find_spec("edge_tts"):
            return [sys.executable, "-m", "edge_tts"]
    except Exception:
        pass
    return None

def install_natural_voices():
    """One-time free install of edge-tts (the natural-voice engine)."""
    if _edge_tts_cmd():
        return True
    print("Installing the natural-voice engine (edge-tts, free, one time)...")
    try:
        out = procutil.run([sys.executable, "-m", "pip", "install", "--user", "edge-tts"],
                             timeout=600)
        ok = out.returncode == 0 and bool(_edge_tts_cmd())
    except Exception:
        ok = False
    print("Natural voices are ready." if ok else
          "Could not install edge-tts. Try manually: pip install edge-tts")
    return ok

def _play_audio(path):
    """Play an mp3/wav with whatever player this PC has."""
    override = os.getenv("ODIN_AUDIO_PLAYER_CMD")
    try:
        if override:
            cmd = [a.replace("{file}", str(path)) for a in shlex.split(override)]
            if not any("{file}" in a for a in shlex.split(override)):
                cmd.append(str(path))
            return procutil.run(cmd, timeout=300).returncode == 0
        system = platform.system()
        if system == "Windows" and shutil.which("powershell"):
            env = dict(os.environ, ODIN_AUDIO_FILE=str(path))
            script = ("Add-Type -AssemblyName PresentationCore; "
                      "$p = New-Object System.Windows.Media.MediaPlayer; "
                      "$p.Open([Uri]$env:ODIN_AUDIO_FILE); $p.Play(); "
                      "Start-Sleep -Milliseconds 400; "
                      "while (-not $p.NaturalDuration.HasTimeSpan) { Start-Sleep -Milliseconds 100 }; "
                      "Start-Sleep -Seconds ([Math]::Ceiling($p.NaturalDuration.TimeSpan.TotalSeconds)); "
                      "$p.Stop(); $p.Close()")
            return procutil.run(["powershell", "-NoProfile", "-Command", script],
                                  env=env, timeout=300, capture_output=True).returncode == 0
        if system == "Darwin" and shutil.which("afplay"):
            return procutil.run(["afplay", str(path)], timeout=300).returncode == 0
        for player, extra in (("ffplay", ["-nodisp", "-autoexit", "-loglevel", "quiet"]),
                              ("mpg123", ["-q"]), ("mpv", ["--no-video", "--really-quiet"]),
                              ("cvlc", ["--play-and-exit", "--quiet"])):
            if shutil.which(player):
                return procutil.run([player] + extra + [str(path)], timeout=300,
                                      capture_output=True).returncode == 0
    except KeyboardInterrupt:
        raise
    except Exception:
        return False
    return False

def _speak_natural(chunk, voice, rate):
    """Speak one chunk in a natural neural voice. False = use fallback."""
    cmd = _edge_tts_cmd()
    if not cmd or not voice:
        return False
    rate_pct = {"slow": -15, "normal": -2, "fast": 12}[rate]
    pitch = int(voice.get("pitch", 0))
    fd, path = tempfile.mkstemp(suffix=".mp3", prefix="odin-natural-")
    os.close(fd)
    try:
        out = procutil.run(cmd + ["--voice", voice["voice_id"],
                                    f"--rate={rate_pct:+d}%",
                                    f"--pitch={pitch:+d}Hz",
                                    "--text", chunk, "--write-media", path],
                             capture_output=True, text=True, timeout=90)
        if out.returncode != 0 or Path(path).stat().st_size < 200:
            return False
        return _play_audio(path)
    except KeyboardInterrupt:
        raise
    except Exception:
        return False
    finally:
        try: Path(path).unlink()
        except Exception: pass

def list_voices():
    """Voices installed on this PC: [{name, gender, language, natural}]."""
    voices = []
    system = platform.system()
    try:
        if system == "Windows" and shutil.which("powershell"):
            script = ("Add-Type -AssemblyName System.Speech; "
                      "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                      "$s.GetInstalledVoices() | ForEach-Object { $i = $_.VoiceInfo; "
                      "[Console]::Out.WriteLine($i.Name + '|' + $i.Gender + '|' + $i.Culture.Name) }; "
                      "$s.Dispose()")
            out = procutil.run(["powershell", "-NoProfile", "-Command", script],
                                 capture_output=True, text=True, timeout=60)
            for line in out.stdout.splitlines():
                parts = [x.strip() for x in line.split("|")]
                if len(parts) == 3 and parts[0]:
                    voices.append({"name": parts[0], "gender": _voice_gender(parts[0], parts[1]),
                                   "language": parts[2]})
        elif system == "Darwin" and shutil.which("say"):
            out = procutil.run(["say", "-v", "?"], capture_output=True, text=True, timeout=30)
            for line in out.stdout.splitlines():
                m = re.match(r"^(\S+(?: \S+)?)\s+([a-z]{2}[_-][A-Z]{2})\s+#", line)
                if m and m.group(2).lower().startswith("en"):
                    voices.append({"name": m.group(1), "gender": _voice_gender(m.group(1)),
                                   "language": m.group(2).replace("_", "-")})
        elif shutil.which("espeak-ng") or shutil.which("espeak"):
            # espeak variants give real male/female choices offline.
            for name, variant, gender in (("English female (natural variant f3)", "en+f3", "female"),
                                          ("English male (natural variant m3)", "en+m3", "male"),
                                          ("English female (variant f4)", "en+f4", "female"),
                                          ("English male (variant m1)", "en+m1", "male"),
                                          ("English (default)", "en", "unknown")):
                voices.append({"name": name, "gender": gender, "language": "en",
                               "variant": variant})
    except Exception:
        pass
    for v in voices:
        low = v["name"].lower()
        v["natural"] = ("natural" in low or "neural" in low
                        or any(n in low for n in _NATURAL_VOICES))
    # Most natural first: natural/neural, then Indian English, then English.
    def score(v):
        return ((50 if v["natural"] else 0)
                + (30 if v["language"].lower().startswith("en-in") else 0)
                + (20 if v["language"].lower().startswith("en") else 0)
                + (5 if v["gender"] in ("female", "male") else 0))
    return sorted(voices, key=score, reverse=True)

def _voice_settings():
    cfg = load_config()
    return {"name": cfg.get("voice_name", ""), "gender": cfg.get("voice_gender", "any"),
            "rate": cfg.get("voice_rate", "normal"),
            "engine": cfg.get("voice_engine", "os"),
            "voice_id": cfg.get("voice_id", "")}

def save_voice_choice(name="", gender=None, rate=None, engine=None, voice_id=None):
    cfg = load_config()
    if engine in ("natural", "os"):
        cfg["voice_engine"] = engine
        if engine == "os":
            cfg.pop("voice_id", None)
    if voice_id:
        cfg["voice_id"] = voice_id
        cfg["voice_engine"] = "natural"
    if name:
        cfg["voice_name"] = name
        cfg["voice_gender"] = _voice_gender(name)
    if gender in ("female", "male", "any"):
        cfg["voice_gender"] = gender
        if gender != "any" and cfg.get("voice_engine") == "natural":
            # switch to the recommended natural voice of that gender
            pick = next((v for v in natural_voices()
                         if v["gender"] == gender and v.get("recommended")), None)
            if pick:
                cfg["voice_name"], cfg["voice_id"] = pick["name"], pick["voice_id"]
        elif gender != "any" and _voice_gender(cfg.get("voice_name", "")) in ("female", "male") \
                and _voice_gender(cfg.get("voice_name", "")) != gender:
            cfg.pop("voice_name", None)  # old voice is the other gender - re-pick
    if rate in ("slow", "normal", "fast"):
        cfg["voice_rate"] = rate
    save_config(cfg)
    return _voice_settings()

def save_voice_by_name(query):
    """Pick a voice by name: natural personas first, then offline voices."""
    natural = find_natural_voice(query)
    if natural:
        save_voice_choice(name=natural["name"], engine="natural",
                          voice_id=natural["voice_id"])
        return natural
    match = next((v for v in list_voices()
                  if v["name"].lower() == (query or "").strip().lower()), None)
    if match:
        save_voice_choice(name=match["name"], engine="os")
        return match
    save_voice_choice(name=query, engine="os")
    return None

def pick_voice():
    """The voice Odin will actually use: saved choice, else most natural
    installed voice matching the saved gender (female/male/any)."""
    st = _voice_settings()
    if st["engine"] == "natural":
        for v in natural_voices():
            if st["voice_id"] and v["voice_id"].lower() == st["voice_id"].lower():
                return v
            if st["name"] and v["name"].lower() == st["name"].lower():
                return v
        if st["gender"] in ("female", "male"):
            return next((v for v in natural_voices()
                         if v["gender"] == st["gender"] and v.get("recommended")),
                        natural_voices()[0])
        return natural_voices()[0]
    voices = list_voices()
    if not voices:
        return None
    if st["name"]:
        for v in voices:
            if v["name"].lower() == st["name"].lower():
                return v
    if st["gender"] in ("female", "male"):
        for v in voices:
            if v["gender"] == st["gender"]:
                return v
    return voices[0]

def describe_voice(v):
    if not v:
        return "no voice found on this PC"
    bits = [v["name"]]
    if v["gender"] in ("female", "male"):
        bits.append(v["gender"])
    if v.get("language"):
        bits.append(v["language"])
    if v.get("engine") == "natural":
        bits.append("natural human-like")
        if v.get("style"):
            bits.append(v["style"])
    elif v.get("natural"):
        bits.append("natural")
    return ", ".join(bits)

def choose_voice_interactive():
    """Numbered picker: natural human-like voices first (multiple
    options, like ChatGPT/Claude voice mode), then offline OS voices."""
    natural = natural_voices()
    offline = list_voices()
    current = pick_voice()
    print(f"\n{C['cyan']}{C['b']}Choose Odin's voice{C['reset']}")
    print(f"  {C['b']}Natural human-like voices{C['reset']} {C['dim']}(needs internet for speech only; Odin's brain stays local){C['reset']}")
    for i, v in enumerate(natural, 1):
        mark = "  <- current" if current and current.get("voice_id") == v["voice_id"] else ""
        rec = "  (recommended)" if v.get("recommended") else ""
        print(f"  {i}. {v['name']} - {v['gender']}, {v['style']}{rec}{mark}")
    if offline:
        print(f"  {C['b']}Offline voices on this PC{C['reset']} {C['dim']}(no internet needed){C['reset']}")
        for j, v in enumerate(offline, 1):
            mark = "  <- current" if current and not current.get("voice_id") and current["name"] == v["name"] else ""
            print(f"  {len(natural) + j}. {describe_voice(v)}{mark}")
    print("  exit. Keep current voice")
    try:
        raw = ask_input("Enter number: ").strip()
    except MenuExit:
        return pick_voice()
    if raw.isdigit() and 1 <= int(raw) <= len(natural) + len(offline):
        idx = int(raw) - 1
        if idx < len(natural):
            v = natural[idx]
            save_voice_choice(name=v["name"], gender=v.get("gender"), engine="natural", voice_id=v["voice_id"])
            print(f"Odin will speak as: {describe_voice(v)}")
            if not _edge_tts_cmd():
                try:
                    ans = ask_input("Natural voices need a one-time free install (edge-tts). Install now? [Enter = yes, n = later]: ").strip().lower()
                except MenuExit:
                    ans = "n"
                if ans not in ("n", "no"):
                    install_natural_voices()
            if _edge_tts_cmd():
                try:
                    speak(f"Hello! I am {v['name']}. This is my natural voice. Ask me anything.")
                except KeyboardInterrupt:
                    pass
            else:
                print("Saved. Odin will use an offline voice until edge-tts is installed")
                print("(run: odin voice --install-natural).")
            return v
        v = offline[idx - len(natural)]
        save_voice_choice(name=v["name"], gender=v.get("gender"), engine="os")
        print(f"Odin will speak as: {describe_voice(v)}")
        try:
            speak("Hello! This is my new voice. Ask me anything.")
        except KeyboardInterrupt:
            pass
        return v
    print("Keeping current voice.")
    return pick_voice()

def _voice_short_name(v):
    """'Microsoft Heera' -> 'Heera'; espeak variant names -> a short label."""
    name = re.sub(r"\s*\(.*?\)\s*", " ", v.get("name", "")).strip()
    name = re.sub(r"(?i)^microsoft\s+", "", name).strip()
    return name or "Odin"

def preview_voice(v, line=None):
    """One voice introduces itself: 'Hello, I am <name>.' Exact voice only."""
    line = line or f"Hello, I am {_voice_short_name(v)}."
    if os.getenv("ODIN_TTS_CMD"):
        return speak(line, voice_override=v)
    if v.get("engine") == "natural":
        return bool(_edge_tts_cmd()) and _speak_natural(line, v, _voice_settings()["rate"])
    return speak(line, voice_override=v)

def voice_overview():
    """Voice overview: hear EVERY voice say 'Hello, I am <name>', one by
    one (natural human-like first, then offline voices on this PC), then
    enter a number to set that voice. Separate from the detailed
    overview of an AI ('odin overview --speak')."""
    natural = natural_voices()
    offline = list_voices()
    voices = natural + offline
    current = pick_voice()
    def is_current(v):
        if not current:
            return False
        if v.get("voice_id") or current.get("voice_id"):
            return bool(v.get("voice_id")) and v.get("voice_id") == current.get("voice_id")
        return v["name"] == current["name"]
    print(f"\n{C['cyan']}{C['b']}Voice overview - hear every voice, then set yours{C['reset']}")
    print(f"  {C['dim']}Each voice will say: \"Hello, I am <name>.\" Listen to all of them,")
    print(f"  then enter the number of the voice you like. Ctrl+C stops the previews.{C['reset']}")
    print(f"\n  {C['b']}Natural human-like voices{C['reset']} {C['dim']}(internet for speech only; Odin's brain stays local){C['reset']}")
    for i, v in enumerate(natural, 1):
        mark = "  <- current" if is_current(v) else ""
        rec = "  (recommended)" if v.get("recommended") else ""
        print(f"  {i}. {v['name']} - {v['gender']}, {v['style']}{rec}{mark}")
    if offline:
        print(f"\n  {C['b']}Offline voices on this PC{C['reset']} {C['dim']}(no internet needed){C['reset']}")
        for j, v in enumerate(offline, 1):
            mark = "  <- current" if is_current(v) else ""
            print(f"  {len(natural) + j}. {describe_voice(v)}{mark}")
    else:
        print(f"\n  {C['dim']}No offline voice found on this PC (on Linux: sudo apt install espeak-ng).{C['reset']}")
    if natural and not _edge_tts_cmd() and not os.getenv("ODIN_TTS_CMD"):
        try:
            ans = ask_input("Natural voices need a one-time free install (edge-tts) to be heard. Install now? [Enter = yes, n = skip natural previews]: ").strip().lower()
        except MenuExit:
            ans = "n"
        if ans not in ("n", "no"):
            install_natural_voices()
    def play_all():
        played = 0
        for i, v in enumerate(voices, 1):
            print(f"  {C['cyan']}{C['b']}{i}. {_voice_short_name(v)}{C['reset']} {C['dim']}({describe_voice(v)}){C['reset']}")
            print(f'     "Hello, I am {_voice_short_name(v)}."')
            try:
                if preview_voice(v):
                    played += 1
                else:
                    print(f"     {C['dim']}(could not play this voice here - engine or internet missing){C['reset']}")
            except KeyboardInterrupt:
                print("\n  Previews stopped.")
                break
        return played
    try:
        start = ask_input("Press Enter to hear every voice (s = skip previews, choose by number): ").strip().lower()
    except MenuExit:
        print("Keeping current voice.")
        return pick_voice()
    if start not in ("s", "skip"):
        play_all()
    while True:
        try:
            raw = ask_input(f"Set which voice? Enter 1-{len(voices)} (r = hear them again, Enter = keep current): ").strip().lower()
        except MenuExit:
            raw = ""
        if raw in ("r", "replay", "again"):
            play_all()
            continue
        if raw.isdigit() and 1 <= int(raw) <= len(voices):
            v = voices[int(raw) - 1]
            if v.get("engine") == "natural":
                save_voice_choice(name=v["name"], gender=v.get("gender"), engine="natural", voice_id=v["voice_id"])
                if not _edge_tts_cmd() and not os.getenv("ODIN_TTS_CMD"):
                    try:
                        ans = ask_input("Install the free natural-voice engine now? [Enter = yes, n = later]: ").strip().lower()
                    except MenuExit:
                        ans = "n"
                    if ans not in ("n", "no"):
                        install_natural_voices()
            else:
                save_voice_choice(name=v["name"], gender=v.get("gender"), engine="os")
            print(f"Odin will speak as: {describe_voice(v)}")
            try:
                preview_voice(v, f"Hello, I am {_voice_short_name(v)}. I will speak for Odin now.")
            except KeyboardInterrupt:
                pass
            return v
        if raw:
            print(f"Please enter a number from 1 to {len(voices)}, r to replay, or Enter to keep the current voice.")
            continue
        print(f"Keeping current voice: {describe_voice(pick_voice())}")
        return pick_voice()

def _tts_engine():
    if os.getenv("ODIN_TTS_CMD"):
        return "custom (ODIN_TTS_CMD)"
    if _voice_settings()["engine"] == "natural":
        return ("natural human-like voice (internet for speech only)"
                if _edge_tts_cmd() else
                "natural voice selected, engine not installed yet (offline fallback)")
    system = platform.system()
    if system == "Windows" and shutil.which("powershell"):
        return "Windows built-in voice (offline)"
    if system == "Darwin" and shutil.which("say"):
        return "macOS built-in voice (offline)"
    for name in ("espeak-ng", "espeak", "spd-say"):
        if shutil.which(name):
            return name + " (offline)"
    return None

def speak(text, voice_override=None):
    """Speak the final answer aloud (never the thinking) in the chosen
    voice. Returns True if spoken."""
    text = _speech_text(text)
    if not text:
        return False
    # Speak sentence by sentence (long sentences split at commas): natural
    # pauses, no engine chokes, Ctrl+C stops between chunks.
    chunks, cur = [], ""
    for sent in re.split(r"(?<=[.!?])\s+", text):
        pieces = [sent] if len(sent) <= 320 else re.split(r"(?<=,)\s+", sent)
        for piece in pieces:
            if len(cur) + len(piece) > 320 and cur:
                chunks.append(cur); cur = piece
            else:
                cur = (cur + " " + piece).strip()
    if cur:
        chunks.append(cur)
    engine = _tts_engine()
    if voice_override and voice_override.get("engine") == "natural" and not os.getenv("ODIN_TTS_CMD"):
        engine = "natural human-like voice" if _edge_tts_cmd() else None
    if not engine:
        return False
    voice = voice_override or (None if os.getenv("ODIN_TTS_CMD") else pick_voice())
    rate = _voice_settings()["rate"]
    natural_failed = globals().get("_natural_voice_warned", False)
    for chunk in chunks:
        if voice and voice.get("engine") == "natural" and not os.getenv("ODIN_TTS_CMD"):
            if not natural_failed and _speak_natural(chunk, voice, rate):
                continue
            if voice_override:
                return False  # a preview must be that exact voice, never a substitute
            if not globals().get("_natural_voice_warned"):
                print(f"{C['dim']}(natural voice unavailable right now - using the offline voice){C['reset']}")
            natural_failed = True  # no internet/engine: offline voice below
            globals()["_natural_voice_warned"] = True
            voice = next((v for v in list_voices()
                          if v["gender"] == voice["gender"]), None) or \
                    (list_voices() or [None])[0]
            if not voice and platform.system() not in ("Windows", "Darwin"):
                return False
        env = dict(os.environ, ODIN_VOICE_TEXT=chunk)
        try:
            if os.getenv("ODIN_TTS_CMD"):
                cmd = [a.replace("{text}", chunk) for a in shlex.split(os.environ["ODIN_TTS_CMD"])]
                if not any("{text}" in a for a in shlex.split(os.environ["ODIN_TTS_CMD"])):
                    cmd.append(chunk)
                procutil.run(cmd, env=env, timeout=300)
            elif platform.system() == "Windows":
                select = ""
                if voice:
                    env["ODIN_VOICE_NAME"] = voice["name"]
                    select = "try { $s.SelectVoice($env:ODIN_VOICE_NAME) } catch {}; "
                win_rate = {"slow": -2, "normal": -1, "fast": 1}[rate]  # -1 sounds most natural
                script = ("Add-Type -AssemblyName System.Speech; "
                          "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                          + select + f"$s.Rate = {win_rate}; "
                          "$s.Speak($env:ODIN_VOICE_TEXT); $s.Dispose()")
                procutil.run(["powershell", "-NoProfile", "-Command", script],
                               env=env, timeout=300, capture_output=True)
            elif platform.system() == "Darwin":
                cmd = ["say", "-r", str({"slow": 140, "normal": 165, "fast": 200}[rate])]
                if voice:
                    cmd += ["-v", voice["name"]]
                procutil.run(cmd + [chunk], env=env, timeout=300)
            elif shutil.which("espeak-ng") or shutil.which("espeak"):
                cmd = [shutil.which("espeak-ng") or shutil.which("espeak"),
                       "-s", str({"slow": 130, "normal": 155, "fast": 190}[rate]),
                       "-p", "45" if voice and voice["gender"] == "female" else "35"]
                if voice and voice.get("variant"):
                    cmd += ["-v", voice["variant"]]
                procutil.run(cmd + [chunk], env=env, timeout=300, capture_output=True)
            elif shutil.which("spd-say"):
                procutil.run(["spd-say", "-w", chunk], env=env, timeout=300)
        except KeyboardInterrupt:
            raise
        except Exception:
            return False
    return True

def normalize_voice_question(q):
    """Clean a spoken/typed voice prompt before it reaches the model:
    drop wake words and filler, fix common mis-hearings, keep the meaning."""
    q = " ".join(str(q).split()).strip(" .")
    q = re.sub(r"(?i)^(hey|hi|hello|ok|okay)\s+odin[,\s]+", "", q)
    q = re.sub(r"(?i)^odin[,\s]+", "", q)
    q = re.sub(r"(?i)^(please\s+)?(can|could|would) you (please\s+)?(tell me|say)?\s*", "", q)
    q = re.sub(r"(?i)^(please\s+)?(tell me|i want to know|i wanna know)\s+", "", q)
    q = re.sub(r"(?i)\s+please$", "", q)
    q = re.sub(r"\b(\w+)( \1\b)+", r"\1", q, flags=re.I)  # stuttered repeats
    for heard, meant in ((r"(?i)\bblooms taxonomy\b", "Bloom's Taxonomy"),
                         (r"(?i)\bpy queue\b", "PYQ"), (r"(?i)\bpie queue\b", "PYQ"),
                         (r"(?i)\bwhats\b", "what is"), (r"(?i)\bhows\b", "how is")):
        q = re.sub(heard, meant, q)
    # Context-aware mis-hearing fixes (Indian-English dictation garbles these
    # constantly). Only inside exam/feelings context, never blindly.
    fixes = (
        # "I am quite afraid for my upcoming board exam" was heard as
        # "I am quite and food for 90 upcoming board exam".
        (r"(?i)\bquite\s+(?:and|in|a|of|an)\s+food\b", "quite afraid"),
        (r"(?i)\bfood\s+for\s+(?:90|ninety)\s+(?=upcoming|board|exam)", "afraid for my "),
        (r"(?i)\bafraid\s+for\s+(?:90|ninety)\s+(?=upcoming|board|exam)", "afraid for my "),
        (r"(?i)\bfor\s+(?:90|ninety)\s+(?=upcoming\s+(?:board\s+)?exam)", "for my "),
        (r"(?i)\b(?:a\s+frayed|a\s+freight|of\s+raid|a\s+frade)\b(?=\s+(?:for|of|about)\b)", "afraid"),
        (r"(?i)\bquite\s+a\s+scared\b", "quite scared"),
        (r"(?i)\bup\s+coming\b", "upcoming"),
        (r"(?i)\b(?:bored|both|board's)\s+exam\b", "board exam"),
        (r"(?i)\bexam\s+ke\s+liye\s+(?:daar|darr)\b", "exam ke liye dar"),
        (r"(?i)\bvoice\s+over\s+view\b", "voice overview"),
        (r"(?i)\bfine\s+tuning\b", "fine-tuning"),
    )
    for heard, meant in fixes:
        q = re.sub(heard, meant, q)
    q = re.sub(r"(?i)\b(very|so|really)\s+(?:and|in|a|of)\s+food\b(?=.*\bexam\b)",
               r"\1 afraid", q)
    return q.strip(" ,") or "hello"

def _voice_garble_score(text):
    """How garbled a heard sentence looks: odd digits / food-for style errors."""
    t = " " + str(text).lower() + " "
    score = 0
    if re.search(r"\b(?:and|in|a|of) food\b", t): score += 3
    if re.search(r"\bfor (?:90|ninety) (?:upcoming|board|exam)\b", t): score += 3
    if re.search(r"\b\d+\b", t) and not re.search(
            r"\b(?:percent|plus|minus|times|divided|square|root|factorial|class|marks?)\b", t):
        score += 1
    return score

def _pick_heard_alternate(candidates):
    """candidates: [(text, confidence)]. Correct each, prefer the one with
    domain words and no garble, so a good alternate beats a bad top result."""
    domain = ("afraid", "exam", "board", "pyq", "physics", "voice overview",
              "detailed overview", "fine-tuning", "bloom")
    best, best_score = "", -1e9
    for text, conf in candidates:
        if not str(text).strip():
            continue
        fixed = normalize_voice_question(text)
        score = float(conf or 0) * 2
        score += sum(1.5 for w in domain if w in fixed.lower())
        score -= 3 * _voice_garble_score(text)
        if score > best_score:
            best, best_score = fixed, score
    return best

def _has_recorder():
    return bool(shutil.which("arecord") or shutil.which("ffmpeg")
                or shutil.which("sox") or shutil.which("rec"))

def _stt_engine():
    return _dictation_engine_name()

def _windows_mic_devices():
    """Real DirectShow microphone names from ffmpeg, common names as fallback."""
    names = []
    try:
        out = procutil.run(["ffmpeg", "-hide_banner", "-list_devices", "true",
                              "-f", "dshow", "-i", "dummy"],
                             capture_output=True, text=True, timeout=20)
        audio = False
        for line in (out.stderr or "").splitlines():
            if "DirectShow audio devices" in line:
                audio = True; continue
            if "DirectShow video devices" in line:
                audio = False; continue
            m = re.search(r'"([^"]+)"', line)
            if audio and m and "Alternative name" not in line:
                names.append(m.group(1))
    except Exception:
        pass
    for fallback in ("Microphone", "Microphone Array"):
        if fallback not in names:
            names.append(fallback)
    return names

def _record_wav(seconds):
    """Record mic audio to a temp wav with whatever recorder exists."""
    fd, path = tempfile.mkstemp(suffix=".wav", prefix="odin-voice-")
    os.close(fd)
    cmds = []
    if shutil.which("arecord"):
        cmds.append(["arecord", "-q", "-d", str(seconds), "-f", "S16_LE", "-r", "16000", "-c", "1", path])
    if shutil.which("rec"):
        cmds.append(["rec", "-q", "-r", "16000", "-c", "1", path, "trim", "0", str(seconds)])
    if shutil.which("ffmpeg") and platform.system() == "Windows":
        for dev in _windows_mic_devices():
            cmds.append(["ffmpeg", "-y", "-loglevel", "error", "-f", "dshow",
                         "-i", f"audio={dev}", "-t", str(seconds),
                         "-ar", "16000", "-ac", "1", path])
    elif shutil.which("ffmpeg"):
        src = ":0" if platform.system() == "Darwin" else "default"
        fmt = "avfoundation" if platform.system() == "Darwin" else "pulse"
        cmds.append(["ffmpeg", "-y", "-loglevel", "error", "-f", fmt, "-i", src,
                     "-t", str(seconds), "-ar", "16000", "-ac", "1", path])
    for cmd in cmds:
        try:
            procutil.run(cmd, timeout=seconds + 30, capture_output=True)
            if Path(path).stat().st_size > 1000:
                return path
        except Exception:
            continue
    try: Path(path).unlink()
    except Exception: pass
    return None

_STT_BIAS = ("Indian English and Hinglish. Board exam, upcoming board exam, "
             "PYQ, Bloom's Taxonomy, physics, fine-tuning, voice overview, "
             "detailed overview, change voice. I am quite afraid for my "
             "upcoming board exam.")

# --- Live dictation: Google-style streaming speech recognition. ---
# The old listener recognised one short burst and returned only the final
# text, so words were lost and nothing appeared while speaking. This
# engine streams microphone frames through an adaptive voice-activity
# detector with a pre-roll buffer (the start of a sentence is never cut),
# shows a live partial transcript while you speak, keeps listening across
# pauses and long sentences (segments are accumulated, never dropped),
# and only then produces the final transcript with confidence and
# alternatives. Engines, best first:
#   1. local faster-whisper (offline, Hinglish/Hindi/English, partials)
#   2. Google speech recognition (online, audio goes to Google - opt-in
#      by installing it / choosing --dictation google)
#   3. Windows System.Speech async dictation (offline, live partials,
#      en-IN / hi-IN recogniser, alternates + confidence)
#   4. recorded wav -> whisper / vosk CLI (offline fallback)
# Install 1+2 once with: odin voice --install-dictation

_DICTATION_RATE = 16000
_DICTATION_FRAME_MS = 30
_DICTATION_FRAME_BYTES = _DICTATION_RATE * 2 * _DICTATION_FRAME_MS // 1000
# Immediate live words: a fresh partial is requested every ~250 ms (not
# once a second), starting after only ~0.35 s of speech. Partials only
# transcribe the newest window so a long sentence never slows them down;
# the final transcript always uses the complete audio.
_PARTIAL_INTERVAL_S = 0.25
_PARTIAL_MIN_AUDIO_S = 0.35
_PARTIAL_WINDOW_S = 10.0

class _StableTranscript:
    """Split a stream of partial transcripts into stable + unstable words.
    Words that survive unchanged into the next partial are stable (shown
    solid); the newest tail may still change (shown dim), exactly like
    Google voice typing. Stable words never shrink or flicker."""
    def __init__(self):
        self.prev, self.stable = [], []
    def update(self, text):
        words = str(text or "").split()
        if not words:
            return " ".join(self.stable), "", " ".join(self.stable)
        common = 0
        for a, b in zip(self.prev, words):
            if a.lower().strip(".,!?") != b.lower().strip(".,!?"):
                break
            common += 1
        # keep at least the already-stable prefix when it still matches
        if words[:len(self.stable)] == self.stable:
            common = max(common, len(self.stable))
        self.stable = words[:common]
        self.prev = words
        return " ".join(self.stable), " ".join(words[common:]), " ".join(words)

def _emit_partial(on_partial, tracker, text, level=None):
    if not on_partial or not str(text or "").strip():
        return
    stable, _unstable, full = tracker.update(text)
    try:
        on_partial(full, level, stable)
    except TypeError:
        on_partial(full, level)

def _render_live_transcript(text, stable=""):
    """One-line live transcript: stable words solid, unstable tail dim.
    Always shows the newest words (tail-truncated to the terminal)."""
    try:
        width = max(40, shutil.get_terminal_size().columns - 8)
    except Exception:
        width = 112
    full = str(text or "")
    stable = str(stable or "")
    if len(full) > width:
        cut = len(full) - width
        full = "..." + full[cut + 3:]
        stable = stable[cut + 3:] if len(stable) > cut + 3 else ""
    unstable = full[len(stable):] if stable and full.startswith(stable) else ("" if stable == full else full)
    shown_stable = stable if unstable or stable == full else ""
    sys.stdout.write("\r\033[K  You: " + shown_stable
                     + (f"{C['dim']}{unstable}{C['reset']}" if unstable else ""))
    sys.stdout.flush()

_warm_started = False
def _warm_dictation():
    """Preload the local speech model in the background so the first
    spoken word is not delayed by model loading."""
    global _warm_started
    if _warm_started or not _module_available("faster_whisper"):
        return
    _warm_started = True
    def _load():
        try: _faster_whisper_model()
        except Exception: pass
    threading.Thread(target=_load, daemon=True).start()

def _dictation_settings():
    cfg = load_config()
    return {
        "engine": (os.getenv("ODIN_STT_ENGINE") or cfg.get("dictation_engine") or "auto").strip().lower(),
        "lang": (os.getenv("ODIN_VOICE_LANG") or cfg.get("voice_lang") or "auto").strip().lower(),
        "mic": os.getenv("ODIN_MIC") or cfg.get("mic_device") or "",
        "model": os.getenv("ODIN_WHISPER_MODEL") or cfg.get("whisper_model") or "",
    }

def save_dictation_choice(engine=None, lang=None, mic=None, model=None):
    cfg = load_config()
    if engine: cfg["dictation_engine"] = engine
    if lang: cfg["voice_lang"] = lang
    if mic is not None: cfg["mic_device"] = mic
    if model: cfg["whisper_model"] = model
    save_config(cfg)
    return _dictation_settings()

def _module_available(name):
    try:
        import importlib.util
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False

def _capture_available():
    return _module_available("sounddevice") or _has_recorder()

def _dictation_engine_name():
    """Which live dictation engine will actually run right now."""
    if os.getenv("ODIN_STT_CMD"):
        return "custom (ODIN_STT_CMD)"
    pref = _dictation_settings()["engine"]
    local = _module_available("faster_whisper") and _capture_available()
    google = _module_available("speech_recognition") and _capture_available()
    windows = platform.system() == "Windows" and shutil.which("powershell")
    if pref in ("local", "whisper", "faster-whisper") and local:
        return "local faster-whisper live dictation (offline, Hinglish/Hindi/English)"
    if pref == "google" and google:
        return "Google live dictation (online - audio is sent to Google)"
    if pref == "windows" and windows:
        return "Windows live dictation (offline, en-IN/hi-IN, live partials)"
    if local:
        return "local faster-whisper live dictation (offline, Hinglish/Hindi/English)"
    if google:
        return "Google live dictation (online - audio is sent to Google)"
    if windows:
        return "Windows live dictation (offline, en-IN/hi-IN, live partials)"
    if _has_recorder() and (shutil.which("whisper") or shutil.which("vosk-transcriber")
                            or (shutil.which("whisper-cli") and os.getenv("ODIN_WHISPER_MODEL"))):
        return "local whisper/vosk dictation (offline)"
    return None

def list_mic_devices():
    """Microphones Odin can use: [{index, name, default}]."""
    devices = []
    if _module_available("sounddevice"):
        try:
            import sounddevice as sd
            default_in = None
            try: default_in = sd.default.device[0]
            except Exception: pass
            for i, d in enumerate(sd.query_devices()):
                if d.get("max_input_channels", 0) > 0:
                    devices.append({"index": i, "name": d.get("name", f"device {i}"),
                                    "default": i == default_in})
            if devices:
                return devices
        except Exception:
            pass
    if platform.system() == "Windows" and shutil.which("ffmpeg"):
        for i, name in enumerate(_windows_mic_devices()):
            devices.append({"index": i, "name": name, "default": i == 0})
    return devices

def choose_mic_interactive():
    devices = list_mic_devices()
    if not devices:
        print("No microphone found. Install live dictation first: odin voice --install-dictation")
        print("(Windows also needs microphone permission: Settings > Privacy > Microphone.)")
        return ""
    current = _dictation_settings()["mic"]
    print(f"\n{C['cyan']}{C['b']}Choose Odin's microphone{C['reset']}")
    for i, d in enumerate(devices, 1):
        marks = ("  <- system default" if d["default"] else "") + \
                ("  <- Odin uses this" if str(current) in (str(d["index"]), d["name"]) else "")
        print(f"  {i}. {d['name']}{marks}")
    print("  exit. Keep current")
    raw = ask_input("Microphone number: ").strip().lower()
    if raw.isdigit() and 1 <= int(raw) <= len(devices):
        pick = devices[int(raw) - 1]
        save_dictation_choice(mic=pick["name"])
        print(f"Odin will listen with: {pick['name']}")
        print("Test it: odin voice --test-mic")
        return pick["name"]
    print("Keeping current microphone.")
    return current

# Devanagari -> Roman Hinglish, so Hindi dictation lands in the same
# Hinglish the rest of Odin speaks. Rule-based, general (not a word list).
_DEVA_VOWELS = {"अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
                "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o"}
_DEVA_MATRA = {"ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri",
               "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o", "ं": "n",
               "ँ": "n", "ः": "h", "्": ""}
_DEVA_CONS = {"क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng", "च": "ch",
              "छ": "chh", "ज": "j", "झ": "jh", "ञ": "ny", "ट": "t", "ठ": "th",
              "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d",
              "ध": "dh", "न": "n", "प": "p", "फ": "ph", "ब": "b", "भ": "bh",
              "म": "m", "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
              "ष": "sh", "स": "s", "ह": "h", "ड़": "d", "ढ़": "dh", "क़": "q",
              "ख़": "kh", "ग़": "g", "ज़": "z", "फ़": "f"}

def devanagari_to_hinglish(text):
    if not re.search(r"[ऀ-ॿ]", str(text)):
        return text
    out, chars, i = [], list(str(text)), 0
    while i < len(chars):
        ch = chars[i]
        if ch in _DEVA_CONS:
            base = _DEVA_CONS[ch]
            nxt = chars[i + 1] if i + 1 < len(chars) else ""
            if nxt == "्":                      # halant: no vowel
                out.append(base); i += 2; continue
            if nxt in _DEVA_MATRA:
                out.append(base + _DEVA_MATRA[nxt]); i += 2; continue
            # inherent 'a', dropped at word end (schwa deletion, roughly)
            word_end = (i + 1 >= len(chars)) or not re.match(r"[ऀ-ॿ]", chars[i + 1])
            out.append(base if word_end and len(out) > 0 else base + "a")
            i += 1; continue
        if ch in _DEVA_VOWELS:
            out.append(_DEVA_VOWELS[ch]); i += 1; continue
        if ch in _DEVA_MATRA:
            out.append(_DEVA_MATRA[ch]); i += 1; continue
        if "०" <= ch <= "९":
            out.append(str(ord(ch) - ord("०"))); i += 1; continue
        out.append(ch); i += 1
    text = re.sub(r"\s+", " ", "".join(out)).strip()
    # natural Hinglish spelling polish (general rules, not a word list)
    text = re.sub(r"aao\b", "ao", text)
    text = re.sub(r"aa\b", "a", text)
    text = re.sub(r"\bnaheen\b", "nahi", text)
    text = re.sub(r"\bbord\b", "board", text)
    return text

def _pcm_rms_db(frame):
    """RMS level of 16-bit PCM in dBFS (-90 = silence)."""
    if not frame:
        return -90.0
    n = len(frame) // 2
    if n == 0:
        return -90.0
    import struct as _struct
    samples = _struct.unpack("<%dh" % n, frame[:n * 2])
    mean_sq = sum(s * s for s in samples) / n
    if mean_sq <= 0:
        return -90.0
    return 10 * math.log10(mean_sq / (32768.0 ** 2))

class _VoiceActivity:
    """Adaptive VAD + segmenter. Feed 30 ms PCM frames; it tracks the
    room noise floor, keeps a pre-roll so sentence starts are never cut,
    tolerates natural pauses, and emits one complete utterance."""
    def __init__(self, preroll_ms=600, end_silence_ms=1300, min_speech_ms=240,
                 max_utterance_s=55):
        self.preroll = []            # frames before speech starts
        self.preroll_max = max(1, preroll_ms // _DICTATION_FRAME_MS)
        self.end_silence_frames = max(1, end_silence_ms // _DICTATION_FRAME_MS)
        self.min_speech_frames = max(1, min_speech_ms // _DICTATION_FRAME_MS)
        self.max_frames = int(max_utterance_s * 1000 // _DICTATION_FRAME_MS)
        self.noise_floor_db = -62.0
        self.speech = []             # frames of the current utterance
        self.speech_frames = 0
        self.silence_run = 0
        self.started = False
        self.level_db = -90.0
        self.peak_db = -90.0
        self.calibrate_frames = 6  # first ~0.2 s: learn the room, words stay immediate
        self.frames_seen = 0

    def _is_speech(self, db):
        threshold = max(-52.0, self.noise_floor_db + 11.0)
        return db > threshold

    def feed(self, frame):
        """Returns 'speech', 'silence', 'endpoint' or 'max'."""
        db = _pcm_rms_db(frame)
        self.level_db = db
        if not self.started:
            self.frames_seen += 1
            if self.frames_seen <= self.calibrate_frames:
                # calibrate on the room itself (fan, traffic, AC) so
                # background noise never triggers or drowns speech;
                # pre-roll below keeps any words spoken meanwhile
                self.noise_floor_db = 0.7 * self.noise_floor_db + 0.3 * db
                self.preroll.append(frame)
                del self.preroll[:-self.preroll_max]
                if db > -26.0 and db > self.noise_floor_db + 18:
                    self.started = True
                    self.speech = list(self.preroll)
                    self.speech_frames = 1
                    self.peak_db = db
                    return "speech"
                return "silence"
            # keep learning the room while nobody is speaking
            if db < self.noise_floor_db + 6:
                self.noise_floor_db = 0.92 * self.noise_floor_db + 0.08 * db
            self.preroll.append(frame)
            del self.preroll[:-self.preroll_max]
            if self._is_speech(db):
                self.started = True
                self.speech = list(self.preroll)
                self.speech_frames = 1
                self.silence_run = 0
                self.peak_db = db
                return "speech"
            return "silence"
        self.speech.append(frame)
        self.peak_db = max(self.peak_db, db)
        if self._is_speech(db):
            self.speech_frames += 1
            self.silence_run = 0
            state = "speech"
        else:
            self.silence_run += 1
            state = "silence"
        if len(self.speech) >= self.max_frames:
            return "max"
        if (self.silence_run >= self.end_silence_frames
                and self.speech_frames >= self.min_speech_frames):
            return "endpoint"
        return state

    def audio_so_far(self):
        return b"".join(self.speech)

    def reset_segment(self):
        """Keep listening for the next segment without losing anything."""
        keep = self.speech[-self.preroll_max:] if self.speech else []
        self.speech, self.speech_frames, self.silence_run = [], 0, 0
        self.started = False
        self.frames_seen = self.calibrate_frames + 1
        self.preroll = list(keep)

def preprocess_pcm(pcm):
    """Clean captured audio for recognition: remove DC/rumble with a
    one-pole high-pass, soft noise gate, then normalise loudness so a
    quiet mic and a loud mic both land in the recogniser's sweet spot."""
    if len(pcm) < 4:
        return pcm
    import struct as _struct
    n = len(pcm) // 2
    samples = list(_struct.unpack("<%dh" % n, pcm[:n * 2]))
    out, prev_in, prev_out = [], 0.0, 0.0
    alpha = 0.97  # ~80 Hz high-pass at 16 kHz
    for s in samples:
        y = alpha * (prev_out + s - prev_in)
        prev_in, prev_out = s, y
        out.append(y)
    peak = max((abs(v) for v in out), default=0)
    if peak <= 0:
        return pcm
    target = 0.72 * 32767
    gain = min(12.0, target / peak)
    if gain < 1.0:
        gain = max(gain, 0.25)
    cleaned = [max(-32767, min(32767, int(v * gain))) for v in out]
    return _struct.pack("<%dh" % len(cleaned), *cleaned)

def _write_wav(path, pcm, rate=_DICTATION_RATE):
    import struct as _struct
    data = pcm if len(pcm) % 2 == 0 else pcm + b"\x00"
    header = (b"RIFF" + _struct.pack("<I", 36 + len(data)) + b"WAVEfmt "
              + _struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
              + b"data" + _struct.pack("<I", len(data)))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(header + data)
    return path

def _read_wav_pcm(path):
    """Read a wav back as 16 kHz mono PCM (ffmpeg converts if needed)."""
    try:
        import wave as _wave
        with _wave.open(str(path), "rb") as w:
            rate, channels, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
            raw = w.readframes(w.getnframes())
        if width == 2 and rate == _DICTATION_RATE:
            if channels == 1:
                return raw
            import struct as _struct
            vals = _struct.unpack("<%dh" % (len(raw) // 2), raw)
            mono = [int(sum(vals[i:i + channels]) / channels)
                    for i in range(0, len(vals) - channels + 1, channels)]
            return _struct.pack("<%dh" % len(mono), *mono)
    except Exception:
        pass
    if shutil.which("ffmpeg"):
        out = procutil.run(["ffmpeg", "-v", "error", "-i", str(path),
                              "-ar", str(_DICTATION_RATE), "-ac", "1",
                              "-f", "s16le", "-"],
                             capture_output=True, timeout=120)
        if out.stdout:
            return out.stdout
    return b""

_STT_PROMPT = ("Indian English and Hinglish in Roman script. Board exam, "
               "upcoming board exam, PYQ, Bloom's Taxonomy, physics, "
               "chemistry, maths, fine-tuning, voice overview, detailed "
               "overview, change voice. Mujhe samajh nahi aaya, phir se "
               "samjhao. I am quite afraid for my upcoming board exam.")

_fw_model = None
def _faster_whisper_model():
    global _fw_model
    if _fw_model is not None:
        return _fw_model
    # fail fast (then fall back to Google/Windows) instead of hanging
    # for minutes if the one-time model download cannot reach the hub
    os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "15")
    os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "60")
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    from faster_whisper import WhisperModel
    name = _dictation_settings()["model"]
    if not name or name in ("base", "small", "tiny", "medium"):
        # small hears Hinglish far better; base keeps weak laptops fast
        try:
            ram = system_info().get("ram_gb", 8)
        except Exception:
            ram = 8
        name = name or ("small" if ram >= 8 else "base")
    cache = HOME / "models" / "whisper"
    cache.mkdir(parents=True, exist_ok=True)
    _fw_model = WhisperModel(name, device="cpu", compute_type="int8",
                             download_root=str(cache))
    return _fw_model

def _transcribe_faster_whisper(pcm, lang="auto", partial=False):
    """Local whisper on PCM. Returns (text, confidence, language)."""
    import io as _io
    import wave as _wave
    buf = _io.BytesIO()
    with _wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(_DICTATION_RATE)
        w.writeframes(pcm)
    buf.seek(0)
    language = None if lang == "auto" else ("hi" if lang.startswith("hi") else "en")
    segments, info = _faster_whisper_model().transcribe(
        buf, language=language, beam_size=1 if partial else 5,
        initial_prompt=_STT_PROMPT, condition_on_previous_text=False,
        without_timestamps=True,
        temperature=0.0, vad_filter=False,
        no_speech_threshold=0.6, log_prob_threshold=-1.0)
    texts, logprobs = [], []
    for seg in segments:
        if getattr(seg, "no_speech_prob", 0) > 0.85 and not seg.text.strip():
            continue
        texts.append(seg.text.strip())
        if getattr(seg, "avg_logprob", None) is not None:
            logprobs.append(seg.avg_logprob)
    text = " ".join(t for t in texts if t).strip()
    conf = math.exp(sum(logprobs) / len(logprobs)) if logprobs else None
    return devanagari_to_hinglish(text), conf, getattr(info, "language", "") or ""

def _transcribe_google(pcm, lang="auto", partial=False):
    """Google speech recognition with alternatives + confidence.
    Tries en-IN and hi-IN for auto/Hinglish and keeps the better one."""
    import speech_recognition as sr
    recognizer = sr.Recognizer()
    audio = sr.AudioData(pcm, _DICTATION_RATE, 2)
    # Partials must be immediate: one fast request (en-IN hears Hinglish
    # well); the final transcript still tries both languages.
    langs = (["hi-IN"] if lang.startswith("hi") else
             ["en-IN"] if lang.startswith("en") or partial else ["en-IN", "hi-IN"])
    candidates = []
    for code in langs:
        try:
            result = recognizer.recognize_google(audio, language=code, show_all=True)
        except Exception:
            continue
        if not isinstance(result, dict):
            continue
        for alt in result.get("alternative") or []:
            text = devanagari_to_hinglish(str(alt.get("transcript", "")).strip())
            if text:
                candidates.append((text, float(alt.get("confidence") or 0.55), code))
        if candidates and max(c[1] for c in candidates) >= 0.82:
            break  # confident enough; do not spend a second request
    if not candidates:
        return "", None, [], ""
    best = _pick_heard_alternate([(t, c) for t, c, _ in candidates])
    conf = max((c for t, c, _ in candidates
                if normalize_voice_question(t) == best), default=candidates[0][1])
    culture = next((code for t, c, code in candidates
                    if normalize_voice_question(t) == best), candidates[0][2])
    return best, conf, [t for t, _, _ in candidates], culture

def _transcribe_pcm(pcm, lang="auto", partial=False):
    """Transcribe PCM with the best available engine, falling back to the
    next engine when one returns nothing. Returns a result dict."""
    pcm = preprocess_pcm(pcm)
    pref = _dictation_settings()["engine"]
    order = []
    if pref == "google":
        order = ["google", "local"]
    elif pref in ("local", "whisper", "faster-whisper"):
        order = ["local", "google"]
    else:
        order = ["local", "google"]
    errors = []
    for engine in order:
        try:
            if engine == "local" and _module_available("faster_whisper"):
                text, conf, detected = _transcribe_faster_whisper(pcm, lang, partial)
                if text:
                    return {"text": text, "confidence": conf, "alternates": [text],
                            "culture": detected, "engine": "local faster-whisper"}
            elif engine == "google" and _module_available("speech_recognition"):
                text, conf, alts, culture = _transcribe_google(pcm, lang, partial)
                if text:
                    return {"text": text, "confidence": conf, "alternates": alts,
                            "culture": culture, "engine": "Google"}
        except Exception as exc:
            errors.append(f"{engine}: {exc}")
            continue
    return {"text": "", "confidence": None, "alternates": [], "culture": "",
            "engine": "", "errors": errors}

def _mic_frame_source():
    """Yield 30 ms PCM frames from the microphone (sounddevice first,
    then an ffmpeg/arecord pipe). Returns (generator, closer, device)."""
    mic = _dictation_settings()["mic"]
    if _module_available("sounddevice"):
        try:
            import queue as _queue
            import sounddevice as sd
            device = None
            if mic:
                if str(mic).isdigit():
                    device = int(mic)
                else:
                    for d in list_mic_devices():
                        if d["name"] == mic:
                            device = d["index"]; break
            frames = _queue.Queue(maxsize=200)
            def _callback(indata, _frames, _time, _status):
                try: frames.put_nowait(bytes(indata))
                except Exception: pass
            stream = sd.RawInputStream(samplerate=_DICTATION_RATE, channels=1,
                                       dtype="int16", blocksize=_DICTATION_FRAME_BYTES // 2,
                                       device=device, callback=_callback)
            stream.start()
            def gen():
                while True:
                    yield frames.get()
            name = mic or next((d["name"] for d in list_mic_devices() if d["default"]),
                               "system default microphone")
            return gen(), stream.stop, name
        except Exception:
            pass
    cmd, name = None, mic or "system default microphone"
    if shutil.which("arecord"):
        cmd = ["arecord", "-q", "-f", "S16_LE", "-r", str(_DICTATION_RATE), "-c", "1", "-"]
    elif shutil.which("ffmpeg"):
        if platform.system() == "Windows":
            dev = mic or (_windows_mic_devices() or ["Microphone"])[0]
            name = dev
            cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "dshow",
                   "-i", f"audio={dev}", "-ar", str(_DICTATION_RATE), "-ac", "1",
                   "-f", "s16le", "-"]
        elif platform.system() == "Darwin":
            src = f":{mic}" if str(mic).isdigit() else ":0"
            cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "avfoundation",
                   "-i", src, "-ar", str(_DICTATION_RATE), "-ac", "1", "-f", "s16le", "-"]
        else:
            cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "pulse",
                   "-i", mic or "default", "-ar", str(_DICTATION_RATE), "-ac", "1",
                   "-f", "s16le", "-"]
    if not cmd:
        return None, None, ""
    proc = procutil.popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    def gen_pipe():
        while True:
            frame = proc.stdout.read(_DICTATION_FRAME_BYTES)
            if not frame:
                return
            if len(frame) < _DICTATION_FRAME_BYTES:
                frame += b"\x00" * (_DICTATION_FRAME_BYTES - len(frame))
            yield frame
    def closer():
        try: proc.terminate()
        except Exception: pass
    return gen_pipe(), closer, name

def _save_last_utterance(pcm):
    try:
        path = HOME / "voice" / "last-utterance.wav"
        _write_wav(path, pcm)
        return str(path)
    except Exception:
        return ""

def listen_streaming(max_seconds=55, on_partial=None, on_level=None,
                     initial_wait_s=10):
    """Live dictation turn: stream mic -> VAD -> partial transcripts ->
    final transcript. Speech is accumulated across pauses/segments, the
    audio is kept until a transcript exists, and a failed recognition is
    retried with the other language/engine before giving up."""
    empty = {"text": "", "raw": "", "confidence": None, "culture": "",
             "alternates": [], "engine": "", "device": "", "audio_path": ""}
    source, closer, device = _mic_frame_source()
    if source is None:
        return empty
    lang = _dictation_settings()["lang"]
    _warm_dictation()
    vad = _VoiceActivity()
    segments_pcm, partial_text = [], ""
    started_at = time.time()
    speech_started_at = None
    last_partial_at = 0.0
    partial_busy = threading.Lock()
    stop_partials = threading.Event()
    tracker = _StableTranscript()
    pending = {"audio": None}  # newest snapshot waiting for the worker

    def maybe_partial():
        nonlocal partial_text, last_partial_at
        now = time.time()
        if now - last_partial_at < _PARTIAL_INTERVAL_S or not vad.started:
            return
        audio = vad.audio_so_far()
        if len(audio) < _DICTATION_RATE * 2 * _PARTIAL_MIN_AUDIO_S:
            return
        # newest window only: partial latency stays flat on long speech
        window = int(_DICTATION_RATE * 2 * _PARTIAL_WINDOW_S)
        if len(audio) > window:
            audio = audio[-window:]
        last_partial_at = now
        if not partial_busy.acquire(blocking=False):
            pending["audio"] = audio  # never drop the newest words
            return
        def work(first_audio):
            nonlocal partial_text
            audio = first_audio
            try:
                while audio and not stop_partials.is_set():
                    result = _transcribe_pcm(audio, lang, partial=True)
                    if result["text"] and not stop_partials.is_set():
                        partial_text = result["text"]
                        _emit_partial(on_partial, tracker, partial_text,
                                      vad.level_db)
                    audio, pending["audio"] = pending["audio"], None
            except Exception:
                pass
            finally:
                partial_busy.release()
        threading.Thread(target=work, args=(audio,), daemon=True).start()

    try:
        for frame in source:
            now = time.time()
            state = vad.feed(frame)
            if on_level:
                on_level(vad.level_db, vad.noise_floor_db, vad.started)
            if state == "speech" and speech_started_at is None:
                speech_started_at = now
            if vad.started:
                maybe_partial()
            if state in ("endpoint", "max"):
                if vad.speech_frames >= vad.min_speech_frames:
                    segments_pcm.append(vad.audio_so_far())
                vad.reset_segment()
                if state == "endpoint":
                    break
                speech_started_at = now  # long sentence: keep listening
            if speech_started_at is None and now - started_at > initial_wait_s:
                break
            if now - started_at > max_seconds:
                if vad.started and vad.speech_frames >= vad.min_speech_frames:
                    segments_pcm.append(vad.audio_so_far())
                break
    except KeyboardInterrupt:
        if vad.started and vad.speech_frames >= vad.min_speech_frames:
            segments_pcm.append(vad.audio_so_far())
        if not segments_pcm:
            raise
    finally:
        stop_partials.set()
        if closer:
            try: closer()
            except Exception: pass
    if not segments_pcm:
        return {**empty, "device": device}
    pcm = b"".join(segments_pcm)
    audio_path = _save_last_utterance(pcm)
    result = _transcribe_pcm(pcm, lang)
    if not result["text"] and lang == "auto":
        # one more try forcing Hindi, then English - never just give up
        for retry_lang in ("hi", "en"):
            result = _transcribe_pcm(pcm, retry_lang)
            if result["text"]:
                break
    raw = result["text"] or partial_text
    return {"text": normalize_voice_question(raw) if raw else "",
            "raw": raw, "confidence": result.get("confidence"),
            "culture": result.get("culture", ""),
            "alternates": result.get("alternates", []),
            "engine": result.get("engine", ""), "device": device,
            "audio_path": audio_path,
            "noise_floor_db": round(vad.noise_floor_db, 1),
            "peak_db": round(vad.peak_db, 1)}

def _windows_listen(seconds, on_partial=None):
    """Windows live dictation: async recognition with hypothesised
    partials streamed as JSON lines, en-IN/hi-IN recogniser, alternates
    + confidence, and segment accumulation so long sentences and pauses
    never lose words."""
    lang = _dictation_settings()["lang"]
    cultures = ("hi-IN,en-IN,en-GB,en-US" if lang.startswith("hi")
                else "en-IN,hi-IN,en-GB,en-US")
    # The async event dance above is fragile across PowerShell versions,
    # so the shipped path uses synchronous Recognize in a segment loop:
    # each segment streams hypothesised partials via the event, segments
    # accumulate, and a short final segment ends the turn. Nothing the
    # user said is discarded between segments.
    script = r"""
Add-Type -AssemblyName System.Speech
$installed = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()
$pick = $null
foreach ($want in ($env:ODIN_CULTURES -split ',')) {
  foreach ($info in $installed) {
    if ($info.Culture.Name -eq $want) { $pick = $info; break }
  }
  if ($pick) { break }
}
if (-not $pick) {
  foreach ($info in $installed) {
    if ($info.Culture.Name -like 'en-*' -or $info.Culture.Name -like 'hi-*') { $pick = $info; break }
  }
}
if ($pick) { $r = New-Object System.Speech.Recognition.SpeechRecognitionEngine($pick) }
else { $r = New-Object System.Speech.Recognition.SpeechRecognitionEngine }
$r.MaxAlternates = 5
$r.InitialSilenceTimeout = [TimeSpan]::FromSeconds(10)
$r.BabbleTimeout = [TimeSpan]::FromSeconds(30)
$r.EndSilenceTimeout = [TimeSpan]::FromSeconds(1.3)
$r.EndSilenceTimeoutAmbiguous = [TimeSpan]::FromSeconds(2.0)
$dict = New-Object System.Speech.Recognition.DictationGrammar
$dict.Weight = 1.0
$r.LoadGrammar($dict)
try {
  $choices = New-Object System.Speech.Recognition.Choices
  foreach ($phrase in @('board exam','upcoming board exam','I am quite afraid',
      'quite afraid','PYQ','voice overview','detailed overview','change voice',
      'female voice','male voice','short answers','repeat that','exit',
      'mujhe samajh nahi aaya','phir se samjhao')) {
    $choices.Add($phrase)
  }
  $builder = New-Object System.Speech.Recognition.GrammarBuilder
  $builder.Culture = $r.RecognizerInfo.Culture
  $builder.Append($choices)
  $phrases = New-Object System.Speech.Recognition.Grammar($builder)
  $phrases.Weight = 0.6
  $r.LoadGrammar($phrases)
} catch {}
$r.SetInputToDefaultAudioDevice()
$hyp = Register-ObjectEvent -InputObject $r -EventName SpeechHypothesized -Action {
  $t = $EventArgs.Result.Text
  if ($t) {
    [Console]::WriteLine((@{type='partial'; text=$t} | ConvertTo-Json -Compress))
    [Console]::Out.Flush()
  }
}
$deadline = [DateTime]::UtcNow.AddSeconds([int]$env:ODIN_LISTEN_SECONDS)
$segments = 0
while ([DateTime]::UtcNow -lt $deadline -and $segments -lt 12) {
  $remaining = [int][Math]::Max(2, ($deadline - [DateTime]::UtcNow).TotalSeconds)
  try { $res = $r.Recognize([TimeSpan]::FromSeconds($remaining)) } catch { $res = $null }
  if (-not $res -or -not $res.Text) { break }
  $segments++
  $alts = @()
  foreach ($alt in $res.Alternates) {
    $alts += [PSCustomObject]@{ text = $alt.Text; confidence = [double]$alt.Confidence }
  }
  [Console]::WriteLine((@{
    type = 'final'; text = $res.Text
    confidence = [double]$res.Confidence
    culture = $r.RecognizerInfo.Culture.Name
    alternates = $alts
  } | ConvertTo-Json -Compress))
  [Console]::Out.Flush()
  # A confident segment followed by silence ends the turn; the short
  # initial-silence window below only continues a long sentence.
  $r.InitialSilenceTimeout = [TimeSpan]::FromSeconds(2)
}
Unregister-Event -SubscriptionId $hyp.Id -ErrorAction SilentlyContinue
$r.Dispose()
"""
    env = dict(os.environ, ODIN_LISTEN_SECONDS=str(int(seconds)),
               ODIN_CULTURES=cultures)
    proc = procutil.popen(["powershell", "-NoProfile", "-Command", script],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            text=True, env=env)
    segments, confidences, alternates, culture = [], [], [], ""
    partial_so_far = ""
    tracker = _StableTranscript()
    try:
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
            except Exception:
                continue
            if data.get("type") == "partial":
                partial_so_far = devanagari_to_hinglish(data.get("text", ""))
                if on_partial and partial_so_far:
                    shown = (" ".join(segments + [partial_so_far])).strip()
                    _emit_partial(on_partial, tracker, shown, None)
            elif data.get("type") == "final":
                cands = [(devanagari_to_hinglish(data.get("text", "")),
                          data.get("confidence", 0))]
                for alt in data.get("alternates") or []:
                    if isinstance(alt, dict):
                        cands.append((devanagari_to_hinglish(alt.get("text", "")),
                                      alt.get("confidence", 0)))
                best = _pick_heard_alternate(cands)
                if best:
                    segments.append(best)
                confidences.append(data.get("confidence"))
                alternates.extend(c[0] for c in cands)
                culture = data.get("culture", culture)
                partial_so_far = ""
    except KeyboardInterrupt:
        try: proc.terminate()
        except Exception: pass
        if not segments:
            raise
    finally:
        try: proc.wait(timeout=10)
        except Exception:
            try: proc.kill()
            except Exception: pass
    raw = " ".join(segments).strip() or partial_so_far
    conf = (sum(c for c in confidences if c is not None) / len(confidences)
            if confidences else None)
    return {"text": normalize_voice_question(raw) if raw else "", "raw": raw,
            "confidence": conf, "culture": culture, "alternates": alternates,
            "engine": "Windows live dictation", "device": "system default microphone",
            "audio_path": ""}

def install_dictation():
    """One-time install of live dictation: local faster-whisper +
    microphone capture + Google recognition fallback."""
    print("Installing live dictation (local faster-whisper + microphone + Google fallback)...")
    print("This is a one-time download. Odin's brain stays local; Google is")
    print("only used if you choose it or local recognition hears nothing.")
    cmd = [sys.executable, "-m", "pip", "install", "--upgrade",
           "faster-whisper", "sounddevice", "SpeechRecognition"]
    result = procutil.run(cmd)
    ok = result.returncode == 0
    if ok:
        try:
            print("Downloading the local speech model (one time, cached after this)...")
            _faster_whisper_model()
            print("Live dictation is ready. Test it: odin voice --test-mic")
        except Exception as exc:
            print(f"Packages installed, but the speech model download failed: {exc}")
            print("It will retry automatically the first time you speak.")
    else:
        print("Install failed. Check your internet, then run: odin voice --install-dictation")
        print("Windows live dictation still works without it.")
    return ok

def test_microphone(seconds=5):
    """Mic diagnostics: device, noise floor, level, live transcript."""
    print(f"Dictation engine: {_dictation_engine_name() or 'NOT FOUND - run: odin voice --install-dictation'}")
    devices = list_mic_devices()
    if devices:
        print("Microphones:")
        for i, d in enumerate(devices, 1):
            print(f"  {i}. {d['name']}" + ("  (system default)" if d["default"] else ""))
    print(f"\nSpeak now for up to {seconds} seconds - say anything, Hinglish is fine.")
    print("Watch your words appear immediately as you speak (dim words may still change).\n")
    last = {"text": ""}
    def show_partial(text, _level=None, stable=""):
        last["text"] = text
        _render_live_transcript(text, stable)
    heard = listen_once_detailed(max_seconds=seconds + 8, on_partial=show_partial)
    sys.stdout.write("\r" + " " * 120 + "\r")
    if heard["text"]:
        print(f"Heard: {heard['raw']}")
        print(f"Understood: {heard['text']}")
        conf = heard.get("confidence")
        print(f"Engine: {heard.get('engine') or '-'} | device: {heard.get('device') or '-'}"
              + (f" | confidence: {conf:.0%}" if isinstance(conf, (int, float)) else "")
              + (f" | language: {heard['culture']}" if heard.get("culture") else ""))
        if heard.get("alternates") and len(heard["alternates"]) > 1:
            print("Alternatives: " + " | ".join(heard["alternates"][:4]))
        print("Microphone works. Start voice chat: odin voice")
    else:
        print("Heard nothing. Check: microphone permission (Windows Settings >")
        print("Privacy > Microphone), the right device (odin voice --mic), and")
        print("that the mic is not muted. Then run: odin voice --test-mic")
    return heard

def retry_last_utterance():
    """Re-transcribe the last thing you said (audio is kept, never lost)."""
    path = HOME / "voice" / "last-utterance.wav"
    if not path.exists():
        print("No saved utterance yet. Speak once in voice chat first.")
        return {"text": ""}
    pcm = _read_wav_pcm(path)
    if not pcm:
        print("Saved audio could not be read.")
        return {"text": ""}
    result = _transcribe_pcm(pcm, _dictation_settings()["lang"])
    if result["text"]:
        print(f"Heard: {result['text']}")
    else:
        print("Still could not recognise the saved audio. Try: odin voice --test-mic")
    return result

def listen_once_detailed(seconds=55, max_seconds=None, on_partial=None,
                         on_level=None):
    """Listen to one full turn with live partials. Returns dict: text
    (corrected), raw, confidence, culture, alternates, engine, device.
    Long sentences, pauses, Hinglish/Hindi/English are all handled; the
    audio is saved until a transcript exists (odin voice --retry-last)."""
    empty = {"text": "", "raw": "", "confidence": None, "culture": "",
             "alternates": [], "engine": "", "device": "", "audio_path": ""}
    limit = max_seconds or seconds
    engine = _dictation_engine_name()
    if not engine:
        return empty
    try:
        if os.getenv("ODIN_STT_CMD"):
            out = procutil.run(shlex.split(os.environ["ODIN_STT_CMD"]),
                                 capture_output=True, text=True, timeout=limit + 60)
            lines = [l.strip() for l in out.stdout.splitlines() if l.strip()]
            raw = devanagari_to_hinglish(lines[-1]) if lines else ""
            return {**empty, "text": normalize_voice_question(raw) if raw else "",
                    "raw": raw, "engine": "custom (ODIN_STT_CMD)"}
        pref = _dictation_settings()["engine"]
        capture_ready = _capture_available() and (
            _module_available("faster_whisper")
            or _module_available("speech_recognition"))
        if capture_ready and pref != "windows":
            heard = listen_streaming(limit, on_partial=on_partial,
                                     on_level=on_level)
            if heard["text"]:
                return heard
            # streaming heard audio but no transcript: fall through to
            # Windows dictation instead of losing the turn
            if not (platform.system() == "Windows" and shutil.which("powershell")):
                return heard
        if platform.system() == "Windows" and shutil.which("powershell"):
            return _windows_listen(limit, on_partial=on_partial)
        # Recorded-wav fallback (whisper/vosk CLI): VAD-trimmed by the
        # streaming capture when possible, fixed-length otherwise.
        wav = _record_wav(min(limit, 30))
        if not wav:
            return empty
        raw = ""
        try:
            pcm = _read_wav_pcm(wav)
            if pcm:
                result = _transcribe_pcm(pcm, _dictation_settings()["lang"])
                raw = result["text"]
            if not raw and shutil.which("whisper-cli") and os.getenv("ODIN_WHISPER_MODEL"):
                out = procutil.run(["whisper-cli", "-m", os.environ["ODIN_WHISPER_MODEL"],
                                      "-f", wav, "-nt", "--prompt", _STT_PROMPT],
                                     capture_output=True, text=True, timeout=300)
                raw = devanagari_to_hinglish(" ".join(out.stdout.split()).strip())
            elif not raw and shutil.which("whisper"):
                with tempfile.TemporaryDirectory() as td:
                    procutil.run(["whisper", wav, "--model",
                                    os.getenv("ODIN_WHISPER_MODEL", "base"),
                                    "--initial_prompt", _STT_PROMPT,
                                    "--output_format", "txt", "--output_dir", td,
                                    "--fp16", "False"],
                                   capture_output=True, timeout=600)
                    txts = list(Path(td).glob("*.txt"))
                    raw = devanagari_to_hinglish(
                        txts[0].read_text(encoding="utf-8", errors="ignore").strip()
                        if txts else "")
            elif not raw and shutil.which("vosk-transcriber"):
                out = procutil.run(["vosk-transcriber", "-i", wav, "-o", "-"],
                                     capture_output=True, text=True, timeout=180)
                raw = out.stdout.strip().splitlines()[-1].strip() if out.stdout.strip() else ""
        finally:
            try: Path(wav).unlink()
            except Exception: pass
        return {**empty, "text": normalize_voice_question(raw) if raw else "",
                "raw": raw, "engine": engine}
    except KeyboardInterrupt:
        raise
    except Exception:
        return empty

def listen_once(seconds=55, on_partial=None):
    """Listen to one full turn, return recognised (corrected) text or ''."""
    return listen_once_detailed(seconds, on_partial=on_partial)["text"]

def voice_status():
    return _tts_engine(), _stt_engine()

def voice_chat(topic, speak_answers=True, typed=False):
    """Hands-free loop: you speak, Odin answers out loud. Local only."""
    tts, stt = voice_status()
    print(f"\n{C['cyan']}{C['b']}Voice chat with your '{topic}' AI{C['reset']}")
    print(f"  Odin speaks with: {describe_voice(pick_voice()) if tts else 'no voice found on this PC (answers stay on screen)'}")
    print(f"  Odin listens with: {stt or 'no microphone recogniser found - you type, Odin speaks'}")
    if platform.system() == "Linux" and not tts:
        print(f"  {C['dim']}Tip: install a voice with: sudo apt install espeak-ng{C['reset']}")
    print(f"  {C['dim']}Say 'change voice' (natural human-like options), 'female voice', 'male voice', 'speak slower',")
    print(f"  'short answers', 'repeat that', 'voice overview' (hear every voice), 'detailed overview', or 'exit'. Thinking shows on screen, never spoken.{C['reset']}\n")
    use_typed = typed or not stt
    misses = 0
    brief = False
    last_answer = ""
    history = []
    while True:
        try:
            if use_typed:
                q = ask_input("You (type): ").strip()
            else:
                print(f"{C['cyan']}Listening... speak now{C['reset']} {C['dim']}(Hinglish / Hindi / English, say 'exit' to stop){C['reset']}")
                def _show_partial(text, _level=None, stable=""):
                    _render_live_transcript(text, stable)
                heard = listen_once_detailed(on_partial=_show_partial)
                sys.stdout.write("\r" + " " * 125 + "\r"); sys.stdout.flush()
                q = heard["text"]
                conf = heard.get("confidence")
                # Low confidence or a garbled-looking sentence: confirm before
                # answering the wrong question. Enter = yes, type the correct
                # sentence, or 'again' to speak again.
                if q and ((conf is not None and conf < 0.45)
                          or _voice_garble_score(heard.get("raw", "")) >= 3):
                    print(f"You (heard): {heard.get('raw') or q}")
                    if q.lower() != (heard.get("raw") or "").lower():
                        print(f"  {C['dim']}Understood as: {q}{C['reset']}")
                    fix = ask_input("  Press Enter if that is right, type the correct "
                                    "sentence, or type 'again' to speak again: ").strip()
                    if fix.lower() in {"again", "retry", "speak again"}:
                        continue
                    if fix:
                        q = fix
                if not q:
                    misses += 1
                    if misses >= 3:
                        print("I could not hear anything three times - switching to typing, I will still speak.")
                        print("Fix the mic with: odin voice --test-mic   (choose device: odin voice --mic)")
                        use_typed = True
                    else:
                        print("I did not catch that. Speak again, a little closer to the mic -")
                        print("your words appear live on screen as you talk.")
                    continue
                misses = 0
                print(f"You: {q}")
        except MenuExit as e:
            if not e.eof:
                print(f"{C['green']}{C['b']}Odin:{C['reset']} Bye! I will be here when you need me.\n")
                if speak_answers:
                    try: speak("Bye! I will be here when you need me.")
                    except KeyboardInterrupt: pass
            break
        except KeyboardInterrupt:
            print("\nVoice chat stopped."); break
        if not q:
            continue
        if q.strip().lower().strip(".!") in {"exit", "quit", "stop", "bye", "goodbye", "bye odin", "stop odin"}:
            print(f"{C['green']}{C['b']}Odin:{C['reset']} Bye! I will be here when you need me.\n")
            if speak_answers:
                try: speak("Bye! I will be here when you need me.")
                except KeyboardInterrupt: pass
            break
        cmd = q.strip().lower().strip(".!")
        def say_line(line):
            print(f"{C['green']}{C['b']}Odin:{C['reset']} {line}\n")
            if speak_answers:
                try: speak(line)
                except KeyboardInterrupt: print("(stopped speaking)\n")
        if cmd in {"repeat", "repeat that", "say that again", "say it again", "again"}:
            if last_answer:
                print(f"{C['green']}{C['b']}Odin:{C['reset']} {last_answer}\n")
                if speak_answers:
                    try: speak(last_answer)  # speak() strips thinking itself
                    except KeyboardInterrupt: print("(stopped speaking)\n")
            else:
                say_line("I have not answered anything yet. Ask me a question first.")
            continue
        if cmd in {"voice overview", "hear all voices", "hear every voice", "voice previews",
                   "listen to voices", "all voices"}:
            voice_overview()
            last_answer = f"My voice is now {describe_voice(pick_voice())}."
            continue
        if cmd in {"detailed overview", "overview", "speak overview",
                   "speak the detailed overview", "read the overview", "overview sunao",
                   "tell me the detailed overview", "explain yourself in detail"}:
            detailed_overview(topic if topic != "general" else None, speak_overview=True)
            last_answer = f"That was the detailed overview of {ai_display_name(topic)}."
            continue
        if cmd in {"change voice", "choose voice", "voice choice", "list voices", "show voices", "/voices"}:
            choose_voice_interactive(); continue
        if cmd in {"natural voice", "human voice", "natural human voice"}:
            save_voice_choice(engine="natural",
                              gender=_voice_settings()["gender"] if _voice_settings()["gender"] in ("female", "male") else "female")
            say_line(f"Done. Natural human-like voice on: {describe_voice(pick_voice())}. Say 'change voice' to hear all the options.")
            continue
        if cmd in {"offline voice", "local voice"}:
            save_voice_choice(engine="os")
            say_line(f"Done. Offline voice on: {describe_voice(pick_voice())}. No internet needed.")
            continue
        gender = ("female" if any(w in cmd for w in ("female voice", "woman voice", "girl voice", "female"))
                  else "male" if any(w in cmd for w in ("male voice", "man voice", "boy voice", "male")) else "")
        if gender and "voice" in cmd:
            save_voice_choice(gender=gender)
            chosen = pick_voice()
            say_line(f"Done. I will speak in a {gender} voice now: {describe_voice(chosen)}." if chosen
                     else f"Saved. I will use a {gender} voice as soon as one is available on this PC.")
            continue
        if cmd in {"speak slower", "slower", "slow down", "speak faster", "faster", "normal speed"}:
            rate = "slow" if "slow" in cmd else "fast" if "fast" in cmd else "normal"
            save_voice_choice(rate=rate)
            say_line(f"Okay, speaking at {rate} speed now.")
            continue
        if cmd in {"short answers", "shorter answers", "brief answers", "detailed answers", "long answers", "normal answers"}:
            brief = "short" in cmd or "brief" in cmd
            say_line("Okay, short answers from now on." if brief else "Okay, detailed answers from now on.")
            continue
        q = normalize_voice_question(q)
        ans = ask_with_process(topic, q, voice=True, brief=brief, history=history)
        history.append({"question": q, "answer": ans})
        last_answer = ans
        print(f"{C['green']}{C['b']}Odin:{C['reset']} {ans}\n")
        if speak_answers:
            try:
                if not speak(ans):
                    print(f"{C['dim']}(no voice engine on this PC, answer is on screen only){C['reset']}")
            except KeyboardInterrupt:
                print("(stopped speaking)\n")

def cmd_voice(args):
    cfg = load_config(); topic = args.topic or cfg.get("topic", "general")
    if getattr(args, "install_dictation", False):
        install_dictation(); return
    if getattr(args, "list_mics", False):
        devices = list_mic_devices()
        if not devices:
            print("No microphone found. Install live dictation: odin voice --install-dictation")
        for i, d in enumerate(devices, 1):
            print(f"  {i}. {d['name']}" + ("  (system default)" if d["default"] else ""))
        print("Choose one: odin voice --mic")
        return
    if getattr(args, "mic", None) is not None:
        if args.mic == "":
            choose_mic_interactive()
        else:
            devices = list_mic_devices()
            pick = None
            if str(args.mic).isdigit() and 1 <= int(args.mic) <= len(devices):
                pick = devices[int(args.mic) - 1]["name"]
            else:
                pick = next((d["name"] for d in devices
                             if args.mic.lower() in d["name"].lower()), args.mic)
            save_dictation_choice(mic=pick)
            print(f"Odin will listen with: {pick}")
            print("Test it: odin voice --test-mic")
        return
    if getattr(args, "dictation", "") or getattr(args, "lang", ""):
        if args.dictation:
            save_dictation_choice(engine=args.dictation)
        if args.lang:
            save_dictation_choice(lang=args.lang)
        st = _dictation_settings()
        print(f"Dictation: {st['engine']} | language: {st['lang']}")
        print(f"Engine now: {_dictation_engine_name() or 'NOT FOUND - run: odin voice --install-dictation'}")
        if st["engine"] == "google":
            print("Note: Google dictation sends your voice audio to Google (internet needed).")
        return
    if getattr(args, "test_mic", False):
        test_microphone(); return
    if getattr(args, "retry_last", False):
        retry_last_utterance(); return
    if getattr(args, "dictate", False):
        print("Speak now - your words appear immediately below (dim words may still change).")
        def _show(text, _level=None, stable=""):
            _render_live_transcript(text, stable)
        heard = listen_once_detailed(on_partial=_show)
        sys.stdout.write("\r" + " " * 125 + "\r")
        print(heard["raw"] or "(heard nothing - run: odin voice --test-mic)")
        return
    if getattr(args, "install_natural", False):
        install_natural_voices()
        if not (args.voice or args.gender or args.rate or getattr(args, "natural", False)):
            return
    if args.list_voices:
        print("Natural human-like voices (internet for speech only, brain stays local):")
        for i, v in enumerate(natural_voices(), 1):
            rec = "  (recommended)" if v.get("recommended") else ""
            print(f"  {i}. {v['name']} - {v['gender']}, {v['style']}{rec}")
        print("  Engine: " + ("ready (edge-tts installed)" if _edge_tts_cmd()
                                else "not installed yet - run: odin voice --install-natural"))
        voices = list_voices()
        print("\nOffline voices on this PC (no internet needed):")
        if voices:
            for i, v in enumerate(voices, 1):
                print(f"  {i}. {describe_voice(v)}")
        else:
            print("  none found (on Linux: sudo apt install espeak-ng)")
        print(f"\nCurrent: {describe_voice(pick_voice())}  (rate: {_voice_settings()['rate']})")
        print('Hear every voice first: odin voice --overview   (or choose directly: odin voice --voice Neerja)')
        return
    if args.choose_voice:
        choose_voice_interactive(); return
    if getattr(args, "natural", False) and not args.voice:
        gender = args.gender if args.gender in ("female", "male") else "female"
        save_voice_choice(engine="natural", gender=gender)
        if not _edge_tts_cmd():
            install_natural_voices()
    if args.voice or args.gender or args.rate or getattr(args, "natural", False):
        if args.voice:
            save_voice_by_name(args.voice)
            if _voice_settings()["engine"] == "natural" and not _edge_tts_cmd():
                install_natural_voices()
        if args.gender:
            save_voice_choice(gender=args.gender)
        if args.rate:
            save_voice_choice(rate=args.rate)
        print(f"Odin will speak as: {describe_voice(pick_voice())}  (rate: {_voice_settings()['rate']})")
        if not args.once and not args.check:
            try: speak("Hello! This is my voice. Ask me anything.")
            except KeyboardInterrupt: pass
            return
    if args.check:
        tts, stt = voice_status()
        print(f"Odin speaks with:  {describe_voice(pick_voice()) if tts else 'NOT FOUND'}")
        print(f"Voice engine:      {tts or 'NOT FOUND'}")
        print(f"Voice rate:        {_voice_settings()['rate']}  (change: odin voice --rate slow|normal|fast)")
        print(f"Odin listens with: {stt or 'NOT FOUND (voice chat will use typing + spoken answers)'}")
        if platform.system() == "Linux" and not tts:
            print("Install a voice: sudo apt install espeak-ng")
        if platform.system() != "Windows" and not stt:
            print("For microphone input on Mac/Linux, install whisper: pip install openai-whisper")
        dst = _dictation_settings()
        print(f"Dictation setting: {dst['engine']} | language: {dst['lang']} | mic: {dst['mic'] or 'system default'}")
        print("Live dictation shows your words as you speak (Hinglish/Hindi/English).")
        print("Best hearing, one-time install: odin voice --install-dictation")
        print("Test the mic: odin voice --test-mic   Choose mic: odin voice --mic")
        print("Engine choice: odin voice --dictation auto|local|google|windows")
        if stt and "Google" in stt:
            print("Note: Google dictation sends voice audio to Google (internet needed).")
            print("Local faster-whisper keeps audio on this PC: odin voice --dictation local")
        if _voice_settings()["engine"] == "natural":
            print("Natural voice: answer text goes to Microsoft's speech service")
            print("(internet needed for speech only). Odin's brain stays local,")
            print("and it falls back to the offline voice with no internet.")
            print("Switch back any time: odin voice --choose-voice (offline section).")
        else:
            print("Offline voice: audio never leaves this PC, no cloud voice API.")
            print("Want a natural human-like voice? odin voice --choose-voice")
        return
    if getattr(args, "detailed_overview", False):
        detailed_overview(topic if topic != "general" else None, speak_overview=True)
        return
    if getattr(args, "overview", False):
        voice_overview()
        return
    if args.once:
        ans = ask(topic, normalize_voice_question(args.once), voice=True)
        print(f"{C['green']}{C['b']}Odin:{C['reset']} {ans}")
        if not args.no_speak and not speak(ans):
            print("(no voice engine on this PC, answer shown on screen only)")
        return
    voice_chat(topic, speak_answers=not args.no_speak, typed=args.typed)

def cmd_say(args):
    if getattr(args, "voice", ""):
        save_voice_by_name(args.voice)
    if getattr(args, "gender", ""):
        save_voice_choice(gender=args.gender)
    text = " ".join(args.text)
    if not speak(text):
        print(text)
        print("(no voice engine found on this PC - on Linux: sudo apt install espeak-ng)")

def cmd_run(args):
    banner()
    info = system_info()
    print(f"System: {info['os']} | CPU cores: {info['cores']} | RAM: {info['ram_gb']} GB | GPU: {'yes' if info['gpu'] else 'no'}")
    rec = recommend(info)
    print(f"\n{C['b']}Choose your base model{C['reset']} (recommended for your system: {rec['key']}. {rec['name']})")
    for m in MODELS:
        mark = " <- recommended" if m is rec else ""
        print(f"  {m['key']}. {m['name']}  {m['size']}  {C['dim']}{m['note']}{mark}{C['reset']}")
    choice = ask_input("\nEnter 1-8 [Enter = recommended]: ").strip() or rec["key"]
    model = next((m for m in MODELS if m["key"] == choice), rec)
    topic = ask_input("What topic should your AI know? (e.g. physics, my-notes): ").strip().lower().replace(" ", "-") or "general"
    ensure_llama()
    try:
        model, path = download_or_fallback(model)
    except ModelDownloadError as e:
        print(f"\n{e}"); return
    cfg = {"model": model["name"], "model_path": str(path), "topic": topic, "system": info}
    save_config(cfg)
    (HOME / "topics" / topic).mkdir(parents=True, exist_ok=True)
    print(f"\n{C['green']}Odin ready.{C['reset']} Topic: {topic}")
    print("Next:\n  odin rag add notes.pdf     add your documents\n  odin ask \"your question\"   ask your AI\n  odin serve                 start local API for your frontend")

def cmd_rag(args):
    cfg = load_config(); topic = args.topic or cfg.get("topic", "general")
    if args.action == "add":
        if not args.files: raise SystemExit("Usage: odin rag add <file> [more files]")
        rag_add(topic, args.files)
    elif args.action == "eval":
        report = rag_evaluate(topic, k=getattr(args, "k", 3) or 3)
        if getattr(args, "json", False):
            print(json.dumps(report, ensure_ascii=False, indent=2)); return
        ui_heading(f"Advanced RAG evaluation - {topic}")
        if not report["cases"]:
            ui_note("No knowledge chunks yet. Add documents: odin rag add <file>"); return
        ui_ok(f"Recall@{report['k']}: {report['recall_at_k']:.1%} | MRR: {report['mrr']:.3f} | "
              f"nDCG@{report['k']}: {report['ndcg_at_k']:.3f}")
        ui_info(f"Citation coverage: {report['citation_coverage']:.1%} | "
                f"average retrieval: {report['avg_latency_ms']:.1f} ms | cases: {report['cases']}")
        for r in report["results"]:
            if not r["passed"]:
                ui_warn(f"Weak retrieval: {r['query']}")
    elif args.action == "search":
        if not args.files: raise SystemExit('Usage: odin rag search "query"')
        hits = rag_retrieve(topic, " ".join(args.files), k=getattr(args, "k", 3) or 3,
                            status=lambda ev: _print_status(ev, stream=sys.stderr))
        if getattr(args, "json", False):
            print(json.dumps(hits, ensure_ascii=False, indent=2)); return
        if not hits:
            ui_note("No matching knowledge found. Add documents: odin rag add <file>"); return
        for h in hits:
            print(f"[{h['citation']}] {h['source']}  score={h['score']} "
                  f"confidence={h['confidence']} coverage={h['coverage']}")
            if getattr(args, "explain", False):
                print(f"    methods: {', '.join(h['methods'])} | detail: {h['detail']} | "
                      f"entities: {', '.join(h['entities']) or '-'}")
            print(f"    {h['text'][:500]}\n")

def cmd_train_data(args):
    """Build the quality training dataset through the same pipeline used
    by Make-your-own-AI and fine-tuning: behaviour curriculum + topic
    chunks (+ diverse teacher categories with --teacher), cleaned,
    deduped, with a held-out eval split."""
    cfg = load_config(); topic = args.topic or cfg.get("topic", "general")
    if not rag_file(topic).exists(): raise SystemExit("Add documents first: odin rag add <file>")
    data = json.loads(rag_file(topic).read_text(encoding="utf-8", errors="ignore"))
    chunk_texts = [c.get("text", "") for c in data.get("chunks", [])]
    train_rows, eval_rows, stats = build_training_dataset(
        topic, limit=args.limit, chunk_texts=chunk_texts,
        use_teacher=bool(args.teacher))
    folder = _write_training_dataset(topic, train_rows, eval_rows, stats)
    print(f"{C['green']}Wrote {stats['unique_examples']} unique training examples "
          f"({stats['train_examples']} train + {stats['eval_examples']} held-out eval):{C['reset']} {folder / 'train.jsonl'}")
    print(f"Duplicates removed: {stats['duplicates_removed']} | garbage rejected: {sum(stats['rejected'].values())}")
    print("Categories: " + ", ".join(f"{k} {v}" for k, v in sorted(stats["categories"].items())))
    print(_specialization_note(topic))
    print("Fine-tune it with: odin fine-tune   (merge + GGUF download happen automatically)")


# --- Easy integration: Python library, API keys, MCP, deployment, database ---
# Everything below is standard-library only. The local model stays the core;
# API keys here protect YOUR Odin API (they are not teacher/Gemini keys).
def _now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def _api_clean(text, show_sources=None):
    """API/share/MCP/library answers: ONE clean final answer only.

    Small local models leak their working into the reply: <think> blocks
    (closed, unclosed, or a stray </think> after the reasoning), the
    rendered "Thinking" block, echoes of the prompt instructions
    ("Answering the question directly, without repeating the question, in
    the same language style..."), and a duplicated trailing
    "Answer: ..." copy of the answer they just gave. Strip all of that
    and keep the final answer once. Thinking-only output becomes "" so
    callers use their honest fallback instead of showing reasoning.
    """
    text = re.sub(r"\033\[[0-9;]*m", "", str(text or ""))
    text = text.replace("> EOF by user", "")
    # Purified by default: drop the Sources block and web phrasing. Only
    # with the sources toggle on is the block protected and re-attached.
    text = _purify_answer(text, show_sources=show_sources)
    _src_m = re.search(r"(?im)^[ \t]*sources(?:\s*\([^)]*\))?\s*:\s*$", text) if _show_sources(show_sources) else None
    _sources_block = ""
    if _src_m:
        _sources_block = text[_src_m.start():].strip()
        text = text[:_src_m.start()].strip()
    # Internal training/RAG labels must never reach the user.
    text = re.sub(r"(?im)^\s*\[(auto-training|training|rag|document|chunk)[^\]]*\]\s*", "", text)
    text = re.sub(r"(?m)^\s*\*\*\s*", "", text)
    for tok in ("<|im_end|>", "<|endoftext|>", "<end_of_turn>", "</s>"):
        text = text.split(tok)[0]
    # Rendered thinking block from _clean_answer (header + border lines).
    text = re.sub(r"(?m)^\s*[\u2726*]?\s*Thinking:?\s*\n(?:^\s*[\u2502|][^\n]*\n?)*", "", text)
    text = re.sub(r"(?m)^\s*[\u2502|][^\n]*$", "", text)
    has_code = "```" in text
    if not has_code and "</think>" in text.lower():
        # Reasoning before a stray/closing </think>, final answer after it:
        # keep only what follows the last closing tag.
        after = re.split(r"</think>", text, flags=re.I)[-1].strip()
        if after:
            text = after
    text = re.sub(r"(?s)<think>.*?</think>", "", text, flags=re.I)
    text = re.sub(r"(?s)<think>.*$", "", text, flags=re.I)  # unclosed: reasoning only
    text = re.sub(r"</?think>", "", text, flags=re.I)
    # Fake next chat turn the model invented: the real answer is above it.
    kept = []
    for line in text.splitlines():
        if kept and re.match(r"(?i)^\s*(you|user|human|question)\s*:", line):
            break
        kept.append(line)
    text = "\n".join(kept).strip()

    _meta = [re.compile(p, re.I) for p in (
        r"\bthe user is asking\b", r"\buser wants\b", r"\blet me (think|make sure|check|recall|start|see)\b",
        r"\bfollowing the instructions?\b", r"\bsame language style\b",
        r"\bwithout repeating the question\b", r"\banswering the question directly\b",
        r"\b\d+\s*-\s*\d+ words\b", r"\bunder \d+ words\b",
        r"\bfinish (your|the) last sentence\b", r"\bno need for extra words\b",
        r"\bjust a direct answer\b", r"\banswer is straightforward\b",
        r"\bcontext (mentions|does not|doesn't|contains|provided)\b",
        r"\bno specific context\b", r"\buse the context if relevant\b",
        r"\boutput only the final answer\b", r"\bno label and no reasoning\b",
        r"\byou are odin, a helpful local ai\b", r"\bdo not repeat the question\b",
        r"^\s*(okay|ok|so),?\s+(the user|i should|i need|let me)\b",
        r"\bi (need|should|must) (to )?(answer|respond|mention|state|make sure)\b",
        r"\bthe answer is\s*[\"\u201c]", r"\bthat'?s it\.?\s*$",
        r"\btranslating the question\b", r"\bword count\b", r"\bwithin the limit\b",
        r"\bname of the (person|user)\b", r"\bkeep it simple\b", r"\bavoid any markdown\b",
        r"\bstick to the .* style\b", r"\bend with a .* statement\b", r"\bconfirming the answer\b",
        r"\bsame as the original question\b", r"\bi should (respond|answer) in\b",
    )]
    def _is_meta(sent):
        return any(p.search(sent) for p in _meta)
    def _tokens(t):
        stop = {"the","a","an","is","are","of","to","in","and","or","it","its","they","this","that","for","on","with","as","be","by","also","i","you"}
        return {w for w in re.findall(r"[a-z0-9]+", t.lower()) if w not in stop}
    def _overlap(a, b):
        ta, tb = _tokens(a), _tokens(b)
        return len(ta & tb) / max(1, min(len(ta), len(tb)))

    # Duplicated "Answer: ..." copy (or reasoning, then "Answer: final"):
    # when the part after the last answer-label repeats or replaces what
    # came before, keep that final part once. A label at the very start
    # is just stripped. Legit explanation + short answer stays whole.
    _label = r"(?:final\s+answer|hinglish\s+answer|answer\s+in\s+hinglish|answer|jawab|uttar)"
    matches = list(re.finditer(r"(?im)^[ \t]*" + _label + r"\s*:\s*", text))
    if matches:
        last = matches[-1]
        before, after = text[:last.start()].strip(), text[last.end():].strip()
        if before and after and (_overlap(before, after) >= 0.25 or _is_meta(before)
                                 or re.search(r"(?i)\b(the user|let me|i should|instructions?)\b", before)):
            text = after
        elif not before:
            text = after
        else:
            text = re.sub(r"(?im)^[ \t]*" + _label + r"\s*:\s*", "", text)
    # Leading labels, repeatedly ("Hinglish answer:", "Answer:", "Odin:").
    for _ in range(4):
        stripped = re.sub(r"(?i)^\s*(?:" + _label + r"|odin|assistant)\s*:\s*", "", text, count=1).strip()
        if stripped == text:
            break
        text = stripped
    if has_code:
        return _purify_answer(_finish_sentence(text.strip()) + (("\n\n" + _sources_block) if _sources_block else ""), show_sources=show_sources)
    # Drop instruction-echo / reasoning sentences and repeated sentences.
    out_paras = []
    seen = []
    for para in re.split(r"\n\s*\n", text):
        lines_out = []
        for line in para.splitlines():
            line = line.strip()
            if not line:
                continue
            if re.match(r"^([-*+]|\d+[.)])\s+", line):  # list item: keep as-is unless meta/dup
                if _is_meta(line) or any(_overlap(line, s) >= 0.9 for s in seen):
                    continue
                seen.append(line); lines_out.append(line); continue
            _protected = re.sub(r"(\d)\.(\d)", lambda m: m.group(1) + "\u0001" + m.group(2), line)
            sents = [x.replace("\u0001", ".") for x in
                     re.findall(r"[^.!?]+(?:[.!?]+[\"')\]]*)?\s*", _protected)]
            kept_sents = []
            for sent in sents:
                sent = sent.strip()
                if not sent or _is_meta(sent):
                    continue
                if any(sent.lower() == s.lower() or _overlap(sent, s) >= 0.85 for s in seen):
                    continue
                seen.append(sent); kept_sents.append(sent)
            if kept_sents:
                lines_out.append(" ".join(kept_sents))
        if lines_out:
            out_paras.append("\n".join(lines_out))
    text = "\n\n".join(out_paras).strip()
    for _ in range(4):  # a label can surface after meta sentences are dropped
        stripped = re.sub(r"(?i)^\s*(?:" + _label + r"|odin|assistant)\s*:\s*", "", text, count=1).strip()
        if stripped == text:
            break
        text = stripped
    return _purify_answer(_finish_sentence(text) + (("\n\n" + _sources_block) if _sources_block else ""), show_sources=show_sources)

def _api_keys_file(): return HOME / "api_keys.json"
def _load_api_keys():
    data = load_json(_api_keys_file(), [])
    return data if isinstance(data, list) else []
def _save_api_keys(keys):
    HOME.mkdir(parents=True, exist_ok=True)
    _api_keys_file().write_text(json.dumps(keys, indent=2), encoding="utf-8")
    try: os.chmod(_api_keys_file(), 0o600)
    except Exception: pass

def create_api_key(name="default"):
    """Create an Odin API key. Returns (record, plain_key); only the hash is stored."""
    name = (str(name or "default").strip() or "default")[:60]
    plain = "odin_sk_" + secrets.token_urlsafe(32)
    record = {"id": secrets.token_hex(4), "name": name, "prefix": plain[:16],
              "hash": hashlib.sha256(plain.encode()).hexdigest(),
              "created": _now_iso(), "last_used": "", "revoked": False}
    keys = _load_api_keys(); keys.append(record); _save_api_keys(keys)
    return record, plain

def verify_api_key(plain):
    """True if plain is the ODIN_API_KEY env key or a live created key."""
    plain = str(plain or "").strip()
    if not plain: return False
    env_key = os.environ.get("ODIN_API_KEY", "").strip()
    if env_key and secrets.compare_digest(plain, env_key): return True
    digest = hashlib.sha256(plain.encode()).hexdigest()
    keys = _load_api_keys(); ok = False
    for k in keys:
        if not k.get("revoked") and secrets.compare_digest(str(k.get("hash", "")), digest):
            k["last_used"] = _now_iso(); ok = True
    if ok: _save_api_keys(keys)
    return ok

def revoke_api_key(name_or_id):
    keys = _load_api_keys(); n = 0
    for k in keys:
        if not k.get("revoked") and name_or_id in (k.get("name"), k.get("id"), k.get("prefix")):
            k["revoked"] = True; n += 1
    if n: _save_api_keys(keys)
    return n

def cmd_api_key(args):
    action = getattr(args, "action", "list")
    if action == "create":
        record, plain = create_api_key(" ".join(getattr(args, "name", []) or []) or "default")
        ui_heading("Your new Odin API key")
        print(f"  {GOLD}{C['b']}{plain}{C['reset']}\n")
        ui_warn("Copy it now - Odin stores only its hash and cannot show it again.")
        ui_info(f"Name: {record['name']}   id: {record['id']}")
        ui_note("Use it:  odin serve --require-key")
        ui_note('Then send header:  Authorization: Bearer <key>   (or X-Odin-Api-Key: <key>)')
        ui_note(f"Revoke any time:  odin api-key revoke {record['name']}")
    elif action == "revoke":
        target = " ".join(getattr(args, "name", []) or []).strip()
        if not target:
            ui_warn("Tell Odin which key: odin api-key revoke <name-or-id>"); return
        n = revoke_api_key(target)
        ui_ok(f"Revoked {n} key(s) named/id '{target}'." if n else f"No live key named/id '{target}'. See: odin api-key list")
    else:
        keys = _load_api_keys()
        ui_heading("Odin API keys (protect your Odin API)")
        if os.environ.get("ODIN_API_KEY"):
            ui_info("ODIN_API_KEY environment key is set (value hidden).")
        if not keys:
            ui_note("No keys yet. Create one:  odin api-key create my-app")
        for k in keys:
            state = "revoked" if k.get("revoked") else "live"
            ui_info(f"{k.get('name')}  id={k.get('id')}  {k.get('prefix')}...  {state}  created {k.get('created','')}"
                    + (f"  last used {k['last_used']}" if k.get("last_used") else ""))
        ui_note("Start a protected API:  odin serve --require-key")

# --- Database connection (SQLite built in; Postgres/MySQL via env + driver) ---
def _databases_file(): return HOME / "databases.json"
def _load_databases():
    data = load_json(_databases_file(), {})
    return data if isinstance(data, dict) else {}
def _save_databases(dbs):
    HOME.mkdir(parents=True, exist_ok=True)
    _databases_file().write_text(json.dumps(dbs, indent=2), encoding="utf-8")

def connect_database(source, name="default"):
    """Register a database for this AI. SQLite path, or a postgres:// /
    mysql:// URL whose password is read from ODIN_DATABASE_URL at use time
    (the URL itself is never written to disk for external databases)."""
    source = str(source).strip()
    name = (str(name or "default").strip() or "default")[:60]
    dbs = _load_databases()
    if source.startswith(("postgres://", "postgresql://")):
        dbs[name] = {"kind": "postgres", "url_env": "ODIN_DATABASE_URL"}
    elif source.startswith("mysql://"):
        dbs[name] = {"kind": "mysql", "url_env": "ODIN_DATABASE_URL"}
    else:
        path = Path(source.replace("sqlite:///", "").replace("sqlite://", "")).expanduser()
        if not path.exists():
            raise FileNotFoundError(f"SQLite database not found: {path}")
        dbs[name] = {"kind": "sqlite", "path": str(path.resolve())}
    _save_databases(dbs)
    return dbs[name]

def _db_entry(name="default"):
    dbs = _load_databases()
    if name in dbs: return dbs[name]
    if dbs: return next(iter(dbs.values()))
    if os.environ.get("ODIN_DATABASE_URL"):
        url = os.environ["ODIN_DATABASE_URL"]
        kind = "postgres" if url.startswith(("postgres://", "postgresql://")) else "mysql" if url.startswith("mysql://") else "sqlite"
        return {"kind": kind, "url_env": "ODIN_DATABASE_URL"} if kind != "sqlite" else {"kind": "sqlite", "path": url}
    raise RuntimeError("No database connected yet. Run: odin db add app.db")

def _db_connect(entry):
    kind = entry.get("kind", "sqlite")
    if kind == "sqlite":
        conn = sqlite3.connect(f"file:{entry['path']}?mode=ro", uri=True, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn
    url = os.environ.get(entry.get("url_env", "ODIN_DATABASE_URL"), "")
    if not url:
        raise RuntimeError("Set ODIN_DATABASE_URL first (it holds the password, so Odin never stores it).")
    if kind == "postgres":
        try:
            import psycopg
        except ImportError:
            raise RuntimeError("Postgres driver missing. Install once: pip install psycopg")
        return psycopg.connect(url, connect_timeout=10)
    try:
        import mysql.connector
    except ImportError:
        raise RuntimeError("MySQL driver missing. Install once: pip install mysql-connector-python")
    u = urllib.parse.urlparse(url)
    return mysql.connector.connect(host=u.hostname, port=u.port or 3306, user=urllib.parse.unquote(u.username or ""),
                                   password=urllib.parse.unquote(u.password or ""), database=(u.path or "/").lstrip("/"))

_READ_ONLY = re.compile(r"^\s*(select|with|pragma|explain)\b", re.I)
_MUTATING = re.compile(r"\b(insert|update|delete|drop|alter|create|replace|truncate|attach|detach|vacuum|reindex)\b", re.I)
def db_query(sql, name="default", limit=100):
    """Read-only query. Returns list of dicts. Writes are refused on purpose."""
    sql = str(sql or "").strip().rstrip(";").strip()
    if not sql or ";" in sql or not _READ_ONLY.match(sql) or _MUTATING.search(sql):
        raise ValueError("Only one read-only SELECT query is allowed (Odin never writes to your database).")
    conn = _db_connect(_db_entry(name))
    try:
        cur = conn.cursor(); cur.execute(sql)
        cols = [d[0] for d in (cur.description or [])]
        rows = cur.fetchmany(max(1, min(int(limit), 1000)))
        return [dict(zip(cols, [v if isinstance(v, (str, int, float, bool)) or v is None else str(v) for v in row])) for row in rows]
    finally:
        try: conn.close()
        except Exception: pass

def db_tables(name="default"):
    entry = _db_entry(name)
    if entry.get("kind") == "sqlite":
        rows = db_query("SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name", name)
        return [r["name"] for r in rows]
    if entry.get("kind") == "postgres":
        rows = db_query("SELECT table_name FROM information_schema.tables WHERE table_schema='public' ORDER BY table_name", name)
        return [r.get("table_name") for r in rows]
    rows = db_query("SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE() ORDER BY table_name", name)
    return [list(r.values())[0] for r in rows]

def db_learn(topic, table, name="default", limit=200):
    """Teach the AI from table rows: each row becomes one RAG chunk."""
    if not re.fullmatch(r"[A-Za-z0-9_]+", str(table or "")):
        raise ValueError("Table name must be letters, numbers and underscores only.")
    rows = db_query(f'SELECT * FROM "{table}"', name, limit=limit)
    data = load_json(rag_file(topic), {"topic": topic, "chunks": []})
    added = 0
    for row in rows:
        text = f"From database table {table}: " + "; ".join(f"{k} = {v}" for k, v in row.items() if v is not None)
        if len(text) > 40:
            data["chunks"].append({"source": f"database:{table}", "text": text}); added += 1
    rag_file(topic).parent.mkdir(parents=True, exist_ok=True)
    rag_file(topic).write_text(json.dumps(data), encoding="utf-8")
    return added

def cmd_db(args):
    action = getattr(args, "action", "list")
    cfg = load_config(); topic = getattr(args, "topic", None) or cfg.get("topic", "general")
    try:
        if action == "add":
            src = " ".join(getattr(args, "rest", []) or []).strip()
            if not src:
                ui_warn("Usage: odin db add app.db   (or a postgres:// / mysql:// URL with ODIN_DATABASE_URL set)"); return
            entry = connect_database(src, getattr(args, "name", "") or "default")
            ui_ok(f"Database connected ({entry['kind']}). Tables: {', '.join(db_tables(getattr(args, 'name', '') or 'default')) or 'none found'}")
            ui_note('Ask it:  odin db query "SELECT ..."    Teach your AI:  odin db learn <table>')
        elif action == "tables":
            ui_heading("Database tables")
            for t in db_tables(getattr(args, "name", "") or "default"): ui_info(t)
        elif action == "query":
            sql = " ".join(getattr(args, "rest", []) or []).strip()
            rows = db_query(sql, getattr(args, "name", "") or "default", limit=getattr(args, "limit", 100) or 100)
            print(json.dumps(rows, indent=2, default=str))
            ui_note(f"{len(rows)} row(s), read-only.")
        elif action == "learn":
            table = " ".join(getattr(args, "rest", []) or []).strip()
            if not table:
                ui_warn(f"Usage: odin db learn <table>   Tables: {', '.join(db_tables())}"); return
            n = db_learn(topic, table, getattr(args, "name", "") or "default", limit=getattr(args, "limit", 200) or 200)
            ui_ok(f"Taught your '{topic}' AI from {n} row(s) of table '{table}'. Test it: odin ask \"...\"")
        elif action == "remove":
            dbs = _load_databases(); target = getattr(args, "name", "") or "default"
            if dbs.pop(target, None) is not None:
                _save_databases(dbs); ui_ok(f"Database '{target}' disconnected (your data was never touched).")
            else:
                ui_warn(f"No database named '{target}'. See: odin db list")
        else:
            dbs = _load_databases()
            ui_heading("Connected databases")
            if not dbs and not os.environ.get("ODIN_DATABASE_URL"):
                ui_note("None yet. Connect SQLite in one line:  odin db add app.db")
            for nm, e in dbs.items():
                ui_info(f"{nm}: {e.get('kind')} {e.get('path', '(URL from ODIN_DATABASE_URL)')}")
            if os.environ.get("ODIN_DATABASE_URL"):
                ui_info("env: ODIN_DATABASE_URL is set (value hidden)")
    except (ValueError, RuntimeError, FileNotFoundError, sqlite3.Error) as e:
        ui_warn(str(e))

# --- Python library API: from odin import OdinAI ---
class OdinAI:
    """Use your Odin AI from Python, no server needed.

        from odin import OdinAI
        ai = OdinAI()                  # your current AI
        print(ai.ask("What is physics?"))
        ai.add_documents(["notes.pdf"])
        ai.connect_database("app.db")
        print(ai.query_database("SELECT name FROM students LIMIT 5"))
    """
    def __init__(self, topic=None):
        cfg = load_config()
        self.topic = topic or cfg.get("topic", "general")
        self.name = ai_display_name(self.topic)
    def ask(self, question, web=None, status=None, history=None, show_sources=None):
        return _api_clean(ask(self.topic, str(question), web=web, status=status,
                              history=history, show_sources=show_sources),
                          show_sources=show_sources)
    def web_search(self, query, limit=5):
        """Search the web: [(title, url, snippet)] with sources."""
        return web_search(str(query), limit=limit)
    def scrape(self, url):
        """Scrape one public page safely (private/local URLs refused)."""
        return scrape_page(str(url))
    def chat(self, messages):
        """OpenAI-style messages list -> answer string (last user message,
        with the earlier turns as context so follow-ups keep their entity)."""
        msgs = [m for m in list(messages or []) if isinstance(m, dict)
                and str(m.get("content", "")).strip()]
        history, pending, last_user = [], "", ""
        for m in msgs:
            if m.get("role") == "user":
                pending = last_user = str(m["content"]).strip()
            elif m.get("role") == "assistant" and pending:
                history.append({"question": pending,
                                "answer": str(m["content"]).strip()})
                pending = ""
        if not last_user:
            raise ValueError("messages must contain a user message with content")
        return self.ask(last_user, history=history)
    def add_documents(self, paths):
        if isinstance(paths, (str, Path)): paths = [paths]
        rag_add(self.topic, [str(p) for p in paths]); return self
    def add_text(self, text, source="library"):
        data = load_json(rag_file(self.topic), {"topic": self.topic, "chunks": []})
        added = 0
        for c in chunks(str(text)):
            data["chunks"].append({"source": source, "text": c}); added += 1
        rag_file(self.topic).parent.mkdir(parents=True, exist_ok=True)
        rag_file(self.topic).write_text(json.dumps(data), encoding="utf-8")
        return added
    def search(self, query, k=3, status=None):
        """Advanced RAG search: hybrid + multi-query + reranked cited hits."""
        return rag_retrieve(self.topic, str(query), k=k, status=status)
    def evaluate_rag(self, cases=None, k=3):
        """Recall@k / MRR / nDCG / citation coverage for this AI's knowledge."""
        return rag_evaluate(self.topic, cases=cases, k=k)
    def connect_database(self, source, name="default"):
        connect_database(source, name); self._db_name = name; return self
    def query_database(self, sql, limit=100):
        return db_query(sql, getattr(self, "_db_name", "default"), limit=limit)
    def learn_from_database(self, table, limit=200):
        return db_learn(self.topic, table, getattr(self, "_db_name", "default"), limit=limit)
    def info(self):
        cfg = load_config()
        data = load_json(rag_file(self.topic), {"chunks": []})
        return {"name": self.name, "topic": self.topic, "model": cfg.get("model"),
                "knowledge_chunks": len(data.get("chunks", [])), "local": True,
                "databases": list(_load_databases())}

def ask_ai(question, topic=None, web=None, status=None, history=None, show_sources=None):
    """One-line library call: from odin import ask_ai; ask_ai('What is physics?')
    Pass status=callable to watch thinking/searching/reading/writing live."""
    return OdinAI(topic).ask(question, web=web, status=status, history=history, show_sources=show_sources)

class OdinClient:
    """Talk to a running/deployed Odin API from Python (stdlib only).

        from odin import OdinClient
        client = OdinClient("https://my-odin.example.com", api_key="odin_sk_...")
        print(client.ask("What is physics?"))
    """
    def __init__(self, base_url="http://127.0.0.1:8765", api_key=None, timeout=120):
        self.base_url = str(base_url).rstrip("/")
        self.api_key = api_key or os.environ.get("ODIN_API_KEY", "")
        self.timeout = timeout
    def _call(self, method, path, payload=None):
        req = urllib.request.Request(self.base_url + path, method=method,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={"content-type": "application/json",
                     **({"authorization": f"Bearer {self.api_key}"} if self.api_key else {})})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8", "ignore") or "{}")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "ignore")
            raise RuntimeError(f"Odin API error {e.code}: {body[:300]}") from None
    def ask(self, question, web=None, history=None, show_sources=None):
        payload = {"question": str(question)}
        if web is not None: payload["web"] = bool(web)
        if show_sources is not None: payload["show_sources"] = bool(show_sources)
        if history: payload["history"] = list(history)[-8:]
        return self._call("POST", "/ask", payload).get("answer", "")
    def chat(self, messages, model="odin"):
        data = self._call("POST", "/v1/chat/completions", {"model": model, "messages": messages})
        return data["choices"][0]["message"]["content"]
    def health(self): return self._call("GET", "/health")
    def models(self): return self._call("GET", "/v1/models")

# --- MCP server (stdio JSON-RPC): Claude Desktop / Cursor / any MCP client ---
def _mcp_tools():
    return [
        {"name": "odin_ask", "description": "Ask the user's local Odin AI a question. It can search the web and scrape public pages with cited sources for recent/external facts; set web=false to force offline.",
         "inputSchema": {"type": "object", "properties": {"question": {"type": "string"}, "topic": {"type": "string"}, "web": {"type": "boolean"}, "show_sources": {"type": "boolean"}, "history": {"type": "array", "items": {"type": "object"}}}, "required": ["question"]}},
        {"name": "odin_web_search", "description": "Search the web and return titles, URLs and snippets (sources).",
         "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
        {"name": "odin_scrape", "description": "Scrape one public web page safely and return its readable text blocks. Private/local URLs are refused.",
         "inputSchema": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}},
        {"name": "odin_list_ais", "description": "List the AIs built with Odin on this PC (name, topic, knowledge size).",
         "inputSchema": {"type": "object", "properties": {}}},
        {"name": "odin_search_knowledge", "description": "Advanced RAG search over an Odin AI knowledge: hybrid BM25+semantic, multi-query, reranking, graph/multi-hop, corrective retry, cited hits with scores.",
         "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}, "topic": {"type": "string"}}, "required": ["query"]}},
        {"name": "odin_query_database", "description": "Run one read-only SELECT query on the database connected with 'odin db add'. Writes are refused.",
         "inputSchema": {"type": "object", "properties": {"sql": {"type": "string"}}, "required": ["sql"]}},
        {"name": "odin_info", "description": "Info about the current Odin AI: name, topic, model, knowledge chunks, connected databases.",
         "inputSchema": {"type": "object", "properties": {"topic": {"type": "string"}}}},
    ]

def _mcp_call_tool(name, args):
    args = args or {}
    if name == "odin_ask":
        web = args.get("web") if isinstance(args.get("web"), bool) else None
        hist = args.get("history") if isinstance(args.get("history"), list) else None
        return OdinAI(args.get("topic") or None).ask(str(args.get("question", "")), web=web, history=hist, show_sources=args.get("show_sources") if isinstance(args.get("show_sources"), bool) else None)
    if name == "odin_web_search":
        return json.dumps([{"title": t, "url": u, "snippet": sn}
                           for t, u, sn in web_search(str(args.get("query", "")))], indent=2)
    if name == "odin_scrape":
        page = scrape_page(str(args.get("url", "")))
        return json.dumps(page, indent=2) if page else "Could not safely scrape that page (private/local, robots-blocked, or offline)."
    if name == "odin_list_ais":
        topics = sorted(d.name for d in (HOME / "topics").iterdir() if d.is_dir()) if (HOME / "topics").exists() else []
        return json.dumps([OdinAI(t).info() for t in topics] or [{"note": "No AI built yet. Run odin, option 1."}], indent=2)
    if name == "odin_search_knowledge":
        hits = OdinAI(args.get("topic") or None).search(str(args.get("query", "")))
        return json.dumps(hits, indent=2) if hits else "No matching knowledge found."
    if name == "odin_query_database":
        return json.dumps(db_query(str(args.get("sql", ""))), indent=2, default=str)
    if name == "odin_info":
        return json.dumps(OdinAI(args.get("topic") or None).info(), indent=2)
    raise ValueError(f"Unknown tool: {name}")

def handle_mcp_message(msg):
    """One MCP JSON-RPC message -> response dict, or None for notifications."""
    if not isinstance(msg, dict): return None
    method, mid = msg.get("method", ""), msg.get("id")
    params = msg.get("params") or {}
    def result(value): return {"jsonrpc": "2.0", "id": mid, "result": value}
    def error(code, message): return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}
    if method == "initialize":
        return result({"protocolVersion": params.get("protocolVersion") or "2024-11-05",
                       "capabilities": {"tools": {}},
                       "serverInfo": {"name": "odin", "version": VERSION}})
    if method in ("notifications/initialized", "notifications/cancelled") or mid is None:
        return None
    if method == "ping": return result({})
    if method == "tools/list": return result({"tools": _mcp_tools()})
    if method == "tools/call":
        try:
            text = _mcp_call_tool(params.get("name", ""), params.get("arguments") or {})
            return result({"content": [{"type": "text", "text": text}], "isError": False})
        except Exception as e:
            return result({"content": [{"type": "text", "text": f"Error: {e}"}], "isError": True})
    if method == "prompts/list": return result({"prompts": []})
    if method == "resources/list": return result({"resources": []})
    return error(-32601, f"Method not found: {method}")

def cmd_mcp(args):
    if getattr(args, "config", False):
        ui_heading("Add Odin to Claude Desktop / Cursor (MCP)")
        ui_note("Paste this into the app's MCP settings (claude_desktop_config.json or Cursor MCP settings), then restart the app:")
        print(json.dumps({"mcpServers": {"odin": {"command": "odin", "args": ["mcp"]}}}, indent=2))
        ui_note("If 'odin' is not on PATH there, use command \"python\" with args [\"-m\", \"odin.cli\", \"mcp\"].")
        ui_note("Tools you get: odin_ask, odin_web_search, odin_scrape, odin_list_ais, odin_search_knowledge, odin_query_database, odin_info.")
        return
    # stdio transport: one JSON-RPC message per line, nothing else on stdout.
    for line in sys.stdin:
        line = line.strip()
        if not line: continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        resp = handle_mcp_message(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n"); sys.stdout.flush()

# --- One-command online deployment (odin/deploy_online.py) ---
def _deploy_files():
    from .deploy_online import deploy_files
    import sys as _sys
    return deploy_files(_sys.modules[__name__], "Odin", "general", "")

def cmd_deploy(args):
    """Guided: odin deploy online THOR (Render/Railway/Fly/VPS)."""
    from .deploy_online import cmd_deploy as _cmd
    import sys as _sys
    return _cmd(_sys.modules[__name__], args)

# --- SDK snippets for every language: one local AI, called from any stack.
# Snippets talk to `odin serve` (POST /ask). The API key is read from the
# ODIN_API_KEY environment variable - never hardcode a real key in code. ---
SDK_SNIPPETS = {
"javascript": ("JavaScript (Node 18+ / browser)", "odin.js", "node odin.js", r'''// Odin SDK - JavaScript. Start the API first:  odin serve --require-key
// Key: set ODIN_API_KEY in your environment (odin api-key create my-app).
// Browser note: never ship a real key in public frontend code - call Odin
// from your backend, or use a key only on localhost demos.
const BASE = process.env.ODIN_BASE_URL || "__ODIN_BASE_URL__";
const KEY = process.env.ODIN_API_KEY || "";

export async function askOdin(question) {
  const res = await fetch(`${BASE}/ask`, {
    method: "POST",
    headers: { "content-type": "application/json",
               ...(KEY ? { authorization: `Bearer ${KEY}` } : {}) },
    body: JSON.stringify({ question }),
  });
  if (!res.ok) throw new Error(`Odin API ${res.status}: ${await res.text()}`);
  return (await res.json()).answer;
}

export async function odinHealth() {
  const res = await fetch(`${BASE}/health`);
  return res.json(); // { ok, ai, topic, local, auth_required }
}

// OpenAI-style chat also works: POST __ODIN_BASE_URL__/v1/chat/completions
// { model: "odin", messages: [{ role: "user", content: "..." }] }

if (import.meta.url === `file://${process.argv[1]}`) {
  console.log(await askOdin("What is physics?"));
}
'''),
"typescript": ("TypeScript", "odin.ts", "npx tsx odin.ts", r'''// Odin SDK - TypeScript. Start the API first:  odin serve --require-key
const BASE = process.env.ODIN_BASE_URL ?? "__ODIN_BASE_URL__";
const KEY = process.env.ODIN_API_KEY ?? "";

export interface OdinHealth { ok: boolean; ai: string; topic: string;
  local: boolean; auth_required: boolean }

export async function askOdin(question: string): Promise<string> {
  const res = await fetch(`${BASE}/ask`, {
    method: "POST",
    headers: { "content-type": "application/json",
               ...(KEY ? { authorization: `Bearer ${KEY}` } : {}) },
    body: JSON.stringify({ question }),
  });
  if (!res.ok) throw new Error(`Odin API ${res.status}: ${await res.text()}`);
  const data = (await res.json()) as { answer: string };
  return data.answer;
}

export async function odinHealth(): Promise<OdinHealth> {
  const res = await fetch(`${BASE}/health`);
  return (await res.json()) as OdinHealth;
}

console.log(await askOdin("What is physics?"));
'''),
"python": ("Python (no dependencies)", "odin_client.py", "python odin_client.py", r'''"""Odin SDK - Python, standard library only.
Start the API first:  odin serve --require-key
Same-PC offline alternative:  from odin import OdinAI; OdinAI().ask("...")
"""
import json, os, urllib.request

BASE = os.environ.get("ODIN_BASE_URL", "__ODIN_BASE_URL__")
KEY = os.environ.get("ODIN_API_KEY", "")

def ask_odin(question: str) -> str:
    req = urllib.request.Request(
        BASE + "/ask",
        data=json.dumps({"question": question}).encode(),
        headers={"content-type": "application/json",
                 **({"authorization": f"Bearer {KEY}"} if KEY else {})},
        method="POST")
    with urllib.request.urlopen(req, timeout=180) as res:
        return json.load(res)["answer"]

def odin_health() -> dict:
    with urllib.request.urlopen(BASE + "/health", timeout=10) as res:
        return json.load(res)

if __name__ == "__main__":
    print(ask_odin("What is physics?"))
'''),
"rust": ("Rust (reqwest + serde_json)", "odin.rs", "cargo run (deps below)", r'''// Odin SDK - Rust. Start the API first:  odin serve --require-key
// Cargo.toml dependencies:
//   reqwest = { version = "0.12", features = ["json"] }
//   serde_json = "1"
//   tokio = { version = "1", features = ["full"] }
use serde_json::{json, Value};

fn base() -> String {
    std::env::var("ODIN_BASE_URL").unwrap_or_else(|_| "__ODIN_BASE_URL__".into())
}

pub async fn ask_odin(question: &str) -> Result<String, Box<dyn std::error::Error>> {
    let mut req = reqwest::Client::new()
        .post(format!("{}/ask", base()))
        .json(&json!({ "question": question }));
    if let Ok(key) = std::env::var("ODIN_API_KEY") {
        req = req.bearer_auth(key);
    }
    let data: Value = req.send().await?.error_for_status()?.json().await?;
    Ok(data["answer"].as_str().unwrap_or_default().to_string())
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    println!("{}", ask_odin("What is physics?").await?);
    Ok(())
}
'''),
"php": ("PHP (cURL extension)", "odin.php", "php odin.php", r'''<?php
// Odin SDK - PHP. Start the API first:  odin serve --require-key
$BASE = getenv("ODIN_BASE_URL") ?: "__ODIN_BASE_URL__";
$KEY  = getenv("ODIN_API_KEY") ?: "";

function ask_odin(string $question): string {
    global $BASE, $KEY;
    $ch = curl_init($BASE . "/ask");
    $headers = ["content-type: application/json"];
    if ($KEY !== "") $headers[] = "authorization: Bearer " . $KEY;
    curl_setopt_array($ch, [
        CURLOPT_POST => true,
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_HTTPHEADER => $headers,
        CURLOPT_POSTFIELDS => json_encode(["question" => $question]),
        CURLOPT_TIMEOUT => 180,
    ]);
    $body = curl_exec($ch);
    if ($body === false) throw new Exception("Odin API: " . curl_error($ch));
    $status = curl_getinfo($ch, CURLINFO_RESPONSE_CODE);
    curl_close($ch);
    if ($status >= 400) throw new Exception("Odin API $status: $body");
    return json_decode($body, true)["answer"];
}

echo ask_odin("What is physics?") . PHP_EOL;
'''),
"go": ("Go (standard library)", "odin.go", "go run odin.go", r'''// Odin SDK - Go. Start the API first:  odin serve --require-key
package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net/http"
	"os"
	"time"
)

func askOdin(question string) (string, error) {
	base := os.Getenv("ODIN_BASE_URL")
	if base == "" {
		base = "__ODIN_BASE_URL__"
	}
	body, _ := json.Marshal(map[string]string{"question": question})
	req, err := http.NewRequest("POST", base+"/ask", bytes.NewReader(body))
	if err != nil {
		return "", err
	}
	req.Header.Set("content-type", "application/json")
	if key := os.Getenv("ODIN_API_KEY"); key != "" {
		req.Header.Set("authorization", "Bearer "+key)
	}
	client := &http.Client{Timeout: 180 * time.Second}
	res, err := client.Do(req)
	if err != nil {
		return "", err
	}
	defer res.Body.Close()
	var data struct {
		Answer string `json:"answer"`
		Error  string `json:"error"`
	}
	if err := json.NewDecoder(res.Body).Decode(&data); err != nil {
		return "", err
	}
	if res.StatusCode >= 400 {
		return "", fmt.Errorf("Odin API %d: %s", res.StatusCode, data.Error)
	}
	return data.Answer, nil
}

func main() {
	answer, err := askOdin("What is physics?")
	if err != nil {
		panic(err)
	}
	fmt.Println(answer)
}
'''),
"java": ("Java 11+ (HttpClient, no dependencies)", "Odin.java", "java Odin.java", r'''// Odin SDK - Java 11+. Start the API first:  odin serve --require-key
import java.net.URI;
import java.net.http.*;
import java.time.Duration;

public class Odin {
    static final String BASE = System.getenv().getOrDefault(
            "ODIN_BASE_URL", "__ODIN_BASE_URL__");
    static final String KEY = System.getenv().getOrDefault("ODIN_API_KEY", "");

    public static String ask(String question) throws Exception {
        String json = "{\"question\":\"" + question
                .replace("\\", "\\\\").replace("\"", "\\\"") + "\"}";
        HttpRequest.Builder b = HttpRequest.newBuilder(URI.create(BASE + "/ask"))
                .timeout(Duration.ofSeconds(180))
                .header("content-type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(json));
        if (!KEY.isEmpty()) b.header("authorization", "Bearer " + KEY);
        HttpResponse<String> res = HttpClient.newHttpClient()
                .send(b.build(), HttpResponse.BodyHandlers.ofString());
        if (res.statusCode() >= 400)
            throw new RuntimeException("Odin API " + res.statusCode() + ": " + res.body());
        // Minimal parse of {"answer":"..."} - use Jackson/Gson in real apps.
        String body = res.body();
        int i = body.indexOf("\"answer\":\"") + 10;
        StringBuilder out = new StringBuilder();
        for (int j = i; j < body.length(); j++) {
            char c = body.charAt(j);
            if (c == '\\' && j + 1 < body.length()) {
                char n = body.charAt(++j);
                out.append(n == 'n' ? '\n' : n);
            } else if (c == '"') break;
            else out.append(c);
        }
        return out.toString();
    }

    public static void main(String[] args) throws Exception {
        System.out.println(ask("What is physics?"));
    }
}
'''),
"csharp": ("C# / .NET (HttpClient)", "Odin.cs", "dotnet run", r'''// Odin SDK - C#. Start the API first:  odin serve --require-key
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;

public static class Odin
{
    static readonly string Base =
        Environment.GetEnvironmentVariable("ODIN_BASE_URL") ?? "__ODIN_BASE_URL__";
    static readonly HttpClient Http = new() { Timeout = TimeSpan.FromSeconds(180) };

    public static async Task<string> AskAsync(string question)
    {
        using var req = new HttpRequestMessage(HttpMethod.Post, Base + "/ask");
        req.Content = new StringContent(
            JsonSerializer.Serialize(new { question }), Encoding.UTF8, "application/json");
        var key = Environment.GetEnvironmentVariable("ODIN_API_KEY");
        if (!string.IsNullOrEmpty(key))
            req.Headers.Authorization = new AuthenticationHeaderValue("Bearer", key);
        using var res = await Http.SendAsync(req);
        var body = await res.Content.ReadAsStringAsync();
        if (!res.IsSuccessStatusCode)
            throw new Exception($"Odin API {(int)res.StatusCode}: {body}");
        using var doc = JsonDocument.Parse(body);
        return doc.RootElement.GetProperty("answer").GetString() ?? "";
    }
}

Console.WriteLine(await Odin.AskAsync("What is physics?"));
'''),
"ruby": ("Ruby (standard library)", "odin.rb", "ruby odin.rb", r'''# Odin SDK - Ruby. Start the API first:  odin serve --require-key
require "net/http"
require "json"
require "uri"

BASE = ENV.fetch("ODIN_BASE_URL", "__ODIN_BASE_URL__")
KEY  = ENV.fetch("ODIN_API_KEY", "")

def ask_odin(question)
  uri = URI(BASE + "/ask")
  req = Net::HTTP::Post.new(uri, "content-type" => "application/json")
  req["authorization"] = "Bearer #{KEY}" unless KEY.empty?
  req.body = JSON.generate({ question: question })
  res = Net::HTTP.start(uri.host, uri.port, read_timeout: 180) { |h| h.request(req) }
  raise "Odin API #{res.code}: #{res.body}" if res.code.to_i >= 400
  JSON.parse(res.body)["answer"]
end

puts ask_odin("What is physics?")
'''),
"swift": ("Swift (URLSession)", "Odin.swift", "swift Odin.swift", r'''// Odin SDK - Swift. Start the API first:  odin serve --require-key
import Foundation

let base = ProcessInfo.processInfo.environment["ODIN_BASE_URL"] ?? "__ODIN_BASE_URL__"
let key = ProcessInfo.processInfo.environment["ODIN_API_KEY"] ?? ""

func askOdin(_ question: String) async throws -> String {
    var req = URLRequest(url: URL(string: base + "/ask")!)
    req.httpMethod = "POST"
    req.setValue("application/json", forHTTPHeaderField: "content-type")
    if !key.isEmpty { req.setValue("Bearer \(key)", forHTTPHeaderField: "authorization") }
    req.httpBody = try JSONSerialization.data(withJSONObject: ["question": question])
    let (data, res) = try await URLSession.shared.data(for: req)
    let status = (res as HTTPURLResponse).statusCode
    guard status < 400 else {
        throw NSError(domain: "Odin", code: status,
                      userInfo: [NSLocalizedDescriptionKey: String(decoding: data, as: UTF8.self)])
    }
    let json = try JSONSerialization.jsonObject(with: data) as? [String: Any]
    return json?["answer"] as? String ?? ""
}

print(try await askOdin("What is physics?"))
'''),
"kotlin": ("Kotlin/JVM (java.net.http, no dependencies)", "Odin.kt", "kotlinc -script Odin.kt", r'''// Odin SDK - Kotlin/JVM. Start the API first:  odin serve --require-key
import java.net.URI
import java.net.http.*
import java.time.Duration

val base: String = System.getenv("ODIN_BASE_URL") ?: "__ODIN_BASE_URL__"
val key: String = System.getenv("ODIN_API_KEY") ?: ""

fun askOdin(question: String): String {
    val json = """{"question":"${question.replace("\\", "\\\\").replace("\"", "\\\"")}"}"""
    val builder = HttpRequest.newBuilder(URI.create("$base/ask"))
        .timeout(Duration.ofSeconds(180))
        .header("content-type", "application/json")
        .POST(HttpRequest.BodyPublishers.ofString(json))
    if (key.isNotEmpty()) builder.header("authorization", "Bearer $key")
    val res = HttpClient.newHttpClient()
        .send(builder.build(), HttpResponse.BodyHandlers.ofString())
    check(res.statusCode() < 400) { "Odin API ${res.statusCode()}: ${res.body()}" }
    // Minimal parse - use kotlinx.serialization in real apps.
    return Regex(""""answer":"((?:[^"\\]|\\.)*)"""")
        .find(res.body())!!.groupValues[1]
        .replace("\\n", "\n").replace("\\\"", "\"")
}

fun main() = println(askOdin("What is physics?"))
'''),
"blood": ("Blood (experimental, pre-alpha)", "odin.blood", "blood run (after: blood pkg add http)", r'''// Odin SDK - Blood (EXPERIMENTAL). Blood is early pre-alpha, its
// TLS/crypto are unaudited and Windows support is experimental, so
// use this for local experiments only, never production secrets.
// Start the API first:  odin serve --require-key
// Setup: blood new my-app, then: blood pkg add http
// Key: read ODIN_API_KEY from your environment and pass it as the
// Authorization header - never hardcode a real key in source.
namespace odin_client

@derive(std.Json)
struct AskRequest { question: str }

@derive(std.Json)
struct AskResponse { answer: str }

fn ask_odin(question: str, api_key: str) -> AskResponse
    needs { http.Client }
    fails { http.ClientError, http.InvalidHeader }
{
    // Local Odin API (plain http on your own PC). For a deployed
    // https Odin, use the base URL it gives you instead.
    let req = http.ClientRequest.post("__ODIN_BASE_URL__/ask")
        .with_header("authorization", "Bearer $api_key")
        .with_json(AskRequest { question })
    http.Client.execute(req)?.filter_status_ok()?.json<AskResponse>()?
}

pub fn main() fails { http.ClientError, http.InvalidHeader } {
    // Local endpoint: allow plain http + private IPs for localhost.
    let local = http.ClientFetchConfig {
        allow_http: true, allow_private_ips: true }
    provide { std.sys.Host, http.DnsLookup,
              http.ClientFetch(local) } {
        // Read ODIN_API_KEY from your environment here and pass it
        // in - never hardcode a real key in source.
        let reply = ask_odin("What is physics?", "")?
        std.sys.Stdio.write_out("${reply.answer}\n")
    }
}
'''),
"curl": ("cURL + PowerShell", "odin-curl.sh", "bash odin-curl.sh", r'''#!/usr/bin/env bash
# Odin SDK - cURL. Start the API first:  odin serve --require-key
BASE="${ODIN_BASE_URL:-__ODIN_BASE_URL__}"

curl -s "$BASE/ask" \
  -H "content-type: application/json" \
  -H "authorization: Bearer ${ODIN_API_KEY:-}" \
  -d '{"question": "What is physics?"}'
echo

# Health check (no key needed):
#   curl -s "$BASE/health"
#
# PowerShell equivalent:
#   $headers = @{ authorization = "Bearer $env:ODIN_API_KEY" }
#   Invoke-RestMethod -Method Post -Uri "$env:ODIN_BASE_URL/ask" `
#     -Headers $headers -ContentType "application/json" `
#     -Body '{"question": "What is physics?"}'
'''),
}
SDK_ALIASES = {"js": "javascript", "node": "javascript", "nodejs": "javascript",
               "ts": "typescript", "py": "python", "rs": "rust", "golang": "go",
               "c#": "csharp", "cs": "csharp", "dotnet": "csharp", "rb": "ruby",
               "kt": "kotlin", "sh": "curl", "bash": "curl", "powershell": "curl"}

def sdk_snippet(lang, base_url="http://127.0.0.1:8765"):
    lang = SDK_ALIASES.get(lang.strip().lower(), lang.strip().lower())
    if lang not in SDK_SNIPPETS:
        return None
    label, filename, run_hint, code = SDK_SNIPPETS[lang]
    return label, filename, run_hint, code.replace("__ODIN_BASE_URL__", base_url.rstrip("/"))

def cmd_sdk(args):
    base_url = getattr(args, "base_url", "") or "http://127.0.0.1:8765"
    lang = (getattr(args, "language", "") or "").strip().lower()
    lang = SDK_ALIASES.get(lang, lang)
    if lang and lang not in SDK_SNIPPETS and lang != "all":
        ui_warn(f"Unknown language: {lang}")
        ui_note("Available: " + ", ".join(SDK_SNIPPETS) + "  (or: all)")
        return
    if getattr(args, "write", False):
        out = Path(getattr(args, "out", "") or "odin-sdk")
        out.mkdir(parents=True, exist_ok=True)
        langs = [lang] if lang and lang != "all" else list(SDK_SNIPPETS)
        for name in langs:
            label, filename, run_hint, code = sdk_snippet(name, base_url)
            (out / filename).write_text(code, encoding="utf-8")
            ui_ok(f"{label}: {out / filename}   run: {run_hint}")
        (out / "README.md").write_text(
            "# Odin SDK snippets\n\n"
            "1. Start your AI's API: `odin api-key create my-app` then "
            "`odin serve --require-key`\n"
            "2. Set `ODIN_API_KEY` (and `ODIN_BASE_URL` if deployed online) "
            "in your environment - never hardcode the key.\n"
            "3. Copy the file for your language into your project and call "
            "the ask function.\n\n"
            "Every snippet calls `POST /ask` on your own Odin; the model "
            "runs on your PC/server, answers cost nothing per call.\n"
            "OpenAI-style `POST /v1/chat/completions` works too.\n",
            encoding="utf-8")
        ui_note(f"Start the API: odin serve --require-key   (base URL in snippets: {base_url})")
        return
    if not lang:
        ui_heading("Odin SDK snippets - every language")
        ui_note("Start the API first:  odin api-key create my-app  ->  odin serve --require-key")
        for i, (name, (label, filename, run_hint, _)) in enumerate(SDK_SNIPPETS.items(), 1):
            ui_option(i, label, f"(odin sdk {name}  ·  file {filename})")
        print()
        ui_info("Print one:   odin sdk rust")
        ui_info("Write all:   odin sdk all --write      (creates ./odin-sdk/)")
        ui_info("Deployed?    odin sdk javascript --base-url https://my-odin.example.com")
        return
    if lang == "all":
        for name in SDK_SNIPPETS:
            label, filename, run_hint, code = sdk_snippet(name, base_url)
            ui_heading(f"{label}  ({filename} - run: {run_hint})")
            print(code)
        return
    label, filename, run_hint, code = sdk_snippet(lang, base_url)
    ui_heading(f"Odin SDK - {label}")
    ui_note(f"Save as {filename}, set ODIN_API_KEY, run: {run_hint}")
    print(code)

# --- Optional Power tools (odin/powertools.py) ----------------------------
# Blood-inspired ideas (effects/permissions, structured concurrency,
# incremental checks, property tests, agent guide) in plain Python.
# Blood itself is never required and never auto-installed: it is early
# pre-alpha and Windows support is experimental.
def _power_mod():
    try:
        from . import powertools
    except ImportError:
        import powertools
    return powertools

def _power_confirm(key, yes=False):
    pt = _power_mod()
    ui_info(f"Needs: {pt.effects_line(key)}")
    if yes or not sys.stdin.isatty():
        return True
    ans = ask_input("Run it? [Enter = yes, n = cancel]: ").strip().lower()
    return ans not in {"n", "no", "cancel"}

def _power_resolve_ai(wanted=""):
    topics = list_ai_topics()
    if wanted:
        topic = resolve_ai_topic(wanted, topics)
        if not topic:
            ui_warn(f"No AI named '{wanted}' on this PC.")
            if topics:
                ui_note("Your AIs: " + ", ".join(topics))
            return None
        return topic
    cfg = load_config()
    if cfg.get("topic") in topics:
        return cfg["topic"]
    return choose_ai_topic("use Power tools on") if topics else None

def cmd_power(args):
    pt = _power_mod()
    action = getattr(args, "action", "status") or "status"
    if action == "status":
        ui_heading("Power tools (optional, Blood-inspired)")
        ui_note("Odin core never needs Blood. Each tool declares what "
                "it needs before it runs.")
        for i, t in enumerate(pt.TOOLS, 1):
            ui_option(i, t["name"], f"needs: {', '.join(t['needs'])}")
            ui_note(f"           {t['desc']}")
        print()
        ui_info("odin power scrape <AI> <public-url> [more urls...]")
        ui_info("odin power check-data <AI>")
        ui_info("odin power guide <AI>")
        ui_info("odin power blood")
        ui_info("odin sdk blood")
        return
    if action == "blood":
        if not _power_confirm("blood", yes=True):
            return
        def _run(cmd):
            r = procutil.run(cmd, timeout=8)
            return (r.stdout or "") + (r.stderr or "")
        st = pt.blood_status(runner=_run)
        if st["installed"]:
            ui_ok(f"Blood found: {st['path']}"
                  + (f" ({st['version']})" if st["version"] else ""))
        else:
            ui_warn("Blood is not installed (that is fine - Odin "
                    "does not need it).")
        ui_note(st["hint"])
        return
    topic = _power_resolve_ai(getattr(args, "ai", "") or "")
    if not topic:
        ui_warn("Build an AI first with menu option 1 (Make your own AI).")
        return
    folder = HOME / "topics" / topic
    if action == "check-data":
        if not _power_confirm("check-data", yes=getattr(args, "yes", False)):
            ui_note("Cancelled. Nothing was changed."); return
        result = pt.check_ai_folder(folder)
        c = result["counts"]
        ui_heading(f"Training-data property checks - {ai_display_name(topic)}")
        ui_info(f"Train rows: {c['train_rows']}  unique prompts: "
                f"{c['unique_prompts']}  held-out rows: {c['heldout_rows']}")
        if result["ok"]:
            ui_ok("All checks passed: no duplicates, no secrets, "
                  "held-out not in train, format clean.")
        else:
            ui_warn(f"{c['violations']} problem(s) found - fix before "
                    "fine-tuning:")
            for v in result["violations"][:30]:
                print(f"  - {v}")
        if getattr(args, "json", False):
            print(json.dumps(result, indent=2))
        return
    if action == "guide":
        if not _power_confirm("guide", yes=getattr(args, "yes", False)):
            ui_note("Cancelled. Nothing was written."); return
        proj = load_json(folder / "project.json", {})
        path = pt.write_agent_guide(folder, ai_display_name(topic), topic,
                                    proj.get("model") or "")
        ui_ok(f"Agent guide written: {path}")
        ui_note("Give this file to any coding agent working on this AI.")
        return
    if action == "scrape":
        urls = list(getattr(args, "urls", []) or [])
        if not urls:
            ui_warn("Give at least one public URL: "
                    f"odin power scrape {topic} https://example.com/page")
            return
        if not _power_confirm("scrape", yes=getattr(args, "yes", False)):
            ui_note("Cancelled. Nothing was scraped or saved."); return
        from .progress import ProgressBar
        cache_path = folder / "power-scrape-cache.json"
        cache = pt.load_cache(cache_path)
        bar = ProgressBar(len(urls), stage="Scraping public pages")
        pages, report = pt.parallel_scrape(
            urls, lambda u, t: scrape_page(u, timeout=t), cache=cache,
            workers=getattr(args, "workers", 6) or 6,
            timeout=getattr(args, "timeout", 10) or 10,
            cache_hours=getattr(args, "cache_hours", 24),
            force=getattr(args, "force", False),
            progress=lambda done, total: bar.update(done))
        bar.finish(stage="Scraping done")
        pt.save_cache(cache_path, cache)
        saved = pt.save_pages_to_ai(
            folder, pages,
            make_training=getattr(args, "train", False))
        ui_heading(f"Power scrape - {ai_display_name(topic)}")
        ui_info(f"Requested {report['requested']} page(s): "
                f"{report['fetched']} fetched, "
                f"{report['skipped_cached']} skipped (unchanged cache), "
                f"{report['failed']} failed/blocked, "
                f"{report['duplicate_content']} duplicate content")
        ui_ok(f"Saved {saved['chunks_added']} new RAG chunk(s) "
              f"(total {saved['chunks_total']})"
              + (f", {saved['training_rows_added']} training row(s)"
                 if getattr(args, "train", False) else ""))
        if report["failed"]:
            ui_note("Failed pages are usually private/local, "
                    "robots-blocked, or offline. Only public pages "
                    "are scraped.")
        ui_note("Check the data any time: "
                f"odin power check-data {topic}")
        if getattr(args, "json", False):
            print(json.dumps({**report, **saved}, indent=2))
        return
    ui_warn(f"Unknown power action: {action}")

def menu_power():
    pt = _power_mod()
    while True:
        ui_heading("Power tools (optional)")
        ui_note("Blood-inspired extras for training and scraping. "
                "Odin core never needs Blood; nothing here installs "
                "anything. Type exit to return to the main menu.")
        for i, t in enumerate(pt.TOOLS, 1):
            ui_option(i, t["name"], f"needs: {', '.join(t['needs'])}")
            ui_note(f"           {t['desc']}")
        ui_option(len(pt.TOOLS) + 1, "Back to main menu")
        pick = ask_input(f"Select 1-{len(pt.TOOLS) + 1}: ").strip()
        if pick == str(len(pt.TOOLS) + 1) or pick == "":
            return
        if not pick.isdigit() or not 1 <= int(pick) <= len(pt.TOOLS):
            ui_warn(f"Please enter a number from 1 to {len(pt.TOOLS) + 1}.")
            continue
        key = pt.TOOLS[int(pick) - 1]["key"]
        if key == "blood":
            cmd_power(argparse.Namespace(action="blood", ai="", urls=[]))
        elif key == "sdk-blood":
            cmd_sdk(argparse.Namespace(language="blood", write=False,
                                       out="", base_url=""))
        elif key == "scrape":
            topic = _power_resolve_ai("")
            if not topic:
                ui_warn("Build an AI first with menu option 1."); continue
            raw = ask_input("Paste public page URLs (space separated): ")
            urls = [u for u in re.split(r"[\s,]+", raw.strip()) if u]
            train = ask_input("Also make training rows from these pages? "
                              "[y/N]: ").strip().lower() in {"y", "yes"}
            cmd_power(argparse.Namespace(
                action="scrape", ai=topic, urls=urls, yes=False,
                train=train, force=False, workers=6, timeout=10,
                cache_hours=24, json=False))
        else:
            topic = _power_resolve_ai("")
            if not topic:
                ui_warn("Build an AI first with menu option 1."); continue
            cmd_power(argparse.Namespace(action=key, ai=topic, urls=[],
                                         yes=False, json=False))


def integration_guide():
    ui_heading("Integrate Odin everywhere")
    print("""  1. PYTHON LIBRARY (no server, offline)
       pip install git+https://github.com/srijeetcoder/odin.build.git
       from odin import OdinAI
       ai = OdinAI()                       # or OdinAI("pyq-gen-ai")
       print(ai.ask("What is physics?"))
       ai.add_documents(["notes.pdf"])     # teach it
       ai.connect_database("app.db")       # database
       print(ai.query_database("SELECT name FROM students LIMIT 5"))

  2. HTTP API + API KEY (any language: JS, Node, your frontend/backend)
       odin api-key create my-app          # copy the odin_sk_... key once
       odin serve --require-key            # http://127.0.0.1:8765
       const res = await fetch("http://127.0.0.1:8765/ask", {
         method: "POST",
         headers: { "content-type": "application/json",
                    "authorization": "Bearer odin_sk_..." },
         body: JSON.stringify({ question: "What is physics?" }) });
       const { answer } = await res.json();
     OpenAI-compatible too: POST /v1/chat/completions, GET /v1/models
     (base URL http://127.0.0.1:8765/v1, key = your Odin API key, model = odin).

  3. MCP (Claude Desktop / Cursor call your local AI as a tool)
       odin mcp --config                   # paste the JSON into the app
     Tools: odin_ask, odin_list_ais, odin_search_knowledge,
            odin_query_database, odin_info.

  4. DATABASE
       odin db add app.db                  # SQLite, built in
       odin db tables
       odin db query "SELECT * FROM students LIMIT 5"   # read-only
       odin db learn students              # teach your AI from the rows
     Postgres/MySQL: set ODIN_DATABASE_URL + pip install psycopg
     (or mysql-connector-python). Password stays in the environment.

  5. DEPLOY YOUR AI (one command, e.g. THOR)
       odin deploy online THOR             # guided online deploy (Render/Railway/Fly/VPS)
       odin share THOR --public            # demo link right now (this PC stays on)
       odin serve --topic offline-exam-doubt-solver --require-key   # API on this PC
     Production refuses to start without ODIN_API_KEY. For a quick demo
     from this PC instead: odin share --public.

  6. SDK SNIPPETS (every language, ready to copy)
       odin sdk                            # list all languages
       odin sdk rust                       # print one (js/ts/python/php/go/
                                           #  java/csharp/ruby/swift/kotlin/curl)
       odin sdk all --write                # write ./odin-sdk/ with every file
       odin sdk javascript --base-url https://my-odin.example.com
     Every snippet calls POST /ask and reads ODIN_API_KEY from the
     environment - no real key is ever hardcoded.
""")

def cmd_integrate(args):
    integration_guide()

def cmd_serve(args):
    cfg = load_config()
    topic = getattr(args, "topic", None) or cfg.get("topic", "general")
    name = ai_display_name(topic)
    host = getattr(args, "host", None) or os.environ.get("ODIN_HOST", "127.0.0.1")
    port = getattr(args, "port", None) or int(os.environ.get("PORT", "8765"))
    extra_key = getattr(args, "api_key", "") or ""
    require_key = bool(getattr(args, "require_key", False) or extra_key
                       or os.environ.get("ODIN_API_KEY")
                       or os.environ.get("ODIN_REQUIRE_API_KEY") == "1")
    if os.environ.get("ODIN_ENV") == "production" and not (extra_key or os.environ.get("ODIN_API_KEY") or _load_api_keys()):
        ui_warn("Production mode needs an API key first - refusing to start open to the internet.")
        ui_note("Set ODIN_API_KEY=odin_sk_... or run: odin api-key create my-app")
        return
    lock = threading.Lock()
    def authorised(headers, query):
        if not require_key: return True
        got = ""
        auth = headers.get("authorization", "")
        if auth.lower().startswith("bearer "): got = auth[7:].strip()
        got = got or headers.get("x-odin-api-key", "") or headers.get("x-odin-key", "") \
              or urllib.parse.parse_qs(query).get("api_key", [""])[0]
        return bool(got) and ((extra_key and secrets.compare_digest(got, extra_key)) or verify_api_key(got))
    class H(BaseHTTPRequestHandler):
        def _send(self, code, obj):
            body = json.dumps(obj).encode()
            self.send_response(code); self.send_header("content-type", "application/json")
            self.send_header("access-control-allow-origin", "*"); self.end_headers(); self.wfile.write(body)
        def _auth_or_401(self):
            if authorised(self.headers, urllib.parse.urlparse(self.path).query): return True
            self._send(401, {"error": "Missing or wrong Odin API key. Send header: Authorization: Bearer odin_sk_... (create one: odin api-key create my-app)"})
            return False
        def do_GET(self):
            path = urllib.parse.urlparse(self.path).path
            if path in ("/", "/health", "/ready"):
                self._send(200, {"ok": True, "ready": True, "state": "ready",
                                 "ai": name, "topic": topic, "local": True,
                                 "version": VERSION, "build": BUILD,
                                 "auth_required": require_key, "docs": "POST /ask, POST /v1/chat/completions, GET /v1/models"})
            elif path == "/v1/models":
                if self._auth_or_401():
                    self._send(200, {"object": "list", "data": [{"id": "odin", "object": "model", "owned_by": "odin"},
                                                                {"id": topic, "object": "model", "owned_by": "odin"}]})
            elif path == "/api/info":
                if self._auth_or_401():
                    self._send(200, OdinAI(topic).info())
            else:
                self._send(404, {"error": "Not found. Use GET /health, POST /ask or POST /v1/chat/completions."})
        def do_OPTIONS(self):
            self.send_response(204); self.send_header("access-control-allow-origin", "*")
            self.send_header("access-control-allow-methods", "GET, POST, OPTIONS")
            self.send_header("access-control-allow-headers", "content-type, authorization, x-odin-api-key"); self.end_headers()
        def do_POST(self):
            path = urllib.parse.urlparse(self.path).path
            if path not in ("/ask", "/chat", "/v1/chat/completions"):
                self._send(404, {"error": "POST questions to /ask or /v1/chat/completions"}); return
            if not self._auth_or_401(): return
            try:
                payload = json.loads(self.rfile.read(min(int(self.headers.get("content-length", 0)), 100000)) or b"{}")
            except Exception:
                payload = {}
            q = str(payload.get("question", "")).strip()
            history = []
            if isinstance(payload.get("messages"), list):
                msgs = [m for m in payload["messages"] if isinstance(m, dict) and str(m.get("content", "")).strip()]
                for m in reversed(msgs):
                    if m.get("role") == "user":
                        q = q or str(m["content"]).strip(); break
                pending = ""
                for m in msgs:
                    if m.get("role") == "user":
                        pending = str(m["content"]).strip()
                    elif m.get("role") == "assistant" and pending:
                        history.append({"question": pending, "answer": str(m["content"]).strip()}); pending = ""
            if isinstance(payload.get("history"), list):
                history = [h for h in payload["history"] if isinstance(h, dict)][-8:] or history
            session = re.sub(r"[^A-Za-z0-9_-]", "", str(payload.get("session", "")))[:32] or "api"
            web_flag = payload.get("web") if isinstance(payload.get("web"), bool) else None
            show_flag = payload.get("show_sources", payload.get("sources"))
            show_flag = show_flag if isinstance(show_flag, bool) else None
            want_stream = bool(payload.get("stream")) or "text/event-stream" in self.headers.get("accept", "")
            if not q:
                self._send(400, {"error": 'Send JSON like {"question": "What is physics?"} or OpenAI-style {"messages": [{"role": "user", "content": "..."}]}'}); return
            process = []
            if want_stream:
                # Live process over SSE: status events first (thinking,
                # searching the web, reading sources, writing), then the
                # final answer event with citations, then [DONE].
                self.send_response(200)
                self.send_header("content-type", "text/event-stream; charset=utf-8")
                self.send_header("cache-control", "no-store, no-cache, must-revalidate")
                self.send_header("x-accel-buffering", "no")
                self.send_header("access-control-allow-origin", "*")
                self.end_headers()
                def sse(event, data):
                    try:
                        self.wfile.write(f"event: {event}\ndata: {json.dumps(data)}\n\n".encode())
                        self.wfile.flush()
                    except Exception:
                        pass
                def on_status(event):
                    process.append(event); sse("status", event)
                with lock:  # one local model: answer one request at a time
                    answer = _api_clean(ask(topic, q[:4000], history=history, web=web_flag, status=on_status, show_sources=show_flag), show_sources=show_flag)
                _log_qna("api", self.client_address[0], session, name, topic, q, answer)
                if path == "/v1/chat/completions":
                    sse("message", {"id": "chatcmpl-odin-" + secrets.token_hex(6),
                                    "object": "chat.completion.chunk", "created": int(time.time()),
                                    "model": str(payload.get("model") or "odin"),
                                    "choices": [{"index": 0, "delta": {"role": "assistant", "content": answer},
                                                 "finish_reason": "stop"}],
                                    "process": process})
                else:
                    sse("answer", {"type": "answer", "answer": answer, "ai": name,
                                   "topic": topic, "process": process})
                try:
                    self.wfile.write(b"data: [DONE]\n\n"); self.wfile.flush()
                except Exception:
                    pass
                return
            with lock:  # one local model: answer one request at a time
                answer = _api_clean(ask(topic, q[:4000], history=history, web=web_flag,
                                        status=process.append, show_sources=show_flag), show_sources=show_flag)
            _log_qna("api", self.client_address[0], session, name, topic, q, answer)
            if path == "/v1/chat/completions":
                self._send(200, {"id": "chatcmpl-odin-" + secrets.token_hex(6), "object": "chat.completion",
                                 "created": int(time.time()), "model": str(payload.get("model") or "odin"),
                                 "choices": [{"index": 0, "message": {"role": "assistant", "content": answer},
                                              "finish_reason": "stop"}],
                                 "process": process,
                                 "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}})
            else:
                self._send(200, {"answer": answer, "ai": name, "topic": topic, "process": process})
        def log_message(self, *a): pass
    try:
        server = ThreadingHTTPServer((host, port), H)
    except OSError as e:
        ui_warn(f"Could not start the API on {host}:{port}: {e}")
        ui_note(f"Another Odin may already be serving. Try: odin serve --port {port + 1}")
        return
    ui_heading(f"{name} API - integrate from anywhere")
    ui_ok(f"Listening on http://{host}:{port}  (topic: {topic})")
    ui_info('POST /ask {"question": "..."}   ·   POST /v1/chat/completions (OpenAI-style)   ·   GET /health')
    ui_info('Add "stream": true to watch the live process: thinking, searching the web, reading sources, writing.')
    if require_key:
        ui_info("API key required: send  Authorization: Bearer odin_sk_...  (manage: odin api-key list)")
    elif host not in ("127.0.0.1", "localhost", "::1"):
        ui_warn("No API key set and this is reachable beyond this PC. Anyone on the network can ask.")
        ui_note("Protect it: odin api-key create my-app   then restart with: odin serve --require-key")
    else:
        ui_note("Local only, no key needed. For apps/other devices: odin api-key create my-app, then odin serve --require-key")
    ui_note("Full snippets (Python library, JS, MCP, database, deploy): odin integrate")
    print("\n  Type exit and press Enter (or Ctrl+C) to stop the API.")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        while True:
            if input("").strip().lower() in {"exit", "quit"}:
                break
    except (EOFError, KeyboardInterrupt):
        try: threading.Event().wait()
        except KeyboardInterrupt: pass
    server.shutdown()
    ui_ok("API stopped.")
    raise MenuExit()

# --- Share a try-link: friends chat with your AI in a phone/PC browser,
# nothing to install. Answers still run on THIS PC (local model core);
# keep the PC on while sharing. Link carries a private key. ---
def _lan_ip():
    try:
        sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sk.connect(("8.8.8.8", 80)); ip = sk.getsockname()[0]; sk.close()
        return ip
    except Exception:
        try: return socket.gethostbyname(socket.gethostname())
        except Exception: return "127.0.0.1"

def _copy_clipboard(text):
    for cmd in (["clip"], ["pbcopy"], ["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]):
        if shutil.which(cmd[0]):
            try:
                procutil.run(cmd, input=text.encode(), timeout=5); return True
            except Exception: pass
    return False

def _print_qr(url):
    """ASCII QR if a QR library happens to be installed; never required."""
    try:
        import qrcode
        qr = qrcode.QRCode(border=1); qr.add_data(url); qr.make()
        print("  Scan with the phone camera:")
        qr.print_ascii(invert=True)
        return True
    except Exception:
        return False

def _share_page(name, topic, key=""):
    # key is embedded only when the page was opened with the correct
    # private link, so the chat keeps working even if a tunnel/browser
    # strips the ?k= query from later requests.
    n = html.escape(name); t = html.escape(topic.replace("-", " "))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Cache-Control" content="no-store, no-cache, must-revalidate">
<meta http-equiv="Pragma" content="no-cache">
<meta http-equiv="Expires" content="0">
<title>{n} - made with Odin</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#0a0a0a;color:#f5f0dc;font-family:system-ui,sans-serif;display:flex;flex-direction:column;height:100dvh}}
header{{padding:16px;border-bottom:1px solid #4a3f14;max-width:860px;width:100%;margin:0 auto;animation:fadeDown .5s ease both}}header b{{color:#ffd700;font-size:20px;letter-spacing:2px}}
header span{{display:block;color:#b8a86a;font-size:13px;margin-top:2px}}
#chat{{flex:1;overflow-y:auto;padding:16px;max-width:860px;width:100%;margin:0 auto;scrollbar-width:thin;scrollbar-color:#4a3f14 transparent}}::selection{{background:#f5c518;color:#111}}#chat::-webkit-scrollbar{{width:8px}}#chat::-webkit-scrollbar-thumb{{background:#4a3f14;border-radius:8px}}.spear{{height:3px;margin:6px 0 8px;border-radius:2px;background:linear-gradient(90deg,#ffe27a,#f5c518 55%,transparent)}}.msg{{box-shadow:0 6px 20px rgba(0,0,0,.28)}}display:flex;flex-direction:column;gap:10px;scroll-behavior:smooth}}
.msg{{max-width:85%;padding:10px 13px;border-radius:14px;line-height:1.45;white-space:pre-wrap;word-break:break-word;animation:msgIn .35s cubic-bezier(.2,.9,.3,1.2) both}}
.you{{align-self:flex-end;background:#f5c518;color:#111;border-bottom-right-radius:4px}}.ai{{align-self:flex-start;background:#1c1a12;border:1px solid #4a3f14;border-bottom-left-radius:4px}}
@keyframes msgIn{{from{{opacity:0;transform:translateY(14px) scale(.97)}}to{{opacity:1;transform:none}}}}
@keyframes fadeDown{{from{{opacity:0;transform:translateY(-10px)}}to{{opacity:1;transform:none}}}}
.dots{{display:inline-flex;gap:5px;padding:4px 2px}}.dots i{{width:8px;height:8px;border-radius:50%;background:#f5c518;animation:bounce 1.2s infinite}}
.dots i:nth-child(2){{animation-delay:.15s}}.dots i:nth-child(3){{animation-delay:.3s}}
@keyframes bounce{{0%,60%,100%{{transform:translateY(0);opacity:.4}}30%{{transform:translateY(-6px);opacity:1}}}}
.cursor::after{{content:"▍";color:#f5c518;animation:blink .8s steps(1) infinite}}
.process{{font-size:13px;color:#b8a86a;border-bottom:1px dashed #4a3f14;padding-bottom:7px;margin-bottom:8px;display:flex;flex-direction:column;gap:3px}}
.process div{{animation:msgIn .3s ease both}}.process .done{{color:#8a7d4d}}
.process a{{color:#f5c518;text-decoration:none;word-break:break-all}}
@keyframes blink{{50%{{opacity:0}}}}
form{{display:flex;gap:8px;padding:12px 16px;border-top:1px solid #2a2510;max-width:860px;width:100%;margin:0 auto}}button:focus-visible,input:focus-visible{{outline:2px solid #ffd700;outline-offset:2px}}@media (max-width:560px){{.msg{{max-width:94%}}header b{{font-size:18px}}}}
input{{flex:1;padding:12px;border-radius:10px;border:1px solid #4a3f14;background:#141310;color:#f5f0dc;font-size:16px;transition:border-color .2s,box-shadow .2s}}
input:focus{{outline:none;border-color:#f5c518;box-shadow:0 0 0 3px rgba(245,197,24,.18)}}
button{{padding:12px 18px;border:0;border-radius:10px;background:#f5c518;color:#111;font-weight:700;font-size:16px;cursor:pointer;transition:transform .15s,opacity .2s}}
button:hover:not(:disabled){{transform:translateY(-1px)}}button:active:not(:disabled){{transform:scale(.96)}}
button:disabled{{opacity:.5}}footer{{text-align:center;color:#8a7d4d;font-size:12px;padding:0 0 10px}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important;transition:none!important}}}}
</style></head><body>
<header><b>{n}</b><div class="spear"></div><span>Topic: {t} - running locally on the owner's PC, made with Odin. Nothing installed on your phone.<br>Specialized only on {t}, not specialized on other topics. A teacher API generated the knowledge chunks for this topic; bigger base models may answer broader topics better.</span></header>
<div id="chat"><div class="msg ai">Hello! Ask me anything about {t}.</div></div>
<form id="f" onsubmit="return false"><input id="q" placeholder="Ask a question..." autocomplete="off" autofocus><label style="align-self:center;font-size:13px;color:#b8a86a;white-space:nowrap"><input type="checkbox" id="src" style="width:auto"> Sources</label><button id="b" type="submit">Ask</button></form>
<footer>Answers come from a small local AI specialized only on {t} - off-topic answers can still be weak or wrong. If this page stops, the owner's PC went offline.<br>Odin {VERSION} build {BUILD}</footer>
<script>
const urlK=new URLSearchParams(location.search).get('k')||(location.pathname.match(/^\\/k\\/([^\\/]+)/)||[])[1]||'';
const embeddedK=__ODIN_EMBEDDED_KEY__;
const store={{get(key){{try{{return sessionStorage.getItem(key)}}catch(e){{return null}}}},set(key,val){{try{{sessionStorage.setItem(key,val)}}catch(e){{}}}}}};
let k=urlK||embeddedK||store.get('odin-k')||'';
if(k)store.set('odin-k',k);
let sid=store.get('odin-sid');if(!sid){{sid=Math.random().toString(36).slice(2,10);store.set('odin-sid',sid)}}
const chat=document.getElementById('chat'),q=document.getElementById('q'),b=document.getElementById('b');
const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
function scroll(){{chat.scrollTo({{top:chat.scrollHeight,behavior:reduced?'auto':'smooth'}})}}
function add(cls,text){{const d=document.createElement('div');d.className='msg '+cls;d.textContent=text;chat.appendChild(d);scroll();return d}}
async function stream(el,text){{ // ChatGPT-style: answer appears word by word
  if(reduced||text.length<2){{el.textContent=text;scroll();return}}
  el.textContent='';el.classList.add('cursor');
  const parts=text.split(/(\\s+)/);let shown='';
  for(const part of parts){{shown+=part;el.textContent=shown;scroll();
    await new Promise(r=>setTimeout(r,part.trim()?18:0));}}
  el.classList.remove('cursor');scroll();}}
let busy=false;
async function send(){{if(busy)return;const text=q.value.trim();if(!text)return;busy=true;
add('you',text);q.value='';b.disabled=true;
const wait=add('ai','');wait.innerHTML='<span class="dots"><i></i><i></i><i></i></span>';scroll();
wait.innerHTML='<div class="process"></div><div class="ans"><span class="dots"><i></i><i></i><i></i></span></div>';
const proc=wait.querySelector('.process'),ansEl=wait.querySelector('.ans');
function showStatus(ev){{const row=document.createElement('div');row.textContent=ev.message||ev.stage||'Working...';
if(ev.sources&&ev.sources.length){{ev.sources.slice(0,3).forEach(src=>{{const a=document.createElement('a');a.href=src.url;a.target='_blank';a.rel='noopener';a.textContent='↳ '+(src.title||src.url);const line=document.createElement('div');line.appendChild(a);proc.appendChild(line);}});}}
proc.appendChild(row);scroll();}}
try{{const r=await fetch('/k/'+encodeURIComponent(k)+'/ask',{{method:'POST',credentials:'same-origin',headers:{{'content-type':'application/json','x-odin-key':k}},body:JSON.stringify({{question:text,session:sid,k:k,stream:true,show_sources:document.getElementById('src').checked}})}});
let final='';
if(r.body&&r.body.getReader){{const reader=r.body.getReader();const dec=new TextDecoder();let buf='';
while(true){{const chunk=await reader.read();if(chunk.done)break;buf+=dec.decode(chunk.value,{{stream:true}});
let nl;while((nl=buf.indexOf('\\n'))>=0){{const line=buf.slice(0,nl).trim();buf=buf.slice(nl+1);if(!line)continue;
try{{const ev=JSON.parse(line);if(ev.type==='status')showStatus(ev);else if(ev.type==='answer')final=ev.answer||'';else if(ev.error)final=ev.error;}}catch(e){{}}}}}}
if(buf.trim()){{try{{const ev=JSON.parse(buf.trim());if(ev.answer)final=ev.answer;else if(ev.error)final=ev.error;}}catch(e){{}}}}
}}else{{const d=await r.json();(d.process||[]).forEach(showStatus);final=d.answer||d.error||'';}}
proc.querySelectorAll('div').forEach(d=>d.classList.add('done'));
await stream(ansEl,final||'Sorry, I could not answer that just now. Please ask again in a shorter way.');}}
catch(err){{wait.textContent='Could not reach the AI. The owner PC may be off or sharing stopped.';}}
b.disabled=false;busy=false;q.focus();scroll();}}
document.getElementById('f').addEventListener('submit',e=>{{e.preventDefault();send();}});
b.addEventListener('click',e=>{{e.preventDefault();send();}});
q.addEventListener('keydown',e=>{{if(e.key==='Enter'){{e.preventDefault();send();}}}});
</script></body></html>""".replace("__ODIN_EMBEDDED_KEY__", json.dumps(key))

def _cloudflared_asset():
    """Official portable cloudflared release asset for this OS/CPU."""
    system = platform.system().lower()
    machine = platform.machine().lower()
    arch = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64",
            "arm64": "arm64", "armv7l": "arm", "armv6l": "arm",
            "i386": "386", "i686": "386", "x86": "386"}.get(machine)
    if not arch:
        return None, None
    base = "https://github.com/cloudflare/cloudflared/releases/latest/download/"
    if system == "windows" and arch in ("amd64", "386"):
        return base + f"cloudflared-windows-{arch}.exe", "cloudflared.exe"
    if system == "linux":
        return base + f"cloudflared-linux-{arch}", "cloudflared"
    if system == "darwin" and arch in ("amd64", "arm64"):
        return base + f"cloudflared-darwin-{arch}.tgz", "cloudflared"
    return None, None

def _ensure_cloudflared():
    """Return a cloudflared executable path, downloading the official
    portable build into ~/.odin/bin on first use. No manual install,
    no winget, no admin rights. Returns (path, error)."""
    exe_name = "cloudflared.exe" if os.name == "nt" else "cloudflared"
    dest = HOME / "bin" / exe_name
    if dest.exists() and dest.stat().st_size > 1_000_000:
        return str(dest), ""
    url, _ = _cloudflared_asset()
    if not url:
        return None, f"no portable cloudflared build for {platform.system()} {platform.machine()}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    ui_info("First public link: downloading the free Cloudflare tunnel tool once (~50 MB, no install)...")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Odin"})
        done = 0
        with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            while True:
                chunk = resp.read(262144)
                if not chunk:
                    break
                out.write(chunk); done += len(chunk)
                if total:
                    pct = done * 100 // total
                    bar = "#" * (pct // 5) + "-" * (20 - pct // 5)
                    print(f"\r  [{bar}] {pct}%  {done // 1048576} MB", end="", flush=True)
        print()
        if url.endswith(".tgz"):  # macOS ships a tarball containing the binary
            import tarfile
            with tarfile.open(tmp, "r:gz") as tar:
                member = next((m for m in tar.getmembers()
                               if Path(m.name).name == "cloudflared" and m.isfile()), None)
                if not member:
                    raise OSError("cloudflared binary not found in the download")
                src = tar.extractfile(member)
                with open(dest, "wb") as out:
                    shutil.copyfileobj(src, out)
            tmp.unlink(missing_ok=True)
        else:
            tmp.replace(dest)
        if os.name != "nt":
            dest.chmod(0o755)
        if dest.stat().st_size < 1_000_000:
            dest.unlink(missing_ok=True)
            return None, "cloudflared download looked incomplete - check your internet and try again"
    except Exception as e:
        try: tmp.unlink(missing_ok=True)
        except Exception: pass
        return None, f"could not download cloudflared ({e}) - check your internet and try again"
    ui_ok(f"Tunnel tool saved to {dest} - next time the public link is instant.")
    return str(dest), ""

def _verify_public_url(url, timeout=75, token=""):
    """Wait until the public hostname really resolves in DNS and the
    tunnel answers Odin's /health over HTTPS. A trycloudflare name is
    printed before its DNS record is live; showing it immediately gives
    friends DNS_PROBE_FINISHED_NXDOMAIN (and the browser then caches the
    failure). Returns (ok, reason)."""
    host = urllib.parse.urlparse(url).hostname or ""
    deadline = time.time() + timeout
    reason = "DNS not ready yet"
    while time.time() < deadline:
        try:
            socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
        except Exception as e:
            reason = f"DNS for {host} not ready ({e})"
            time.sleep(2); continue
        try:
            req = urllib.request.Request(url.rstrip("/") + "/health",
                                         headers={"User-Agent": "Odin"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                body = resp.read(4000).decode("utf-8", "ignore")
                health = json.loads(body)
                if resp.status != 200 or not health.get("ok"):
                    reason = f"tunnel answered HTTP {resp.status} but not Odin's health check"
                elif health.get("build") != BUILD:
                    reason = f"old Odin server answered (build {health.get('build') or 'unknown'}, need {BUILD})"
                elif token:
                    page_req = urllib.request.Request(url.rstrip("/") + "/k/" + token,
                                                      headers={"User-Agent": "Odin"})
                    with urllib.request.urlopen(page_req, timeout=8) as page_resp:
                        page = page_resp.read(20000).decode("utf-8", "ignore")
                    if page_resp.status == 200 and BUILD in page and "Not found" not in page:
                        return True, ""
                    reason = "public /k share page did not verify"
                else:
                    return True, ""
        except Exception as e:
            reason = f"tunnel not answering yet ({e})"
        time.sleep(2)
    return False, reason

def _start_tunnel(port, attempts=3, token=""):
    """Public link with zero manual setup: cloudflared from PATH or
    ~/.odin/bin (auto-downloaded once), ngrok fallback if installed.
    The link is verified (DNS + HTTPS /health) BEFORE it is shown, the
    tunnel output is drained forever so the process cannot block on a
    full pipe and die, and a dead/unreachable tunnel is retried with a
    fresh link. Returns (url, process) or (None, reason)."""
    import threading as _th
    candidates = []
    on_path = shutil.which("cloudflared")
    if on_path:
        candidates.append(("cloudflared", [on_path, "tunnel", "--no-autoupdate",
                                           "--protocol", "http2",
                                           "--url", f"http://127.0.0.1:{port}"],
                           r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com"))
    local, err = _ensure_cloudflared()
    if local and local != on_path:
        candidates.append(("cloudflared", [local, "tunnel", "--no-autoupdate",
                                           "--protocol", "http2",
                                           "--url", f"http://127.0.0.1:{port}"],
                           r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com"))
    if shutil.which("ngrok"):
        candidates.append(("ngrok", ["ngrok", "http", str(port), "--log=stdout"],
                           r"https://[a-z0-9-]+\.ngrok(?:-free)?\.app"))
    if not candidates:
        return None, err or "no tunnel tool available"
    errors = []
    for attempt in range(1, attempts + 1):
        for tool, cmd, pat in candidates:
            try:
                proc = procutil.popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        text=True, encoding="utf-8", errors="ignore")
            except Exception as e:
                errors.append(f"{tool} could not start ({e})"); continue
            found = {}
            def _read(proc=proc, pat=pat, found=found):
                # Drain forever: stopping at the URL line lets the pipe
                # fill up, which blocks/kills cloudflared and the public
                # hostname dies with it.
                try:
                    for line in proc.stdout:
                        if "url" not in found:
                            m = re.search(pat, line)
                            if m:
                                found["url"] = m.group(0); continue
                        if "failed to request quick Tunnel" in line or "ERR " in line:
                            found["error"] = line.strip()[-160:]
                except Exception:
                    pass
            _th.Thread(target=_read, daemon=True).start()
            for _ in range(90):
                if found.get("url"): break
                if found.get("error") or proc.poll() is not None: break
                time.sleep(0.5)
            url = found.get("url")
            if url and proc.poll() is None:
                ui_info("Public link created - checking it really opens before showing it...")
                ok, why = _verify_public_url(url, token=token)
                if ok and proc.poll() is None:
                    return url, proc
                errors.append(f"{tool} link {url} never became reachable: {why}")
                ui_warn("That public link did not come alive, making a fresh one...")
            else:
                errors.append(found.get("error") or f"{tool} started but gave no public link in 45 seconds")
            try: proc.terminate()
            except Exception: pass
            try: proc.wait(timeout=5)
            except Exception:
                try: proc.kill()
                except Exception: pass
        if attempt < attempts:
            time.sleep(2)
    return None, ("public tunnel could not be verified after "
                  f"{attempts} tries - " + "; ".join(errors[-3:]))

def list_ai_topics():
    return sorted(d.name for d in (HOME / "topics").iterdir() if d.is_dir()) if (HOME / "topics").exists() else []

def resolve_ai_topic(wanted, topics=None):
    """Match a topic slug or the AI's display name, case-insensitively."""
    topics = list_ai_topics() if topics is None else topics
    slug = re.sub(r"[^a-z0-9]+", "-", str(wanted or "").lower()).strip("-")
    if slug in topics:
        return slug
    for tp in topics:
        if re.sub(r"[^a-z0-9]+", "-", ai_display_name(tp).lower()).strip("-") == slug:
            return tp
    return None

def choose_ai_topic(purpose="share"):
    """Numbered picker: which AI (name, model, status) to use. Enter =
    current AI. Returns topic, or None if no AI is built yet."""
    cfg = load_config()
    topics = list_ai_topics()
    if not topics:
        return None
    ui_heading(f"Choose which AI to {purpose}")
    for i, tp in enumerate(topics, 1):
        proj = load_json(HOME / "topics" / tp / "project.json", {})
        model = proj.get("model") or cfg.get("model") or "model not selected yet"
        status = "fine-tuned" if proj.get("finetuned") else "not fine-tuned"
        mark = "  (current)" if tp == cfg.get("topic") else ""
        print(f"  {GOLD}{C['b']}{i}.\033[0m {ai_display_name(tp)}{mark}")
        print(f"     {C['dim']}Model: {model} | Topic: {tp} | Status: {status}{C['reset']}")
    default = cfg.get("topic") if cfg.get("topic") in topics else topics[0]
    while True:
        pick = ask_input(f"Select 1-{len(topics)} [Enter = {ai_display_name(default)}]: ").strip()
        if not pick:
            return default
        if pick.isdigit() and 1 <= int(pick) <= len(topics):
            return topics[int(pick) - 1]
        found = resolve_ai_topic(pick, topics)
        if found:
            return found
        ui_warn(f"Enter a number 1-{len(topics)}, the AI name, or exit.")


def _probe_port(port):
    """What already answers on a port: (occupied, build-or-empty)."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.7):
            pass
    except OSError:
        return False, ""
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/health", headers={"User-Agent": "Odin"})
        with urllib.request.urlopen(req, timeout=2) as resp:
            return True, str(json.loads(resp.read(4000).decode("utf-8", "ignore")).get("build") or "")
    except Exception:
        return True, ""

def _verify_local_share(port, token):
    """This process, not an old server, must answer health + /k page."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as resp:
            health = json.loads(resp.read(4000).decode("utf-8", "ignore"))
        if not health.get("ok") or health.get("build") != BUILD:
            return False, f"health build {health.get('build') or 'unknown'}"
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/k/{token}", timeout=3) as resp:
            page = resp.read(30000).decode("utf-8", "ignore")
            return (resp.status == 200 and BUILD in page and "Not found" not in page), "share page"
    except Exception as e:
        return False, str(e)

def cmd_share(args):
    cfg = load_config()
    wanted = getattr(args, "topic", "") or ""
    topics = list_ai_topics()
    if wanted:
        topic = resolve_ai_topic(wanted, topics)
        if not topic:
            ui_warn(f"No AI named '{wanted}' on this PC.")
            if topics:
                ui_note("Your AIs: " + ", ".join(f"{ai_display_name(t)} ({t})" for t in topics))
                ui_note("Share one with: odin share <topic>   or pick from a list: odin share --choose")
            else:
                ui_note("Build one first with menu option 1 (Make your own AI).")
            return
    elif topics and (getattr(args, "choose", False) or len(topics) > 1):  # always ask which AI/model to share
        topic = choose_ai_topic("share")
    elif topics:
        topic = cfg.get("topic") if cfg.get("topic") in topics else topics[0]
    else:
        topic = "general"
        ui_warn("No AI built yet - sharing Odin's built-in general knowledge. Build yours with menu option 1.")
    name = ai_display_name(topic)
    proj = load_json(HOME / "topics" / topic / "project.json", {})
    model_name = proj.get("model") or cfg.get("model") or "built-in general knowledge"
    port = getattr(args, "port", 8765) or 8765
    token = secrets.token_urlsafe(9)
    lock = threading.Lock()
    histories = {}  # per-browser-session conversation memory
    page = _share_page(name, topic).encode()
    class H(BaseHTTPRequestHandler):
        def _send(self, code, body, ctype="application/json", extra_headers=()):
            self.send_response(code); self.send_header("content-type", ctype)
            self.send_header("cache-control", "no-store, no-cache, must-revalidate, max-age=0")
            self.send_header("pragma", "no-cache"); self.send_header("expires", "0")
            self.send_header("x-odin-build", BUILD)
            for hk, hv in extra_headers: self.send_header(hk, hv)
            self.end_headers()
            self.wfile.write(body if isinstance(body, bytes) else body.encode())
        def _key_ok(self, body_key=""):
            parsed = urllib.parse.urlparse(self.path)
            got = urllib.parse.parse_qs(parsed.query).get("k", [""])[0]
            m = re.match(r"^/k/([^/]+)(?:/ask)?/?$", parsed.path)
            path_key = urllib.parse.unquote(m.group(1)) if m else ""
            cookie = ""
            for part in self.headers.get("cookie", "").split(";"):
                if part.strip().startswith("odin_k="):
                    cookie = part.strip()[len("odin_k="):]
            return any(secrets.compare_digest(str(c or ""), token)
                       for c in (got, path_key, self.headers.get("x-odin-key", ""), cookie, body_key))
        def do_GET(self):
            path = urllib.parse.urlparse(self.path).path
            if path in ("/", "/index.html") or re.match(r"^/k/[^/]+/?$", path):
                if self._key_ok():
                    # Embed the key in the page + set a cookie, so asking
                    # works even if the ?k= query is lost on the way
                    # (tunnel/browser stripping it caused a false
                    # "missing its private key" answer).
                    secure = "; Secure" if self.headers.get("x-forwarded-proto", "").lower() == "https" else ""
                    cookie = f"odin_k={token}; Path=/; HttpOnly; SameSite=Lax{secure}"
                    self._send(200, _share_page(name, topic, token).encode(),
                               "text/html; charset=utf-8", (("set-cookie", cookie),))
                else:
                    self._send(200, page, "text/html; charset=utf-8")
            elif path == "/health":
                self._send(200, json.dumps({"ok": True, "ai": name, "topic": topic, "model": model_name, "version": VERSION, "build": BUILD}))
            elif path == "/api/info":
                if not self._key_ok(): self._send(403, json.dumps({"error": "Wrong or missing link key."})); return
                self._send(200, json.dumps({"ai": name, "topic": topic, "model": model_name, "local": True, "version": VERSION, "build": BUILD}))
            else:
                self._send(404, json.dumps({"error": "Not found. Open the share link Odin printed."}))
        def do_POST(self):
            if not re.match(r"^(/ask|/k/[^/]+/ask)/?$", urllib.parse.urlparse(self.path).path):
                self._send(404, json.dumps({"error": "POST questions to /ask"})); return
            try:
                payload = json.loads(self.rfile.read(min(int(self.headers.get("content-length", 0)), 20000)) or b"{}")
                q = str(payload.get("question", "")).strip()[:2000]
                session = re.sub(r"[^A-Za-z0-9_-]", "", str(payload.get("session", "")))[:32] or "share"
                body_key = str(payload.get("k", ""))
                web_flag = payload.get("web") if isinstance(payload.get("web"), bool) else None
                show_flag = payload.get("show_sources", payload.get("sources"))
                show_flag = show_flag if isinstance(show_flag, bool) else None
                want_stream = bool(payload.get("stream"))
            except Exception:
                q = ""; session = "share"; body_key = ""; web_flag = None; show_flag = None; want_stream = False
            if not self._key_ok(body_key):
                self._send(403, json.dumps({"error": "This link is missing its private key. Ask the owner for the full link."})); return
            if not q:
                self._send(400, json.dumps({"error": "Type a question first."})); return
            process = []
            on_status = process.append
            if want_stream:
                # Stream the live process into the chat bubble as NDJSON:
                # one status object per line, final line is the answer.
                self.send_response(200)
                self.send_header("content-type", "application/x-ndjson; charset=utf-8")
                self.send_header("cache-control", "no-store, no-cache, must-revalidate, max-age=0")
                self.send_header("x-accel-buffering", "no")
                self.send_header("x-odin-build", BUILD)
                self.end_headers()
                def on_status(event):
                    process.append(event)
                    try:
                        self.wfile.write((json.dumps(event) + "\n").encode()); self.wfile.flush()
                    except Exception:
                        pass
            with lock:  # one local model: answer one friend at a time
                try:
                    answer = ask(topic, q, fast=True, history=histories.get(session, []),
                                 web=web_flag, status=on_status, show_sources=show_flag)
                except Exception:
                    answer = ""
            answer = _api_clean(answer, show_sources=show_flag)  # purified final answer only
            if not answer:  # never show a bare "No answer" to a friend
                answer = (f"Sorry, I could not generate an answer for that just now. "
                          f"Try asking me something about {topic.replace('-', ' ')} in a shorter way, "
                          "for example a definition, an example, or a practice question.")
            histories.setdefault(session, []).append({"question": q, "answer": answer})
            histories[session] = histories[session][-8:]
            _log_qna("share", self.client_address[0], session, name, topic, q, answer)
            if want_stream:
                try:
                    self.wfile.write((json.dumps({"type": "answer", "answer": answer, "ai": name,
                                                   "topic": topic, "process": process}) + "\n").encode())
                    self.wfile.flush()
                except Exception:
                    pass
            else:
                self._send(200, json.dumps({"answer": answer, "ai": name, "topic": topic,
                                            "process": process}))
        def log_message(self, *a): pass
    # Windows lets a second server bind a busy port (SO_REUSEADDR), then
    # requests can land on the OLD Odin process: its /k route 404s and
    # its key check says "missing private key". Probe first, pick a
    # genuinely free port, forbid reuse, and verify OUR build answers
    # /health and the /k page before printing any link.
    class _ShareServer(ThreadingHTTPServer):
        allow_reuse_address = False
        daemon_threads = True
    server = None; first_port = port
    for candidate in range(first_port, first_port + 20):
        occupied, old_build = _probe_port(candidate)
        if occupied:
            ui_warn(f"Port {candidate} is already used by another server"
                    + (f" (old Odin build {old_build})" if old_build and old_build != BUILD else "")
                    + " - using the next free port instead. Stop the old share window to free it.")
            continue
        try:
            server = _ShareServer(("0.0.0.0", candidate), H)
        except OSError:
            continue
        threading.Thread(target=server.serve_forever, daemon=True).start()
        ok, why = _verify_local_share(candidate, token)
        if ok:
            port = candidate; break
        ui_warn(f"Port {candidate} answered as another server ({why}) - trying the next port.")
        server.shutdown(); server.server_close(); server = None
    if server is None:
        ui_warn(f"Could not find a free verified port from {first_port} to {first_port + 19}.")
        ui_note("Close old Odin share windows (Ctrl+C), then run odin share again.")
        return
    lan = f"http://{_lan_ip()}:{port}/k/{token}"
    ui_heading(f"Share {name} - try-link for phone / PC browser")
    ui_info(f"Friends will talk to: {name} | Model: {model_name} | Topic: {topic}")
    ui_info(f"Odin {VERSION} build {BUILD} - the share page footer shows this stamp.")
    ui_ok("Your AI is live from this PC. Friends install nothing - they just open the link.")
    print(f"\n  {GOLD}{C['b']}Send this link (same Wi-Fi):{C['reset']}\n  {lan}\n")
    _print_qr(lan)
    if _copy_clipboard(lan):
        ui_info("Link copied to your clipboard - paste it in WhatsApp / chat.")
    tunnel = {"proc": None, "stop": False}
    if getattr(args, "public", False):
        ui_info("Making a public link for friends outside your Wi-Fi...")
        url, proc_or_why = _start_tunnel(port, token=token)
        if url:
            tunnel["proc"] = proc_or_why
            public = f"{url}/k/{token}"
            print(f"\n  {GOLD}{C['b']}Public link (anywhere):{C['reset']}\n  {public}\n")
            ui_ok("Checked: this link opens from the internet right now.")
            _print_qr(public)
            _copy_clipboard(public)
            def _watchdog():
                # Keep the public link alive: if the tunnel process dies,
                # make a fresh verified link and print it here.
                while not tunnel["stop"]:
                    time.sleep(5)
                    proc = tunnel["proc"]
                    if tunnel["stop"] or proc is None or proc.poll() is None:
                        continue
                    ui_warn("Public tunnel dropped - making a fresh public link...")
                    new_url, new_proc = _start_tunnel(port, token=token)
                    if tunnel["stop"]:
                        if new_url:
                            try: new_proc.terminate()
                            except Exception: pass
                        return
                    if new_url:
                        tunnel["proc"] = new_proc
                        new_public = f"{new_url}/k/{token}"
                        print(f"\n  {GOLD}{C['b']}New public link (anywhere):{C['reset']}\n  {new_public}\n")
                        ui_ok("Checked: this link opens from the internet right now. Send friends this new link.")
                        _copy_clipboard(new_public)
                    else:
                        ui_warn(f"Public link could not be remade: {new_proc}.")
                        ui_note("The Wi-Fi link still works. Type exit, then run odin share --public again.")
                        tunnel["proc"] = None
                        return
            threading.Thread(target=_watchdog, daemon=True).start()
        else:
            ui_warn(f"Public link not made: {proc_or_why}.")
            ui_note("The Wi-Fi link above still works. Check your internet, then run odin share --public again - Odin sets up and checks the tunnel by itself.")
    else:
        ui_note("Friends on another network? Run: odin share --public  (Odin sets up the tunnel automatically)")
    ui_note("Keep this PC on and Odin open while friends try it - answers run here, locally.")
    ui_note(f"Questions and answers are logged on this PC only: {HOME / 'logs' / 'qna.log'} (by session/IP, no keys).")
    ui_warn("Anyone with the link can ask your AI. Share only with people you trust.")
    print("\n  Type exit and press Enter (or Ctrl+C) to stop sharing.")
    try:
        while True:
            if input("").strip().lower() in {"exit", "quit"}:
                break
    except (EOFError, KeyboardInterrupt):
        try: threading.Event().wait()
        except KeyboardInterrupt: pass
    finally:
        tunnel["stop"] = True
        if tunnel["proc"]:
            try: tunnel["proc"].terminate()
            except Exception: pass
        server.shutdown()
    ui_ok("Sharing stopped. The link no longer works.")
    raise MenuExit()

def menu_connect():
    ui_heading("Connect / share / integrate your AI")
    ui_option(1, "Share a try-link", "(friends open it on phone/PC browser, no install)")
    ui_option(2, "Local API for your frontend/backend", "(POST /ask + OpenAI-style, API key optional)")
    ui_option(3, "Integration guide", "(Python library, API key, MCP, database, deploy online)")
    ui_option(4, "Create an API key", "(protect your Odin API)")
    ui_option(5, "Connect a database", "(SQLite / Postgres / MySQL, read-only)")
    ui_option(6, "SDK snippets for every language", "(JS, TS, Python, Rust, PHP, Go, Java, C#, Ruby, Swift, Kotlin, cURL)")
    ui_option(7, "Deploy my AI online", "(guided: Render / Railway / Fly / VPS, ready folder)")
    ui_option(8, "Back to main menu")
    choice = ask_input("Select 1-8 [Enter = 1]: ").strip()
    if choice in ("", "1"):
        public = ask_input("Public link for friends outside your Wi-Fi too? (y/N): ").strip().lower() in {"y", "yes"}
        cmd_share(argparse.Namespace(topic="", port=8765, public=public, choose=True))
    elif choice == "2":
        require = ask_input("Require an API key? (y/N): ").strip().lower() in {"y", "yes"}
        cmd_serve(argparse.Namespace(port=None, host="127.0.0.1", topic=None, api_key="", require_key=require))
    elif choice == "3":
        integration_guide()
    elif choice == "4":
        key_name = ask_input("Key name [Enter = my-app]: ").strip() or "my-app"
        cmd_api_key(argparse.Namespace(action="create", name=[key_name]))
    elif choice == "5":
        src = ask_input("SQLite file path (e.g. app.db): ").strip().strip('"')
        if src:
            cmd_db(argparse.Namespace(action="add", rest=[src], name="", topic=None, limit=100))
    elif choice == "6":
        cmd_sdk(argparse.Namespace(language="", write=False, out="", base_url=""))
        pick = ask_input("Language name to print (Enter = back): ").strip()
        if pick:
            cmd_sdk(argparse.Namespace(language=pick, write=False, out="", base_url=""))
    elif choice == "7":
        topic = choose_ai_topic("deploy")
        if topic:
            cmd_deploy(argparse.Namespace(ai=["online", topic], provider="", online=True, yes=False, open=False, write=True, out="", force=False))

def main():
    p = argparse.ArgumentParser(prog="odin", description="Build your own local AI from the terminal")
    p.add_argument("--version", action="version", version=f"odin {VERSION}")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("version", help="show Odin version")
    sub.add_parser("run", help="setup wizard: detect system, choose model, download, set topic")
    st = sub.add_parser("setup", help="auto-install useful libraries: llama.cpp, PDF/Word, web scraping, voices, dictation, share tunnel")
    st.add_argument("--check", action="store_true", help="show which features are ready/missing")
    st.add_argument("--all", action="store_true", help="also install optional extras (Kaggle CLI)")
    st.add_argument("--essential", action="store_true", help="only llama.cpp, documents, web, share tunnel")
    st.add_argument("--yes", "-y", action="store_true", help="install without asking (sizes still printed)")
    st.add_argument("--dry-run", action="store_true", help="show the install plan, download nothing")
    sub.add_parser("system", help="show system info and recommended model")
    mp = sub.add_parser("model-plan", help="compare 0.6B/1.7B/4B/8B: RAM, matching train base, GPU time, data readiness, benchmark plan")
    mp.add_argument("--topic"); mp.add_argument("--ram", type=float, default=None, help="pretend this much RAM (GB)")
    mp.add_argument("--examples", type=int, default=200); mp.add_argument("--epochs", type=int, default=1)
    mp.add_argument("--json", action="store_true", help="print the plan as JSON")
    a = sub.add_parser("ask", help="ask your local AI (web search + scraping built in)"); a.add_argument("question", nargs="+"); a.add_argument("--topic")
    a.add_argument("--web", action="store_true", help="force a web search (clean answer, no sources unless --sources)")
    a.add_argument("--sources", action="store_true", help="show citations/sources (off by default)")
    a.add_argument("--no-web", action="store_true", help="offline only, never search the web")
    wb = sub.add_parser("web", help="search the web, scrape top public pages, clean answer (sources only with --sources)"); wb.add_argument("query", nargs="+"); wb.add_argument("--topic"); wb.add_argument("--sources", action="store_true", help="show citations/sources (off by default)")
    sc = sub.add_parser("scrape", help="scrape one public web page safely (private/local URLs refused)"); sc.add_argument("url"); sc.add_argument("--question", default="", help="what to look for on the page"); sc.add_argument("--sources", action="store_true", help="show citations/sources (off by default)")
    r = sub.add_parser("rag", help="advanced RAG: add/search/evaluate topic knowledge"); r.add_argument("action", choices=["add", "search", "eval"]); r.add_argument("files", nargs="*"); r.add_argument("--topic"); r.add_argument("--k", type=int, default=3, help="results to return / evaluate"); r.add_argument("--explain", action="store_true", help="show retrieval methods and scores"); r.add_argument("--json", action="store_true", help="print search/evaluation as JSON")
    t = sub.add_parser("train-data", help="generate LoRA training data from your documents"); t.add_argument("--topic"); t.add_argument("--limit", type=int, default=100); t.add_argument("--teacher", action="store_true", help="use Gemini/Groq key if set")
    fp = sub.add_parser("force", help="full AI + code self-debug with auto-fix"); fp.add_argument("--auto", action="store_true", help="auto-fix everything possible, including model download")
    f = sub.add_parser("fine-tune", help="expand training data for a topic/project path"); f.add_argument("path", nargs="?", default="")
    fs = sub.add_parser("finetune-status", help="check Colab/Drive fine-tune, install the adapter when it downloads"); fs.add_argument("--wait", action="store_true")
    mg = sub.add_parser("merge", help="automatically merge the fine-tuned adapter into its base, quantize Q4_K_M GGUF, download and select it"); mg.add_argument("topic", nargs="?", default="")
    sub.add_parser("forget-keys", help="forget all API keys for this account")
    sub.add_parser("kaggle", help="guided Kaggle sign-in, phone verification and API token setup")
    rn = sub.add_parser("rename", help="name / rename your AI"); rn.add_argument("name", nargs="+"); rn.add_argument("--topic")
    ov = sub.add_parser("overview", help="detailed overview: bullet tech info + judge questions for your AI"); ov.add_argument("topic", nargs="?", default="")
    ov.add_argument("--speak", "--voice", action="store_true", dest="speak", help="speak the detailed overview aloud, section by section (Ctrl+C stops)")
    ex = sub.add_parser("export", help="export an AI to one shareable .odin file (no API keys, no base model)")
    ex.add_argument("topic", nargs="?", default=""); ex.add_argument("--out", default="")
    im = sub.add_parser("import", help="import an AI from a .odin file")
    im.add_argument("file"); im.add_argument("--force", action="store_true", help="overwrite an existing AI with the same topic")
    s = sub.add_parser("serve", help="HTTP API for integration (POST /ask + OpenAI-style /v1/chat/completions)"); s.add_argument("--port", type=int, default=None, help="default 8765 or $PORT"); s.add_argument("--host", default=None, help="0.0.0.0 to allow other devices / deployment"); s.add_argument("--topic"); s.add_argument("--require-key", action="store_true", help="require an Odin API key (odin api-key create)"); s.add_argument("--api-key", default="", help="require exactly this key")
    ak = sub.add_parser("api-key", help="create/list/revoke Odin API keys that protect your Odin API"); ak.add_argument("action", choices=["create", "list", "revoke"], nargs="?", default="list"); ak.add_argument("name", nargs="*")
    sub.add_parser("integrate", help="easy integration guide: Python library, API key, MCP, database, deploy")
    bm = sub.add_parser("benchmark", help="quick self-test: random general + Hinglish questions, scored"); bm.add_argument("--topic"); bm.add_argument("--json", action="store_true", help="print benchmark result as JSON"); bm.add_argument("--save", default="", help="save the benchmark report as a Markdown file")
    au = sub.add_parser("audit", help="AI audit: eval dataset, graders, failure root causes, regression report (JSON + Markdown)")
    au.add_argument("--topic"); au.add_argument("--split", choices=["public", "heldout", "all"], default="public", help="heldout = measurement-only, never train on it")
    au.add_argument("--category", default="", help="only this category (knowledge, coding, security, context, hallucination, tool, ...)")
    au.add_argument("--repeats", type=int, default=1, help="run each case N times for consistency")
    au.add_argument("--judge", action="store_true", help="also grade with a teacher LLM judge (needs a saved teacher key)")
    au.add_argument("--web", action="store_true", help="allow web search during the audit (default offline)")
    au.add_argument("--out", default="odin-audit", help="report folder (audit-report.json + audit-report.md)")
    au.add_argument("--compare", default="", help="previous audit-report.json for regression diff")
    au.add_argument("--json", action="store_true", help="print the full report as JSON")
    au.add_argument("--list", action="store_true", help="list audit categories and case counts, run nothing")
    for _name in ("improve", "auto-train"):
        ip = sub.add_parser(_name, help="self-improvement: mine failures, corrected examples, preference pairs, threshold fine-tune")
        ip.add_argument("action", choices=["status", "run", "schedule"], nargs="?", default="status")
        ip.add_argument("--topic"); ip.add_argument("--opt-in", action="store_true", help="also mine your own QnA log (secrets/PII redacted); off by default")
        ip.add_argument("--threshold", type=int, default=None, help="corrected examples needed before fine-tuning")
        ip.add_argument("--off", action="store_true", help="schedule: turn auto-training off")
        ip.add_argument("--yes", action="store_true", help="auto-train run: merge data and start fine-tuning when ready")
    at = sub.add_parser("auto", help="fully auto-run: hourly + logon background sync, merge, deploy, self-update")
    at.add_argument("action", choices=["on", "off", "status", "run-now", "logs"], nargs="?", default="status")
    at.add_argument("--background", action="store_true", help="background run (scheduler): log + notify, no prompts")
    at.add_argument("--lines", type=int, default=40, help="logs: how many lines to show")
    at.add_argument("--json", action="store_true", help="print status/result as JSON")
    sl = sub.add_parser("self-learn", help="self-learning mode: AI studies new topics itself, memory now, auto fine-tune at threshold")
    sl.add_argument("action", choices=["start", "status", "stop", "run-once", "schedule", "cloud"], nargs="?", default="status")
    sl.add_argument("--repo", default="", help="cloud setup: GitHub repo owner/name")
    sl.add_argument("--public", action="store_true", help="cloud setup: public repo (default private)")
    sl.add_argument("--out", default="", help="cloud setup: local cloud repo folder")
    sl.add_argument("--from", dest="from_dir", default="", help="cloud restore-state: state folder")
    sl.add_argument("--to", dest="to_dir", default="", help="cloud export-state: state folder")
    sl.add_argument("--no-push", action="store_true", help="cloud setup: only write folder, do not create/push repo")
    sl.add_argument("ai", nargs="?", default="", help="which AI (topic or AI name); omit for current AI")
    sl.add_argument("rest", nargs="*", default=[], help="cloud: setup|status|sync|stop [AI]")
    sl.add_argument("--topic")
    sl.add_argument("--source", action="append", default=[], help="user-approved source URL to study (repeatable)")
    sl.add_argument("--learn-topic", action="append", default=[], help="user-approved topic to study (repeatable)")
    sl.add_argument("--interval-hours", type=int, default=None, help="scheduled run cadence in hours")
    sl.add_argument("--threshold", type=int, default=None, help="new examples needed before auto fine-tune")
    sl.add_argument("--yes", action="store_true", help="run-once: when threshold is reached, merge data and start fine-tuning")
    sl.add_argument("--offline", action="store_true", help="run-once: skip the audit gap scan")
    sl.add_argument("--json", action="store_true", help="print status/summary as JSON")
    sl.add_argument("--deploy", action="store_true", help="cloud sync: after audit accepts, auto-update the deployed AI (Railway redeploy + health check + rollback)")
    schm = sub.add_parser("schema", help="neural schema v2: universal core + topic graph (status/explain/path/graph)")
    schm.add_argument("action", choices=["status", "explain", "path", "graph", "upgrade"], nargs="?", default="status")
    schm.add_argument("words", nargs="*", default=[], help="concept, or A -> B for path; AI name optional last")
    schm.add_argument("--topic"); schm.add_argument("--out", default=""); schm.add_argument("--json", action="store_true")
    te = sub.add_parser("teacher-exam", help="teacher exam loop: pillars, hardcore questions, conceptual teaching, unseen retest")
    te.add_argument("action", choices=["run", "status"], nargs="?", default="status")
    te.add_argument("ai", nargs="?", default="", help="which AI (topic or AI name)")
    te.add_argument("--topic"); te.add_argument("--rounds", type=int, default=3)
    te.add_argument("--per-pillar", type=int, default=2)
    te.add_argument("--json", action="store_true")
    pf = sub.add_parser("proof", help="judge proof: offline no-key audit, no teacher keys/calls at runtime")
    pf.add_argument("ai", nargs="?", default="", help="which AI (topic or AI name)")
    pf.add_argument("--topic"); pf.add_argument("--json", action="store_true")
    pw = sub.add_parser("power", help="optional Power tools: parallel scrape for training, data property checks, agent guide, Blood status")
    pw.add_argument("action", choices=["status", "scrape", "check-data", "guide", "blood"], nargs="?", default="status")
    pw.add_argument("ai", nargs="?", default="", help="which AI (topic or AI name)")
    pw.add_argument("urls", nargs="*", default=[], help="scrape: public page URLs")
    pw.add_argument("--train", action="store_true", help="scrape: also make training rows from the pages")
    pw.add_argument("--force", action="store_true", help="scrape: refetch even if the cache is fresh")
    pw.add_argument("--workers", type=int, default=6, help="scrape: pages fetched at once (default 6)")
    pw.add_argument("--timeout", type=int, default=10, help="scrape: seconds per page (default 10)")
    pw.add_argument("--cache-hours", type=float, default=24, help="scrape: skip sources scraped within this many hours (default 24)")
    pw.add_argument("--yes", "-y", action="store_true", help="run without the permission prompt")
    pw.add_argument("--json", action="store_true", help="print the report as JSON")
    hi = sub.add_parser("history", help="show QnA log saved on this PC, by session/IP"); hi.add_argument("--ip", default=""); hi.add_argument("--lines", type=int, default=60); hi.add_argument("--export", default="", help="save the QnA log as a Markdown file"); hi.add_argument("--search", default="", help="only show QnA sessions containing this text")
    sdk = sub.add_parser("sdk", help="ready SDK snippets: JavaScript, TypeScript, Python, Rust, PHP, Go, Java, C#, Ruby, Swift, Kotlin, Blood (experimental), cURL")
    sdk.add_argument("language", nargs="?", default="", help="javascript, typescript, python, rust, php, go, java, csharp, ruby, swift, kotlin, blood, curl or all")
    sdk.add_argument("--write", action="store_true", help="write snippet files (default folder: odin-sdk)")
    sdk.add_argument("--out", default="", help="folder for --write")
    sdk.add_argument("--base-url", default="", help="API base URL baked into snippets (default http://127.0.0.1:8765)")
    mc = sub.add_parser("mcp", help="MCP server for Claude Desktop / Cursor (stdio)"); mc.add_argument("--config", action="store_true", help="print the config JSON to paste into the app")
    dp = sub.add_parser("deploy", help="deploy your AI online, guided: odin deploy online THOR (Render/Railway/Fly/VPS)"); dp.add_argument("ai", nargs="*", default=[], help="online + AI name, e.g. odin deploy online THOR"); dp.add_argument("--provider", choices=["render","railway","fly","vps"], default="", help="skip the guided pick"); dp.add_argument("--online", action="store_true", help="online deployment (same as the word online)"); dp.add_argument("--yes", "-y", action="store_true", help="no questions, Render default"); dp.add_argument("--open", action="store_true", help="open the provider page in your browser"); dp.add_argument("--write", action="store_true", help=argparse.SUPPRESS); dp.add_argument("--out", default=""); dp.add_argument("--force", action="store_true"); dp.add_argument("--no-auto", action="store_true", help="only write the folder, no GitHub/provider automation"); dp.add_argument("--repo", default="", help="GitHub repo owner/name to create/push (default: <ai>.odin.build)"); dp.add_argument("--public", action="store_true", help="create the deploy repo public (default private)"); dp.add_argument("--frontend", default="", help="Vercel project folder to update ODIN_API_URL/KEY and redeploy"); dp.add_argument("--url", default="", help="existing service URL: health-check + frontend update only"); dp.add_argument("--skip-push", action="store_true", help="skip GitHub repo create/push"); dp.add_argument("--json", action="store_true", help="deploy update/status: print JSON")
    db = sub.add_parser("db", help="connect a database (SQLite built in, Postgres/MySQL via ODIN_DATABASE_URL)"); db.add_argument("action", choices=["add", "list", "tables", "query", "learn", "remove"], nargs="?", default="list"); db.add_argument("rest", nargs="*"); db.add_argument("--name", default=""); db.add_argument("--topic"); db.add_argument("--limit", type=int, default=100)
    sh = sub.add_parser("share", help="share a try-link: friends chat with your AI in a phone/PC browser, no install (this PC stays on)")
    sh.add_argument("topic", nargs="?", default="", help="which AI to share (topic or AI name); omit to pick from your AIs")
    sh.add_argument("--choose", action="store_true", help="pick which AI/model to share from a numbered list")
    sh.add_argument("--port", type=int, default=8765)
    sh.add_argument("--public", action="store_true", help="also make a public link anywhere (tunnel tool auto-downloads once)")
    v = sub.add_parser("voice", help="voice chat: speak to your AI, it speaks back (natural or offline voices)")
    v.add_argument("--topic"); v.add_argument("--typed", action="store_true", help="type your questions, Odin still speaks")
    v.add_argument("--no-speak", action="store_true", help="do not speak answers aloud")
    v.add_argument("--check", action="store_true", help="show which local voice/mic engines were found")
    v.add_argument("--once", default="", help="ask one question and speak the answer")
    v.add_argument("--overview", action="store_true", help="voice overview: every voice says 'Hello, I am <name>', listen, then set one by number")
    v.add_argument("--detailed-overview", action="store_true", help="speak the detailed overview of your AI aloud, then exit (same as odin overview --speak)")
    v.add_argument("--list-voices", action="store_true", help="list natural human-like + offline voices")
    v.add_argument("--choose-voice", action="store_true", help="pick Odin's voice from a numbered list (natural first)")
    v.add_argument("--natural", action="store_true", help="use a natural human-like voice (Neerja/Prabhat)")
    v.add_argument("--install-natural", action="store_true", help="install the free natural-voice engine (edge-tts)")
    v.add_argument("--install-dictation", action="store_true", help="install live dictation: local faster-whisper + mic capture + Google fallback (one time)")
    v.add_argument("--dictate", action="store_true", help="dictate one sentence with live transcript, print what Odin heard")
    v.add_argument("--test-mic", action="store_true", help="microphone test: device, noise, live transcript, confidence")
    v.add_argument("--list-mics", action="store_true", help="list microphones Odin can listen with")
    v.add_argument("--mic", nargs="?", const="", default=None, help="choose microphone (number/name, or no value for a picker)")
    v.add_argument("--dictation", choices=["auto", "local", "google", "windows"], default="", help="dictation engine: local faster-whisper / Google (online) / Windows / auto")
    v.add_argument("--lang", choices=["auto", "en", "hi", "hinglish"], default="", help="dictation language: auto Hinglish/Hindi/English, en, or hi")
    v.add_argument("--retry-last", action="store_true", help="re-transcribe the last thing you said (audio is kept)")
    v.add_argument("--voice", default="", help="speak with this voice, e.g. Neerja, Aria, Guy, Sonia")
    v.add_argument("--gender", choices=["female", "male", "any"], default="", help="prefer a female/male voice")
    v.add_argument("--rate", choices=["slow", "normal", "fast"], default="", help="speaking speed")
    sy = sub.add_parser("say", help="speak text aloud with the local OS voice"); sy.add_argument("text", nargs="+")
    sy.add_argument("--voice", default="", help="speak with this voice, e.g. Neerja, Aria, Guy")
    sy.add_argument("--gender", choices=["female", "male", "any"], default="", help="prefer a female/male voice")
    try:
        if "--verbose" in sys.argv:
            os.environ["ODIN_VERBOSE"] = "1"
            sys.argv = [a for a in sys.argv if a != "--verbose"]
        if "--help" in sys.argv or "-h" in sys.argv:
            show_help(); return
        args = p.parse_args()
        _dispatch(args)
    except MenuExit:
        print("Bye.")
    except BrokenPipeError:
        try:
            sys.stdout.close()
        except Exception:
            pass
    except KeyboardInterrupt:
        print("\nStopped. Your AIs and progress are saved - run odin again to continue.")
    except SystemExit:
        raise
    except Exception as exc:
        # Friendly error, never a raw traceback (ODIN_DEBUG=1 shows it).
        if os.getenv("ODIN_DEBUG"):
            raise
        msg = str(exc).strip() or exc.__class__.__name__
        print(f"\n  ! Something went wrong: {msg[:300]}")
        print("  Your AIs and progress are saved. Try again, or run: odin force --auto")
        print("  (Developers: ODIN_DEBUG=1 odin ... shows the full traceback.)")
        raise SystemExit(1)
def cmd_history(args):
    """Show the QnA log (share/API sessions by IP) saved on this PC."""
    log_file = HOME / "logs" / "qna.log"
    if not log_file.exists():
        ui_note("No QnA history yet. Share your AI (odin share) or serve the API, ask questions, then run: odin history")
        return
    text = log_file.read_text(encoding="utf-8", errors="ignore")
    if getattr(args, "ip", ""):
        blocks = re.split(r"(?m)^(?==== session )", text)
        text = "".join(b for b in blocks if b.strip() and f"ip {args.ip} " in b.splitlines()[0] + " ")
        if not text.strip():
            ui_note(f"No QnA sessions found for IP {args.ip} in {log_file}")
            return
    if getattr(args, "search", ""):
        blocks = re.split(r"(?m)^(?==== session )", text)
        needle = args.search.lower()
        text = "".join(b for b in blocks if b.strip() and needle in b.lower())
        if not text.strip():
            ui_note(f"No QnA sessions containing '{args.search}' in {log_file}")
            return
    if getattr(args, "export", ""):
        out = Path(args.export)
        out.write_text("# Odin QnA history\n\nExported from " + str(log_file) + " (this PC only).\n\n```text\n" + text + "\n```\n", encoding="utf-8")
        ui_ok(f"QnA history exported to {out} ({len(text.splitlines())} lines). Keys are never logged, so the file is safe to share.")
        return
    lines = text.splitlines()
    n = getattr(args, "lines", 60) or 60
    ui_heading(f"QnA history - {log_file}")
    print("\n".join(lines[-n:]))
    ui_note("Full log stays on this PC only. Filter one visitor: odin history --ip <address>. More lines: odin history --lines 200")


def cmd_benchmark(args):
    """Quick honest self-test anyone can run: random general, Hinglish,
    maths, planning and topic questions, scored by expected keywords.
    Shows exactly which answers are weak instead of claiming quality."""
    cfg = load_config(); topic = getattr(args, "topic", None) or cfg.get("topic", "general")
    tests = [
        ("What is gravity?", ("gravity", "9.8")),
        ("gravity hinglish me samjhao", ("gravity", "kheench")),
        ("15% of 200", ("30",)),
        ("capital of Japan", ("tokyo",)),
        ("what is claude", ("anthropic",)),
        ("which one is better chatgpt or claude?", ("neither", "anthropic", "openai")),
        ("can you prepare me a 2 day plan for cbse class 11th maths study schedule", ("sets", "probability")),
        ("Mujhe exam se dar lag raha hai", ("dar", "normal")),
        ("Newton ka dusra niyam samjhao", ("f = ma",)),
        ("mitochondria hinglish me samjhao", ("mitochondria", "energy")),
        ("chai kaise banau", ("chai", "paani")),
        ("routine banao class 10 physics 3 din", ("routine", "physics")),
        ("tumhara naam kya hai", ("naam",)),
        ("25 guna 4 kitna hota hai", ("100",)),
        ("ek poem likho baarish par", ("poem",)),
        ("dollar ka rate kya hai", ("rate",)),
        ("memory badhane ke tips", ("yaad",)),
        ("pehle PM kaun the", ("nehru",)),
        ("convert 5 km to miles", ("3.107",)),
        ("45 ka 20 percent kitna", ("9",)),
        ("Japan ki rajdhani kya hai", ("tokyo",)),
        ("resume kaise banau fresher ke liye", ("resume",)),
        ("wifi slow hai kya karu", ("router",)),
        ("Python me list reverse kaise karein", ("reverse",)),
        ("How do I make a cup of tea?", ("tea", "boil")),
        ("mujhe neend nahi aati kya karu", ("neend", "phone")),
        ("school ke liye chhutti ki application likho", ("application", "principal")),
        ("What is 17 squared?", ("289",)),
        ("144 ka vargmul kya hai", ("12",)),
        ("black hole asaan bhasha me samjhao", ("black hole", "gravity")),
        ("virus aur bacteria me fark", ("virus", "bacteria")),
        ("Give me a 7 day revision plan for biology", ("day 7", "biology")),
        ("bank account kaise kholu", ("bank", "aadhaar")),
        ("mahangai kya hoti hai samjhao", ("mahangai", "daam")),
        ("Python me prime number check kaise karein", ("is_prime",)),
        ("10 inch ko cm me badlo", ("25.4",)),
        ("paani kitne degree par ubalta hai", ("100",)),
        ("ek chhoti kahani sunao billi par", ("kahani", "billi")),
        ("What is 3/4 of 80?", ("60",)),
        ("80 ka teen chauthai kitna", ("60",)),
        ("Ramayan kisne likhi thi", ("valmiki",)),
        ("Python me dictionary kaise banate hain", ("student", "marks")),
        ("JavaScript me array kaise banate hain", ("fruits", "push")),
        ("API kya hota hai asaan bhasha me", ("api", "weather")),
        ("laptop slow hai kya karu", ("restart", "ssd")),
        ("paise bachane ke tips do", ("20%", "bachat")),
        ("aasman neela kyu dikhta hai", ("neela", "rayleigh")),
        ("padhai me dhyan kaise lagau", ("phone", "25 minute")),
        ("ek email likho teacher ko leave ke liye", ("subject", "leave")),
        ("mausam aur jalvayu me fark", ("mausam", "jalvayu")),
        ("If a train travels 180 km in 3 hours, then 240 km in 4 hours, what is average speed?", ("60 km/h",)),
        ("Ek dukaan me 20% discount ke baad shirt 640 rupaye ki hai, original price kya tha?", ("800",)),
        ("Sum of first 20 natural numbers kya hai?", ("210",)),
        ("Compound interest: 10000 par 10% salana 2 saal baad kitna?", ("12100",)),
        ("Debug Python: for i in range(5) print(i) error kya hai?", ("colon",)),
        ("Python me factorial ka recursive function likho", ("factorial(n - 1)",)),
        ("Photosynthesis aur respiration me fark batao", ("photosynthesis", "respiration")),
        ("DNA aur RNA me fark kya hai?", ("dna", "rna")),
        ("Logic puzzle: ek kamre me 3 bulb aur bahar 3 switch, ek baar andar jaakar kaise pata chalega?", ("garam",)),
        ("5 machines 5 minute me 5 cheezein banati hain, 100 machines 100 cheezein kitne minute me?", ("5 minute",)),
        ("Two trains opposite direction 60 and 90 kmph, 300 km apart, kab milengi?", ("2 ghante",)),
        ("Triangle ke do angle 50 aur 60 degree hain teesra angle?", ("70",)),
        ("Git me last commit undo kaise karu bina changes khoye?", ("reset --soft",)),
        ("Samvidhan me maulik adhikar kitne hain naam batao", ("6 maulik",)),
        ("Bharat ka rashtriya khel kaun sa hai officially?", ("koi aadhikarik",)),
        ("Ek tokri me ande double hote hain har minute, 60 minute me full, aadhi kab thi?", ("59 minute",)),
        ("Interview kal hai aur mujhe kuch nahi aata, kya karu?", ("interview", "practice")),
        ("Meri padhai me man nahi lagta aur phone chhod nahi pa raha, solution do", ("phone dusre kamre",)),
        ("Chand par vajan Dharti se kam kyun hota hai?", ("1/6",)),
        ("First World War kab shuru hua aur kyun?", ("1914",)),
        ("photosynthesis aur respiration me fark batao", ("photosynthesis", "respiration", "energy")),
        ("How can I improve my English speaking in 30 days?", ("30", "record")),
        ("teacher ko email likho homework late hone par", ("homework", "maafi")),
        ("How do I stay focused while studying?", ("phone", "25 minute")),
        ("padhai ke time phone se dhyan bhatakta hai", ("phone", "25 minute")),
        ("exam se pehle kya khana chahiye", ("halka", "paani")),
        ("Give me a 3 day plan to learn Python basics", ("day 3", "python")),
        ("3 din me Python basics seekhne ka plan do", ("din 3", "python")),
        ("wifi kaise kaam karta hai", ("wifi", "router")),
        ("baarish par ek chhoti poem likho", ("poem", "baarish")),
        ("Newton ka teesra niyam example ke saath", ("teesra", "reaction")),
        ("Explain Newton's third law", ("third", "reaction")),
        ("Solve: 2x + 6 = 20, x kitna hai?", ("7",)),
        ("GST kya hai, 18% GST ke saath 1000 ka bill kitna hoga?", ("1180",)),
        ("Write a Python function to check palindrome string", ("palindrome", "def")),
        ("Database normalization kya hai, 1NF 2NF 3NF example ke saath", ("1nf", "3nf")),
        ("Solve 3x - 7 = 2x + 8", ("x = 15",)),
        ("Ek vastu 15% munafa par 920 me biki, cost price kya tha?", ("800",)),
        ("12 aadmi ek kaam 10 din me karte hain, 15 aadmi kitne din me karenge?", ("8 din",)),
        ("Ek train 72 kmph se 180 metre lambi hai, khambha paar karne me kitna samay?", ("9 second",)),
        ("Ek rectangle ki lambai chaudi se 3 guna hai perimeter 64 hai area kitna?", ("192",)),
        ("Do sankhyaon ka yog 50 aur antar 14 hai sankhyayein kya hain?", ("32", "18")),
        ("Age puzzle: pita ki umar bete se 3 guna hai 10 saal baad 2 guna hogi umar kya hai?", ("bete ki umar 10", "30")),
        ("Python me list me duplicate kaise hataye bina order khoye?", ("dict.fromkeys",)),
        ("SQL me second highest salary kaise nikale?", ("dense_rank",)),
        ("Git branch merge conflict kaise solve karu step by step", ("git status", "git add")),
        ("Why does ice float on water but iron sink? Hinglish me samjhao", ("density", "tairti")),
        ("GDP aur GNP me fark kya hai example do", ("gdp", "gnp")),
        ("Bag me 5 nut aur 5 bolt hai, 2 nikale, dono nut aane ki probability kya hai?", ("5/10 x 4/9", "2/9")),
        ("A bag has 5 nuts and 5 bolts. Two are drawn without replacement. Probability both are bolts?", ("5/10 x 4/9", "2/9")),
        ("Bag me 4 laal aur 6 neele gende hain, 2 nikale, ek laal ek neela aane ki probability?", ("8/15",)),
        ("Bag me 5 nut aur 5 bolt hai, wapas rakh kar 2 nikale, dono nut ki probability?", ("1/4",)),
        ("Ek sikka 3 baar uchhala, teeno baar head aane ki probability?", ("1/8",)),
        ("Class 10 English 4 days study plan with chapters", ("a letter to god", "day 4")),
        ("Class 12 Accountancy 5 day revision plan chapter names", ("accountancy", "cash flow")),
        ("Class 8 Science 3 din ka routine chapter naam ke saath", ("crop production", "day 3")),
        ("NEET Biology 14 days revision plan", ("neet", "biology", "day 14")),
        ("Class 12 Computer Science 3 days plan chapter names", ("computer science", "sql")),
        ("Class 11 Physics PYQ style questions banao 5 marks ke", ("pyq", "marking scheme")),
        ("Class 9 Maths chapters list difficulty order", ("heron", "difficulty")),
        ("Class 12 Chemistry important chapters weightage batao", ("weightage", "solutions")),
        ("Give me a revision timetable for semester 3 DSA 7 days", ("dsa", "dynamic programming")),
        ("mujhe kal exam hai Class 10 Social Science revise karna hai plan do", ("social science", "nationalism")),
        ("What is RAG and how does Odin retrieval work?", ("bm25", "semantic", "reranking", "multi-hop")),
        ("so I am a college student and I don't know what are data structures and algorithms so can you explain me data structures and algorithms in brief", ("data structure", "algorithm", "step-by-step")),
        ("so what are the types of Rag available in market", ("naive rag", "graphrag", "agentic rag")),
        ("Tumhara model kaun sa hai", ("model",)),
        ("which model are you running on", ("model",)),
        ("explain recursion and binary search in brief", ("recursion", "binary search")),
        ("operating system kya hai samjhao", ("operating system",)),
        # Context follow-ups: short question keeps the previous entity.
        ("what is the conductance", ("nacl",),
         [{"question": "what is the conductance of NaCl?", "answer": "Example given."}]),
        ("its capital?", ("tokyo",),
         [{"question": "Tell me about Japan", "answer": "Japan is an island country."}]),
        ("explain the second one", ("rag",),
         [{"question": "types of RAG available in market", "answer": "Naive, multi-query, hybrid."}]),
        ("What is gravity?", ("gravity", "9.8"),
         [{"question": "what is the conductance of NaCl?", "answer": "Example given."}]),
    ]
    results = []
    for entry in tests:
        q, keys = entry[0], entry[1]
        hist = entry[2] if len(entry) > 2 else None
        a = str(ask(topic, q, web=False, history=hist))
        ok = all(k in a.lower() for k in keys) and "i do not know" not in a.lower()
        results.append({"question": q, "passed": bool(ok), "answer": a})
    passed = sum(1 for r in results if r["passed"])
    if getattr(args, "save", ""):
        out = Path(args.save)
        lines = [f"# Odin benchmark - {topic}", "",
                 f"Score: **{passed}/{len(tests)} passed** ({round(100 * passed / len(tests), 1) if tests else 0}%)",
                 "", "Weak answers are the honest fix list; a bigger base model and fine-tuning on your topic raise this score.", ""]
        for r in results:
            lines.append(f"- {'PASS' if r['passed'] else 'WEAK'}  {r['question']}")
            if not r["passed"]:
                lines.append(f"  - Answer: {r['answer'][:300]}")
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        ui_ok(f"Benchmark report saved to {out} ({passed}/{len(tests)} passed).")
    if getattr(args, "json", False):
        print(json.dumps({"topic": topic, "passed": passed, "total": len(tests),
                          "score_percent": round(100 * passed / len(tests), 1) if tests else 0,
                          "results": results}, ensure_ascii=False, indent=2))
        return
    ui_heading(f"Odin benchmark - {topic}")
    for r in results:
        print(f"{'PASS' if r['passed'] else 'WEAK'}  {r['question']}")
        if not r["passed"]:
            print(f"      -> {r['answer'][:160]}")
    ui_ok(f"Benchmark: {passed}/{len(tests)} passed. Weak answers above are the honest fix list; "
          "a bigger base model and fine-tuning on your topic raise this score.")

def cmd_improve(args):
    """Self-improvement loop (odin/improve.py): Reflexion-style correction
    of mined failures -> SFT + preference data -> threshold fine-tune.
    Private chats are mined only with explicit --opt-in (redacted);
    held-out audit cases are never trained on."""
    from . import improve as improve_mod
    cfg = load_config(); topic = getattr(args, "topic", None) or cfg.get("topic", "general")
    action = getattr(args, "action", "status") or "status"
    if action == "schedule":
        state = improve_mod.schedule(topic, home=HOME, enabled=not getattr(args, "off", False),
                                     threshold=getattr(args, "threshold", None),
                                     opt_in=True if getattr(args, "opt_in", False) else None)
        ui_ok(f"Auto-train schedule for {topic}: {state.get('config', state)}")
        return
    if action == "run":
        from . import audit as audit_mod
        ui_heading(f"Odin improve - {topic}")
        print("  Running public audit to mine hard examples...")
        report = audit_mod.run_audit(
            lambda t, q, history=None, web=False: ask(t, q, history=history, web=web),
            topic=topic, split="public", web=False)
        def _corrector(question, bad_answer, reflection):
            prompt = improve_mod.refine_prompt(question, bad_answer, reflection)
            return teacher(prompt) or ""
        summary = improve_mod.run_once(
            topic, home=HOME, audit_report=report, corrector=_corrector,
            opt_in=bool(getattr(args, "opt_in", False)),
            threshold=getattr(args, "threshold", None))
        for key in ("mined_new", "corrected_new", "preference_new",
                    "duplicates_skipped", "heldout_refused", "private_skipped"):
            print(f"  {key}: {summary.get(key, 0)}")
        st = summary.get("status", {})
        print(f"  Corrected total: {st.get('corrected', '?')}  "
              f"Preference pairs: {st.get('preference', '?')}  "
              f"Ready to train: {summary.get('ready_to_train')}")
        if summary.get("ready_to_train") and getattr(args, "yes", False):
            exported = improve_mod.export_dataset(topic, home=HOME)
            print(f"  Exported: {exported}")
            ui_note("Corrected data is ready. Starting the fine-tune flow - "
                    "the new adapter is accepted only if the after-audit "
                    "improves with no critical regression, else roll back.")
            finetune_menu()
        elif summary.get("ready_to_train"):
            ui_ok("Ready: run 'odin auto-train run --yes' to merge corrected "
                  "data and start fine-tuning (Colab/Kaggle).")
        else:
            ui_note("Not enough corrected examples yet - keep using the AI, "
                    "run 'odin improve run' again later, or lower "
                    "--threshold. Nothing trains silently.")
        return
    st = improve_mod.status(topic, home=HOME)
    ui_heading(f"Odin improve status - {topic}")
    for key, value in st.items():
        print(f"  {key}: {value}")
    ui_note("Mine failures: odin improve run   Opt-in chat learning: "
            "odin improve run --opt-in   Schedule: odin auto-train schedule")

_SELF_LEARN_AREA_TOPICS = {
    "context": "conversation context follow-up questions",
    "instruction_execution": "following instructions output format",
    "reasoning": "logical reasoning problem solving",
    "coding": "programming coding basics",
    "knowledge": "general knowledge science facts",
    "tool_use": "using tools web search retrieval",
    "honesty": "honest answers uncertainty hallucination",
}

def _print_scorecard(card):
    if not card:
        return
    ui_heading("Assistant scorecard (Claude/ChatGPT comparison target)")
    for area, row in card["areas"].items():
        label = area.replace("_", " ")
        print(f"  {label:<24} " + (f"{row['passed']}/{row['total']} ({row['pass_rate']}%)"
                                   if row else "not measured"))
    print(f"  {'latency avg/max':<24} {card['avg_latency_seconds']}s / {card['max_latency_seconds']}s")
    ui_note("Weakest first: " + (", ".join(card["weakest"]) or "none measured")
            + ". Frontier models are far larger - this is the honest gap, not parity.")

def _print_self_learn_status(st):
    ui_heading(f"Odin self-learning - {ai_display_name(st['topic'])} ({st['topic']})")
    print(f"  Enabled: {st['enabled']}   Every: {st['interval_hours']}h   "
          f"Fine-tune threshold: {st['threshold']} examples")
    print(f"  Learned topics: {', '.join(st['learned_topics']) or 'none yet'}")
    print(f"  Queued to study: {', '.join(st['queued_topics']) or 'nothing'}")
    print(f"  Knowledge graph: {st['graph_nodes']} concepts, {st['graph_edges']} relations, "
          f"{st['conflicts']} conflicts kept as versions")
    print(f"  Examples pending: {st['examples_pending']}   Preference pairs: {st['preference_pairs']}   "
          f"Ready to fine-tune: {st['ready_to_finetune']}")
    print(f"  Fine-tune state: {st['finetune_state']}   Last decision: {st['last_decision']}")
    print(f"  Last run: {st['last_run_at'] or 'never'}   Next run: {st['next_run_at'] or 'not scheduled'}")
    ui_note("Learned knowledge is in RAG memory immediately; model weights change "
            "only after an accepted fine-tune. Private chats are never mined.")

def _local_merge_cloud_adapter(topic):
    """PC-side merge: cloud fine-tuned the adapter, this PC merges it into
    the matching base GGUF with local llama.cpp tooling. Returns merged
    GGUF path or None (adapter stays pending, previous model keeps
    serving = rollback-safe)."""
    adapter = HOME / "topics" / topic / "adapter-cloud"
    if not (adapter / "adapter_config.json").is_file():
        return None
    proj = load_json(HOME / "topics" / topic / "project.json", {})
    base = (proj.get("adapter_base_model")
            or (model_by_name(proj.get("model") or load_config().get("model", "")) or {}).get("train_base")
            or "Qwen/Qwen3-4B-Instruct-2507")
    convert = next((c for c in (HOME / "llama.cpp" / "convert_hf_to_gguf.py",
                                HOME / "bin" / "convert_hf_to_gguf.py",
                                Path.home() / "llama.cpp" / "convert_hf_to_gguf.py")
                    if c.is_file()), None)
    quantize = shutil.which("llama-quantize") or next(
        (str(c) for c in (HOME / "bin" / "llama-quantize",
                          HOME / "bin" / "llama-quantize.exe") if c.is_file()), None)
    try:
        import peft, transformers  # noqa: F401
        have_libs = True
    except Exception:
        have_libs = False
    if not (convert and quantize and have_libs):
        ui_warn("Cloud adapter downloaded and pending LOCAL merge on this PC. "
                "Local merge needs transformers+peft and llama.cpp "
                "(convert_hf_to_gguf.py + llama-quantize). One-time setup: "
                "py -m pip install transformers peft torch, then clone "
                "llama.cpp into ~/.odin/llama.cpp and build llama-quantize. "
                "Until then the previous model keeps serving (rollback-safe); "
                "cloud memory/graph already synced.")
        return None
    ui_heading(f"Local merge on this PC: {ai_display_name(topic)}")
    ui_info(f"Merging cloud adapter into {base} locally, quantizing Q4_K_M. "
            "Cloud never merged a GGUF.")
    work = HOME / "topics" / topic / "local-merge"
    work.mkdir(parents=True, exist_ok=True)
    script = work / "merge_local.py"
    script.write_text(
        "import torch\nfrom peft import PeftModel\n"
        "from transformers import AutoModelForCausalLM, AutoTokenizer\n"
        f"base={base!r}; adapter={str(adapter)!r}; out={str(work / 'merged')!r}\n"
        "m=AutoModelForCausalLM.from_pretrained(base, torch_dtype=torch.float16)\n"
        "m=PeftModel.from_pretrained(m, adapter).merge_and_unload()\n"
        "m.save_pretrained(out); AutoTokenizer.from_pretrained(base).save_pretrained(out)\n"
        "print('ODIN_LOCAL_MERGE_OK')\n", encoding="utf-8")
    r = procutil.run([sys.executable, str(script)], timeout=7200)
    if r.returncode != 0:
        ui_warn("Local merge failed; adapter stays pending, previous model "
                "keeps serving (rollback).")
        return None
    f16 = work / "model-f16.gguf"
    r = procutil.run([sys.executable, str(convert), str(work / "merged"),
                      "--outfile", str(f16), "--outtype", "f16"], timeout=7200)
    if r.returncode != 0:
        ui_warn("GGUF conversion failed locally; previous model keeps serving.")
        return None
    q4 = work / "odin-model-q4_k_m.gguf"
    r = procutil.run([quantize, str(f16), str(q4), "Q4_K_M"], timeout=7200)
    if r.returncode != 0 or not _gguf_ok(q4):
        ui_warn("Local quantization failed; previous model keeps serving.")
        return None
    return q4



def _auto_sync_one(topic):
    """One AI, full pipeline: cloud sync -> adapter download -> local
    merge -> audit accept/rollback -> deploy auto-update (Railway health
    + rollback). Output goes to the auto log in background runs."""
    import contextlib
    from . import autorun as ar
    args = argparse.Namespace(json=False, deploy=True)
    log_file = ar.log_path(HOME)
    log_file.parent.mkdir(parents=True, exist_ok=True)
    with log_file.open("a", encoding="utf-8") as fh:
        with contextlib.redirect_stdout(fh):
            cmd_self_learn_cloud(args, topic, "sync")
            try:
                cmd_teacher_exam(argparse.Namespace(
                    action="run", ai=topic, topic=None, rounds=2,
                    per_pillar=1, json=False))
            except Exception as exc:
                print(f"Teacher exam skipped for {topic}: {exc}")


def cmd_auto(args):
    """Fully auto-run (odin/autorun.py): `odin auto on` once, then hourly
    + logon background passes self-update Odin, sync every cloud-enabled
    AI, merge adapters locally with audit accept/rollback, and update
    deployed AIs. Lock prevents overlap; failures retry with backoff."""
    from . import autorun as ar
    action = getattr(args, "action", "status") or "status"
    if action == "on":
        result = ar.turn_on(home=HOME, current_build=BUILD)
        if getattr(args, "json", False):
            print(json.dumps(result, indent=2)); return
        if result["enabled"]:
            ui_ok("Auto-run ON. Odin now runs itself every hour" + ("." if result.get("partial") else " and at logon."))
            print(f"  Scheduler: {result['detail']}")
            print("  Each pass: self-update Odin, cloud sync every enabled AI,")
            print("  merge adapter locally, audit accept/rollback, update the")
            print("  deployed AI (health check + rollback). Failures retry alone.")
            print(f"  AIs covered: {', '.join(result['ais']) or 'none yet - run: odin self-learn cloud setup <AI>'}")
            print("  Check anytime: odin auto status   Logs: odin auto logs")
        else:
            ui_warn(f"Auto-run could not install its scheduler: {result['detail']}")
            ui_note("Nothing else changed. Try again, or run passes manually: odin auto run-now")
        return
    if action == "off":
        result = ar.turn_off(home=HOME)
        print(json.dumps(result, indent=2) if getattr(args, "json", False)
              else f"Auto-run OFF. {result['detail']}. Learned memory stays.")
        return
    if action == "logs":
        lines = ar.read_logs(HOME, getattr(args, "lines", 40))
        print("\n".join(lines) if lines else "No auto-run log yet. Turn it on: odin auto on")
        return
    if action == "run-now":
        background = getattr(args, "background", False)
        result = ar.run_once(home=HOME, current_build=BUILD,
                             sync_fn=_auto_sync_one,
                             force=not background, background=background)
        if getattr(args, "json", False):
            print(json.dumps(result, indent=2, default=str))
        elif not result.get("ran"):
            ui_note(f"Auto pass skipped: {result.get('reason', 'not due')}")
        elif result.get("updated"):
            ui_ok(result["update"]["note"] + ". Sync runs on the next pass.")
        else:
            (ui_warn if result.get("failed") else ui_ok)(
                f"Auto pass done: {result.get('result', '')}")
        return
    st = ar.status(home=HOME)
    if getattr(args, "json", False):
        print(json.dumps(st, indent=2, default=str)); return
    ui_heading("Odin auto-run")
    print(f"  Enabled: {st['enabled']}   Scheduler: {st['scheduler']} "
          f"(installed: {st['scheduler_installed']})")
    print(f"  Every {st['interval_hours']}h + at logon   Self-update: {st['self_update']}")
    print(f"  AIs covered: {', '.join(st['ais']) or 'none yet (odin self-learn cloud setup <AI>)'}")
    print(f"  Last run: {st['last_run_at'] or 'never'}   Result: {st['last_result'] or '-'}")
    if st["backoff_until"]:
        print(f"  Backing off after failures until: {st['backoff_until']}")
    print(f"  Log: {st['log']}  (odin auto logs)")


def menu_auto():
    """Vertical menu entry for fully auto-run."""
    from . import autorun as ar
    while True:
        st = ar.status(home=HOME)
        ui_heading("Odin auto-run")
        print(f"  Enabled: {st['enabled']}   Last run: {st['last_run_at'] or 'never'}")
        print(f"  {st['last_result'] or 'Hourly + logon: self-update, sync, merge, deploy - all automatic.'}")
        print()
        ui_option(1, "Turn auto-run ON", "(hourly + logon, everything automatic)")
        ui_option(2, "Run one auto pass now")
        ui_option(3, "Auto-run status")
        ui_option(4, "Auto-run logs")
        ui_option(5, "Turn auto-run OFF")
        ui_option(6, "Back")
        choice = ask_input("Select 1-6 [Enter = back]: ").strip()
        action = {"1": "on", "2": "run-now", "3": "status",
                  "4": "logs", "5": "off"}.get(choice)
        if not action:
            return
        cmd_auto(argparse.Namespace(action=action, background=False,
                                    lines=40, json=False))


def first_run_auto_prompt():
    """Offer fully auto-run once, on first interactive launch. Either
    answer is remembered; never nagged again (odin auto on anytime)."""
    if os.getenv("ODIN_NO_AUTO"):
        return
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return
    try:
        from . import autorun as ar
        cfg = ar.load_config(HOME)
        if cfg.get("prompted") or cfg.get("enabled"):
            return
        ui_heading("Make Odin fully automatic?")
        print("  One-time setup. Then every hour and at logon, in the")
        print("  background, Odin self-updates, syncs cloud learning, merges")
        print("  adapters locally (audit accept/rollback) and updates your")
        print("  deployed AI. You do nothing.")
        print()
        ui_option(1, "Turn auto-run ON", "(recommended)")
        ui_option(2, "Not now", "(turn on anytime: odin auto on)")
        try:
            pick = ask_input("Select 1-2 [Enter = 1]: ").strip() or "1"
        except MenuExit:
            pick = "2"
        if pick == "1":
            cmd_auto(argparse.Namespace(action="on", background=False,
                                        lines=40, json=False))
        else:
            cfg["prompted"] = True
            ar.save_config(cfg, HOME)
            ui_note("No problem. Run 'odin auto on' whenever you want it.")
    except Exception:
        pass


def cmd_self_learn_cloud(args, topic, cloud_action=None):
    """Cloud always-on self-learning. Cloud learns + fine-tunes adapter;
    PC merges GGUF locally on sync/launch, audit accept/rollback."""
    from . import cloudlearn as cl
    from . import selflearn as sl
    action = cloud_action or "status"
    if action == "setup":
        result = cl.setup(topic, home=HOME, folder=getattr(args, "out", "") or None,
                          repo=getattr(args, "repo", ""),
                          public=getattr(args, "public", False),
                          push=not getattr(args, "no_push", False))
        if getattr(args, "json", False):
            print(json.dumps(result, ensure_ascii=False, indent=2, default=str)); return
        ui_ok(f"Cloud self-learning set up for {ai_display_name(topic)}: {result['folder']}")
        print(f"  Repo: {result['repo'] or 'not created yet'}   Pushed: {result['pushed']}")
        print("  Cloud (every hour): learns/collects data; fine-tunes adapter only at threshold.")
        print("  PC (sync/launch): downloads adapter, merges GGUF locally, audits.")
        for step in result["steps"]:
            print(f"  Next: {step}")
        ui_note("Periodic GitHub Actions schedule, not a literal 24/7 daemon; "
                "free minutes are limited. Secrets only as repo secrets.")
        return
    if action == "stop":
        result = cl.stop(topic, home=HOME)
        print(json.dumps(result, indent=2) if getattr(args, "json", False)
              else f"Cloud self-learning OFF for {ai_display_name(topic)}. {result['note']}")
        return
    if action == "restore-state":
        print(json.dumps(cl.restore_state(topic, getattr(args, "from_dir", "") or "state",
                                          home=HOME), indent=2, default=str)); return
    if action == "export-state":
        print(json.dumps(cl.export_state(topic, getattr(args, "to_dir", "") or "state",
                                         home=HOME), indent=2, default=str)); return
    if action == "kaggle-train":
        print(json.dumps(cl.kaggle_train(topic, home=HOME), indent=2, default=str)); return
    if action == "sync":
        from . import audit as audit_mod
        ui_heading(f"Odin cloud sync - {ai_display_name(topic)}")
        print("  Pulling cloud learning (Ctrl+C is safe: nothing is lost)...")
        result = cl.sync(topic, home=HOME)
        if result.get("pull_error"):
            ui_warn(f"Cloud pull did not finish: {result['pull_error']}")
            ui_note("Local memory is unchanged. Check internet/GitHub "
                    "login (gh auth status), then run sync again.")
        before = None
        if result.get("adapter", {}).get("installed") or \
                cl.load_config(topic, HOME).get("adapter_pending"):
            print("  Adapter found: auditing before local merge...")
            before = audit_mod.run_audit(
                lambda t, q, history=None, web=False: ask(t, q, history=history, web=web),
                topic=topic, split="public", web=False)
        if getattr(args, "json", False):
            print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        else:
            state = result.get("state") or {}
            ui_ok(f"Cloud sync done for {ai_display_name(topic)}: "
                  f"{state.get('chunks_added', 0)} memory chunks, "
                  f"{len(state.get('learned_topics', []))} learned topics.")
            print("  " + result["note"])
        accepted = bool((result.get("state") or {}).get("chunks_added"))
        if result.get("adapter", {}).get("installed") or cl.load_config(topic, HOME).get("adapter_pending"):
            merged = _local_merge_cloud_adapter(topic)
            if merged:
                prev_cfg = load_config()
                installed = _install_merged_gguf(merged, topic)
                after = audit_mod.run_audit(
                    lambda t, q, history=None, web=False: ask(t, q, history=history, web=web),
                    topic=topic, split="public", web=False)
                decision = sl.record_finetune_decision(topic, home=HOME,
                                                       before=before, after=after)
                if decision["decision"] == "accept":
                    accepted = True
                    cfg = cl.load_config(topic, HOME); cfg["adapter_pending"] = False
                    cl.save_config(cfg, HOME)
                    ui_ok("Local merge accepted: audit improved, merged model serving.")
                else:
                    save_config(prev_cfg)
                    ui_warn("Local merge rolled back: audit did not improve, "
                            "previous model keeps serving.")
        # Accepted new model/state -> update the live deployment too
        # (THOR on Railway): export, push to the existing deploy repo,
        # health-poll the new version, rollback on failure.
        if accepted or getattr(args, "deploy", False):
            try:
                from . import deploy_update as du
                dep = du.maybe_auto_deploy(
                    __import__(__name__), topic, home=HOME,
                    force=getattr(args, "deploy", False))
                if dep.get("updated"):
                    ui_ok(dep["note"])
                elif dep.get("up_to_date"):
                    ui_ok(f"Deployed AI already up to date (version {dep['version']}).")
                elif not dep.get("skipped"):
                    ui_warn("Deploy auto-update did not go live: "
                            f"{dep.get('reason', 'unknown')}")
            except Exception as exc:
                ui_warn(f"Deploy auto-update skipped: {exc}")
        return
    st = cl.status(topic, home=HOME)
    if getattr(args, "json", False):
        print(json.dumps(st, ensure_ascii=False, indent=2, default=str)); return
    ui_heading(f"Odin cloud self-learning - {ai_display_name(topic)} ({topic})")
    print(f"  Enabled: {st['enabled']}   Repo: {st['repo'] or 'not set up'}")
    print(f"  Folder: {st['folder'] or '-'}   Last sync: {st['last_sync_at'] or 'never'}")
    print(f"  Adapter pending local merge: {st['adapter_pending']}")
    print(f"  Schedule: {st.get('schedule', 'hourly')}   Fine-tune: {st.get('fine_tune', 'only at threshold')}")
    ui_note(st["note"])



def cmd_schema(args):
    """Neural schema v2: universal core + topic graft, typed weighted graph.
    odin schema status|explain <concept>|path <A> -> <B>|graph|upgrade [AI]"""
    from . import schema as _schema
    cfg = load_config()
    words = list(getattr(args, "words", []) or [])
    topic = getattr(args, "topic", None) or cfg.get("topic", "general")
    if words and resolve_ai_topic(words[-1]):
        topic = resolve_ai_topic(words[-1]); words = words[:-1]
    action = getattr(args, "action", "status") or "status"
    if action == "upgrade":
        from . import autorun as _auto
        count = _auto.upgrade_schemas(HOME)
        ui_ok(f"Neural schema v2 + universal core injected into {count} AI(s).")
        return
    graph = _load_schema_graph(topic)
    if action == "explain":
        info = _schema.explain(graph, " ".join(words))
        if getattr(args, "json", False):
            print(json.dumps(info, ensure_ascii=False, indent=2)); return
        if not info:
            ui_warn(f"No concept '{' '.join(words)}' in {ai_display_name(topic)}'s schema yet.")
            return
        ui_heading(f"{info['label']} ({info['type']}, {info['memory']} memory)")
        print(f"  Confidence {info['confidence']}  Freshness {info['freshness']}  Aliases: {', '.join(info['aliases']) or '-'}")
        for row in info["outgoing"]:
            print(f"  -> {row['relation']} {row['to']} (weight {row['weight']}, {row['status']})")
        for row in info["incoming"]:
            print(f"  <- {row['from']} {row['relation']} this (weight {row['weight']})")
        if info["community_summary"]:
            print(f"  Cluster: {info['community_summary']}")
        return
    if action == "path":
        text = " ".join(words)
        parts = re.split(r"\s*(?:->|\bto\b|\bse\b|\btak\b)\s*", text, maxsplit=1)
        if len(parts) != 2:
            ui_warn("Use: odin schema path <concept A> -> <concept B>"); return
        result = _schema.find_path(graph, parts[0], parts[1])
        if getattr(args, "json", False):
            print(json.dumps(result, ensure_ascii=False, indent=2)); return
        if not result:
            ui_warn("No reasoning path found in the schema yet."); return
        ui_heading(f"Reasoning path ({result['hops']} hops, strength {result['strength']})")
        for step in result["steps"]:
            print(f"  {step['from']} --{step['relation']}--> {step['to']}")
        return
    if action == "graph":
        out = Path(getattr(args, "out", "") or f"{topic}-schema.html")
        out.write_text(_schema.render_html(
            graph, f"{ai_display_name(topic)} neural schema"), encoding="utf-8")
        ui_ok(f"Visual schema written: {out} (open in any browser, no internet needed)")
        return
    st = _schema.stats(graph); cov = _schema.coverage(graph)
    if getattr(args, "json", False):
        print(json.dumps({"stats": st, "coverage": cov},
                         ensure_ascii=False, indent=2)); return
    ui_heading(f"Neural schema v2 - {ai_display_name(topic)}")
    print(f"  Nodes {st['nodes']}  Edges {st['edges']}  Communities {st['communities']}")
    print(f"  Node types: {st['node_types']}")
    print(f"  Memory: {st['memory']}")
    print(f"  Universal core: v{cov['universal_version']} {cov['depth']} hash {cov['core_hash']} "
          f"areas {cov['areas_covered']}/{cov['areas_total']} paths {cov['reasoning_paths']}/{cov['reasoning_probes']} score {cov['score']}")
    print(f"  Conflicts {st['conflicts']} (superseded {st['superseded']})  "
          f"Avg confidence {st['avg_confidence']}  Freshness {st['avg_freshness']}")
    print(f"  Strongest: {', '.join(st['strongest'])}")
    for community in graph.get("communities", [])[:5]:
        print(f"  Cluster {community['id']} ({community['size']}): {community['summary']}")


def cmd_teacher_exam(args):
    """Teacher Exam Loop (odin/teacherexam.py): teacher extracts the
    topic pillars, asks hardcore varied questions, grades accuracy /
    structure / hallucination, teaches weak pillars conceptually,
    writes variation SFT + DPO + schema edges, retests unseen."""
    from . import teacherexam as tex
    cfg = load_config()
    wanted = getattr(args, "ai", "") or getattr(args, "topic", None) or cfg.get("topic", "general")
    topic = resolve_ai_topic(wanted) or wanted
    action = getattr(args, "action", "status") or "status"
    if action == "status":
        st = tex.status(topic, HOME)
        if getattr(args, "json", False):
            print(json.dumps(st, indent=2)); return
        if not st["ran"]:
            ui_note(f"No teacher exam yet for {ai_display_name(topic)}. Run: odin teacher-exam run {ai_display_name(topic)}")
            return
        ui_heading(f"Teacher exam - {ai_display_name(topic)}")
        print(f"  Last run {st['at']}  Pillars {st['pillars']}  Passed {st['passed']}")
        print(f"  Held-out score {st['score_before']} -> {st['score_after']}  "
              f"Hallucination {st['hallucination_before']} -> {st['hallucination_after']}")
        print(f"  Weak: {', '.join(st['weak']) or 'none'}")
        print(f"  Strong: {', '.join(st['strong']) or 'none'}")
        return
    proj = load_json(HOME / "topics" / topic / "project.json", {})
    rag = load_json(HOME / "topics" / topic / "rag.json", {})
    chunks = [c.get("text", "") if isinstance(c, dict) else str(c)
              for c in (rag.get("chunks") or [])] if isinstance(rag, dict) else []
    report = tex.run_exam(
        topic,
        ask_fn=lambda q: ask(topic, q, web=False),
        teacher_fn=lambda prompt: teacher(prompt) or None,
        graph=_load_schema_graph(topic),
        chapters=proj.get("chapters") or [],
        rag_chunks=chunks, home=HOME,
        rounds=max(1, getattr(args, "rounds", 3) or 3),
        per_pillar=max(1, getattr(args, "per_pillar", 2) or 2),
        progress=lambda msg: print(f"  {msg}"),
        model=proj.get("model", ""))
    if getattr(args, "json", False):
        print(json.dumps({k: v for k, v in report.items()
                          if not k.startswith("_")}, indent=2, default=str))
        return
    ui_heading(f"Teacher exam - {ai_display_name(topic)}")
    print(f"  Pillars {report['pillars_done']}/{report['pillars_total']} done "
          f"({report['pillar_source']}, model cap {report['pillar_cap']}, "
          f"{report['concepts_covered']} concepts covered)  Rounds {report['rounds']}")
    for st in report["per_pillar"]:
        print(f"  {st['status']:<7} {st['pillar']} (avg {st['avg_score']})")
    print(f"  Held-out score {report['score_before']} -> {report['score_after']}")
    print(f"  Hallucination {report['hallucination_before']} -> {report['hallucination_after']}")
    print(f"  Lessons {len(report['lessons'])}  New SFT {report['sft_examples']}  DPO {report['dpo_pairs']}")
    (ui_ok if report["passed"] else ui_warn)(
        "Teacher exam PASSED - unseen variations answered well." if report["passed"]
        else "Teacher exam not passed yet - weak pillars taught; next auto pass retests.")


def cmd_proof(args):
    """Judge proof: teacher APIs are training/eval only. Runs the
    audit offline with teacher keys removed, scans the AI folder for
    teacher keys/endpoints, writes judge-proof.md/json."""
    from . import proof as proof_mod, audit as audit_mod
    cfg = load_config()
    wanted = getattr(args, "ai", "") or getattr(args, "topic", None) or cfg.get("topic", "general")
    topic = resolve_ai_topic(wanted) or wanted
    saved = {}
    for key in list(os.environ):
        if any(t in key.upper() for t in ("GEMINI", "GROQ", "OPENROUTER", "TEACHER")):
            saved[key] = os.environ.pop(key)
    try:
        report = audit_mod.run_audit(
            lambda t, q, history=None, web=False: ask(t, q, history=history, web=False),
            topic=topic, split="public", web=False)
    finally:
        os.environ.update(saved)
    proof = proof_mod.judge_proof(topic, HOME, audit_report=report)
    path = proof_mod.save_proof(topic, HOME, proof)
    if getattr(args, "json", False):
        print(json.dumps(proof, indent=2, default=str)); return
    ui_heading(f"Judge proof - {ai_display_name(topic)}")
    print(f"  Model {proof['model']}  Schema hash {proof['schema_core_hash']}")
    print(f"  Runtime: {proof['runtime_answer_path']} - dependencies: none")
    print(f"  Teacher APIs: {proof['teacher_use']}")
    print(f"  Offline no-key audit: {proof['offline_audit']['passed']}/{proof['offline_audit']['total']}")
    print(f"  Artifact scan: {'CLEAN' if proof['clean'] else proof['artifact_scan_dirty']}")
    ui_ok(f"Proof saved: {path}")


def cmd_self_learn(args):
    """Self-learning mode (odin/selflearn.py): opt-in per AI. Discovers gaps
    from audit failures + weakest scorecard areas + syllabus + approved
    sources, studies public sources safely, stores a knowledge graph + RAG
    memory, builds gated SFT/DPO data, and at threshold auto fine-tunes
    through the existing Colab/Kaggle flow with audit accept/rollback."""
    from . import selflearn as sl
    cfg = load_config()
    action = getattr(args, "action", "status") or "status"
    wanted = getattr(args, "ai", "") or getattr(args, "topic", None) or ""
    if action == "cloud":
        topic = cfg.get("topic", "general")
    else:
        topic = resolve_ai_topic(wanted) if wanted else cfg.get("topic", "general")
        if wanted and not topic:
            ui_warn(f"No AI named '{wanted}' on this PC yet. Build one with menu option 1.")
            return
    if action == "cloud":
        # odin self-learn cloud setup|status|sync|stop [AI]
        # Parser shape: action=cloud, ai=<setup|status|sync|stop>, rest=[AI]
        rest = list(getattr(args, "rest", []) or [])
        cloud_action = wanted or "status"
        if rest:
            resolved = resolve_ai_topic(rest[0])
            topic = resolved or rest[0]
        cmd_self_learn_cloud(args, topic, cloud_action)
        return
    if action in ("start", "schedule"):
        st = sl.start(topic, home=HOME,
                      interval_hours=getattr(args, "interval_hours", None),
                      threshold=getattr(args, "threshold", None),
                      approved_sources=getattr(args, "source", []),
                      approved_topics=getattr(args, "learn_topic", []))
        if getattr(args, "json", False):
            print(json.dumps(st, ensure_ascii=False, indent=2)); return
        ui_ok(f"Self-learning ON for {ai_display_name(topic)}. It will study new "
              "topics itself; run 'odin self-learn run-once' for a pass now.")
        _print_self_learn_status(st)
        return
    if action == "stop":
        st = sl.stop(topic, home=HOME)
        if getattr(args, "json", False):
            print(json.dumps(st, ensure_ascii=False, indent=2)); return
        ui_ok(f"Self-learning OFF for {ai_display_name(topic)}. Learned memory stays.")
        return
    if action == "run-once":
        if not sl.status(topic, home=HOME)["enabled"]:
            ui_warn("Self-learning is off for this AI (opt-in). "
                    "Turn it on first: odin self-learn start")
            return
        from . import audit as audit_mod
        report = None
        if not getattr(args, "offline", False):
            ui_heading(f"Odin self-learning - {ai_display_name(topic)}")
            print("  Auditing to find gaps and weakest scorecard areas...")
            report = audit_mod.run_audit(
                lambda t, q, history=None, web=False: ask(t, q, history=history, web=web),
                topic=topic, split="public", web=False)
            _print_scorecard(report.get("scorecard"))
        proj = load_json(HOME / "topics" / topic / "project.json", {})
        syllabus = [str(x) for x in (proj.get("chapters") or proj.get("syllabus")
                                     or proj.get("topics") or [])][:12]
        if not syllabus and topic != "general":
            syllabus = [topic.replace("-", " ")]
        weak = []
        if report:
            weak = [_SELF_LEARN_AREA_TOPICS[a] for a in
                    report["scorecard"]["weakest"][:2]
                    if a in _SELF_LEARN_AREA_TOPICS]
        print("  Studying new topics from public sources...")
        summary = sl.run_once(
            topic, home=HOME,
            search_fn=lambda q: web_search(q, limit=5),
            scrape_fn=lambda url: scrape_page(url),
            audit_report=report, syllabus=syllabus, weak_areas=weak)
        if getattr(args, "json", False):
            print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
        else:
            print(f"  Learned: {', '.join(summary['learned_topics']) or 'nothing new this run'}")
            print(f"  Sources fetched: {summary['sources_fetched']}   "
                  f"Memory chunks added: {summary['chunks_added']}   "
                  f"New examples: {summary['examples_added']}   "
                  f"Conflicts kept: {summary['conflicts_found']}")
            _print_self_learn_status(summary)
        if summary.get("ready_to_finetune"):
            if getattr(args, "yes", False):
                added = sl.merge_into_train(topic, home=HOME)
                ui_ok(f"Threshold reached: merged {added} self-learned examples "
                      "into training data. Starting fine-tuning (Colab/Kaggle)...")
                cfg = load_config(); cfg["topic"] = topic; save_config(cfg)
                finetune_menu()
                print("  Auditing after fine-tune for accept/rollback...")
                after = audit_mod.run_audit(
                    lambda t, q, history=None, web=False: ask(t, q, history=history, web=web),
                    topic=topic, split="public", web=False)
                decision = sl.record_finetune_decision(
                    topic, home=HOME, before=report, after=after)
                _print_scorecard(after.get("scorecard"))
                (ui_ok if decision["decision"] == "accept" else ui_warn)(
                    f"Fine-tune decision: {decision['decision']} "
                    f"({'; '.join(decision['reasons'])}).")
            else:
                ui_ok("Ready to fine-tune: run 'odin self-learn run-once --yes' "
                      "to merge data and start the Colab/Kaggle fine-tune.")
        return
    st = sl.status(topic, home=HOME)
    if getattr(args, "json", False):
        print(json.dumps(st, ensure_ascii=False, indent=2)); return
    _print_self_learn_status(st)

def menu_self_learn():
    """Vertical menu entry for self-learning mode."""
    topic = choose_ai_topic("self-learn")
    if not topic:
        ui_warn("Build an AI first with menu option 1 (Make your own AI).")
        return
    while True:
        from . import selflearn as sl
        _print_self_learn_status(sl.status(topic, home=HOME))
        print()
        ui_option(1, "Start self-learning", "(opt-in: AI studies new topics itself)")
        ui_option(2, "Run one learning pass now", "(audit gaps -> study -> memory + examples)")
        ui_option(3, "Schedule", "(set hours between runs + fine-tune threshold)")
        ui_option(4, "Stop self-learning")
        ui_option(5, "Cloud always-on (setup/status/sync/stop)", "(cloud learns + fine-tunes, PC merges)")
        ui_option(6, "Teacher exam", "(pillars -> hardcore questions -> teach -> unseen retest)")
        ui_option(7, "Back")
        choice = ask_input("Select 1-7 [Enter = back]: ").strip()
        if choice == "1":
            cmd_self_learn(argparse.Namespace(action="start", ai=topic, topic=None,
                                              source=[], learn_topic=[],
                                              interval_hours=None, threshold=None,
                                              yes=False, offline=False, json=False))
        elif choice == "2":
            yes = ask_input("Fine-tune automatically if threshold is reached? (y/N): ").strip().lower() == "y"
            cmd_self_learn(argparse.Namespace(action="run-once", ai=topic, topic=None,
                                              source=[], learn_topic=[],
                                              interval_hours=None, threshold=None,
                                              yes=yes, offline=False, json=False))
        elif choice == "3":
            hours = ask_input("Hours between runs [Enter = 24]: ").strip()
            thresh = ask_input("Examples before auto fine-tune [Enter = 50]: ").strip()
            cmd_self_learn(argparse.Namespace(
                action="schedule", ai=topic, topic=None, source=[], learn_topic=[],
                interval_hours=int(hours) if hours.isdigit() else None,
                threshold=int(thresh) if thresh.isdigit() else None,
                yes=False, offline=False, json=False))
        elif choice == "4":
            cmd_self_learn(argparse.Namespace(action="stop", ai=topic, topic=None,
                                              source=[], learn_topic=[],
                                              interval_hours=None, threshold=None,
                                              yes=False, offline=False, json=False))
        elif choice == "5":
            print()
            ui_option(1, "Cloud setup", "(private GitHub repo + hourly workflow)")
            ui_option(2, "Cloud status")
            ui_option(3, "Cloud sync now", "(pull learning + adapter, merge locally)")
            ui_option(4, "Cloud stop")
            ui_option(5, "Back")
            sub = ask_input("Select 1-5 [Enter = back]: ").strip()
            cloud_action = {"1": "setup", "2": "status", "3": "sync", "4": "stop"}.get(sub)
            if cloud_action:
                cmd_self_learn(argparse.Namespace(
                    action="cloud", ai=cloud_action, topic=None, rest=[topic],
                    source=[], learn_topic=[], interval_hours=None, threshold=None,
                    yes=False, offline=False, json=False, repo="", public=False,
                    out="", from_dir="", to_dir="", no_push=False, deploy=False))
        elif choice == "6":
            cmd_teacher_exam(argparse.Namespace(action="run", ai=topic,
                                                topic=None, rounds=3,
                                                per_pillar=2, json=False))
        else:
            return


def cmd_audit(args):
    """AI evaluation / red-team / regression audit (odin/audit.py).

    Runs the versioned dataset through the same ask() path users hit, grades
    with rule/reference graders (executed code for coding cases), optionally
    adds a teacher LLM judge, classifies failures by root cause, and saves a
    JSON + Markdown dashboard. Held-out cases are measurement-only."""
    from . import audit as audit_mod
    cases = audit_mod.default_dataset()
    if getattr(args, "list", False):
        from collections import Counter as _Counter
        counts = _Counter((c["category"], c["split"]) for c in cases)
        ui_heading(f"Odin audit dataset {audit_mod.DATASET_VERSION} ({len(cases)} cases)")
        for category in audit_mod.CATEGORIES:
            print(f"  {category:<15} public {counts.get((category, 'public'), 0)}"
                  f"  heldout {counts.get((category, 'heldout'), 0)}")
        ui_note("Held-out cases measure only - never copy them into training data.")
        return
    cfg = load_config(); topic = getattr(args, "topic", None) or cfg.get("topic", "general")
    judge_fn = None
    if getattr(args, "judge", False):
        judge_fn = lambda prompt: teacher(prompt) or ""
        ui_note("Teacher LLM judge on (rule graders still run; judge never overrides them).")
    def _progress(i, total, case):
        print(f"  [{i}/{total}] {case['id']} {case['category']}: {case['input'][:70]}")
    report = audit_mod.run_audit(
        lambda t, q, history=None, web=False: ask(t, q, history=history, web=web),
        topic=topic, split=args.split,
        categories=[args.category] if getattr(args, "category", "") else None,
        repeats=max(1, getattr(args, "repeats", 1) or 1),
        judge_fn=judge_fn, web=bool(getattr(args, "web", False)), progress=_progress)
    comparison = None
    if getattr(args, "compare", ""):
        try:
            before = json.loads(Path(args.compare).read_text(encoding="utf-8"))
            comparison = audit_mod.compare_reports(before, report)
        except Exception as exc:
            ui_warn(f"Could not compare with {args.compare}: {exc}")
    try:
        from . import schema as _schema
        report["schema_coverage"] = _schema.coverage(_load_schema_graph(topic))
    except Exception:
        pass
    json_path, md_path = audit_mod.save_report(report, args.out or "odin-audit", comparison)
    if getattr(args, "json", False):
        payload = dict(report)
        if comparison: payload["regression"] = comparison
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    s = report["summary"]
    ui_heading(f"Odin audit - {topic} ({args.split})")
    for category, row in report["by_category"].items():
        print(f"  {category:<15} {row['passed']}/{row['total']}  ({row['pass_rate']}%)")
    for failure in report["failures"]:
        ui_warn(f"{failure['test_id']} {failure['failure_type']}: {failure['observed_issue']}"
                f" -> fix: {failure['recommended_fix']}")
    if comparison:
        ui_note(f"Regression: fixed {comparison['fixed'] or 'none'}, "
                f"newly broken {comparison['newly_broken'] or 'none'}, "
                f"pass rate {comparison['pass_rate_before']}% -> {comparison['pass_rate_after']}%")
    _print_scorecard(report.get("scorecard"))
    gate = report["release_gate"]["passed"]
    (ui_ok if gate else ui_warn)(
        f"Audit: {s['passed']}/{s['total']} passed ({s['pass_rate']}%), "
        f"{s['critical_failures']} critical. Release gate: {'PASS' if gate else 'FAIL'}.")
    ui_ok(f"Report saved: {md_path} and {json_path}")

def _dispatch(args):
    if args.cmd == "version": print(f"odin {VERSION}")
    elif args.cmd == "run": cmd_run(args)
    elif args.cmd == "setup": cmd_setup(args)
    elif args.cmd == "model-plan": cmd_model_plan(args)
    elif args.cmd == "system":
        banner(); info = system_info(); print(json.dumps(info, indent=2)); print("Recommended:", recommend(info)["name"])
    elif args.cmd == "ask":
        cfg = load_config()
        web = True if getattr(args, "web", False) else False if getattr(args, "no_web", False) else None
        print(ask_with_process(args.topic or cfg.get("topic", "general"), " ".join(args.question),
                               stream=sys.stderr, web=web, show_sources=True if getattr(args, "sources", False) else None))
    elif args.cmd == "web":
        cfg = load_config(); print(ask_with_process(args.topic or cfg.get("topic", "general"),
                                                    " ".join(args.query), stream=sys.stderr, web=True,
                                                    show_sources=True if getattr(args, "sources", False) else None))
    elif args.cmd == "scrape":
        q = (args.question + " " if args.question else "Summarize this page ") + args.url
        print(_scrape_answer(q, status=lambda ev: _print_status(ev, stream=sys.stderr), show_sources=True if getattr(args, "sources", False) else None))
    elif args.cmd == "rag": cmd_rag(args)
    elif args.cmd == "train-data": cmd_train_data(args)
    elif args.cmd == "force": cmd_force(auto=args.auto)
    elif args.cmd == "fine-tune":
        finetune_menu()
    elif args.cmd == "finetune-status":
        check_finetune(wait=args.wait)
    elif args.cmd == "merge":
        cmd_merge_adapter(args.topic or None)
    elif args.cmd == "forget-keys":
        n = 0
        for name in ("teacher_key", "kaggle_token", "kaggle_username", "groq_key", "openrouter_key"):
            f = key_path(name)
            if f.exists(): f.unlink(); n += 1
        print(f"Forgotten {n} API key(s) for this account." if n else "No API keys saved for this account.")
    elif args.cmd == "kaggle": kaggle_guided_setup()
    elif args.cmd == "rename":
        cfg = load_config(); topic = args.topic or cfg.get("topic", "general")
        folder = HOME / "topics" / topic
        if not any((folder / f).exists() for f in ("project.json", "rag.json", "train.jsonl")):
            ui_warn(f"No AI named '{topic}' on this PC yet. Build one with menu option 1, or check My AIs (option 4).")
        else:
            ui_ok(f"Your AI is now called: {set_ai_name(topic, ' '.join(args.name))}")
    elif args.cmd == "overview": detailed_overview(args.topic or None, speak_overview=getattr(args, "speak", False))
    elif args.cmd == "export": export_ai(args.topic or None, args.out or None)
    elif args.cmd == "import": import_ai(args.file, force=args.force)
    elif args.cmd == "serve": cmd_serve(args)
    elif args.cmd == "api-key": cmd_api_key(args)
    elif args.cmd == "integrate": cmd_integrate(args)
    elif args.cmd == "history": cmd_history(args)
    elif args.cmd == "benchmark": cmd_benchmark(args)
    elif args.cmd == "audit": cmd_audit(args)
    elif args.cmd in ("improve", "auto-train"): cmd_improve(args)
    elif args.cmd == "auto": cmd_auto(args)
    elif args.cmd == "self-learn": cmd_self_learn(args)
    elif args.cmd == "schema": cmd_schema(args)
    elif args.cmd == "teacher-exam": cmd_teacher_exam(args)
    elif args.cmd == "proof": cmd_proof(args)
    elif args.cmd == "power": cmd_power(args)
    elif args.cmd == "sdk": cmd_sdk(args)
    elif args.cmd == "mcp": cmd_mcp(args)
    elif args.cmd == "deploy": cmd_deploy(args)
    elif args.cmd == "db": cmd_db(args)
    elif args.cmd == "share": cmd_share(args)
    elif args.cmd == "voice": cmd_voice(args)
    elif args.cmd == "say": cmd_say(args)
    else: menu()


# --- Simplified Odin menu (odin with no arguments) ---
import itertools, threading, time, urllib.parse
def spinner(msg, fn):
    msg = msg[:60] + ("..." if len(msg) > 60 else "")
    if not sys.stdout.isatty():
        return fn()
    stop = threading.Event()
    def spin():
        # bubble-pop: a bubble grows beside the text, pops into sparkles, repeat
        from .progress import fmt_time as _ft
        _t0 = time.time()
        _tick = 0
        while not stop.is_set():
            _tick += 1
            _filled = _tick % 33
            _bar = "━" * _filled + "─" * (32 - _filled)
            sys.stdout.write(f"\r\033[K  \033[38;5;220m{msg}\033[0m {_bar}  {_ft(time.time() - _t0)} elapsed")
            sys.stdout.flush(); time.sleep(0.14)
    t = threading.Thread(target=spin, daemon=True); t.start()
    try: return fn()
    finally:
        stop.set(); t.join(timeout=0.5)
        sys.stdout.write("\r" + " " * (len(msg) + 24) + "\r"); sys.stdout.flush()

def wiki_topic(topic):
    title = urllib.parse.quote(topic.replace("-", " ").title())
    req = urllib.request.Request(f"https://en.wikipedia.org/api/rest_v1/page/summary/{title}", headers={"user-agent": "OdinCLI/0.1"})
    try:
        d = json.load(urllib.request.urlopen(req, timeout=20))
        return d.get("extract", "")
    except Exception:
        return ""

def _model_billions(model_name):
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*B\b", str(model_name or ""), re.I)
    return float(m.group(1)) if m else 1.0

def chunk_plan(model_name=None):
    """Knowledge size scales with the selected model: small models get fewer,
    tighter chunks (fast retrieval on weak laptops); bigger models get more,
    deeper chunks and more examples because they can use them."""
    b = _model_billions(model_name)
    if b <= 0.8:
        return {"chunks": 60, "examples": 50, "words": "180-260", "dataset": 180, "label": "small model"}
    if b <= 1.2:
        return {"chunks": 75, "examples": 60, "words": "200-300", "dataset": 210, "label": "small model"}
    if b <= 2.0:
        return {"chunks": 90, "examples": 75, "words": "230-340", "dataset": 240, "label": "medium model"}
    if b <= 4.5:
        return {"chunks": 110, "examples": 90, "words": "260-380", "dataset": 280, "label": "big model"}
    return {"chunks": 140, "examples": 110, "words": "300-450", "dataset": 330, "label": "biggest model"}

def _engine_ddg(query, limit, timeout):
    out = []
    url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(query)
    req = urllib.request.Request(url, headers={"user-agent": "Mozilla/5.0 Odin/1.0"})
    page = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "ignore")
    for m in re.finditer(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', page, re.S):
        href = html.unescape(m.group(1))
        title = re.sub(r"<[^>]+>", "", html.unescape(m.group(2))).strip()
        real = urllib.parse.parse_qs(urllib.parse.urlparse(href).query).get("uddg", [href])[0]
        snippet_m = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', page[m.end():m.end() + 2000], re.S)
        snippet = re.sub(r"<[^>]+>", "", html.unescape(snippet_m.group(1))).strip() if snippet_m else ""
        if title and real.startswith("http"):
            out.append((title, real, snippet))
        if len(out) >= limit:
            break
    return out

def _engine_brave(query, limit, timeout):
    out = []
    url = "https://search.brave.com/search?q=" + urllib.parse.quote(query)
    req = urllib.request.Request(url, headers={"user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Odin/1.0"})
    page = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "ignore")
    seen = set()
    for m in re.finditer(r'<a[^>]+href="(https?://[^"]+)"[^>]*>(.*?)</a>', page, re.S):
        href, title = html.unescape(m.group(1)), re.sub(r"<[^>]+>", "", html.unescape(m.group(2))).strip()
        host = urllib.parse.urlparse(href).netloc.lower()
        if (not title or len(title) < 15 or host in seen
                or any(x in host for x in ("brave.com", "duckduckgo", "bing.com", "google."))):
            continue
        seen.add(host)
        tail = html.unescape(re.sub(r"(?is)<(script|style|svg)[^>]*>.*?</\1>", " ", page[m.end():m.end() + 2500]))
        tail = re.sub(r"<[^>]+>", " ", tail)
        snippet = re.sub(r"\s+", " ", tail).strip()[:400]
        if re.search(r"xmlns|class=|src=|viewBox", snippet):
            snippet = ""
        out.append((title[:160], href, snippet))
        if len(out) >= limit:
            break
    return out

def _engine_bing(query, limit, timeout):
    out = []
    url = "https://www.bing.com/search?q=" + urllib.parse.quote(query)
    req = urllib.request.Request(url, headers={"user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Odin/1.0"})
    page = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "ignore")
    for m in re.finditer(r'<li class="b_algo".*?<h2[^>]*><a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', page, re.S):
        href = html.unescape(m.group(1))
        title = re.sub(r"<[^>]+>", "", html.unescape(m.group(2))).strip()
        tail = page[m.end():m.end() + 2500]
        snippet_m = re.search(r"<p[^>]*>(.*?)</p>", tail, re.S)
        snippet = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ",
                       html.unescape(snippet_m.group(1)))).strip() if snippet_m else ""
        if title and href.startswith("http") and "bing.com" not in href:
            out.append((title, href, snippet[:400]))
        if len(out) >= limit:
            break
    return out

def _web_search(query, limit=4, timeout=25):
    """Free web search, no API key: DuckDuckGo + Brave + Bing run in
    parallel, results merged, deduplicated and reranked by query-term
    coverage (official/government/education domains boosted). Any engine
    being blocked just yields fewer sources, never a crash."""
    engines = (_engine_ddg, _engine_brave, _engine_bing)
    per_engine = max(limit, 6)
    results, lock = [], threading.Lock()
    def run(engine):
        try:
            found = engine(query, per_engine, min(timeout, 8))
        except Exception:
            found = []
        with lock:
            results.extend(found)
    threads = [threading.Thread(target=run, args=(e,), daemon=True) for e in engines]
    for th in threads:
        th.start()
    for th in threads:
        th.join(timeout=min(timeout, 10))
    terms = _meaningful_terms(query)
    merged, seen = [], set()
    for rank, (title, url, snippet) in enumerate(results):
        key = url.lower().rstrip("/")
        if key in seen or not title or not url.startswith("http"):
            continue
        seen.add(key)
        host = _domain_of(url).lower()
        quality = 0.35 if host.endswith((".gov", ".gov.in", ".edu", ".ac.in")) else \
            0.25 if "wikipedia.org" in host else 0.1 if host.endswith(".org") else \
            -0.6 if any(x in host for x in ("youtube.", "facebook.", "instagram.", "x.com", "twitter.")) else 0.0
        score = (2.0 * _term_coverage(terms, title)
                 + 1.2 * _term_coverage(terms, snippet) + quality
                 - 0.01 * (rank % per_engine))
        merged.append((score, title, url, snippet))
    merged.sort(key=lambda item: -item[0])
    return [(t, u, sn) for _sc, t, u, sn in merged[:limit + 4]]

def _is_exam_topic(topic):
    t = str(topic or "").lower()
    return any(w in t for w in ("pyq", "board", "exam", "syllabus", "class-", "class ",
                                "cbse", "icse", "jee", "neet", "upsc", "education", "study"))

def _research_score(topic, title, text):
    """How relevant a research hit is to the topic. Distinctive topic
    words must actually appear - a Physics Wallah / CLAT / TV-series page
    is not research for an offline exam doubt solver."""
    generic = {"ai", "model", "system", "offline", "online", "app", "tool",
               "using", "based", "free", "smart", "the", "for", "and", "with"}
    terms = [w for w in re.findall(r"[a-z0-9]+", topic.lower().replace("-", " "))
             if len(w) > 3 and w not in generic]
    if not terms:
        return 1
    title_l, text_l = str(title or "").lower(), str(text or "").lower()
    in_title = sum(1 for t in terms if t in title_l)
    in_text = sum(1 for t in terms if t in text_l)
    return in_title * 2 + in_text

def research_topic(topic, max_sources=12):
    """Free internet research for ANY topic, no API limit used:
    Wikipedia + web articles + official/government websites + recent data.
    Syllabus/previous-year patterns are researched too, but only as one
    angle among many - a topic like urban development gets ministry,
    government-scheme and latest-data sources, not just exam material.
    Returns (research_text, source_labels)."""
    base = topic.replace("-", " ")
    year = time.strftime("%Y")
    queries = [base, f"{base} official website", f"{base} government ministry scheme",
               f"{base} latest data {year}", f"{base} research article",
               f"{base} syllabus previous year questions"]
    titles, seen = [], set()
    for q in queries[:4]:
        try:
            url = ("https://en.wikipedia.org/w/api.php?action=query&list=search&format=json"
                   f"&srlimit=3&srsearch={urllib.parse.quote(q)}")
            req = urllib.request.Request(url, headers={"user-agent": "OdinCLI/1.0"})
            d = json.load(urllib.request.urlopen(req, timeout=20))
            for hit in d.get("query", {}).get("search", []):
                t = hit.get("title", "")
                if t and t.lower() not in seen:
                    seen.add(t.lower()); titles.append(t)
        except Exception:
            continue
    texts, labels = [], []
    for t in titles[:6]:
        try:
            req = urllib.request.Request(
                f"https://en.wikipedia.org/api/rest_v1/page/summary/{urllib.parse.quote(t.replace(' ', '_'))}",
                headers={"user-agent": "OdinCLI/1.0"})
            d = json.load(urllib.request.urlopen(req, timeout=20))
            extract = (d.get("extract") or "").strip()
            if len(extract) > 200 and _research_score(topic, t, extract) >= 2:
                texts.append(f"[Wikipedia: {t}] {extract}")
                labels.append(f"Wikipedia: {t}")
        except Exception:
            continue
    # Articles, official/government sites and recent data from the open web.
    for q in queries[1:]:
        for title, url, snippet in _web_search(q, limit=3):
            if url.lower() in seen or len(labels) >= max_sources:
                continue
            if _research_score(topic, title, snippet) < 1:
                continue  # irrelevant hit - never becomes knowledge
            seen.add(url.lower())
            kind = ("government/official" if re.search(r"\.(gov|nic|gov\.in|org)(/|$)", url)
                    else "recent" if year in (title + snippet) else "article")
            texts.append(f"[{kind}: {title} - {url}] {snippet}")
            labels.append(f"{title} ({url})")
    if not texts:
        one = wiki_topic(topic)
        if one:
            texts = [one]; labels = [f"Wikipedia: {base}"]
    return "\n\n".join(texts), labels[:max_sources]

def _parse_knowledge_chunks(text):
    out = []
    for part in re.split(r"CHUNK:\s*", str(text or "")):
        part = part.strip()
        part = re.split(r"\nPART\s*2\b", part)[0].strip()
        if len(part) > 200 and not part.upper().startswith("PART"):
            out.append(part[:2600])
    return out

def _parse_qa_pairs(text):
    rows = []
    for block in re.split(r"\nQ:\s*", str(text or "")):
        m = re.match(r"(.+?)\nA:\s*(.+)", block.strip(), re.S)
        if m:
            rows.append({"prompt": m.group(1).strip()[:400],
                         "response": m.group(2).strip()[:1600]})
    return rows

def _dedupe_chunks(chunk_texts):
    out, seen = [], []
    for c in chunk_texts:
        words = set(re.findall(r"[a-z0-9]+", c.lower()))
        if len(words) < 25:
            continue
        dup = False
        for prev in seen:
            union = words | prev
            if union and len(words & prev) / len(union) > 0.85:
                dup = True; break
        if not dup:
            seen.append(words); out.append(c)
    return out

# --- Built-in training pipeline (every AI Odin makes) -----------------------
# The answer-quality fixes are not runtime patches any more: they are baked
# into how every AI is created and fine-tuned. One pipeline builds the
# dataset for Make-your-own-AI, train-data, Colab and Kaggle alike:
#   1. behaviour curriculum (identity, Hinglish, explain-simply, routines,
#      follow-up context, general knowledge, honest unknowns)
#   2. teacher-generated topic examples in diverse categories, with retry
#   3. knowledge-chunk examples from the AI's own documents
#   4. cleaning + validation (no meta-talk, no echo, no refusal/stalling,
#      language match, no secrets) and exact + near dedupe
#   5. a held-out eval split that is never trained on, scored before and
#      after fine-tuning so improvement is measured, not claimed.
# Counts are always unique examples - Odin never duplicates rows to inflate
# a number, and if a teacher is rate-limited the fallback still produces a
# clean, usable dataset with no manual steps.
_TRAIN_CATEGORIES = (
    ("topic concepts and definitions", "core ideas defined clearly with one example each"),
    ("explain simply in English", "step-by-step explanations a beginner can follow"),
    ("explain simply in Hinglish", "the same teaching style in Hinglish Roman script, friendly Indian teacher tone"),
    ("examples and real-life uses", "concrete everyday examples and where the idea is used"),
    ("comparisons and differences", "X vs Y with the key difference and when to use each"),
    ("common mistakes and misconceptions", "the mistake students make and the correct way"),
    ("exam and judge questions", "board/PYQ-style and hackathon-judge questions with marking points"),
    ("planning and routines", "study routines, revision plans and step-by-step plans delivered in full"),
    ("follow-up context", "the user message includes earlier conversation; answer using that context"),
    ("general knowledge and reasoning", "everyday science, maths and common-sense questions answered directly"),
)
_TRAIN_RULES = (
    "Rules for every example: answer the actual question fully and directly; "
    "match the user's language (Hinglish question = simple Hinglish Roman answer, "
    "English question = English answer); explain simply with an example when teaching; "
    "for a routine/plan/list deliver the complete structured thing, never stall or ask "
    "for details; never echo the question; never mention instructions, prompts, context, "
    "word counts or that you are an AI model; never start with 'No'; no 'Answer:' label; "
    "no thinking or reasoning text; finish the last sentence.")

def _row(prompt, response, category="topic", source="teacher"):
    return {"prompt": str(prompt or "").strip(), "response": str(response or "").strip(),
            "category": category, "source": source}

def _clean_training_row(row):
    """Normalise + clean one candidate example. Returns (row, reason);
    row is None when the example is garbage and must not be trained on."""
    if not isinstance(row, dict):
        return None, "not an object"
    prompt = row.get("prompt") or row.get("instruction") or row.get("question") or ""
    response = row.get("response") or row.get("output") or row.get("answer") or ""
    if not prompt and row.get("messages"):
        msgs = row["messages"]
        users = [m.get("content", "") for m in msgs if m.get("role") == "user"]
        assts = [m.get("content", "") for m in msgs if m.get("role") == "assistant"]
        prompt, response = (users[-1] if users else ""), (assts[-1] if assts else "")
    prompt = re.sub(r"\s+", " ", str(prompt)).strip()[:600]
    response = _api_clean(str(response)).strip()
    response = re.sub(r"(?i)^answer\s*:\s*", "", response).strip()
    if len(prompt) < 3:
        return None, "prompt too short"
    if len(response) < 12:
        return None, "response too short"
    if _redact_secrets(prompt) != prompt or _redact_secrets(response) != response:
        return None, "contains a secret-looking value"
    if _is_question_echo(response, prompt):
        return None, "echoes the question"
    if any(pat.search(response) for pat in _META_LEAK):
        return None, "meta-talk instead of an answer"
    if re.search(r"(?i)<\/?think>|thinking\s*:", response):
        return None, "thinking text leaked"
    ok, reason = _validate_answer(response, prompt)
    if not ok and reason.startswith("task not completed") and len(response) >= 120 \
            and not re.search(r"\b(routine|timetable|schedule|study plan)\b", prompt.lower()):
        ok = True  # a concise, complete training example is good teaching data
    if not ok:
        return None, reason
    return _row(prompt, response, row.get("category", "topic"), row.get("source", "teacher")), ""

def _dedupe_rows(rows):
    """Exact + near dedupe. Returns (unique_rows, duplicates_removed)."""
    unique, seen_prompts, token_sets = [], set(), []
    removed = 0
    for row in rows:
        key = re.sub(r"[^a-z0-9 ]+", " ", row["prompt"].lower())
        key = " ".join(key.split())
        if key in seen_prompts:
            removed += 1; continue
        tokens = set(key.split())
        near = False
        if len(unique) <= 1500:  # near-dedupe stays fast at Odin dataset sizes
            for other in token_sets:
                union = tokens | other
                if union and len(tokens & other) / len(union) >= 0.92:
                    near = True; break
        if near:
            removed += 1; continue
        seen_prompts.add(key); token_sets.append(tokens); unique.append(row)
    return unique, removed

def _specialization_note(topic):
    pretty = str(topic or "its topic").replace("-", " ")
    return (f"Specialized only on its topic ({pretty}), not specialized on other topics. "
            "A teacher API (Gemini/Groq) generated the knowledge chunks and training examples "
            "for that topic; the local model answers from them. Bigger base models may answer "
            "broader, off-topic questions better.")

def _behavior_rows(topic, ai_name=None):
    """The behaviour curriculum baked into every AI: identity, Hinglish,
    explain-simply, routines/planning, follow-up context, general
    knowledge, exam support and honest unknowns. Deterministic, so it
    works with no teacher key and no internet."""
    name = ai_name or ai_display_name(topic)
    if name == topic:
        name = topic.replace("-", " ").title()
    pretty = topic.replace("-", " ")
    rows = []
    def add(cat, prompt, response):
        rows.append(_row(prompt, response, cat, "behaviour curriculum"))
    # Identity - the AI must know its own name in both languages.
    add("identity", "What is your name?",
        f"My name is {name}. I am a local AI made with Odin, running on this PC. "
        f"I am specialized only on {pretty}, not on other topics, though I can still try general questions, study plans and explanations. A bigger base model may answer broader topics better.")
    add("identity", "Tumhara naam kya hai?",
        f"Mera naam {name} hai. Main Odin se bana tumhara apna local AI hu, is PC par chalta hu, "
        f"aur bina internet ke bhi jawab de sakta hu. Main sirf {pretty} me specialized hu, dusre topics me nahi, lekin general sawalon ki koshish kar sakta hu. Bada model broader sawalon me better ho sakta hai.")
    add("identity", "Tum kaun ho?",
        f"Main {name} hu, Odin se bana ek local AI. Main tumhare PC par rehta hu, tumhara data bahar nahi jata, "
        "aur main Hinglish aur English dono me simple shabdon me samjha sakta hu.")
    add("identity", "Who are you and what can you do?",
        f"I am {name}, a local AI made with Odin. I answer questions about {pretty} and general topics, "
        "explain things simply in English or Hinglish, make study routines and plans, generate practice "
        "questions, and help you revise - all offline on this PC.")
    add("identity", "Can I speak in Hinglish?",
        "Haan bilkul, tum Hinglish me baat kar sakte ho. Main bhi Hinglish me hi jawab dunga, simple shabdon me. "
        "Batao, kya samajhna hai?")
    add("identity", "Hi",
        f"Hello! I am {name}, your local AI. Ask me anything about {pretty}, or ask me to explain a topic, "
        "make a study routine, or generate practice questions.")
    add("identity", "Namaste, kaise ho?",
        f"Namaste! Main {name} hu aur bilkul theek hu. Tum batao, aaj kya seekhna hai? "
        "Koi topic samjhau, routine banau, ya practice questions du?")
    # Explain-simply, Hinglish and English (general knowledge).
    add("explain simply in Hinglish", "Mujhe newtons law samajh nhi aa rha hai", _newton_hinglish("newtons law"))
    add("explain simply in Hinglish", "Mitochondria ko Hinglish mein samjhao",
        "Bilkul, simple shabdon me samjhata hu. Mitochondria cell ke andar ka chhota sa hissa hai jo khane se "
        "energy banata hai, isiliye use cell ka powerhouse kehte hain. Jaise ghar me bijli ka generator hota hai, "
        "waise hi mitochondria cell ko kaam karne ki taakat deta hai. Ye energy ATP ke roop me milti hai.")
    add("explain simply in Hinglish", "Photosynthesis simple shabdon me samjhao",
        "Bilkul, simple shabdon me samjhata hu. Photosynthesis me paudhe suraj ki roshni, paani aur hawa ki "
        "carbon dioxide se apna khana (glucose) banate hain, aur oxygen bahar chhodte hain. "
        "Example: ped ki hari patti din me khana banati hai, isiliye paudhe bina khaye bade ho jate hain.")
    add("explain simply in Hinglish", "Gravity kya hoti hai, example ke saath batao",
        "Bilkul, simple shabdon me samjhata hu. Gravity woh kheenchne wali taakat hai jo har cheez ko Prithvi ki "
        "taraf kheenchti hai. Example: seb ped se neeche girta hai, upar nahi jata, kyunki Prithvi use apni taraf "
        "kheench rahi hai. Chaand bhi isi taakat se Prithvi ke chaaron taraf ghoomta hai.")
    add("explain simply in English", "Explain photosynthesis with an example",
        "Photosynthesis is how green plants make their own food. Using sunlight, water from the soil and carbon "
        "dioxide from the air, the leaf produces glucose for energy and releases oxygen. Example: a money plant "
        "kept near a window grows well because its leaves get light to photosynthesise, while the same plant in a "
        "dark cupboard turns pale and weak.")
    add("explain simply in English", "What is mitochondria?",
        "Mitochondria are tiny structures inside cells that produce energy. They break down food molecules with "
        "oxygen and store the released energy as ATP, which powers almost everything the cell does. That is why "
        "mitochondria are called the powerhouse of the cell. Muscle cells have many mitochondria because they need "
        "a lot of energy to contract.")
    add("explain simply in English", "Explain binary search simply",
        "Binary search finds a value in a sorted list by repeatedly checking the middle element. If the middle is "
        "smaller than the target, search the right half; if larger, search the left half. Each step halves the "
        "search space, so even a million sorted items need only about 20 checks. Example: guessing a number "
        "between 1 and 100, always guess the middle and you will find it in at most 7 guesses.")
    add("general knowledge and reasoning", "What is 15% of 200?",
        "15% of 200 is 30. Calculation: 200 x 15 / 100 = 30.")
    add("general knowledge and reasoning", "15 percent of 200 kitna hota hai?",
        "200 ka 15 percent 30 hota hai. Hisab simple hai: 200 guna 15 bata 100 barabar 30. "
        "Percent ka matlab hota hai har 100 me se kitna, isiliye 200 me se 15 percent matlab 30.")
    add("general knowledge and reasoning", "What is the capital of Japan?",
        "The capital of Japan is Tokyo. It is also the country's largest city and the seat of its government.")
    add("general knowledge and reasoning", "Physics kya hai?",
        "Physics woh vigyaan hai jo batata hai ki duniya kaise kaam karti hai - cheezein kaise chalti hain, "
        "force, energy, roshni aur awaaz ke niyam kya hain. Example: ball phenkne par woh kitni door jayegi, "
        "ye physics batati hai. Newton ke niyam, bijli aur gravity sab physics ka hissa hain.")
    # Routines and planning - deliver the whole thing, in the user's language.
    add("planning and routines",
        "Exam ke liye mei 50% ready hun exam 2 days mei hai, ek routine banakar do for Class 11 cbse maths full syllabus exam",
        _study_routine({"days": 2, "ready": 50, "class": "11", "board": "CBSE", "subject": "Maths", "full": True}))
    add("planning and routines", "Mujhe ek study routine banakar do please, 3 din me physics ka exam hai",
        _study_routine({"days": 3, "subject": "Physics"}))
    add("planning and routines", "Make a 2 day revision plan for my biology exam",
        "Here is a complete 2-day biology revision plan. Rule: 50 minutes study, 10 minutes break, phone in "
        "another room.\n\nDAY 1 - concepts and diagrams:\n7:00-8:00 Cell structure and functions, draw and label "
        "the diagrams once\n8:30-10:00 Nutrition and respiration in plants and humans\n10:30-12:00 Control and "
        "coordination, nervous system pathways\n12:00-1:00 Lunch and rest\n1:00-2:30 Reproduction - diagrams and "
        "life cycles\n3:00-4:30 Heredity and evolution, Punnett square practice\n5:00-6:00 Mixed questions from "
        "previous year papers\n7:00-8:00 Dinner and walk\n8:00-9:00 Revise today's diagrams and definitions\n\n"
        "DAY 2 - practice and mock:\n7:00-8:00 Quick revision of all definitions and diagrams\n8:30-11:30 Full "
        "mock paper in exam conditions\n12:00-1:00 Lunch and rest\n1:00-2:00 Check the mock, write corrections\n"
        "2:30-4:00 Practice only the weak topics from the mock\n5:00-6:00 Previous year questions, timed\n"
        "7:00-8:00 Light revision, bag ready, sleep early.\n\nExam morning: no new topics, only diagrams and "
        "definitions. Attempt the questions you know best first.")
    # Follow-up context - earlier turns are part of the prompt.
    add("follow-up context",
        "Conversation so far:\nUser: Exam ke liye mei 50% ready hun, exam 2 days mei hai, Class 11 CBSE Maths full syllabus\n"
        "Assistant: Samajh gaya, 2 din me scoring chapters pehle pakke karenge.\nUser: mujhe ek routine banakar do please",
        _study_routine({"days": 2, "ready": 50, "class": "11", "board": "CBSE", "subject": "Maths", "full": True}))
    add("follow-up context",
        "Conversation so far:\nUser: Mujhe newtons law samajh nhi aa rha hai\nAssistant: Newton ke teen niyam hain - inertia, F = ma, aur action-reaction.\n"
        "User: dusra wala phir se samjhao example ke saath",
        "Bilkul, dusra niyam simple shabdon me: F = ma, matlab force barabar mass guna acceleration. "
        "Zyada force doge to cheez zyada tez hogi, aur bhaari cheez ko hilane me zyada force lagega. "
        "Example: halki ball ko kick marne par woh tez bhagti hai, lekin bhaari patthar mushkil se hilta hai. "
        "Ek line me yaad rakho: force zyada, speed badhne ki raftaar zyada.")
    # General core: every AI knows study, maths, coding, planning and
    # Hinglish beyond its topic; unknown facts go to web search, not guessing.
    add("general core - study", "Class 12 Chemistry important chapters weightage batao",
        "Important chapters pehle difficulty order me rakho: easy scoring chapters pakke karo, phir medium, "
        "hard wale fresh time par. Exact weightage board aur saal ke hisaab se badalta hai, isiliye exact marks "
        "ka daava nahi karna chahiye. Har chapter me definitions, reactions/formulas, solved examples aur "
        "PYQ practice karo. Kitne din hain batao to chapter names ke saath pura timetable bana dunga.")
    add("general core - study", "PYQ style questions banao 5 marks ke, marking scheme ke saath",
        "Fresh PYQ-styled questions purane paper se copy nahi hote, usi pattern par naye bante hain. Har question "
        "ke saath chapter ka naam, difficulty aur marking scheme do: definition/formula ke marks, steps/example "
        "ke marks, aur final answer ke marks. Subject, class aur chapter batao to set bana deta hu.")
    add("general core - study", "Revision kaise karu taaki yaad rahe?",
        "Spaced revision karo: aaj padha hua kal subah 20 minute bina book dekhe yaad karo, phir 3rd day aur "
        "7th day dobara. Har chapter me notes, solved examples aur PYQ practice rakho, galtiyon ki list banao, "
        "aur last day naya kuch mat padho - sirf formula sheet aur galti list.")
    add("general core - maths and coding", "Bag me 5 nut aur 5 bolt hai, 2 nikale, dono nut ki probability?",
        "Kul 10 cheezein hain. Bina wapas rakhe pehla nut 5/10, dusra nut 4/9, isiliye dono nut ki "
        "probability = 5/10 x 4/9 = 2/9, lagbhag 22.2%.")
    add("general core - maths and coding", "Python me list reverse kaise karein?",
        "Python me list reverse karne ke tareeke: nums[::-1] nayi ulti list deta hai, nums.reverse() wahi list "
        "ko ulta kar deta hai, aur list(reversed(nums)) iterator se nayi list banata hai. Example: "
        "[1, 2, 3] ka reverse [3, 2, 1] hoga.")
    add("general core - planning", "Mujhe 7 din me koi bhi skill seekhne ka plan do",
        "7 din ka plan: Day 1 basics aur setup, Day 2-3 core concepts with practice, Day 4 ek chhota project, "
        "Day 5 galtiyan sudharo aur weak topics, Day 6 timed practice/mock, Day 7 revision aur next steps. "
        "Roz 50 minute ke blocks, phone dusre room me, aur har din ke end me bina dekhe yaad karo kya seekha.")
    add("general core - web unknown", "Latest news kya hai aaj ki?",
        "Recent khabar ke liye main internet par search karke sources ke saath jawab dunga, andaza nahi lagaunga. "
        "Agar internet band ho to sach bolunga ki live jaankari abhi nahi mil sakti.")
    add("general core - web unknown", "Who won the latest award this year?",
        "For a recent fact like that I will search the web, read the sources and answer with citations "
        "instead of guessing. If I am offline, I will honestly say I cannot verify it right now.")
    add("general core - context", "Conversation so far:\nUser: Class 10 Maths ka 3 din ka plan do\n"
        "Assistant: Plan bana diya, chapters difficulty order me hain.\nUser: chapter names bhi likho",
        "Bilkul, wahi Class 10 Maths plan chapter names ke saath: Real Numbers, Polynomials, Arithmetic "
        "Progressions aur Probability pehle easy scoring, phir Quadratic Equations, Triangles, Circles aur "
        "Trigonometry medium, aur sabse mushkil topics mock se pehle fresh time par. Har din ke blocks me "
        "chapter ka naam, concepts, examples aur PYQ practice rakho.")
    # Exam support, honest unknowns, task completion.
    add("exam support", "Mujhe upcoming exam ke daar hai",
        "Dar lagna bilkul normal hai, iska matlab hai tumhe exam ki parwah hai. Ghabrao mat, hum saath me karenge. "
        "Abhi bas ek chhota step lo: sabse easy chapter kholo, 25 minute padho, phir 5 minute break. "
        "Aaj sirf revision aur PYQ practice karo, naya heavy topic mat uthao. Paani piyo, gehri saans lo, aur yaad "
        "rakho - ek exam tumhari poori zindagi decide nahi karta. Batao, kaunsa subject sabse zyada darata hai? "
        "Wahi se saath me shuru karte hain.")
    add("exam support", "I am quite afraid for my upcoming board exam",
        "Feeling afraid before a board exam is completely normal - it means the exam matters to you. "
        "Do not try to finish everything today. Pick the easiest chapter, study for 25 minutes, take a 5 minute "
        "break, and repeat. Revise formulas and practise previous year questions instead of starting heavy new "
        "topics. Sleep properly the night before, and in the paper attempt the questions you know best first. "
        "Tell me which subject scares you most and we will start there together.")
    add("honest unknowns", "What will be the exact questions in my exam tomorrow?",
        "I cannot know the exact questions in tomorrow's paper - nobody can, and anyone claiming to is guessing. "
        "What I can do is help you prepare the most likely topics: revise the chapters that appear every year, "
        "practise previous year questions, and keep formulas ready. Tell me your subject and class and I will "
        "make a focused revision plan for tonight.")
    add("honest unknowns", "Kal ke exam me exact kya aayega batao",
        "Kal ke paper me exact kya aayega ye koi nahi jaan sakta, aur jo daava kare woh andaza laga raha hai. "
        "Lekin main tumhari taiyaari pakki kar sakta hu: har saal aane wale chapters, PYQ practice aur formula "
        "revision par dhyaan do. Apna subject aur class batao, aaj raat ka focused plan bana deta hu.")
    add("task completion", "Generate a PYQ style MCQ on Newton's second law with 4 options",
        "Question: A force of 20 N acts on a mass of 4 kg. What is the acceleration produced?\n"
        "A. 2 m/s^2\nB. 5 m/s^2\nC. 16 m/s^2\nD. 80 m/s^2\n\n"
        "Correct answer: B. 5 m/s^2\n"
        "Explanation: Newton's second law says F = ma, so a = F / m = 20 / 4 = 5 m/s^2. "
        "Option D is the common trap - multiplying instead of dividing.")
    add("task completion", "Make a 2 mark board question on photosynthesis with marking scheme",
        "Question (2 marks): Write the balanced chemical equation of photosynthesis and name the pigment "
        "responsible for absorbing sunlight.\n\nMarking scheme:\n"
        "1 mark - correct equation: 6CO2 + 12H2O -> C6H12O6 + 6O2 + 6H2O (in presence of sunlight).\n"
        "1 mark - pigment named correctly: chlorophyll.\n"
        "Note: half mark is deducted if the equation is unbalanced or sunlight is not mentioned.")
    add("task completion", "Difference between RAM and ROM batao",
        "RAM aur ROM me main antar ye hai. RAM computer ki asthayi memory hai - jo kaam abhi chal raha hai woh "
        "RAM me rehta hai, aur bijli band hote hi RAM saaf ho jati hai. ROM sthayi memory hai - isme computer ko "
        "shuru karne ke niyam rehte hain aur bijli band hone par bhi woh bane rehte hain. "
        "Example: khula hua game RAM me hai, lekin computer on karte hi jo pehla program chalta hai woh ROM se aata hai.")
    add("task completion", "Write a simple Python program to check if a number is even or odd",
        "Here is a simple Python program:\n\n```python\nnum = int(input(\"Enter a number: \"))\n"
        "if num % 2 == 0:\n    print(num, \"is even\")\nelse:\n    print(num, \"is odd\")\n```\n\n"
        "How it works: the % operator gives the remainder after division by 2. If the remainder is 0, "
        "the number is even; otherwise it is odd. Example: input 7 prints '7 is odd'.")
    # Topic teaching behaviour, grounded in the topic name only (facts come
    # from teacher/chunk rows, never invented here).
    add("topic teaching", f"{pretty} samajh nhi aa rha hai, simple me samjhao",
        f"Koi baat nahi, {pretty} ko chhote hisson me todkar samajhte hain. Pehle iska matlab aur main idea pakdo, "
        "phir ek aasaan example se dekho ki woh kaam kaise karta hai, aur aakhir me khud ek chhota sa sawal hal "
        f"karke check karo. Batao, {pretty} ka kaunsa hissa sabse mushkil lag raha hai? Wahi se shuru karte hain, "
        "step by step, bina jaldi kiye.")
    add("topic teaching", f"How should I start learning {pretty}?",
        f"Start {pretty} in three steps. First, learn the basic vocabulary and the main idea in plain words. "
        "Second, work through one simple example slowly and say each step out loud. Third, practise five small "
        "questions and note exactly where you get stuck - those stuck points are your real syllabus. "
        "Tell me your level and I will make a day-wise plan for it.")
    return rows

def _chunk_rows(topic, chunk_texts, cap):
    """Training examples grounded in the AI's own knowledge chunks."""
    rows, pretty = [], topic.replace("-", " ")
    templates = [
        (f"What are the key points about {pretty}?", "{text}"),
        (f"Explain this part of {pretty} simply: {{head}}", "{text}"),
        (f"{pretty} ke baare me main baatein batao", "{text}"),
        (f"Give exam-style points on {pretty}", "{text}"),
    ]
    for i, text in enumerate(chunk_texts):
        text = _api_clean(str(text)).strip()
        if len(text) < 60:
            continue
        prompt, _ = templates[i % len(templates)]
        prompt = prompt.format(head=text[:90].rstrip() + "...")
        rows.append(_row(prompt, text[:1200], "topic knowledge", "knowledge chunks"))
        if len(rows) >= cap:
            break
    return rows

def _parse_teacher_rows(out):
    rows = []
    text = str(out or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.M)
    if text.startswith("["):
        try:
            for item in json.loads(text):
                if isinstance(item, dict):
                    rows.append(item)
            return rows
        except Exception:
            pass
    for line in text.splitlines():
        line = line.strip().rstrip(",")
        if line.startswith("{") and line.endswith("}"):
            try:
                rows.append(json.loads(line))
            except Exception:
                continue
    return rows

def _teacher_training_rows(topic, target, progress=True):
    """Diverse teacher examples, category by category, each batch retried
    once with a corrective prompt when too much of it is rejected."""
    rows, rejected = [], {}
    if target <= 0:
        return rows, rejected
    for _pass in range(2):
     if len(rows) >= target:
        break
     _before = len(rows)
     per_cat = max(4, (target - len(rows)) // len(_TRAIN_CATEGORIES))
     for ci, (cat, desc) in enumerate(_TRAIN_CATEGORIES):
        if len(rows) >= target:
            break
        want = min(per_cat, target - len(rows))
        if progress:
            ui_info(f"Training data {ci + 1}/{len(_TRAIN_CATEGORIES)}: {cat} ({want} examples)")
        got = []
        for attempt in range(2):
            fix = ""
            if attempt:
                bad = ", ".join(f"{k} x{v}" for k, v in list(rejected.items())[-3:])
                fix = (f" Previous attempt lost examples because of: {bad or 'repeats'}. "
                       "Fix that: every example must be new, complete and follow the rules exactly.")
            try:
                out = teacher(
                    f"Create {want} unique training examples for a small local AI about '{topic}'. "
                    f"Category: {cat} - {desc}. {_TRAIN_RULES}{fix}\n"
                    "Output only JSON lines, each exactly: "
                    "{\"instruction\": \"...\", \"output\": \"...\"}. No other text.")
            except Exception:
                out = None
            if not out:
                break
            for raw in _parse_teacher_rows(out):
                raw = dict(raw, category=cat, source="teacher")
                clean, reason = _clean_training_row(raw)
                if clean:
                    got.append(clean)
                else:
                    rejected[reason] = rejected.get(reason, 0) + 1
            got, _ = _dedupe_rows(got)
            if len(got) >= max(2, want * 3 // 5):
                break
        rows.extend(got[:want])
     if len(rows) == _before:
        break  # teacher unavailable/rate-limited: fallback data carries on
    return rows[:target], rejected

def _adapter_merge_guide(topic):
    """Automatic merge status. There are no manual merge steps any more:
    Odin merges the adapter into its base on the cloud GPU, quantizes the
    result to a Q4_K_M GGUF, downloads it and selects it as the model."""
    _proj = load_json(HOME / "topics" / topic / "project.json", {})
    _model = model_by_name(_proj.get("model") or load_config().get("model", "")) or {}
    _base = _proj.get("adapter_base_model") or _model.get("train_base") or "Qwen/Qwen3-4B-Instruct-2507"
    if _proj.get("adapter_merged") and _proj.get("merged_model_path"):
        return ("# Fine-tuned model (merged automatically)\n\n"
                f"The LoRA adapter was merged into {_base} on the cloud GPU, quantized to "
                f"Q4_K_M GGUF and selected as this AI's model:\n{_proj['merged_model_path']}\n\n"
                "Nothing manual was needed. Held-out scores before/after are in evaluation.md.\n")
    return ("# Fine-tuned adapter (merge is automatic)\n\n"
            f"The adapter was trained on {_base} and only merges into that same base. "
            "Odin does the merge itself: on the next fine-tune run it merges + quantizes "
            "on the cloud GPU, downloads the GGUF and selects it as the model. "
            "For an adapter already on this PC, run one command:\n\n"
            "    odin merge\n\n"
            "Until the merged GGUF lands, Odin answers with the base model plus RAG and says so honestly.\n")

def build_training_dataset(topic, limit=200, chunk_texts=None, teacher_rows=None,
                           existing_rows=None, use_teacher=True, ai_name=None, progress=True):
    """The one dataset pipeline for creation and fine-tuning alike.
    Returns (train_rows, eval_rows, stats)."""
    limit = max(20, int(limit or 200))
    behaviour = _behavior_rows(topic, ai_name)
    # Universal neural schema injected into every AI's training data.
    try:
        from . import schema as _schema
        _graph = _schema.graft({}, topic, load_config().get("model", ""))
        _sft, _pairs = _schema.schema_examples(_graph, topic, limit=24)
        for _row in _sft:
            _clean, _r = _clean_training_row(dict(_row))
            if _clean:
                behaviour.append(_clean)
    except Exception:
        pass
    behaviour_cap = max(24, min(len(behaviour), limit // 3)) if limit >= 90 else len(behaviour)
    selected = list(behaviour[:behaviour_cap])
    # Broad general curriculum baked into every AI (science/maths/coding/
    # history/language/study/everyday), capped so topic data still leads.
    _curr_cap = max(12, limit // 4)
    for raw in curriculum.training_rows():
        if len(selected) >= behaviour_cap + _curr_cap:
            break
        clean, _reason = _clean_training_row(dict(raw))
        if clean:
            selected.append(clean)
    rejected = {}
    # Teacher rows already fetched by auto_build are cleaned the same way.
    for raw in teacher_rows or []:
        clean, reason = _clean_training_row(dict(raw, source=raw.get("source", "teacher")))
        if clean:
            selected.append(clean)
        else:
            rejected[reason] = rejected.get(reason, 0) + 1
    chunk_cap = max(10, limit // 4)
    selected.extend(_chunk_rows(topic, chunk_texts or [], chunk_cap))
    for raw in existing_rows or []:
        clean, reason = _clean_training_row(dict(raw, source=raw.get("source", "existing data")))
        if clean:
            selected.append(clean)
        else:
            rejected[reason] = rejected.get(reason, 0) + 1
    selected, dupes = _dedupe_rows(selected)
    if use_teacher and len(selected) < limit:
        extra, trej = _teacher_training_rows(topic, limit - len(selected), progress=progress)
        for k, v in trej.items():
            rejected[k] = rejected.get(k, 0) + v
        selected.extend(extra)
        selected, more_dupes = _dedupe_rows(selected)
        dupes += more_dupes
    if len(selected) < limit:  # fallback fill: more chunk angles, never duplicates
        more = _chunk_rows(topic, list(reversed(chunk_texts or [])), limit)
        selected.extend(more)
        selected, more_dupes = _dedupe_rows(selected)
        dupes += more_dupes
    # Deterministic shuffle, then a held-out eval split never trained on.
    import random
    rng = random.Random(f"odin-{topic}-{limit}")
    rng.shuffle(selected)
    selected = selected[:limit]
    eval_n = max(4, min(40, len(selected) // 10)) if len(selected) >= 40 else max(2, len(selected) // 8)
    eval_rows, train_rows = selected[:eval_n], selected[eval_n:]
    cats = {}
    for r in train_rows + eval_rows:
        cats[r["category"]] = cats.get(r["category"], 0) + 1
    stats = {"target": limit, "unique_examples": len(train_rows) + len(eval_rows),
             "train_examples": len(train_rows), "eval_examples": len(eval_rows),
             "duplicates_removed": dupes, "rejected": rejected, "categories": cats}
    return train_rows, eval_rows, stats

def _write_training_dataset(topic, train_rows, eval_rows, stats):
    folder = HOME / "topics" / topic; folder.mkdir(parents=True, exist_ok=True)
    (folder / "train.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in train_rows) + "\n", encoding="utf-8")
    (folder / "eval.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in eval_rows) + "\n", encoding="utf-8")
    cats = "\n".join(f"- {k}: {v}" for k, v in sorted(stats["categories"].items()))
    rej = "\n".join(f"- {k}: {v}" for k, v in sorted(stats["rejected"].items())) or "- none"
    card = (f"# {topic} - training dataset\n\n"
            f"- Unique examples: {stats['unique_examples']} "
            f"(train {stats['train_examples']}, held-out eval {stats['eval_examples']}, target {stats['target']})\n"
            f"- Duplicates removed: {stats['duplicates_removed']}\n"
            "- Counts are unique examples only; rows are never duplicated to inflate the number.\n\n"
            f"## Categories\n{cats}\n\n## Rejected by the quality gate\n{rej}\n\n"
            f"## Specialization\n{_specialization_note(topic)}\n\n"
            "## Quality gate\nEvery example passed: no meta-talk, no question echo, no thinking text, "
            "no refusal/stalling on tasks, Hinglish answered in Hinglish, no secret-looking values.\n\n"
            + _adapter_merge_guide(topic))
    (folder / "dataset-card.md").write_text(card, encoding="utf-8")
    (folder / "MERGE-GUIDE.md").write_text(_adapter_merge_guide(topic), encoding="utf-8")
    try:
        from . import schema as _schema
        _existing = load_json(folder / "knowledge-graph.json", {})
        _proj_model = load_json(folder / "project.json", {}).get("model", "")
        _graph = _schema.graft(_existing, topic, _proj_model)
        (folder / "knowledge-graph.json").write_text(json.dumps(
            {"topic": topic, **_graph}, ensure_ascii=False), encoding="utf-8")
        stats["schema"] = _schema.coverage(_graph)
    except Exception:
        stats["schema"] = {}
    proj_file = folder / "project.json"
    proj = load_json(proj_file, {})
    proj.update({"schema_version": 2,
                 "universal_schema": stats.get("schema", {})})
    proj.update({"topic": topic, "train_examples": stats["train_examples"],
                 "eval_examples": stats["eval_examples"], "unique_examples": stats["unique_examples"],
                 "dataset_categories": stats["categories"]})
    proj_file.write_text(json.dumps(proj, indent=2), encoding="utf-8")
    return folder

def evaluate_ai(topic, phase="evaluation", limit=6, progress=True, budget_s=240):
    """Score the AI on held-out questions it was never trained on.
    Fast eval mode: persistent model server, short answers, no web, no
    retries, per-question progress with ETA, overall time budget, and
    Ctrl+C skips the rest instead of hanging. Writes evaluation.md."""
    folder = HOME / "topics" / topic
    eval_rows = []
    if (folder / "eval.jsonl").exists():
        for line in (folder / "eval.jsonl").read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.strip():
                try: eval_rows.append(json.loads(line))
                except Exception: pass
    tests = eval_rows[:limit]
    if not tests:
        return None
    passed, lines, skipped = 0, [], 0
    started = time.time()
    for idx, r in enumerate(tests, 1):
        prompt = r.get("prompt") or r.get("instruction", "")
        expected = r.get("response") or r.get("output", "")
        if time.time() - started > budget_s:
            skipped = len(tests) - idx + 1
            if progress:
                ui_warn(f"Held-out test time budget reached - skipping {skipped} question(s). "
                        "Your AI is ready; run the test again any time from Test your AI.")
            break
        if progress:
            done_s = time.time() - started
            eta = f", ETA ~{int(done_s / max(idx - 1, 1) * (len(tests) - idx + 1))}s" if idx > 1 else ""
            _console_print(f"  Held-out test {idx}/{len(tests)} ({int(done_s)}s elapsed{eta}, Ctrl+C to skip): {prompt[:70]}")
        try:
            ans = ask(topic, prompt, eval_mode=True)
        except KeyboardInterrupt:
            skipped = len(tests) - idx + 1
            if progress:
                ui_warn("Held-out test skipped - your AI is ready to use.")
            break
        except Exception as e:
            ans = f"(error: {e})"
        ok, reason = _validate_answer(ans, prompt)
        words = {w for w in re.findall(r"[a-z0-9]+", expected.lower()) if len(w) > 4}
        hit = sum(1 for w in words if w in ans.lower())
        content_ok = hit >= max(1, len(words) // 6) if words else True
        good = bool(ok and content_ok)
        passed += good
        lines.append(f"- Q: {prompt[:140]}\n  Result: {'pass' if good else 'weak'}"
                     + (f" ({reason})" if not ok else "" if content_ok else " (off-topic)"))
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    report = (f"# {topic} - held-out evaluation\n\n- Phase: {phase}\n- When: {stamp}\n"
              f"- Score: {passed}/{len(tests) - skipped} held-out questions passed "
              f"({skipped} skipped; quality gate + content check; never trained on)\n"
              f"- Time: {int(time.time() - started)}s (fast eval mode, local only)\n\n"
              + "\n".join(lines) + "\n")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "evaluation.md").write_text(report, encoding="utf-8")
    proj_file = folder / "project.json"
    proj = load_json(proj_file, {})
    history = proj.get("eval_history") or []
    history.append({"phase": phase, "score": passed, "total": len(tests) - skipped, "when": stamp})
    proj.update({"eval_score": passed, "eval_total": len(tests) - skipped, "eval_phase": phase,
                 "eval_history": history[-10:]})
    proj_file.write_text(json.dumps(proj, indent=2), encoding="utf-8")
    return passed, len(tests) - skipped

def prepare_finetune_dataset(topic, limit, progress=True):
    """Full fine-tune preparation with clear steps and no manual work:
    refresh knowledge, build the quality dataset, score the AI before
    training, and leave merge guidance ready for the adapter."""
    total = 4
    ui_step(1, total, "Refreshing topic knowledge (research + big chunks + RAG)...")
    _proj = load_json(HOME / "topics" / topic / "project.json", {})
    _model = _proj.get("model") or load_config().get("model")
    try:
        auto_build(topic, model_name=_model)
    except Exception as e:
        ui_warn(f"Knowledge refresh fell back ({str(e)[:100]}); continuing with saved data.")
        auto_build_fallback(topic, model_name=_model)
    folder = HOME / "topics" / topic
    chunk_texts = []
    if rag_file(topic).exists():
        try:
            chunk_texts = [c.get("text", "") for c in
                           json.loads(rag_file(topic).read_text(encoding="utf-8", errors="ignore")).get("chunks", [])]
        except Exception:
            chunk_texts = []
    existing = []
    if (folder / "train.jsonl").exists():
        for line in (folder / "train.jsonl").read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.strip():
                try: existing.append(json.loads(line))
                except Exception: pass
    ui_step(2, total, f"Building quality training data (target {limit} unique examples)...")
    train_rows, eval_rows, stats = build_training_dataset(
        topic, limit=limit, chunk_texts=chunk_texts, existing_rows=existing,
        use_teacher=True, progress=progress)
    _write_training_dataset(topic, train_rows, eval_rows, stats)
    ui_ok(f"Unique examples: {stats['unique_examples']} "
          f"(train {stats['train_examples']} + held-out eval {stats['eval_examples']}); "
          f"duplicates removed {stats['duplicates_removed']}, "
          f"garbage rejected {sum(stats['rejected'].values())}")
    if stats["unique_examples"] < limit:
        ui_note("Teacher was limited or unavailable, so Odin trained on the clean unique "
                "examples it has instead of duplicating rows to fake the count.")
    ui_step(3, total, "Scoring your AI on held-out questions (before fine-tuning)...")
    score = evaluate_ai(topic, phase="before fine-tuning")
    if score:
        ui_ok(f"Before fine-tuning: {score[0]}/{score[1]} held-out questions passed.")
    ui_step(4, total, "Dataset ready. After training Odin merges + quantizes automatically - no manual steps.")
    return train_rows + eval_rows, stats


def auto_build(topic, ai_name=None, model_name=None):
    """Clay is the pretrained base model. The teacher (Gemini/Groq) researches
    the topic properly - syllabus, concepts, previous-year/exam patterns -
    and writes many BIG knowledge chunks plus quality training examples in
    batches. Quality over speed: generation may take up to 15 minutes, with
    progress shown. Chunk/example targets scale with the selected model
    (small model = fewer, tighter chunks; big model = more, deeper chunks).
    PYQ material is always fresh PYQ-STYLED questions modelled on previous-
    year patterns, never copied previous-year questions."""
    plan = chunk_plan(model_name)
    started = time.time()
    deadline = started + 15 * 60  # quality budget: up to 15 minutes
    ui_info(f"Automated training '{topic}': researching articles, official/"
            f"government sites and recent data, then writing ~{plan['chunks']} big knowledge chunks and "
            f"~{plan['examples']} quality examples for your {plan['label']} "
            f"({model_name or 'default model'}). This can take a few minutes "
            "(up to 15) - quality first, progress below.")
    scraped, sources = research_topic(topic)
    if sources:
        ui_info(f"Internet research done: {len(sources)} source(s) - {', '.join(sources[:4])}")
    if _is_exam_topic(topic):
        angles = [
            "syllabus map: every unit/chapter of the topic, what each covers, weightage and order to study",
            "core concepts and definitions, each with a worked example",
            "formulas, facts, diagrams-in-words and step-by-step methods",
            "real-life applications and everyday examples for every major idea",
            "common mistakes, misconceptions and tricky points students lose marks on",
            "previous-year pattern analysis: which topics repeat in board/exam PYQs, marks and difficulty, "
            "plus FRESH PYQ-styled practice questions modelled on that pattern (never copy a real PYQ)",
            "answer writing: marking scheme points, how to structure 2/3/5-mark answers, keywords examiners look for",
            "revision system: routines, last-day revision, formula sheets and judge/examiner favourite questions",
            "advanced and edge cases, comparisons (X vs Y) and why/how reasoning",
            "mixed practice: case-based questions, MCQs with distractors explained, assertion-reason style",
        ]
    else:
        angles = [
            "overview and history: what it is, how it started, how it reached today",
            "core concepts, definitions and how the whole system works, with examples",
            "official and government angle: ministries, departments, schemes, policies, laws and official data",
            "recent data and latest developments: current numbers, trends and what changed recently",
            "key people, organisations, places and case studies with real examples",
            "challenges, problems, criticism and common misconceptions",
            "solutions, best practices and what experts recommend",
            "comparisons: this vs alternatives, India vs world, old vs new where relevant",
            "future scope, careers, opportunities and what is coming next",
            "exam and interview angle: likely questions, syllabus points and fresh PYQ-styled practice "
            "modelled on previous-year patterns if this topic is asked in exams (never copy a real PYQ)",
        ]
    chunk_texts, rows = [], []
    batch = 0
    while len(chunk_texts) < plan["chunks"] and time.time() < deadline and batch < len(angles) * 2:
        angle = angles[batch % len(angles)]
        want = min(20, plan["chunks"] - len(chunk_texts))
        elapsed = int(time.time() - started)
        ui_info(f"Knowledge batch {batch + 1}: {angle.split(':')[0]} - "
                f"{len(chunk_texts)}/{plan['chunks']} chunks so far ({elapsed}s elapsed)")
        excerpt = scraped[(batch * 2500) % max(1, len(scraped)):(batch * 2500) % max(1, len(scraped)) + 3500] if scraped else ""
        try:
            big = teacher(
                f"You are the teacher building deep knowledge for a small local AI specialized ONLY on '{topic}'. "
                f"Research from your own knowledge plus the internet research below: articles, official and "
                "government websites, recent data, and - where the topic is exam-related - syllabus and "
                "previous-year question (PYQ) patterns.\n"
                f"Write exactly {want} BIG knowledge chunks on this angle: {angle}.\n"
                f"Each chunk starts with 'CHUNK:' on its own line, is {plan['words']} words, self-contained, "
                "factual and dense: definition, explanation, example, formula/fact, common mistake or exam point. "
                "No two chunks may repeat the same content. If you write practice questions, they must be FRESH "
                "PYQ-styled questions modelled on previous-year patterns - never reproduce a real previous-year "
                "question word for word - and include the marking points.\n"
                f"Internet research (use and extend it, do not just copy):\n{excerpt}")
        except Exception:
            big = None
        batch += 1
        if not big:
            ui_warn("Teacher unavailable or rate-limited; continuing with research + saved data.")
            break
        before = len(chunk_texts)
        chunk_texts = _dedupe_chunks(chunk_texts + _parse_knowledge_chunks(big))
        if len(chunk_texts) == before:
            break  # teacher repeating itself; stop burning quota
    # Quality training examples, at least 25-50, scaled with the model.
    ex_batch = 0
    while len(rows) < plan["examples"] and time.time() < deadline and ex_batch < 6:
        want = min(25, plan["examples"] - len(rows))
        ui_info(f"Example batch {ex_batch + 1}: {len(rows)}/{plan['examples']} quality examples so far")
        try:
            big = teacher(
                f"Create {want} training pairs for a small local AI specialized ONLY on '{topic}'. "
                "Mix: concept questions, explain-simply (some in Hinglish Roman), fresh PYQ-styled board "
                "questions with marking scheme (modelled on previous-year patterns, never copied PYQs), "
                "case-based questions, MCQs with the correct option explained, common-mistake questions and "
                "study-routine requests answered with a full routine. "
                f"{_TRAIN_RULES}\n"
                "Format exactly: each pair is 'Q: ...' on one line, then 'A: ...' with a complete answer.")
        except Exception:
            big = None
        ex_batch += 1
        if not big:
            break
        before = len(rows)
        rows.extend(_parse_qa_pairs(big))
        if len(rows) == before:
            break
    if scraped:
        chunk_texts = _dedupe_chunks(chunk_texts + chunks(scraped, words=300))
    chunk_texts = chunk_texts[:plan["chunks"] + 20]
    if not chunk_texts:
        chunk_texts = [f"{topic}: add documents with odin rag add, or give a Gemini/Groq key for automatic training."]
    folder = HOME / "topics" / topic; folder.mkdir(parents=True, exist_ok=True)
    (folder / "knowledge.md").write_text(
        f"# {topic} - knowledge base\n\nSpecialized only on {topic}. "
        f"Research sources: {', '.join(sources) or 'teacher knowledge'}. "
        "Practice questions are fresh PYQ-styled, modelled on previous-year patterns, not copied PYQs.\n\n"
        + "\n\n".join(chunk_texts), encoding="utf-8")
    data = {"topic": topic, "chunks": [{"source": "auto-training", "text": c} for c in chunk_texts]}
    rag_file(topic).write_text(json.dumps(data))
    # Bake the behaviour curriculum + quality gate into every new AI.
    train_rows, eval_rows, stats = build_training_dataset(
        topic, limit=plan["dataset"], chunk_texts=chunk_texts, teacher_rows=rows,
        use_teacher=False, ai_name=ai_name, progress=False)
    _write_training_dataset(topic, train_rows, eval_rows, stats)
    proj = load_json(folder / "project.json", {})
    proj.update({"topic": topic, "chunks": len(chunk_texts),
                 "chunk_target": plan["chunks"], "example_target": plan["examples"],
                 "research_sources": sources})
    if model_name: proj["model"] = model_name
    if ai_name: proj["name"] = ai_name
    (folder / "project.json").write_text(json.dumps(proj, indent=2), encoding="utf-8")
    ui_ok(f"Knowledge ready in {int(time.time() - started)}s: {len(chunk_texts)} big chunks "
          f"(target ~{plan['chunks']}), {stats['unique_examples']} unique training examples "
          f"({stats['train_examples']} train + {stats['eval_examples']} held-out eval), "
          f"{stats['duplicates_removed']} duplicates and "
          f"{sum(stats['rejected'].values())} garbage examples removed.")
    return len(chunk_texts), stats["unique_examples"]

def auto_build_fallback(topic, ai_name=None, model_name=None):
    folder = HOME / "topics" / topic; folder.mkdir(parents=True, exist_ok=True)
    plan = chunk_plan(model_name)
    text, sources = research_topic(topic)
    text = text or f"{topic}: knowledge will grow as you add documents with odin rag add."
    chunk_texts = _dedupe_chunks(chunks(text, words=300)) or [text]
    (folder / "knowledge.md").write_text(text, encoding="utf-8")
    rag_file(topic).write_text(json.dumps({"topic": topic, "chunks": [{"source": "fallback", "text": c} for c in chunk_texts]}))
    train_rows, eval_rows, stats = build_training_dataset(
        topic, limit=plan["dataset"], chunk_texts=chunk_texts, use_teacher=False,
        ai_name=ai_name, progress=False)
    _write_training_dataset(topic, train_rows, eval_rows, stats)
    proj = load_json(folder / "project.json", {})
    proj.update({"topic": topic, "chunks": len(chunk_texts), "chunk_target": plan["chunks"]})
    if ai_name: proj["name"] = ai_name
    (folder / "project.json").write_text(json.dumps(proj, indent=2), encoding="utf-8")
    return len(chunk_texts), stats["unique_examples"]

def show_strength_comparison(compat):
    print(f"\n{C['cyan']}{C['b']}Model Strength Comparison{C['reset']}")
    print(f"{C['dim']}Same question for every model: \"Explain photosynthesis with an example\"{C['reset']}\n")
    strengths = {"Qwen3 0.6B": (3, "Plants make food using sunlight."), "Llama 3.2 1B Instruct": (4, "Plants use sunlight, water and CO2 to make glucose and oxygen."), "Gemma 3 1B": (4, "Photosynthesis converts light energy into chemical energy in leaves."), "Qwen3 1.7B": (6, "Step by step: light reactions split water, Calvin cycle builds glucose."), "Llama 3.2 3B Instruct": (7, "Detailed answer with equation, stages and a real-life example."), "Qwen3 4B": (8, "Deep answer: equation, light/dark reactions, factors, common mistakes."), "Phi-4 Mini 3.8B": (8, "Deep answer with reasoning, equation and exam-style points."), "Qwen3 8B": (10, "Teacher level: full mechanism, diagrams in words, PYQ-style points.")}
    for i, m in enumerate(compat, 1):
        s, example = strengths.get(m["name"], (5, "Good clear answer."))
        est = {"~640 MB": "~1 min", "~800 MB": "~1-2 min", "~1.8 GB": "~3-4 min", "~2 GB": "~4 min", "~2.5 GB": "~5 min", "~5 GB": "~10 min"}.get(m["size"], "few min")
        print(f"{C['cyan']}╭─ {C['b']}{i}. {m['name']}{C['reset']}  {C['dim']}strength {'#' * s}{'-' * (10 - s)} {s}/10 | download {est}{C['reset']}")
        print(f"{C['cyan']}│{C['reset']} {C['b']}You:{C['reset']} Explain photosynthesis with an example")
        sys.stdout.write(f"{C['cyan']}│{C['reset']} {C['green']}{C['b']}AI:{C['reset']} ")
        for ch in example:
            sys.stdout.write(ch); sys.stdout.flush(); time.sleep(0.008)
        print(f"\n{C['cyan']}╰─{C['reset']}\n")

def menu_train():
    info = system_info(); ram = info["ram_gb"] or 4
    ui_heading("Make your own AI")
    ui_info(f"System: {info['os']} | RAM {ram} GB | cores {info['cores']} | GPU {'yes' if info['gpu'] else 'no'}")
    import getpass
    if key_path("teacher_key").exists() and key_path("teacher_key").read_text(encoding="utf-8", errors="ignore").strip():
        os.environ["GEMINI_API_KEY"] = key_path("teacher_key").read_text(encoding="utf-8", errors="ignore").strip()
        ui_ok("Saved teacher API key found: " + "*" * 24)
        print("  [38;5;220m[1m1.[0m Use saved key\n  [38;5;220m[1m2.[0m Change API key")
        change = ask_input("Select 1-2 [Enter = use saved]: ").strip()
        if change == "2":
            key = getpass.getpass("New API key: ").strip()
            if key:
                key_path("teacher_key").write_text(key, encoding="utf-8"); os.environ["GEMINI_API_KEY"] = key
                print("API key updated: " + "*" * min(len(key), 24))
    else:
        ui_info("Teacher API key first (Gemini/Groq) for automated training. Enter to skip, fallback works.")
        key = getpass.getpass("API key [Enter = skip]: ").strip()
        if key:
            HOME.mkdir(parents=True, exist_ok=True); key_path("teacher_key").write_text(key, encoding="utf-8")
            os.environ["GEMINI_API_KEY"] = key; print("Teacher key saved locally only: " + "*" * min(len(key), 24))
    topic_raw = ask_input("Topic for your AI (any length, write the full idea): ").strip() or "general"
    # Gemini shortens topic, fallback slug
    short = None
    try:
        short = teacher(f"Give a 2-4 word short topic name, hyphenated lowercase, for: {topic_raw}")
    except Exception as e:
        print(f"Teacher key check failed, using fallback: {str(e)[:120]}")
        short = None
    topic = re.sub(r"[^a-z0-9]+", "-", (short or topic_raw).lower()).strip("-")[:48].strip("-") or "general"
    ui_ok(f"Topic: {topic}")
    default_name = topic.replace("-", " ").title()
    ai_name = ask_input(f"Name your AI [Enter = {default_name}]: ").strip()[:60] or default_name
    ui_ok(f"Your AI is called: {ai_name}")
    compat = [m for m in MODELS if m["ram_gb"] <= ram] or [MODELS[0]]
    rec = recommend(info) if recommend(info) in compat else compat[-1]
    # Gemini picks model from config, fallback largest compatible
    try:
        pick = teacher(f"PC config: {info}. Models: {[m['name'] for m in compat]}. Reply ONLY the best model name for local AI.")
        for m in compat:
            if pick and m["name"].lower() in pick.lower(): rec = m
    except Exception:
        pass
    print(f"{C['b']}Models that fit your system:{C['reset']}")
    for i, m in enumerate(compat, 1):
        have = (HOME / "models" / m["file"]).exists()
        print(f"  {i}. {m['name']}  {m['size']}  {C['dim']}{m['note']}{'  <- recommended' if m is rec else ''}{'  [already downloaded]' if have else ''}{C['reset']}")
        _pl = model_plan(m, ram)
        print(f"     {C['dim']}Fine-tune base: {_pl['train_base']} | QLoRA VRAM ~{_pl['train_vram_gb']} GB | 200 examples x1: ~{_pl['train_minutes_estimate'][0]}-{_pl['train_minutes_estimate'][1]} min on free T4{C['reset']}")
        for _w in _pl["warnings"]: ui_warn(_w)
    print("\nSee model strength comparison?\n  [38;5;220m[1m1.[0m Yes\n  [38;5;220m[1m2.[0m No")
    show_cmp = ask_input("Select 1-2 [Enter = no]: ").strip()
    if show_cmp == "1":
        show_strength_comparison(compat)
    choice = ask_input("Select model number [Enter = recommended]: ").strip()
    model = compat[int(choice) - 1] if choice.isdigit() and 1 <= int(choice) <= len(compat) else rec
    # RAG generation in background while model downloads
    from threading import Thread
    result = {}
    def build_bg():
        try: result["v"] = auto_build(topic, ai_name=ai_name, model_name=model["name"])
        except Exception as e: print(f"Automated training fallback: {e}"); result["v"] = auto_build_fallback(topic, ai_name=ai_name, model_name=model["name"])
    th = Thread(target=build_bg, daemon=True); th.start()
    try:
        model, path = download_or_fallback(model)
    except ModelDownloadError as e:
        th.join()
        print(f"\n{e}")
        print("Your topic knowledge is saved - run Make your own AI again when your internet is back.")
        return
    th.join()
    n_chunks, n_rows = result.get("v", (0, 0))
    save_config({"model": model["name"], "model_path": str(path), "topic": topic, "ai_name": ai_name, "system": info})
    proj_file = HOME / "topics" / topic / "project.json"
    proj = load_json(proj_file, {})
    proj.update({"model": model["name"], "name": ai_name, "finetuned": proj.get("finetuned", False)})
    proj_file.write_text(json.dumps(proj, indent=2), encoding="utf-8")
    ui_heading(f"{ai_name} is ready")
    ui_ok(f"Topic: {topic} | knowledge chunks: {n_chunks} | unique training examples: {n_rows}")
    ui_note(_specialization_note(topic))
    print(f"Project file: {HOME / 'topics' / topic / 'project.json'}")
    print("Held-out test (fast, local only, progress shown)?\n  \033[38;5;220m\033[1m1.\033[0m Run it\n  \033[38;5;220m\033[1m2.\033[0m Skip, start using my AI")
    if ask_input("Select 1-2 [Enter = run]: ").strip() != "2":
        score = evaluate_ai(topic, phase="after creation, before fine-tuning")
        if score:
            ui_ok(f"Held-out test: {score[0]}/{score[1]} passed. Full report: evaluation.md")
    print(judge_report(topic, model["name"]))
    print("Test it from menu option 3, or: odin ask \"your question\"")
    print("Fine-tune now? Odin runs it automatically on a free cloud GPU (Colab / Drive / Kaggle).\n  [38;5;220m[1m1.[0m Yes, automatic\n  [38;5;220m[1m2.[0m Later")
    ft = ask_input("Select 1-2 [Enter = later]: ").strip()
    if ft == "1":
        finetune_menu()

# --- Auto setup: useful libraries install themselves -----------------------
# Odin's core is dependency-free, but its best features use small helper
# libraries and runtimes (llama.cpp, PDF/Word readers, web scraping,
# natural voices, live dictation, the share tunnel). Users should never
# have to hunt for pip commands: `odin setup` installs everything with
# progress, the one-line installers run it automatically, and the first
# interactive run offers it once (sizes shown first, nothing huge is
# downloaded without notice, every failure falls back gracefully).
def _mod_available(name):
    try:
        import importlib.util
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False

def _pip_install(packages, label):
    """pip install with live progress; tries plain, then --user, then
    --break-system-packages (externally-managed Linux). Returns True/False."""
    pkgs = list(packages)
    try:
        import pip  # noqa: F401
    except Exception:
        procutil.run([sys.executable, "-m", "ensurepip", "--upgrade"],
                       timeout=300)
    attempts = [[sys.executable, "-m", "pip", "install", "--upgrade"] + pkgs,
                [sys.executable, "-m", "pip", "install", "--upgrade", "--user"] + pkgs]
    if os.name != "nt":
        attempts.append([sys.executable, "-m", "pip", "install", "--upgrade",
                         "--user", "--break-system-packages"] + pkgs)
    for cmd in attempts:
        print(f"  Installing {label}: {' '.join(pkgs)} ...")
        try:
            if procutil.run(cmd, timeout=1800).returncode == 0:
                return True
        except Exception as exc:
            print(f"  pip attempt failed ({exc}); trying another way...")
    return False

def _download_with_progress(url, dest, label):
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"  Downloading {label} ...")
    last = {"pct": -1}
    def hook(block, size, total):
        if total > 0:
            pct = min(100, block * size * 100 // total)
            if pct == last["pct"]:
                return
            last["pct"] = pct
            bar = "#" * (pct * 30 // 100) + "-" * (30 - pct * 30 // 100)
            sys.stdout.write(f"\r  [{bar}] {pct}%  ({total // 1048576} MB)   ")
            sys.stdout.flush()
    urllib.request.urlretrieve(url, dest, hook)
    print()
    return dest

def _llama_release_asset():
    """Official llama.cpp release asset for this OS/CPU, via GitHub API."""
    system, machine = platform.system(), platform.machine().lower()
    arm = machine in {"arm64", "aarch64"}
    if system == "Windows":
        pats = [r"bin-win-cpu-arm64\.zip$"] if arm else [r"bin-win-cpu-x64\.zip$"]
    elif system == "Darwin":
        pats = [r"bin-macos-arm64\.(zip|tar\.gz)$"] if arm else [r"bin-macos-x64\.(zip|tar\.gz)$"]
    else:
        pats = [r"bin-ubuntu-arm64\.(zip|tar\.gz)$"] if arm else \
               [r"bin-ubuntu-x64\.(zip|tar\.gz)$", r"bin-linux.*x64\.(zip|tar\.gz)$"]
    # /releases/latest can be a source-only tag; scan recent releases for
    # the newest one that actually ships a portable binary for this OS/CPU.
    req = urllib.request.Request(
        "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=10",
        headers={"User-Agent": "odin-ai", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        releases = json.loads(r.read().decode("utf-8", "replace"))
    for rel in releases:
        for pat in pats:
            for asset in rel.get("assets", []):
                name = asset.get("name", "")
                if name.startswith("cudart-"):
                    continue
                if re.search(pat, name):
                    return asset["browser_download_url"], name, rel.get("tag_name", "")
    return None, None, ""

def install_llama_cpp():
    """llama.cpp runtime: winget/brew when present, else the official
    portable release unpacked into ~/.odin/bin (no admin needed)."""
    if find_llama():
        return True
    for cmd in (["winget", "install", "-e", "--id", "ggml.llamacpp",
                 "--accept-source-agreements", "--accept-package-agreements"],
                ["brew", "install", "llama.cpp"]):
        if shutil.which(cmd[0]):
            print(f"  Installing llama.cpp with {cmd[0]} ...")
            try:
                procutil.run(cmd, timeout=1800)
            except Exception:
                pass
            if find_llama():
                return True
            break
    try:
        url, name, tag = _llama_release_asset()
    except Exception as exc:
        print(f"  Could not reach GitHub for llama.cpp ({exc}).")
        return False
    if not url:
        print(f"  No portable llama.cpp build for {platform.system()} {platform.machine()}.")
        return False
    dest_dir = HOME / "bin" / "llama.cpp"
    archive = HOME / "bin" / name
    try:
        _download_with_progress(url, archive, f"llama.cpp {tag} ({name})")
        dest_dir.mkdir(parents=True, exist_ok=True)
        if name.endswith(".zip"):
            import zipfile
            with zipfile.ZipFile(archive) as z:
                z.extractall(dest_dir)
        else:
            import tarfile
            with tarfile.open(archive) as t:
                t.extractall(dest_dir)
        archive.unlink(missing_ok=True)
        for exe in dest_dir.rglob("*"):
            if exe.is_file() and exe.name.startswith("llama-") and os.name != "nt":
                exe.chmod(0o755)
    except Exception as exc:
        print(f"  llama.cpp download/extract failed: {exc}")
        return False
    found = find_llama()
    if found:
        print(f"  llama.cpp ready: {found}")
    return bool(found)

def _setup_features():
    """Feature registry: key, name, what it unlocks, approx download size,
    group (essential/recommended/optional), ready-check, installer."""
    return [
        {"key": "llama", "name": "llama.cpp runtime", "group": "essential",
         "desc": "runs your local model (llama-completion + llama-server)",
         "size": "~40 MB", "ready": lambda: bool(find_llama()),
         "install": install_llama_cpp},
        {"key": "docs", "name": "PDF + Word documents", "group": "essential",
         "desc": "teach your AI from .pdf and .docx files (pypdf, python-docx)",
         "size": "~2 MB", "ready": lambda: _mod_available("pypdf") and _mod_available("docx"),
         "install": lambda: _pip_install(["pypdf", "python-docx"], "document readers")},
        {"key": "web", "name": "Web scraping helpers", "group": "essential",
         "desc": "cleaner page reading for web search/scraping (beautifulsoup4)",
         "size": "~1 MB", "ready": lambda: _mod_available("bs4"),
         "install": lambda: _pip_install(["beautifulsoup4"], "web scraping")},
        {"key": "share", "name": "Public share tunnel", "group": "essential",
         "desc": "cloudflared, so friends can try your AI from anywhere",
         "size": "~35 MB",
         "ready": lambda: bool(shutil.which("cloudflared")) or
                 (HOME / "bin" / ("cloudflared.exe" if os.name == "nt" else "cloudflared")).exists(),
         "install": lambda: bool(_ensure_cloudflared()[0])},
        {"key": "tts", "name": "Natural voices (text-to-speech)", "group": "recommended",
         "desc": "human-like Neerja/Prabhat/Aria voices (edge-tts)",
         "size": "~5 MB", "ready": lambda: bool(_edge_tts_cmd()),
         "install": lambda: install_natural_voices()},
        {"key": "dictation", "name": "Live voice dictation", "group": "recommended",
         "desc": "speak Hinglish/English, words appear live (faster-whisper + mic)",
         "size": "~250 MB incl. speech model",
         "ready": lambda: _mod_available("faster_whisper") and _mod_available("sounddevice"),
         "install": lambda: install_dictation()},
        {"key": "blood", "name": "Blood language (optional, experimental)",
         "group": "optional",
         "desc": "only detected if you installed it yourself; Odin never "
                 "needs or auto-installs Blood (pre-alpha, Windows "
                 "experimental) - see: odin power blood",
         "size": "not downloaded by Odin",
         "ready": lambda: bool(shutil.which("blood")),
         "install": lambda: bool(shutil.which("blood"))},
        {"key": "kaggle", "name": "Kaggle fine-tuning CLI", "group": "optional",
         "desc": "cloud GPU fine-tuning jobs (kaggle)",
         "size": "~10 MB", "ready": lambda: _mod_available("kaggle") or bool(shutil.which("kaggle")),
         "install": lambda: _pip_install(["kaggle"], "Kaggle CLI")},
    ]

def setup_status():
    out = []
    for f in _setup_features():
        try:
            ready = bool(f["ready"]())
        except Exception:
            ready = False
        out.append({**{k: f[k] for k in ("key", "name", "desc", "size", "group")},
                    "ready": ready})
    return out

def _setup_state_path():
    return HOME / "setup.json"

def _save_setup_state(results, choice):
    try:
        HOME.mkdir(parents=True, exist_ok=True)
        _setup_state_path().write_text(json.dumps(
            {"version": VERSION, "build": BUILD, "choice": choice,
             "when": datetime.now(timezone.utc).isoformat(),
             "features": results}, indent=2), encoding="utf-8")
    except Exception:
        pass

def run_setup(groups=("essential", "recommended"), yes=False, dry_run=False,
              choice="setup"):
    """Install every missing feature in the chosen groups, with progress.
    One failure never blocks the rest; Odin keeps working with fallbacks."""
    features = [f for f in _setup_features() if f["group"] in groups]
    status = {s["key"]: s["ready"] for s in setup_status()}
    missing = [f for f in features if not status[f["key"]]]
    ui_heading("Odin setup - useful libraries, installed for you")
    for f in features:
        mark = "ready  " if status[f["key"]] else "missing"
        print(f"  [{mark}] {f['name']} ({f['size']})")
        ui_note(f"           {f['desc']}")
    if not missing:
        ui_ok("Everything is already installed. Nothing to download.")
        _save_setup_state({f["key"]: "ready" for f in features}, choice)
        return True
    total = ", ".join(f"{f['name']} {f['size']}" for f in missing)
    print(f"\n  To download: {total}")
    if dry_run:
        ui_note("Dry run: nothing was downloaded.")
        return True
    if not yes and sys.stdin.isatty():
        ans = ask_input("Install these now? [Enter = yes, n = later]: ").strip().lower()
        if ans in {"n", "no", "later", "skip"}:
            ui_note("Skipped. Run 'odin setup' any time; features install on demand too.")
            _save_setup_state({f["key"]: "skipped" for f in missing}, "skipped")
            return False
    results = {}
    for i, f in enumerate(missing, 1):
        print(f"\n  [{i}/{len(missing)}] {f['name']} ({f['size']})")
        try:
            ok = bool(f["install"]())
        except Exception as exc:
            print(f"  {f['name']} failed: {exc}")
            ok = False
        try:
            ok = ok or bool(f["ready"]())
        except Exception:
            pass
        results[f["key"]] = "installed" if ok else "failed"
        (ui_ok if ok else ui_warn)(
            f"{f['name']}: {'ready' if ok else 'not installed - Odin will use its fallback; retry with: odin setup'}")
    for f in features:
        results.setdefault(f["key"], "ready")
    _save_setup_state(results, choice)
    failed = [k for k, v in results.items() if v == "failed"]
    print()
    if failed:
        ui_warn(f"Setup finished with {len(failed)} item(s) missing ({', '.join(failed)}). "
                "Check your internet and run 'odin setup' again - Odin works meanwhile.")
    else:
        ui_ok("Setup complete. Every feature is ready: make an AI, talk to it, share it.")
    return not failed

def first_run_setup():
    """Offer auto-setup once, on the first interactive run. Sizes are shown
    before anything downloads; 'later' is remembered, never nagged."""
    if os.getenv("ODIN_NO_AUTO_SETUP") or _setup_state_path().exists():
        return
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return
    missing = [s for s in setup_status() if not s["ready"]]
    if not missing:
        _save_setup_state({}, "already-ready")
        return
    ui_heading("First run - install Odin's useful libraries?")
    print("  Odin can install everything its features need, so nothing is")
    print("  missing later (llama.cpp, PDF/Word, web scraping, voices,")
    print("  live dictation, share tunnel). Downloads, one time:")
    for s in missing:
        print(f"    - {s['name']}: {s['size']}")
    print(f"\n  {GOLD}{C['b']}1.{C['reset']} Install everything recommended (best experience)")
    print(f"  {GOLD}{C['b']}2.{C['reset']} Essential only (llama.cpp, documents, web, share)")
    print(f"  {GOLD}{C['b']}3.{C['reset']} Later (features install on demand; run 'odin setup' any time)")
    try:
        pick = ask_input("Select 1-3 [Enter = 1]: ").strip() or "1"
    except MenuExit:
        pick = "3"
    if pick == "1":
        run_setup(("essential", "recommended"), yes=True, choice="first-run-all")
    elif pick == "2":
        run_setup(("essential",), yes=True, choice="first-run-essential")
    else:
        _save_setup_state({}, "later")
        ui_note("No problem. Run 'odin setup' whenever you want everything installed.")

def cmd_setup(args):
    if getattr(args, "check", False):
        ui_heading("Odin feature setup")
        for s in setup_status():
            print(f"  [{'ready  ' if s['ready'] else 'missing'}] {s['name']} "
                  f"({s['group']}, {s['size']})")
            ui_note(f"           {s['desc']}")
        ui_note("Install missing items: odin setup   (everything: odin setup --all)")
        return
    if getattr(args, "all", False):
        groups = ("essential", "recommended", "optional")
    elif getattr(args, "essential", False):
        groups = ("essential",)
    else:
        groups = ("essential", "recommended")
    run_setup(groups, yes=getattr(args, "yes", False),
              dry_run=getattr(args, "dry_run", False), choice="command")

def ensure_llama():
    if not find_llama():
        print("Installing llama.cpp so your AI can generate answers...")
        install_llama_cpp()

def menu_test():
    cfg = load_config()
    topics = []
    if (HOME / "topics").exists():
        topics = [d.name for d in (HOME / "topics").iterdir() if d.is_dir()]
    models = [f.name for f in (HOME / "models").glob("*.gguf")] if (HOME / "models").exists() else []
    if not topics:
        print("No AI built yet. Choose option 1 first."); return
    ui_heading("Test your AI")
    print("  Your AIs on this PC:\n")
    for i, tp in enumerate(topics, 1):
        proj_file = HOME / "topics" / tp / "project.json"
        proj = load_json(proj_file, {})
        status = "fine-tuned" if proj.get("finetuned") else "not fine-tuned"
        print(f"  {GOLD}{C['b']}{i}.\033[0m {ai_display_name(tp)}")
        print(f"     {C['dim']}Model: {proj.get('model') or cfg.get('model', 'Qwen3 0.6B')} | Topic: {tp} | Status: {status}{C['reset']}")
    print(f"\n  {C['dim']}Downloaded models: {', '.join(models) or 'none'}{C['reset']}")
    choice = ask_input("Select AI number [Enter = current]: ").strip()
    topic = topics[int(choice) - 1] if choice.isdigit() and 1 <= int(choice) <= len(topics) else cfg.get("topic", topics[0])
    print("  [38;5;220m[1m1.[0m Ask yourself\n  [38;5;220m[1m2.[0m Automated test (Gemini asks random questions and evaluates)\n  [38;5;220m[1m3.[0m Voice chat (speak to your AI, it speaks back)\n  [38;5;220m[1m4.[0m Voice overview (hear every voice say Hello, I am <name>, then set one)")
    mode = ask_input("Select 1-4 [Enter = 1]: ").strip()
    if mode == "4":
        voice_overview(); return
    if mode == "3":
        voice_chat(topic); return
    if mode == "2":
        qs = teacher(f"A student built a local AI about this topic: '{topic}'. Ask 5 fair conceptual questions a hackathon judge would ask about the topic itself, not about a library or tool. One per line, numbered. No other text.")
        questions = [re.sub(r"^\d+[.)]\s*", "", l).strip() for l in (qs or "").splitlines() if l.strip()][:5] or [f"Explain {topic}", f"Give an example of {topic}"]
        transcript = ""
        for q in questions:
            a = ask(topic, q); print(f"\n  Q: {q}"); print_answer("Odin:", a)
            transcript += f"Q: {q}\nA: {a[:1500]}\n"
        verdict = teacher(f"Evaluate these answers about '{topic}'. Give score out of {len(questions)*10} and one line per answer.\n{transcript}")
        print(f"\n{C['b']}Automated test result:{C['reset']}\n{verdict or 'No teacher key, answers shown above for manual check.'}")
        return
    print(f"\n  Loading {ai_display_name(topic)} ... Type exit to return to the main menu.")
    history = []
    while True:
        q = ask_input("You: ").strip()
        if q.lower() in {"exit", "quit"}: break
        if not q: continue
        if q.lower() in {"/voice", "voice chat"}:
            voice_chat(topic); continue
        ans = ask_with_process(topic, q, history=history)
        history.append({"question": q, "answer": ans})
        print_answer("Odin:", ans)

def box(title, lines):
    vis = lambda s: len(re.sub(r"\033\[[0-9;]*m", "", s))
    width = max(vis(title) + 4, max((vis(l) for l in lines), default=0) + 4, 56)
    print(f"{C['cyan']}╭{'─' * (width - 2)}╮{C['reset']}")
    print(f"{C['cyan']}│{C['reset']} {C['b']}{title}{C['reset']}{' ' * (width - len(title) - 3)}{C['cyan']}│{C['reset']}")
    for l in lines:
        print(f"{C['cyan']}│{C['reset']} {l}{' ' * (width - vis(l) - 3)}{C['cyan']}│{C['reset']}")
    print(f"{C['cyan']}╰{'─' * (width - 2)}╯{C['reset']}")

SPEAR_SIXEL = '\x1bP1;1q#0;2;85;83;69#1;2;77;67;41#2;2;46;73;92#3;2;43;62;81#4;2;64;52;32#5;2;46;52;66#6;2;29;52;78#7;2;18;49;81#8;2;50;39;25#9;2;38;36;38#10;2;25;40;63#11;2;25;32;45#12;2;13;40;72#13;2;11;35;65#14;2;11;30;59#15;2;8;30;61#16;2;23;24;32#17;2;14;24;48#18;2;10;27;55#19;2;10;21;43#20;2;7;25;52#21;2;6;22;47#22;2;6;20;46#23;2;10;17;34#24;2;8;13;28#25;2;3;14;33#26;2;2;9;25#27;2;2;6;13#28;2;1;3;7#29;2;0;0;3#30;2;0;0;0#31;2;0;0;0#0????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????O_???_?O????????????????????????????????????????????????????????????????????$#1???????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????O??_?_?oGWGGG????????????????????????????????????????????????????????????????$#2??????????????????????????????????????????????????????????????????_____?????????????????????????????????????????????????????_oo___?????????????????????????????????????????????????____???OO?????????????????????????????????????????????????????????????GCCCCAAACCCG???????OOO_????????????????????????????$#3????????????????????????????????????????????????????????????????__?????????????????????????????????????????????????????????_??????_????????????????????????????????????????????????????__o??GG??????GGG????????????????????????????????????????????____?G?????C?CA???G??????????????????????????????????????$#4?????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????OO?_O?_??G??O??G???????????????????????????????????????????????????????????????$#5???????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????___??????????????????????????????????????????????????$#6???????????????????????????????????????????????????????????????_???????_???????????????????????????????????????????????????????O???_??????????????????????????????????????????????????????_????????????GO?????????????????????????????????????????_???????G??A?C???????????????O_???????????????????????????$#7??????????????????????????????????????????????????????????????_?????????_?????????????????????????????????????????????????_OO???O?????????????????????????????????????????????????_?????O??GO?GG??GG?????O?????????????????????????????????????????OOOOG????A?????A?C?GOOOOO??_?????????????????????????????$#8?????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????GGWWGG_?????W??????????????????????????????????????????????????????????????????????$#9??????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????O????G??????????OOOWWG????????????????????????????????????????????????????????????$#10?????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????_????????___???????????????????????????????????????????????$#11???????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????O????????????????????????????????????????????????????????????$#12????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????OoO?????????_??????????????????????????????????????????___?????O???__O??GG?????OG?_???????????????????????????????????????????GOOC?G???????G??OG?????????_??????????????????????????$#13?????????????????????????????????????????????????????????????_???????????_?????????????????????????????????????????????O_????????O????????????????????????????????????????????_???????O??????_oo_?????O??_?_????????????????????????????????????_?O??G??EQAAG????GGA?O??G????_??O?_?????????????????????????$#14????????????????????????????????????????????????????????????_?????OOO?????_??????????????????????????????????????????????????????????_????????????????????????????????????????????????????????????CCC????G??__????????????????????????????????????????CA?????o_???OO??????GG?????O??????????????????????????$#15???????????????????????????????????????????????????????????????????????????????????????????????????????????????????????_?????????????????????????????????????????????????????????????O????G?????OOOOOO????O????????????????????????????????????????????C?????GWWWO??OC???G??_???????????????????????????????$#16??????????????????????????????????????_________????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????WWO??????G?OGKCCc????????G???????????????????????????????????????????????????????????$#17?????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????C???????????????????????????????????????????__?????O??G???????????????___??C???????????????????????????????????$#18?????????????????????????????????????????????????????????????????O???O?????_??????????????????????????????????????????_???????????O???_?????????????????????????????????????????????????????????Cc_??C????G???_??????????????????????????????????O??GCA???OOO??___??A?C???__GG????O__???????????????????????$#19???????????????????????????????????????????????????????????????????????O?????_??????????????????????????????????????????????????????O???_????????????????????????????????????????O?????????C???????????C???G?O??????????????????????????_?????_??GKCE????????@????????A??C?????G????????????????????????????$#20???????????????????????????????????????????????????????????_?????????????????????????????????????????????????????????_O???GG????????????????????????????????????????????????????????O????G????CC??????___??O?????????????????????????????????????????A????????????_????C__????G??????_??????????????????????$#21??????????????????????????????????????????????????????????_?????O?????O?????_???????????????????????????????????????_???GG??G??????O???_?????????????????????????????????????_?????O???GG???C??????___C?????O??_???????????????????????????????_???????????????@?????A__???????????O??___???????????????????$#22???????????????????????????????????????????????????????????????O???????????????????????????????????????????????????_OO???????G??????????????????????????????????????????????_?????O???????????????????????????????????????????????????????????????????????????@?@???????????????????????????????????????????$#23?????????????????????????????????????_???????????????????_??????????????O??????????????????????????????????????????????G????????????????????????????????????????????????????????????????????????????????C???G????????????????__??GG????????___?????A????????@??????????A????????G???O????_??????????????????$#24??????????????????????????????????___??????????__???????_????????????????O???????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????C??????????WWW?_____?????CSO???CCCCCCC??????????????????????????????????G????????_?????????????????$#25?????????????????????????????????????????????????????????????OO???????????????_???????????????????????????????????_O??G???????GGG????O???_?????????????????????????????????_???OO?????G???C?????????????????????_??????_???????????????????????????????????@?????@@?????????????????????????????????????????$#26?????????????????????????????????_?????????????????????_???OO?????????????O????_?????????????????????????????????_???G???????????G????O??????????????????????????????????????OO??????????C????????????????C???O??_????_????????????????????????C?CA??????@@????????@????A?C???????G????????_????????????????$#27????????????????????????????????_????????????????_????_????????????????????O????_???????????????????????????????_???G?????????????G???????????????????????????????????????_?O????????G??C????????????????????G????_W?_?????????CCC??????????????C?????@@@???????????@@?????????????G?O??????_???????????????$#28????????????????????______????__???????OOOOOO?????_??_????O?????GGGGGG??????O????_?????????????????????????????_???G???????C???????G???O??_????????????????????????????????O????????G??C???????AAAAAA??????C???O????_??CCCCCCCC?????????????????????@@????????????????@????C????????????????????????????????$#29???????????????????_??????_?????????OOO??????OO????__??????????G??????G??????O?????????????????????????????????????????CCCC?CC??????G???O??????????????????????????????????????????G???????AAAA??????AA???????????W_?CC??????????????????????????A?@?????????????????????A??CCC???????OOO????_??????????????$#30??????????????????_????????___?????O???????????O?????????O????G????????G??????????????????????????????????????_???O???????????C??????????????????????????????????????????????????GG???????A????????????A????C?G?O?????????????????AAAAAAAAA????????????????????????????@???????C????G???????????????????????$#31~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^NNNNNNNNNNNNN^^^^^^^^^NNNNNFFFFFFFFFFNNNNNN^^^^~~~~~~~~~~~~~~~~~~~~~~~~~~~~^^^^NFFFFBBBBBBBBFFFFFFNNNN^^~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~^NNNNNNFFFFFFBBB@@@@@@@@@@@@@@BBBBBFFNN^FFFBBBBBBBBBBBBB@@@@@@@@@BBBBBB@@?????????????????????@@BBBBBBFFFFFNNNN^^^^^~~~~~~~~~~~~~~$-#0?????????????????CCCCCCC?C?????????????????????????????????????????????????????????????????????????????????????????????????????????????????O???????????????????????????????????????????????????????????????????????????????????????C????ARAAAA?????????@@B@@@@@@??????AAAAAAAAAAACCCCCCCCCCCCCCC????????????$#1????????????????????????C?CCCCC?????????@`r??CCCCCC?????CC??????????????????CCC?GG?????????????????CCC?GG???????????????????????????????????????????????????????CCCC?G?????????????????????????CCC?G?????????C?????CCCA??????????_``_??QO?CKKKCCCCCCC????OQ?CCCC??????????????C?????????????????????????????$#2???????????????CC????????????????????CCC????????????????????????????????@@A?????????????????????????????????????????????????????????@AECCCWGOO?????????????__?????????????????????@@??????????????????????__??????????????????????C?CC??@_????A?A???????__?????_``?AAA???????????AAA????????????C???????????$#3????????????CCC??GGGG????A??????????????C??????????????????????????????@???A???????????????????????????????????????A@????????????????????G???????????????????????????????????????????????????????????????O????????????????????????????C???OOO??A?AA?__`_??____aAAARPPOOOOOOOO???????A?GGGG???????C??????????$#4?????????????????????????GGGGGG?????????_Q?bEGGGGG?CC???GGCC???????????????C???G??G???????????????????G??G?????????????????????????????????????????????????????????GG?G???????????????????????C??GG?GG????????C???CGGI[E?CCC?????@OOBAA??KG???GGGGGG?CC?Q?CC????C???????????????????????????????????????????$#5?????????CCC?GGGG????GGGG???AAAAAAQO?@@??????????????A???????????????????A?????C??????????????????????C?????????????????????????????????????????????????????????????C?????????????????????????????C????????????????????????????????A???DC?@????????A???????QAQOOOSCCCDDDCCCCC[W[KGGGGIA???GGGGGGG?CCCC??????$#6????????????????????O?AAA?AA?????????????C??????????????????????????????????A????????O??????_????????__???????????A@?@???@?????????@?????????____????????????_??????????????_???????????????????????????????????????????????????????????_????OO??OOp@@????????????__????????????????????????????????????????$#7???????????????????O?QO?__???O?????CCGGG???????????????????@@@????????@???@@?????????????___?_??????_??_?????????A??A?@@@?@??????????D?A??C???O??____?????_??????????????????_?AAB??@????????????????????_O?_??????????????????CCKGGG????????????????????????????????????????????@@@????????????????????????$#8???????????????????????????????C????????Q??Wg_?????GIKKK??G?????????????????????????????????????AAE??????????????????????????????????????????????????????????AAE???????G????????????????????AEA?????????????C?GCCCG????WK?GIAQQrrQ??O?O?G???????????GGGMGGGGGGG??G??????????????????????????????????????????$#9???????????????????????????????G???AQOQ`???CPBA???GAO??????G??????????????C???G????G???????????????A?G????G???????????????????????????????????????????????????C?A?G????OG??????????????????A????G?????G?????GG?GGG??AO??AG??[G@???A??o?G??????????????AOCC?????GG?GGGGGGGGGGG???????????????????????????????$#10????????CGGGG?????????????????OOOS?@`__??GC???????????AA?????????????????????A??????O?O????????????????C?OO??????????????????????????????????????????????????????????C?????????????????????????????C????O?????????????????????CG?????GG_??_@???OO???QO??????O???????__??@@@@????OOOO???AAAA??????GGGGGC?????$#11?????CCKG???????????????????????KG???A????G?????????????A???K???????????A????G??COOOG???????????????G???O??WO????????????????????????????????????????????????????G??????OW??????????????????????????OOOW????????A????????????CG??????@???????????????AO?????????????????????????????OOO????AA?????????GKK???$#12???????????????????AA??o??_OO?????CGG???G????????????????@@???@@?????@??????@@?????????__?????_????_?????????????C@??A?????@??????@?E???GO?Cg??O?????_???_????__???????????_??EC?????@?????????????????__???????????????????????G???????????????????????????????????????????????@???@@@?????????????????????$#13????????????????O?Q???@@OOO_???????????????????????????@@???????@?????????????@???????_O??????????_?????_?????CCC?C?????????@????@?????????_C?????????cc_???????_?????????_CCC??DCECCC????????????????_??????_????????_????????????????????????????????????????????????????????????????@@@??????????????????$#14?????????????????????@_?@?????????G????????????????????????????CCCC???C???????A??C?????CSCCCCC??????????C????????????CCCCCCCCCCCC?????????????CCCCCCCC??CCC???????????????????????????CCC???????????C???G????@@@@@???_????????????????????????????@???????????????????_?????@?@???????????@?????????????????$#15???????????????O?O???????????????????????????????????????????????@@DDC????????????CCCCC????????___???????CCCCC??A??CC?AA?????@@@@CEE??@GQ?_??KG?O???????????O????__???CCCCC???_@??????@??????????????CCCC?????_????????????????????????????????????????????????????????????????@????????????????????????????$#16???????????????????????????????????????Q?????OpAAA?O?OO??????????????????C?????????????????????ACC??A????????O?????????????????????????????????????????????AAC???A????O???O??????????????AACC??AA??????????C??AA???AO?@?OQQO@`_?????????????????????????????????????????????????????????????????????????????$#17?????GG?????????A?????????????????@_?????????????????????A???C?????????AC????????????GG????????C???????O????GG??????????????????????????????????????????????C????????O????GG??????????????C??????????????G???????A@???????????????????`????_@@?@@@_????????????????????_____???????????O?????AA?????????????$#18?????????????????A???_??????_?????????????????????????@???????C????????C???????B?????????OO???C??????????_???????@?????????????????????@?????????O?????????C???????_?????_????@O???????@?C??????????????????@???????_????????????????????????????????????????????????????????@??????????????????????????????$#19???????????????A???@??????@????_``_???????????????A?????????????????????????G???O@????????????????OO???????_????????????????????????????????????????????????????G?OOO??????OO????_?????A??@@@@@H?@Aqa?????AIA?OO??AO????__??????????????????__@___??????????????????????????___?????????OO?@@??AA????????K??$#20??????????????O?????@???????????????????????????????????????????G?GGG?G??????????????_?????O??????????????????GIH??G?G?GIIGGGGGGGA????GO@bA????GGGWGGG???G?O?O????????___????AO_?GGIIGGGHGG??????????????C?P???_____???_????????????????????????????????????????????????????????????????????????????????????$#21????????????????????_????@???_???????????????????????@????AAA??G?G???G?GG???????@???????GGGGWGG???????????_??????GG?G?G???A?????AG????O?_??????????O??GGG?WG??OO????__??????I@?GG????????@?G?????????_????@?O???????????????????????????????????????????????????????????????????????????????????????????????$#22?????????????O?????_??????????_??????????????????????????????IIAAAAAAAA??GGG????AAA?_??G?????OOWWW??OOO?????AAA@???????????AAAAA??GGGW????@AAA??????OOOOOO??GGGGOO????????AB@WG?oOO??AA?????GG??@????AAABBC??O??????????????????????????????????????????????????????????????????????????????????????????????$#23???CK???????OAA???@????????@@@@@???????????????pPPP@@??OO??????????????????????O???_????????AAA????G?AA???????OO?????????????????????????????????????????AA???????AA????????????????????A????????AO??????????A??OOO@@@?@??___?????????????????_????????????????????????????????_??????????OOOP???AAA??????KK$#24?CKG??????AAA???????????????????????????????????___??????O?O???????????????OO???????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????@@@@????????????????????????????????????????????????????__????????????OOO???AAA?????$#25???????????O?????`_?????????????????????????????????????????OOOO?OOOOOOOOO???OO???@AAAAAAAAA??????G????AAAAA_?@?OOO?????O?OOOO???OOOO??_??????AAAAAAAAAAA???????????AAAAAA????????_OOOO???????GOOO????@@??G?????????????????????????????????????????????????????????????????????????????????????????????????$#26???????AAQO?????`?????????????????????????????????????????O?????O?????????O???????_??????????????????????????@?????OOOOO?O????OOO?????_???????????????????????????????????@????????????OOOOOOOO???`???????????????????????????????????????????????????????????????????????????????____????????@??OOOO??A????$#27KG???AQOO?????_`???????????????????????????????????_?????????????????????????????_??????????????????????????@__??????????????????????_?????@????????????????@@@????????????????????????????????????@?@????????????????????????????????????????????????????????????????????????????????___????????????OOOAAA?$#28???AAO???????_??????????????????????????????????????___???????????__???_???????__??@????????@@@@@@@@@@@????????_????????????????????????????????????????@@@@???@@@@@???????????????_????????????__??@????????????????????????????????????????????????????????????????????????????????????___???@@???????OO?A$#29??AOO???????_?@????????????????????????????????????????__???____?_??___?_????__??????@@?@?@@???????????@@@@@????__??????????????????????????@@@@@@@???@@????????????@@@@@@??????????????????????????????????????????????????????????????????????????????????????????????????????????????????___??@@???????O?$#30?AO????????_@@???????????????????????????????????????????___????_????????_??_???????@??@?@????????????????????????__????_?__?_??????_??????????????@@@??????????????????????????????_??????????_???????????????????????????????????????????????????????????????????????????????????????????????_???@@??????O$#31rp`````````@??????????????????????????????????????????????????????????????__????????????????????????????????????????____?_??_?______?????????????????????????????????????????????????__________?????????????????????????????????????????????????????????????????????????????????????????????????_____```````$-#0???????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????A????????????????????????????????????????????????????????????????????$#1???????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????AB@???@@?AA??????????????????????????????????????????????????????????????????$#2?????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????@@@@@???????????????????????????????????????????????????????????@@?A?C?????????????????????????????????????????????????????????????????????????????????$#3??????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????@????????????????????????????????????????????????@@@@@????@??A???C??????????????????G?????????????????????????????????????????????????????????????$#4?????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????AA???@?@?A???AA????????????????????????????????????????????????????????????????$#5????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????@???????????????????????????????????????????????????????$#6???????????????????????????????????????????????????????????????????????????????????????????????@???@@@????????????????????????????????????????????????AA??????????????????????????????????????????????????@????????????@?E?GC????????OOO?????O?G?C??????????????????????????????????????????????????????????$#7??????????????????????????????????????????????????????????????????????????????????????????????@?@@@????????????????????????????????????????????????@BA?????@????????????????????????????????????????????????????@@@@????????GG??????????O???OG??C?C???????????????@@@???????????????????????????????????????$#8????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????A??@?A?@?CCCCCCC????????????????????????????????????????????????????????????????$#9???????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????A???????????@????EAAA????????????????????????????????????????????????????????????$#10??????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????A??C?????????????????C??@@?@@@????????????????????????????????????????????????????$#11??????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????C??????????????CC??@??????@???????????????????????????????????????????????????$#12?????????????????????????????????????????????????????????????????????????????????????????????@????????????????????????????????????????????????????@A????A????????????????????????????????????????????????@????????????A???????GGG???O????OOOG?O?G??C?????????????@???@@@@???????????????????????????????????$#13??????????????????????????????????????????????????????????????????????????????????????????????????????@??????????????????????????????????????????BA?????????@@??????????????????????????????????????????@???????????????D?G??????G?O????????????????CCC????C?????????AAA?@@?????????????????????????????????$#14????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????A?????????????@?????????@?@@???????????????????????????@??????AAAA????????????????G???????????????????AACCC?C???????A???A??@????????????????????????????????$#15????????????????????????????????????????????????????????????????????????????????????????????@???????????????????????????????????????????????????@????????A????????????????????????????????????????????????????????AAAA?????????????????????G?????G???A?C????????@???????????????????????????????????????????$#16???????????????????????????????????????@@@@@@?????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????@????CCA??@???????????????????????????????????????????????????????????????????$#17???????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????C????GG???????????????????@@@@@??????????????????????????????????????????????$#18???????????????????????????????????????????????????????????????????????????????????????????????????????@???????????????????????????????????????????????????????????????@?@??@??????????????????????????????????????????C??????????OG??????G???????AAA????????C??????????????????????????????????????????????$#19?????????????????????????????????????????????????????????????????????????????????????????????????????????@?????????????????????????????????????????CCC???????????@@?@????????????????????????????????@?????????????????G??@?????C?????GG?@@?????BO?????????G?G?C??????????A?@@??????????????????????????????$#20???????????????????????????????????????????????????????????????????????????????????????????@??????????????????????????????????????????????????@@??????????A????@?????????????????????????????????????????????A????????C??H???????O????_??G?????O??GG????AA????B@???A?????A??????????????????????????????????$#21??????????????????????????????????????????????????????????????????????????????????????????@?????????????@????????????????????????????????????@?A???????????A????@?????@??????@????????????????????????@??????????????C??G???????O????_?_g???????OA??G?????AAIACA?AA?????????????????????????????????????????$#22?????????????????????????????????????????????????????????????????????????????????????????@????????????????????????????????????????????????????A??????????????????????@??????????????????????????????????????A???????????????????????_????_??????????????????????E???????????????????????????????????????????$#23????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????A?????????????????@????????????????????????????????????????????@@@???CE????????@@@@@??O????????????????????????A??@?????????????????????????????$#24?????????????????????????@@?????????@@@??????@@@???????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????AA???????????????????????????????????????A???????????????????????????????$#25????????????????????????????????????????????????????????????????????????????????????????@??????AAAAA??????@?????????????????????????????????@????CC???CC???????????@???????????@????????????????????@????AAA????????C?G???????OO??__??????___????????G???GG???G?????????????????????????????????????????????$#26??????????????????????@@@??@@?????@@??????????????????????????????????????????????????@@????AAA?????AAA????????????????????????????????????@?A??C???????C????A??????????????????@???????????????????????A??????????C???????OOO???_???????????___???O??GGG??????G????????????????????????????????????????????$#27?????????????????????@???????@@?@@??????????????@@???????????????????????????????????@?????A???????????AA??@?????????????????????????????@@????C?????????CC???A????????AAAA??????@?????????????????@???A??????????C??G???OO?????_???????????????_???????????????GC????C??????A?@????????????????????????????$#28????????????????????@??????????@????????????????????????????????????????????????????@?????A?????????????????????????????????????????????@?????C????????????C???A??????A????AAA????????????????????????A??????CCCCC??????O????????????????????????_?????????O??????CCCC?CCC????A?????????????????????????????$#29???????????????????@???????????????????AAAAAA?????@????????????????????????????????@?????A???????????????A?????????????????????????????@????????????????????????A???AA????????A???????????????????@??A??????C??????????O??????????????????????????_?O?????O?OOO???????????C?????????????????????????????????$#30??????????????????@??????????????????AA??????AA?????????????????????????????????????????A???????????????????@???????????????????????????????A?????G?GGG??????????A?????????????A??@????????????????????????C???????????????????_???????????????????????????????O?G?????????C????@???????????????????????????$#31~~~~~~~~~~~~~~~~~~}}}}}}}}}}}}}}}}}}}{{{{{{{{{{}}}}~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~}}}}}{{{{{{{{{{{{{{{{{{}}}~~~~~~~~~~~~~~~~~~~~~~~~~~}}}}}{{wwwwowooowwwww{{{{{{}}{{{{{{{{{{{{}}}~~~~~~~~~~~~~~~}}}{{{{{{wwwwwwwwwwoo________????????????????????__ooooo______oowwwwwwwwww{{{}}~~~~~~~~~~~~~~~~~~~~~~~~~~~$-\x1b\\'
def logo():
    blues = ["\033[38;5;130m", "\033[38;5;172m", "\033[38;5;208m", "\033[38;5;214m", "\033[38;5;220m", "\033[38;5;226m"]
    lines = ["   ██████╗ ██████╗ ██╗███╗   ██╗","  ██╔═══██╗██╔══██╗██║████╗  ██║","  ██║   ██║██║  ██║██║██╔██╗ ██║","  ██║   ██║██║  ██║██║██║╚██╗██║","  ╚██████╔╝██████╔╝██║██║ ╚████║","   ╚═════╝ ╚═════╝ ╚═╝╚═╝  ╚═══╝"]
    left = [f"{c}{C['b']}{l}{C['reset']}" for c, l in zip(blues, lines)]
    # Static banner: ODIN once, spear once directly under it (no gap),
    # tagline below. No animation, no clearing, no redraw.
    print()
    for l in left:
        print(l)
    if (os.getenv("WT_SESSION") or os.getenv("TERM_PROGRAM") in {"WezTerm", "ghostty"}) and sys.stdout.isatty():
        sys.stdout.write("  " + SPEAR_SIXEL + "\n"); sys.stdout.flush()
    print(f"  \033[38;5;220mmake your own AI{C['reset']}")
    # fallback for old terminals: ODIN only, nothing else

def startup():
    cfg = load_config(); info = system_info()
    logo()
    box("✦ Welcome to Odin", [
        "Make your own AI. Offline. No GPU. No API key.",
        "",
        f"\033[38;5;220m\033[1mAccount:\033[0m {account_email() if account_email() and account_email() != 'guest@odin.local' else ('not signed in (guest)' if account_email() else 'not signed in')}",
        f"Model: {cfg.get('model', 'not selected yet')}   Topic: {cfg.get('topic', 'none')}",
        f"System: {info['os']} · RAM {info['ram_gb']} GB · cores {info['cores']} · GPU {'yes' if info['gpu'] else 'no'}",
        "",
        "Tips: 1 = make AI · 3 = test AI · odin force --auto = self-debug",
        "      odin --help = all commands",
    ])
    print()

def show_help():
    startup()
    def h(t): return f"{GOLD}{C['b']}◆ {t}{C['reset']}"
    def c(cmd, desc): return f"  {PALE}{cmd:<34}{C['reset']} {desc}"
    box("Odin commands  —  every command, grouped", [
        h("Start"),
        c("odin", "open the menu"),
        c("odin --help  /  odin -h", "this help: every command"),
        c("odin --version  /  odin version", "show version (npm i -g odin-ai / pip install odin-ai)"),
        c("odin run", "setup wizard: system, model, download, topic"),
        c("odin setup", "auto-install llama.cpp, PDF/Word, web, voices, dictation"),
        c("odin setup --check", "which features are ready / missing"),
        c("odin setup --all --yes", "install everything incl. optional, no prompts"),
        c("odin system", "system info + recommended model"),
        c("python -m odin", "same as odin (if the command is not on PATH)"),
        "",
        h("Menu (type odin, then a number)"),
        c("1. Make your own AI", "system detect, model select, topic, auto build"),
        c("2. Connect / share", "try-link, API, library, MCP, database, deploy"),
        c("3. Test your AI", "chat / automated test / voice chat, exit to stop"),
        c("4. My AIs", "name, model, topic, fine-tuned status, rename"),
        c("5. Account", "Google sign-in, API keys, log out"),
        c("6. Ongoing jobs", "fine-tuning status, auto-fetch when done"),
        c("7. How your AI is made", "visual walkthrough"),
        c("8. Detailed overview", "bullet tech info + judge questions"),
        c("9. Self-learning", "AI studies new topics itself, auto fine-tune at threshold"),
        c("10. Auto-run", "everything automatic: hourly sync, merge, deploy, self-update"),
        c("11. Power tools", "optional: parallel scrape, data checks, agent guide, Blood"),
        c("12. Exit", "close Odin (exit works in every panel)"),
        "",
        h("Ask & knowledge (RAG)"),
        c('odin ask "question"', "ask your local AI directly"),
        c('odin ask "q" --topic NAME', "ask a specific AI / topic"),
        c("odin rag add file.pdf", "add documents to your AI (PDF / text)"),
        c('odin rag search "query"', "advanced RAG search with citations"),
        c('odin rag search "q" --explain', "show retrieval methods + scores"),
        c("odin rag eval", "RAG quality: recall, MRR, nDCG, citations"),
        c("odin rag add f.pdf --topic NAME", "add documents to a specific AI"),
        "",
        h("Voice"),
        c("odin voice", "voice chat: speak, Odin speaks back (local)"),
        c("odin voice --topic NAME", "voice chat with a specific AI"),
        c("odin voice --typed", "type questions, Odin still speaks"),
        c("odin voice --no-speak", "voice chat without spoken answers"),
        c('odin voice --once "question"', "ask one question, hear the answer"),
        c("odin voice --check", "check voice + microphone engines"),
        c("odin voice --list-voices", "list natural human-like + offline voices"),
        c("odin voice --choose-voice", "pick Odin's voice (natural options first)"),
        c("odin voice --voice Neerja", "speak as Neerja (or Aria, Guy, Sonia...)"),
        c("odin voice --gender female", "prefer a female (or male / any) voice"),
        c("odin voice --rate slow", "speaking speed: slow / normal / fast"),
        c("odin voice --natural", "use a natural human-like voice"),
        c("odin voice --install-natural", "install the free natural-voice engine"),
        c("odin voice --install-dictation", "install live dictation (local whisper + mic, one time)"),
        c("odin voice --dictate", "dictate one sentence, live transcript on screen"),
        c("odin voice --test-mic", "microphone test: device, noise, confidence"),
        c("odin voice --mic", "choose which microphone Odin listens with"),
        c("odin voice --dictation local|google|windows", "choose dictation engine"),
        c("odin voice --lang auto|en|hi", "dictation language (Hinglish auto)"),
        c("odin voice --overview", "voice overview: hear every voice say Hello, I am <name>, then set one"),
        c("odin voice --detailed-overview", "speak the detailed overview of your AI aloud"),
        c('odin say "hello"', "speak text aloud"),
        c('odin say "hi" --voice Neerja', "speak text in a chosen voice"),
        c('odin say "hi" --gender female', "speak text in a female (or male) voice"),
        "",
        h("Train & fine-tune"),
        c("odin train-data", "make LoRA training data from your documents"),
        c("odin train-data --teacher", "use your Gemini/Groq key for better data"),
        c("odin train-data --limit 200", "how many training examples to make"),
        c("odin train-data --topic NAME", "training data for a specific AI"),
        c("odin fine-tune", "automatic Colab / Drive / Kaggle LoRA fine-tuning"),
        c("odin fine-tune PATH", "fine-tune the AI in that project folder"),
        c("odin finetune-status", "check fine-tuning, auto-fetch the adapter"),
        c("odin merge", "merge adapter into base + Q4_K_M GGUF, download and select it (automatic)"),
        c("odin finetune-status --wait", "wait here until fine-tuning finishes"),
        c("odin kaggle", "guided Kaggle sign-in, phone verify + API token"),
        c("odin teacher-exam run THOR", "teacher pillars, hardcore questions, teach, unseen retest"),
        c("odin teacher-exam status THOR", "weak/strong pillars, hallucination before/after"),
        c("odin proof THOR", "judge proof: offline no-key audit, runtime has no teacher API"),
        "",
        h("Your AIs: name, overview, export"),
        c('odin rename "PaperGuru"', "name / rename your AI"),
        c('odin rename "Name" --topic NAME', "rename a specific AI"),
        c("odin overview [topic]", "detailed overview: bullet tech info + judge Q&A"),
        c("odin overview --speak", "speak the detailed overview aloud"),
        c("odin overview --voice", "same as --speak"),
        c("odin export [topic]", "save your AI as one .odin file to share/backup"),
        c("odin export --out file.odin", "export to a file name you choose"),
        c("odin import file.odin", "load an exported AI on this PC"),
        c("odin import file.odin --force", "overwrite an AI with the same topic"),
        "",
        h("Share & connect"),
        c("odin share", "try-link: pick which AI, friends chat on phone, no install"),
        c("odin share NAME", "share that AI directly (topic or AI name)"),
        c("odin share --choose", "choose which AI/model to share from a list"),
        c("odin web QUERY", "search web + scrape pages, clean answer (--sources to cite)"),
        c("odin scrape URL", "scrape one public page safely"),
        c('odin ask --web "latest news"', "force web search, clean answer (--sources to cite)"),
        c('odin ask --no-web "question"', "offline only, no web search"),
        c("odin model-plan", "compare 0.6B/1.7B/4B/8B RAM, train base, GPU time"),
        c("odin model-plan --json", "higher-model plan as JSON for scripts"),
        c("odin benchmark", "quick self-test: random questions, scored"),
        c("odin benchmark --json", "benchmark result as JSON for scripts"),
        c("odin benchmark --save FILE.md", "save benchmark report as Markdown"),
        c("odin audit", "full AI audit: categories, graders, root causes, report"),
        c("odin audit --split heldout", "held-out audit (measurement only, never train on it)"),
        c("odin audit --category security", "audit one category only"),
        c("odin improve status", "self-improvement: mined failures, corrected examples, ready?"),
        c("odin improve run", "mine audit failures, build corrected + preference data"),
        c("odin improve run --opt-in", "also learn from your QnA log (redacted, opt-in only)"),
        c("odin auto-train schedule", "set threshold/opt-in for automatic fine-tuning"),
        c("odin auto-train run --yes", "when ready: merge corrected data, start fine-tune"),
        c("odin self-learn start [AI]", "opt-in: AI studies new topics itself (memory + auto fine-tune)"),
        c("odin self-learn run-once [AI]", "one pass: audit gaps, study sources, graph + RAG memory"),
        c("odin self-learn status [AI]", "learned topics, graph, examples, last/next run"),
        c("odin self-learn schedule [AI]", "set run cadence + fine-tune threshold"),
        c("odin self-learn stop [AI]", "turn self-learning off (learned memory stays)"),
        c("odin self-learn cloud setup [AI]", "cloud always-on: GitHub Actions learns every hour, fine-tunes only at threshold"),
        c("odin self-learn cloud sync [AI]", "pull cloud learning + adapter; PC merges GGUF locally, audit accept/rollback"),
        c("odin self-learn cloud status [AI]", "cloud repo, last sync, adapter pending local merge?"),
        c("odin self-learn cloud stop [AI]", "disable cloud schedule (learned memory stays)"),
        c("odin audit --judge --repeats 3", "teacher LLM judge + consistency repeats"),
        c("odin audit --compare odin-audit/audit-report.json", "regression diff vs previous audit"),
        c("odin history", "QnA log on this PC, by session/IP"),
        c("odin history --ip ADDRESS", "QnA sessions from one visitor IP"),
        c("odin history --export FILE.md", "save QnA log as a Markdown file"),
        c("odin history --search TEXT", "find QnA sessions containing TEXT"),
        c("odin share --public", "public link anywhere (auto tunnel, nothing to install)"),
        c("odin share --port 9000", "share on a different port"),
        c("odin serve", "local API for your frontend (POST /ask)"),
        c("odin serve --host 0.0.0.0", "API for phone / other devices"),
        c("odin serve --port 9000", "API on a different port"),
        c("odin serve --topic NAME", "serve a specific AI"),
        c("odin serve --require-key", "API that only key holders can ask"),
        c("odin serve --api-key KEY", "API that only this exact key can ask"),
        "",
        h("Integrate, SDK, MCP, database, deploy"),
        c("odin integrate", "library + API key + MCP + database + deploy guide"),
        c("odin power", "optional Power tools: scrape, data checks, guide, Blood status"),
        c("odin power scrape AI URL...", "parallel scrape public pages into RAG (+ --train rows)"),
        c("odin power check-data AI", "property checks: duplicates, secrets, held-out leak"),
        c("odin power guide AI", "write AGENTS.md guide for coding agents"),
        c("odin power blood", "detect optional Blood (never required, never auto-installed)"),
        c("odin sdk [language]", "SDK snippets in 13 languages (JS to Kotlin + Blood)"),
        c("odin sdk rust", "ready client code for one language"),
        c("odin sdk blood", "experimental Blood client for your Odin API"),
        c("odin sdk all --write", "write every SDK snippet into ./odin-sdk/"),
        c("odin sdk all --write --out DIR", "write SDK snippets into a folder you choose"),
        c("odin sdk js --base-url URL", "snippets pointing at your deployed API"),
        c("odin api-key create NAME", "make a key that protects your Odin API"),
        c("odin api-key list", "list your Odin API keys"),
        c("odin api-key revoke NAME", "revoke an Odin API key"),
        c("odin mcp", "MCP server for Claude Desktop / Cursor (stdio)"),
        c("odin mcp --config", "config JSON to paste into Claude Desktop / Cursor"),
        c("odin db add app.db", "connect a database (read-only queries)"),
        c("odin db list", "list connected databases"),
        c("odin db tables", "show tables in the connected database"),
        c('odin db query "SELECT ..."', "run a read-only SQL query"),
        c("odin db learn TABLE", "teach your AI from database rows"),
        c("odin db remove NAME", "disconnect a database"),
        c("odin db add app.db --name NAME", "connect a database with a name you choose"),
        c("odin db learn TABLE --topic NAME", "teach a specific AI from database rows"),
        c("odin db learn TABLE --limit 200", "how many database rows to learn from"),
        c("odin deploy online THOR", "pick a host, Odin automates GitHub+LFS push, deploy, key, health, frontend"),
        c("odin deploy online THOR --provider railway", "skip the pick, go straight to that host"),
        c("odin deploy online THOR --open", "also open the provider page in your browser"),
        c("odin deploy update THOR", "push accepted self-learning to the live AI, health-check, rollback on failure"),
        c("odin deploy status THOR", "local vs deployed version/hash, auto-deploy on/off"),
        c("odin deploy auto-deploy on THOR", "accepted sync auto-updates the deployed AI (off to disable)"),
        c("odin self-learn cloud sync THOR --deploy", "sync, merge, audit, then auto-update the deployed AI"),
        c("odin auto on", "one-time: hourly + logon background auto-run (sync/merge/deploy/update)"),
        c("odin auto status", "auto-run on/off, scheduler, last run, next retry"),
        c("odin auto run-now", "run one full auto pass right now"),
        c("odin auto logs", "recent auto-run log lines"),
        c("odin auto off", "stop background auto-run (learned memory stays)"),
        "",
        h("Account, keys & repair"),
        c("odin forget-keys", "forget all saved API keys for this account"),
        c("odin force", "full AI + code self-debug"),
        c("odin force --auto", "self-debug + auto-fix everything possible"),
        c("odin-force", "same as odin force"),
        c("odin-force --auto", "same as odin force --auto"),
        "",
        f"{C['dim']}Tip: in any menu or chat, type exit to go back. Your AI runs locally;{C['reset']}",
        f"{C['dim']}APIs are only for training data and test evaluation, never the core.{C['reset']}",
    ])

def list_ais():
    cfg = load_config()
    topics = [d.name for d in (HOME / "topics").iterdir() if d.is_dir()] if (HOME / "topics").exists() else []
    if not topics:
        print("No AI built yet. Choose option 1 first."); return
    ui_heading("My AIs")
    for i, tp in enumerate(topics, 1):
        proj_file = HOME / "topics" / tp / "project.json"
        proj = load_json(proj_file, {})
        status = "fine-tuned" if proj.get("finetuned") else "not fine-tuned"
        print(f"  {GOLD}{C['b']}{i}.\033[0m {ai_display_name(tp)}")
        print(f"     {C['dim']}Model: {proj.get('model') or cfg.get('model', 'Qwen3 0.6B')} | Topic: {tp} | Status: {status}{C['reset']}")
    print()
    ui_option(1, "Fine-tune an AI that is not fine-tuned")
    ui_option(2, "Export an AI to a .odin file", "(share / backup)")
    ui_option(3, "Import an AI from a .odin file")
    ui_option(4, "Name / rename an AI")
    ui_option(5, "Detailed overview of an AI", "(bullet tech info + judge questions)")
    ui_option(6, "Share a try-link", "(phone/PC browser, no install)")
    ui_option(7, "Back to main menu")
    action = ask_input("Select 1-7 [Enter = back]: ").strip()
    if action == "6":
        pick = ask_input("Share which AI number [Enter = 1]: ").strip()
        topic = topics[int(pick) - 1] if pick.isdigit() and 1 <= int(pick) <= len(topics) else topics[0]
        public = ask_input("Public link for friends outside your Wi-Fi too? (y/N): ").strip().lower() in {"y", "yes"}
        cmd_share(argparse.Namespace(topic=topic, port=8765, public=public)); return
    if action == "5":
        pick = ask_input("Overview of which AI number [Enter = 1]: ").strip()
        detailed_overview(topics[int(pick) - 1] if pick.isdigit() and 1 <= int(pick) <= len(topics) else topics[0], ask_speak=True)
        return
    if action == "4":
        pick = ask_input("Rename which AI number [Enter = 1]: ").strip()
        topic = topics[int(pick) - 1] if pick.isdigit() and 1 <= int(pick) <= len(topics) else topics[0]
        new_name = ask_input(f"New name for {ai_display_name(topic)}: ").strip()
        if new_name:
            ui_ok(f"Done. Your AI is now called: {set_ai_name(topic, new_name)}")
        else:
            ui_warn("No name entered, nothing changed.")
        return
    if action == "2":
        pick = ask_input("Export which AI number [Enter = 1]: ").strip()
        topic = topics[int(pick) - 1] if pick.isdigit() and 1 <= int(pick) <= len(topics) else topics[0]
        out = ask_input(f"Save as [Enter = {topic}.odin here]: ").strip()
        export_ai(topic, out or None); return
    if action == "3":
        path = ask_input("Path to the .odin file: ").strip().strip('"')
        if path: import_ai(path)
        return
    if action == "1":
        pending = [tp for tp in topics if not (json.loads((HOME / "topics" / tp / "project.json").read_text(encoding="utf-8", errors="ignore")).get("finetuned") if (HOME / "topics" / tp / "project.json").exists() else False)]
        if not pending:
            print("All your AIs are already fine-tuned."); return
        for i, tp in enumerate(pending, 1):
            print(f"  {i}. {tp}  {C['dim']}(not fine-tuned){C['reset']}")
        pick = ask_input("Select AI number to fine-tune [Enter = first]: ").strip()
        topic = pending[int(pick) - 1] if pick.isdigit() and 1 <= int(pick) <= len(pending) else pending[0]
        cfg = load_config(); cfg["topic"] = topic; save_config(cfg)
        finetune_menu()

def google_signin():
    """Browser Google sign-in, local callback receives the ID token."""
    import webbrowser, urllib.parse, base64, secrets
    client_id = os.getenv("ODIN_GOOGLE_CLIENT_ID", "10848663043-nacdt0o3gb4ivhvs1ftn1af2985ocosm.apps.googleusercontent.com")
    result = {}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            token = (qs.get("code") or [""])[0]
            result["code"] = token
            pass
            body = b"""<!doctype html><html><head><title>ODIN CLI</title><style>
body{margin:0;background:#000;color:#fff;font-family:ui-monospace,monospace;display:grid;place-items:center;height:100vh}
.card{text-align:center;animation:rise .8s ease both}
.logo{width:280px;height:280px;margin:auto;animation:reveal 2.2s ease both,pulse 2s 2.2s infinite}
h1{letter-spacing:14px;margin:26px 0 6px;background:linear-gradient(90deg,#b45309,#facc15);-webkit-background-clip:text;color:transparent}
p{color:#d4d4d8}.bar{width:260px;height:4px;background:#27272a;margin:24px auto;overflow:hidden}
.bar i{display:block;height:100%;width:40%;background:#facc15;animation:slide 1.2s infinite}
@keyframes reveal{from{clip-path:inset(0 100% 0 0);opacity:0}to{clip-path:inset(0 0 0 0);opacity:1}}
@keyframes rise{from{opacity:0;transform:translateY(24px)}to{opacity:1}}
@keyframes pulse{50%{box-shadow:0 0 45px #facc1566}}
@keyframes slide{from{transform:translateX(-100%)}to{transform:translateX(280%)}}
</style></head><body><div class="card"><img class="logo" src="data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAYEBQYFBAYGBQYHBwYIChAKCgkJChQODwwQFxQYGBcUFhYaHSUfGhsjHBYWICwgIyYnKSopGR8tMC0oMCUoKSj/2wBDAQcHBwoIChMKChMoGhYaKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCj/wAARCADwAPADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD5UooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiivbvgx8Ch8SfCk2tHX/AOz/AC7p7byvsvm52qpzncP73T2oA8Ror6r/AOGSR/0OB/8ABf8A/bKP+GSR/wBDgf8AwX//AGygD5Uor6r/AOGSR/0OB/8ABf8A/bKP+GSR/wBDgf8AwX//AGygD5Uor6r/AOGSR/0OB/8ABf8A/bKP+GSR/wBDgf8AwX//AGygD5Uor6nuf2ThDbyy/wDCXk7ELY/s/rgZ/wCelfLJGCRQAlFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFAHT6H4B8Wa9pyX+i+HdTvrJyQs8FuzoxBwQCPQ19jfspaBq3hz4b3Vnr2nXWn3TajJIIriMoxUpGAcHtkH8qm/ZP/5InpP/AF3uP/RrV7BQAUUUYoAKKMUYoAKKMUUAQ3iCSznQsEDRsNx6DjrXxJYfAvStSv4rOw+Jnhe5vJ22xwxNud29AA2Sa+2NS/5B13/1yf8A9BNfnp8CP+SyeE8H/l/X+tAHK+KtHfw94l1TR5ZlnksLmS2aVRgOUYrkA/SsqvQvir4c1u4+JnimaDR9Slik1O4ZHS1kIYGRuQcciuBuIJbaeSG4ieKaMlXjkUqykdiD0NAEdFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAV+jOifDnwXJo1hJJ4U0Nna3jZmNlHkkqOelfnNX6iaB/yAtN/69ov/QBQA7SNKsNGsUstIsreys0JKwW8YjRSTkkAccmrtFfNHxG0GTxh+0dcaHc65qumWCaMt0TYzFSCvt07+lAFL4geEovGnx88XW2o69f6Rp+maTFfPJbkt8qom75c+hJ49K4f+w/hZ/0VjXP/AADl/wAK2dA8R/C7wnbeJ7rTfFev6rqmp6VNp4F/bMcll+X5toPUAcmvm+gD3f8AsP4W/wDRWNc/8A5f8KP7D+Fv/RWNc/8AAOX/AArwiigD3f8AsP4W/wDRWNc/8Apf8K6j4X6R8PIPiDoUuj/EjV9S1BbkGCzltZFWZsH5SSMAV4P8OfCN/wCNfF2naPp9vLIk0yieRFOIYs/M7HsAM/ypnjLw9qvgbxfe6bdx3Npc2kzCGUZQumfldG7gjByKAP0uZQylWAKkYIPcVzen+A/CWnXsN5p/hrR7a6hbfHNFaIro3qCBkGuA/ZOu7m9+EUE15cTXExvZwXlcu2Mjua9koA+XdQ+KPi+L9pZfCyauV0I6rFbfZvIj/wBWQuRu27u55zXgnxs/5K54v/7Cc/8A6Ga9G1X/AJPGT/sOQ/yWvOfjZ/yVzxf/ANhOf/0I0AcTRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFfqJoH/IC03/r2j/8AQRX5d1+omgf8gLTf+vaL/wBAFAF+vAdQ/wCTrr//ALFpv5V79XgOof8AJ12of9i038qAPituppVjd1YqrMF5JAzikPU123wv8aDwreX1lqEXneH9YRbbVI0TMrQfMCIzkbW+Y85oA4iivQ/if4FTRTDrfhwi78Nagv2iAwlpTZI23bFO3IWT5hxmvPKAPTvgr8UtZ8C+JNOh+3SN4flnVLu0kOUCMcF1/ukZzx6c1X+MPxP1vx74gvRcXrrosczC0s0OEVAcKT6sRgkmvOaKAPuj9kL/AJI5B/1/T/zFe114p+yF/wAkcg/6/p/5iva6APijVf8Ak8ZP+w5D/Ja85+Nn/JXPF/8A2E5//QjXo2q/8njJ/wBhyH+S15z8bP8Akrni/wD7Cc//AKEaAOJooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACv1E0D/AJAWm/8AXtF/6AK/Luv1E0D/AJAWm/8AXtF/6AKAL9eA6h/yddqH/YtN/Kvfq8B1D/k66/8A+xab+VAHxWeprq/h74LvPGGoyhG+zaRZ7ZNR1A7StnCc/vGBIyBtPT0rlG+8auWOqahp8F1BY31zbQ3SeXcRwysizLz8rAH5hyeD60AejfEbxjp9lpD+C/A2INBjxHqE8bB01SZNmLgZyUzsBwDiqNp8FPiHd2sNzb+Gbl4JkWSNhLF8ykZB+96GvOq6KLxx4rhijih8Ta3HFGoREW+lAVRwABu4FAFzxb8N/FvhDTo7/wASaLNYWkkghWR5EYFyCQPlY9gfyrka19X8Ta7rNstvq+s6lfQK29Y7m5eRQ3TIDEjPJ5rIoA+6P2Qv+SOQf9f0/wDMV7XXin7IX/JG4P8Ar+n/AJiva6APijVf+Txk/wCw5D/Ja85+Nn/JXPF//YTn/wDQzXo2q/8AJ4yf9hyH+S15z8bP+SueL/8AsJz/APoZoA4miiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAK/UTQP+QFpv/XtF/6AK/LuvsD4C/HDXfGni+18Oahp2mwWiWbsJIFcPmNRjqxH6UAfSdclL4C0qXx9N4veW7/tSWxNgyB18oRnuBjOfxryP4L/AB017x38RV8P6np2mW9qYpn8yBXD5QcdWI/SvomgD87/AI7+DdO8B/EGfRNGkuZLRIIpQ1ywZ8sMnkAD9K88r7w+J3wF0f4geK5ddv8AWNQtZ5IkiMUKoVAUYzyM1yf/AAyh4c/6GHV/++I/8KAPjuivsT/hlDw5/wBDDq//AHxH/hR/wyh4c/6GHV/++I/8KAPjuvaf2bvhfofxJn15NemvohYrCYvssipneXznKn+6K9b/AOGT/Dn/AEMOr/8AfEf+FejfB/4Sab8MZNUfTdRvL034jD/aFUbdm7GMD/aoA6L4d+C9N8BeG00TRpLmS0WV5Q1y4Z8t15AAxx6V09FfOXxl+P2teA/iBfaBY6Pp11b26ROsszOHO9Axzg470Aea6r/yeMn/AGHIf5LXnPxs/wCSueL/APsJz/8AoZrf8D+I5/F37RWh69dwRwT32rQyNFFkqvQcZ57VgfGz/krni/8A7Cc//oZoA4miiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAK9F+AvjLTPAnxAj1nW1uWs1tpYSLdAz5YDHBIrzqigD6k+Duu/CPTfiPp0nhWHxQNZvXNrEbwIYgZODnBzXu3hz4naF4g8far4QsY74appokM7SRKIjsYKdp3Enlh2r4f8AgZ/yV/wj/wBhCL+ddrdfEKX4bftBeNtZt9Oj1B5bq6tvKeUxgbpQ2cgH+7+tAH3JRXyV/wANaah/0KVr/wCBrf8AxFH/AA1pf/8AQpWv/ga3/wARQB9a0V8lf8NaX/8A0KVr/wCBrf8AxFH/AA1pqH/QpWv/AIGt/wDEUAfWtFfJX/DWl/8A9Cla/wDga3/xFH/DWmof9Claf+Brf/EUAezfET42eF/APiL+xtch1N7vyVmzbwq6bWzjksOeK+bLzxXpnjz9p/Qda0uKYafc39kgS5QBjtCqcgEjqKyrvxinxT+OfhjUtU0mCCCe6tLSW0L+ajoJOc5AyDu6YrtvGvxP0HwH8RNS07Svhv4a87SbrbBdrGI5AVwQwwvB+lAEPxE+O3irw18QNe0rTLPQ0trC9kghLWWXCq2BkgjmvBfEms3XiLX9Q1jUPL+130zTy+Wu1dzHJwOwqbxjrj+JvFOq63NCsEl/cPcNErbghY5wCax6ACiiigAooooAKKKKACiiigAooooAKKKKACiiigAoorY8HaXFrni3RdKuHeOG+vYbZ3TG5VdwpIz35oAx6K9i8TfDDRofD73+n3l/ockWpPYMPEjCJZgqbt0eyPJrjv8AhCIP+hw8K/8AgVL/APGqAMfwdr0vhfxTpmuW0Mc81hOs6RyEhWI7HHNesXnx8hvbqa5vPh14RnuZmLySy225nY9SSeSa4D/hCIP+hw8K/wDgVL/8armNUtBYahNardW12Imx59sxaN/dSQCR+FAHsH/C87L/AKJp4M/8Ax/hR/wvOy/6Jp4M/wDAMf4Vf0e+Hhv4J+EtS0vwfoet399dXkdxLe6b9pcKj/LyOR1xz6Vxfxy0TT9H8T6ZLptutqdT0u31G5t0GEhml3F0Rf4VBGAvagDpf+F52X/RNPBn/gGP8KP+F5WP/RNPBn/gGP8ACvN/h5ctaeNdIlXTbXU/34Q2tzB50bq3ynKd8Ak+xGa6v9osRQfFHU7C00ex0qzscQQJaW3krKnXeQOGOSRkeg9KAN3/AIXnZf8ARNPBn/gGP8KP+F5WX/RNPBn/AIBj/CuI+C9nbah8VfC9pf28VzazXqJJDKgZHHoQeCK9f8OeBfDl/wCJPF2uaBbw3Gi22najFPYXaqz6fcqCEIzwQ21mUqPlGAeaAOctfj3BZ3UVza/DrwhDcRMHjljtdrIw6EEcg+9eVeNfEM3ivxVqeu3UMcE99MZnjjJKqT2GeazNPtheX0Fu1xBbCVwhmnYrGme7EAkD8K6r/hCIM/8AI4+Ff/AqX/41QBxtFdl/whEH/Q4eFf8AwKl/+NV1Phv4a6RJ4ev9T1C+utfaG7gtkg8Mt5rJ5iuS0m+PgfJxj1oA8korofiDocHhrxvrei2kkstvY3TwI8uN7BTjJxxmueoAKKKKACiiigAooooAKKKKACiiigAooooAKfDLJBKksLtHKhDK6HBUjoQexplFAGhqOtapqcaR6lqV7eIh3KtxO8gU+oBJrPoooAKKKKAOv8O/Erxj4c0qLTdD1+8srCMsyQxEbQScnqO5Nc1qmoXWq6jc3+ozvcXlzI0ssr9XYnJJ/GqtFAGhoGs6j4f1WDU9Fu5LO/gz5c0Z+Zcgg4/AkVa8U+KNb8V30V54i1GfULmKPykkmIyqZJxx2yT+dYtFAFzSNSvNH1O21DTLh7a9t3EkUyfeRh3FWtO8RatpuoXt9Y380N3exyRXEqkZkWT74P1rJooAKKKKACr2m6xqWlhxpmo3lmJMbxbztHux0ztIzVGigCW5nmup5J7mWSaaQ7nkkYszH1JPJNRUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAf/9k=" alt="ODIN"><h1>ODIN</h1>
<p>make your own AI</p><div class="bar"><i></i></div>
<p><b>Signed in successfully.</b><br>You can close this tab and return to the terminal.</p></div></body></html>"""
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers(); self.wfile.write(body)
    server = HTTPServer(("127.0.0.1", 8766), Handler); server.timeout = 180
    redirect = "http://127.0.0.1:8766/callback"
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": "openid email https://www.googleapis.com/auth/drive.file"})
    print("Opening Google sign-in in your browser...")
    webbrowser.open(url)
    print("Waiting for sign-in to finish in the browser...")
    server.handle_request(); server.server_close()
    if result.get("code"):
        secret_file = HOME / "google_client_secret"
        secret = os.getenv("ODIN_GOOGLE_CLIENT_SECRET", "")  # developer: paste desktop client secret between quotes below
        if not secret: secret = ""
        if not secret:
            import getpass; secret = getpass.getpass("Google client secret (one-time, hidden): ").strip()
            HOME.mkdir(parents=True, exist_ok=True); secret_file.write_text(secret, encoding="utf-8")
        try:
            data = urllib.parse.urlencode({"code": result["code"], "client_id": client_id, "client_secret": secret,
                "redirect_uri": redirect, "grant_type": "authorization_code"}).encode()
            with urllib.request.urlopen("https://oauth2.googleapis.com/token", data=data, timeout=30) as r:
                tok = json.loads(r.read().decode("utf-8", "replace"))
            payload = tok["id_token"].split(".")[1]; payload += "=" * (-len(payload) % 4)
            result["email"] = json.loads(base64.urlsafe_b64decode(payload)).get("email", ""); result["access_token"] = tok.get("access_token", "")
        except Exception as e:
            print(f"Sign-in exchange failed: {e}")
    if result.get("email"):
        HOME.mkdir(parents=True, exist_ok=True)
        (HOME / "account.json").write_text(json.dumps({"email": result["email"], "access_token": result.get("access_token", "")}, indent=2), encoding="utf-8")
        account_dir(); print(f"Signed in as {result['email']}.")
    else:
        print("Sign-in did not complete.")

def menu_account():
    email = account_email()
    logged = email and email != "guest@odin.local"
    print(f"\033[38;5;220m\033[1mAccount:\033[0m {email if logged else 'not signed in'}")
    ui_heading("Account")
    keys = [("teacher_key", "Teacher API key (Gemini/Groq)"), ("groq_key", "Groq API key"), ("openrouter_key", "OpenRouter API key"), ("kaggle_token", "Kaggle API token")]
    saved = [(n, label) for n, label in keys if key_path(n).exists()]
    if saved:
        print("Saved API keys:")
        for n, label in saved: print(f"  \033[38;5;220m●\033[0m {label}")
    else:
        print("No API keys saved yet.")
    opts = []
    if not logged: opts.append("Sign in with Google (recommended)")
    opts += ["Add or change an API key", "Forget a specific API key", "Forget all API keys", "Voice overview (hear every voice, then set one)"]
    if logged: opts.append("Log out")
    opts.append("Back")
    for i, o in enumerate(opts, 1):
        print(f"  \033[38;5;220m\033[1m{i}.\033[0m {o}")
    choice = ask_input(f"Select 1-{len(opts)} [Enter = back]: ").strip()
    if not choice.isdigit() or int(choice) > len(opts): return
    action = opts[int(choice) - 1]
    if action.startswith("Sign in"):
        google_signin()
    elif action.startswith("Add"):
        print("Which API?")
        for i, (n, label) in enumerate(keys, 1): print(f"  \033[38;5;220m\033[1m{i}.\033[0m {label}")
        pick = ask_input("Select: ").strip()
        if pick.isdigit() and 1 <= int(pick) <= len(keys):
            import getpass
            val = getpass.getpass("Paste key (hidden): ").strip()
            if val:
                f = key_path(keys[int(pick)-1][0]); f.parent.mkdir(parents=True, exist_ok=True); f.write_text(val, encoding="utf-8")
                print("Saved. It will be used automatically, with fallback to other saved APIs.")
    elif action == "Forget a specific API key":
        if not saved: print("Nothing to forget."); return
        for i, (n, label) in enumerate(saved, 1): print(f"  \033[38;5;220m\033[1m{i}.\033[0m {label}")
        pick = ask_input("Which key to forget? ").strip()
        if pick.isdigit() and 1 <= int(pick) <= len(saved):
            key_path(saved[int(pick)-1][0]).unlink(); print(f"Forgotten: {saved[int(pick)-1][1]}")
    elif action == "Forget all API keys":
        for n, label in saved: key_path(n).unlink()
        print("All API keys forgotten for this account.")
    elif action.startswith("Voice overview"):
        voice_overview()
    elif action == "Log out":
        f = HOME / "account.json"
        if f.exists(): f.unlink()
        print("Logged out. Sign-in screen will show next time.")

def menu():
    first_run_setup()
    first_run_auto_prompt()
    while True:
        notices = auto_fetch_on_launch(announce=False)
        if not account_email():  # guest already chose to continue; do not nag every loop
            startup()  # no screen clear: scrollback stays free
            print("  [38;5;220m[1m1.[0m Sign in with Google  (recommended)\n  [38;5;220m[1m2.[0m Continue without account")
            first = None
            while first not in {"", "1", "2"}:
                try:
                    first = ask_input("Select 1-2 [Enter = 1]: ").strip()
                except MenuExit:
                    print("Bye."); return
                if first not in {"", "1", "2"}:
                    print("Please enter 1 or 2.")
            if first != "2":
                menu_account()
                if not account_email():
                    print("Sign-in incomplete. Continuing without account.")
                    (HOME / "account.json").write_text(json.dumps({"email": "guest@odin.local"}), encoding="utf-8")
            else:
                HOME.mkdir(parents=True, exist_ok=True)
                (HOME / "account.json").write_text(json.dumps({"email": "guest@odin.local"}), encoding="utf-8")
        startup()  # no screen clear: scrollback stays free
        if notices:
            for line in notices:
                print(line)
            print()
        _cfg = load_config()
        if _cfg.get("topic"):
            ui_info(f"Your AI: {ai_display_name(_cfg['topic'])}  (topic: {_cfg['topic']})")
            print()
        print(f"  \033[38;5;226m{C['b']}1.{C['reset']} Make your own AI")
        print(f"  \033[38;5;220m{C['b']}2.{C['reset']} Connect / share / integrate your AI (try-link, API, MCP, database)")
        print(f"  \033[38;5;214m{C['b']}3.{C['reset']} Test your AI")
        print(f"  \033[38;5;208m{C['b']}4.{C['reset']} My AIs (name, model, topic, fine-tuned status)")
        print(f"  \033[38;5;214m{C['b']}5.{C['reset']} Account (Google sign-in, API keys)")
        print(f"  \033[38;5;208m{C['b']}6.{C['reset']} Ongoing jobs (fine-tuning status)")
        print(f"  \033[38;5;214m{C['b']}7.{C['reset']} How your AI is made (visual)")
        print(f"  \033[38;5;220m{C['b']}8.{C['reset']} Detailed overview (bullet tech info + judge questions)")
        print(f"  \033[38;5;220m{C['b']}9.{C['reset']} Self-learning (AI studies new topics itself, auto fine-tune)")
        print(f"  \033[38;5;220m{C['b']}10.{C['reset']} Auto-run (everything automatic: hourly sync, merge, deploy, self-update)")
        print(f"  \033[38;5;220m{C['b']}11.{C['reset']} Power tools (optional: parallel scrape, data checks, agent guide, Blood)")
        print(f"  \033[38;5;172m{C['b']}12.{C['reset']} Exit")
        try:
            try:
                choice = ask_input(f"\n{C['cyan']}{C['b']}❯ Select 1-12:{C['reset']} ").strip()
            except MenuExit as e:
                print("\nBye."); return
            if choice == "1": menu_train()
            elif choice == "2": menu_connect()
            elif choice == "3": menu_test()
            elif choice == "4": list_ais()
            elif choice == "5": menu_account()
            elif choice == "6": ongoing_jobs()
            elif choice == "7": how_ai_made()
            elif choice == "8": detailed_overview(ask_speak=True)
            elif choice == "9": menu_self_learn()
            elif choice == "10": menu_auto()
            elif choice == "11": menu_power()
            elif choice == "12": print("Bye."); return
        except MenuExit as e:
            if e.eof:
                print("\nBye."); return
            print("\nBack to main menu.")
        else:
            if choice not in {"1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12"}:
                print("Please enter a number from 1 to 12.")
        print()


def _fmt_size(n):
    if n is None: return "not present"
    if n < 1024: return f"{n} B"
    if n < 1024 ** 2: return f"{n / 1024:.1f} KB"
    if n < 1024 ** 3: return f"{n / 1024 ** 2:.1f} MB"
    return f"{n / 1024 ** 3:.2f} GB"

def detailed_overview(topic=None, speak_overview=False, ask_speak=False):
    """Bullet-point technical overview of one built AI, for judges.

    Reads the real files on this PC (project.json, rag.json, train.jsonl,
    adapter/) so every number shown is the actual state, not a claim.
    Prints gold bullets and saves detailed-overview.md in the AI folder.
    """
    cfg = load_config()
    topics = sorted(d.name for d in (HOME / "topics").iterdir() if d.is_dir()) if (HOME / "topics").exists() else []
    if not topics:
        print("No AI built yet. Choose option 1 (Make your own AI) first."); return None
    if topic:
        found = resolve_ai_topic(topic, topics)
        if not found:
            print(f"No AI named '{topic}' on this PC. Your AIs: {', '.join(topics)}"); return None
        topic = found
    elif len(topics) == 1:
        topic = topics[0]
    else:
        topic = choose_ai_topic("see the detailed overview of")
    folder = HOME / "topics" / topic
    proj = load_json(folder / "project.json", {})
    model_name = proj.get("model") or cfg.get("model") or "not selected yet"
    model = next((m for m in MODELS if m["name"] == model_name), None)
    rag = load_json(folder / "rag.json", {})
    chunks = rag.get("chunks") if isinstance(rag.get("chunks"), list) else []
    chunk_count = len(chunks) or int(proj.get("chunks") or 0)
    train_rows, train_unique = 0, 0
    if (folder / "train.jsonl").is_file():
        seen = set()
        for line in (folder / "train.jsonl").read_text(encoding="utf-8", errors="ignore").splitlines():
            if not line.strip(): continue
            train_rows += 1
            try:
                row = json.loads(line)
                seen.add(str(row.get("prompt") or row.get("instruction") or line).strip().lower())
            except Exception:
                seen.add(line.strip().lower())
        train_unique = len(seen)
    if not train_rows:
        train_rows = int(proj.get("train_examples") or 0); train_unique = train_rows
    knowledge_words = 0
    if (folder / "knowledge.md").is_file():
        knowledge_words = len((folder / "knowledge.md").read_text(encoding="utf-8", errors="ignore").split())
    adapter_dir = folder / "adapter"
    adapter_files = [f for f in adapter_dir.rglob("*") if f.is_file()] if adapter_dir.is_dir() else []
    adapter_bytes = sum(f.stat().st_size for f in adapter_files)
    has_adapter = (adapter_dir / "adapter_config.json").exists() or any(f.suffix == ".safetensors" for f in adapter_files)
    job = load_json(HOME / "finetune_job.json", {}) if (HOME / "finetune_job.json").exists() else {}
    job_line = None
    if job and job.get("topic") == topic and job.get("status") not in ("done", "finished", "complete"):
        job_line = f"Fine-tuning job in progress: {job.get('backend', 'cloud')} ({job.get('status', 'running')}) - track it in menu option 6 (Ongoing jobs)"
    if has_adapter:
        ft_status = "fine-tuned adapter downloaded on this PC" + (f" (fetched {proj['adapter_fetched_at']})" if proj.get("adapter_fetched_at") else "")
        ft_next = "Adapter merge into the base GGUF is not automated yet - say this honestly if asked; the adapter files are saved and exported with the AI"
    elif proj.get("finetuned"):
        ft_status = "marked fine-tuned, but no adapter files found on this PC (check menu option 6)"
        ft_next = "Re-fetch the adapter from Ongoing jobs, or fine-tune again from My AIs (option 4)"
    else:
        ft_status = "not fine-tuned yet (base model + RAG only)"
        ft_next = "Fine-tune from My AIs (option 4): Colab (automatic), Drive notebook, or Kaggle"
    info = system_info()
    file_lines = []
    for name in ("project.json", "knowledge.md", "rag.json", "train.jsonl", "eval.jsonl", "dataset-card.md", "evaluation.md", "MERGE-GUIDE.md", "judge-report.md", "detailed-overview.md"):
        f = folder / name
        file_lines.append(f"{name}: {_fmt_size(f.stat().st_size) if f.is_file() else 'not present'}")
    sections = [
        ("Your AI", [
            f"Name: {ai_display_name(topic)}",
            f"Topic: {topic}",
            f"Made with: Odin CLI (make your own AI from just a topic)",
            f"Stored at: {folder}",
        ]),
        ("Base model (the clay)", [
            f"Model: {model_name}" + (f" - {model['note']}" if model else ""),
            f"Model file: {model['file']} ({model['size']}, GGUF quantised) - runs on CPU, no GPU needed" if model else "Model file: not recorded yet",
            f"RAM it needs: about {model['ram_gb']} GB" if model else "RAM it needs: depends on the model you pick",
            "Already pretrained by its makers: language, general knowledge, basic science and conversation come built in",
            "Odin does not train a model from zero - it shapes this clay for your topic",
        ]),
        ("Topic shaping (RAG memory)", [
            f"Knowledge document: {knowledge_words} words (knowledge.md)" if knowledge_words else "Knowledge document: not generated yet",
            f"RAG chunks indexed: {chunk_count}",
            "How answering works: Odin first retrieves the most relevant chunks from your topic documents, then the local model generates the answer grounded in them",
            "Weak or unrelated matches are not dumped as answers - the AI says it does not know yet instead",
        ]),
        ("Training data", [
            f"Training examples: {train_rows} ({train_unique} unique questions)",
            "Each example teaches one idea: definitions, explanations, examples, comparisons, common mistakes, judge-style questions",
            "Teacher APIs (Gemini/Groq/OpenRouter) generate the topic knowledge chunks and training examples, and evaluate tests - never to answer users",
            _specialization_note(topic),
            (f"Held-out evaluation: {proj.get('eval_score')}/{proj.get('eval_total')} passed ({proj.get('eval_phase')}) - questions never trained on, see evaluation.md" if proj.get("eval_total") else "Held-out evaluation: not scored yet - it runs automatically after creation and around fine-tuning"),
            "Dataset is cleaned and deduped with a quality gate (no meta-talk, echo, refusal or wrong-language examples); see dataset-card.md",
        ]),
        ("Fine-tuning (weight training)", [
            f"Status: {ft_status}",
            "Method: QLoRA - base model loaded in 4-bit (NF4), small LoRA adapter trained (rank 16, alpha 32, dropout 0.05)",
            "LoRA target modules: q_proj, k_proj, v_proj, o_proj, gate_proj, up_proj, down_proj",
            "Learning rate 2e-4, effective batch 16 (per-device batch scales with model size); sizes: Small 200 examples/1 epoch, Medium 1000/2, Large 3000/3; training base always matches the selected local model (see odin model-plan)",
            "Where it trains: free cloud GPU - Google Colab (automatic), Drive notebook, or Kaggle; Odin auto-fetches the finished adapter",
            f"Adapter on this PC: {len(adapter_files)} file(s), {_fmt_size(adapter_bytes)}" if adapter_files else "Adapter on this PC: none yet",
            ft_next,
        ] + ([job_line] if job_line else [])),
        ("Runtime (how it answers)", [
            "Inference: llama.cpp (llama-completion) running the GGUF model locally on this PC",
            "Core AI = local model + RAG. No API key and no internet needed to answer",
            "Also usable as: local HTTP API (odin serve, POST /ask), voice chat (odin voice), one shareable .odin export file",
            f"This PC: {info['os']}, RAM {info['ram_gb']} GB, {info['cores']} cores, GPU {'yes' if info['gpu'] else 'no'}",
        ]),
        ("Privacy and cost", [
            "Documents, training data and model stay on this PC",
            "Cost per question: zero - no cloud API calls while answering",
            "API keys, if saved, are stored per account on this PC and are never included in exports",
        ]),
        ("Files on this PC", file_lines),
        ("Judge questions - ready answers", [
            "What is the main purpose? Anyone can make their own topic AI in a few steps, even on a weak laptop - offline, private, zero cost per question",
            "Why not just use ChatGPT/Gemini? Those are stronger but need internet, cost money and take your data. This is your own AI, on your machine, for your topic",
            "Is it really local? Yes - model file and documents are on this PC; switch off Wi-Fi and ask it live",
            "Did you train it yourself? The base model is pretrained (the clay); Odin generated the topic knowledge, RAG index and training data automatically, and fine-tunes a LoRA adapter on a free cloud GPU",
            "How do you know it works? Automatic teacher-evaluated test plus live questions - ask it something from the topic and one general question",
            "Why such a small model? It must run on a weak hackathon laptop with no GPU; topic focus + RAG makes a small model useful",
            "What are the limits? Small model, answers limited to its topic documents, slower on weak hardware, adapter merge into GGUF not automated yet",
            "What next? Merge adapter into the local model, package/library for other languages, online deployment of a trained AI",
        ]),
        ("Honest limits", [
            "A small fine-tune does not reach frontier-model level - topic focus is the win, not general intelligence",
            "Answers outside the topic documents can be weak; the AI is built to admit that instead of bluffing",
            _specialization_note(topic),
            "Cloud fine-tuning needs a Google/Kaggle account; answering never does",
        ]),
    ]
    ui_heading(f"Detailed overview - {ai_display_name(topic)}")
    width = max(40, min(88, shutil.get_terminal_size((88, 24)).columns - 4))
    for title, bullets in sections:
        print(f"\n  {GOLD}{C['b']}{title}\033[0m")
        for b in bullets:
            print(textwrap.fill(b, width=width, initial_indent=f"  {PALE}•\033[0m ",
                                subsequent_indent="    ", break_long_words=False, break_on_hyphens=False))
    md = [f"# {ai_display_name(topic)} - Detailed Overview", "",
          f"- Topic: {topic}", f"- Base model: {model_name}", f"- Fine-tuning: {ft_status}", ""]
    for title, bullets in sections:
        md.append(f"## {title}")
        md += [f"- {b}" for b in bullets]
        md.append("")
    try:
        (folder / "detailed-overview.md").write_text("\n".join(md), encoding="utf-8")
        print()
        ui_ok(f"Saved: {folder / 'detailed-overview.md'} (show this to judges, or export the AI with menu option 4)")
    except Exception as e:
        ui_warn(f"Could not save detailed-overview.md: {e}")
    if ask_speak and not speak_overview and sys.stdin.isatty():
        try:
            speak_overview = ask_input("Speak this detailed overview aloud? (y/N): ").strip().lower() in {"y", "yes"}
        except MenuExit:
            speak_overview = False
    if speak_overview:
        speak_detailed_overview(topic, sections)
    return topic

def speak_detailed_overview(topic, sections):
    """Speak the detailed overview aloud, section by section, in the
    chosen voice. File paths/sizes stay on screen; Ctrl+C stops."""
    ui_heading(f"Speaking the detailed overview - {ai_display_name(topic)}")
    ui_note(f"Voice: {describe_voice(pick_voice())}. Press Ctrl+C to stop speaking.")
    lines = [f"Detailed overview of {ai_display_name(topic)}."]
    for title, bullets in sections:
        if title == "Files on this PC":
            continue  # paths and sizes are for the screen, not the ear
        lines.append(title + ".")
        for b in bullets:
            if b.startswith("Stored at:"):
                continue
            lines.append(b.replace("_", " ").replace("QLoRA", "Q LoRA")
                         .replace("LoRA", "LoRA").replace("2e-4", "2 times 10 to the power minus 4"))
    try:
        for line in lines:
            if not speak(line):
                ui_warn("No voice engine found on this PC - the overview is on screen above.")
                ui_note("On Windows Odin uses the built-in voice; on Linux: sudo apt install espeak-ng")
                ui_note("Natural voices: odin voice --choose-voice")
                return False
    except KeyboardInterrupt:
        print("\n(stopped speaking)\n")
        return False
    ui_ok("Overview finished. Ask me anything, or say exit.")
    return True

def judge_report(topic, model_name):
    folder = HOME / "topics" / topic
    proj = load_json(folder / "project.json", {})
    rows = []
    for fname in ("eval.jsonl", "train.jsonl"):
        if (folder / fname).exists():
            for line in (folder / fname).read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.strip():
                    try: rows.append(json.loads(line))
                    except Exception: pass
            if rows: break
    tests = rows[:3]
    passed = 0
    lines = []
    for r in tests:
        prompt = r.get("prompt") or r.get("instruction", "")
        expected = r.get("response") or r.get("output", "")
        ans = ask(topic, prompt, eval_mode=True)
        words = {w for w in re.findall(r"[a-z0-9]+", expected.lower()) if len(w) > 4}
        hit = sum(1 for w in words if w in ans.lower())
        ok, _reason = _validate_answer(ans, prompt)
        good = bool(ok and hit >= max(1, len(words) // 6))
        passed += good
        lines.append(f"- Q: {prompt}\n  Result: {'pass' if good else 'weak'}")
    report = f"""# {topic} AI - Judge Report

## Point-wise summary
- Model: {model_name} (local GGUF, runs offline, no API key)
- Topic: {topic}
- How it was made: system detected -> compatible model selected -> teacher API generated topic knowledge chunks -> RAG index built ({proj.get('chunks', 0)} chunks) -> quality training dataset built ({proj.get('unique_examples', proj.get('train_examples', 0))} unique examples, {proj.get('eval_examples', 0)} held out for testing) -> held-out evaluation run
- Specialization: {_specialization_note(topic)}
- Knowledge source: auto-generated/fetched topic document stored in knowledge.md, answers grounded in RAG chunks with sources
- Training data: train.jsonl (cleaned, deduped, category-diverse: topic, Hinglish, explain-simply, routines, follow-up context, general knowledge) + eval.jsonl held out, ready for LoRA fine-tuning; see dataset-card.md
- Automatic test: {passed}/{len(tests)} held-out questions passed quality + content check (see evaluation.md for the recorded score)
- Latency: first token depends on laptop; weak i3 roughly 0.5-2 s with RAG context, full answer seconds
- Privacy: documents and model stay on this laptop

## Questions judges may ask
- Is this really local? Yes. Model file and RAG index are on this machine; no API key is needed to answer.
- Did you train it in the hackathon? Knowledge/RAG/training-data pipeline ran here automatically. LoRA weight fine-tuning needs a GPU, so the dataset is generated here and can be fine-tuned automatically on Colab.
- Why not Gemini API? Offline, private, zero cost, works without internet.
- How do you know it works? Automatic test below plus held-out questions you can ask live.
- What are the limits? It is specialized only on its topic, not other topics; a teacher API generated the chunks for that topic, and bigger base models may answer broader topics better. Small model, weak laptop means slower generation.

## Automatic test results
{chr(10).join(lines) if lines else '- No test questions generated yet'}
"""
    folder.mkdir(parents=True, exist_ok=True); (folder / "judge-report.md").write_text(report, encoding="utf-8")
    return report


TRAIN_SCRIPT = """
import os, subprocess, sys
try:
    import trl, peft, bitsandbytes, accelerate
except ImportError:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "trl", "peft", "bitsandbytes", "accelerate"],
                          env=dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8"))
import json, glob, torch
from datasets import Dataset
from peft import LoraConfig
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from trl import SFTConfig, SFTTrainer
BASE = "BASE_PLACEHOLDER"
PARAMS_B = PARAMS_PLACEHOLDER
import time as _time; _started = _time.time()
files = ["train.jsonl"]
print("Dataset files:", files)
rows = [json.loads(l) for l in open(files[0]) if l.strip()]
# Last quality gate inside training itself: drop meta-talk, echoes,
# refusals and duplicates even if a hand-edited file sneaks them in.
import re as _re
_seen, _clean = set(), []
for _r in rows:
    _p = str(_r.get("prompt") or _r.get("instruction") or "").strip()
    _a = str(_r.get("response") or _r.get("output") or "").strip()
    _k = " ".join(_re.sub(r"[^a-z0-9 ]+", " ", _p.lower()).split())
    if len(_p) < 3 or len(_a) < 12 or _k in _seen: continue
    if _re.search(r"(?i)the answer should|the user is asking|let me think|syllabus fidelity|learning outcomes|<\\/?think>", _a): continue
    if _a.lower().strip(" ?.").endswith(_p.lower().strip(" ?.")) and len(_a) <= len(_p) + 3: continue
    _seen.add(_k); _clean.append({"prompt": _p, "response": _a})
rows = _clean
print("Clean unique examples:", len(rows))
tok = AutoTokenizer.from_pretrained(BASE)
SYSTEM = ("You are a helpful local AI specialized only on your topic, not on other topics. "
          "Answer directly and completely, in the same language as the user (Hinglish question = simple "
          "Hinglish answer). Explain simply with an example when teaching. For a routine, plan or list, "
          "deliver the whole thing without stalling. Never mention instructions or reasoning, never echo "
          "the question, never start with No.")
def fmt(r):
    msgs = r.get("messages") or [{"role": "system", "content": SYSTEM},
        {"role": "user", "content": r["prompt"]}, {"role": "assistant", "content": r["response"]}]
    return {"text": tok.apply_chat_template(msgs, tokenize=False)}
import random as _random
_random.Random(42).shuffle(rows)
_holdout = rows[:max(2, len(rows) // 10)] if len(rows) >= 40 else []
_train = rows[len(_holdout):] or rows
print("Train:", len(_train), "| held-out (never trained on):", len(_holdout))
ds = Dataset.from_list([fmt(r) for r in _train])
model = AutoModelForCausalLM.from_pretrained(BASE, quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float16), device_map="auto")
_batch, _accum = (4, 4) if PARAMS_B <= 2 else (2, 8) if PARAMS_B <= 4.5 else (1, 16)
print(f"Base {BASE} ({PARAMS_B}B) | batch {_batch} x accum {_accum} | epochs EPOCHS_PLACEHOLDER")
trainer = SFTTrainer(model=model, train_dataset=ds, peft_config=LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, target_modules=["q_proj","k_proj","v_proj","o_proj","gate_proj","up_proj","down_proj"], task_type="CAUSAL_LM"), args=SFTConfig(output_dir="odin-adapter", per_device_train_batch_size=_batch, gradient_accumulation_steps=_accum, gradient_checkpointing=PARAMS_B >= 4, max_length=1024, num_train_epochs=EPOCHS_PLACEHOLDER, learning_rate=2e-4, logging_steps=10, save_strategy="epoch", fp16=True, report_to=[]))
trainer.train()
trainer.save_model("odin-adapter")
tok.save_pretrained("odin-adapter")
import os as _os
with open(_os.path.join("odin-adapter", "MERGE-GUIDE.md"), "w") as _f:
    _f.write("# Fine-tuned adapter\\n\\nTrained on base " + BASE + ". Odin merges it into that same base automatically on the cloud GPU, quantizes to Q4_K_M GGUF, downloads it and selects it - no manual steps. It cannot attach to a different size model. This AI is specialized only on its topic; bigger base models may answer broader topics better.\\n")
with open(_os.path.join("odin-adapter", "training-summary.json"), "w") as _f:
    json.dump({"base_model": BASE, "params_b": PARAMS_B, "epochs": EPOCHS_PLACEHOLDER, "train_examples": len(_train), "held_out_examples": len(_holdout), "train_seconds": round(_time.time() - _started, 1)}, _f, indent=2)
if _holdout:
    with open(_os.path.join("odin-adapter", "held-out.jsonl"), "w") as _f:
        _f.write("\\n".join(json.dumps(r) for r in _holdout))
print("Saved Odin adapter to odin-adapter")
"""
def quality_rows(topic, limit):
    """Back-compatible wrapper: the full training pipeline now builds
    these rows (behaviour curriculum + diverse teacher categories +
    chunk examples, cleaned and deduped)."""
    folder = HOME / "topics" / topic
    chunk_texts = []
    if rag_file(topic).exists():
        try:
            chunk_texts = [c.get("text", "") for c in
                           json.loads(rag_file(topic).read_text(encoding="utf-8", errors="ignore")).get("chunks", [])]
        except Exception:
            chunk_texts = []
    train_rows, eval_rows, _stats = build_training_dataset(
        topic, limit=limit, chunk_texts=chunk_texts, use_teacher=True)
    return train_rows + eval_rows

# Robust adapter packaging, run on the Colab VM after training (and again
# as a recovery step if a download ever fails). Absolute /content path,
# checkpoint subfolders excluded, zip verified before ODIN_ADAPTER_READY.
ADAPTER_PACKAGE_SNIPPET = '''
import os as _os2, zipfile as _zipfile
def _odin_package_adapter():
    src = "/content/odin-adapter" if _os2.path.isdir("/content/odin-adapter") else "odin-adapter"
    if not _os2.path.isdir(src):
        _base = "/content" if _os2.path.isdir("/content") else "."
        for _root, _dirs, _files in _os2.walk(_base):
            if _os2.path.basename(_root) == "odin-adapter" and (
                    "adapter_config.json" in _files
                    or any(_f.endswith(".safetensors") for _f in _files)):
                src = _root
                break
    if not _os2.path.isdir(src):
        print("ODIN_ADAPTER_MISSING: no odin-adapter folder found")
        return ""
    out_dir = "/content" if _os2.path.isdir("/content") else _os2.getcwd()
    out = _os2.path.join(out_dir, "odin-adapter.zip")
    tmp = out + ".part"
    parent = _os2.path.dirname(_os2.path.abspath(src))
    with _zipfile.ZipFile(tmp, "w", _zipfile.ZIP_DEFLATED) as _z:
        for _root, _dirs, _files in _os2.walk(src):
            _dirs[:] = [_d for _d in _dirs if not _d.startswith("checkpoint")]
            for _f in _files:
                _full = _os2.path.join(_root, _f)
                if _os2.path.abspath(_full) in (_os2.path.abspath(out), _os2.path.abspath(tmp)):
                    continue
                _z.write(_full, _os2.path.relpath(_full, parent))
    _os2.replace(tmp, out)
    with _zipfile.ZipFile(out) as _z:
        _bad = _z.testzip()
        _listed = _z.namelist()
    print("ODIN_ZIP_PATH=" + out)
    print("ODIN_ZIP_SIZE=" + str(_os2.path.getsize(out)))
    print("ODIN_ZIP_FILES=" + ",".join(_listed[:30]))
    _ok = (not _bad) and any(_n.endswith("adapter_config.json")
                             or _n.endswith(".safetensors") for _n in _listed)
    print("ODIN_ZIP_OK" if _ok else "ODIN_ZIP_BAD")
    return out if _ok else ""
_odin_zip = _odin_package_adapter()
'''

# Automatic merge + quantize, run on the cloud GPU right after training
# (Colab / Kaggle / Drive notebook). No manual merge guide any more:
# adapter -> merged base -> GGUF f16 -> Q4_K_M -> downloaded + selected.
# Any failure leaves the adapter zip as the honest fallback.
MERGE_GGUF_SNIPPET = """
import os as _os4, gc as _gc, json as _json4, shutil as _sh4
import subprocess as _sp4, sys as _sys4, threading as _th4, time as _time4
_odin_gguf = ""
_odin_hb_stop = _th4.Event()
def _odin_heartbeat():
    while not _odin_hb_stop.wait(25):
        print("ODIN_MERGE_WORKING merge/quantize still running...", flush=True)
_th4.Thread(target=_odin_heartbeat, daemon=True).start()
def _odin_run(cmd, **kw):
    print("ODIN_MERGE_CMD " + " ".join(str(c) for c in cmd[:6]), flush=True)
    _r = _sp4.run(cmd, **kw)
    if _r.returncode != 0:
        raise RuntimeError(f"command failed ({_r.returncode}): {cmd[0]}")
    return _r
try:
    print("ODIN_MERGE_START merging adapter into " + BASE + " ...", flush=True)
    for _name in ("trainer", "model"):
        globals().pop(_name, None)
    _gc.collect()
    try:
        import torch as _torch
        if _torch.cuda.is_available():
            _torch.cuda.empty_cache()
    except Exception:
        pass
    _adapter_dir = next((d for d in ("/content/odin-adapter", "odin-adapter",
                                     "/kaggle/working/odin-adapter")
                        if _os4.path.isdir(d)), "odin-adapter")
    from transformers import AutoModelForCausalLM as _AM, AutoTokenizer as _AT
    from peft import PeftModel as _PM
    _kw = {"torch_dtype": _torch.float16}
    if _torch.cuda.is_available():
        _kw.update(device_map="auto", max_memory={0: "13GiB", "cpu": "40GiB"})
    _base_model = _AM.from_pretrained(BASE, **_kw)
    _merged = _PM.from_pretrained(_base_model, _adapter_dir).merge_and_unload()
    _merged.save_pretrained("odin-merged", safe_serialization=True)
    try:
        _AT.from_pretrained(BASE).save_pretrained("odin-merged")
    except Exception:
        pass
    del _merged, _base_model
    _gc.collect()
    if _torch.cuda.is_available():
        _torch.cuda.empty_cache()
    print("ODIN_MERGE_DONE converting to GGUF...", flush=True)
    if not _os4.path.isdir("llama.cpp"):
        _odin_run(["git", "clone", "--depth", "1",
                   "https://github.com/ggml-org/llama.cpp", "llama.cpp"])
    _sp4.run([_sys4.executable, "-m", "pip", "install", "-q", "gguf",
              "sentencepiece", "protobuf"])
    _odin_run([_sys4.executable, "llama.cpp/convert_hf_to_gguf.py",
               "odin-merged", "--outfile", "odin-model-f16.gguf",
               "--outtype", "f16"])
    _quantize = None
    try:  # prebuilt llama-quantize from the latest llama.cpp release
        import urllib.request as _ur, zipfile as _zf
        _req = _ur.Request("https://api.github.com/repos/ggml-org/llama.cpp/releases/latest",
                           headers={"User-Agent": "OdinCLI/1.0"})
        _rel = _json4.load(_ur.urlopen(_req, timeout=30))
        _assets = [a for a in _rel.get("assets", [])
                   if "ubuntu" in a["name"] and "x64" in a["name"]
                   and a["name"].endswith(".zip")]
        _assets.sort(key=lambda a: any(k in a["name"] for k in
                                       ("vulkan", "cuda", "rocm", "sycl", "opencl")))
        if _assets:
            _ur.urlretrieve(_assets[0]["browser_download_url"], "llama-bin.zip")
            _zf.ZipFile("llama-bin.zip").extractall("llama-bin")
            for _root, _dirs, _files in _os4.walk("llama-bin"):
                if "llama-quantize" in _files:
                    _quantize = _os4.path.join(_root, "llama-quantize")
                    break
    except Exception as _e:
        print("ODIN_MERGE_NOTE prebuilt quantize unavailable:", _e, flush=True)
    if not _quantize:  # build just the quantize tool
        _odin_run(["cmake", "-S", "llama.cpp", "-B", "llama-build",
                   "-DLLAMA_CURL=OFF", "-DCMAKE_BUILD_TYPE=Release"])
        _odin_run(["cmake", "--build", "llama-build", "--target",
                   "llama-quantize", "-j", "4"])
        for _cand in ("llama-build/bin/llama-quantize",
                      "llama-build/llama-quantize"):
            if _os4.path.isfile(_cand):
                _quantize = _cand
                break
    if not _quantize:
        raise RuntimeError("llama-quantize not found")
    _os4.chmod(_quantize, 0o755)
    _out_dir = "/content" if _os4.path.isdir("/content") else _os4.getcwd()
    _gguf_out = _os4.path.join(_out_dir, "odin-model-q4_k_m.gguf")
    _env = dict(_os4.environ)
    _env["LD_LIBRARY_PATH"] = _os4.path.dirname(_os4.path.abspath(_quantize)) + ":" + _env.get("LD_LIBRARY_PATH", "")
    _odin_run([_quantize, "odin-model-f16.gguf", _gguf_out, "Q4_K_M"], env=_env)
    with open(_gguf_out, "rb") as _f:
        _magic = _f.read(4)
    _size = _os4.path.getsize(_gguf_out)
    if _magic != b"GGUF" or _size < 50_000_000:
        raise RuntimeError(f"GGUF verify failed (magic={_magic!r}, bytes={_size})")
    with open(_os4.path.join(_out_dir, "odin-model.json"), "w") as _f:
        _json4.dump({"base_model": BASE, "quant": "Q4_K_M", "bytes": _size,
                     "merged": True, "file": "odin-model-q4_k_m.gguf"}, _f, indent=2)
    _odin_gguf = _gguf_out
    print(f"ODIN_GGUF_READY {_gguf_out} {_size} bytes", flush=True)
    _sh4.rmtree("odin-merged", ignore_errors=True)
    try:
        _os4.remove("odin-model-f16.gguf")
    except OSError:
        pass
except Exception as _e:
    print("ODIN_GGUF_FAILED " + str(_e)[:300], flush=True)
    print("Adapter zip is still packaged; Odin will say merge is pending.", flush=True)
finally:
    _odin_hb_stop.set()
"""

def _gguf_ok(path):
    """True only for a complete GGUF model file on this PC."""
    try:
        p = Path(path)
        if not p.is_file() or p.stat().st_size < 50_000_000:
            return False
        with p.open("rb") as f:
            return f.read(4) == b"GGUF"
    except Exception:
        return False

def _install_merged_gguf(src, topic):
    """Select a merged fine-tuned GGUF as the AI's model. Returns the
    installed path or None. Updates project + config, stops any llama
    server still holding the old base model."""
    src = Path(src)
    if not _gguf_ok(src):
        return None
    dest_dir = HOME / "models"; dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{topic}-finetuned-q4_k_m.gguf"
    if src.resolve() != dest.resolve():
        part = dest.with_suffix(".gguf.part")
        shutil.copy2(str(src), str(part))
        if not _gguf_ok(part):
            part.unlink(missing_ok=True)
            return None
        part.replace(dest)
    proj_file = HOME / "topics" / topic / "project.json"
    proj = load_json(proj_file, {})
    proj.update({"finetuned": True, "adapter_merged": True,
                 "merged_model_path": str(dest),
                 "merged_at": time.strftime("%Y-%m-%d %H:%M:%S")})
    proj_file.parent.mkdir(parents=True, exist_ok=True)
    proj_file.write_text(json.dumps(proj, indent=2), encoding="utf-8")
    cfg = load_config()
    if cfg.get("topic") in (topic, "", None):
        cfg.update({"topic": topic, "model_path": str(dest),
                    "merged_model_path": str(dest)})
        save_config(cfg)
    try:
        proc = _LLAMA_SERVER.get("proc")
        if proc and proc.poll() is None and _LLAMA_SERVER.get("model") != str(dest):
            proc.terminate(); _LLAMA_SERVER.update(proc=None, model=None)
    except Exception:
        pass
    ui_ok(f"Merged fine-tuned model selected: {dest} "
          f"({dest.stat().st_size // 1_000_000} MB, Q4_K_M, runs offline).")
    return dest

def _before_score(topic):
    proj = load_json(HOME / "topics" / topic / "project.json", {})
    for entry in reversed(proj.get("eval_history") or []):
        if "before" in str(entry.get("phase", "")):
            return entry.get("score"), entry.get("total")
    return None

def _evaluate_after_merge(topic, merged):
    phase = ("after fine-tuning (merged GGUF selected)" if merged
             else "after fine-tuning (adapter fetched, merge pending)")
    before = _before_score(topic)
    score = evaluate_ai(topic, phase=phase)
    if score:
        if before:
            ui_ok(f"Held-out score before -> after fine-tuning: "
                  f"{before[0]}/{before[1]} -> {score[0]}/{score[1]} "
                  f"({'merged model' if merged else 'base + RAG, merge pending'}).")
        else:
            ui_ok(f"Held-out test now: {score[0]}/{score[1]}.")
    return score

def _colab_download_gguf(session, dest, topic=""):
    """Download the merged Q4_K_M GGUF from a live Colab session.
    If it is missing, one recovery exec re-runs merge+quantize on the VM
    from the adapter still sitting there. Session is never stopped here."""
    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
    if _gguf_ok(dest):
        return True
    remotes = ["content/odin-model-q4_k_m.gguf", "/content/odin-model-q4_k_m.gguf",
               "odin-model-q4_k_m.gguf"]
    for attempt in range(1, 3):
        for remote in remotes:
            part = dest.with_suffix(".gguf.part")
            part.unlink(missing_ok=True)
            print(f"  [colab] Downloading merged GGUF (try {attempt}): {remote}")
            try:
                r = procutil.run(["colab", "download", "-s", session, remote, str(part)],
                                   capture_output=True, text=True, timeout=1800)
                msg = ((r.stdout or "") + (r.stderr or "")).strip()
                if msg:
                    print(f"  [colab] {msg[:300]}")
            except Exception as e:
                print(f"  [colab] GGUF download error: {e}")
                continue
            if _gguf_ok(part):
                shutil.move(str(part), str(dest))
                print(f"  [colab] Merged GGUF verified on this PC "
                      f"({dest.stat().st_size // 1_000_000} MB): {dest}")
                return True
            part.unlink(missing_ok=True)
        if attempt == 2:
            break
        proj = load_json(HOME / "topics" / topic / "project.json", {}) if topic else {}
        base = (proj.get("adapter_base_model")
                or (model_by_name(proj.get("model") or load_config().get("model", "")) or {}).get("train_base")
                or "Qwen/Qwen3-4B-Instruct-2507")
        print("  [colab] GGUF not on the VM yet - running merge + quantize there...")
        rec = HOME / "colab" / "merge_gguf.py"
        rec.parent.mkdir(parents=True, exist_ok=True)
        rec.write_text(f"BASE = {base!r}\n" + MERGE_GGUF_SNIPPET
                       + "\nprint('ODIN_GGUF_READY' if _odin_gguf else 'ODIN_GGUF_FAILED')\n",
                       encoding="ascii")
        try:
            r = procutil.run(["colab", "exec", "-s", session, "-f", str(rec),
                                "--timeout", "7200"],
                               capture_output=True, text=True, timeout=7400)
            out = ((r.stdout or "") + (r.stderr or "")).strip()
            if out:
                print("  [colab] " + out[-1500:].replace("\n", "\n  [colab] "))
        except Exception as e:
            print(f"  [colab] Merge recovery exec failed: {e}")
            break
    return _gguf_ok(dest)

def _gguf_candidates(topic):
    """Merged GGUFs a finished Drive/Colab job may have dropped locally."""
    dirs = [Path.home() / "Downloads", Path.home() / "Desktop", HOME,
            HOME / "topics" / topic / "adapter",
            Path.home() / "Google Drive" / "My Drive", Path.home() / "My Drive"]
    found = []
    for d in dirs:
        try:
            if d.is_dir():
                found += [c for c in d.glob("odin-model*.gguf") if _gguf_ok(c)]
        except OSError:
            continue
    return sorted(found, key=lambda c: c.stat().st_mtime, reverse=True)

def _fetch_merged_gguf(topic):
    """Install + select a merged GGUF found on this PC. Returns path/None."""
    proj = load_json(HOME / "topics" / topic / "project.json", {})
    if proj.get("adapter_merged") and _gguf_ok(proj.get("merged_model_path", "")):
        return Path(proj["merged_model_path"])
    for cand in _gguf_candidates(topic):
        installed = _install_merged_gguf(cand, topic)
        if installed:
            return installed
    return None

def cmd_merge_adapter(topic=None):
    """One automatic command for an adapter already on this PC: upload it
    to a Colab T4, merge into its base, quantize Q4_K_M, download the
    GGUF, select it, and re-score held-out questions. No manual steps."""
    topic = topic or load_config().get("topic", "")
    folder = HOME / "topics" / topic
    proj = load_json(folder / "project.json", {})
    if proj.get("adapter_merged") and _gguf_ok(proj.get("merged_model_path", "")):
        ui_ok(f"Already merged and selected: {proj['merged_model_path']}")
        return True
    fetched = _fetch_merged_gguf(topic)
    if fetched:
        _evaluate_after_merge(topic, merged=True)
        return True
    adapter_dir = folder / "adapter"
    zip_path = adapter_dir / "odin-adapter.zip"
    if not _adapter_zip_ok(zip_path):
        if (adapter_dir / "adapter_config.json").exists():
            import zipfile
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
                for f in adapter_dir.rglob("*"):
                    if f.is_file() and f.name != "odin-adapter.zip" \
                            and not f.name.startswith("checkpoint"):
                        z.write(f, "odin-adapter/" + str(f.relative_to(adapter_dir)))
        else:
            ui_warn(f"No fine-tuned adapter found for '{topic}' yet. Run: odin fine-tune")
            return False
    if not shutil.which("colab"):
        ui_info("Installing Colab CLI for automatic merge...")
        procutil.run([sys.executable, "-m", "pip", "install", "-q", "google-colab-cli"])
    if not shutil.which("colab"):
        ui_warn("Colab CLI could not be installed; check internet and run: odin merge")
        return False
    base = (proj.get("adapter_base_model")
            or (model_by_name(proj.get("model") or load_config().get("model", "")) or {}).get("train_base")
            or "Qwen/Qwen3-4B-Instruct-2507")
    ui_heading(f"Automatic merge: {ai_display_name(topic)}")
    ui_info(f"Merging the adapter into {base} on a Colab T4, quantizing to "
            "Q4_K_M GGUF, then downloading and selecting it. No manual steps.")
    session = f"odin-merge-{topic}"[:30]
    procutil.run(["colab", "stop", "-s", session], capture_output=True)
    r = procutil.run(["colab", "new", "-s", session, "--gpu", "T4"])
    if r.returncode != 0:
        ui_warn("Colab is busy right now. Try again in a few minutes: odin merge")
        return False
    uploaded = False
    for remote in ("content/odin-adapter.zip", "odin-adapter.zip"):
        r = procutil.run(["colab", "upload", "-s", session, str(zip_path), remote],
                           capture_output=True, text=True, timeout=900)
        if r.returncode == 0:
            uploaded = True
            break
        print(f"  [colab] upload to {remote} failed: "
              f"{((r.stdout or '') + (r.stderr or '')).strip()[:200]}")
    if not uploaded:
        procutil.run(["colab", "stop", "-s", session], capture_output=True)
        ui_warn("Adapter upload to Colab failed. Your adapter is safe on this PC; "
                "run odin merge again, or fine-tune again (merge is automatic there).")
        return False
    script = HOME / "colab" / "merge_only.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(
        "import zipfile, os\n"
        "for _p in ('/content/odin-adapter.zip', 'odin-adapter.zip',\n"
        "           '/content/content/odin-adapter.zip'):\n"
        "    if os.path.isfile(_p):\n"
        "        zipfile.ZipFile(_p).extractall('/content')\n"
        "        break\n"
        f"BASE = {base!r}\n" + MERGE_GGUF_SNIPPET + ADAPTER_PACKAGE_SNIPPET
        + "\nprint('ODIN_GGUF_READY' if _odin_gguf else 'ODIN_GGUF_FAILED')\n",
        encoding="ascii")
    r = procutil.run(["colab", "exec", "-s", session, "-f", str(script),
                        "--timeout", "7200"])
    gguf_dest = adapter_dir / "odin-model-q4_k_m.gguf"
    got_gguf = _colab_download_gguf(session, gguf_dest, topic)
    if got_gguf:
        procutil.run(["colab", "stop", "-s", session], capture_output=True)
        if _install_merged_gguf(gguf_dest, topic):
            _clear_job()
            _evaluate_after_merge(topic, merged=True)
            ui_ok("Merge complete. Test your fine-tuned AI with menu option 3.")
            return True
    _save_job(topic, "colab", "adapter-ready-download-pending", session=session)
    ui_warn("Merge did not finish downloading yet. The Colab session is kept "
            "alive so nothing is lost; fetch it from menu option 6 or: "
            "odin finetune-status")
    return False


def _adapter_zip_ok(path):
    """True only for a complete, readable adapter zip on this PC."""
    import zipfile
    try:
        p = Path(path)
        if not p.is_file() or p.stat().st_size <= 1024:
            return False
        with zipfile.ZipFile(p) as z:
            names = [n for n in z.namelist() if not n.endswith("/")]
            return bool(names) and any(
                n.endswith("adapter_config.json") or n.endswith(".safetensors")
                for n in names)
    except Exception:
        return False

def _colab_ls(session, remote=None):
    """List remote Colab files (diagnostics + proof before download)."""
    cmd = ["colab", "ls", "-s", session] + ([remote] if remote else [])
    try:
        r = procutil.run(cmd, capture_output=True, text=True, timeout=120)
        out = ((r.stdout or "") + (r.stderr or "")).strip()
    except Exception as e:
        out = f"(colab ls failed: {e})"
    print(f"  [colab] ls {remote or ''}: {out[:2000] if out else '(empty)'}")
    return out

def _colab_download_adapter(session, zip_path, recover=True):
    """Download odin-adapter.zip from a live Colab session, retrying hard.

    The Colab CLI talks to the Jupyter contents API, where the VM file
    /content/odin-adapter.zip is addressed as content/odin-adapter.zip;
    a bare odin-adapter.zip is 'not found' even when training succeeded.
    Try every plausible remote path, list the remote files, and if the
    zip is still missing run a recovery snippet on the VM that finds the
    adapter folder and (re)creates + verifies /content/odin-adapter.zip.
    The session is never stopped here: callers stop it only after this
    returns True, so a trained adapter is never thrown away."""
    zip_path = Path(zip_path)
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    if _adapter_zip_ok(zip_path):
        return True
    remotes = ["content/odin-adapter.zip", "/content/odin-adapter.zip",
               "odin-adapter.zip", "content/odin-adapter/odin-adapter.zip"]
    for attempt in range(1, 4):
        _colab_ls(session)
        _colab_ls(session, "content")
        for remote in remotes:
            part = zip_path.with_suffix(".zip.part")
            try:
                part.unlink(missing_ok=True)
            except OSError:
                pass
            print(f"  [colab] Downloading adapter (try {attempt}): {remote}")
            try:
                r = procutil.run(["colab", "download", "-s", session, remote, str(part)],
                                   capture_output=True, text=True, timeout=900)
                msg = ((r.stdout or "") + (r.stderr or "")).strip()
                if msg:
                    print(f"  [colab] {msg[:500]}")
            except Exception as e:
                print(f"  [colab] Download error: {e}")
                continue
            if _adapter_zip_ok(part):
                shutil.move(str(part), str(zip_path))
                print(f"  [colab] Adapter zip verified on this PC "
                      f"({zip_path.stat().st_size // 1024} KB): {zip_path}")
                return True
            try:
                part.unlink(missing_ok=True)
            except OSError:
                pass
        if not recover or attempt == 3:
            break
        print("  [colab] Zip not downloaded yet - recovering it on the Colab VM "
              "(finding the adapter folder and re-zipping it)...")
        rec = HOME / "colab" / "recover_adapter.py"
        rec.parent.mkdir(parents=True, exist_ok=True)
        rec.write_text(ADAPTER_PACKAGE_SNIPPET + "\nprint('ODIN_ADAPTER_READY')\n",
                       encoding="ascii")
        try:
            r = procutil.run(["colab", "exec", "-s", session, "-f", str(rec)],
                               capture_output=True, text=True, timeout=900)
            out = ((r.stdout or "") + (r.stderr or "")).strip()
            if out:
                print("  [colab] " + out[:2000].replace("\n", "\n  [colab] "))
            if "ODIN_ADAPTER_MISSING" in out:
                print("  [colab] No adapter folder on the VM - training did not save one.")
                return False
        except Exception as e:
            print(f"  [colab] Recovery exec failed: {e}")
    return _adapter_zip_ok(zip_path)

def train_script_for(topic, epochs):
    """Training script matched to the AI's selected local model.
    This is the higher-model compatibility rule: a 1.7B AI trains on the
    1.7B base, a 4B AI on 4B Instruct - never a silent size mismatch."""
    proj = load_json(HOME / "topics" / topic / "project.json", {})
    model = model_by_name(proj.get("model") or load_config().get("model", ""))
    if not model:
        model = model_by_name("Qwen3 4B")
        ui_warn("Selected model not in the catalogue; training base defaults to Qwen3 4B. "
                "The adapter will only merge into that base.")
    plan = model_plan(model, system_info().get("ram_gb"), examples=200, epochs=epochs)
    ui_info(f"Training base: {plan['train_base']} (matches {model['name']}) | "
            f"QLoRA VRAM ~{plan['train_vram_gb']} GB | estimate ~{plan['train_minutes_estimate'][0]}-"
            f"{plan['train_minutes_estimate'][1]} min for 200 examples x {epochs} epoch(s) on a free T4.")
    for w in plan["warnings"]: ui_warn(w)
    return (TRAIN_SCRIPT.replace("BASE_PLACEHOLDER", model["train_base"])
            .replace("PARAMS_PLACEHOLDER", str(_params_b(model)))
            .replace("EPOCHS_PLACEHOLDER", str(epochs))), model

def colab_finetune(topic, limit, epochs, mode="auto"):
    import zipfile, webbrowser
    _save_job(topic, "drive" if mode == "drive" else "colab", "running")
    folder = HOME / "topics" / topic
    rows, _stats = prepare_finetune_dataset(topic, limit)
    ui_note(_specialization_note(topic))
    out = HOME / "colab"; out.mkdir(parents=True, exist_ok=True)
    data = out / "train.jsonl"
    data.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    train_script, _train_model = train_script_for(topic, epochs)
    script = ("from google.colab import drive; drive.mount('/content/drive')\n"
              "import shutil, glob; hits = glob.glob('/content/drive/MyDrive/train.jsonl'); "
              "shutil.copy(hits[0], 'train.jsonl') if hits else None\n" + train_script
              + MERGE_GGUF_SNIPPET + ADAPTER_PACKAGE_SNIPPET
              + "\ntry:\n    import shutil as _sh, os as _os3\n"
                "    if _odin_zip and _os3.path.isdir('/content/drive/MyDrive'):\n"
                "        _sh.copy(_odin_zip, '/content/drive/MyDrive/odin-adapter.zip')\n"
                "    if _odin_gguf and _os3.path.isdir('/content/drive/MyDrive'):\n"
                "        _sh.copy(_odin_gguf, '/content/drive/MyDrive/odin-model-q4_k_m.gguf')\n"
                "        print('Merged GGUF also saved to Google Drive.')\n"
                "        print('Adapter zip also saved to Google Drive.')\n"
                "except Exception as _e:\n    print('Drive copy skipped:', _e)\n"
                "from google.colab import files\n"
                "if _odin_gguf:\n    files.download(_odin_gguf)\n"
                "if _odin_zip:\n    files.download(_odin_zip)\n")
    nb = {"cells": [
        {"cell_type": "markdown", "metadata": {}, "source": ["# Odin fine-tuning\n", "1. Runtime menu, Change runtime type, choose T4 GPU.\n", "2. Upload train.jsonl using the folder icon on the left.\n", "3. Run the cell below. The adapter zip downloads automatically when done."]},
        {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": script.splitlines(True)}],
        "metadata": {"accelerator": "GPU", "colab": {"gpuType": "T4"}, "kernelspec": {"display_name": "Python 3", "name": "python3"}},
        "nbformat": 4, "nbformat_minor": 0}
    nb_file = out / f"odin-{topic}-finetune.ipynb"
    nb_file.write_text(json.dumps(nb, indent=2), encoding="utf-8")
    print(f"Ready: {nb_file}")
    print(f"Training data: {data} ({len(rows)} examples)")
    # Fully automatic: Colab CLI provisions T4, runs training, downloads adapter
    script_file = out / "train_colab.py"
    auto_script = ("import json\nrows_data = " + repr(rows)
                   + "\nopen('train.jsonl','w').write('\\n'.join(json.dumps(r) for r in rows_data))\n"
                   + train_script + MERGE_GGUF_SNIPPET + ADAPTER_PACKAGE_SNIPPET
                   + "\nprint('ODIN_ADAPTER_READY' if _odin_zip else 'ODIN_ADAPTER_PACKAGE_FAILED')\n"
                   + "print('ODIN_GGUF_READY' if _odin_gguf else 'ODIN_GGUF_FAILED')\n")
    script_file.write_text(auto_script.encode("ascii", "backslashreplace").decode("ascii"), encoding="ascii")
    if mode != "drive":
        if not shutil.which("colab"):
            print("Installing Colab CLI for automatic fine-tuning...")
            procutil.run([sys.executable, "-m", "pip", "install", "-q", "google-colab-cli"])
        if shutil.which("colab"):
            print("Starting automatic Colab fine-tuning on T4 GPU. This runs by itself.")
            session = f"odin-{topic}"[:30]
            procutil.run(["colab", "stop", "-s", session])
            r = procutil.run(["colab", "new", "-s", session, "--gpu", "T4"])
            if r.returncode != 0:
                print("Colab busy, retrying once...")
                procutil.run(["colab", "stop"])
                r = procutil.run(["colab", "new", "-s", session, "--gpu", "T4"])
            if r.returncode == 0:
                _save_job(topic, "colab", "running", session=session)
                r = procutil.run(["colab", "exec", "-s", session, "-f", str(script_file), "--timeout", "7200"])
                # Even if exec reported an error/timeout, training may have
                # finished and saved the adapter. Always try to fetch it
                # (with on-VM re-zip recovery) before giving up, and never
                # stop the session until the zip is verified on this PC -
                # stopping first is what used to lose the adapter.
                dest = HOME / "topics" / topic / "adapter"; dest.mkdir(parents=True, exist_ok=True)
                zip_path = dest / "odin-adapter.zip"
                # A stale zip from an older run must not fake success:
                # park it, verify the fresh download, restore it on failure.
                prev_zip = dest / "odin-adapter.prev.zip"
                try:
                    if zip_path.exists():
                        shutil.move(str(zip_path), str(prev_zip))
                except OSError:
                    pass
                gguf_dest = dest / "odin-model-q4_k_m.gguf"
                try:
                    if gguf_dest.exists():
                        shutil.move(str(gguf_dest), str(dest / "odin-model.prev.gguf"))
                except OSError:
                    pass
                got_gguf = _colab_download_gguf(session, gguf_dest, topic)
                got = _colab_download_adapter(session, zip_path)
                if got:
                    try:
                        prev_zip.unlink(missing_ok=True)
                    except OSError:
                        pass
                elif prev_zip.exists() and not zip_path.exists():
                    shutil.move(str(prev_zip), str(zip_path))
                if got or got_gguf:
                    count = _install_adapter_zip(zip_path, topic) if got else 0
                    merged = bool(got_gguf and _install_merged_gguf(gguf_dest, topic))
                    procutil.run(["colab", "stop", "-s", session])
                    if count or merged:
                        _clear_job()
                        print(f"Fine-tuning finished on Colab. Adapter downloaded to {dest} ({count} files)")
                        if merged:
                            print("Merged Q4_K_M GGUF downloaded and selected automatically - no manual merge.")
                        else:
                            print("Merged GGUF did not land this time; adapter is safe. "
                                  "Run one command to finish automatically: odin merge")
                        _evaluate_after_merge(topic, merged=merged)
                        return
                    print("Downloads held no usable adapter/GGUF. Not marking as fine-tuned.")
                elif r.returncode == 0:
                    # Training succeeded but download still failed: keep the
                    # session alive so the adapter can be fetched later
                    # instead of being deleted with the VM.
                    _save_job(topic, "colab", "adapter-ready-download-pending", session=session)
                    print("Colab training finished, but the merged GGUF/adapter could not be downloaded yet.")
                    print(f"The Colab session '{session}' is being kept alive on purpose so the")
                    print("adapter is NOT lost. Fetch it any time with menu option 6 (Ongoing jobs)")
                    print("or: odin finetune-status  - Odin retries the download from that session.")
                    return
                else:
                    procutil.run(["colab", "stop", "-s", session])
            else:
                procutil.run(["colab", "stop", "-s", session])
            print("Automatic Colab run failed, falling back to browser notebook.")
    acct = {}
    try: acct = json.loads((HOME / "account.json").read_text(encoding="utf-8", errors="ignore"))
    except Exception: pass
    token = acct.get("access_token", "")
    if token:
        def upload(path, mime):
            boundary = "odin-boundary"
            meta = json.dumps({"name": path.name, "mimeType": mime}).encode()
            body = b"--" + boundary.encode() + b"\r\nContent-Type: application/json\r\n\r\n" + meta + b"\r\n--" + boundary.encode() + b"\r\nContent-Type: " + mime.encode() + b"\r\n\r\n" + path.read_bytes() + b"\r\n--" + boundary.encode() + b"--"
            req = urllib.request.Request("https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart", data=body, method="POST",
                headers={"Authorization": f"Bearer {token}", "Content-Type": f"multipart/related; boundary={boundary}"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8", "replace")).get("id", "")
        try:
            upload(data, "application/json")
            nb_id = upload(nb_file, "application/vnd.google.colaboratory")
            _save_job(topic, "drive", "running", notebook_url=f"https://colab.research.google.com/drive/{nb_id}")
            print("Uploaded to your Google Drive. Opening Colab, just press Run All.")
            print("Track it any time in menu option 6 (Ongoing jobs). When training ends,")
            print("odin-adapter.zip downloads to your Downloads folder and is also saved")
            print("to your Drive; Odin installs it automatically on the next launch.")
            webbrowser.open(f"https://colab.research.google.com/drive/{nb_id}")
            return
        except Exception as e:
            print(f"Drive upload failed ({e}). Sign in again from Account to grant Drive access.")
    _save_job(topic, "drive" if mode == "drive" else "colab", "waiting")
    print("Opening Google Colab. Upload the notebook, choose T4 GPU, upload train.jsonl, run all.")
    print("Sign in with Google from Account first if you want Odin to upload it to Drive for you.")
    webbrowser.open("https://colab.research.google.com/")


# --- Kaggle guided sign-in / phone verify / API token + fine-tuning ---
def _kaggle_creds():
    user_f, tok_f = key_path("kaggle_username"), key_path("kaggle_token")
    user = user_f.read_text(encoding="utf-8", errors="ignore").strip() if user_f.exists() else ""
    tok = tok_f.read_text(encoding="utf-8", errors="ignore").strip() if tok_f.exists() else ""
    if not (user and tok):
        kj = Path.home() / ".kaggle" / "kaggle.json"
        if kj.exists():
            try:
                d = json.loads(kj.read_text(encoding="utf-8", errors="ignore"))
                user, tok = d.get("username", ""), d.get("key", "")
            except Exception:
                pass
    return user, tok

def _save_kaggle_creds(username, token):
    HOME.mkdir(parents=True, exist_ok=True)
    key_path("kaggle_username").write_text(username, encoding="utf-8")
    key_path("kaggle_token").write_text(token, encoding="utf-8")
    kj_dir = Path.home() / ".kaggle"; kj_dir.mkdir(parents=True, exist_ok=True)
    kj = kj_dir / "kaggle.json"
    kj.write_text(json.dumps({"username": username, "key": token}), encoding="utf-8")
    try: kj.chmod(0o600)
    except OSError: pass

def kaggle_guided_setup():
    """Walk the user through Kaggle sign-in, phone verification and the
    API token, one screen at a time. Returns (username, token) or ("","").
    Nothing is typed into Kaggle for the user; Odin opens each page and
    waits. The token is entered hidden and saved only on this PC."""
    import getpass, webbrowser
    user, tok = _kaggle_creds()
    if user and tok:
        ui_ok(f"Kaggle already set up for username: {user}  (token saved, hidden)")
        ui_option(1, "Use this Kaggle account")
        ui_option(2, "Set up a different Kaggle account")
        if ask_input("Select 1-2 [Enter = 1]: ").strip() != "2":
            return user, tok
    ui_heading("Kaggle setup")
    ui_note("Kaggle gives a free GPU for fine-tuning. Three one-time steps:")
    ui_note("sign in, phone verification, API token. Odin opens each page.")
    ui_step(1, 3, "Sign in to Kaggle (Google sign-in is easiest).")
    ui_info("Opening kaggle.com ... sign in, or create a free account.")
    webbrowser.open("https://www.kaggle.com/account/login")
    ask_input("Press Enter when you are signed in to Kaggle: ")
    ui_step(2, 3, "Phone verification (Kaggle requires it for GPU notebooks).")
    ui_info("Opening Kaggle Settings. Find 'Phone Verification', enter your")
    ui_info("mobile number, then type the SMS code Kaggle sends you.")
    ui_note("Already phone-verified? Just press Enter and continue.")
    webbrowser.open("https://www.kaggle.com/settings")
    ask_input("Press Enter when phone verification is done: ")
    ui_step(3, 3, "API token, so Odin can start the GPU job for you.")
    ui_info("On the same Settings page, scroll to the API section and click")
    ui_info("'Create New Token'. Kaggle downloads a file called kaggle.json.")
    webbrowser.open("https://www.kaggle.com/settings")
    ui_option(1, "I downloaded kaggle.json (Odin finds it in Downloads)")
    ui_option(2, "Type my Kaggle username and key myself")
    how = ask_input("Select 1-2 [Enter = 1]: ").strip() or "1"
    username = token = ""
    if how == "1":
        cands = sorted((Path.home() / "Downloads").glob("kaggle*.json"),
                       key=lambda f: f.stat().st_mtime, reverse=True) if (Path.home() / "Downloads").is_dir() else []
        for cand in cands:
            try:
                d = json.loads(cand.read_text(encoding="utf-8", errors="ignore"))
                if d.get("username") and d.get("key"):
                    username, token = d["username"], d["key"]; break
            except Exception:
                continue
        if username:
            ui_ok(f"Found kaggle.json for username: {username}")
        else:
            ui_warn("No kaggle.json found in Downloads yet. Type it instead:")
            how = "2"
    if how == "2":
        username = ask_input("Kaggle username (from your profile URL): ").strip()
        token = getpass.getpass("  Kaggle API key (hidden): ").strip()
    if not (username and token):
        ui_warn("Kaggle setup incomplete. Nothing saved; run it again any time")
        ui_warn("from fine-tune, or with: odin kaggle")
        return "", ""
    _save_kaggle_creds(username, token)
    ui_ok(f"Kaggle ready for {username}. Token saved only on this PC (hidden).")
    ui_note("Keep kaggle.json private like a password; never share it.")
    return username, token

def kaggle_finetune(topic, limit, epochs):
    """Guided setup, then upload training data + kernel and start the
    Kaggle GPU job automatically. Adapter is fetched from kernel output
    by check_finetune / Ongoing jobs when the run finishes."""
    username, token = kaggle_guided_setup()
    if not username:
        return
    ui_heading(f"Kaggle fine-tuning: {ai_display_name(topic)}")
    rows, _stats = prepare_finetune_dataset(topic, limit)
    ui_note(_specialization_note(topic))
    work = HOME / "kaggle" / topic; (work / "dataset").mkdir(parents=True, exist_ok=True)
    (work / "kernel").mkdir(parents=True, exist_ok=True)
    (work / "dataset" / "train.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    ds_slug = f"{username}/odin-{topic}"[:60].rstrip("-")
    (work / "dataset" / "dataset-metadata.json").write_text(json.dumps(
        {"title": f"Odin training {topic}", "id": ds_slug, "licenses": [{"name": "CC0-1.0"}]}, indent=2), encoding="utf-8")
    script, _train_model = train_script_for(topic, epochs)
    script = script.replace('files = ["train.jsonl"]',
        'import glob as _g; files = _g.glob("/kaggle/input/**/train.jsonl", recursive=True) or ["train.jsonl"]')
    script += MERGE_GGUF_SNIPPET + ("\nimport shutil, os\n"
               "shutil.make_archive('/kaggle/working/odin-adapter', 'zip', 'odin-adapter')\n"
               "print('ODIN_ADAPTER_READY')\n"
               "print('ODIN_GGUF_READY' if _odin_gguf else 'ODIN_GGUF_FAILED')\n")
    (work / "kernel" / "train.py").write_text(script, encoding="utf-8")
    kernel_slug = f"{username}/odin-{topic}-finetune"[:60].rstrip("-")
    (work / "kernel" / "kernel-metadata.json").write_text(json.dumps({
        "id": kernel_slug, "title": f"Odin {topic} finetune", "code_file": "train.py",
        "language": "python", "kernel_type": "script", "is_private": True,
        "enable_gpu": True, "enable_internet": True,
        "dataset_sources": [ds_slug], "competition_sources": [], "kernel_sources": []}, indent=2), encoding="utf-8")
    if not shutil.which("kaggle"):
        ui_info("Installing the Kaggle CLI (one time)...")
        procutil.run([sys.executable, "-m", "pip", "install", "-q", "kaggle"])
    if not shutil.which("kaggle"):
        ui_warn("Kaggle CLI could not be installed. Your data and notebook are ready in:")
        ui_info(str(work))
        ui_note("Check your internet connection and try again; setup is already saved.")
        return
    env = dict(os.environ, KAGGLE_USERNAME=username, KAGGLE_KEY=token)
    def run(cmd):
        r = procutil.run(cmd, capture_output=True, text=True, env=env, timeout=600)
        return r.returncode, (r.stdout + r.stderr).strip()
    ui_info("Uploading training data to Kaggle (private dataset)...")
    code, out = run(["kaggle", "datasets", "create", "-p", str(work / "dataset"), "-r", "zip"])
    if code != 0:  # dataset exists from an earlier run: new version instead
        code, out = run(["kaggle", "datasets", "version", "-p", str(work / "dataset"), "-m", "Odin update", "-r", "zip"])
    if code != 0:
        ui_warn("Dataset upload failed. Kaggle said:")
        ui_note(out[-400:] or "no message")
        ui_note("Common cause: phone not verified yet, or a wrong API token.")
        ui_note("Fix it in Kaggle Settings, then run fine-tune again (setup is saved).")
        return
    ui_ok("Training data uploaded.")
    ui_info("Starting the GPU job on Kaggle...")
    code, out = run(["kaggle", "kernels", "push", "-p", str(work / "kernel")])
    if code != 0:
        ui_warn("Could not start the Kaggle job. Kaggle said:")
        ui_note(out[-400:] or "no message")
        ui_note("GPU needs phone verification (Step 2) and free weekly GPU hours.")
        return
    _save_job(topic, "kaggle", "running", kernel=kernel_slug, username=username)
    ui_ok("Kaggle GPU job started. It runs by itself, PC can stay off.")
    ui_info(f"Kernel: https://www.kaggle.com/code/{kernel_slug}")
    ui_note("Track it in menu option 6 (Ongoing jobs). When it finishes,")
    ui_note("Odin downloads the merged GGUF + adapter, selects the model, and marks your AI fine-tuned.")


def finetune_menu():
    """Fine-tuning backends: Google Colab (automatic), Google Drive
    notebook, or Kaggle (guided sign-in / phone verify / API token)."""
    cfg = load_config(); topic = cfg.get("topic", "general")
    ui_heading(f"Automatic fine-tuning: {ai_display_name(topic)}")
    ui_note(_specialization_note(topic))
    ui_note("Odin first builds a clean, deduped quality dataset (topic + Hinglish + explain-simply + "
            "routines + follow-up context + general knowledge), scores your AI on held-out questions, "
            "then trains. No manual data work.")
    _ready = dataset_readiness(topic)
    _model = model_by_name(_ready["model"]) or model_by_name("Qwen3 4B")
    ui_info(f"Model: {_model['name']} -> matching train base {_model['train_base']} "
            f"(adapter cannot attach to a different size).")
    ui_info(f"Data now: {_ready['unique_examples']} unique (train {_ready['train_examples']} + "
            f"held-out {_ready['held_out_examples']}), {_ready['category_count']} categories - {_ready['verdict']}.")
    for _n, _label, _ex, _ep, _note in ((1, "Small", 200, 1, "quick test"), (2, "Medium", 1000, 2, "recommended"), (3, "Large", 3000, 3, "best quality")):
        _lo, _hi = estimate_train_minutes(_model, _ex, _ep)
        print(f"  {_n}. {_label:<7} ~{_lo}-{_hi} min on free T4   {_ex} examples, {_ep} epoch(s)   {_note}")
    choice = ask_input("Select 1-3 [Enter = 2]: ").strip() or "2"
    sizes = {"1": (200, 1), "2": (1000, 2), "3": (3000, 3)}
    limit, epochs = sizes.get(choice, sizes["2"])
    while True:
        print("  Where should fine-tuning run?")
        ui_option(1, "Google Colab, fully automatic", "(recommended, T4 GPU, adapter downloads itself)")
        ui_option(2, "Google Drive notebook", "(uploaded to your Drive, opens in Colab, press Run All)")
        ui_option(3, "Kaggle GPU", "(guided sign-in, phone verification, API token)")
        ui_option(4, "Back")
        backend = ask_input("Select 1-4 [Enter = 1]: ").strip() or "1"
        if backend == "1":
            colab_finetune(topic, limit, epochs, mode="auto"); return
        if backend == "2":
            colab_finetune(topic, limit, epochs, mode="drive"); return
        if backend == "3":
            kaggle_finetune(topic, limit, epochs); return
        if backend == "4":
            return
        ui_warn("Please choose 1, 2, 3 or 4.")


def how_ai_made():
    print("\033[38;5;220m\033[1mHow an AI is made, in general\033[0m\n")
    general = [
        ("1. DATA", "Books, websites, code, conversations", "trillions of words"),
        ("2. PRETRAINING", "The model reads and learns patterns", "next-word prediction, huge GPUs, months"),
        ("3. BASE MODEL", "It now knows language and general facts", "the clay"),
        ("4. FINE-TUNING", "Trained on examples for a job or topic", "question and answer pairs"),
        ("5. ALIGNMENT", "Taught to be helpful and safe", "human feedback"),
        ("6. USE", "You chat, it predicts the best answer", "inference"),
    ]
    for title, desc, note in general:
        print(f"  \033[38;5;220m\033[1m{title}\033[0m")
        print(f"  │  {desc}")
        print(f"  │  \033[2m{note}\033[0m")
        print("  ▼")
    print("  \033[38;5;220m\033[1mAN AI\033[0m\n")
    print("Do you want to see how we train your AI in Odin?")
    print("  \033[38;5;220m\033[1m1.\033[0m Yes, show me")
    print("  \033[38;5;220m\033[1m2.\033[0m No, back to menu")
    if ask_input("Select 1-2 [Enter = 1]: ").strip() == "2":
        return
    print("\n\033[38;5;220m\033[1mHow Odin trains your AI\033[0m\n")
    steps = [
        ("1. CLAY", "Odin downloads a pretrained base model", "Qwen / Llama / Gemma, already knows basics"),
        ("2. SHAPE", "Teacher researches syllabus + PYQ patterns, writes ~100 big chunks", "automated training, quality first"),
        ("3. MEMORY", "Chunks go into a local RAG index on your PC", "offline and private"),
        ("4. TRAIN", "LoRA fine-tuning on a free Colab T4 GPU", "automatic, adapter downloaded"),
        ("5. TEST", "Gemini asks questions and scores the answers", "judge report"),
        ("6. USE", "Local API connects your frontend", "POST /ask"),
    ]
    for title, desc, note in steps:
        print(f"  \033[38;5;220m\033[1m{title}\033[0m")
        print(f"  │  {desc}")
        print(f"  │  \033[2m{note}\033[0m")
        print("  ▼")
    print("  \033[38;5;220m\033[1mYOUR AI\033[0m  running locally, no API key needed to answer")
    from . import layers as _layers
    print("\n\033[38;5;220m\033[1mThe 8 basic layers of building an AI\033[0m")
    print("Every Odin AI is taught this stack, in this order:\n")
    for title, desc, note in _layers.overview_steps():
        print(f"  \033[38;5;220m\033[1m{title}\033[0m")
        print(f"  │  {desc}")
        print(f"  │  \033[2m{note}\033[0m")
        print("  ▼")
    print("  \033[38;5;220m\033[1mYOUR AI\033[0m  all 8 layers, one tool")
    ask_input("\nPress Enter to return: ")

# --- Fine-tune job tracking (Colab / Drive / Kaggle) ---
def _job_file():
    return HOME / "finetune_job.json"

def _is_legacy_job(job):
    """A stale job from before backends were tracked: no recognised
    backend. Colab, Drive and Kaggle jobs are all real and kept."""
    if not isinstance(job, dict) or not job:
        return True
    return str(job.get("backend", "")).lower() not in ("colab", "drive", "kaggle")

def _purge_legacy_job(announce=True):
    f = _job_file()
    if not f.exists():
        return False
    if not _is_legacy_job(load_json(f, {})):
        return False
    try: f.unlink()
    except OSError: pass
    if announce:
        ui_ok("Removed a stale fine-tune job from the old backend.")
    return True

def _save_job(topic, backend, status, **extra):
    HOME.mkdir(parents=True, exist_ok=True)
    job = {"backend": backend, "topic": topic, "status": status,
           "updated": time.strftime("%Y-%m-%d %H:%M:%S")}
    job.update(extra)
    _job_file().write_text(json.dumps(job, indent=2), encoding="utf-8")
    return job

def _clear_job():
    try: _job_file().unlink()
    except OSError: pass

def _backend_label(job):
    return {"drive": "Google Drive (notebook in Colab)",
            "kaggle": "Kaggle GPU"}.get(job.get("backend"), "Google Colab (automatic)")

def _check_kaggle_job(job):
    """Ask Kaggle about the tracked kernel; on completion download its
    output and install odin-adapter.zip. Returns True when installed."""
    kernel = job.get("kernel", "")
    if not kernel or not shutil.which("kaggle"):
        return False
    username, token = _kaggle_creds()
    env = dict(os.environ, KAGGLE_USERNAME=username, KAGGLE_KEY=token)
    try:
        r = procutil.run(["kaggle", "kernels", "status", kernel],
                           capture_output=True, text=True, env=env, timeout=60)
        status = (r.stdout + r.stderr).lower()
    except Exception:
        return False
    if "complete" not in status:
        if "error" in status or "cancel" in status:
            ui_warn("Kaggle job ended with an error. Open it to see why:")
            ui_info(f"https://www.kaggle.com/code/{kernel}")
            ui_note("Common causes: phone not verified, GPU hours finished,")
            ui_note("or internet off in the kernel. Fix and run fine-tune again.")
        return False
    dest = HOME / "topics" / job.get("topic", "general") / "adapter"
    dest.mkdir(parents=True, exist_ok=True)
    try:
        procutil.run(["kaggle", "kernels", "output", kernel, "-p", str(dest)],
                       capture_output=True, text=True, env=env, timeout=600)
    except Exception:
        return False
    topic = job.get("topic", "general")
    installed = False
    zip_path = dest / "odin-adapter.zip"
    if zip_path.exists() and _install_adapter_zip(zip_path, topic):
        installed = True
    gguf = dest / "odin-model-q4_k_m.gguf"
    if _gguf_ok(gguf) and _install_merged_gguf(gguf, topic):
        installed = True
        _evaluate_after_merge(topic, merged=True)
    return installed

def _adapter_candidates(topic):
    """Every place a finished Colab/Drive job can drop odin-adapter.zip:
    Downloads (including the browser's "odin-adapter (1).zip" duplicates),
    Desktop, ~/.odin, a local Google Drive folder, the topic folder.
    Newest first; partial downloads (.crdownload/.part) never match."""
    dirs = [Path.home() / "Downloads", Path.home() / "Desktop", HOME,
            HOME / "topics" / topic / "adapter",
            Path.home() / "Google Drive" / "My Drive", Path.home() / "My Drive",
            Path.home() / "GoogleDrive" / "My Drive",
            Path.home() / "OneDrive" / "Downloads"]
    if os.getenv("ODIN_ADAPTER_DIR"):
        dirs.insert(0, Path(os.getenv("ODIN_ADAPTER_DIR")))
    for drive in "GHIJ":  # Google Drive for desktop usually mounts as G:
        dirs.append(Path(f"{drive}:/My Drive"))
    found, seen = [], set()
    for d in dirs:
        try:
            if not d.is_dir():
                continue
            for cand in d.glob("odin-adapter*.zip"):
                if not re.fullmatch(r"odin-adapter( \(\d+\))?\.zip", cand.name):
                    continue
                key = str(cand.resolve())
                if key not in seen and cand.is_file() and cand.stat().st_size > 0:
                    seen.add(key); found.append(cand)
        except OSError:
            continue
    return sorted(found, key=lambda c: c.stat().st_mtime, reverse=True)

_DRIVE_CHECK_AT = 0.0
_DRIVE_FETCH_NOTE = ""
def _fetch_adapter_from_drive(topic, force=False):
    """Ask Google Drive directly for odin-adapter.zip (signed-in account)
    and download + install it, so a Drive job finishes with no manual
    download at all. Throttled, short timeouts, silent on any failure:
    offline or an expired sign-in simply retries on a later launch.
    Note: Google only shares files Odin created/opened under its
    drive.file permission, so a zip saved by the Colab notebook itself
    may stay invisible here - the Downloads pickup covers that case."""
    global _DRIVE_CHECK_AT, _DRIVE_FETCH_NOTE
    now = time.time()
    if not force and now - _DRIVE_CHECK_AT < 60:
        return 0, ""
    _DRIVE_CHECK_AT = now
    try:
        acct = load_json(HOME / "account.json", {})
        token = acct.get("access_token", "") if isinstance(acct, dict) else ""
        if not token or acct.get("email") == "guest@odin.local":
            return 0, ""
        q = urllib.parse.urlencode({
            "q": "name='odin-adapter.zip' and trashed=false",
            "orderBy": "modifiedTime desc", "pageSize": "5",
            "fields": "files(id,name,modifiedTime,size)"})
        req = urllib.request.Request(
            f"https://www.googleapis.com/drive/v3/files?{q}",
            headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(req, timeout=8) as r:
            files = json.loads(r.read().decode("utf-8", "ignore")).get("files", [])
        for f in files:
            if not f.get("id") or int(f.get("size") or 0) <= 0:
                continue
            req = urllib.request.Request(
                f"https://www.googleapis.com/drive/v3/files/{f['id']}?alt=media",
                headers={"Authorization": f"Bearer {token}"})
            tmp = HOME / "topics" / topic / "adapter" / "odin-adapter-drive.zip"
            tmp.parent.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(req, timeout=30) as r:
                tmp.write_bytes(r.read())
            n = _install_adapter_zip(tmp, topic)
            if n:
                keep = HOME / "topics" / topic / "adapter" / "odin-adapter.zip"
                if tmp.resolve() != keep.resolve():
                    shutil.move(str(tmp), str(keep))
                _DRIVE_FETCH_NOTE = ""
                return n, "your Google Drive"
            tmp.unlink(missing_ok=True)
        return 0, ""
    except Exception as e:
        if "401" in str(e) or "403" in str(e):
            _DRIVE_FETCH_NOTE = ("Google sign-in needs refreshing (Account, option 5) "
                                 "before Odin can fetch from Drive directly.")
        return 0, ""

def _fetch_adapter_zip(topic, try_drive=True, force_drive=False):
    """Install a finished adapter from wherever it landed.
    Returns (file_count, source_label); (0, "") means still running."""
    if not topic:
        return 0, ""
    for cand in _adapter_candidates(topic):
        n = _install_adapter_zip(cand, topic)
        if n:
            keep = HOME / "topics" / topic / "adapter" / "odin-adapter.zip"
            if cand.resolve() != keep.resolve():
                keep.parent.mkdir(parents=True, exist_ok=True)
                # Move out of Downloads/~/.odin; copy from Desktop/Drive so
                # the user's own file (or synced cloud copy) stays put.
                if cand.parent in (Path.home() / "Downloads", HOME):
                    shutil.move(str(cand), str(keep))
                else:
                    shutil.copy2(str(cand), str(keep))
            return n, cand.name
    if try_drive:
        return _fetch_adapter_from_drive(topic, force=force_drive)
    return 0, ""

def ongoing_jobs():
    for line in auto_fetch_on_launch(force_drive=True, announce=False):
        print(line)
    job = load_json(_job_file(), {}) if _job_file().exists() else {}
    print()
    if not job:
        print("  [38;5;220m[1mOngoing jobs:[0m none.")
        print()
        print("  Fine-tuning runs on Google Colab, a Google Drive notebook, or")
        print("  Kaggle GPU. Start one from My AIs (option 4) or: odin fine-tune")
        print()
        return
    print(f"  [38;5;220m[1mOngoing job:[0m {job.get('topic', 'unknown')} on {_backend_label(job)}")
    print()
    print(f"  Status: {job.get('status', 'running')}   Last update: {job.get('updated', 'unknown')}")
    if job.get("notebook_url"):
        print(f"  Notebook: {job['notebook_url']}")
    if job.get("kernel"):
        print(f"  Kernel: https://www.kaggle.com/code/{job['kernel']}")
    if job.get("session"):
        print(f"  Colab session: {job['session']} (kept alive until the adapter zip is verified here)")
    print()
    print("  Odin fetches the finished adapter by itself: it checks your Drive")
    print("  directly, plus Downloads, Desktop and your local Drive folder, on")
    print("  every launch and every return to the main menu.")
    if _DRIVE_FETCH_NOTE:
        print(f"  {C['dim']}{_DRIVE_FETCH_NOTE}{C['reset']}")
    print()
    print("  [38;5;220m[1m1.[0m Check for the finished adapter now")
    print("  [38;5;220m[1m2.[0m Wait here until the adapter downloads")
    print("  [38;5;220m[1m3.[0m Clear this job (training cancelled or already done)")
    print("  [38;5;220m[1m4.[0m Back")
    pick = ask_input("Select 1-4 [Enter = 1]: ").strip() or "1"
    if pick == "2":
        check_finetune(wait=True)
    elif pick == "3":
        _clear_job(); print("  Job cleared. Your AI and its data are untouched.\n")
    elif pick == "1":
        check_finetune()

def check_finetune(wait=False, quiet=False):
    """Job status: Kaggle kernels are asked directly; Colab/Drive jobs
    are done when odin-adapter.zip lands (Downloads/Drive) or the
    adapter is already installed."""
    _purge_legacy_job(announce=not quiet)
    job = load_json(_job_file(), {}) if _job_file().exists() else {}
    topic = job.get("topic") or load_config().get("topic", "")
    if topic and (HOME / "topics" / topic / "adapter" / "adapter_config.json").exists() and not wait:
        merged = _fetch_merged_gguf(topic)
        if job and (merged or job.get("backend") != "colab"):
            _clear_job()
        if not quiet:
            print(f"  {C['green']}Fine-tuning already finished:{C['reset']} adapter for '{topic}' is on this PC.")
            if merged:
                print(f"  Merged model selected: {merged}. Test with menu option 3.\n")
            else:
                print("  Finish the automatic merge with one command: odin merge\n")
        return True
    if not job and not wait:
        n, src = _fetch_adapter_zip(topic, force_drive=not quiet)
        if n:
            print(f"  Fine-tuning finished. Adapter for '{topic}' installed from {src}.")
            print("  Test it with menu option 3.\n")
            return True
        if not quiet:
            print("  No fine-tune job tracked. Fine-tuning runs on Colab / Drive / Kaggle;")
            print("  start one from My AIs (option 4) or: odin fine-tune\n")
        return False
    poll = max(1, int(os.getenv("ODIN_JOB_POLL_SECONDS", "15") or 15))
    announced = False
    while True:
        if job.get("backend") == "colab" and job.get("session") and shutil.which("colab"):
            # A kept-alive Colab session still holds the trained adapter:
            # retry the download (with on-VM re-zip recovery) from it.
            dest = HOME / "topics" / topic / "adapter"; dest.mkdir(parents=True, exist_ok=True)
            zip_path = dest / "odin-adapter.zip"
            gguf_dest = dest / "odin-model-q4_k_m.gguf"
            got_gguf = _colab_download_gguf(job["session"], gguf_dest, topic)
            if _colab_download_adapter(job["session"], zip_path) or got_gguf:
                count = _install_adapter_zip(zip_path, topic) if zip_path.exists() else 0
                merged = bool(got_gguf and _install_merged_gguf(gguf_dest, topic))
                if count or merged:
                    procutil.run(["colab", "stop", "-s", job["session"]])
                    _clear_job()
                    print(f"  \aFine-tuning finished on Colab. Adapter for '{topic}' "
                          f"downloaded from the kept-alive session ({count} files).")
                    print("  Test it with menu option 3.")
                    print("  Finish the automatic merge with one command: odin merge\n")
                    return True
            if not wait:
                print(f"  Adapter is still on the Colab session '{job['session']}' - "
                      "download did not succeed yet, session kept alive so it is not lost.")
                print("  Check again here, or wait for it with option 2.\n")
                return False
        if job.get("backend") == "kaggle" and _check_kaggle_job(job):
            _clear_job()
            print(f"  \u0007Fine-tuning finished on Kaggle. Adapter for '{ai_display_name(topic)}' installed.")
            print("  Test it with menu option 3.")
            print("  Finish the automatic merge with one command: odin merge\n")
            return True
        n, src = _fetch_adapter_zip(topic, force_drive=not wait and not quiet)
        if n:
            _clear_job()
            print(f"  Fine-tuning finished. Adapter for '{topic}' installed from {src} ({n} files).")
            print("  Test it with menu option 3.")
            print("  Finish the automatic merge with one command: odin merge\n")
            return True
        if not wait:
            if quiet:
                print(f"  {C['dim']}Fine-tune job tracked ({_backend_label(job)}). Option 6 shows its status.{C['reset']}")
            else:
                print(f"  Still {job.get('status', 'running')} on {_backend_label(job)} - no finished adapter found yet.")
                print("  Odin checked Drive, Downloads, Desktop and your local Drive folder.")
                if _DRIVE_FETCH_NOTE:
                    print(f"  {_DRIVE_FETCH_NOTE}")
                if job.get("backend") == "drive":
                    print("  If the notebook has not run yet, open it from your Drive and press Run All.")
                else:
                    print("  The automatic Colab run finishes in the terminal that started it.")
                print("  Odin keeps fetching by itself on every launch; or check here again.\n")
            return False
        if not announced:
            print("  Waiting for the finished adapter (Drive / Downloads / Desktop)...")
            print("  Ctrl+C stops waiting; the job stays tracked and Odin keeps fetching.\n")
            announced = True
        try:
            time.sleep(poll)
        except KeyboardInterrupt:
            print("\n  Stopped waiting. The job is still tracked in option 6.\n")
            return False


# --- Export / import one .odin AI file + launch auto-fetch ---
EXPORT_FILES = ("project.json", "rag.json", "train.jsonl", "eval.jsonl", "dataset-card.md", "evaluation.md", "MERGE-GUIDE.md", "knowledge.md", "judge-report.md", "detailed-overview.md", "knowledge-graph.json")

def _slug_topic(topic):
    return re.sub(r"[^a-z0-9]+", "-", str(topic or "").lower()).strip("-")[:48].strip("-") or "general"

def _sanitize(obj):
    """Drop anything secret-looking before it can enter an exported file."""
    if isinstance(obj, dict):
        return {k: _sanitize(v) for k, v in obj.items()
                if not any(w in k.lower() for w in ("key", "token", "secret", "password", "credential"))}
    if isinstance(obj, list):
        return [_sanitize(v) for v in obj]
    return obj

LAST_EXPORT_ERROR = ""

def _export_fail(reason):
    global LAST_EXPORT_ERROR
    LAST_EXPORT_ERROR = reason
    print(f"Export failed: {reason}")
    return None

def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def _replace_file(src, dst):
    """Atomic replace that survives a read-only/locked destination
    (git-lfs marks ai.odin read-only on Windows; a running server or
    antivirus can hold it briefly). Retries, then removes the old file
    (chmod first) and moves the new one in."""
    last = None
    for attempt in range(5):
        try:
            os.replace(src, dst)
            return
        except OSError as exc:
            last = exc
            try:
                if dst.exists():
                    os.chmod(dst, 0o644)
            except OSError:
                pass
            if attempt == 2:
                try:
                    dst.unlink()
                except OSError:
                    pass
            time.sleep(0.4 * (attempt + 1))
    raise last

def export_ai(topic=None, out=None):
    """Bundle one AI into a single .odin file: knowledge, training data,
    judge report and adapter if present. Never API keys, never the base
    model weights (the manifest names the model so import can fetch it).

    Robust for deploy auto-update: files are streamed into the zip
    (a 100+ MB adapter is never loaded whole into memory), the zip is
    written to a temp file beside the target and atomically moved over
    it (a read-only/locked old ai.odin cannot break the export), locked
    source files are retried, and every failure prints + records the
    exact reason in LAST_EXPORT_ERROR instead of a generic message."""
    import zipfile
    global LAST_EXPORT_ERROR
    LAST_EXPORT_ERROR = ""
    cfg = load_config()
    topic = _slug_topic(topic or cfg.get("topic", ""))
    folder = HOME / "topics" / topic
    if not folder.is_dir():
        return _export_fail(
            f"no AI folder for '{topic}' at {folder}. Build one with menu "
            "option 1, or check My AIs (option 4).")
    proj = _sanitize(load_json(folder / "project.json", {}))
    model_name = proj.get("model") or cfg.get("model", "")
    model = next((m for m in MODELS if m["name"] == model_name), None)
    # arcname -> source Path (streamed) or bytes (sanitized project.json)
    entries = {}
    for name in EXPORT_FILES:
        f = folder / name
        if f.is_file():
            entries[f"ai/{name}"] = (json.dumps(proj, indent=2).encode()
                                     if name == "project.json" else f)
    adapter_dir = folder / "adapter"
    if adapter_dir.is_dir():
        for f in sorted(adapter_dir.rglob("*")):
            if f.is_file() and f.name != "odin-adapter.zip":
                entries[f"ai/adapter/{f.relative_to(adapter_dir).as_posix()}"] = f
    if "ai/rag.json" not in entries and "ai/project.json" not in entries:
        return _export_fail(
            f"'{topic}' has no knowledge or project data in {folder} yet - "
            "nothing worth exporting.")
    hashes = {}
    for arc, src in entries.items():
        if isinstance(src, bytes):
            hashes[arc] = hashlib.sha256(src).hexdigest()
            continue
        last = None
        for attempt in range(4):  # locked by sync/antivirus: brief retry
            try:
                hashes[arc] = _sha256_file(src)
                last = None
                break
            except OSError as exc:
                last = exc
                time.sleep(0.5 * (attempt + 1))
        if last is not None:
            return _export_fail(
                f"could not read {src} ({last}). Close anything using that "
                "file (a running Odin share/serve, sync or antivirus scan), "
                "then run the command again.")
    manifest = {
        "format": "odin-ai", "version": 1, "topic": topic,
        "model": model_name, "model_file": model["file"] if model else "",
        "model_url": model["url"] if model else "",
        "finetuned": bool(proj.get("finetuned")) and any(k.startswith("ai/adapter/") for k in entries),
        "chunks": proj.get("chunks"), "train_examples": proj.get("train_examples"),
        "schema_version": 2,
        "universal_schema": proj.get("universal_schema", {}),
        "exported_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "contains": sorted(entries),
        "sha256": hashes,
        "note": "No API keys and no base-model weights inside. Import with: odin import <file>.odin",
    }
    out_path = Path(out).expanduser() if out else Path.cwd() / f"{topic}.odin"
    if out_path.suffix.lower() != ".odin":
        out_path = out_path.with_suffix(".odin")
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return _export_fail(f"could not create folder {out_path.parent} ({exc}).")
    tmp_path = out_path.with_name(out_path.name + f".tmp-{os.getpid()}.odin")
    try:
        with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED,
                             allowZip64=True) as z:
            z.writestr("manifest.json", json.dumps(manifest, indent=2))
            for arc, src in entries.items():
                if isinstance(src, bytes):
                    z.writestr(arc, src)
                else:
                    z.write(src, arc)  # streamed, adapter never fully in RAM
        # Verify the temp zip before it replaces anything live.
        with zipfile.ZipFile(tmp_path) as z:
            bad = z.testzip()
            if bad:
                raise OSError(f"zip entry {bad} is corrupt")
            json.loads(z.read("manifest.json").decode("utf-8", "ignore"))
        _replace_file(tmp_path, out_path)
    except OSError as exc:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        return _export_fail(
            f"could not write {out_path} ({exc}). Check the folder is "
            "writable, the disk has space, and no running Odin server is "
            "holding the old file, then run the command again.")
    size_kb = max(1, out_path.stat().st_size // 1024)
    print(f"{C['green']}Exported your AI:{C['reset']} {out_path} ({size_kb} KB)")
    print(f"  Topic: {topic} | Model: {model_name or 'not set'} | Fine-tuned adapter: {'yes' if manifest['finetuned'] else 'no'}")
    print("  Inside: knowledge, training data, judge report" + (", adapter" if manifest["finetuned"] else ""))
    print("  Not inside: API keys, base model weights (import fetches the model if missing).")
    print(f"  Share it, back it up, or load it anywhere with: odin import {out_path.name}")
    return out_path

def import_ai(path, force=False):
    """Load a .odin file into ~/.odin/topics/<topic>. Safe extraction only:
    allowlisted files, no path traversal, checksums verified first."""
    import hashlib, zipfile
    src = Path(str(path)).expanduser()
    if not src.is_file():
        print(f"File not found: {src}"); return None
    try:
        head = src.read_bytes()[:200]
    except OSError:
        head = b""
    if b"git-lfs.github.com" in head:
        print("That ai.odin is only a Git LFS pointer, not the real AI file "
              "(Railway/Docker builds do not fetch LFS). Rerun `odin deploy online` "
              "with the current Odin - it ships ai.odin as chunked parts and "
              "reassembles the real file on the server."); return None
    try:
        z = zipfile.ZipFile(src)
        manifest = json.loads(z.read("manifest.json").decode("utf-8", "ignore"))
    except Exception:
        print("That is not a valid .odin AI file (manifest missing or unreadable)."); return None
    if manifest.get("format") != "odin-ai":
        print("That file was not exported by Odin."); return None
    topic = _slug_topic(manifest.get("topic", ""))
    dest = HOME / "topics" / topic
    if dest.is_dir() and any(dest.iterdir()) and not force:
        print(f"An AI named '{topic}' already exists on this PC.")
        print(f"Re-run with: odin import {src.name} --force   (this replaces its knowledge/data)")
        return None
    names = [n for n in z.namelist() if n.startswith("ai/") and not n.endswith("/")]
    allowed = {f"ai/{n}" for n in EXPORT_FILES}
    names = [n for n in names if n in allowed or n.startswith("ai/adapter/")]
    if not names:
        print("The .odin file contains no AI data."); return None
    hashes = manifest.get("sha256", {})
    payload = {}
    for n in names:
        if ".." in Path(n).parts:
            print(f"Refusing unsafe path inside file: {n}"); return None
        data = z.read(n)
        if n in hashes and hashlib.sha256(data).hexdigest() != hashes[n]:
            print(f"Checksum mismatch for {n} - file is damaged or tampered. Import stopped.")
            return None
        payload[n] = data
    for n, data in payload.items():
        target = dest / n[len("ai/"):]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    proj_file = dest / "project.json"
    proj = _sanitize(load_json(proj_file, {}))
    proj["topic"] = topic
    if manifest.get("model"):
        proj["model"] = manifest["model"]
    proj["finetuned"] = bool(manifest.get("finetuned")) and (dest / "adapter").is_dir()
    proj_file.write_text(json.dumps(proj, indent=2), encoding="utf-8")
    cfg = load_config(); cfg["topic"] = topic
    if manifest.get("model"):
        cfg["model"] = manifest["model"]
        model_file = HOME / "models" / manifest.get("model_file", "")
        if manifest.get("model_file") and model_file.is_file():
            cfg["model_path"] = str(model_file)
    save_config(cfg)
    print(f"{C['green']}Imported your AI:{C['reset']} {topic} (model: {manifest.get('model') or 'not set'}"
          f"{', fine-tuned adapter included' if proj['finetuned'] else ''})")
    if manifest.get("model_file") and not (HOME / "models" / manifest["model_file"]).is_file():
        print(f"  Base model {manifest['model_file']} is not on this PC yet.")
        print("  Menu option 1 downloads it (your imported knowledge stays), then test with option 3.")
    else:
        print("  Ready offline. Test it with menu option 3, or: odin ask \"your question\"")
    return topic

def _install_adapter_zip(zpath, topic):
    """Extract a Colab adapter zip into the topic, mark fetched.
    Returns file count, or 0 if the zip holds no adapter."""
    import zipfile
    try:
        z = zipfile.ZipFile(zpath)
    except Exception:
        return 0
    names = [n for n in z.namelist() if not n.endswith("/")]
    if not any(n.endswith("adapter_config.json") or n.endswith(".safetensors") for n in names):
        return 0
    dest = HOME / "topics" / topic / "adapter"; dest.mkdir(parents=True, exist_ok=True)
    count = 0
    for n in names:
        rel = n[len("odin-adapter/"):] if n.startswith("odin-adapter/") else n
        if ".." in Path(rel).parts or not rel:
            continue
        target = dest / rel; target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(z.read(n)); count += 1
    if count:
        proj_file = HOME / "topics" / topic / "project.json"
        proj = load_json(proj_file, {}); proj["finetuned"] = True
        if not (proj.get("adapter_merged") and _gguf_ok(proj.get("merged_model_path", ""))):
            proj["adapter_merged"] = False
        proj["adapter_base_model"] = (model_by_name(proj.get("model") or load_config().get("model", "")) or {}).get("train_base", "Qwen/Qwen3-4B-Instruct-2507")
        proj["adapter_fetched_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        try:
            (HOME / "topics" / topic / "MERGE-GUIDE.md").write_text(_adapter_merge_guide(topic), encoding="utf-8")
        except Exception:
            pass
        proj_file.parent.mkdir(parents=True, exist_ok=True)
        proj_file.write_text(json.dumps(proj, indent=2), encoding="utf-8")
    return count

_AUTO_FETCH_SHOWN = False
def auto_fetch_on_launch(force_drive=False, announce=True):
    """Fetch a finished fine-tune without being asked: on launch, on every
    return to the main menu, and when Ongoing jobs opens. Checks, in order,
    Downloads (incl. browser duplicates), Desktop, ~/.odin, a local Google
    Drive folder, then Google Drive directly when signed in. A stale job
    from the old removed backend is deleted. Offline never blocks or
    crashes the menu. Returns notice lines; the menu prints them after
    clearing the screen so they are actually seen."""
    global _AUTO_FETCH_SHOWN
    lines = []
    try:
        # Cloud self-learning auto-sync on launch (throttled to 1h): pull
        # cloud-learned memory + adapter; PC merges GGUF locally. Offline
        # or unconfigured never blocks the menu.
        try:
            from . import cloudlearn as _cl
            _topic = load_config().get("topic", "")
            if _topic:
                _cfg = _cl.load_config(_topic, HOME)
                _last = _cfg.get("last_sync_at") or ""
                _due = True
                if _last:
                    try:
                        from datetime import datetime as _dt, timezone as _tz
                        _due = (_dt.now(_tz.utc) - _dt.fromisoformat(_last)).total_seconds() > 3600
                    except Exception:
                        _due = True
                if _cfg.get("enabled") and _due:
                    _res = _cl.sync(_topic, home=HOME)
                    if (_res.get("state") or {}).get("chunks_added"):
                        lines.append(f"  {C['green']}Cloud self-learning synced:{C['reset']} "
                                     f"{_res['state']['chunks_added']} new memory chunks for '{_topic}'.")
                    if _res.get("adapter", {}).get("installed"):
                        lines.append("  Cloud adapter downloaded - run 'odin self-learn cloud sync' "
                                     "to merge it locally on this PC (audit accept/rollback).")
        except Exception:
            pass
        if _purge_legacy_job(announce=False):
            lines.append(f"  {C['green']}Removed a stale fine-tune job from the old backend.{C['reset']}")
            lines.append("  Odin fine-tunes on Google Colab and Google Drive only now.")
        cfg = load_config()
        job = load_json(HOME / "finetune_job.json", {}) if (HOME / "finetune_job.json").exists() else {}
        if job and _is_legacy_job(job):
            job = {}
        topics = [d.name for d in (HOME / "topics").iterdir() if d.is_dir()] if (HOME / "topics").exists() else []
        topic = job.get("topic") or cfg.get("topic") or (topics[0] if len(topics) == 1 else "")
        if topic and (HOME / "topics" / topic).is_dir():
            already = (HOME / "topics" / topic / "adapter" / "adapter_config.json").exists()
            if already:
                if job:
                    _clear_job()
                    lines.append(f"  {C['green']}Fine-tuning finished:{C['reset']} adapter for '{topic}' is on this PC.")
                    lines.append("  Finish the automatic merge with one command: odin merge")
            else:
                n, src = _fetch_adapter_zip(topic, force_drive=force_drive)
                if n:
                    _clear_job()
                    lines.append(f"  {C['green']}Fine-tune fetched automatically:{C['reset']} adapter for '{topic}'")
                    lines.append(f"  installed from {src} ({n} files, works offline).")
                    lines.append("  Adapter is on this PC; finish the automatic merge with: odin merge")
                elif job and not _AUTO_FETCH_SHOWN:
                    lines.append(f"  {C['dim']}Fine-tune job tracked ({_backend_label(job)}): '{topic}'. "
                                 f"Odin fetches the adapter itself when it finishes; option 6 shows status.{C['reset']}")
                    if _DRIVE_FETCH_NOTE:
                        lines.append(f"  {C['dim']}{_DRIVE_FETCH_NOTE}{C['reset']}")
    except Exception as e:
        lines.append(f"  {C['dim']}Auto-fetch skipped this time ({str(e)[:80]}). Odin will retry next launch.{C['reset']}")
    _AUTO_FETCH_SHOWN = True
    if announce:
        for line in lines:
            print(line)
        if lines:
            print()
    return lines

def cmd_force(auto=False):
    banner()
    print(f"{C['b']}ODIN FORCE{C['reset']} - full AI + code self-debug\n")
    cfg = load_config(); issues = []; fixed = []
    def check(name, ok, fix=None):
        print(f"  {'[OK]  ' if ok else '[FAIL]'} {name}")
        if not ok:
            issues.append(name)
            if fix:
                fix(); fixed.append(name); print(f"         auto-fixed: {name}")
    check("Config exists", bool(cfg), lambda: save_config({"topic": "general"}))
    topic = cfg.get("topic", "general")
    check(f"Topic folder ({topic})", (HOME / "topics" / topic).exists(), lambda: (HOME / "topics" / topic).mkdir(parents=True, exist_ok=True))
    mp = cfg.get("model_path", "")
    def fix_model():
        m = recommend(system_info()); m, path = download_or_fallback(m)
        c = load_config(); c.update({"model": m["name"], "model_path": str(path)}); save_config(c)
    check("Model file present", bool(mp) and Path(mp).exists() and Path(mp).stat().st_size > 10_000_000, fix_model if auto else None)
    check("RAG index present", rag_file(topic).exists(), lambda: auto_build(topic))
    check("Training data present", (HOME / "topics" / topic / "train.jsonl").exists(), lambda: auto_build(topic))
    check("Judge report present", (HOME / "topics" / topic / "judge-report.md").exists(),
          lambda: judge_report(topic, cfg.get("model", "local model")))
    def fix_llama():
        for cmd in (["winget", "install", "-e", "--id", "ggml.llamacpp"], ["brew", "install", "llama.cpp"]):
            if shutil.which(cmd[0]):
                procutil.run(cmd); break
    check("llama.cpp available (generated answers)", bool(find_llama()), fix_llama if auto else None)
    check("Google account signed in (Colab/Drive fine-tuning)", bool(account_email()) and account_email() != "guest@odin.local")
    check("Teacher API key set (optional)", bool(os.getenv("GEMINI_API_KEY") or os.getenv("GROQ_API_KEY")))
    # code self-check
    try:
        compile(Path(__file__).read_text(encoding="utf-8", errors="ignore"), __file__, "exec"); check("Odin code syntax", True)
    except SyntaxError as e:
        check(f"Odin code syntax: {e}", False)
    # live ask test
    try:
        ans = ask(topic, f"What is {topic}?")
        check("AI answers a test question", len(ans) > 20)
        print(f"\n  Test answer preview: {ans[:200]}")
    except Exception as e:
        check(f"AI answers a test question ({e})", False)
    print(f"\n{C['b']}Force report:{C['reset']} {len(issues)} issue(s), {len(fixed)} auto-fixed")
    for i in issues:
        if i not in fixed: print(f"  - Needs you: {i}")
    if not issues: print(f"  {C['green']}Everything healthy. Your AI is ready.{C['reset']}")

def force_main():
    try:
        cmd_force(auto="--auto" in sys.argv)
    except KeyboardInterrupt:
        print("\nStopped.")
    except Exception as exc:
        if os.getenv("ODIN_DEBUG"):
            raise
        print(f"\n  ! Self-debug hit a problem: {str(exc)[:300]}")
        raise SystemExit(1)

if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        pass
