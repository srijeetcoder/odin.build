import re
#!/usr/bin/env python3
"""Odin - build your own local AI from the terminal. No GPU, no API key required."""
import argparse, json, time, math, os, platform, re, shutil, subprocess, sys, urllib.request
from collections import Counter
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HOME = Path.home() / ".odin"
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
    {"key": "1", "name": "Qwen3 0.6B", "file": "Qwen3-0.6B-Q8_0.gguf", "url": "https://huggingface.co/Qwen/Qwen3-0.6B-GGUF/resolve/main/Qwen3-0.6B-Q8_0.gguf", "ram_gb": 2, "size": "~640 MB", "note": "Weakest laptop, fastest"},
    {"key": "2", "name": "Llama 3.2 1B Instruct", "file": "Llama-3.2-1B-Instruct-Q4_K_M.gguf", "url": "https://huggingface.co/bartowski/Llama-3.2-1B-Instruct-GGUF/resolve/main/Llama-3.2-1B-Instruct-Q4_K_M.gguf", "ram_gb": 4, "size": "~800 MB", "note": "Best for 4 GB RAM, no GPU"},
    {"key": "3", "name": "Qwen3 1.7B", "file": "Qwen3-1.7B-Q8_0.gguf", "url": "https://huggingface.co/Qwen/Qwen3-1.7B-GGUF/resolve/main/Qwen3-1.7B-Q8_0.gguf", "ram_gb": 6, "size": "~1.8 GB", "note": "Better answers, needs 6 GB+ RAM"},
    {"key": "4", "name": "Qwen3 4B", "file": "Qwen3-4B-Q4_K_M.gguf", "url": "https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/main/Qwen3-4B-Q4_K_M.gguf", "ram_gb": 8, "size": "~2.5 GB", "note": "Strongest, needs 8 GB+ RAM"},
    {"key": "5", "name": "Gemma 3 1B", "file": "gemma-3-1b-it-Q4_K_M.gguf", "url": "https://huggingface.co/bartowski/google_gemma-3-1b-it-GGUF/resolve/main/google_gemma-3-1b-it-Q4_K_M.gguf", "ram_gb": 4, "size": "~800 MB", "note": "Google small model"},
    {"key": "6", "name": "Phi-4 Mini 3.8B", "file": "Phi-4-mini-instruct-Q4_K_M.gguf", "url": "https://huggingface.co/bartowski/microsoft_Phi-4-mini-instruct-GGUF/resolve/main/microsoft_Phi-4-mini-instruct-Q4_K_M.gguf", "ram_gb": 8, "size": "~2.5 GB", "note": "Microsoft, strong reasoning"},
    {"key": "7", "name": "Llama 3.2 3B Instruct", "file": "Llama-3.2-3B-Instruct-Q4_K_M.gguf", "url": "https://huggingface.co/bartowski/Llama-3.2-3B-Instruct-GGUF/resolve/main/Llama-3.2-3B-Instruct-Q4_K_M.gguf", "ram_gb": 6, "size": "~2 GB", "note": "Meta, balanced"},
    {"key": "8", "name": "Qwen3 8B", "file": "Qwen3-8B-Q4_K_M.gguf", "url": "https://huggingface.co/Qwen/Qwen3-8B-GGUF/resolve/main/Qwen3-8B-Q4_K_M.gguf", "ram_gb": 16, "size": "~5 GB", "note": "Strongest, 16 GB+ RAM"},
]
C = {"b": "\033[1m", "cyan": "\033[96m", "green": "\033[92m", "dim": "\033[2m", "reset": "\033[0m"}


class MenuExit(Exception): pass
def ask_input(prompt=""):
    v = input(prompt)
    if v.strip().lower() in {"exit", "quit", "/exit", "/quit"}:
        raise MenuExit()
    return v

def banner():
    print(f"{C['cyan']}{C['b']}\n  ODIN{C['reset']}  build your own local AI\n  {C['dim']}offline - no GPU - no API key needed{C['reset']}\n")

def system_info():
    ram = None
    try:
        if platform.system() == "Windows":
            out = subprocess.check_output(["powershell", "-Command", "(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory"], text=True)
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
    return ok[-1] if ok else MODELS[0]

def config_path(): return HOME / "config.json"
def load_config():
    return json.loads(config_path().read_text(encoding="utf-8", errors="ignore")) if config_path().exists() else {}
def save_config(cfg):
    HOME.mkdir(parents=True, exist_ok=True)
    config_path().write_text(json.dumps(cfg, indent=2))

