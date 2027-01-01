"""Odin Teacher Connector desktop popup window.

A small software-like window (about 900x640), NOT a full browser
tab. Clean black-and-white theme: black background, white text,
white/grey borders and buttons.

Order of preference:
1. tkinter desktop window (Python standard library; included with
   Python on Windows/macOS) - scrollable provider cards grouped
   Strong / Bulk / Search.
2. Browser app-mode window (Chrome/Edge --app=URL, 900x640) using
   the local token-protected web UI.
3. Normal browser tab (last resort).

`odin teacher setup --web` forces the web UI. All key storage,
encryption, quota and probing reuse teacherconnector.py - this
module only draws the window and forwards actions.
"""

import os
import shutil
import subprocess
import threading
import webbrowser
from pathlib import Path

try:
    from . import teacherconnector as tc
except ImportError:  # running as a loose script
    import teacherconnector as tc

WINDOW_SIZE = (900, 640)
WINDOW_TITLE = "Odin - Teacher Connector"

# Black-and-white theme (Srijeet: bnw, not gold/black).
THEME = {
    "bg": "#000000",
    "card_bg": "#111111",
    "border": "#444444",
    "text": "#ffffff",
    "muted": "#bbbbbb",
    "button_bg": "#ffffff",
    "button_fg": "#000000",
    "ghost_bg": "#222222",
    "ghost_fg": "#ffffff",
    "entry_bg": "#000000",
    "entry_fg": "#ffffff",
    "ok": "#ffffff",
    "warn": "#cccccc",
}

INTRO = ("Add strong teacher APIs you own. Odin groups them by task "
         "quality and trains through one unified interface. There is "
         "no weak fallback: if a group's quota ends, Odin pauses and "
         "asks you to add another strong teacher. Sign-in happens on "
         "the provider's own website in your browser - Odin only "
         "opens the right page and stores the key you paste here, "
         "encrypted on this PC only.")


# --- view model (headless-testable) ----------------------------------------
def signin_label(row):
    if row.get("google_signin") is True:
        return "Sign in with Google / get API key"
    if row.get("google_signin") is False:
        return "Get API key"
    return "Get API key (check sign-in options)"


def cards(home, legacy_key_path=None):
    """Grouped provider cards for the window, from connector status."""
    rows = tc.status(home, legacy_key_path)
    grouped = []
    for group in ("strong", "bulk", "search"):
        items = []
        for row in rows:
            if row["group"] != group:
                continue
            item = dict(row)
            item["signin_label"] = signin_label(row)
            item["models_text"] = ", ".join(row["models"]) or "search"
            item["status_text"] = row["state"] + (
                f" until {row['cooldown_until']}"
                if row.get("cooldown_until") else "")
            item["key_text"] = (
                f"Key: {row['masked']} | today: {row['day_requests']} "
                f"requests | total tokens: {row['tokens']}"
                if row["added"] else "")
            items.append(item)
        grouped.append({"group": group, "title": tc.GROUPS[group],
                        "items": items})
    return grouped


def save_key_action(home, pid, key, account_id=None,
                    legacy_key_path=None, opener=None):
    """Probe first, save only if the provider accepts the key."""
    result = tc.probe(home, pid, key=key, account_id=account_id,
                      legacy_key_path=legacy_key_path, opener=opener)
    if result.get("ok"):
        tc.set_key(home, pid, key or "", account_id=account_id,
                   legacy_key_path=legacy_key_path,
                   model=result.get("model"))
        note = result.get("note")
        result = dict(result, message="Saved. Teacher ready."
                      + (f" ({note})" if note else ""))
    else:
        result = dict(result, message="Not saved: "
                      + (result.get("error") or "check failed"))
    return result


def remove_key_action(home, pid, legacy_key_path=None):
    tc.remove_key(home, pid, legacy_key_path)
    return {"ok": True, "provider": pid, "message": "Key removed."}


# --- window mode selection ---------------------------------------------------
def tkinter_available(importer=None):
    try:
        if importer is not None:
            importer()
        else:
            import tkinter  # noqa: F401
        return True
    except Exception:
        return False


def find_app_browser(which=None, exists=None, environ=None,
                     platform=None):
    """Find Chrome/Edge/Chromium for app-mode, including the usual
    Windows install paths (browsers are rarely on PATH there)."""
    which = which or shutil.which
    exists = exists or (lambda p: Path(p).exists())
    environ = environ if environ is not None else os.environ
    for name in ("chrome", "google-chrome", "chromium", "msedge",
                 "microsoft-edge"):
        found = which(name)
        if found:
            return found
    candidates = []
    for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = environ.get(var)
        if base:
            candidates += [
                str(Path(base) / "Google/Chrome/Application/chrome.exe"),
                str(Path(base) / "Microsoft/Edge/Application/msedge.exe"),
            ]
    candidates += [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    ]
    for path in candidates:
        if exists(path):
            return path
    return None


def choose_window_mode(force_web=False, tk_ok=None, browser_path="auto"):
    """tkinter desktop popup first, then browser app-mode window,
    then a normal tab. --web skips the desktop window."""
    if not force_web:
        if tk_ok is None:
            tk_ok = tkinter_available()
        if tk_ok:
            return "tkinter"
    if browser_path == "auto":
        browser_path = find_app_browser()
    return "app" if browser_path else "tab"


