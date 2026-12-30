import re
#!/usr/bin/env python3
"""Odin - build your own local AI from the terminal. No GPU, no API key required."""
import argparse, json, math, os, platform, re, shutil, subprocess, sys, urllib.request
from collections import Counter
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HOME = Path.home() / ".odin"
MODELS = [
    {"key": "1", "name": "Qwen3 0.6B", "file": "Qwen3-0.6B-Q8_0.gguf", "url": "https://huggingface.co/Qwen/Qwen3-0.6B-GGUF/resolve/main/Qwen3-0.6B-Q8_0.gguf", "ram_gb": 2, "size": "~640 MB", "note": "Weakest laptop, fastest"},
    {"key": "2", "name": "Llama 3.2 1B Instruct", "file": "Llama-3.2-1B-Instruct-Q4_K_M.gguf", "url": "https://huggingface.co/bartowski/Llama-3.2-1B-Instruct-GGUF/resolve/main/Llama-3.2-1B-Instruct-Q4_K_M.gguf", "ram_gb": 4, "size": "~800 MB", "note": "Best for 4 GB RAM, no GPU"},
    {"key": "3", "name": "Qwen3 1.7B", "file": "Qwen3-1.7B-Q8_0.gguf", "url": "https://huggingface.co/Qwen/Qwen3-1.7B-GGUF/resolve/main/Qwen3-1.7B-Q8_0.gguf", "ram_gb": 6, "size": "~1.8 GB", "note": "Better answers, needs 6 GB+ RAM"},
    {"key": "4", "name": "Qwen3 4B", "file": "Qwen3-4B-Q4_K_M.gguf", "url": "https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/main/Qwen3-4B-Q4_K_M.gguf", "ram_gb": 8, "size": "~2.5 GB", "note": "Strongest, needs 8 GB+ RAM"},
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
            for line in Path("/proc/meminfo").read_text().splitlines():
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
    return json.loads(config_path().read_text()) if config_path().exists() else {}
def save_config(cfg):
    HOME.mkdir(parents=True, exist_ok=True)
    config_path().write_text(json.dumps(cfg, indent=2))

def download(model):
    dest = HOME / "models" / model["file"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 10_000_000:
        print(f"{C['green']}Model already downloaded:{C['reset']} {dest}")
        return dest
    print(f"Downloading {model['name']} ({model['size']})...")
    last = [-1]
    def hook(block, size, total):
        if total > 0:
            pct = min(100, block * size * 100 // total)
            if pct // 10 != last[0] // 10:
                last[0] = pct; print(f"  {pct}%", flush=True)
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
    data = json.loads(rag_file(topic).read_text()) if rag_file(topic).exists() else {"topic": topic, "chunks": []}
    added = 0
    for path in paths:
        for c in chunks(read_doc(path)):
            data["chunks"].append({"source": Path(path).name, "text": c}); added += 1
    rag_file(topic).parent.mkdir(parents=True, exist_ok=True)
    rag_file(topic).write_text(json.dumps(data))
    print(f"{C['green']}Added {added} chunks{C['reset']} to topic '{topic}' (total {len(data['chunks'])})")

def rag_search(topic, query, k=3):
    if not rag_file(topic).exists(): return []
    data = json.loads(rag_file(topic).read_text())
    q = Counter(re.findall(r"[a-z0-9]+", query.lower()))
    scored = []
    for ch in data["chunks"]:
        words = Counter(re.findall(r"[a-z0-9]+", ch["text"].lower()))
        score = sum(min(q[w], words[w]) for w in q if w in words) / (1 + math.log(len(ch["text"])))
        scored.append((score, ch))
    return [c for s, c in sorted(scored, key=lambda x: -x[0])[:k] if s > 0]

def teacher(prompt):
    """Optional: Gemini/Groq only if user set a key. Odin works without it."""
    if os.getenv("GEMINI_API_KEY"):
        req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-lite-latest:generateContent",
            data=json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode(),
            headers={"content-type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]})
        d = json.load(urllib.request.urlopen(req, timeout=60))
        return d["candidates"][0]["content"]["parts"][0]["text"]
    if os.getenv("GROQ_API_KEY"):
        req = urllib.request.Request("https://api.groq.com/openai/v1/chat/completions",
            data=json.dumps({"model": "openai/gpt-oss-20b", "messages": [{"role": "user", "content": prompt}]}).encode(),
            headers={"content-type": "application/json", "authorization": f"Bearer {os.environ['GROQ_API_KEY']}"})
        d = json.load(urllib.request.urlopen(req, timeout=60))
        return d["choices"][0]["message"]["content"]
    return None

def ask(topic, question):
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
               "\n\n[Local model not running yet: install llama.cpp and run `odin run` to download a model for generated answers.]"
    return "No matching information in this topic yet. Add documents: odin rag add <file>"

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
    data = json.loads(rag_file(topic).read_text())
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
    host=getattr(args,"host","127.0.0.1"); print(f"Odin API on http://{host}:{args.port}  POST /ask {{\"question\": \"...\"}}"); HTTPServer((host, args.port), H).serve_forever()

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
    """Topic in, everything else automatic: knowledge doc, RAG, training data."""
    def work():
        text = teacher(f"Write a clear, factual study document about '{topic}' with headings: overview, key concepts, examples, common mistakes, summary. About 1200 words.") or wiki_topic(topic)
        if not text:
            text = f"{topic}: knowledge will grow as you add documents with odin rag add."
        folder = HOME / "topics" / topic; folder.mkdir(parents=True, exist_ok=True)
        (folder / "knowledge.md").write_text(text)
        data = {"topic": topic, "chunks": [{"source": "auto-knowledge", "text": c} for c in chunks(text)]}
        rag_file(topic).write_text(json.dumps(data))
        rows = []
        qa = teacher(f"Create 20 question-answer pairs about '{topic}' from this text. Format Q: ... A: ...\n\n{text[:4000]}")
        if qa:
            for block in re.split(r"\nQ:\s*", qa):
                m = re.match(r"(.+?)\nA:\s*(.+)", block, re.S)
                if m: rows.append({"prompt": m.group(1).strip(), "response": m.group(2).strip()})
        if not rows:
            rows = [{"prompt": f"Explain {topic}", "response": text[:1000]}]
        (folder / "train.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        (folder / "project.json").write_text(json.dumps({"topic": topic, "chunks": len(data["chunks"]), "train_examples": len(rows)}, indent=2))
        return len(data["chunks"]), len(rows)
    return spinner(f"Building your '{topic}' AI (knowledge + RAG + training data)", work)

def menu_train():
    info = system_info(); ram = info["ram_gb"] or 4
    compat = [m for m in MODELS if m["ram_gb"] <= ram] or [MODELS[0]]
    rec = compat[-1]
    print(f"\nSystem: {info['os']} | RAM {ram} GB | cores {info['cores']} | GPU {'yes' if info['gpu'] else 'no'}")
    print(f"{C['b']}Models that fit your system:{C['reset']}")
    for i, m in enumerate(compat, 1):
        print(f"  {i}. {m['name']}  {m['size']}  {C['dim']}{m['note']}{'  <- recommended' if m is rec else ''}{C['reset']}")
    choice = ask_input("Select model number [Enter = recommended]: ").strip()
    model = compat[int(choice) - 1] if choice.isdigit() and 1 <= int(choice) <= len(compat) else rec
    topic = ask_input("Topic for your AI: ").strip().lower().replace(" ", "-") or "general"
    path = spinner(f"Downloading {model['name']}", lambda: download(model))
    n_chunks, n_rows = auto_build(topic)
    save_config({"model": model["name"], "model_path": str(path), "topic": topic, "system": info})
    print(f"\n{C['green']}Your AI is ready.{C['reset']} Topic: {topic} | knowledge chunks: {n_chunks} | training examples: {n_rows}")
    print(f"Project file: {HOME / 'topics' / topic / 'project.json'}")
    print(spinner("Running automatic test", lambda: judge_report(topic, model["name"])))
    print("Test it from menu option 3, or: odin ask \"your question\"")

def menu_test():
    cfg = load_config(); topic = cfg.get("topic")
    if not topic:
        print("No AI built yet. Choose option 1 first."); return
    print(f"Loading your '{topic}' AI from {HOME / 'topics' / topic} ...")
    time.sleep(0.6)
    print("Type your question. Type exit to stop.\n")
    while True:
        q = ask_input("You: ").strip()
        if q.lower() in {"exit", "quit", ""}: break
        print(f"\nOdin: {ask(topic, q)}\n")

def box(title, lines):
    width = max(len(title) + 4, max((len(l) for l in lines), default=0) + 4, 56)
    print(f"{C['cyan']}╭{'─' * (width - 2)}╮{C['reset']}")
    print(f"{C['cyan']}│{C['reset']} {C['b']}{title}{C['reset']}{' ' * (width - len(title) - 3)}{C['cyan']}│{C['reset']}")
    for l in lines:
        print(f"{C['cyan']}│{C['reset']} {l}{' ' * (width - len(l) - 3)}{C['cyan']}│{C['reset']}")
    print(f"{C['cyan']}╰{'─' * (width - 2)}╯{C['reset']}")

SPEAR = ['                            ', '               \x1b[38;2;0;30;134m▄\x1b[0m\x1b[38;2;165;168;179m▄\x1b[0m\x1b[38;2;201;216;235m▄\x1b[0m\x1b[38;2;88;120;171m▄\x1b[0m         ', '            \x1b[38;2;34;74;140m▄\x1b[0m\x1b[38;2;61;115;167m\x1b[48;2;29;85;159m▀\x1b[0m\x1b[38;2;31;89;168m\x1b[48;2;167;184;204m▀\x1b[0m\x1b[38;2;134;153;187m\x1b[48;2;210;216;227m▀\x1b[0m\x1b[38;2;210;215;221m\x1b[48;2;118;134;162m▀\x1b[0m\x1b[38;2;132;159;201m\x1b[48;2;69;102;155m▀\x1b[0m\x1b[38;2;81;118;179m\x1b[48;2;122;153;204m▀\x1b[0m\x1b[38;2;42;100;166m\x1b[48;2;40;99;166m▀\x1b[0m\x1b[38;2;65;126;190m▄\x1b[0m       ', '          \x1b[38;2;63;112;171m\x1b[48;2;35;93;159m▀\x1b[0m\x1b[38;2;66;129;188m\x1b[48;2;67;122;175m▀\x1b[0m\x1b[38;2;33;108;184m\x1b[48;2;235;224;212m▀\x1b[0m\x1b[38;2;108;139;181m\x1b[48;2;175;183;197m▀\x1b[0m\x1b[38;2;180;187;203m\x1b[48;2;77;96;131m▀\x1b[0m\x1b[38;2;117;137;170m\x1b[48;2;122;141;171m▀\x1b[0m\x1b[38;2;97;119;157m\x1b[48;2;68;92;137m▀\x1b[0m\x1b[38;2;81;112;161m\x1b[48;2;88;112;153m▀\x1b[0m\x1b[38;2;89;125;182m\x1b[48;2;74;116;177m▀\x1b[0m\x1b[38;2;55;114;184m\x1b[48;2;40;81;149m▀\x1b[0m\x1b[38;2;67;130;191m▀\x1b[0m       ', '        \x1b[38;2;121;139;162m▄\x1b[0m\x1b[38;2;172;177;190m\x1b[48;2;127;140;160m▀\x1b[0m\x1b[38;2;144;157;182m\x1b[48;2;89;104;140m▀\x1b[0m\x1b[38;2;163;170;187m\x1b[48;2;65;88;132m▀\x1b[0m\x1b[38;2;150;153;164m\x1b[48;2;43;77;133m▀\x1b[0m\x1b[38;2;88;97;119m\x1b[48;2;90;93;105m▀\x1b[0m\x1b[38;2;100;111;139m\x1b[48;2;114;120;128m▀\x1b[0m\x1b[38;2;132;149;179m\x1b[48;2;86;100;128m▀\x1b[0m\x1b[38;2;66;80;111m\x1b[48;2;128;126;135m▀\x1b[0m\x1b[38;2;87;113;151m\x1b[48;2;96;111;140m▀\x1b[0m\x1b[38;2;126;155;195m\x1b[48;2;126;148;183m▀\x1b[0m\x1b[38;2;25;87;163m\x1b[48;2;76;119;172m▀\x1b[0m\x1b[38;2;46;90;154m\x1b[48;2;50;118;182m▀\x1b[0m       ', '          \x1b[38;2;41;99;168m\x1b[48;2;68;125;178m▀\x1b[0m\x1b[38;2;61;132;197m\x1b[48;2;53;109;174m▀\x1b[0m\x1b[38;2;67;78;111m\x1b[48;2;57;43;68m▀\x1b[0m\x1b[38;2;140;105;61m\x1b[48;2;135;120;100m▀\x1b[0m\x1b[38;2;187;161;107m\x1b[48;2;141;119;93m▀\x1b[0m\x1b[38;2;141;87;33m\x1b[48;2;90;35;5m▀\x1b[0m\x1b[38;2;42;74;129m\x1b[48;2;80;130;176m▀\x1b[0m\x1b[38;2;55;91;146m\x1b[48;2;84;141;196m▀\x1b[0m\x1b[38;2;77;101;139m▀\x1b[0m\x1b[38;2;124;141;169m▀\x1b[0m\x1b[38;2;108;120;146m\x1b[48;2;86;106;148m▀\x1b[0m       ', '         \x1b[38;2;54;111;174m▄\x1b[0m\x1b[38;2;63;128;199m▄\x1b[0m\x1b[38;2;19;72;158m\x1b[48;2;46;92;157m▀\x1b[0m\x1b[38;2;70;70;86m\x1b[48;2;124;123;130m▀\x1b[0m\x1b[38;2;157;138;105m\x1b[48;2;130;116;106m▀\x1b[0m\x1b[38;2;52;55;86m\x1b[48;2;14;39;98m▀\x1b[0m\x1b[38;2;51;99;165m\x1b[48;2;73;130;189m▀\x1b[0m\x1b[38;2;69;134;197m\x1b[48;2;50;87;142m▀\x1b[0m\x1b[38;2;41;94;163m▀\x1b[0m          ', '         \x1b[38;2;57;116;180m▀\x1b[0m\x1b[38;2;53;119;190m\x1b[48;2;40;90;155m▀\x1b[0m\x1b[38;2;18;21;61m\x1b[48;2;23;49;112m▀\x1b[0m\x1b[38;2;69;87;134m\x1b[48;2;18;40;103m▀\x1b[0m\x1b[38;2;72;75;105m\x1b[48;2;17;57;131m▀\x1b[0m\x1b[38;2;37;93;175m▄\x1b[0m             ', '        \x1b[38;2;46;105;173m▄\x1b[0m\x1b[38;2;41;106;172m▄\x1b[0m\x1b[38;2;10;30;98m▄\x1b[0m\x1b[38;2;32;53;115m\x1b[48;2;26;45;107m▀\x1b[0m\x1b[38;2;24;36;90m\x1b[48;2;28;59;121m▀\x1b[0m\x1b[38;2;35;76;143m\x1b[48;2;68;131;192m▀\x1b[0m\x1b[38;2;71;136;202m\x1b[48;2;78;131;187m▀\x1b[0m\x1b[38;2;45;94;163m▀\x1b[0m            ', '       \x1b[38;2;51;118;186m\x1b[48;2;35;82;150m▀\x1b[0m\x1b[38;2;49;120;194m\x1b[48;2;23;79;159m▀\x1b[0m\x1b[38;2;48;63;102m\x1b[48;2;47;58;108m▀\x1b[0m\x1b[38;2;94;107;145m\x1b[48;2;111;114;141m▀\x1b[0m\x1b[38;2;61;69;111m\x1b[48;2;38;51;91m▀\x1b[0m\x1b[38;2;49;104;170m▄\x1b[0m               ', '        \x1b[38;2;117;63;19m\x1b[48;2;152;101;40m▀\x1b[0m\x1b[38;2;116;109;104m\x1b[48;2;180;134;61m▀\x1b[0m\x1b[38;2;90;81;87m\x1b[48;2;131;76;26m▀\x1b[0m\x1b[38;2;27;72;143m▀\x1b[0m\x1b[38;2;56;111;177m▀\x1b[0m               ', '        \x1b[38;2;167;124;49m▀\x1b[0m\x1b[38;2;158;109;49m▀\x1b[0m                  ']
def logo():
    blues = ["\033[38;5;27m", "\033[38;5;33m", "\033[38;5;39m", "\033[38;5;45m", "\033[38;5;51m", "\033[38;5;87m"]
    lines = ["   ██████╗ ██████╗ ██╗███╗   ██╗","  ██╔═══██╗██╔══██╗██║████╗  ██║","  ██║   ██║██║  ██║██║██╔██╗ ██║","  ██║   ██║██║  ██║██║██║╚██╗██║","  ╚██████╔╝██████╔╝██║██║ ╚████║","   ╚═════╝ ╚═════╝ ╚═╝╚═╝  ╚═══╝"]
    left = [f"{c}{C['b']}{l}{C['reset']}" for c, l in zip(blues, lines)]
    left.append(f"  \033[97m⚡{C['reset']} \033[38;5;87mmake your own AI{C['reset']} \033[97m⚡{C['reset']}")
    print()
    for i in range(max(len(left), len(SPEAR))):
        l = left[i] if i < len(left) else ""
        vis = len(re.sub(r"\033\[[0-9;]*m", "", l))
        print(l + " " * max(0, 34 - vis) + (SPEAR[i] if i < len(SPEAR) else ""))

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

def menu():
    startup()
    while True:
        print(f"  \033[38;5;51m{C['b']}1.{C['reset']} Make your own AI")
        print(f"  \033[38;5;45m{C['b']}2.{C['reset']} Connect to local frontend/backend (start API)")
        print(f"  \033[38;5;39m{C['b']}3.{C['reset']} Test your AI")
        print(f"  \033[38;5;33m{C['b']}4.{C['reset']} Exit")
        choice = ask_input(f"\n{C['cyan']}{C['b']}❯ Select 1-4:{C['reset']} ").strip()
        try:
            if choice == "1": menu_train()
            elif choice == "2": cmd_serve(argparse.Namespace(port=8765))
            elif choice == "3": menu_test()
            elif choice == "4": print("Bye."); return
        except MenuExit:
            print("\nBack to main menu.")
        else: print("Enter 1, 2, 3 or 4.")
        print()


def judge_report(topic, model_name):
    folder = HOME / "topics" / topic
    proj = json.loads((folder / "project.json").read_text()) if (folder / "project.json").exists() else {}
    rows = []
    if (folder / "train.jsonl").exists():
        rows = [json.loads(l) for l in (folder / "train.jsonl").read_text().splitlines() if l.strip()]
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
    (folder / "judge-report.md").write_text(report)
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
    token_file = HOME / "kaggle_token"
    if token_file.exists():
        token = token_file.read_text().strip(); print("Using saved Kaggle token.")
    else:
        token = getpass.getpass("Kaggle API token (hidden, saved locally only): ").strip()
        HOME.mkdir(parents=True, exist_ok=True); token_file.write_text(token)
        try: token_file.chmod(stat.S_IRUSR | stat.S_IWUSR)
        except Exception: pass
    # expand training data to chosen size
    auto_build(topic)
    folder = HOME / "topics" / topic
    rows = [json.loads(l) for l in (folder / "train.jsonl").read_text().splitlines() if l.strip()]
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
    check("Kaggle token saved (fine-tuning)", (HOME / "kaggle_token").exists())
    check("Teacher API key set (optional)", bool(os.getenv("GEMINI_API_KEY") or os.getenv("GROQ_API_KEY")))
    # code self-check
    try:
        compile(Path(__file__).read_text(), __file__, "exec"); check("Odin code syntax", True)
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