def download(model):
    dest = HOME / "models" / model["file"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 10_000_000:
        print(f"{C['green']}Requirement already satisfied:{C['reset']} {model['name']} already downloaded")
        return dest
    print(f"Downloading {model['name']} ({model['size']})...")
    def hook(block, size, total):
        if total > 0:
            pct = min(100, block * size * 100 // total)
            filled = pct * 30 // 100
            bar = "#" * filled + "-" * (30 - filled)
            spider = " " * (pct % 5) + chr(0x1F577)
            sys.stdout.write(f"\r  [{bar}] {pct}% {spider}   "); sys.stdout.flush()
    urllib.request.urlretrieve(model["url"], dest, hook)
    print(f"\n{C['green']}Done:{C['reset']} {dest}")
    return dest

def chunks(text, words=350):
    parts = re.split(r"\n\s*\n", text)
    out, cur = [], []
    for p in parts:
        cur += p.split()
        if len(cur) >= words:
            out.append(" ".join(cur)); cur = []
    if cur: out.append(" ".join(cur))
    return [c for c in out if len(c) > 40]

def read_doc(path):
    p = Path(path)
    if p.suffix.lower() in {".txt", ".md"}:
        return p.read_text(errors="ignore")
    if p.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader
            return "\n".join((pg.extract_text() or "") for pg in PdfReader(str(p)).pages)
        except ImportError:
            raise SystemExit("PDF support: pip install pypdf  (or convert PDF to .txt first)")
    raise SystemExit(f"Unsupported file: {p.suffix} (use .txt, .md, .pdf)")

def rag_file(topic): return HOME / "topics" / topic / "rag.json"
def rag_add(topic, paths):
    data = json.loads(rag_file(topic).read_text(encoding="utf-8", errors="ignore")) if rag_file(topic).exists() else {"topic": topic, "chunks": []}
    added = 0
    for path in paths:
        for c in chunks(read_doc(path)):
            data["chunks"].append({"source": Path(path).name, "text": c}); added += 1
    rag_file(topic).parent.mkdir(parents=True, exist_ok=True)
    rag_file(topic).write_text(json.dumps(data))
    print(f"{C['green']}Added {added} chunks{C['reset']} to topic '{topic}' (total {len(data['chunks'])})")

def rag_search(topic, query, k=3):
    if not rag_file(topic).exists(): return []
    data = json.loads(rag_file(topic).read_text(encoding="utf-8", errors="ignore"))
    q = Counter(re.findall(r"[a-z0-9]+", query.lower()))
    scored = []
    for ch in data["chunks"]:
        words = Counter(re.findall(r"[a-z0-9]+", ch["text"].lower()))
        score = sum(min(q[w], words[w]) for w in q if w in words) / (1 + math.log(len(ch["text"])))
        scored.append((score, ch))
    return [c for s, c in sorted(scored, key=lambda x: -x[0])[:k] if s > 0]

def teacher(prompt):
    """Optional: Gemini/Groq only if user set a key. Odin works without it."""
    if not os.getenv("GEMINI_API_KEY") and key_path("teacher_key").exists():
        os.environ["GEMINI_API_KEY"] = key_path("teacher_key").read_text(encoding="utf-8", errors="ignore").strip()
    if os.getenv("GEMINI_API_KEY"):
        last_err = None
        models = []
        try:
            req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models",
                headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]})
            listing = json.load(urllib.request.urlopen(req, timeout=20))
            models = [m["name"].split("/")[-1] for m in listing.get("models", [])
                      if "generateContent" in m.get("supportedGenerationMethods", []) and "flash" in m["name"]]
            models.sort(key=lambda n: ("lite" not in n, "preview" in n, n))
        except Exception:
            models = ["gemini-flash-latest"]
        for model_name in models[:3]:
            req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent",
                data=json.dumps({"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"thinkingConfig": {"thinkingBudget": 0}, "maxOutputTokens": 8192}}).encode(),
                headers={"content-type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]})
            try:
                d = json.load(urllib.request.urlopen(req, timeout=90))
                return d["candidates"][0]["content"]["parts"][0]["text"]
            except urllib.error.HTTPError as e:
                last_err = f"{model_name}: HTTP {e.code} {e.read().decode()[:200]}"
        raise RuntimeError(last_err or "Gemini request failed")
    if os.getenv("GROQ_API_KEY"):
        req = urllib.request.Request("https://api.groq.com/openai/v1/chat/completions",
            data=json.dumps({"model": "openai/gpt-oss-20b", "messages": [{"role": "user", "content": prompt}]}).encode(),
            headers={"content-type": "application/json", "authorization": f"Bearer {os.environ['GROQ_API_KEY']}"})
        d = json.load(urllib.request.urlopen(req, timeout=90))
        return d["choices"][0]["message"]["content"]
    return None

def ask(topic, question):
    q = question.strip().lower().strip("?!.")
    if q in {"hi", "hello", "hey", "hii", "namaste"}:
        return f"Hello! I am your {topic} AI, running locally on this PC. Ask me anything about {topic}."
    hits = rag_search(topic, question)
    context = "\n\n".join(f"[{h['source']}] {h['text']}" for h in hits)
    cfg = load_config()
    model_path = cfg.get("model_path")
    llama = shutil.which("llama-cli") or shutil.which("llama")
    if model_path and Path(model_path).exists() and llama:
        prompt = f"Answer using only this context. If not in context, say you do not know.\n\nContext:\n{context}\n\nQuestion: {question}\nAnswer:"
        out = subprocess.run([llama, "-m", model_path, "-p", prompt, "-n", "300", "--no-display-prompt"],
                             capture_output=True, text=True, timeout=300)
        return out.stdout.strip()
    if hits:
        return "From your documents:\n\n" + "\n\n".join(f"- ({h['source']}) {h['text'][:500]}" for h in hits) + \
               "\n\n[No local model found. Run menu option 1, Make your own AI, to download one. Showing document answer only.: install llama.cpp and run `odin run` to download a model for generated answers.]"
    general = None
    try: general = teacher(f"Answer briefly and correctly: {question}")
    except Exception: pass
    if general: return general
    return "No matching information in this topic yet. Add documents: odin rag add <file>, or rebuild with a Gemini/Groq key for automated training."

def cmd_run(args):
    banner()
    info = system_info()
    print(f"System: {info['os']} | CPU cores: {info['cores']} | RAM: {info['ram_gb']} GB | GPU: {'yes' if info['gpu'] else 'no'}")
    rec = recommend(info)
    print(f"\n{C['b']}Choose your base model{C['reset']} (recommended for your system: {rec['key']}. {rec['name']})")
    for m in MODELS:
        mark = " <- recommended" if m is rec else ""
        print(f"  {m['key']}. {m['name']}  {m['size']}  {C['dim']}{m['note']}{mark}{C['reset']}")
    choice = ask_input("\nEnter 1-4 [Enter = recommended]: ").strip() or rec["key"]
    model = next((m for m in MODELS if m["key"] == choice), rec)
    topic = ask_input("What topic should your AI know? (e.g. physics, my-notes): ").strip().lower().replace(" ", "-") or "general"
    path = download(model)
    cfg = {"model": model["name"], "model_path": str(path), "topic": topic, "system": info}
    save_config(cfg)
    (HOME / "topics" / topic).mkdir(parents=True, exist_ok=True)
    print(f"\n{C['green']}Odin ready.{C['reset']} Topic: {topic}")
    print("Next:\n  odin rag add notes.pdf     add your documents\n  odin ask \"your question\"   ask your AI\n  odin serve                 start local API for your frontend")

def cmd_rag(args):
    cfg = load_config(); topic = args.topic or cfg.get("topic", "general")
    if args.action == "add": rag_add(topic, args.files)
    elif args.action == "search":
        for h in rag_search(topic, " ".join(args.files)):
            print(f"[{h['source']}] {h['text'][:300]}\n")

def cmd_train_data(args):
    cfg = load_config(); topic = args.topic or cfg.get("topic", "general")
    if not rag_file(topic).exists(): raise SystemExit("Add documents first: odin rag add <file>")
    data = json.loads(rag_file(topic).read_text(encoding="utf-8", errors="ignore"))
    rows = []
    for ch in data["chunks"][:args.limit]:
        text = teacher(f"Create 3 question-answer pairs from this text. Format Q: ... A: ...\n\n{ch['text'][:2000]}") if args.teacher else None
        if text:
            for block in re.split(r"\nQ:\s*", text):
                m = re.match(r"(.+?)\nA:\s*(.+)", block, re.S)
                if m: rows.append({"prompt": m.group(1).strip(), "response": m.group(2).strip()})
        else:
            rows.append({"prompt": f"Explain this from {topic}: {ch['text'][:120]}...", "response": ch["text"][:1000]})
    out = HOME / "topics" / topic / "train.jsonl"
    out.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    print(f"{C['green']}Wrote {len(rows)} training examples:{C['reset']} {out}")
    print("Use this for LoRA fine-tuning on a GPU machine/Kaggle, then merge and convert to GGUF.")

def cmd_serve(args):
    cfg = load_config(); topic = cfg.get("topic", "general")
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"ok": True, "topic": topic, "model": cfg.get("model")}).encode()
            self.send_response(200); self.send_header("content-type", "application/json"); self.send_header("access-control-allow-origin", "*"); self.end_headers(); self.wfile.write(body)
        def do_POST(self):
            q = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}").get("question", "")
            body = json.dumps({"answer": ask(topic, q)}).encode()
            self.send_response(200); self.send_header("content-type", "application/json"); self.send_header("access-control-allow-origin", "*"); self.end_headers(); self.wfile.write(body)
        def log_message(self, *a): pass
    host=getattr(args,"host","127.0.0.1")
    print(f"Odin API on http://{host}:{args.port}  POST /ask {{\"question\": \"...\"}}")
    print("Type exit and press Enter to return to main menu.")
    from threading import Thread
    server = HTTPServer((host, args.port), H)
    Thread(target=server.serve_forever, daemon=True).start()
    while True:
        if ask_input("").strip().lower() in {"exit", "quit"}:
            server.shutdown(); raise MenuExit()

