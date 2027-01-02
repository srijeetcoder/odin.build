"""Odin fully auto-run: one-time `odin auto on`, then everything itself.

Hourly + at logon, in the background, Odin:
  1. self-updates from GitHub when a new build exists (the new build is
     used from the NEXT run - a run never swaps its own code mid-flight),
  2. cloud self-learn syncs every enabled AI (pull cloud learning +
     adapter), merges the adapter locally, audits accept/rollback,
  3. auto-updates the deployed AI (Railway redeploy + health + rollback)
     when an accepted change lands,
  4. retries with backoff, never overlaps itself (lock file), logs every
     run and notifies on finish/failure.

Scheduler: Windows Task Scheduler (hourly + logon), macOS launchd
(StartInterval + RunAtLoad), Linux systemd user timer. No secrets are
read or written here; sync/deploy reuse the existing flows.
"""
import json
import os
import platform
import re
import subprocess
import getpass
from xml.sax.saxutils import escape as _xml_escape
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from . import procutil
except ImportError:
    import procutil

TASK_HOURLY = "OdinAutoRun"
TASK_LOGON = "OdinAutoRunLogon"
LAUNCH_LABEL = "com.odin.auto"
SYSTEMD_UNIT = "odin-auto"
RAW_CLI_URL = ("https://raw.githubusercontent.com/srijeetcoder/"
               "odin.build/main/odin/cli.py")
PIP_GIT_URL = "git+https://github.com/srijeetcoder/odin.build.git"
LOCK_STALE_SECONDS = 2 * 3600
LOG_MAX_BYTES = 1_000_000


def _home(home=None):
    if home:
        return Path(home)
    env = os.environ.get("ODIN_HOME")
    return Path(env).expanduser() if env else Path.home() / ".odin"


def _now():
    return datetime.now(timezone.utc)


def config_path(home=None):
    return _home(home) / "auto.json"


def load_config(home=None):
    path = config_path(home)
    if path.is_file():
        try:
            cfg = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(cfg, dict):
                return cfg
        except Exception:
            pass
    return {"enabled": False, "prompted": False, "interval_hours": 1,
            "self_update": True, "last_run_at": None, "last_result": None,
            "failures": 0, "backoff_until": None, "build": None}


def save_config(cfg, home=None):
    path = config_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return cfg


def log_path(home=None):
    return _home(home) / "logs" / "auto.log"


def log(home, message):
    path = log_path(home)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_file() and path.stat().st_size > LOG_MAX_BYTES:
            path.replace(path.with_suffix(".log.1"))
        stamp = _now().strftime("%Y-%m-%d %H:%M:%S UTC")
        with path.open("a", encoding="utf-8") as fh:
            fh.write(f"[{stamp}] {message}\n")
    except Exception:
        pass


def read_logs(home=None, lines=40):
    path = log_path(home)
    if not path.is_file():
        return []
    try:
        try:
            count = int(lines)
        except (TypeError, ValueError):
            count = 40
        return path.read_text(encoding="utf-8", errors="ignore") \
                   .splitlines()[-max(1, count):]
    except Exception:
        return []


# --------------------------------------------------------------------- lock
class AutoLock:
    """One auto run at a time. A lock older than LOCK_STALE_SECONDS is
    treated as crashed and stolen, so a dead run never blocks forever."""

    def __init__(self, home=None):
        self.path = _home(home) / "auto.lock"
        self.acquired = False

    def acquire(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, json.dumps(
                    {"pid": os.getpid(), "at": _now().isoformat()}).encode())
                os.close(fd)
                self.acquired = True
                return True
            except FileExistsError:
                try:
                    age = time.time() - self.path.stat().st_mtime
                except Exception:
                    age = LOCK_STALE_SECONDS + 1
                if age <= LOCK_STALE_SECONDS:
                    return False
                try:
                    self.path.unlink()
                except Exception:
                    return False
        return False

    def release(self):
        if self.acquired:
            try:
                self.path.unlink()
            except Exception:
                pass
            self.acquired = False

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()
        return False


