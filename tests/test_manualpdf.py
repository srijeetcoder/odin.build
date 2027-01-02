import unittest

from odin.manualpdf import _esc, _wrap


class WrapTest(unittest.TestCase):
    def test_degenerate_width_still_wraps_words(self):
        lines = _wrap("hello world", 10, 0)
        self.assertTrue(lines)
        self.assertEqual("".join(lines).replace(" ", ""), "helloworld")

    def test_long_word_is_hard_split(self):
        lines = _wrap("supercalifragilistic", 10, 40)
        self.assertGreater(len(lines), 1)

    def test_escape_pdf_specials(self):
        self.assertEqual(_esc("a(b)c\\d"), r"a\(b\)c\\d")


if __name__ == "__main__":
    unittest.main()
