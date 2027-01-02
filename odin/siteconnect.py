"""Odin website connect: pairing, heartbeat, status, job pickup, sync.

Implements ODIN_CLI_CONNECT_SPEC.md (Claude, draft 1, 2 Jan 2027).
The website only sees names, stages and counts. Teacher keys, chats,
notes, training data, student work, file contents and file paths are
never sent: every outgoing payload is secret-scanned and refused if it
looks like it contains one. Odin works fully without the website;
every network failure here is soft and local work continues.

No weak fallback: a teacher pause is reported honestly
(teacher_quota_ended / teacher_missing), never downgraded.
"""
import json
import os
import platform
import random
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

STAGES = {
    1: "Getting ready", 2: "Learning the topic",
    3: "Making study material", 4: "Checking quality",
    5: "Training your AI", 6: "Bringing it home",
    7: "Testing and ready",
}
PAUSE_REASONS = {"teacher_quota_ended", "teacher_missing",
                 "needs_user", "user_paused"}
FAIL_REASONS = {"no_space", "download_failed", "training_failed",
                "test_not_passed", "internal_error"}
REFUSE_REASONS = {"unknown_type", "bad_params", "ai_not_found",
                  "user_said_no"}
JOB_PARAMS = {
    "make_ai": {"name": (1, 60), "topic": (1, 200), "purpose": (0, 500)},
    "train_ai": {"ai_ref": (1, 64), "focus_note": (0, 300)},
    "sync_status": {},
}
MAX_PAYLOAD = 16 * 1024
MAX_SYNC_PAYLOAD = 256 * 1024
BACKOFF = (5, 15, 45, 120)

# Things that must never leave this PC. Checked on every payload.
_SECRET_PATTERNS = [
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}"),          # Google/Gemini
    re.compile(r"\bgsk_[0-9A-Za-z]{20,}"),              # Groq
    re.compile(r"\bsk-(?:or-|ant-|proj-)?[0-9A-Za-z_\-]{20,}"),
    re.compile(r"\bxai-[0-9A-Za-z]{20,}"),
    re.compile(r"\bnvapi-[0-9A-Za-z_\-]{20,}"),
    re.compile(r"\btvly-[0-9A-Za-z_\-]{10,}"),
    re.compile(r"\bKGAT_[0-9A-Za-z]{10,}"),             # Kaggle
    re.compile(r"\bodt_[0-9A-Za-z_\-]{10,}"),           # device token
    re.compile(r"(?i)\b(api[_-]?key|secret|password|token)\s*[:=]\s*\S+"),
]
_PATH_PATTERNS = [
    re.compile(r"[A-Za-z]:[\\/]"),                      # C:\ or C:/
    re.compile(r"(?:^|[\s\"'])/(?:home|users|root|etc|var|tmp)/", re.I),
    re.compile(r"~[/\\]\.odin"),
    re.compile(r"\.\.[/\\]"),
]


def scan_payload(payload, home=None):
    """Return a short problem string if payload must not be sent."""
    text = json.dumps(payload, ensure_ascii=False, default=str)
    for pat in _SECRET_PATTERNS:
        if pat.search(text):
            return "secret-like text"
    for pat in _PATH_PATTERNS:
        if pat.search(text):
            return "file path"
    if home and str(home) and str(home) in text:
        return "file path"
    return ""


def validate_site_url(url):
    """https only, except http://localhost for testing. Returns clean
    url without trailing slash, or raises ValueError plainly."""
    url = str(url or "").strip().rstrip("/")
    if not url:
        raise ValueError("No website address set. Set ODIN_SITE_URL "
                         "to the Odin website address first.")
    parts = urllib.parse.urlparse(url)
    if parts.scheme == "https" and parts.netloc:
        return url
    if (parts.scheme == "http"
            and parts.hostname in ("localhost", "127.0.0.1")):
        return url
    raise ValueError("Website address must start with https:// "
                     "(http://localhost is allowed for testing).")


def normalize_code(code):
    """Ignore spaces, dash and case: 'k7qm-4xrd' -> 'K7QM4XRD'."""
    return re.sub(r"[^A-Za-z0-9]", "", str(code or "")).upper()


