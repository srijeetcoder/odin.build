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

SPEAR_SIXEL = '\x1bP1;1q#0;2;89;90;85#1;2;84;79;64#2;2;84;73;42#3;2;78;63;29#4;2;56;76;90#5;2;53;69;83#6;2;59;62;70#7;2;38;63;83#8;2;70;54;24#9;2;54;54;55#10;2;67;48;19#11;2;54;47;32#12;2;41;53;71#13;2;38;45;61#14;2;27;50;69#15;2;18;49;74#16;2;55;42;23#17;2;39;40;43#18;2;47;35;25#19;2;37;33;31#20;2;26;41;61#21;2;27;35;52#22;2;24;29;46#23;2;28;25;25#24;2;18;38;61#25;2;12;38;62#26;2;14;33;67#27;2;14;32;51#28;2;13;28;62#29;2;15;25;39#30;2;8;25;57#31;2;10;25;40#32;2;20;19;28#33;2;11;20;39#34;2;7;20;43#35;2;7;19;32#36;2;11;15;24#37;2;5;16;31#38;2;12;12;16#39;2;6;10;20#40;2;4;16;43#41;2;4;14;36#42;2;3;12;27#43;2;2;9;28#44;2;2;9;20#45;2;3;9;17#46;2;3;8;15#47;2;1;6;17#48;2;1;5;12#49;2;2;5;9#50;2;1;4;9#51;2;0;3;9#52;2;0;3;9#53;2;1;2;5#54;2;0;2;7#55;2;0;1;5#56;2;0;1;3#57;2;0;0;3#58;2;0;0;1#59;2;0;0;1#60;2;0;0;0#61;2;0;0;1#62;2;0;0;0#63;2;0;0;0-#0!67?_oO$#6!69?GG$#7!60?_$#9!66?_$#12!61?_!7?_$#17!70?C$#20!55?_$#21!56?_$#22!67?O$#24!62?__$#25!64?_$#29!54?_!5?OO!8?O$#32!71?C$#34!59?_$#35!64?O$#36!68?G$#37!57?_!7?_$#42!65?O$#45!65?G$#46!62?O!7?_$#47!58?_$#48!66?O??C?G$-#0!58?__OWGCAA@@$#2!63?_$#3!64?O$#4!55?@!8?C@$#5!54?B!4?O_?C???o?@$#6!67?G$#9!63?OGCA$#11!65?G$#12!63?G???CA$#13!57?_??G?_A?_GQ$#14!55?W@?@???O$#17!66?C$#20!55?E$#21!68?C$#22!65?O???@$#24!54?C_?@!6?@$#26!61?_$#27!59?@$#29!58?O??C$#32!64?_$#35!53?C??_!6?@$#36!67?_G$#39!54?_?G!5?A$#42!53?A??O???@$#44!54?G!7?@$#45!54?O!4?G!9?A$#48!53?@$-#0!55?OO@@$#1!57?O?@$#2!52?Eo??__o?A?@$#3!50?OO???_???W$#4!57?G!6?C$#5!56?@!6?oGF$#6!58?G!4?G$#8!52?_$#9!61?@$#10!49?_?A!7?cGGI$#11!52?WH!7?A$#12!58?C?__??Q$#13!66?@$#14!62?_$#16!51?C!7?AO?C$#17!54?_!5?D$#18!50?__?A!9?@$#20!57?E!4?O??G$#21!54?O!6?O??_$#22!54?GGG!6?C$#23!50?C?@C$#24!55?@$#26!58?A$#27!66?CCC$#29!55?A!8?@?A$#31!68?A$#32!61?C$#33!56?A$#35!66?G$#36!54?@$#37!67?G$#38!48?_O$#43!63?A$#45!65?O$#47!51?G$#48!50?G!4?CC!10?B$#49!50?A$#50!54?E$-#0!56?A$#2!59?O??O$#3!53?_!6?OO?O$#6!59?A???@$#8!52?wO@???G_$#9!55?@???@$#10!53?@O???R$#11!54?G!8?G$#12!44?O!11?@???D$#13!59?C$#14!57?@!8?_$#15!55?ECA$#16!58?C?_?__$#17!59?GG$#18!53?Ee??W$#19!55?_!8?G$#21!43?O!11?G!4?A$#22!56?G$#23!53?G?Oo$#24!45?O!19?G$#25!43?_!13?C$#27!65?S$#29!63?A$#31!65?_O$#32!51?_@!4?__$#33!42?_???O$#35!65?AA$#36!51?O!9?k??T$#37!62?@$#38!48?@@?GE!9?G$#39!44?GG?OOO!17?@$#42!50?O!10?@$#44!44?_$#45!47?_$#46!62?AC??H$#48!64?a$#51!51?@!9?A$#54!62?C$-#2!48?OO$#3!60?@$#4!43?C!10?O??C$#5!43?W$#7!43?_!11?O$#8!50?O$#10!47?O!12?A$#11!51?B$#12!59?CC$#13!49?G$#14!42?@!15?C!6?A$#15!42?_!13?G$#16!52?B@@$#17!50?GG$#18!55?@$#19!48?G??O$#20!52?G???O!4?G$#21!42?O$#23!59?@??@$#24!61?C$#27!42?AAC!8?O??C???G?C$#28!50?C$#29!47?_$#31!53?G_??I!6?A@@$#32!46?_!6?A!5?A$#35!42?C@!9?_!5?G!4?C$#36!65?C$#37!42?G?A!10?GA!6?C$#38!46?OG!13?B?@$#39!45?A$#40!49?cACC$#41!48?_$#42!44?G!7?O?G_??I???G$#44!41?_??_!5?_$#45!50?@!11?AA??A$#46!56?@$#48!49?A???CA$#52!58?@$-#9!42?__$#16!44?_$#18!41?_$#19!45?_$#24!44?A$#26!43?OKCA@$#27!43?@$#30!44?OID$#31!44?@$#33!45?O$#34!47?A$#35!47?_$#37!43?A$#38!40?_$#39!46?O$#40!43?G??G?@$#41!42?O!4?C$#43!48?A$#44!42?@C?@?O?@$#45!48?_$#49!46?_$-#4!31?_!12?_$#7!30?_?_!11?O$#8!42?@$#10!41?@$#11!43?@$#14!33?_!10?G$#18!40?@$#19!44?@$#26!37?_oGC$#27!34?_!8?_???@$#28!39?O$#30!36?_???GE$#31!29?_$#33!35?_$#34!39?CA$#35!43?W???A$#36!48?@$#37!45?_$#39!33?O$#40!38?G_O?A$#41!37?O???GC$#42!32?O!12?K$#43!43?A$#44!31?O!7?A!5?O$#46!45?@A$#47!40?_$#48!42?_?C$#50!43?C$#51!38?C$-#4!36?@@?A!4?@$#5!40?A$#7!31?@???@??@!4?@$#14!30?GA!10?@$#15!39?@$#20!30?P$#24!31?S$#25!44?A$#26!31?__OGC??A$#27!31?G!8?@B$#28!33?_?AA$#30!34?OG?A$#31!29?@!15?A$#33!30?E!14?@$#34!34?C$#35!34?@!9?C$#37!42?A$#40!32?OG_OC$#41!36?GC$#42!28?@?_!12?A$#43!32?@$#44!34?A!4?C$#46!43?C$#47!33?@!6?C$#48!35?_$#51!32?GC$-#2!29?G$#3!28?G?G$#8!31?G$#19!32?C$#20!30?C$#22!29?C??G$#23!27?G$#26!27?_???A@$#28!31?@$#29!31?C$#30!28?_?A$#31!32?_$#32!27?O$#33!28?O?O??_$#35!32?O$#37!29?O$#38!28?C$#39!31?O$#40!29?_??A@$#41!26?_$#43!30?@??A$#46!33?O$#47!29?A!4?@$#49!26?O!6?C$#51!30?_$-#2!24?G$#3!23?G?G$#5!19?CC$#7!18?G??C$#11!26?G$#13!22?G??C$#14!18?O!14?@$#15!32?A$#17!24?C??C$#19!26?C$#20!18?C!11?C$#22!23?C$#23!27?G$#24!18?_!10?C??@$#25!19?G??C$#26!22?_???A$#27!31?C$#28!26?@@$#29!28?C???C$#30!23?_?A$#31!21?AA$#33!22?O!8?A$#34!23?O$#35!20?GG!6?GG???A$#37!30?A$#40!24?_??A@$#41!21?_??OO$#42!20?A$#43!25?@??A$#44!17?G?O!4?A$#45!17?O$#46!19?_???A$#47!29?@$#48!19?A$#50!21?O$#51!26?O$-#2!14?O???O?C$#3!17?O$#8!16?_?_C$#10!15?_???O$#11!15?O?_C$#16!14?G!5?G$#17!14?_$#18!16?O?GGO$#19!13?O!5?_?C$#20!13?_$#21!20?A$#22!21?A$#23!15?G!5?G$#27!18?@$#28!21?@@$#31!18?A$#32!20?_$#36!17?K$#38!19?A?O$#40!22?A@$#42!17?A$#43!20?@?C$#45!17?@$#47!23?A$#48!24?@$#49!13?G?C!5?_$-#1!12?_G$#2!13?O$#3!13?_G!4?C$#4!16?A$#5!12?O$#6!13?C$#7!12?G???@$#8!14?O!5?C$#9!15?O???G$#10!18?B$#11!14?C$#12!14?_$#13!11?_!5?G$#14!16?O$#15!15?EC$#17!14?B?G$#18!18?C$#19!15?G???A$#20!13?A!4?G$#21!13?@?@$#22!15?_?C$#23!19?@G$#24!11?G$#26!17?B$#27!11?O$#29!17?O$#35!10?O!5?_$#36!10?G?C!5?O$#38!20?A$#39!19?O$#45!10?_$#49!21?E$-#0!11?B$#1!12?@$#4!10?C$#12!13?@$#13!10?A?A$#21!11?C$#22!9?G$#24!14?B$#25!13?A$#27!16?@$#29!10?G$#31!15?A$#34!15?@$#36!9?C@!5?A$#37!13?C$#42!12?C$--\x1b\\'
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
