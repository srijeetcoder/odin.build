"""Subprocess helpers that never crash on legacy Windows code pages.

On Windows, Python's subprocess text mode decodes child output with the
locale encoding (cp1252 on many PCs). llama.cpp and other tools emit UTF-8,
so a byte like 0x81 raises UnicodeDecodeError inside subprocess's reader
thread and the whole answer is lost. Every child process Odin starts goes
through here instead:

- text mode always decodes UTF-8 with errors="replace" (never strict,
  never the locale code page);
- child processes inherit PYTHONUTF8=1 / PYTHONIOENCODING=utf-8 so Python
  children (pip, colab/kaggle CLIs, audit code) also speak UTF-8;
- binary pipes stay binary (microphone/ffmpeg audio frames are bytes and
  must not be decoded at all).
"""
import os
import subprocess


def child_env(env=None):
    """Environment for a child process: caller's env plus UTF-8 forcing."""
    merged = {k: str(v) for k, v in
              dict(os.environ if env is None else env).items()
              if v is not None}
    merged["PYTHONUTF8"] = "1"
    merged["PYTHONIOENCODING"] = "utf-8"
    return merged


def _prepare(kwargs):
    kwargs = dict(kwargs)
    kwargs["env"] = child_env(kwargs.get("env"))
    text_mode = bool(kwargs.get("text") or kwargs.get("universal_newlines")
                     or kwargs.get("encoding"))
    if text_mode:
        kwargs["text"] = True
        kwargs.pop("universal_newlines", None)
        kwargs["encoding"] = "utf-8"
        kwargs["errors"] = "replace"
    return kwargs


def run(*args, **kwargs):
    return subprocess.run(*args, **_prepare(kwargs))


def popen(*args, **kwargs):
    return subprocess.Popen(*args, **_prepare(kwargs))


def check_output(*args, **kwargs):
    return subprocess.check_output(*args, **_prepare(kwargs))


def check_call(*args, **kwargs):
    return subprocess.check_call(*args, **_prepare(kwargs))


def decode(data):
    """Decode captured child bytes as UTF-8, replacing invalid bytes."""
    if data is None:
        return ""
    if isinstance(data, str):
        return data
    return bytes(data).decode("utf-8", "replace")