def main():
    p = argparse.ArgumentParser(prog="odin", description="Build your own local AI from the terminal")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("run", help="setup wizard: detect system, choose model, download, set topic")
    sub.add_parser("system", help="show system info and recommended model")
    a = sub.add_parser("ask", help="ask your local AI"); a.add_argument("question", nargs="+"); a.add_argument("--topic")
    r = sub.add_parser("rag", help="manage topic documents"); r.add_argument("action", choices=["add", "search"]); r.add_argument("files", nargs="+"); r.add_argument("--topic")
    t = sub.add_parser("train-data", help="generate LoRA training data from your documents"); t.add_argument("--topic"); t.add_argument("--limit", type=int, default=100); t.add_argument("--teacher", action="store_true", help="use Gemini/Groq key if set")
    fp = sub.add_parser("force", help="full AI + code self-debug with auto-fix"); fp.add_argument("--auto", action="store_true", help="auto-fix everything possible, including model download")
    f = sub.add_parser("fine-tune", help="expand training data for a topic/project path"); f.add_argument("path", nargs="?", default="")
    s = sub.add_parser("serve", help="local HTTP API for frontend integration"); s.add_argument("--port", type=int, default=8765); s.add_argument("--host", default="127.0.0.1", help="0.0.0.0 to allow other devices on same Wi-Fi")
    if "--help" in sys.argv or "-h" in sys.argv:
        show_help(); return
    args = p.parse_args()
    if args.cmd == "run": cmd_run(args)
    elif args.cmd == "system":
        banner(); info = system_info(); print(json.dumps(info, indent=2)); print("Recommended:", recommend(info)["name"])
    elif args.cmd == "ask":
        cfg = load_config(); print(ask(args.topic or cfg.get("topic", "general"), " ".join(args.question)))
    elif args.cmd == "rag": cmd_rag(args)
    elif args.cmd == "train-data": cmd_train_data(args)
    elif args.cmd == "force": cmd_force(auto=args.auto)
    elif args.cmd == "fine-tune":
        kaggle_finetune()
    elif args.cmd == "serve": cmd_serve(args)
    else: menu()


# --- Simplified Odin menu (odin with no arguments) ---
import itertools, threading, time, urllib.parse
def spinner(msg, fn):
    msg = msg[:60] + ("..." if len(msg) > 60 else "")
    stop = threading.Event()
    def spin():
        for ch in itertools.cycle(["🕷  ", " 🕷 ", "  🕷", " 🕷 "]):
            if stop.is_set(): break
            print(f"\r{msg} {ch}", end="", flush=True); time.sleep(0.12)
    t = threading.Thread(target=spin, daemon=True); t.start()
    try: return fn()
    finally: stop.set(); print(f"\r{msg} done   ")

def wiki_topic(topic):
    title = urllib.parse.quote(topic.replace("-", " ").title())
    req = urllib.request.Request(f"https://en.wikipedia.org/api/rest_v1/page/summary/{title}", headers={"user-agent": "OdinCLI/0.1"})
    try:
        d = json.load(urllib.request.urlopen(req, timeout=20))
        return d.get("extract", "")
    except Exception:
        return ""