def _dangerous_text(value):
    """Path / URL / shell command hiding in a job param."""
    text = str(value or "")
    if "://" in text or "\n" in text or "\r" in text:
        return True
    if re.search(r"[;|`]|\$\(|&&|\|\|", text):
        return True
    if re.search(r"[A-Za-z]:[\\/]|(^|\s)/[A-Za-z]|\.\.[/\\]|~[/\\]", text):
        return True
    return False


def validate_job(job, known_ai_refs=()):
    """Return a refuse reason code, or '' when the job is safe to run."""
    if not isinstance(job, dict):
        return "bad_params"
    jtype = job.get("type")
    if jtype not in JOB_PARAMS:
        return "unknown_type"
    params = job.get("params")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        return "bad_params"
    spec = JOB_PARAMS[jtype]
    if set(params) - set(spec):
        return "bad_params"          # extra param: refuse, never ignore
    for key, (lo, hi) in spec.items():
        value = params.get(key, "")
        if not isinstance(value, str):
            return "bad_params"
        if not lo <= len(value.strip()) <= hi and not (
                lo == 0 and value == ""):
            if not lo <= len(value) <= hi:
                return "bad_params"
        if _dangerous_text(value):
            return "bad_params"
    if jtype == "make_ai" and not params.get("name", "").strip():
        return "bad_params"
    if jtype == "make_ai" and not params.get("topic", "").strip():
        return "bad_params"
    if jtype == "train_ai":
        if params.get("ai_ref") not in set(known_ai_refs):
            return "ai_not_found"
    return ""


class SiteError(Exception):
    def __init__(self, status, code="", retry_after=None):
        super().__init__(code or f"HTTP {status}")
        self.status = status
        self.code = code
        self.retry_after = retry_after


class SitePause(Exception):
    """Job paused honestly (teacher / needs user). Not a failure."""

    def __init__(self, reason_code):
        super().__init__(reason_code)
        self.reason_code = (reason_code if reason_code in PAUSE_REASONS
                            else "needs_user")


class SiteCancelled(Exception):
    pass


class SiteClaimLost(Exception):
    pass


def _atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                   encoding="utf-8")
    tmp.replace(path)


def _read_json(path, default):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8",
                                               errors="ignore"))
        return data if isinstance(data, dict) else default
    except Exception:
        return default


class TokenStore:
    """Device token: OS safe storage when available, else a file only
    this user can read. The token is never printed or logged."""

    SERVICE = "odin-site-connect"
    USER = "device-token"

    def __init__(self, home):
        self.home = Path(home)
        self.file = self.home / ".site_device_token"

    def _keyring(self):
        try:
            import keyring  # optional; Windows/macOS/Linux backends
            return keyring
        except Exception:
            return None

    def save(self, token):
        kr = self._keyring()
        if kr is not None:
            try:
                kr.set_password(self.SERVICE, self.USER, token)
                if kr.get_password(self.SERVICE, self.USER) == token:
                    self._delete_file()
                    return "os-safe-storage"
            except Exception:
                pass
        self.home.mkdir(parents=True, exist_ok=True)
        self.file.write_text(token, encoding="utf-8")
        try:
            os.chmod(self.file, 0o600)
        except Exception:
            pass
        if os.name == "nt":  # restrict to this user on Windows too
            try:
                import subprocess
                user = os.environ.get("USERNAME", "")
                if user:
                    subprocess.run(
                        ["icacls", str(self.file), "/inheritance:r",
                         "/grant:r", f"{user}:F"],
                        capture_output=True, timeout=15)
            except Exception:
                pass
        return "user-only-file"

    def load(self):
        kr = self._keyring()
        if kr is not None:
            try:
                token = kr.get_password(self.SERVICE, self.USER)
                if token:
                    return token
            except Exception:
                pass
        try:
            return self.file.read_text(encoding="utf-8").strip()
        except Exception:
            return ""

    def _delete_file(self):
        try:
            self.file.unlink()
        except Exception:
            pass

    def delete(self):
        kr = self._keyring()
        if kr is not None:
            try:
                kr.delete_password(self.SERVICE, self.USER)
            except Exception:
                pass
        self._delete_file()