# ---------------------------------------------------------------- scheduler
def _pythonw():
    exe = Path(sys.executable or "python")
    if platform.system() == "Windows":
        candidate = exe.with_name("pythonw.exe")
        if candidate.is_file():
            return str(candidate)
    return str(exe)


def runner_command():
    """Command the scheduler runs. ODIN_HOME is baked in only when set,
    so a custom home keeps working in the background."""
    cmd = [_pythonw(), "-m", "odin.cli", "auto", "run-now", "--background"]
    return cmd


def _run(cmd, runner=None):
    if runner is not None:
        return runner(cmd)
    # Always capture: schtasks/launchctl/systemctl print SUCCESS/ERROR/
    # XML/tables that must never leak into Odin's clean summary. Callers
    # surface the exact captured error only when a step actually fails.
    return procutil.run(cmd, timeout=120, capture_output=True, text=True)


def _ok(result):
    return getattr(result, "returncode", 1) == 0


def _schtasks_error(result):
    text = ((getattr(result, "stderr", "") or "") + "\n" +
            (getattr(result, "stdout", "") or "")).strip()
    lines = [ln.strip() for ln in text.splitlines()
             if ln.strip() and "SUCCESS" not in ln.upper()]
    return "; ".join(lines)[:300] or f"exit code {getattr(result,'returncode','?')}"


def _windows_task_xml(cmd, env_home=""):
    """ONE user-level task with hourly + logon triggers. The old two-task
    approach failed on real Windows: /SC ONLOGON demands admin (Access is
    denied) while HOURLY succeeded, so auto-on reported failure. A single
    XML task for the current user (InteractiveToken, LeastPrivilege) needs
    no admin and replaces any existing OdinAutoRun idempotently (/F)."""
    user = _xml_escape(getpass.getuser() or "")
    if env_home:
        command = "cmd.exe"
        arguments = '/c "set ODIN_HOME={}&& {}"'.format(
            env_home, " ".join(f'"{p}"' if " " in p else p for p in cmd))
    else:
        command, arguments = cmd[0], " ".join(
            f'"{p}"' if " " in p else p for p in cmd[1:])
    start = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Odin auto-run: hourly + logon sync, merge, deploy</Description></RegistrationInfo>
  <Triggers>
    <LogonTrigger><Enabled>true</Enabled><UserId>{user}</UserId></LogonTrigger>
    <TimeTrigger><Enabled>true</Enabled><StartBoundary>{start}</StartBoundary>
      <Repetition><Interval>PT1H</Interval><StopAtDurationEnd>false</StopAtDurationEnd></Repetition>
    </TimeTrigger>
  </Triggers>
  <Principals><Principal id="Author"><UserId>{user}</UserId>
    <LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel>
  </Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled><Hidden>false</Hidden>
    <ExecutionTimeLimit>PT2H</ExecutionTimeLimit>
  </Settings>
  <Actions Context="Author"><Exec>
    <Command>{_xml_escape(command)}</Command>
    <Arguments>{_xml_escape(arguments)}</Arguments>
  </Exec></Actions>