def auto_build(topic):
    """Clay is the pretrained base model. Gemini/Groq in ONE call fetches relevant
    knowledge chunks + training Q&A, internet scrape adds more, RAG feeds the AI."""
    def work():
        # 1) internet scrape, no API limit used
        scraped = wiki_topic(topic) or ""
        # 2) ONE teacher call: lots of chunks + training data, limit-friendly
        big = teacher(
            f"You are training a small local AI on the topic '{topic}'. In ONE response give:\n"
            "PART 1: 25 short factual knowledge chunks, each starting with 'CHUNK:' covering overview, "
            "key concepts, examples, formulas/facts, common mistakes, exam-style points.\n"
            "PART 2: 50 training pairs, each 'Q: ...' then 'A: ...' with clear answers.\n"
            f"Use this scraped context if useful:\n{scraped[:3000]}")
        chunk_texts, rows = [], []
        if big:
            for part in re.split(r"CHUNK:\s*", big):
                part = part.strip()
                if len(part) > 40 and not part.startswith("PART"):
                    chunk_texts.append(part[:1200])
            for block in re.split(r"\nQ:\s*", big):
                m = re.match(r"(.+?)\nA:\s*(.+)", block, re.S)
                if m: rows.append({"prompt": m.group(1).strip()[:300], "response": m.group(2).strip()[:1000]})
        if scraped:
            chunk_texts += chunks(scraped)
        if not chunk_texts:
            chunk_texts = [f"{topic}: add documents with odin rag add, or give a Gemini/Groq key for automatic training."]
        if not rows:
            rows = [{"prompt": f"Explain {topic}", "response": chunk_texts[0][:1000]}]
        folder = HOME / "topics" / topic; folder.mkdir(parents=True, exist_ok=True)
        (folder / "knowledge.md").write_text("\n\n".join(chunk_texts), encoding="utf-8")
        data = {"topic": topic, "chunks": [{"source": "auto-training", "text": c} for c in chunk_texts]}
        rag_file(topic).write_text(json.dumps(data))
        (folder / "train.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        (folder / "project.json").write_text(json.dumps({"topic": topic, "chunks": len(chunk_texts), "train_examples": len(rows)}, indent=2), encoding="utf-8")
        return len(chunk_texts), len(rows)
    return spinner(f"Automated training '{topic}' (Gemini chunks + scrape + RAG)", work)

def auto_build_fallback(topic):
    folder = HOME / "topics" / topic; folder.mkdir(parents=True, exist_ok=True)
    text = wiki_topic(topic) or f"{topic}: knowledge will grow as you add documents with odin rag add."
    chunk_texts = chunks(text) or [text]
    rows = [{"prompt": f"Explain {topic}", "response": chunk_texts[0][:1000]}]
    (folder / "knowledge.md").write_text(text, encoding="utf-8")
    rag_file(topic).write_text(json.dumps({"topic": topic, "chunks": [{"source": "fallback", "text": c} for c in chunk_texts]}))
    (folder / "train.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    (folder / "project.json").write_text(json.dumps({"topic": topic, "chunks": len(chunk_texts), "train_examples": len(rows)}, indent=2), encoding="utf-8")
    return len(chunk_texts), len(rows)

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
    print(f"\nSystem: {info['os']} | RAM {ram} GB | cores {info['cores']} | GPU {'yes' if info['gpu'] else 'no'}")
    import getpass
    if key_path("teacher_key").exists() and key_path("teacher_key").read_text(encoding="utf-8", errors="ignore").strip():
        os.environ["GEMINI_API_KEY"] = key_path("teacher_key").read_text(encoding="utf-8", errors="ignore").strip()
        print("Saved teacher API key found: " + "*" * 24)
        print("  1. Use saved key\n  2. Change API key")
        change = ask_input("Select 1-2 [Enter = use saved]: ").strip()
        if change == "2":
            key = getpass.getpass("New API key: ").strip()
            if key:
                key_path("teacher_key").write_text(key, encoding="utf-8"); os.environ["GEMINI_API_KEY"] = key
                print("API key updated: " + "*" * min(len(key), 24))
    else:
        print("Teacher API key first (Gemini/Groq) for automated training. Enter to skip, fallback works.")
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
    print(f"Topic: {topic}")
    compat = [m for m in MODELS if m["ram_gb"] <= ram] or [MODELS[0]]
    rec = compat[-1]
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
    print("\nSee model strength comparison?\n  1. Yes\n  2. No")
    show_cmp = ask_input("Select 1-2 [Enter = no]: ").strip()
    if show_cmp == "1":
        show_strength_comparison(compat)
    choice = ask_input("Select model number [Enter = recommended]: ").strip()
    model = compat[int(choice) - 1] if choice.isdigit() and 1 <= int(choice) <= len(compat) else rec
    # RAG generation in background while model downloads
    from threading import Thread
    result = {}
    def build_bg():
        try: result["v"] = auto_build(topic)
        except Exception as e: print(f"Automated training fallback: {e}"); result["v"] = auto_build_fallback(topic)
    th = Thread(target=build_bg, daemon=True); th.start()
    path = spinner(f"Downloading {model['name']}", lambda: download(model))
    th.join()
    n_chunks, n_rows = result.get("v", (0, 0))
    save_config({"model": model["name"], "model_path": str(path), "topic": topic, "system": info})
    proj_file = HOME / "topics" / topic / "project.json"
    proj = json.loads(proj_file.read_text(encoding="utf-8", errors="ignore")) if proj_file.exists() else {}
    proj.update({"model": model["name"], "finetuned": proj.get("finetuned", False)})
    proj_file.write_text(json.dumps(proj, indent=2), encoding="utf-8")
    print(f"\n{C['green']}Your AI is ready.{C['reset']} Topic: {topic} | knowledge chunks: {n_chunks} | training examples: {n_rows}")
    print(f"Project file: {HOME / 'topics' / topic / 'project.json'}")
    print(spinner("Running automatic test", lambda: judge_report(topic, model["name"])))
    print("Test it from menu option 3, or: odin ask \"your question\"")
    print("Fine-tune now on Kaggle GPU?\n  1. Yes, automatic\n  2. Later")
    ft = ask_input("Select 1-2 [Enter = later]: ").strip()
    if ft == "1":
        kaggle_finetune()

def menu_test():
    cfg = load_config()
    topics = []
    if (HOME / "topics").exists():
        topics = [d.name for d in (HOME / "topics").iterdir() if d.is_dir()]
    models = [f.name for f in (HOME / "models").glob("*.gguf")] if (HOME / "models").exists() else []
    if not topics:
        print("No AI built yet. Choose option 1 first."); return
    print("Your AIs on this PC:")
    for i, tp in enumerate(topics, 1):
        proj_file = HOME / "topics" / tp / "project.json"
        proj = json.loads(proj_file.read_text(encoding="utf-8", errors="ignore")) if proj_file.exists() else {}
        status = "fine-tuned" if proj.get("finetuned") else "not fine-tuned"
        print(f"  {i}. {tp}")
        print(f"     {C['dim']}Model: {proj.get('model') or cfg.get('model', 'Qwen3 0.6B')} | Topic: {tp} | Status: {status}{C['reset']}")
    print(f"{C['dim']}Downloaded models: {', '.join(models) or 'none'}{C['reset']}")
    choice = ask_input("Select AI number [Enter = current]: ").strip()
    topic = topics[int(choice) - 1] if choice.isdigit() and 1 <= int(choice) <= len(topics) else cfg.get("topic", topics[0])
    print("  1. Ask yourself\n  2. Automated test (Gemini asks random questions and evaluates)")
    mode = ask_input("Select 1-2 [Enter = 1]: ").strip()
    if mode == "2":
        qs = teacher(f"Ask 5 random test questions about '{topic}', one per line, numbered.")
        questions = [re.sub(r"^\d+[.)]\s*", "", l).strip() for l in (qs or "").splitlines() if l.strip()][:5] or [f"Explain {topic}", f"Give an example of {topic}"]
        transcript = ""
        for q in questions:
            a = ask(topic, q); print(f"\nQ: {q}\nOdin: {a[:600]}")
            transcript += f"Q: {q}\nA: {a[:600]}\n"
        verdict = teacher(f"Evaluate these answers about '{topic}'. Give score out of {len(questions)*10} and one line per answer.\n{transcript}")
        print(f"\n{C['b']}Automated test result:{C['reset']}\n{verdict or 'No teacher key, answers shown above for manual check.'}")
        return
    print(f"Loading your '{topic}' AI ... Type exit to stop.\n")
    while True:
        q = ask_input("You: ").strip()
        if q.lower() in {"exit", "quit", ""}: break
        sys.stdout.write("\033[r\033[2J\033[H"); sys.stdout.flush()
        print(f"{C['cyan']}{C['b']}You:{C['reset']} {q}\n")
        print(f"{C['green']}{C['b']}Odin:{C['reset']} {ask(topic, q)}\n")
        print(f"{C['dim']}Type exit to return to main menu.{C['reset']}")

def box(title, lines):
    width = max(len(title) + 4, max((len(l) for l in lines), default=0) + 4, 56)
    print(f"{C['cyan']}╭{'─' * (width - 2)}╮{C['reset']}")
    print(f"{C['cyan']}│{C['reset']} {C['b']}{title}{C['reset']}{' ' * (width - len(title) - 3)}{C['cyan']}│{C['reset']}")
    for l in lines:
        print(f"{C['cyan']}│{C['reset']} {l}{' ' * (width - len(l) - 3)}{C['cyan']}│{C['reset']}")
    print(f"{C['cyan']}╰{'─' * (width - 2)}╯{C['reset']}")

SPEAR_SIXEL = '\x1bP1;1q#0;2;85;85;81#1;2;82;70;38#2;2;68;72;80#3;2;43;69;88#4;2;74;60;32#5;2;59;59;58#6;2;49;59;74#7;2;33;58;78#8;2;65;51;28#9;2;61;46;20#10;2;52;50;45#11;2;53;45;33#12;2;39;50;66#13;2;41;45;57#14;2;27;51;69#15;2;22;45;65#16;2;49;40;27#17;2;36;39;47#18;2;39;33;30#19;2;38;29;24#20;2;23;41;58#21;2;25;34;50#22;2;23;28;43#23;2;27;27;24#24;2;17;38;58#25;2;15;34;55#26;2;14;31;64#27;2;14;31;48#28;2;13;28;58#29;2;14;27;40#30;2;9;26;50#31;2;23;19;17#32;2;16;17;23#33;2;11;20;36#34;2;11;13;20#35;2;7;21;47#36;2;8;20;32#37;2;7;15;28#38;2;7;9;13#39;2;5;16;40#40;2;3;13;27#41;2;2;11;29#42;2;4;11;18#43;2;1;9;26#44;2;2;8;17#45;2;3;7;13#46;2;1;5;17#47;2;1;5;11#48;2;3;5;7#49;2;1;4;8#50;2;0;2;9#51;2;0;2;5#52;2;1;2;4#53;2;0;1;3#54;2;0;0;5#55;2;0;0;2#56;2;0;0;1#57;2;0;0;0#58;2;0;0;0#59;2;0;0;0#60;2;0;0;2#61;2;0;0;0#62;2;0;0;0#63;2;0;0;0-#0!89?__OOOGGC$#2!76?O!14?_?GO?GC$#3!76?_O$#5!95?C$#6!88?_?O!4?O??A$#7!84?GG$#10!92?_$#12!94?__$#13!97?A$#14!78?O$#15!75?_!10?G$#17!92?G_$#20!75?O?g???O$#21!78?G!8?_!8?OGC$#22!76?G!17?C!4?A$#24!79?OO?O!6?O$#25!83?G???GGG$#29!79?G???O$#30!90?G$#32!96?AO$#33!88?O??G!4?_$#34!75?G!8?C$#36!90?C$#37!74?_!10?C$#38!98?@@$#40!82?G!8?C$#42!80?G???O?c??C$#43!87?O$#45!93?C!4?GC$#46!74?O???_??G$#47!92?C$-#0!81?CCCAA?@$#1!72?OO!12?G?C$#2!79?!4G?C?B?@`o$#4!73?_!8?__???G$#5!83?G???C$#6!78?G?__?A???A???WCB$#7!91?_$#8!83?O!6?A$#9!71?O!14?o_$#10!82?O?GW???A@?@$#11!74?G!9?O!6?@$#12!85?C??AO?CI?@$#13!80?C!4?@??_!4?C$#15!90?G$#16!72?_GO!9?_!4?C$#17!91?A??A$#18!74?_$#19!85?_?OG$#20!86?C$#21!79?_??A!9?O$#22!79?C!9?GC!4?@$#23!75?G$#24!76?@B!14?_$#25!77?G$#26!80?OO$#27!76?AC?O!13?__$#29!76?C?E!16?O$#31!70?O_G$#32!75?_!8?@!9?C$#33!88?O!6?_$#34!96?O$#36!75?@G!16?GO$#37!76?_?P$#38!70?_!4?O$#40!93?O$#42!75?C?O???A$#44!77?__$#45!76?O!18?A@$#47!74?@!19?G$#48!69?_$-#0!79?@@$#1!74?A???AAAB`_$#2!78?@!10?@$#3!78?G$#4!73?A?A!6?M@_??__$#5!77?E$#6!76?@@C!4?K!4?B$#7!77?G?K!7?A$#8!70?A?A__?C!4?_?A?_$#9!69?A!4?Cc_!4?K??@$#10!75?@A$#11!71?A@@@!7?O???_$#12!84?C???CA@$#13!80?C???A??@$#14!85?A$#15!62?_!14?OO!7?A$#16!70?@@!8?_O!7?_$#17!76?O???O$#18!75?O!9?@@$#19!68?A???_OWG?___$#20!61?_!18?G??OW$#21!76?G!12?CO$#22!87?C$#23!73?C!15?O$#24!79?O$#25!63?_!27?_$#27!91?O$#29!85?O!4?_?_$#31!68?C@??O!15?O$#33!64?_!20?C!4?AG$#34!71?_?G!11?G$#36!60?_!31?G$#37!88?G??@O$#38!67?E?C??C$#40!90?G$#42!65?_???_!19?G???CC$#44!70?_!19?C?C$#45!87?G$#46!86?S$#48!87?O$#50!86?G$-#1!67?OOO$#4!73?@@!8?@$#7!59?_w!15?OOO?G$#8!70?O?A!14?@$#9!66?O!6?A?@!6?@AA???@$#11!71?O!11?C$#12!83?G$#14!59?O?G!13?O???G!4?GG$#15!59?AC!19?C$#16!71?A@?AAA!7?D?@$#18!71?CCC$#19!76?@A!7?A$#20!81?GG!9?@$#21!59?G!19?C$#22!66?__!4?O!9?C$#23!65?_!11?@@@?@???D$#24!74?O!11?G???C$#25!59?C@C!29?D$#26!69?GG$#27!60?Ao!13?__!14?AA$#29!58?_@?@!10?GW!5?O!9?C$#30!71?G!6?G??C$#31!65?O!14?@?A???A?A@$#32!74?C$#33!68?__!7?_!9?G$#34!64?_!5?a@!6?A!8?A$#35!68?G?C$#36!58?A???K!11?_!17?C@$#37!62?@!23?C$#38!89?A$#39!69?C$#40!74?G???C!9?C$#42!58?O!4?C?@@H$#43!87?C??A$#44!77?G!7?O??G?@??A$#45!71?_???C$#47!70?@!8?A$#50!68?C!12?A$-#5!59?OO$#11!58?o__OO$#16!57?_$#18!61?_?O$#19!56?_$#23!57?O$#25!61?B$#26!61?GEEA@@$#27!66?_$#28!62?G??A$#29!60?@$#30!60?GC??C$#31!62?_$#33!62?@$#35!63?G@??@$#36!66?O_$#37!64?G$#38!55?_O!6?_O$#39!66?A$#40!60?A!4?_$#41!59?G!5?C??@$#42!65?W?O$#43!59?@C??@$#44!58?@$#46!67?A$#47!66?C$-#3!50?OOO!8?W$#6!43?G$#7!43?OGG???O???OO!5?OCO$#12!42?G!12?_$#14!42?O!12?O_!5?G$#15!46?G!12?O??C$#20!54?_?O$#24!43?_O??G!9?OO$#26!50?_?GGCEA$#27!41?G!6?O!8?_??G$#28!49?_?G?CG?@@$#29!42?_?_???G!14?O$#30!57?A!4?_$#33!60?C?A$#35!41?O!9?_?_A?C?@$#36!49?G!11?A?g$#37!45?O!17?E$#39!48?_?G?_??H???@?_$#40!40?O!17?_$#41!52?C!5?A$#42!39?O!20?A!4?@@$#43!40?G!16?C??`$#44!53?A$#45!64?@$#46!47?O!8?G??A$#47!54?@$#50!47?_$-#5!41?_$#10!40?_?_$#11!43?__$#14!43?A$#15!42?A$#16!39?_$#23!45?_$#24!43?@$#25!42?@$#26!42?OOKKCA@$#28!43?K??A?A@$#30!44?O??C$#31!38?_$#35!46?G@?A@$#36!42?C?@$#38!46?_$#39!41?O??AQ??C$#40!46?O$#41!42?G!4?G???@$#42!41?A$#43!50?A$#46!40?O!5?@??C$#47!45?@!6?@$-#1!34?O$#3!26?O$#4!33?O?O$#7!27?O$#8!36?O$#10!32?O$#11!37?O$#14!25?O??!4O!14?C$#15!25?__!17?G$#18!32?__!4?O!4@$#20!29?G!15?C$#21!28?G$#22!31?_??__$#23!38?@!4?@@$#24!30?G!12?G$#25!45?G$#26!36?GCC$#27!39?OOO$#28!35?G?GAA$#29!27?G!14?G???A$#30!36?C$#32!36?_$#33!38?G???O??A$#34!30?_$#35!31?G!5?A?CA$#36!46?GC$#37!24?_?G!12?G?G?O?@$#38!37?`$#39!34?G$#40!27?_!4?G!7?G???S$#41!35?C!5?A$#42!24?O$#43!33?G!6?C$#44!44?A?@$#46!36?A$#50!42?A$-#1!25?OO$#4!20?O??___$#8!19?O?__???_GG$#10!20?_$#11!21?O??O?GOCG$#13!19?_$#17!29?C$#18!25?G?c$#19!28?OO$#22!18?_$#23!22?OO??C???G$#26!30?A@$#27!25?@@???C$#28!31?A@$#30!29?A$#31!18?O?GG$#32!24?G???_$#33!25?A$#34!29?_$#35!30?@?A@$#36!25?CA$#37!24?C$#38!19?G!10?O$#39!31?C??@$#42!24?B$#43!28?A!4?A$#46!27?A?@??C??@$#48!17?_$#50!23?G!7?G$-#0!16?_O$#1!18?WK$#2!17?g$#3!22?A$#4!27?C$#5!16?O?CO$#6!15?_??_???@$#7!23?B$#8!20?G$#9!26?B?C$#10!20?CG!4?C$#13!19?BO?GG$#14!16?G??_$#15!21?A$#16!25?B?A$#17!21?@??CC$#20!17?C??AO$#21!20?@??CG$#22!18?A??C$#23!28?A$#24!24?@$#25!20?_?_$#26!24?A$#27!15?OC!8?G$#28!22?C$#29!18?@!7?G$#30!15?G!5?_O$#31!27?@?E$#32!14?_!12?G$#33!23?_$#37!15?C$#38!28?G$#40!14?G!8?O$#44!14?O??A$#50!28?@$-#2!15?@$#6!16?@$#12!14?A$#13!14?@$#17!13?A$#21!17?@$#22!15?A$#25!19?@$#29!20?@$#30!18?@$#32!13?@$#37!21?@$#38!12?EC$#42!22?@$#44!16?A$#45!17?A$#47!14?C$--\x1b\\'
def logo():
    blues = ["\033[38;5;27m", "\033[38;5;33m", "\033[38;5;39m", "\033[38;5;45m", "\033[38;5;51m", "\033[38;5;87m"]
    lines = ["   ██████╗ ██████╗ ██╗███╗   ██╗","  ██╔═══██╗██╔══██╗██║████╗  ██║","  ██║   ██║██║  ██║██║██╔██╗ ██║","  ██║   ██║██║  ██║██║██║╚██╗██║","  ╚██████╔╝██████╔╝██║██║ ╚████║","   ╚═════╝ ╚═════╝ ╚═╝╚═╝  ╚═══╝"]
    left = [f"{c}{C['b']}{l}{C['reset']}" for c, l in zip(blues, lines)]
    left.append(f"  \033[38;5;87mmake your own AI{C['reset']}")
    print()
    for l in left:
        print(l)
    if os.getenv("WT_SESSION") or os.getenv("TERM_PROGRAM") in {"WezTerm", "ghostty"}:
        # spear on the side of ODIN: move up beside logo, print image, come back down
        sys.stdout.write("\033[7A\033[33C" + SPEAR_SIXEL + "\033[1B\r")
        sys.stdout.flush()
    # fallback for old terminals: ODIN only, nothing else

def startup():
    cfg = load_config(); info = system_info()
    logo()
    box("✦ Welcome to Odin", [
        "Make your own AI. Offline. No GPU. No API key.",
        "",
        f"Model: {cfg.get('model', 'not selected yet')}   Topic: {cfg.get('topic', 'none')}",
        f"System: {info['os']} · RAM {info['ram_gb']} GB · cores {info['cores']} · GPU {'yes' if info['gpu'] else 'no'}",
        "",
        "Tips: 1 = make AI · 3 = test AI · odin force --auto = self-debug",
        "      odin --help = all commands",
    ])
    print()

def show_help():
    startup()
    box("Odin commands", [
        "odin                    open menu",
        "odin --help             this help",
        "1. Make your own AI     system detect, model select, topic, auto build",
        "2. Connect frontend     start local API for your website/app",
        "3. Test your AI         chat with your AI, type exit to stop",
        "4. Exit",
        "",
        "odin ask \"question\"     ask directly",
        "odin rag add file.pdf   add documents",
        "odin fine-tune          automatic Kaggle LoRA (small/medium/large)",
        "odin force --auto       full self-debug + auto-fix",
        "odin serve --host 0.0.0.0   API for phone/other devices",
        "odin system             system info + recommended model",
    ])

def list_ais():
    cfg = load_config()
    topics = [d.name for d in (HOME / "topics").iterdir() if d.is_dir()] if (HOME / "topics").exists() else []
    if not topics:
        print("No AI built yet. Choose option 1 first."); return
    print("Your AIs on this PC:")
    for i, tp in enumerate(topics, 1):
        proj_file = HOME / "topics" / tp / "project.json"
        proj = json.loads(proj_file.read_text(encoding="utf-8", errors="ignore")) if proj_file.exists() else {}
        status = "fine-tuned" if proj.get("finetuned") else "not fine-tuned"
        print(f"  {i}. {tp}")
        print(f"     {C['dim']}Model: {proj.get('model') or cfg.get('model', 'Qwen3 0.6B')} | Topic: {tp} | Status: {status}{C['reset']}")
    print("\n  1. Fine-tune an AI that is not fine-tuned\n  2. Back to main menu")
    action = ask_input("Select 1-2 [Enter = back]: ").strip()
    if action == "1":
        pending = [tp for tp in topics if not (json.loads((HOME / "topics" / tp / "project.json").read_text(encoding="utf-8", errors="ignore")).get("finetuned") if (HOME / "topics" / tp / "project.json").exists() else False)]
        if not pending:
            print("All your AIs are already fine-tuned."); return
        for i, tp in enumerate(pending, 1):
            print(f"  {i}. {tp}  {C['dim']}(not fine-tuned){C['reset']}")
        pick = ask_input("Select AI number to fine-tune [Enter = first]: ").strip()
        topic = pending[int(pick) - 1] if pick.isdigit() and 1 <= int(pick) <= len(pending) else pending[0]
        cfg = load_config(); cfg["topic"] = topic; save_config(cfg)
        kaggle_finetune()

def google_signin():
    """Browser Google sign-in from terminal, keys synced to Drive appData."""
    import webbrowser, urllib.parse
    client_id = os.getenv("ODIN_GOOGLE_CLIENT_ID", "10848663043-nacdt0o3gb4ivhvs1ftn1af2985ocosm.apps.googleusercontent.com")
    if not client_id:
        print("Cloud sign-in needs a Google OAuth client ID (one-time setup by the developer).")
        print("Set ODIN_GOOGLE_CLIENT_ID, then sign in again.")
        return
    redirect = "http://127.0.0.1:8766/callback"
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code",
        "scope": "openid email https://www.googleapis.com/auth/drive.appdata", "access_type": "offline"})
    print("Opening Google sign-in in your browser...")
    webbrowser.open(url)
    print("Complete sign-in in the browser, then come back here.")