class SiteClient:
    """Talks to the Odin website. All failures are soft SiteErrors;
    callers keep local work going."""

    def __init__(self, home, version="0.3.0", site_url=None,
                 transport=None, clock=time.time, sleep=time.sleep,
                 rng=random.random):
        self.home = Path(home)
        self.version = version
        self.transport = transport      # tests inject a mock server
        self.clock = clock
        self.sleep = sleep
        self.rng = rng
        self.tokens = TokenStore(self.home)
        self._site_url = site_url
        self._lock = threading.Lock()
        self.on_disconnected = None     # called once on 401

    # -- state (never holds the token) --------------------------------
    @property
    def state_file(self):
        return self.home / "site_connect.json"

    def state(self):
        return _read_json(self.state_file, {})

    def _save_state(self, **updates):
        with self._lock:
            state = self.state()
            state.update(updates)
            _atomic_json(self.state_file, state)
            return state

    def site_url(self):
        raw = (self._site_url or os.environ.get("ODIN_SITE_URL")
               or self.state().get("site_url") or "")
        return validate_site_url(raw)

    def connected(self):
        return bool(self.tokens.load())

    # -- transport ------------------------------------------------------
    def _request(self, method, path, payload=None, auth=True,
                 max_bytes=MAX_PAYLOAD):
        url = self.site_url() + path
        body = None
        headers = {"Content-Type": "application/json",
                   "User-Agent": f"OdinCLI/{self.version}"}
        if payload is not None:
            problem = scan_payload(payload, home=self.home)
            if problem:
                raise SiteError(0, "blocked_locally")
            body = json.dumps(payload, ensure_ascii=False).encode()
            if len(body) > max_bytes:
                raise SiteError(413, "too_big")
        if auth:
            token = self.tokens.load()
            if not token:
                raise SiteError(401, "not_connected")
            headers["Authorization"] = f"Bearer {token}"
        if self.transport is not None:
            try:
                status, data, resp_headers = self.transport(
                    method, url, headers, body)
            except SiteError:
                raise
            except Exception:
                raise SiteError(0, "offline")
        else:
            req = urllib.request.Request(url, data=body, method=method,
                                         headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=20) as resp:
                    status = resp.status
                    raw = resp.read()
                    resp_headers = dict(resp.headers)
            except urllib.error.HTTPError as exc:
                status = exc.code
                raw = exc.read() if hasattr(exc, "read") else b""
                resp_headers = dict(exc.headers or {})
            except Exception:
                raise SiteError(0, "offline")
            try:
                data = json.loads(raw.decode("utf-8", "replace")) \
                    if raw else {}
            except Exception:
                data = {}
        if status == 401 and auth:
            self._handle_401()
        if status >= 400:
            code = ""
            if isinstance(data, dict):
                code = str((data.get("error") or {}).get("code") or "")
            retry = None
            try:
                retry = int((resp_headers or {}).get("Retry-After"))
            except Exception:
                pass
            raise SiteError(status, code, retry_after=retry)
        return status, data if isinstance(data, dict) else {}

    def _handle_401(self):
        """Website disconnected this PC: delete token, stop sending,
        tell the user once. Running local work goes on."""
        was = self.connected()
        self.tokens.delete()
        self._save_state(connected=False, disconnected_by_site=True)
        if was and self.on_disconnected:
            try:
                self.on_disconnected()
            except Exception:
                pass

    def _with_retry(self, fn, attempts=4):
        """5xx / offline: 5, 15, 45, then every 120s + small random.
        429 waits Retry-After. 400/401/409/413 are never retried."""
        last = None
        for i in range(attempts):
            try:
                return fn()
            except SiteError as exc:
                last = exc
                if exc.status in (400, 401, 409, 413):
                    raise
                if i == attempts - 1:
                    raise
                if exc.status == 429 and exc.retry_after:
                    wait = exc.retry_after
                else:
                    wait = BACKOFF[min(i, len(BACKOFF) - 1)]
                self.sleep(wait + self.rng() * 2)
        raise last

    # -- pairing --------------------------------------------------------
    def pair(self, code, name, os_name=None):
        payload = {"code": normalize_code(code),
                   "name": str(name or "My PC")[:60],
                   "os": os_name or _os_name(),
                   "odin_version": self.version}
        status, data = self._request("POST", "/api/device/pair",
                                     payload, auth=False)
        token = str(data.get("device_token") or "")
        if not token:
            raise SiteError(status, "bad_answer")
        stored = self.tokens.save(token)
        self._save_state(
            connected=True, disconnected_by_site=False,
            device_id=str(data.get("device_id") or ""),
            pc_name=payload["name"], site_url=self.site_url(),
            heartbeat_seconds=int(data.get("heartbeat_seconds") or 45),
            token_storage=stored, last_ok_at=_now_iso(self.clock),
            sync_enabled=True)
        return data

    def disconnect(self):
        self.tokens.delete()
        self._save_state(connected=False)

    def status_text(self):
        state = self.state()
        if not self.connected():
            if state.get("disconnected_by_site"):
                return ("Not connected. This PC was disconnected on "
                        "the website. Run: odin connect")
            return ("Not connected to the website. Odin works fully "
                    "without it. To connect, run: odin connect")
        last = state.get("last_ok_at") or "never"
        return (f"Connected as '{state.get('pc_name', 'My PC')}'. "
                f"Last reached the website: {last}. "
                "The website sees only names, stages and counts.")

    # -- heartbeat / status / sync -------------------------------------
    def heartbeat(self, jobs):
        state = self.state()
        if state.get("sync_enabled") is False:
            jobs = []
        payload = {"odin_version": self.version,
                   "jobs": [_clean_job(j) for j in (jobs or [])]}
        _, data = self._with_retry(
            lambda: self._request("POST", "/api/device/heartbeat",
                                  payload))
        updates = {"last_ok_at": _now_iso(self.clock)}
        if data.get("heartbeat_seconds"):
            updates["heartbeat_seconds"] = int(data["heartbeat_seconds"])
        if "sync_enabled" in data:
            updates["sync_enabled"] = bool(data["sync_enabled"])
        self._save_state(**updates)
        return data

    def send_status(self, job, event_id=None):
        if self.state().get("sync_enabled") is False:
            return False
        event_id = event_id or str(uuid.uuid4())
        payload = {"event_id": event_id, "job": _clean_job(job)}
        # Same event_id on every retry: server counts it only once.
        self._with_retry(lambda: self._request(
            "POST", "/api/device/status", payload))
        self._save_state(last_ok_at=_now_iso(self.clock))
        return True

    def send_sync(self, payload):
        if self.state().get("sync_enabled") is False:
            return False
        self._with_retry(lambda: self._request(
            "POST", "/api/device/sync", payload,
            max_bytes=MAX_SYNC_PAYLOAD))
        self._save_state(last_ok_at=_now_iso(self.clock),
                         last_sync_at=_now_iso(self.clock),
                         last_sync_date=_today(self.clock))
        return True

    # -- jobs ------------------------------------------------------------
    def next_job(self):
        status, data = self._with_retry(
            lambda: self._request("GET", "/api/device/jobs/next"))
        if status == 204:
            return None
        job = data.get("job")
        return job if isinstance(job, dict) else None

    def send_result(self, job_id, state, reason_code=None, summary=None):
        payload = {"state": state, "reason_code": reason_code,
                   "summary": summary}
        self._with_retry(lambda: self._request(
            "POST", f"/api/device/jobs/{job_id}/result", payload))
        return True


