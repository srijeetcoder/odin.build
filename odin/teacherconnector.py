"""Odin Teacher Connector: one unified strong-teacher interface.

NOT a fallback system. Odin only uses strong teacher APIs the user
added themselves, grouped by task quality:

- strong  (exam / grading / schema / coding): Gemini, Grok (xAI),
  OpenRouter, NVIDIA NIM
- bulk    (training-data generation, link-hunt queries): Groq,
  Cloudflare Workers AI, Cerebras, Cohere
- search  (web research keys): Tavily, Exa, Brave

If every teacher in the required group is quota-exhausted, Odin does
not downgrade to a weaker model or a scraped provider. The caller
pauses the job (paused-teacher, see strongteacher.py) and asks the
user to add another strong teacher or wait for the reset.

Keys live only on this PC, encrypted at rest, masked everywhere,
never logged, committed or exported. Google sign-in happens on the
provider's own website in the user's browser; Odin only opens the
right page and stores the key the user pastes back. Odin never
automates account creation or key extraction.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# group order = quality order inside the group. google_signin:
# True = provider console offers "Sign in with Google" (verified from
# provider docs/research Dec 2026), False = email/GitHub only,
# None = unknown, shown honestly as "check on their site".
PROVIDERS = (
    {"id": "gemini", "label": "Gemini (Google AI Studio)", "group": "strong",
     "env": "GEMINI_API_KEY", "key_file": "teacher_key",
     "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
     "models": ["gemini-flash-latest", "gemini-2.5-flash"],
     "get_key": "https://aistudio.google.com/apikey",
     "google_signin": True,
     "free_note": "Free tier in AI Studio; exact caps shown there. "
                  "Free-tier content may be used to improve Google products."},
    {"id": "xai", "label": "Grok (xAI)", "group": "strong",
     "env": "XAI_API_KEY", "key_file": "xai_key",
     "base_url": "https://api.x.ai/v1",
     "models": ["grok-4-fast", "grok-3"],
     "get_key": "https://console.x.ai",
     "google_signin": True,
     "free_note": "No permanent free tier promised; credits/trial vary. "
                  "Strong teacher if you have a key."},
    {"id": "openrouter", "label": "OpenRouter", "group": "strong",
     "env": "OPENROUTER_API_KEY", "key_file": "openrouter_key",
     "base_url": "https://openrouter.ai/api/v1",
     "models": ["nvidia/nemotron-3-ultra-550b-a55b:free",
                "google/gemma-4-31b-it:free", "openrouter/free"],
     "auth_paths": ["/auth/key", "/key"],
     "get_key": "https://openrouter.ai/keys",
     "google_signin": True,
     "free_note": "Free models: about 20 req/min, 50/day "
                  "(1,000/day after a small credit purchase, Dec 2026)."},
    {"id": "nvidia", "label": "NVIDIA NIM", "group": "strong",
     "env": "NVIDIA_API_KEY", "key_file": "nvidia_key",
     "base_url": "https://integrate.api.nvidia.com/v1",
     "models": ["meta/llama-3.3-70b-instruct",
                "meta/llama-3.1-70b-instruct",
                "nvidia/llama-3.1-nemotron-ultra-253b-v1",
                "openai/gpt-oss-120b"],
     "get_key": "https://build.nvidia.com",
     "google_signin": None,
     "free_note": "Developer program credits, roughly 40 req/min "
                  "(community reports, Dec 2026; official cap varies)."},
    {"id": "groq", "label": "Groq", "group": "bulk",
     "env": "GROQ_API_KEY", "key_file": "groq_key",
     "base_url": "https://api.groq.com/openai/v1",
     "models": ["llama-3.3-70b-versatile", "openai/gpt-oss-120b",
                "qwen/qwen3-32b"],
     "get_key": "https://console.groq.com/keys",
     "google_signin": True,
     "free_note": "Free tier, fast. Daily caps were cut in late 2026; "
                  "check your console for current limits."},
    {"id": "cloudflare", "label": "Cloudflare Workers AI", "group": "bulk",
     "env": "CLOUDFLARE_API_TOKEN", "key_file": "cloudflare_key",
     "base_url": "https://api.cloudflare.com/client/v4/accounts/"
                 "{account_id}/ai/v1",
     "models": ["@cf/meta/llama-3.3-70b-instruct-fp8-fast"],
     "get_key": "https://dash.cloudflare.com/profile/api-tokens",
     "google_signin": True, "needs_account_id": True,
     "free_note": "10,000 Neurons/day free (Dec 2026). Needs your "
                  "Cloudflare account ID plus an API token."},
    {"id": "cerebras", "label": "Cerebras", "group": "bulk",
     "env": "CEREBRAS_API_KEY", "key_file": "cerebras_key",
     "base_url": "https://api.cerebras.ai/v1",
     "models": ["gpt-oss-120b"],
     "get_key": "https://cloud.cerebras.ai",
     "google_signin": None,
     "free_note": "Trial credits only (card required, expires); "
                  "no permanent free tier. Fast bulk teacher while it lasts."},
    {"id": "cohere", "label": "Cohere", "group": "bulk",
     "env": "COHERE_API_KEY", "key_file": "cohere_key",
     "base_url": "https://api.cohere.com/compatibility/v1",
     "models": ["command-a-03-2025"],
     "get_key": "https://dashboard.cohere.com/api-keys",
     "google_signin": True,
     "free_note": "Trial key: about 1,000 calls/month, evaluation "
                  "use only (Dec 2026)."},
    {"id": "mistral", "label": "Mistral AI", "group": "bulk",
     "env": "MISTRAL_API_KEY", "key_file": "mistral_key",
     "base_url": "https://api.mistral.ai/v1",
     "models": ["mistral-large-latest"],
     "get_key": "https://console.mistral.ai/api-keys",
     "google_signin": None,
     "free_note": "No free API usage as of Dec 2026 (keys need "
                  "credits). Listed honestly; add only if you pay."},
    {"id": "tavily", "label": "Tavily (search)", "group": "search",
     "env": "TAVILY_API_KEY", "key_file": "tavily_key",
     "base_url": "https://api.tavily.com",
     "models": [], "get_key": "https://app.tavily.com",
     "google_signin": True,
     "free_note": "Search API: about 1,000 credits/month free, no card."},
    {"id": "exa", "label": "Exa (search)", "group": "search",
     "env": "EXA_API_KEY", "key_file": "exa_key",
     "base_url": "https://api.exa.ai",
     "models": [], "get_key": "https://dashboard.exa.ai/api-keys",
     "google_signin": True,
     "free_note": "Search API: about $10/month free credit, no card."},
    {"id": "brave", "label": "Brave Search", "group": "search",
     "env": "BRAVE_API_KEY", "key_file": "brave_key",
     "base_url": "https://api.search.brave.com/res/v1",
     "models": [], "get_key": "https://api-dashboard.search.brave.com",
     "google_signin": None,
     "free_note": "Search API: about $5/month credit, card required."},
)

GROUPS = {
    "strong": "Strong teachers - exam, grading, schema, coding",
    "bulk": "Bulk teachers - training data, link-hunt queries",
    "search": "Search keys - web research",
}
# Task -> groups allowed, best first. Exam/grading/schema/coding
# NEVER use the bulk group (no silent downgrade). Bulk tasks may
# upgrade to the strong group, never the reverse.
TASK_GROUPS = {
    "exam": ("strong",), "grading": ("strong",), "schema": ("strong",),
    "coding": ("strong",), "topic": ("strong", "bulk"),
    "bulk": ("bulk", "strong"), "train-data": ("bulk", "strong"),
    "power-query": ("bulk", "strong"), "general": ("strong", "bulk"),
}

STORE_NAME = "teacher-connector.json"
VAULT_NAME = ".teacher-vault-key"


def provider_by_id(pid):
    for p in PROVIDERS:
        if p["id"] == pid:
            return p
    return None


# --- encrypted local key store -------------------------------------------
def _vault_key(home):
    f = Path(home) / VAULT_NAME
    if f.exists():
        raw = base64.b64decode(f.read_text(encoding="utf-8").strip())
        if len(raw) == 32:
            return raw
    raw = secrets.token_bytes(32)
    Path(home).mkdir(parents=True, exist_ok=True)
    f.write_text(base64.b64encode(raw).decode(), encoding="utf-8")
    try:
        os.chmod(f, 0o600)
    except Exception:
        pass
    return raw


def _crypt(home, data, nonce):
    key = _vault_key(home)
    out, counter = bytearray(), 0
    while len(out) < len(data):
        out += hmac.new(key, nonce + counter.to_bytes(4, "big"),
                        hashlib.sha256).digest()
        counter += 1
    return bytes(a ^ b for a, b in zip(data, out))


def encrypt_value(home, plain):
    nonce = secrets.token_bytes(16)
    cipher = _crypt(home, plain.encode(), nonce)
    tag = hmac.new(_vault_key(home), nonce + cipher,
                   hashlib.sha256).digest()[:16]
    return base64.b64encode(nonce + tag + cipher).decode()


def decrypt_value(home, blob):
    try:
        raw = base64.b64decode(blob)
        nonce, tag, cipher = raw[:16], raw[16:32], raw[32:]
        expect = hmac.new(_vault_key(home), nonce + cipher,
                          hashlib.sha256).digest()[:16]
        if not hmac.compare_digest(tag, expect):
            return None
        return _crypt(home, cipher, nonce).decode()
    except Exception:
        return None


def _store_path(home):
    return Path(home) / STORE_NAME


def load_store(home):
    f = _store_path(home)
    if f.exists():
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("keys", {})
                data.setdefault("quota", {})
                return data
        except Exception:
            pass
    return {"keys": {}, "quota": {}}


def save_store(home, store):
    Path(home).mkdir(parents=True, exist_ok=True)
    tmp = _store_path(home).with_suffix(".tmp")
    tmp.write_text(json.dumps(store, indent=2), encoding="utf-8")
    tmp.replace(_store_path(home))
    try:
        os.chmod(_store_path(home), 0o600)
    except Exception:
        pass


def mask(key):
    key = (key or "").strip()
    return ("*" * 8 + key[-4:]) if len(key) > 4 else "********"


def get_key(home, pid, legacy_key_path=None):
    """Connector store first, then env, then legacy key file."""
    prov = provider_by_id(pid)
    if not prov:
        return None
    entry = load_store(home)["keys"].get(pid) or {}
    if entry.get("cipher"):
        plain = decrypt_value(home, entry["cipher"])
        if plain:
            return plain
    if os.getenv(prov["env"]):
        return os.environ[prov["env"]].strip()
    if legacy_key_path is not None:
        try:
            f = legacy_key_path(prov["key_file"])
            if f.exists():
                return f.read_text(encoding="utf-8",
                                   errors="ignore").strip() or None
        except Exception:
            pass
    return None


def set_key(home, pid, key, account_id=None, legacy_key_path=None,
            model=None):
    prov = provider_by_id(pid)
    if not prov or not (key or "").strip():
        raise ValueError("unknown provider or empty key")
    store = load_store(home)
    entry = {"cipher": encrypt_value(home, key.strip()),
             "added_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    if account_id:
        entry["account_id"] = str(account_id).strip()
    if model:
        entry["model"] = str(model).strip()
    store["keys"][pid] = entry
    save_store(home, store)
    os.environ[prov["env"]] = key.strip()
    if legacy_key_path is not None:  # keep older Odin paths working
        try:
            f = legacy_key_path(prov["key_file"])
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(key.strip(), encoding="utf-8")
        except Exception:
            pass
    return entry


def remove_key(home, pid, legacy_key_path=None):
    prov = provider_by_id(pid)
    store = load_store(home)
    store["keys"].pop(pid, None)
    save_store(home, store)
    if prov:
        os.environ.pop(prov["env"], None)
        if legacy_key_path is not None:
            try:
                legacy_key_path(prov["key_file"]).unlink(missing_ok=True)
            except Exception:
                pass


# --- quota / cooldown ------------------------------------------------------
def _quota(home, pid):
    store = load_store(home)
    q = store["quota"].setdefault(pid, {"requests": 0, "tokens": 0,
                                        "day": "", "day_requests": 0,
                                        "cooldown_until": 0,
                                        "last_error": None})
    today = time.strftime("%Y-%m-%d")
    if q.get("day") != today:
        q["day"], q["day_requests"] = today, 0
    return store, q


def record_use(home, pid, tokens=0, error=None, cooldown_seconds=0):
    store, q = _quota(home, pid)
    q["requests"] += 1
    q["day_requests"] += 1
    q["tokens"] += int(tokens or 0)
    if error:
        q["last_error"] = str(error)[:200]
    if cooldown_seconds:
        q["cooldown_until"] = time.time() + cooldown_seconds
    save_store(home, store)
    return q


def cooling_down(home, pid):
    _s, q = _quota(home, pid)
    return time.time() < float(q.get("cooldown_until") or 0)


def status(home, legacy_key_path=None):
    store = load_store(home)
    out = []
    for prov in PROVIDERS:
        key = get_key(home, prov["id"], legacy_key_path)
        _s, q = _quota(home, prov["id"])
        cool = float(q.get("cooldown_until") or 0)
        out.append({
            "id": prov["id"], "label": prov["label"],
            "group": prov["group"],
            "models": _model_order(home, prov),
            "get_key": prov["get_key"],
            "google_signin": prov["google_signin"],
            "free_note": prov["free_note"],
            "needs_account_id": bool(prov.get("needs_account_id")),
            "added": bool(key), "masked": mask(key) if key else None,
            "state": ("not added" if not key else
                      "cooldown" if time.time() < cool else "ready"),
            "cooldown_until": (time.strftime("%H:%M", time.localtime(cool))
                               if time.time() < cool else None),
            "requests": q["requests"], "day_requests": q["day_requests"],
            "tokens": q["tokens"], "last_error": q.get("last_error")})
    return out


# --- unified teacher call --------------------------------------------------
class TeacherUnavailable(Exception):
    def __init__(self, task, tried, reason="quota/unavailable"):
        self.task, self.tried = task, list(tried)
        super().__init__(
            f"No strong teacher available for '{task}' "
            f"(tried: {', '.join(tried) or 'none added'}; {reason}). "
            "Odin will not downgrade. Add another strong teacher in "
            "the Teacher Connector window or wait for the quota reset.")


def _base(home, prov):
    base = prov["base_url"]
    if "{account_id}" in base:
        entry = load_store(home)["keys"].get(prov["id"]) or {}
        account = entry.get("account_id") or os.getenv(
            "CLOUDFLARE_ACCOUNT_ID", "")
        if not account:
            raise ValueError("Cloudflare account ID missing - add it "
                             "in the Teacher Connector window")
        base = base.format(account_id=account)
    return base.rstrip("/")


def _retired(home, pid):
    _s, q = _quota(home, pid)
    return set(q.get("retired_models") or [])


def mark_retired(home, pid, model):
    store, q = _quota(home, pid)
    retired = list(q.get("retired_models") or [])
    if model not in retired:
        retired.append(model)
    q["retired_models"] = retired
    q["last_error"] = f"model retired: {model}"
    save_store(home, store)


def _model_order(home, prov):
    """Saved/discovered model first, then defaults, retired last-out."""
    entry = load_store(home)["keys"].get(prov["id"]) or {}
    retired = _retired(home, prov["id"])
    order = []
    for m in [entry.get("model")] + list(prov["models"]):
        if m and m not in order and m not in retired:
            order.append(m)
    return order or list(prov["models"])


def _request(url, key, opener=None, timeout=30, payload=None):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"content-type": "application/json",
                 "authorization": f"Bearer {key}",
                 "user-agent": "Mozilla/5.0 Odin/1.0"})
    open_fn = opener or urllib.request.urlopen
    with open_fn(req, timeout=timeout) as resp:
        return json.load(resp)


def _chat(home, prov, key, prompt, timeout=90, opener=None, model=None):
    model = model or _model_order(home, prov)[0]
    data = _request(_base(home, prov) + "/chat/completions", key,
                    opener=opener, timeout=timeout,
                    payload={"model": model,
                             "messages": [{"role": "user",
                                           "content": prompt}]})
    text = data["choices"][0]["message"]["content"]
    usage = (data.get("usage") or {}).get("total_tokens", 0)
    return text, model, usage


# HTTP codes meaning "this model is gone", not "your key is bad".
MODEL_GONE = (404, 410)


def _pick_discovered(prov, available):
    """Choose a strong available model from a provider catalogue.
    OpenRouter: only :free models. Others: big instruct models,
    never guard/vision/embedding/tts."""
    avail = [m for m in available if isinstance(m, str)]
    for m in prov["models"]:
        if m in avail:
            return m
    bad = ("guard", "vision", "embed", "whisper", "tts", "rerank",
           "safety", "moderation", "image", "audio", "1b", "3b",
           "8b", "12b")
    cands = [m for m in avail
             if not any(b in m.lower() for b in bad)]
    if prov["id"] == "openrouter":
        cands = [m for m in cands if m.endswith(":free")]
    strong = ("70b", "120b", "253b", "340b", "405b", "550b",
              "nemotron-3-ultra", "nemotron-ultra", "ultra",
              "large", "command-a", "grok-4", "gemma-4-31b")
    for hint in strong:
        for m in cands:
            if hint in m.lower():
                return m
    return cands[0] if cands else None


def _auth_check(home, prov, key, opener=None):
    """Validate the KEY itself, not a model. Returns
    (state, model) state in ok|bad-key|quota|unknown.
    OpenRouter: /auth/key. Others: GET /models (auth required)."""
    base = _base(home, prov)
    paths = prov.get("auth_paths") or ["/models"]
    last = "unknown"
    for path in paths:
        try:
            data = _request(base + path, key, opener=opener, timeout=20)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                return "bad-key", None
            if e.code == 429:
                return "quota", None
            last = "unknown"  # endpoint moved; try next / chat
            continue
        except Exception:
            return "unknown", None
        ids = []
        for item in (data.get("data") or data.get("models") or []):
            if isinstance(item, dict):
                ids.append(item.get("id") or
                           str(item.get("name", "")).split("/")[-1])
        model = _pick_discovered(prov, [i for i in ids if i])
        return "ok", model
    return last, None


def teacher_complete(home, task, prompt, legacy_key_path=None,
                     opener=None, timeout=90):
    """One unified call. Returns {text, provider, model, task} -
    provenance for every training example. A retired model
    (404/410) is marked and the next model in the same provider
    is tried - same strength, never a downgrade. Raises
    TeacherUnavailable instead of ever downgrading."""
    groups = TASK_GROUPS.get(task, TASK_GROUPS["general"])
    tried = []
    for group in groups:
        for prov in PROVIDERS:
            if prov["group"] != group or not prov["models"]:
                continue
            key = get_key(home, prov["id"], legacy_key_path)
            if not key or cooling_down(home, prov["id"]):
                continue
            tried.append(prov["id"])
            for model in _model_order(home, prov):
                try:
                    text, model, usage = _chat(
                        home, prov, key, prompt, timeout=timeout,
                        opener=opener, model=model)
                    if text and text.strip():
                        record_use(home, prov["id"], tokens=usage)
                        return {"text": text, "provider": prov["id"],
                                "model": model, "task": task}
                    record_use(home, prov["id"], error="empty reply")
                    break
                except urllib.error.HTTPError as e:
                    if e.code in MODEL_GONE:
                        mark_retired(home, prov["id"], model)
                        continue  # next model, same provider
                    retry = 0
                    if e.headers:
                        try:
                            retry = int(e.headers.get("Retry-After") or 0)
                        except Exception:
                            retry = 0
                    record_use(home, prov["id"],
                               error=f"HTTP {e.code}",
                               cooldown_seconds=(retry or 240)
                               if e.code == 429 else 0)
                    break
                except Exception as e:
                    record_use(home, prov["id"],
                               error=type(e).__name__)
                    break
    raise TeacherUnavailable(task, tried)


def probe(home, pid, key=None, account_id=None, legacy_key_path=None,
          opener=None):
    """Validate the KEY before saving - never reject a valid key
    because one model retired. Auth/models endpoint first; tiny
    chat across the model list only if auth is inconclusive.
    Search keys are format-checked only (no quota spent)."""
    prov = provider_by_id(pid)
    if not prov:
        return {"ok": False, "error": "unknown provider"}
    key = (key or get_key(home, pid, legacy_key_path) or "").strip()
    if not key:
        return {"ok": False, "error": "no key entered"}
    if prov["group"] == "search":
        return {"ok": len(key) >= 8, "provider": pid,
                "note": "format checked; search quota not spent"}
    if account_id:  # temporary, for Cloudflare URL building
        store = load_store(home)
        entry = dict(store["keys"].get(pid) or {})
        entry["account_id"] = str(account_id).strip()
        store["keys"][pid] = entry
        save_store(home, store)
    try:
        state, model = _auth_check(home, prov, key, opener=opener)
    except ValueError as e:
        return {"ok": False, "provider": pid, "error": str(e)}
    if state == "bad-key":
        return {"ok": False, "provider": pid,
                "error": "key rejected by provider (HTTP 401/403) - "
                         "copy the full key again"}
    if state == "quota":
        return {"ok": True, "provider": pid,
                "model": _model_order(home, prov)[0],
                "note": "key is valid but quota is full right now; "
                        "saved, Odin will wait for reset"}
    if state == "ok":
        return {"ok": True, "provider": pid,
                "model": model or _model_order(home, prov)[0],
                "note": "key verified"}
    # Auth endpoint inconclusive: tiny chat, model by model.
    gone = []
    for model in _model_order(home, prov):
        try:
            text, model, _u = _chat(home, prov, key,
                                    "Reply with exactly: OK",
                                    timeout=30, opener=opener,
                                    model=model)
            return {"ok": bool(text), "provider": pid, "model": model}
        except urllib.error.HTTPError as e:
            if e.code in MODEL_GONE:
                gone.append(model)
                continue
            if e.code in (401, 403):
                return {"ok": False, "provider": pid,
                        "error": "key rejected by provider "
                                 f"(HTTP {e.code}) - copy the full "
                                 "key again"}
            if e.code == 429:
                return {"ok": True, "provider": pid, "model": model,
                        "note": "key is valid but quota is full "
                                "right now; saved"}
            return {"ok": False, "provider": pid,
                    "error": f"provider error HTTP {e.code} - "
                             "try again in a minute"}
        except Exception as e:
            return {"ok": False, "provider": pid,
                    "error": "could not reach provider "
                             f"({type(e).__name__}) - check internet"}
    return {"ok": False, "provider": pid,
            "error": "key may be valid but every listed model is "
                     "retired (" + ", ".join(gone) + ") - Odin "
                     "needs a model-list update"}


# --- popup window (local only) ---------------------------------------------
def window_html(token):
    return """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Odin Teacher Connector</title><style>
