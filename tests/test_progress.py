import io
import os
import unittest
from unittest import mock

from odin.progress import ProgressBar, color_enabled, fmt_time, verbose


class FmtTimeTest(unittest.TestCase):
    def test_units_and_clamps(self):
        self.assertEqual(fmt_time(0), "0s")
        self.assertEqual(fmt_time(59), "59s")
        self.assertEqual(fmt_time(61), "1m 01s")
        self.assertEqual(fmt_time(3661), "1h 01m")
        self.assertEqual(fmt_time(-5), "0s")
        self.assertEqual(fmt_time(None), "0s")


class ColorTest(unittest.TestCase):
    def test_no_color_and_dumb_term_disable_colour(self):
        tty = io.StringIO()
        tty.isatty = lambda: True
        with mock.patch.dict(os.environ, {"NO_COLOR": "1"}):
            self.assertFalse(color_enabled(tty))
        with mock.patch.dict(os.environ, {"TERM": "dumb"}, clear=False):
            os.environ.pop("NO_COLOR", None)
            self.assertFalse(color_enabled(tty))

    def test_no_color_line_has_no_ansi(self):
        bar = ProgressBar(10, stream=io.StringIO())
        bar.done = 5
        with mock.patch.dict(os.environ, {"NO_COLOR": "1"}):
            self.assertNotIn("\033[", bar.line())
        self.assertIn("50%", bar.line())

    def test_overrun_never_widens_the_bar(self):
        bar = ProgressBar(10, stream=io.StringIO(), width=10)
        bar.done = 999
        line = bar.line()
        self.assertIn("100%", line)
        self.assertEqual(line.count("━"), 10)

    def test_verbose_accepts_mixed_case(self):
        with mock.patch.dict(os.environ, {"ODIN_VERBOSE": "YES"}):
            self.assertTrue(verbose())


if __name__ == "__main__":
    unittest.main()
