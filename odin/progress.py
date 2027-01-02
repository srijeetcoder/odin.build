"""One beautiful loading bar for every time-taking Odin process.

Pip-style, single colour (Odin gold), one line that redraws in place:
stage, bar, percent, elapsed, estimated time remaining. Internal
subprocess/log noise never reaches the terminal - it goes to a log
file, and only shows live with --verbose / ODIN_VERBOSE=1.
"""
import os
import sys
import time

GOLD = "\033[38;5;220m"
RESET = "\033[0m"


def verbose():
    return os.getenv("ODIN_VERBOSE", "").strip().lower() in (
        "1", "true", "yes")


def color_enabled(stream=None):
    """Gold colour only on a real terminal, honouring NO_COLOR and
    TERM=dumb so piped logs and colour-blind-friendly setups stay
    plain text (https://no-color.org)."""
    if os.getenv("NO_COLOR") is not None:
        return False
    if os.getenv("TERM", "").strip().lower() == "dumb":
        return False
    stream = stream or sys.stderr
    return bool(getattr(stream, "isatty", lambda: False)())


def fmt_time(seconds):
    seconds = max(0, int(seconds or 0))
    if seconds < 60:
        return "%ds" % seconds
    if seconds < 3600:
        return "%dm %02ds" % (seconds // 60, seconds % 60)
    return "%dh %02dm" % (seconds // 3600, (seconds % 3600) // 60)


class ProgressBar:
    """total units, update(done, stage). ETA from observed rate."""

    def __init__(self, total, stage="Working", stream=None, width=32,
                 enabled=True):
        self.total = max(1, int(total or 1))
        self.done = 0
        self.stage = stage
        self.stream = stream or sys.stderr
        self.width = width
        self.enabled = enabled and not verbose()
        self.started = time.time()
        self._last_draw = 0.0
        self._tty = bool(getattr(self.stream, "isatty", lambda: False)())

    def eta_seconds(self):
        elapsed = time.time() - self.started
        if self.done <= 0:
            return None
        rate = self.done / max(elapsed, 0.001)
        return max(0.0, (self.total - self.done) / rate)

    def line(self):
        done = max(0, min(self.total, self.done))
        pct = min(100, int(100 * done / self.total))
        filled = max(0, min(self.width,
                            int(self.width * done / self.total)))
        bar = "━" * filled + "─" * (self.width - filled)
        eta = self.eta_seconds()
        eta_text = ("ETA " + fmt_time(eta)) if eta is not None else "ETA ..."
        gold, reset = (GOLD, RESET) if color_enabled(self.stream) \
            else ("", "")
        return ("%s%s%s %s %d%%  %s elapsed  %s" % (
            gold, self.stage, reset, bar, pct,
            fmt_time(time.time() - self.started), eta_text))

    def draw(self, force=False):
        if not self.enabled:
            return
        now = time.time()
        if not force and now - self._last_draw < 0.12:
            return
        self._last_draw = now
        text = self.line()
        if self._tty:
            self.stream.write("\r\033[K  " + text)
        elif force or self.done >= self.total:
            self.stream.write("  " + text + "\n")
        self.stream.flush()

    def update(self, done=None, stage=None, advance=0):
        if stage:
            self.stage = stage
        if done is not None:
            self.done = max(0, min(self.total, int(done)))
        if advance:
            self.done = max(0, min(self.total, self.done + advance))
        self.draw(force=self.done >= self.total)
        return self

    def finish(self, stage=None):
        self.done = self.total
        if stage:
            self.stage = stage
        if self.enabled:
            text = self.line()
            if self._tty:
                self.stream.write("\r\033[K  " + text + "\n")
            else:
                self.stream.write("  " + text + "\n")
            self.stream.flush()
        return self

    def __enter__(self):
        self.draw(force=True)
        return self

    def __exit__(self, *exc):
        self.finish()
        return False


def run_quiet(cmd, log_path=None, timeout=None, **kwargs):
    """Run a subprocess hiding its output (log file / --verbose only)."""
    from . import procutil
    result = procutil.run(cmd, timeout=timeout, **kwargs)
    output = (getattr(result, "stdout", "") or "") + \
        (getattr(result, "stderr", "") or "")
    if output:
        if verbose():
            sys.stderr.write(output)
        elif log_path:
            try:
                log_path.parent.mkdir(parents=True, exist_ok=True)
                with log_path.open("a", encoding="utf-8") as fh:
                    fh.write(output)
            except OSError:
                pass
    return result