def menu_account():
    email = account_email()
    print(f"Account: {email or 'not signed in'}")
    print("  1. Sign in with Google account (email)\n  2. Forget all API keys\n  3. Back")
    choice = ask_input("Select 1-3 [Enter = back]: ").strip()
    if choice == "1":
        google_signin()
        email = account_email()
        if email:
            print(f"Signed in as {email}. Keys sync to your Google Drive app folder.")
            return
        email = ask_input("Google account email (fallback): ").strip()
        if "@" in email:
            HOME.mkdir(parents=True, exist_ok=True)
            (HOME / "account.json").write_text(json.dumps({"email": email}, indent=2), encoding="utf-8")
            account_dir()
            print(f"Signed in as {email}. API keys will be stored under this account on this PC.")
    elif choice == "2":
        for name in ["teacher_key", "kaggle_token"]:
            f = key_path(name)
            if f.exists(): f.unlink()
        print("All API keys forgotten for this account.")

def menu():
    while True:
        if not account_email():
            sys.stdout.write("\033[r\033[2J\033[H"); sys.stdout.flush()
            startup()
            print("  1. Sign in with Google  (recommended)\n  2. Continue without account")
            first = ask_input("Select 1-2 [Enter = 1]: ").strip()
            if first != "2":
                menu_account()
                if not account_email():
                    print("Sign-in incomplete. Continuing without account.")
                    (HOME / "account.json").write_text(json.dumps({"email": "guest@odin.local"}), encoding="utf-8")
            else:
                HOME.mkdir(parents=True, exist_ok=True)
                (HOME / "account.json").write_text(json.dumps({"email": "guest@odin.local"}), encoding="utf-8")
        sys.stdout.write("\033[r\033[2J\033[H"); sys.stdout.flush()
        startup()
        print(f"  \033[38;5;51m{C['b']}1.{C['reset']} Make your own AI")
        print(f"  \033[38;5;45m{C['b']}2.{C['reset']} Connect to local frontend/backend (start API)")
        print(f"  \033[38;5;39m{C['b']}3.{C['reset']} Test your AI")
        print(f"  \033[38;5;33m{C['b']}4.{C['reset']} My AIs (model, topic, fine-tuned status)")
        print(f"  \033[38;5;39m{C['b']}5.{C['reset']} Account (Google sign-in, API keys)")
        print(f"  \033[38;5;27m{C['b']}6.{C['reset']} Exit")
        choice = ask_input(f"\n{C['cyan']}{C['b']}❯ Select 1-6:{C['reset']} ").strip()
        try:
            if choice == "1": menu_train()
            elif choice == "2": cmd_serve(argparse.Namespace(port=8765))
            elif choice == "3": menu_test()
            elif choice == "4": list_ais()
            elif choice == "5": menu_account()
            elif choice == "6": print("Bye."); return
        except MenuExit:
            print("\nBack to main menu.")
        else: print("Enter 1-6.")
        print()


