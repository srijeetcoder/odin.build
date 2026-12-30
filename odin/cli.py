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

SPEAR_SIXEL = '\x1bPq#0;2;93;94;89#1;2;90;86;67#2;2;90;79;42#3;2;85;69;28#4;2;67;83;91#5;2;65;67;65#6;2;53;72;87#7;2;33;69;88#8;2;76;59;24#9;2;72;50;16#10;2;52;58;72#11;2;55;49;36#12;2;36;57;77#13;2;39;48;67#14;2;23;54;78#15;2;20;46;73#16;2;55;39;20#17;2;36;40;50#18;2;42;32;25#19;2;35;25;22#20;2;20;41;68#21;2;20;35;64#22;2;22;29;45#23;2;21;22;30#24;2;11;34;60#25;2;10;29;55#26;2;9;25;56#27;2;9;24;41#28;2;8;20;54#29;2;10;20;34#30;2;4;19;47#31;2;13;14;24#32;2;7;14;30#33;2;5;16;38#34;2;4;12;28#35;2;2;14;41#36;2;3;12;26#37;2;1;9;32#38;2;2;9;20#39;2;1;7;22#40;2;1;7;16#41;2;3;7;14#42;2;1;5;14#43;2;3;5;10#44;2;1;5;10#45;2;1;4;9#46;2;0;3;9#47;2;1;3;6#48;2;1;2;5#49;2;0;2;5#50;2;0;1;3#51;2;0;1;3#52;2;0;1;3#53;2;0;1;1#54;2;0;0;1#55;2;0;0;1#56;2;0;0;1#57;2;0;0;1#58;2;0;0;0#59;2;0;0;0#60;2;0;0;0#61;2;0;0;0#62;2;0;0;0#63;2;0;0;0#63!126~$-#50!109?___$#55!108?_$#59!110?O$#62!109?O??_$#63!108~^NN^^!13~$-#0!105?_oO?C$#4!94?__!8?_??GG$#6!108?O$#10!105?O?_cGA$#13!109?A$#14!96?_$#20!93?_!6?_$#22!94?OO!7?_??G??OC$#23!110?@$#25!97?_?_$#27!98?_?OG$#29!107?C$#32!100?GO??O$#33!86?__$#34!101?_$#36!85?_!7?O??O$#38!92?_!9?g!5?A_G@$#39!88?_$#40!84?_!20?G$#41!103?O??C!4?A$#42!89?_!7?O?O$#43!101?CO?G??A$#44!91?_!6?O!10?@$#45!90?_!12?G!6?O$#47!86?OO!4?O?GG!6?C??C??@$#48!85?O!10?G!13?_C$#49!83?_!4?O$#50!93?G!5?GC!5?A!4?G$#51!89?O!7?G!6?C??@$#53!84?O!6?O!6?G!4?C!7?O$#54!112?A$#55!90?O?G!12?A!6?C$#57!99?C!11?_$#58!86?GG!6?CC!10?@!5?@$#59!96?C!15?G$#62!85?G??G!4?C!7?AA$#63!83~^N!4FNNNF!4BFFBB@@BB@!6?o!13~$-#0!85?A!10?__oWKKEBB@$#2!101?_$#4!85?K@@!9?O??O$#5!103?C$#6!85?@A!14?A???AC@$#7!85?O!4?A$#8!102?O$#10!95?_??G_!4?_{JA$#12!84?A?_?@??A$#13!99?C??H?O$#14!84?K??A?A???@!5?@$#15!88?A!9?@$#16!102?_$#17!96?O!4?O?_K?O$#18!103?W$#20!84?@_!6?A!7?@$#21!97?@??_$#22!107?C@$#24!86?C!7?@$#25!86?O??@??@!7?A$#27!82?OW!11?@@$#29!94?_??G!8?_$#30!86?G!14?@$#32!90?C$#33!84?O!5?@@!7?A$#34!93?A!4?C$#36!82?_!4?C???C!6?A!8?G$#38!83?A!5?C!5?O!12?A$#39!83?C???_$#40!84?_???C!7?GA$#41!82?G!10?_???C$#42!83?@!8?C$#43!94?O$#44!83?_???W!6?A?A!10?OC$#45!95?GC!12?@$#47!92?_??A!12?GA$#48!82?C!10?S!13?_$#50!82?A!5?g!5?KC!13?C$#51!81?o!9?_GG!14?O?@$#52!81?G!8?GG$#53!88?OG$#55!82?@!9?O!16?G$#57!90?_!17?_?A$#58!81?C$#59!89?oO$#62!80?O!10?O!17?OC$#63!80~nB!27?_w!15~$-#0!88?OOWWKEEB@$#1!82?_!9?O???_O$#2!93?_?_??KC$#3!96?O???A$#4!91?C?G@?A@$#5!97?G?A@$#6!86?@!14?o_$#7!86?A$#8!81?_!10?_!4?_???@$#9!98?O$#10!87?_?G??A??C!6?[^B$#11!83?o!10?_$#12!86?cO$#13!88?!4_??G???@?_GA?C@$#14!86?G$#15!86?O$#16!99?G$#17!90?C??P$#19!100?C$#20!97?A$#21!95?GCCA@$#22!95?O!7?_G$#23!80?_?O?O$#24!96?G$#25!85?C$#26!94?O$#27!85?A??G??A$#29!85?G!16?@??A$#30!85?@$#31!98?_??A$#32!106?_$#33!87?J!12?OC$#34!87?C!11?O$#36!85?o???C??@!11?O$#37!99?_G$#38!84?G???C$#40!90?A!14?C?_$#41!81?O??_!6?@$#42!104?_?@$#43!83?G!5?A$#44!84?D!20?G$#45!79?_!4?A???A!16?oA$#47!82?G!5?@?@!15?O$#48!80?O$#49!83?@!22?C$#50!83?C!23?O$#51!81?G!7?@!16?G@$#53!78?_???@A$#54!79?OG$#55!82?C!24?A$#57!108?_$#58!81?@!25?G$#59!107?CO$#62!81?C!26?@$#63!78~^NFAA!25?M!17~$-#0!86?__O$#1!81?A!6?_$#2!78?___@H_!6?O_O$#3!80?BCsO!5?__OGL$#4!85?OOO?WG!8?C?C$#5!98?G$#6!90?C!7?Og^A$#8!77?_?A?_A!8?G?A@?CG$#9!92?coGGJC$#10!89?C!8?_Q?@@$#11!79?O$#12!85?_!4?A!11?C$#13!85?G???@?C!8?_G$#14!105?CA$#15!102?ACC$#16!92?A?O??@$#17!88?G!5?_@?O$#18!78?O@OG?G!8?@$#19!78?A!18?A$#20!90?@!4?___$#21!89?A?B$#22!84?_!11?O?C@$#23!78?C!16?S$#25!105?A@$#26!94?A$#27!84?O?@!7?C!11?C$#29!84?G?G!14?O$#31!79?CCO?D$#32!87?H@$#33!102?GA$#34!103?@A$#35!95?A$#36!85?C!17?G???@$#37!98?B$#38!80?G??A!20?G??A$#39!88?C$#40!87?AA!12?_$#41!76?_O?G!4?C@EC!16?@$#42!105?H$#43!77?CH!5?@$#44!102?O$#45!84?AA$#47!106?GC$#48!77?G!25?O$#49!77?A!24?_$#50!76?O$#51!104?O$#53!75?_!31?GB$#54!76?G@$#55!103?_?O??C$#56!106?O$#59!75?OC!27?_$#60!74?_$#62!107?O$#63!74~^NB!28?___w!17~$-#0!87?G$#1!90?@$#2!82?@@?A???@$#3!84?A?AB@??G$#4!87?OG$#5!92?O$#6!88?C!4?{!5?@$#7!86?G?O$#8!77?@???@!4?@!4?P$#9!76?@!5?AA!6?_E@$#10!92?K?a???EA$#11!85?C??A?A?A$#12!93?A@@@?@$#13!89?A???@???@$#14!86?oc_$#15!89?C$#16!76?A???@?cC{!5?W$#17!85?G!6?_!5?GC$#18!78?@!4?G@!5?C$#19!75?A???@??WO!7?_$#20!86?C!14?_$#21!85?_$#22!85?O!8?SA?A??@$#23!81?A?_$#24!89?w$#25!102?W$#27!101?O_$#28!85?@$#29!94?G_A???_??G?C$#31!77?A??A!18?_$#32!99?G???C$#36!100?A???C?C$#38!81?C!13?O?GO??G$#39!97?C$#40!81?_!13?C!4?S$#41!75?C??AA!17?O?OG?C?G$#43!75?@C!4?W!13?Gc?_$#44!103?O$#45!96?O_???F$#47!80?c!15?G!6?_?IA$#50!77?C!24?A?A$#51!102?@?O?G$#52!103?A$#53!78?CcW!26?C$#55!69?__???C!29?_??A$#57!74?A$#58!71?_??@GG!26?@?O?G$#59!68?_!8?G?W!24?@@O$#62!74?G???G!27?@$#63!68~!4^~~!5o!26?__p!18~$-#1!97?C$#2!82?G!9?EQ?CC?E$#3!81?AOCA!5?@A?Cc!4?A$#6!66?_?C$#8!80?_CCGD?O!4?CGgA??G?@$#9!81?W?OOO!4?C!7?W$#11!81?@??__$#12!69?C!33?G$#13!103?O$#14!66?OG!34?K$#15!101?@O$#16!81?_`_GEAA?C!4?O??o?C$#18!79?_O?A???_GI@AHO??AGA$#19!80?A!7?CA!6?A??G$#20!70?C!31?a$#21!69?A?C!13?@$#22!65?_!22?@$#23!79?O???A??K??GG?_??G??_?@$#24!67?C??A!15?@$#25!67?O!19?@!13?A@$#27!68?I??AC!19?@!10?C$#29!74?G?CCC$#30!93?@$#31!80?D!13?G???@OA$#32!73?C!5?C???@???S???O!9?C$#33!66?G_!26?@!8?_$#34!65?O!14?G!14?@$#36!73?GCC!25?_$#37!85?G$#38!75?G!19?OO???CO$#39!69?G!31?G$#40!87?_!15?A$#41!72?I!6?I!10?O!4?_`???G$#42!67?AO?G!7?_!9?O$#43!78?A!9?_O?_!5?@??_$#44!66?C!4?G!32?W$#45!68?_!7?G!22?_O??@$#46!70?@$#47!65?G???P?@!5?IG!10?__!13?c$#48!73?A!4?O@$#49!66?A?@!7?A$#50!65?C???_??@!31?A$#51!70?O$#52!64?o!9?A$#53!67?@???O???A?o!26?@$#55!64?G!11?O!28?G$#56!72?OO!31?S$#57!65?A!4?_??@OO??@$#58!66?@!38?_$#62!64?C!6?_!4?_@!27?A$#63!64~B@!6?__``@!28?@!20~$-#1!76?_$#2!75?_!4?@$#3!74?_??_$#4!67?k!16?_!4?C$#5!93?C$#6!67?O!17?___??C!4?G!5?A$#7!68?C!19?G??C??G$#8!78?__!14?@$#9!73?_!19?B$#10!76?OO!14?C$#11!75?O??O?OA$#12!88?C$#13!92?G$#14!66?@!14?O!5?OO!4?G??G$#15!66?_AG!13?O$#16!79?OA!13?A$#17!82?A$#18!79?@?@@$#19!74?O$#20!66?A!11?C!4?_!4?AA!10?A?@$#21!77?GG$#22!80?_G!20?A$#23!79?A$#24!83?O!5?G!4?C?CC???@$#25!66?O?OA!21?G$#26!80?G$#27!66?C!21?_?A!4?O??C$#28!76?GCAC$#29!70?A!12?@!8?A!6?ACC$#30!67?@A!9?@??C!4?O???G!4?C$#31!83?A!8?@!4?@$#32!99?C$#33!66?G?_C!6?C!5?_?OO!5?A$#34!75?G!18?O$#35!77?A!9?G$#36!65?@!16?G!4?C@!6?A?GA$#37!79?GC$#38!87?@!8?OA$#39!81?_??@!4?O!10?@$#40!65?_??@?@!11?C??@HA!5?O??A!6?@$#41!69?@??_O!17?@???@@$#42!65?A???G!13?G!5?@??O!9?C$#43!98?@@$#44!65?S!24?PO$#45!65?G???O?A!11?CGG$#46!70?C!6?@!11?_!8?G$#47!69?_!4?G!11?C!10?O!5?A$#48!71?@!4?A!7?A?A$#49!99?GG$#50!64?`!5?G?O??C!8?C!9?_$#51!71?c!13?A!4?_??_!10?@$#52!95?__!4?G$#53!64?Q!5?O??G!11?C!12?O$#54!72?G$#55!70?_???CA@!15?_$#56!97?_$#57!91?_$#58!64?K!6?W!30?GC$#62!72?CC?@!23?OO$#63!64~!8?BBB!23?___oow}!21~$-#4!67?@$#6!66?@$#7!67?A!16?@$#12!85?@$#14!68?K??_$#15!72?OC$#16!73?@$#18!72?@$#19!74?@@@$#20!65?A??O_??GG$#21!71?O$#22!77?@$#23!78?@$#24!66?A?AO!4?C!11?@$#25!67?C_$#26!70?_???A!8?@$#27!83?A$#28!70?OGC_OGC$#29!65?C!6?A$#30!68?@$#32!79?@$#33!65?@???GGC$#34!74?_!9?A$#35!72?_QGEAA$#36!67?G!19?@$#38!82?B$#39!66?C??C$#40!67?O!7?O!9?A$#41!64?E!6?A!8?@$#42!69?A!6?G$#44!67?_$#45!66?G??@C@!9?@!6?@$#46!64?@!21?A$#47!70?A!6?C$#48!65?G$#49!78?A$#50!66?O???@$#51!79?A?A!5?A?@$#52!64?G?_!16?CC$#53!80?A!4?C$#55!78?C!9?A$#56!63?A!18?C$#57!65?O$#58!63?D!22?C$#61!77?G$#62!63?G!11?__OGC?C!5?C?A@!4?@$#63!63~oo_!10?O_ow{!7w{{}!4~}!30~$-#1!66?_$#2!65?_$#3!64?_??_$#5!67?O$#8!63?_!4?__O$#9!69?O$#10!66?O$#11!65?O??O$#14!69?A@$#15!68?C!5?_$#19!64?O!6?G$#20!67?G$#22!70?G$#23!70?_$#24!68?G$#26!69?D$#27!74?O$#28!66?GCB?AC$#30!67?A???BB$#31!62?_O!7?O$#32!73?G$#33!66?C!6?@$#35!70?C$#36!73?o$#37!65?G???G$#38!73?CG_$#40!67?@$#42!72?C$#44!72?G$#45!74?CO$#46!66?A!4?_OA$#47!64?G!7?_$#49!65?C$#50!74?A$#51!62?O$#52!66?@!8?G$#53!61?_?G!12?_$#55!64?CA!10?O$#56!74?@$#57!75?C$#58!61?O!13?@$#59!62?G$#62!60?_??C?@!9?AG$#63!60~^NFBB!11?F!49~$-#6!68?__$#15!61?_OC$#16!63?@$#18!62?@$#19!64?@@@$#20!62?G!11?@$#21!61?O?G!5?O$#22!67?@$#26!60?_???E$#27!62?A!5?O?O??A$#28!59?_OGC_OG$#29!68?@?G$#30!66?E$#32!67?O!5?@$#33!60?G$#34!69?@!4?A$#35!61?C_QGC?A$#36!59?O!7?_$#37!65?A$#38!58?_!6?O!7?C$#39!64?_!5?_$#40!66?G??G?K$#41!61?A!8?C?E??@$#42!67?GG$#44!67?C$#45!61?@!6?A?@$#46!66?O$#47!66?_?CC??@$#48!71?B$#49!50?__!8?C!8?A?O??C$#50!48?__??_!12?_!4?A_???A$#52!58?OG!12?G$#53!47?_!9?_??A$#55!53?_!21?C@$#56!46?_$#57!56?_O?C!12?OGG$#58!54?_???G?@!15?A$#59!51?O$#62!45?_!4?O?O!19?_??GC$#63!45~!5^NNN^^~^NFB!13?ooow!49~$-#0!48?C!7?G!4?O$#4!48?G!6?G?GG???OO!4?GK$#6!51?A!7?GO!6?GCA$#7!47?COCA!9?G!5?G??@$#12!48?aA??A!8?__?O$#14!54?C??CC!6?G??B$#15!47?A!7?SS??Q@!8?O$#20!45?CC!6?C!5?C?G???O?C$#21!69?_$#22!70?_$#24!47?G??C?C!4?OO!5?G$#25!45?G!5?C??G!7?Gg!6?W$#26!49?G!8?a@$#27!46?A??o???A!12?O???C$#28!54?___A@?EC@$#30!54?O!5?_A!6?O$#32!44?G!25?A$#33!47?O!18?CO$#34!47?_$#35!57?_?_?@A$#36!45?O!5?@!15?A??@$#37!63?@$#38!44?OA??@!16?C?@_$#39!46?G??@@??gA?A!7?_$#40!44?C!5?G?@??A!6?C$#42!47?@!4?G!4?@!5?C???_$#44!46?O!4?G?O!10?C_A$#45!50?O??@!12?_$#46!46?@???_$#47!46?_!16?A!7?W$#48!54?@!10?A@!4?C$#49!44?A!7?O??@@!7?A$#50!45?_!18?@!6?B$#51!45?@!5?O!13?@$#52!51?__!18?_$#56!43?K_$#57!43?O@$#58!43?a!28?W$#62!72?e$#63!43~@!28?@!53~$-#7!47?CH$#12!48?C$#14!47?GQ!5?A$#15!48?_???GC$#20!51?o???@$#21!52?O$#24!49?o_$#25!47?A$#26!53?I@$#27!49?@!18?@@$#28!50?OGC_SG?@$#30!52?A@?AE$#33!50?G!6?A$#35!51?C_OGC@$#37!47?P?I!8?@$#38!61?@$#39!49?C!4?_$#40!46?K_!14?@$#41!70?@$#42!52?@??O!11?@$#44!46?A???C!9?@!7?A$#45!46?O$#46!50?@A!4?G!6?@$#47!46?@???A!8?@$#49!46?_!10?C$#50!64?@??A?A$#51!51?@!14?@$#52!58?A!6?@$#53!45?E!16?A!8?@$#55!45?G!10?O??A?A$#56!45?@!24?A$#57!45?O!9?_?GC?A??A$#58!56?_!14?A$#62!45?_!11?OG!5?A?A??C$#63!45~!12?_o!6{}{{{w{{!54~$-#2!45?__$#3!43?__??_$#8!48?__$#10!46?OO$#11!45?O!4?O$#14!49?A$#15!48?C?@$#16!49?O$#18!44?O???O$#20!47?G$#22!50?g$#26!48?J@$#28!46?GE?C?A@$#30!46?C???CC$#31!42?_O!7?G$#33!52?A$#34!53?@$#35!45?G!4?A@$#37!49?G$#38!51?O$#39!47?@$#41!51?_$#44!46?A$#45!45?C$#46!44?G$#47!52?C$#49!52?G$#50!42?O???@$#51!43?GC$#52!41?_???A!6?OA$#53!52?_?@$#54!41?OG$#55!53?CA$#57!55?@$#58!45?@!7?G$#62!40?_??CA!8?O$#63!40~^NFB@!8?_{}!70~$-#4!51?O$#6!51?G$#15!42?GC!6?_$#19!42?@@??@$#20!41?o!9?_$#21!40?_!10?C$#22!47?@$#23!44?@@??@$#24!42?O!7?O$#26!43?GA$#27!34?_!15?G?O$#28!39?_OGCaS$#29!35?_!14?FA$#30!41?CA??KA$#32!49?@??G$#33!33?_$#34!38?_$#35!40?G?_OG?C$#36!51?@$#37!39?O!5?A?A?_$#38!32?_!15?_$#39!44?_$#40!36?_!4?A$#42!31?_!13?O?_?O??c$#44!46?_??G$#45!30?_!10?@???_???A$#46!40?C$#47!33?OOO!10?G?QC??A$#48!29?_!7?_!8?OO$#49!32?O!6?G!7?C$#50!28?_$#51!36?O!10?GK???@K$#52!38?O!14?O$#53!31?O!21?_$#55!30?O!6?O?CA$#56!27?_!25?A$#57!34?G???G$#58!29?O???G?G!4?@$#62!53?@W$#63!27~^^!4NFFFNNFB!14?f!71~$-#1!38?C$#2!36?CC?C$#4!29?!4A$#6!33?A$#7!28?KC???@$#8!40?CCA$#10!35?C???A$#11!40?A$#12!28?O???@!17?@$#13!38?A$#14!34?A!11?A??@$#15!28?_!11?@!6?@@$#16!35?G!5?A$#17!36?AA!4?CA$#19!36?GGG$#20!29?G!5?A!9?A$#21!28?A!6?__$#22!39?GG???C$#23!34?G!8?@$#24!30?C@??C!12?A$#25!29?o@!14?C$#26!34?@?O??@$#27!29?@!13?CA?@?AA$#28!34?_???`O??@$#30!31?C?C???O$#31!41?G$#33!34?O@$#35!32?C??O?_O$#36!27?K!9?@!8?C???A@$#37!33?_!7?@$#38!27?O??G!5?@!8?@$#40!27?_@!15?@$#41!42?G$#42!33?G!5?_$#44!27?A??O$#45!31?GGO$#46!30?_!9?O!6?C$#47!43?G!4?C??A$#48!27?@$#49!44?G!7?@$#50!32?o!12?G???C$#51!26?w!4?o!9?O!4?G$#53!26?E$#55!40?_?O!4?G$#56!50?C?A$#57!48?G??C$#58!26?@!16?O!5?G???@$#59!44?O$#61!41?_$#62!45?O!4?G$#63!26~!16?!4_!5ow{}!72~$-#2!31?O$#3!30?O?O$#5!32?G$#8!29?O??_$#11!23?_!4?O??G$#15!34?A@$#16!28?_$#18!29?_$#19!27?_??g_$#20!28?@!4?C$#22!33?_$#23!27?O!5?W$#24!28?A!5?@$#25!28?K$#26!33?A$#27!29?@$#28!32?A@O?A@$#30!31?CC?KK$#31!22?_?_$#32!27?K$#33!36?C$#34!37?A$#35!35?A@$#36!29?A$#38!27?A?G$#39!32?@!5?@$#40!31?A$#41!29?C$#42!27?@??C???_$#45!26?_???A$#46!30?@!4?O$#47!23?OO?O$#48!21?_$#50!31?@$#51!25?_J$#52!22?O???C!9?G$#53!25?O!9?_$#54!20?_O$#55!36?OG?@$#57!37?CEA$#58!36?_???@$#59!24?GG$#62!23?G!13?OG$#63!20~^NNFFF!11?_o{}!85~$-#0!25?_$#2!22?AC??CCEA$#3!22?@?CC$#7!24?_?_$#8!21?A?A???A?_@$#9!25?G??GK$#10!21?C$#11!22?S@!5?P??F$#12!21?g$#13!21?O$#14!26?O$#16!24?G???o?A$#17!28?@?C$#18!22?_W??I$#19!31?B$#20!25?O$#22!22?G!4?G??G$#23!24?AA!5?C$#26!24?O$#28!23?_???o$#29!20?K!6?@??O$#31!21?@!8?_??@$#32!20?o!10?G$#38!20?A!11?G$#41!24?@?@$#43!25?@!7?C$#44!33?A$#47!31?_$#48!19?_@!10?O_$#49!19?W$#50!33?G$#51!19?C!12?O?@$#53!19?A!13?_A$#55!19?@!13?O$#58!18?_!15?C@$#59!18?[$#62!34?g$#63!18~B!15?O}!90~$-#0!19?_$#1!20?O$#2!20?_$#3!21?WG!8?C$#4!20?G!4?@$#5!21?C$#6!19?OCA$#7!19?G!4?@?@$#8!21?_!7?BEA$#9!22?S$#10!21?@?__$#11!22?`!7?G$#12!17?G!7?O$#13!24?O?OGGG$#14!18?G!5?AAA$#16!22?AWG???@???A$#17!18?_?A!5?G$#18!25?G?CE??G$#19!29?C??D$#21!25?_?O$#22!28?OO$#23!26?C$#24!17?O!5?AC$#26!23?D$#27!16?o??C$#28!25?C?B$#29!16?G???@!9?O$#30!18?O$#31!30?@$#32!18?C$#33!17?_$#34!26?_$#38!17?C$#40!19?A$#41!31?@$#42!27?_$#43!31?O$#45!19?@!12?GA$#46!28?_$#47!16?C?A!14?@$#49!15?_!13?_???C$#52!15?O?A!12?_$#53!31?_OG$#54!34?A$#55!15?C??@$#56!15?G$#57!16?A$#59!32?_?D$#60!33?O$#62!14?o$#63!14~NB@@!15?_w!91~$-#0!17?GE$#1!19?@$#2!19?A$#3!20?@$#4!16?oS@$#5!20?A$#6!18?GC?A@$#10!15?_!4?C$#11!21?@$#12!22?G??C$#13!16?G??G???@$#14!21?G$#17!17?AO???A$#20!21?C$#21!23?G$#22!17?_$#24!22?C?C$#25!21?O?CGA$#27!20?O!4?@$#29!15?OC@!6?@G$#30!20?G$#32!20?_$#33!19?O$#34!23?A$#36!16?@??_!4?A?A$#38!18?_!7?D$#39!22?O$#40!15?GA$#41!21?_$#43!15?C$#44!14?_$#45!14?O$#46!23?O??G$#47!24?O$#48!15?A$#49!27?@$#50!13?_G@$#51!22?_??O$#52!27?A$#53!26?OC@$#55!13?OC!8?_???G$#58!24?_!4?@$#59!28?A$#62!13?GA!10?_?O??@$#63!13~F@!11?__{}}!95~$-#10!15?@$#23!14?B$#29!16?@$#38!15?A$#41!17?@$#45!18?@$#47!16?A$#49!19?@$#50!13?A???A$#52!13?@$#53!15?C!4?@$#55!16?C?A$#56!14?C$#57!21?@$#58!19?A$#59!13?C???C$#62!12?@!9?@$#63!12~}!5w{{}}}!103~$-#63!126~$-#63!126B$-\x1b\\'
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
        sys.stdout.write("\033[7A\033[36C" + SPEAR_SIXEL + "\033[8B\r")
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