def _clean_job(job):
    """Only the spec fields, honest percent/eta (null unless real)."""
    stage = job.get("stage")
    return {
        "job_id": job.get("job_id"),
        "cli_job_ref": str(job.get("cli_job_ref") or ""),
        "ai_ref": job.get("ai_ref"),
        "type": str(job.get("type") or ""),
        "state": str(job.get("state") or "running"),
        "stage": int(stage) if stage in STAGES else None,
        "percent": job.get("percent")
        if isinstance(job.get("percent"), (int, float)) else None,
        "eta_seconds": job.get("eta_seconds")
        if isinstance(job.get("eta_seconds"), (int, float)) else None,
        "reason_code": job.get("reason_code")
        if job.get("reason_code") in PAUSE_REASONS else None,
    }


def _os_name():
    system = platform.system()
    release = platform.release()
    return f"{system} {release}".strip()[:40]


def _now_iso(clock=time.time):
    return datetime.fromtimestamp(clock(), timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def _today(clock=time.time):
    return datetime.fromtimestamp(clock()).strftime("%Y-%m-%d")


class LocalJobs:
    """Running/paused jobs on this PC, stable across restarts."""

    def __init__(self, home):
        self.home = Path(home)
        self.file = self.home / "site_jobs.json"
        self._lock = threading.Lock()

    def _load(self):
        return _read_json(self.file, {"jobs": {}, "done_requests": []})

    def _save(self, data):
        _atomic_json(self.file, data)

    def upsert(self, job):
        with self._lock:
            data = self._load()
            ref = job["cli_job_ref"]
            current = data["jobs"].get(ref, {})
            current.update(job)
            data["jobs"][ref] = current
            self._save(data)
            return current

    def remove(self, cli_job_ref):
        with self._lock:
            data = self._load()
            data["jobs"].pop(cli_job_ref, None)
            self._save(data)

    def active(self):
        data = self._load()
        return [j for j in data["jobs"].values()
                if j.get("state") in ("running", "paused")]

    def request_done(self, job_id, action):
        key = f"{job_id}:{action}"
        with self._lock:
            data = self._load()
            if key in data.get("done_requests", []):
                return True
            data.setdefault("done_requests", []).append(key)
            data["done_requests"] = data["done_requests"][-100:]
            self._save(data)
            return False


class Usage:
    """Counts only, per local day, per ai_ref. Full totals are sent."""

    def __init__(self, home, clock=time.time):
        self.home = Path(home)
        self.file = self.home / "site_usage.json"
        self.clock = clock

    def bump(self, ai_ref, field, by=1):
        if not ai_ref:
            return
        data = _read_json(self.file, {})
        day = _today(self.clock)
        row = data.setdefault(day, {}).setdefault(
            ai_ref, {"jobs_started": 0, "jobs_completed": 0,
                     "trainings_completed": 0, "tool_runs": 0})
        row[field] = int(row.get(field) or 0) + by
        cutoff = (datetime.fromtimestamp(self.clock())
                  - timedelta(days=30)).strftime("%Y-%m-%d")
        data = {d: v for d, v in data.items() if d >= cutoff}
        _atomic_json(self.file, data)

    def last_7_days(self):
        data = _read_json(self.file, {})
        start = (datetime.fromtimestamp(self.clock())
                 - timedelta(days=6)).strftime("%Y-%m-%d")
        rows = []
        for day in sorted(data):
            if day < start:
                continue
            for ai_ref, counts in sorted(data[day].items()):
                rows.append({"date": day, "ai_ref": ai_ref,
                             "jobs_started": int(counts.get(
                                 "jobs_started") or 0),
                             "jobs_completed": int(counts.get(
                                 "jobs_completed") or 0),
                             "trainings_completed": int(counts.get(
                                 "trainings_completed") or 0),
                             "tool_runs": int(counts.get(
                                 "tool_runs") or 0)})
        return rows


def ai_refs(home):
    """topic folder -> random ai_ref (never the folder name itself)."""
    path = Path(home) / "site_ai_refs.json"
    return _read_json(path, {})


def ai_ref_for(home, topic):
    refs = ai_refs(home)
    if topic not in refs:
        refs[topic] = secrets.token_hex(6)
        _atomic_json(Path(home) / "site_ai_refs.json", refs)
    return refs[topic]


def topic_for_ai_ref(home, ai_ref):
    for topic, ref in ai_refs(home).items():
        if ref == ai_ref:
            return topic
    return None


def build_sync(home, clock=time.time):
    """Full sync payload: names, stages and counts only."""
    home = Path(home)
    topics_dir = home / "topics"
    ais = []
    if topics_dir.exists():
        for folder in sorted(p for p in topics_dir.iterdir()
                             if p.is_dir()):
            proj = _read_json(folder / "project.json", {})
            if not proj and not (folder / "rag.json").exists():
                continue
            ref = ai_ref_for(home, folder.name)
            paused = _read_json(folder / "paused-teacher.json", {})
            if paused.get("state") == "paused-teacher":
                status = "paused"
            elif proj.get("model") or proj.get("name"):
                status = "ready"
            else:
                status = "needs_setup"
            tools = []
            registry = _read_json(folder / "capabilities.json", {})
            for cap in registry.get("capabilities") or []:
                if not isinstance(cap, dict):
                    continue
                cap_status = str(cap.get("status") or "planned")
                tools.append({
                    "tool_type": str(cap.get("id") or "")[:60],
                    "name": str(cap.get("name") or "")[:80],
                    "status": {"ready": "ready",
                               "planned": "not_set_up",
                               "disabled": "not_set_up"}.get(
                                   cap_status, "not_set_up"),
                    "run_count": int(cap.get("run_count") or 0),
                    "last_run_at": cap.get("last_run_at") or None,
                })
            ais.append({
                "ai_ref": ref,
                "name": str(proj.get("name") or folder.name)[:60],
                "topic": str(proj.get("topic_text")
                             or proj.get("topic") or "")[:200],
                "purpose": str(proj.get("purpose") or "")[:500],
                "model_name": str(proj.get("model") or "")[:60],
                "status": status,
                "fine_tuned": bool(proj.get("adapter_merged")),
                "created_at": proj.get("created_at") or None,
                "last_trained_at": proj.get("last_trained_at") or None,
                "tools": tools,
            })
    return {"ais": ais, "usage": Usage(home, clock).last_7_days()}


class JobControl:
    """Pause/resume/cancel requests, applied at the next safe point
    (stage boundary). Handlers call check() between stages."""

    def __init__(self, runner, job_record):
        self.runner = runner
        self.record = job_record
        self.pending = None

    def check(self):
        action = self.pending
        if not action:
            return
        self.pending = None
        if action == "cancel":
            raise SiteCancelled()
        if action == "pause":
            self.runner._set_state(self.record, "paused", "user_paused")
            # Wait here (safe point) until resume/cancel arrives via
            # heartbeat requests, or the claim is lost.
            while True:
                self.runner._sleep(self.runner.poll_seconds)
                nxt = self.pending
                if nxt == "cancel":
                    self.pending = None
                    raise SiteCancelled()
                if nxt == "resume":
                    self.pending = None
                    self.runner._set_state(self.record, "running", None)
                    return
                if self.runner.claim_lost:
                    raise SiteClaimLost()


class JobRunner:
    """Pickup + validate + approve + run one website job at a time."""

    def __init__(self, client, handlers, ask_user=None,
                 interactive=True, sleep=time.sleep, poll_seconds=5):
        self.client = client
        self.handlers = handlers      # type -> fn(params, report, control)
        self.ask_user = ask_user      # fn(question) -> yes/no/always
        self.interactive = interactive
        self._sleep = sleep
        self.poll_seconds = poll_seconds
        self.jobs = LocalJobs(client.home)
        self.usage = Usage(client.home, client.clock)
        self.claim_lost = False
        self._control = None

    # -- approval --------------------------------------------------------
    def _always_allowed(self):
        return bool(self.client.state().get("website_jobs_always"))

    def set_always(self, allowed):
        self.client._save_state(website_jobs_always=bool(allowed))

    def _approve(self, job):
        if self._always_allowed():
            return True
        if not self.interactive or self.ask_user is None:
            return None               # nobody there: needs_user pause
        name = (job.get("params") or {}).get("name") or "your AI"
        verb = {"make_ai": f"make '{name}'",
                "train_ai": "train your AI more",
                "sync_status": "refresh the website status"}.get(
                    job["type"], "do a job")
        answer = str(self.ask_user(
            f"The website asks Odin to {verb}. "
            "Start? (yes / no / always) ") or "").strip().lower()
        if answer == "always":
            self.set_always(True)
            return True
        return answer in ("yes", "y")

    # -- state reporting --------------------------------------------------
    def _set_state(self, record, state, reason_code, stage=None):
        record["state"] = state
        record["reason_code"] = reason_code
        if stage:
            record["stage"] = stage
        self.jobs.upsert(record)
        try:
            self.client.send_status(record)
        except SiteError as exc:
            if exc.status == 409:
                self.claim_lost = True
                raise SiteClaimLost()
            # offline etc: heartbeat will carry the state later

    def report_stage(self, record, stage, percent=None,
                     eta_seconds=None):
        record["stage"] = stage
        record["percent"] = percent
        record["eta_seconds"] = eta_seconds
        self._set_state(record, "running", None, stage=stage)
        if self._control:
            self._control.check()

    # -- heartbeat side ----------------------------------------------------
    def heartbeat_once(self):
        """One heartbeat; applies requests; returns server answer."""
        data = self.client.heartbeat(self.jobs.active())
        for req in data.get("requests") or []:
            if not isinstance(req, dict):
                continue
            job_id, action = req.get("job_id"), req.get("action")
            if action not in ("pause", "resume", "cancel"):
                continue
            if self.jobs.request_done(job_id, action):
                continue              # already done: ignore
            if self._control and \
                    self._control.record.get("job_id") == job_id:
                self._control.pending = action
        if data.get("sync_wanted"):
            try:
                self.client.send_sync(build_sync(
                    self.client.home, self.client.clock))
            except SiteError:
                pass
        return data

    # -- main pickup ---------------------------------------------------------
    def run_once(self):
        """Pick up and run at most one job. Returns a short outcome."""
        if not self.client.connected():
            return "not-connected"
        try:
            job = self.client.next_job()
        except SiteError as exc:
            return f"offline:{exc.code or exc.status}"
        if not job:
            return "no-job"
        job_id = str(job.get("id") or "")
        known_refs = set(ai_refs(self.client.home).values())
        refuse = validate_job(job, known_refs)
        if refuse:
            self._result(job_id, "refused", refuse)
            return f"refused:{refuse}"
        approved = self._approve(job)
        if approved is False:
            self._result(job_id, "refused", "user_said_no")
            return "refused:user_said_no"
        params = job.get("params") or {}
        ai_ref = params.get("ai_ref")
        record = {
            "job_id": job_id,
            "cli_job_ref": f"local-{secrets.token_hex(4)}",
            "ai_ref": ai_ref, "type": job["type"],
            "state": "paused" if approved is None else "running",
            "stage": 1, "percent": None, "eta_seconds": None,
            "reason_code": "needs_user" if approved is None else None,
        }
        self.jobs.upsert(record)
        self.usage.bump(ai_ref, "jobs_started")
        if approved is None:
            try:
                self.client.send_status(record)
            except SiteError:
                pass
            return "paused:needs_user"
        control = JobControl(self, record)
        self._control = control
        self.claim_lost = False
        try:
            self._set_state(record, "running", None, stage=1)
            handler = self.handlers[job["type"]]
            summary = handler(
                params,
                lambda stage, percent=None, eta_seconds=None:
                    self.report_stage(record, stage, percent,
                                      eta_seconds),
                control) or {}
            if record.get("stage") != 7 and job["type"] != "sync_status":
                # completed is allowed only after stage 7 passed
                self._result(job_id, "failed", "test_not_passed")
                return "failed:test_not_passed"
            if summary.get("ai_ref"):
                record["ai_ref"] = summary["ai_ref"]
            self._result(job_id, "completed", None, summary or None)
            self.usage.bump(record.get("ai_ref"), "jobs_completed")
            if job["type"] == "train_ai":
                self.usage.bump(record.get("ai_ref"),
                                "trainings_completed")
            return "completed"
        except SitePause as pause:
            self._set_state(record, "paused", pause.reason_code)
            return f"paused:{pause.reason_code}"
        except SiteCancelled:
            self._result(job_id, "cancelled", None)
            return "cancelled"
        except SiteClaimLost:
            return "claim-lost"       # stop safely, send no result
        except Exception as exc:
            reason = getattr(exc, "site_reason", "internal_error")
            if reason not in FAIL_REASONS:
                reason = "internal_error"
            self._result(job_id, "failed", reason)
            return f"failed:{reason}"
        finally:
            self._control = None
            if record.get("state") not in ("paused",):
                self.jobs.remove(record["cli_job_ref"])
            try:
                self.client.send_sync(build_sync(
                    self.client.home, self.client.clock))
            except Exception:
                pass

    def _result(self, job_id, state, reason_code, summary=None):
        try:
            self.client.send_result(job_id, state, reason_code, summary)
        except SiteError as exc:
            if exc.status == 409:
                self.claim_lost = True


class HeartbeatLoop:
    """Background heartbeat while Odin / auto-run is on. Never blocks
    or breaks local work; picks up a waiting job when free."""

    def __init__(self, runner):
        self.runner = runner
        self._stop = threading.Event()
        self._thread = None
        self._busy = threading.Lock()

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="odin-site-heartbeat")
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _run(self):
        client = self.runner.client
        while not self._stop.is_set():
            wait = int(client.state().get("heartbeat_seconds") or 45)
            try:
                if client.connected():
                    # Daily full sync.
                    if client.state().get("last_sync_date") != \
                            _today(client.clock):
                        try:
                            client.send_sync(build_sync(
                                client.home, client.clock))
                        except Exception:
                            pass
                    data = self.runner.heartbeat_once()
                    if data.get("job_waiting") and \
                            self._busy.acquire(blocking=False):
                        try:
                            self.runner.run_once()
                        finally:
                            self._busy.release()
            except Exception:
                pass                  # offline: local work goes on
            self._stop.wait(max(5, wait))
