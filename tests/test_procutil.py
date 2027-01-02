"""Regression tests for the Windows cp1252 subprocess crash.

On a cp1252 Windows PC, subprocess text mode used to decode llama.cpp's
UTF-8 output with cp1252 and die in the reader thread on byte 0x81
(UnicodeDecodeError) during `odin audit`. odin.procutil must force
UTF-8/replace for every text-mode child, whatever the locale says.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from odin import procutil

# Child emits raw bytes: an invalid UTF-8 byte (0x81, the audit crash),
# plus real UTF-8 glyphs Odin prints (◆ ✓) and Devanagari-free Hinglish.
CHILD = (
    "import sys; "
    "sys.stdout.buffer.write(b'answer \\x81 \\xe2\\x97\\x86 \\xe2\\x9c\\x93 done\\n'); "
    "sys.stdout.buffer.flush()"
)


class ProcutilEncodingTest(unittest.TestCase):
    def test_prepare_forces_utf8_replace_over_locale(self):
        kwargs = procutil._prepare({"text": True, "capture_output": True})
        self.assertEqual(kwargs["encoding"], "utf-8")
        self.assertEqual(kwargs["errors"], "replace")
        # Even a caller asking for the legacy code page gets UTF-8/replace.
        kwargs = procutil._prepare(
            {"text": True, "encoding": "cp1252", "errors": "strict"})
        self.assertEqual(kwargs["encoding"], "utf-8")
        self.assertEqual(kwargs["errors"], "replace")

    def test_child_env_forces_utf8(self):
        env = procutil.child_env({"PATH": os.environ.get("PATH", "")})
        self.assertEqual(env["PYTHONUTF8"], "1")
        self.assertEqual(env["PYTHONIOENCODING"], "utf-8")

    def test_run_text_survives_invalid_bytes(self):
        out = procutil.run([sys.executable, "-c", CHILD],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0)
        self.assertIn("\ufffd", out.stdout)      # 0x81 replaced, no crash
        self.assertIn("◆", out.stdout)
        self.assertIn("✓", out.stdout)
        self.assertIn("done", out.stdout)

    def test_check_output_text_survives_invalid_bytes(self):
        text = procutil.check_output([sys.executable, "-c", CHILD],
                                     text=True, timeout=30)
        self.assertIn("done", text)

    def test_popen_text_iteration_survives_invalid_bytes(self):
        proc = procutil.popen([sys.executable, "-c", CHILD],
                              stdout=procutil.subprocess.PIPE, text=True)
        lines = list(proc.stdout)
        proc.stdout.close()
        proc.wait(timeout=30)
        self.assertTrue(any("done" in line for line in lines))

    def test_binary_pipe_stays_binary(self):
        # Microphone/ffmpeg frames must remain bytes, never decoded.
        out = procutil.run([sys.executable, "-c", CHILD],
                           capture_output=True, timeout=30)
        self.assertIsInstance(out.stdout, bytes)
        self.assertIn(b"\x81", out.stdout)

    def test_decode_helper(self):
        self.assertEqual(procutil.decode(b"a\x81b"), "a\ufffdb")
        self.assertEqual(procutil.decode(None), "")
        self.assertEqual(procutil.decode("already text"), "already text")


if __name__ == "__main__":
    unittest.main()


class ChildEnvEdgeCasesTest(unittest.TestCase):
    def test_none_values_are_dropped_not_passed_to_child(self):
        from odin.procutil import child_env, decode
        env = child_env({"KEEP": "1", "DROP": None, "NUM": 7})
        self.assertEqual(env["KEEP"], "1")
        self.assertNotIn("DROP", env)
        self.assertEqual(env["NUM"], "7")
        self.assertEqual(env["PYTHONUTF8"], "1")
        self.assertEqual(decode(bytearray(b"hi")), "hi")
        self.assertEqual(decode(None), "")