</Task>
"""


def _install_windows(home, cmd, env_home, runner):
    """Returns (ok, detail, partial). Partial = hourly task live but the
    logon trigger could not be installed; auto-run still counts as ON."""
    xml_path = _home(home) / "auto-task.xml"
    try:
        xml_path.parent.mkdir(parents=True, exist_ok=True)
        # schtasks /XML expects UTF-16.
        xml_path.write_text(_windows_task_xml(cmd, env_home),
                            encoding="utf-16")
    except Exception as exc:
        return False, f"could not write task XML: {exc}", False
    create = _run(["schtasks", "/Create", "/TN", TASK_HOURLY,
                   "/XML", str(xml_path), "/F"], runner)
    if _ok(create):
        # Clean the legacy second task if an older build made one.
        _run(["schtasks", "/Delete", "/TN", TASK_LOGON, "/F"], runner)
        query = _run(["schtasks", "/Query", "/TN", TASK_HOURLY, "/XML"],
                     runner)
        if _ok(query):
            return True, ("Windows Task Scheduler: OdinAutoRun every hour "
                          "+ at logon (one user-level task, no admin)"), False
        return True, ("Windows Task Scheduler: OdinAutoRun created; verify "
                      f"query failed: {_schtasks_error(query)}"), True
    # Fallback: hourly-only task (known to work without admin) so auto-run
    # still works; report the exact XML failure, never a generic one.
    tr = " ".join(f'"{part}"' if " " in part else part for part in cmd)
    if env_home:
        tr = f'cmd /c "set ODIN_HOME={env_home}&& {tr}"'
    hourly = _run(["schtasks", "/Create", "/TN", TASK_HOURLY, "/TR", tr,
                   "/F", "/SC", "HOURLY", "/MO", "1"], runner)
    if _ok(hourly):
        query = _run(["schtasks", "/Query", "/TN", TASK_HOURLY], runner)
        if _ok(query):
            return True, ("Windows Task Scheduler: OdinAutoRun every hour "
                          "(logon trigger not installed: "
                          f"{_schtasks_error(create)})"), True
    return False, (f"schtasks failed: {_schtasks_error(create)}; hourly "
                   f"fallback: {_schtasks_error(hourly)}"), False


def install_scheduler(home=None, runner=None, system=None):
    """Install hourly + logon background runs. Returns (ok, detail)."""
    system = system or platform.system()
    cmd = runner_command()
    env_home = os.environ.get("ODIN_HOME", "")
    if system == "Windows":
        return _install_windows(home, cmd, env_home, runner)
    if system == "Darwin":
        plist_dir = Path.home() / "Library" / "LaunchAgents"
        plist_dir.mkdir(parents=True, exist_ok=True)
        plist = plist_dir / f"{LAUNCH_LABEL}.plist"
        args_xml = "".join(f"    <string>{p}</string>\n" for p in cmd)
        env_xml = (f"  <key>EnvironmentVariables</key>\n  <dict>\n"
                   f"    <key>ODIN_HOME</key><string>{env_home}</string>\n"
                   f"  </dict>\n") if env_home else ""
        plist.write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<plist version="1.0">\n<dict>\n'
            f"  <key>Label</key><string>{LAUNCH_LABEL}</string>\n"
            "  <key>ProgramArguments</key>\n  <array>\n"
            f"{args_xml}  </array>\n{env_xml}"
            "  <key>StartInterval</key><integer>3600</integer>\n"
            "  <key>RunAtLoad</key><true/>\n"
            "</dict>\n</plist>\n", encoding="utf-8")
        _run(["launchctl", "unload", str(plist)], runner)
        result = _run(["launchctl", "load", str(plist)], runner)
        if _ok(result):
            return True, "launchd: every hour + at login", False
        return False, ("launchctl load failed: " +
                       (getattr(result, "stderr", "") or "")[:160]), False
    # Linux: systemd user timer (hourly + shortly after boot/login)
    unit_dir = Path.home() / ".config" / "systemd" / "user"
    unit_dir.mkdir(parents=True, exist_ok=True)
    exec_line = " ".join(f'"{p}"' if " " in p else p for p in cmd)
    env_line = f"Environment=ODIN_HOME={env_home}\n" if env_home else ""
    (unit_dir / f"{SYSTEMD_UNIT}.service").write_text(
        "[Unit]\nDescription=Odin auto-run (sync, merge, deploy)\n\n"
        "[Service]\nType=oneshot\n"
        f"{env_line}ExecStart={exec_line}\n", encoding="utf-8")
    (unit_dir / f"{SYSTEMD_UNIT}.timer").write_text(
        "[Unit]\nDescription=Run Odin auto-run every hour\n\n"
        "[Timer]\nOnBootSec=5min\nOnUnitActiveSec=1h\nPersistent=true\n\n"
        "[Install]\nWantedBy=timers.target\n", encoding="utf-8")
    _run(["systemctl", "--user", "daemon-reload"], runner)
    result = _run(["systemctl", "--user", "enable", "--now",
                   f"{SYSTEMD_UNIT}.timer"], runner)
    if _ok(result):
        return True, "systemd user timer: every hour + after login", False
    return False, ("systemctl --user enable failed: " +
                   (getattr(result, "stderr", "") or "")[:160] +
                   " (units written; enable manually if no user session)")


def remove_scheduler(runner=None, system=None):
    system = system or platform.system()
    if system == "Windows":
        for name in (TASK_HOURLY, TASK_LOGON):
            _run(["schtasks", "/Delete", "/TN", name, "/F"], runner)
        return True, "Windows tasks removed"
    if system == "Darwin":
        plist = Path.home() / "Library" / "LaunchAgents" / f"{LAUNCH_LABEL}.plist"
        _run(["launchctl", "unload", str(plist)], runner)
        try:
            plist.unlink()
        except Exception:
            pass
        return True, "launchd agent removed"
    _run(["systemctl", "--user", "disable", "--now",
          f"{SYSTEMD_UNIT}.timer"], runner)
    unit_dir = Path.home() / ".config" / "systemd" / "user"
    for suffix in (".service", ".timer"):
        try:
            (unit_dir / f"{SYSTEMD_UNIT}{suffix}").unlink()
        except Exception:
            pass
    _run(["systemctl", "--user", "daemon-reload"], runner)
    return True, "systemd user timer removed"


def scheduler_status(runner=None, system=None):
    system = system or platform.system()
    try:
        if system == "Windows":
            result = _run(["schtasks", "/Query", "/TN", TASK_HOURLY], runner)
            return _ok(result), "Windows Task Scheduler (hourly + logon)"
        if system == "Darwin":
            result = _run(["launchctl", "list", LAUNCH_LABEL], runner)
            return _ok(result), "launchd (hourly + login)"
        result = _run(["systemctl", "--user", "is-enabled",
                       f"{SYSTEMD_UNIT}.timer"], runner)
        return _ok(result), "systemd user timer (hourly + login)"
    except Exception as exc:
        return False, f"scheduler check failed: {exc}"


# --------------------------------------------------------------- self-update
def remote_build(fetch=None):
    """BUILD stamp of the newest Odin on GitHub, or None offline."""
    try:
        if fetch is not None:
            text = fetch(RAW_CLI_URL)
        else:
            req = urllib.request.Request(
                RAW_CLI_URL, headers={"User-Agent": "odin-auto"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                text = resp.read(200_000).decode("utf-8", "ignore")
        match = re.search(r'^BUILD\s*=\s*"([^"]+)"', text or "", re.M)
        return match.group(1) if match else None
    except Exception:
        return None


def self_update(current_build, home=None, fetch=None, runner=None):
    """Install a newer Odin build if GitHub has one. The caller stops the
    current run afterwards: the new build serves from the next run, so a
    run never swaps its own code mid-flight."""
    newest = remote_build(fetch=fetch)
    if not newest:
        return {"checked": False, "updated": False,
                "note": "update check skipped (offline)"}
    if newest == current_build:
        return {"checked": True, "updated": False, "build": newest,
                "note": f"Odin is up to date (build {newest})"}
    log(home, f"New Odin build {newest} (current {current_build}); updating")
    result = _run([sys.executable, "-m", "pip", "install", "--upgrade",
                   PIP_GIT_URL], runner)
    if _ok(result):
        log(home, f"Updated to build {newest}; it serves from the next run")
        return {"checked": True, "updated": True, "build": newest,
                "note": f"Updated Odin to build {newest} (next run uses it)"}
    detail = (getattr(result, "stderr", "") or "")[-300:]
    log(home, f"Self-update failed, keeping build {current_build}: {detail}")
    return {"checked": True, "updated": False, "build": newest,
            "note": "self-update failed; current build keeps running",
            "error": detail}


# ------------------------------------------------------------------- notify
def notify(title, message, runner=None, system=None):
    """Best-effort desktop notification; never raises."""
    system = system or platform.system()
    try:
        if system == "Windows":
            script = (
                "Add-Type -AssemblyName System.Windows.Forms;"
                "$n=New-Object System.Windows.Forms.NotifyIcon;"
                "$n.Icon=[System.Drawing.SystemIcons]::Information;"
                "$n.Visible=$true;"
                f"$n.ShowBalloonTip(8000,'{title}','{message}',"
                "[System.Windows.Forms.ToolTipIcon]::Info);"
                "Start-Sleep -Seconds 9;$n.Dispose()")
            _run(["powershell", "-NoProfile", "-WindowStyle", "Hidden",
                  "-Command", script], runner)
        elif system == "Darwin":
            _run(["osascript", "-e",
                  f'display notification "{message}" with title "{title}"'],
                 runner)
        else:
            _run(["notify-send", title, message], runner)
        return True
    except Exception:
        return False


# ------------------------------------------------------------------- runner
def enabled_ais(home=None):
    """Topics with cloud self-learning enabled (the AIs auto-run syncs)."""
    folder = _home(home) / "self-learn"
    topics = []
    if folder.is_dir():
        for path in sorted(folder.glob("*-cloud.json")):
            try:
                cfg = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if cfg.get("enabled") and cfg.get("topic"):
                topics.append(cfg["topic"])
    return topics


def upgrade_schemas(home=None):
    """Auto-upgrade every existing AI to neural schema v2 + universal
    core (idempotent; topic graft preserved). Returns AIs upgraded."""
    try:
        from . import schema as _schema
    except ImportError:
        import schema as _schema
    home = _home(home)
    upgraded = 0
    topics_dir = home / "topics"
    if topics_dir.is_dir():
        for folder in sorted(topics_dir.iterdir()):
            if not folder.is_dir():
                continue
            graph_path = folder / "knowledge-graph.json"
            proj = {}
            try:
                proj = json.loads((folder / "project.json").read_text(
                    encoding="utf-8"))
            except Exception:
                pass
            graph = {}
            if graph_path.is_file():
                try:
                    graph = json.loads(graph_path.read_text(encoding="utf-8"))
                except Exception:
                    graph = {}
            before = _schema.core_hash(_schema.migrate(graph)) \
                if graph.get("nodes") else ""
            graph = _schema.graft(graph, folder.name,
                                  proj.get("model", ""))
            if before != graph["universal"]["hash"] or \
                    not graph_path.is_file():
                upgraded += 1
            graph_path.write_text(json.dumps(
                {"topic": folder.name, **graph}, ensure_ascii=False),
                encoding="utf-8")
    return upgraded


def run_once(home=None, current_build="", sync_fn=None, update_fn=None,
             notify_fn=None, sleep_fn=None, force=False, background=False):
    """One full auto pass. sync_fn(topic) does cloud sync + local merge +
    audit accept/rollback + deploy auto-update for one AI (cli wires the
    real flow; tests inject a fake)."""
    home = _home(home)
    cfg = load_config(home)
    if not cfg.get("enabled") and not force:
        return {"ran": False, "reason": "auto-run is off (odin auto on)"}
    if not force and cfg.get("backoff_until"):
        try:
            until = datetime.fromisoformat(cfg["backoff_until"])
            if _now() < until:
                log(home, f"Skipping: backing off until {cfg['backoff_until']}")
                return {"ran": False, "reason": "backing off after failures",
                        "backoff_until": cfg["backoff_until"]}
        except Exception:
            pass
    lock = AutoLock(home)
    if not lock.acquire():
        log(home, "Skipping: another auto run is already in progress")
        return {"ran": False, "reason": "another auto run in progress"}
    sleep_fn = sleep_fn or time.sleep
    notify_fn = notify_fn or (lambda t, m: notify(t, m))
    summary = {"ran": True, "updated": False, "synced": [], "failed": []}
    try:
        log(home, "Auto run started")
        if cfg.get("self_update", True):
            update = (update_fn or
                      (lambda: self_update(current_build, home=home)))()
            summary["update"] = update
            log(home, update.get("note", "update check done"))
            if update.get("updated"):
                # New code serves from the next run; never swap mid-run.
                summary["updated"] = True
                cfg["build"] = update.get("build")
                cfg["last_run_at"] = _now().isoformat()
                cfg["last_result"] = "updated Odin; sync runs next pass"
                cfg["failures"] = 0
                cfg["backoff_until"] = None
                save_config(cfg, home)
                notify_fn("Odin", "Odin updated itself; "
                                  "sync continues next run.")
                return summary
        summary["schema_upgraded"] = upgrade_schemas(home)
        if summary["schema_upgraded"]:
            log(home, f"Neural schema upgraded for "
                      f"{summary['schema_upgraded']} AI(s)")
        for topic in enabled_ais(home):
            last_error = None
            for attempt in range(3):
                try:
                    log(home, f"Syncing {topic} (attempt {attempt + 1}/3): "
                              "cloud pull, local merge, audit, deploy")
                    if sync_fn is not None:
                        sync_fn(topic)
                    summary["synced"].append(topic)
                    log(home, f"Synced {topic}")
                    last_error = None
                    break
                except Exception as exc:
                    last_error = str(exc)[:300]
                    log(home, f"Sync {topic} failed: {last_error}")
                    if attempt < 2:
                        sleep_fn(30 * (4 ** attempt))  # 30s, then 120s
            if last_error:
                summary["failed"].append({"topic": topic,
                                          "error": last_error})
        cfg["last_run_at"] = _now().isoformat()
        if summary["failed"]:
            cfg["failures"] = int(cfg.get("failures") or 0) + 1
            wait_hours = min(6, 2 ** (cfg["failures"] - 1))
            cfg["backoff_until"] = (_now() +
                                    timedelta(hours=wait_hours)).isoformat()
            cfg["last_result"] = (
                f"{len(summary['synced'])} synced, "
                f"{len(summary['failed'])} failed; retry after backoff")
            notify_fn("Odin auto-run",
                      f"{len(summary['failed'])} AI sync failed; "
                      "Odin retries automatically. See: odin auto logs")
        else:
            cfg["failures"] = 0
            cfg["backoff_until"] = None
            cfg["last_result"] = (f"{len(summary['synced'])} AI(s) synced, "
                                  "merged and deployed if changed")
            if summary["synced"]:
                notify_fn("Odin auto-run",
                          f"{len(summary['synced'])} AI(s) synced and "
                          "up to date.")
        save_config(cfg, home)
        log(home, f"Auto run done: {cfg['last_result']}")
        summary["result"] = cfg["last_result"]
        return summary
    finally:
        lock.release()


def turn_on(home=None, runner=None, system=None, current_build=""):
    ok, detail, partial = install_scheduler(home=home, runner=runner,
                                            system=system)
    cfg = load_config(home)
    cfg["enabled"] = bool(ok)
    cfg["scheduler_partial"] = bool(partial)
    cfg["prompted"] = True
    if current_build:
        cfg["build"] = current_build
    save_config(cfg, home)
    log(home, f"Auto-run {'ON' if ok else 'setup failed'}: {detail}")
    return {"enabled": bool(ok), "detail": detail, "partial": bool(partial),
            "ais": enabled_ais(home)}


def turn_off(home=None, runner=None, system=None):
    ok, detail = remove_scheduler(runner=runner, system=system)
    cfg = load_config(home)
    cfg["enabled"] = False
    cfg["prompted"] = True
    save_config(cfg, home)
    log(home, f"Auto-run OFF: {detail}")
    return {"enabled": False, "detail": detail}


def status(home=None, runner=None, system=None):
    cfg = load_config(home)
    installed, detail = scheduler_status(runner=runner, system=system)
    return {"enabled": bool(cfg.get("enabled")),
            "scheduler_installed": installed, "scheduler": detail,
            "interval_hours": cfg.get("interval_hours", 1),
            "self_update": cfg.get("self_update", True),
            "ais": enabled_ais(home),
            "last_run_at": cfg.get("last_run_at"),
            "last_result": cfg.get("last_result"),
            "failures": cfg.get("failures", 0),
            "backoff_until": cfg.get("backoff_until"),
            "build": cfg.get("build"),
            "scheduler_partial": bool(cfg.get("scheduler_partial")),
            "log": str(log_path(home))}