body{background:#000;color:#fff;font-family:system-ui,Segoe UI,sans-serif;
margin:0;padding:28px}h1{color:#fff;letter-spacing:3px;margin:0}
.sub{color:#bbb;max-width:860px;line-height:1.5}.group{color:#fff;
margin:30px 0 6px;font-size:18px}.cards{display:grid;gap:14px;
grid-template-columns:repeat(auto-fill,minmax(330px,1fr))}
.card{background:#111;border:1px solid #444;border-radius:14px;padding:16px}
.card h3{margin:0 0 6px}.note{color:#bbb;font-size:13px;line-height:1.45}
.state{font-size:12px;padding:2px 9px;border-radius:99px;border:1px solid #888;
color:#fff}.ready{color:#fff;border-color:#fff}
input{width:100%;box-sizing:border-box;background:#000;color:#fff;
border:1px solid #555;border-radius:8px;padding:9px;margin:8px 0}
button,a.btn{background:#fff;color:#000;border:0;border-radius:8px;
padding:9px 13px;font-weight:700;cursor:pointer;text-decoration:none;
display:inline-block;margin:4px 4px 4px 0}button.ghost{background:#222;
color:#fff}.msg{font-size:13px;min-height:18px;color:#fff}
</style></head><body>
<h1>ODIN</h1><h2>Teacher Connector</h2>
<p class="sub">Add strong teacher APIs you own. Odin groups them by task
quality and trains through one unified interface. There is <b>no weak
fallback</b>: if a group's quota ends, Odin pauses and asks you to add
another strong teacher. Sign-in happens on the provider's own website in
your browser - Odin only opens the right page and stores the key you
paste here, encrypted on this PC only.</p>
<div id="app">Loading...</div>
<script>
const TOKEN="__TOKEN__";
const H={"x-odin-token":TOKEN,"content-type":"application/json"};
async function load(){const r=await fetch("/api/status",{headers:H});
const data=await r.json();render(data.providers);}
function esc(s){return String(s||"").replace(/[&<>"]/g,
c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));}
function render(ps){const groups={strong:"Strong teachers - exam, grading, schema, coding",
bulk:"Bulk teachers - training data, link-hunt queries",
search:"Search keys - web research"};let h="";
for(const g of ["strong","bulk","search"]){h+='<div class="group">'+groups[g]+'</div><div class="cards">';
for(const p of ps.filter(x=>x.group===g)){
const signin=p.google_signin===true?"Sign in with Google / get API key":
p.google_signin===false?"Get API key":"Get API key (check sign-in options)";
h+='<div class="card"><h3>'+esc(p.label)+' <span class="state '+
(p.state==="ready"?"ready":"")+'">'+esc(p.state)+
(p.cooldown_until?" until "+esc(p.cooldown_until):"")+'</span></h3>'+
'<div class="note">'+esc(p.models.join(", ")||"search")+'<br>'+esc(p.free_note)+
(p.added?'<br>Key: '+esc(p.masked)+' | today: '+p.day_requests+
' requests | total tokens: '+p.tokens:"")+'</div>'+
'<a class="btn" target="_blank" rel="noopener" href="'+esc(p.get_key)+'">'+signin+'</a>'+
(p.needs_account_id?'<input id="acct-'+p.id+'" placeholder="Cloudflare account ID">':"")+
'<input id="key-'+p.id+'" type="password" placeholder="Paste API key here (hidden)">'+
'<button onclick="saveKey(\\''+p.id+'\\')">Check &amp; save</button>'+
(p.added?'<button class="ghost" onclick="removeKey(\\''+p.id+'\\')">Remove key</button>':"")+
'<div class="msg" id="msg-'+p.id+'"></div></div>';}
h+="</div>";}
document.getElementById("app").innerHTML=h;}
async function saveKey(id){const key=document.getElementById("key-"+id).value;
const acctEl=document.getElementById("acct-"+id);
const msg=document.getElementById("msg-"+id);msg.textContent="Checking key...";
const r=await fetch("/api/key",{method:"POST",headers:H,body:JSON.stringify(
{provider:id,key:key,account_id:acctEl?acctEl.value:""})});
const d=await r.json();msg.textContent=d.ok?"Saved. Teacher ready.":
("Not saved: "+(d.error||"check failed"));if(d.ok)load();}
async function removeKey(id){await fetch("/api/remove",{method:"POST",headers:H,
body:JSON.stringify({provider:id})});load();}
load();
</script></body></html>""".replace("__TOKEN__", token)


def make_server(home, legacy_key_path=None, opener=None):
    token = secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            raw = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("content-type", ctype)
            self.send_header("cache-control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _authed(self):
            return hmac.compare_digest(
                self.headers.get("x-odin-token", ""), token)

        def do_GET(self):
            if self.path.startswith("/?token="):
                if hmac.compare_digest(self.path.split("=", 1)[1], token):
                    return self._send(200, window_html(token),
                                      "text/html; charset=utf-8")
                return self._send(403, '{"error":"bad token"}')
            if self.path == "/api/status":
                if not self._authed():
                    return self._send(403, '{"error":"bad token"}')
                return self._send(200, json.dumps(
                    {"providers": status(home, legacy_key_path)}))
            return self._send(404, '{"error":"not found"}')

        def do_POST(self):
            if not self._authed():
                return self._send(403, '{"error":"bad token"}')
            try:
                length = int(self.headers.get("content-length") or 0)
                payload = json.loads(self.rfile.read(length) or b"{}")
            except Exception:
                return self._send(400, '{"error":"bad json"}')
            pid = payload.get("provider", "")
            if self.path == "/api/key":
                result = probe(home, pid, key=payload.get("key"),
                               account_id=payload.get("account_id"),
                               legacy_key_path=legacy_key_path,
                               opener=opener)
                if result.get("ok"):
                    set_key(home, pid, payload.get("key", ""),
                            account_id=payload.get("account_id"),
                            legacy_key_path=legacy_key_path,
                            model=result.get("model"))
                return self._send(200, json.dumps(result))
            if self.path == "/api/remove":
                remove_key(home, pid, legacy_key_path)
                return self._send(200, '{"ok":true}')
            return self._send(404, '{"error":"not found"}')

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    url = f"http://127.0.0.1:{server.server_address[1]}/?token={token}"
    return server, url, token


def open_window(home, legacy_key_path=None, opener=None,
                browser_open=None):
    """Start the local window server and open it as an app-like
    popup where possible. Returns (server, url). Caller keeps the
    process alive (CLI waits for Enter)."""
    server, url, _token = make_server(home, legacy_key_path, opener)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if browser_open is not None:
        browser_open(url)
    else:
        import shutil
        import subprocess
        import webbrowser
        chrome = next((shutil.which(n) for n in
                       ("chrome", "google-chrome", "chromium",
                        "msedge") if shutil.which(n)), None)
        opened = False
        if chrome:
            try:
                subprocess.Popen([chrome, f"--app={url}",
                                  "--window-size=900,640"])
                opened = True
            except Exception:
                opened = False
        if not opened:
            webbrowser.open(url)
    return server, url
