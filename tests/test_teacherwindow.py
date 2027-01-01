"""Teacher Connector desktop popup: small bnw window, no browser tab."""
import json
import os
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("ODIN_HOME", tempfile.mkdtemp(prefix="odin-tw-"))
from odin import teacherconnector as tc  # noqa: E402
from odin import teacherwindow as tw  # noqa: E402


class FakeResp:
    def __init__(self, payload):
        self._raw = json.dumps(payload).encode()

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def ok_opener(req, timeout=0):
    return FakeResp({"choices": [{"message": {"content": "OK"}}],
                     "usage": {"total_tokens": 3}})


class TestTeacherWindow(unittest.TestCase):
    def setUp(self):
        self.home = pathlib.Path(tempfile.mkdtemp(prefix="odin-tw-home-"))
        for prov in tc.PROVIDERS:
            os.environ.pop(prov["env"], None)

    def test_small_window_and_bnw_theme(self):
        self.assertEqual(tw.WINDOW_SIZE, (900, 640))
        # Black-and-white only: every theme colour is a grey scale.
        for name, value in tw.THEME.items():
            r, g, b = (int(value[i:i + 2], 16) for i in (1, 3, 5))
            self.assertEqual(r, g, name)
            self.assertEqual(g, b, name)
        self.assertEqual(tw.THEME["bg"], "#000000")
        self.assertEqual(tw.THEME["text"], "#ffffff")

    def test_cards_grouped_with_signin_labels(self):
        tc.set_key(self.home, "gemini", "fake-gemini-key-1234")
        groups = tw.cards(self.home)
        self.assertEqual([g["group"] for g in groups],
                         ["strong", "bulk", "search"])
        strong = {i["id"]: i for i in groups[0]["items"]}
        self.assertEqual(strong["gemini"]["state"], "ready")
        self.assertIn("********1234", strong["gemini"]["key_text"])
        self.assertNotIn("fake-gemini-key-1234",
                         json.dumps(groups))
        self.assertIn("Sign in with Google",
                      strong["gemini"]["signin_label"])
        self.assertIn("check sign-in options",
                      strong["nvidia"]["signin_label"])
        bulk = {i["id"]: i for i in groups[1]["items"]}
        self.assertTrue(bulk["cloudflare"]["needs_account_id"])

    def test_save_and_remove_actions_reuse_connector_store(self):
        out = tw.save_key_action(self.home, "groq",
                                 "fake-groq-key-9999", opener=ok_opener)
        self.assertTrue(out["ok"], out)
        self.assertEqual(tc.get_key(self.home, "groq"),
                         "fake-groq-key-9999")
        raw = (self.home / tc.STORE_NAME).read_text()
        self.assertNotIn("fake-groq-key-9999", raw)  # encrypted
        out = tw.remove_key_action(self.home, "groq")
        self.assertTrue(out["ok"])
        self.assertIsNone(tc.get_key(self.home, "groq"))

    def test_bad_key_not_saved(self):
        import urllib.error

        def opener(req, timeout=0):
            raise urllib.error.HTTPError(req.full_url, 401, "bad",
                                         {}, None)

        out = tw.save_key_action(self.home, "gemini", "wrong-key-0000",
                                 opener=opener)
        self.assertFalse(out["ok"])
        self.assertIsNone(tc.get_key(self.home, "gemini"))

    def test_window_mode_order(self):
        self.assertEqual(tw.choose_window_mode(tk_ok=True), "tkinter")
        self.assertEqual(
            tw.choose_window_mode(tk_ok=False,
                                  browser_path="/usr/bin/chrome"),
            "app")
        self.assertEqual(
            tw.choose_window_mode(tk_ok=False, browser_path=None),
            "tab")
        # --web skips the desktop window even when tkinter exists.
        self.assertEqual(
            tw.choose_window_mode(force_web=True, tk_ok=True,
                                  browser_path="/usr/bin/chrome"),
            "app")
        self.assertEqual(
            tw.choose_window_mode(force_web=True, tk_ok=True,
                                  browser_path=None),
            "tab")

    def test_find_app_browser_windows_paths(self):
        env = {"ProgramFiles": r"C:\Program Files"}
        edge = str(pathlib.Path(r"C:\Program Files")
                   / "Microsoft/Edge/Application/msedge.exe")
        found = tw.find_app_browser(which=lambda n: None,
                                    exists=lambda p: p == edge,
                                    environ=env)
        self.assertEqual(found, edge)
        self.assertIsNone(tw.find_app_browser(
            which=lambda n: None, exists=lambda p: False, environ={}))

    def test_web_fallback_opens_local_server(self):
        opened = []
        result = tw.open_teacher_window(
            self.home, force_web=True, opener=ok_opener,
            browser_open=opened.append)
        try:
            self.assertIn(result["mode"], ("app", "tab"))
            self.assertEqual(opened, [result["url"]])
            self.assertIn("127.0.0.1", result["url"])
        finally:
            result["server"].shutdown()


if __name__ == "__main__":
    unittest.main()