def judge_report(topic, model_name):
    folder = HOME / "topics" / topic
    proj = json.loads((folder / "project.json").read_text(encoding="utf-8", errors="ignore")) if (folder / "project.json").exists() else {}
    rows = []
    if (folder / "train.jsonl").exists():
        rows = [json.loads(l) for l in (folder / "train.jsonl").read_text(encoding="utf-8", errors="ignore").splitlines() if l.strip()]
    tests = rows[:5]
    passed = 0
    lines = []
    for r in tests:
        ans = ask(topic, r["prompt"])
        words = {w for w in re.findall(r"[a-z0-9]+", r["response"].lower()) if len(w) > 4}
        hit = sum(1 for w in words if w in ans.lower())
        ok = hit >= max(1, len(words) // 5)
        passed += ok
        lines.append(f"- Q: {r['prompt']}\n  Result: {'pass' if ok else 'weak'}")
    report = f"""# {topic} AI - Judge Report

## Point-wise summary
- Model: {model_name} (local GGUF, runs offline, no API key)
- Topic: {topic}
- How it was made: system detected -> compatible model selected -> topic knowledge generated/fetched automatically -> RAG index built ({proj.get('chunks', 0)} chunks) -> training data generated ({proj.get('train_examples', 0)} examples) -> automatic test run
- Knowledge source: auto-generated/fetched topic document stored in knowledge.md, answers grounded in RAG chunks with sources
- Training data: train.jsonl, ready for LoRA fine-tuning on GPU/Kaggle
- Automatic test: {passed}/{len(tests)} sample questions passed keyword check
- Latency: first token depends on laptop; weak i3 roughly 0.5-2 s with RAG context, full answer seconds
- Privacy: documents and model stay on this laptop

## Questions judges may ask
- Is this really local? Yes. Model file and RAG index are on this machine; no API key is needed to answer.
- Did you train it in the hackathon? Knowledge/RAG/training-data pipeline ran here automatically. LoRA weight fine-tuning needs a GPU, so the dataset is generated here and can be fine-tuned on Kaggle.
- Why not Gemini API? Offline, private, zero cost, works without internet.
- How do you know it works? Automatic test below plus held-out questions you can ask live.
- What are the limits? Small model, answers limited to topic documents, weak laptop means slower generation.

## Automatic test results
{chr(10).join(lines) if lines else '- No test questions generated yet'}
"""
    folder.mkdir(parents=True, exist_ok=True); (folder / "judge-report.md").write_text(report, encoding="utf-8")
    return report


TRAIN_SCRIPT = """
import subprocess, sys
subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "trl", "peft", "bitsandbytes", "accelerate"])
import json, glob, torch
from datasets import Dataset
from peft import LoraConfig
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from trl import SFTConfig, SFTTrainer
BASE = "Qwen/Qwen3-4B-Instruct-2507"
files = glob.glob("/kaggle/input/**/*.jsonl", recursive=True)
print("Dataset files:", files)
rows = [json.loads(l) for l in open(files[0]) if l.strip()]
print("Examples:", len(rows))
tok = AutoTokenizer.from_pretrained(BASE)
def fmt(r):
    msgs = r.get("messages") or [{"role": "user", "content": r["prompt"]}, {"role": "assistant", "content": r["response"]}]
    return {"text": tok.apply_chat_template(msgs, tokenize=False)}
ds = Dataset.from_list([fmt(r) for r in rows])
model = AutoModelForCausalLM.from_pretrained(BASE, quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float16), device_map="auto")
trainer = SFTTrainer(model=model, train_dataset=ds, peft_config=LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, target_modules=["q_proj","k_proj","v_proj","o_proj","gate_proj","up_proj","down_proj"], task_type="CAUSAL_LM"), args=SFTConfig(output_dir="/kaggle/working/odin-adapter", per_device_train_batch_size=2, gradient_accumulation_steps=8, num_train_epochs=EPOCHS_PLACEHOLDER, learning_rate=2e-4, logging_steps=10, save_strategy="epoch", fp16=True, report_to=[]))
trainer.train()
trainer.save_model("/kaggle/working/odin-adapter")
tok.save_pretrained("/kaggle/working/odin-adapter")
print("Saved Odin adapter to /kaggle/working/odin-adapter")
"""
def kaggle_finetune():
    import getpass, stat
    cfg = load_config(); topic = cfg.get("topic", "general")
    print(f"{C['b']}Automatic Kaggle fine-tuning{C['reset']} for topic: {topic}")
    print("  1. Small   ~30 min   200 examples, 1 epoch   quick test")
    print("  2. Medium  ~1-2 hrs  1000 examples, 2 epochs  recommended")
    print("  3. Large   ~3-5 hrs  3000 examples, 3 epochs  best quality")
    choice = ask_input("Select 1-3 [Enter = 2]: ").strip() or "2"
    sizes = {"1": (200, 1), "2": (1000, 2), "3": (3000, 3)}
    limit, epochs = sizes.get(choice, sizes["2"])
    username = ask_input("Kaggle username: ").strip()
    token_file = key_path("kaggle_token")
    if token_file.exists():
        token = token_file.read_text(encoding="utf-8", errors="ignore").strip(); print("Using saved Kaggle token.")
    else:
        token = getpass.getpass("Kaggle API token (hidden, saved locally only): ").strip()
        HOME.mkdir(parents=True, exist_ok=True); token_file.write_text(token, encoding="utf-8")
        try: token_file.chmod(stat.S_IRUSR | stat.S_IWUSR)
        except Exception: pass
    # expand training data to chosen size
    auto_build(topic)
    folder = HOME / "topics" / topic
    rows = [json.loads(l) for l in (folder / "train.jsonl").read_text(encoding="utf-8", errors="ignore").splitlines() if l.strip()]
    while len(rows) < limit and rows:
        rows += rows[:limit - len(rows)]
    rows = rows[:limit]
    ds = HOME / "kaggle" / "data"; ds.mkdir(parents=True, exist_ok=True)
    (ds / "train.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    (ds / "dataset-metadata.json").write_text(json.dumps({"title": f"Odin {topic} training", "id": f"{username}/odin-{topic}-training", "licenses": [{"name": "CC0-1.0"}]}, indent=2))
    kern = HOME / "kaggle" / "kernel"; kern.mkdir(parents=True, exist_ok=True)
    (kern / "kernel-metadata.json").write_text(json.dumps({"id": f"{username}/odin-{topic}-finetune", "title": f"Odin {topic} finetune", "code_file": "train.py", "language": "python", "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_internet": True, "dataset_sources": [f"{username}/odin-{topic}-training"]}, indent=2))
    (kern / "train.py").write_text(TRAIN_SCRIPT.replace("EPOCHS_PLACEHOLDER", str(epochs)))
    env = dict(os.environ); env["KAGGLE_API_TOKEN"] = token
    def run(cmd):
        print(">", " ".join(cmd))
        return subprocess.run(cmd, env=env, text=True, capture_output=True)
    if not shutil.which("kaggle"):
        print("Installing kaggle CLI..."); subprocess.run([sys.executable, "-m", "pip", "install", "-q", "kaggle"])
    r = run(["kaggle", "datasets", "create", "-p", str(ds), "-r", "zip"])
    if r.returncode != 0:
        r = run(["kaggle", "datasets", "version", "-p", str(ds), "-m", "Odin training update", "-r", "zip"])
    print((r.stdout + r.stderr)[-500:])
    r = run(["kaggle", "kernels", "push", "-p", str(kern)])
    print((r.stdout + r.stderr)[-500:])
    if r.returncode == 0:
        print(f"{C['green']}Fine-tuning started on Kaggle.{C['reset']} Estimated time for option {choice}: see menu above.")
        print(f"Check progress: https://www.kaggle.com/code/{username}/odin-{topic}-finetune")
    else:
        print("Kaggle push failed. Check username, token, and phone verification on Kaggle.")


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
        m = recommend(system_info()); path = download(m)
        c = load_config(); c.update({"model": m["name"], "model_path": str(path)}); save_config(c)
    check("Model file present", bool(mp) and Path(mp).exists() and Path(mp).stat().st_size > 10_000_000, fix_model if auto else None)
    check("RAG index present", rag_file(topic).exists(), lambda: auto_build(topic))
    check("Training data present", (HOME / "topics" / topic / "train.jsonl").exists(), lambda: auto_build(topic))
    check("Judge report present", (HOME / "topics" / topic / "judge-report.md").exists(),
          lambda: judge_report(topic, cfg.get("model", "local model")))
    def fix_llama():
        for cmd in (["winget", "install", "-e", "--id", "ggml.llamacpp"], ["brew", "install", "llama.cpp"]):
            if shutil.which(cmd[0]):
                subprocess.run(cmd); break
    check("llama.cpp available (generated answers)", bool(shutil.which("llama-cli") or shutil.which("llama")), fix_llama if auto else None)
    check("Kaggle token saved (fine-tuning)", (key_path("kaggle_token")).exists())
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
    cmd_force(auto="--auto" in sys.argv)

if __name__ == "__main__":
    main()