# --- tkinter desktop window --------------------------------------------------
def build_window(home, legacy_key_path=None, opener=None, tk_module=None,
                 open_url=None):
    """Build (but do not mainloop) the small bnw desktop window.
    Returns the root widget. Split from mainloop for testing and
    screenshots."""
    if tk_module is None:
        import tkinter as tk_module
    tk = tk_module
    open_url = open_url or webbrowser.open
    t = THEME

    root = tk.Tk()
    root.title(WINDOW_TITLE)
    root.geometry(f"{WINDOW_SIZE[0]}x{WINDOW_SIZE[1]}")
    root.minsize(640, 460)
    root.configure(bg=t["bg"])

    header = tk.Frame(root, bg=t["bg"])
    header.pack(fill="x", padx=18, pady=(14, 4))
    tk.Label(header, text="ODIN", bg=t["bg"], fg=t["text"],
             font=("Segoe UI", 20, "bold")).pack(anchor="w")
    tk.Label(header, text="Teacher Connector", bg=t["bg"], fg=t["text"],
             font=("Segoe UI", 13, "bold")).pack(anchor="w")
    tk.Label(header, text=INTRO, bg=t["bg"], fg=t["muted"],
             font=("Segoe UI", 9), wraplength=850,
             justify="left").pack(anchor="w", pady=(4, 2))

    body = tk.Frame(root, bg=t["bg"])
    body.pack(fill="both", expand=True, padx=12, pady=6)
    canvas = tk.Canvas(body, bg=t["bg"], highlightthickness=0)
    scrollbar = tk.Scrollbar(body, orient="vertical",
                             command=canvas.yview)
    canvas.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)
    inner = tk.Frame(canvas, bg=t["bg"])
    window_id = canvas.create_window((0, 0), window=inner, anchor="nw")

    def _on_configure(_event=None):
        canvas.configure(scrollregion=canvas.bbox("all"))
        canvas.itemconfigure(window_id, width=canvas.winfo_width())

    inner.bind("<Configure>", _on_configure)
    canvas.bind("<Configure>", _on_configure)

    def _on_wheel(event):
        delta = -1 if getattr(event, "delta", 0) > 0 else 1
        if getattr(event, "num", None) == 4:
            delta = -1
        elif getattr(event, "num", None) == 5:
            delta = 1
        canvas.yview_scroll(delta, "units")

    for widget in (root, canvas, inner):
        widget.bind_all("<MouseWheel>", _on_wheel)
        widget.bind_all("<Button-4>", _on_wheel)
        widget.bind_all("<Button-5>", _on_wheel)

    entries = {}   # pid -> (key entry, account entry or None, msg label)
    state = {"refreshing": False}

    def refresh():
        if state["refreshing"]:
            return
        state["refreshing"] = True
        try:
            for child in list(inner.winfo_children()):
                child.destroy()
            entries.clear()
            for group in cards(home, legacy_key_path):
                tk.Label(inner, text=group["title"], bg=t["bg"],
                         fg=t["text"],
                         font=("Segoe UI", 11, "bold")).pack(
                             anchor="w", padx=6, pady=(14, 6))
                grid = tk.Frame(inner, bg=t["bg"])
                grid.pack(fill="x")
                grid.columnconfigure(0, weight=1, uniform="cards")
                grid.columnconfigure(1, weight=1, uniform="cards")
                for i, item in enumerate(group["items"]):
                    _card(grid, item, i)
            _on_configure()
        finally:
            state["refreshing"] = False

    def _card(grid, item, index):
        card = tk.Frame(grid, bg=t["card_bg"], highlightbackground=t["border"],
                        highlightthickness=1, padx=12, pady=10)
        card.grid(row=index // 2, column=index % 2, sticky="nsew",
                  padx=6, pady=6)
        title = tk.Frame(card, bg=t["card_bg"])
        title.pack(fill="x")
        tk.Label(title, text=item["label"], bg=t["card_bg"],
                 fg=t["text"],
                 font=("Segoe UI", 11, "bold")).pack(side="left")
        tk.Label(title, text=f"  {item['status_text']}  ",
                 bg=t["ghost_bg"], fg=t["text"],
                 font=("Segoe UI", 8, "bold")).pack(side="left", padx=6)
        tk.Label(card, text=item["models_text"], bg=t["card_bg"],
                 fg=t["muted"], font=("Segoe UI", 9),
                 wraplength=380, justify="left").pack(anchor="w", pady=(4, 0))
        tk.Label(card, text=item["free_note"], bg=t["card_bg"],
                 fg=t["muted"], font=("Segoe UI", 9),
                 wraplength=380, justify="left").pack(anchor="w")
        if item["key_text"]:
            tk.Label(card, text=item["key_text"], bg=t["card_bg"],
                     fg=t["muted"], font=("Segoe UI", 9),
                     wraplength=380, justify="left").pack(anchor="w")
        tk.Button(card, text=item["signin_label"], bg=t["button_bg"],
                  fg=t["button_fg"], activebackground=t["muted"],
                  relief="flat", font=("Segoe UI", 9, "bold"),
                  command=lambda u=item["get_key"]: open_url(u)).pack(
                      anchor="w", pady=(8, 2))
        account_entry = None
        if item["needs_account_id"]:
            account_entry = tk.Entry(card, bg=t["entry_bg"],
                                     fg=t["entry_fg"],
                                     insertbackground=t["text"],
                                     relief="solid", bd=1)
            account_entry.pack(fill="x", pady=3)
            _placeholder(account_entry, "Cloudflare account ID")
        key_entry = tk.Entry(card, bg=t["entry_bg"], fg=t["entry_fg"],
                             insertbackground=t["text"], show="*",
                             relief="solid", bd=1)
        key_entry.pack(fill="x", pady=3)
        msg = tk.Label(card, text="", bg=t["card_bg"], fg=t["ok"],
                       font=("Segoe UI", 9), wraplength=380,
                       justify="left")
        row = tk.Frame(card, bg=t["card_bg"])
        row.pack(anchor="w", pady=(4, 0))
        tk.Button(row, text="Check & save", bg=t["button_bg"],
                  fg=t["button_fg"], activebackground=t["muted"],
                  relief="flat", font=("Segoe UI", 9, "bold"),
                  command=lambda pid=item["id"]: _save(pid)).pack(side="left")
        if item["added"]:
            tk.Button(row, text="Remove key", bg=t["ghost_bg"],
                      fg=t["ghost_fg"], activebackground=t["border"],
                      relief="flat", font=("Segoe UI", 9),
                      command=lambda pid=item["id"]: _remove(pid)).pack(
                          side="left", padx=6)
        msg.pack(anchor="w", pady=(4, 0))
        entries[item["id"]] = (key_entry, account_entry, msg)

    def _placeholder(entry, text):
        entry.insert(0, text)
        entry.bind("<FocusIn>", lambda _e: (
            entry.delete(0, "end") if entry.get() == text else None))

    def _save(pid):
        key_entry, account_entry, msg = entries[pid]
        key = key_entry.get().strip()
        account = (account_entry.get().strip()
                   if account_entry is not None else None)
        if account == "Cloudflare account ID":
            account = None
        msg.configure(text="Checking key...")

        def work():
            result = save_key_action(
                home, pid, key, account_id=account,
                legacy_key_path=legacy_key_path, opener=opener)

            def done():
                if result.get("ok"):
                    refresh()
                else:
                    msg.configure(text=result["message"])
            root.after(0, done)

        threading.Thread(target=work, daemon=True).start()

    def _remove(pid):
        remove_key_action(home, pid, legacy_key_path)
        refresh()

    footer = tk.Frame(root, bg=t["bg"])
    footer.pack(fill="x", padx=18, pady=(2, 12))
    tk.Label(footer, text="Keys stay encrypted on this PC only. "
                          "Close this window when you are done.",
             bg=t["bg"], fg=t["muted"],
             font=("Segoe UI", 9)).pack(side="left")
    tk.Button(footer, text="Close", bg=t["button_bg"], fg=t["button_fg"],
              activebackground=t["muted"], relief="flat",
              font=("Segoe UI", 9, "bold"),
              command=root.destroy).pack(side="right")

    root.protocol("WM_DELETE_WINDOW", root.destroy)
    refresh()
    return root


