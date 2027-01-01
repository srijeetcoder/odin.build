import io
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from odin import cli


class FakeTTY(io.StringIO):
    def isatty(self):
        return True


class FreshWindowTests(unittest.TestCase):
    def run_clear(self, stdout, stdin, env=None):
        with mock.patch.object(cli.sys, "stdout", stdout), \
             mock.patch.object(cli.sys, "stdin", stdin), \
             mock.patch.dict(os.environ, env or {}, clear=False):
            if env is None:
                os.environ.pop("ODIN_NO_CLEAR", None)
            cli.clear_screen()
        return stdout.getvalue()

    def test_interactive_clears_to_top(self):
        out = self.run_clear(FakeTTY(), FakeTTY())
        self.assertEqual(out, "\033[2J\033[H")

    def test_piped_output_no_clear(self):
        out = self.run_clear(io.StringIO(), FakeTTY())
        self.assertEqual(out, "")

    def test_piped_input_no_clear(self):
        out = self.run_clear(FakeTTY(), io.StringIO())
        self.assertEqual(out, "")

    def test_opt_out(self):
        out = self.run_clear(FakeTTY(), FakeTTY(), {"ODIN_NO_CLEAR": "1"})
        self.assertEqual(out, "")


if __name__ == "__main__":
    unittest.main()