def open_desktop_window(home, legacy_key_path=None, opener=None,
                        tk_module=None, open_url=None):
    """Open the small desktop popup and wait until it is closed.
    Clean close returns control to the terminal/menu."""
    root = build_window(home, legacy_key_path, opener,
                        tk_module=tk_module, open_url=open_url)
    root.mainloop()
    return {"mode": "tkinter", "closed": True}


# --- unified opener ------------------------------------------------------------
def open_teacher_window(home, legacy_key_path=None, opener=None,
                        force_web=False, browser_open=None, popen=None,
                        tk_module=None):
    """Open the Teacher Connector the way Srijeet asked: a small
    popup window like desktop software. Returns a dict describing
    what opened; for web modes it also carries (server, url) so the
    caller can wait and shut the local server down."""
    mode = choose_window_mode(
        force_web=force_web,
        tk_ok=None if tk_module is None else True)
    if mode == "tkinter":
        try:
            return open_desktop_window(home, legacy_key_path, opener,
                                       tk_module=tk_module)
        except Exception:
            mode = choose_window_mode(force_web=True)
    server, url, _token = tc.make_server(home, legacy_key_path, opener)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if browser_open is not None:
        browser_open(url)
        return {"mode": mode, "server": server, "url": url}
    if mode == "app":
        browser = find_app_browser()
        launch = popen or subprocess.Popen
        try:
            launch([browser, f"--app={url}",
                    f"--window-size={WINDOW_SIZE[0]},{WINDOW_SIZE[1]}"])
            return {"mode": "app", "server": server, "url": url}
        except Exception:
            mode = "tab"
    webbrowser.open(url)
    return {"mode": "tab", "server": server, "url": url}
