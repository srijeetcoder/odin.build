"""Teacher Connector: grouped strong teachers, popup window, no fallback."""
import io
import json
import os
import pathlib
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("ODIN_HOME", tempfile.mkdtemp(prefix="odin-tc-"))
from odin import teacherconnector as tc  # noqa: E402


class FakeResp:
    def __init__(self, payload):
        self._raw = json.dumps(payload).encode()

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def chat_payload(text="OK"):
    return {"choices": [{"message": {"content": text}}],
            "usage": {"total_tokens": 7}}


class TestConnector(unittest.TestCase):
    def setUp(self):
        self.home = pathlib.Path(tempfile.mkdtemp(prefix="odin-tc-home-"))
        for prov in tc.PROVIDERS:
            os.environ.pop(prov["env"], None)

    def test_catalog_groups_and_google_flags(self):
        groups = {p["id"]: p["group"] for p in tc.PROVIDERS}
        self.assertEqual(groups["gemini"], "strong")
        self.assertEqual(groups["xai"], "strong")
        self.assertEqual(groups["groq"], "bulk")
        self.assertEqual(groups["tavily"], "search")
        for p in tc.PROVIDERS:
            self.assertTrue(p["get_key"].startswith("https://"))
            self.assertIn(p["google_signin"], (True, False, None))
            self.assertTrue(p["free_note"])

    def test_key_encrypted_and_masked(self):
        tc.set_key(self.home, "gemini", "fake-gemini-key-1234")
        raw = (self.home / tc.STORE_NAME).read_text()
        self.assertNotIn("fake-gemini-key-1234", raw)
        self.assertEqual(tc.get_key(self.home, "gemini"),
                         "fake-gemini-key-1234")
        row = [r for r in tc.status(self.home)
               if r["id"] == "gemini"][0]
        self.assertEqual(row["masked"], "********1234")
        self.assertEqual(row["state"], "ready")
        tc.remove_key(self.home, "gemini")
        self.assertIsNone(tc.get_key(self.home, "gemini"))

    def test_task_routing_exam_never_uses_bulk(self):
        tc.set_key(self.home, "groq", "fake-groq-key-9999")
        calls = []

        def opener(req, timeout=0):
            calls.append(req.full_url)
            return FakeResp(chat_payload("bulk answer"))

        # Exam task with only a bulk teacher: must refuse, not downgrade.
        with self.assertRaises(tc.TeacherUnavailable):
            tc.teacher_complete(self.home, "exam", "grade this",
                                opener=opener)
        self.assertEqual(calls, [])
        # Bulk task uses Groq and reports provenance.
        out = tc.teacher_complete(self.home, "train-data", "make rows",
                                  opener=opener)
        self.assertEqual(out["provider"], "groq")
        self.assertEqual(out["text"], "bulk answer")
        self.assertIn("api.groq.com", calls[0])

    def test_quota_429_cooldown_then_unavailable(self):
        tc.set_key(self.home, "gemini", "fake-gemini-key-1234")

        def opener(req, timeout=0):
            raise urllib.error.HTTPError(
                req.full_url, 429, "quota", {"Retry-After": "600"}, None)

        with self.assertRaises(tc.TeacherUnavailable):
            tc.teacher_complete(self.home, "exam", "q", opener=opener)
        row = [r for r in tc.status(self.home)
               if r["id"] == "gemini"][0]
        self.assertEqual(row["state"], "cooldown")
        self.assertIsNotNone(row["cooldown_until"])

    def test_window_server_token_and_add_key(self):
        def opener(req, timeout=0):
            return FakeResp(chat_payload("OK"))

        server, url, token = tc.make_server(self.home, opener=opener)
        threading.Thread(target=server.serve_forever,
                         daemon=True).start()
        base = url.split("/?")[0]
        try:
            page = urllib.request.urlopen(url, timeout=5).read().decode()
            self.assertIn("Teacher Connector", page)
            self.assertIn("no weak", page)
            self.assertIn("Sign in with Google", page)
            # No token -> refused.
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(base + "/api/status", timeout=5)
            self.assertEqual(cm.exception.code, 403)
            headers = {"x-odin-token": token,
                       "content-type": "application/json"}
            for pid, key in (("gemini", "fake-gemini-key-1234"),
                             ("groq", "fake-groq-key-9999")):
                req = urllib.request.Request(
                    base + "/api/key",
                    data=json.dumps({"provider": pid, "key": key}).encode(),
                    headers=headers)
                out = json.load(urllib.request.urlopen(req, timeout=5))
                self.assertTrue(out["ok"], out)
            req = urllib.request.Request(base + "/api/status",
                                         headers=headers)
            status = json.load(urllib.request.urlopen(req, timeout=5))
            added = {r["id"] for r in status["providers"] if r["added"]}
            self.assertEqual(added, {"gemini", "groq"})
            self.assertNotIn("fake-gemini-key-1234",
                             json.dumps(status))
        finally:
            server.shutdown()

    def test_mcp_teacher_tools(self):
        os.environ["ODIN_HOME"] = str(self.home)
        from odin import cli
        cli.HOME = self.home
        names = {t["name"] for t in cli._mcp_tools()}
        self.assertTrue({"teacher_complete", "teacher_status",
                         "teacher_eval"} <= names)
        out = json.loads(cli._mcp_call_tool("teacher_status", {}))
        self.assertTrue(any(r["id"] == "xai" for r in out))
        with self.assertRaises(ValueError):
            cli._mcp_call_tool("teacher_complete",
                               {"task": "exam", "prompt": "q"})


if __name__ == "__main__":
    unittest.main()


class TestProbeValidatesKeyNotModel(unittest.TestCase):
    """Valid keys must not be rejected because a model retired
    (Srijeet PC: OpenRouter HTTP 404, NVIDIA HTTP 410)."""

    def setUp(self):
        self.home = pathlib.Path(tempfile.mkdtemp(prefix="odin-tc-home-"))
        for prov in tc.PROVIDERS:
            os.environ.pop(prov["env"], None)

    def _http(self, code):
        def opener(req, timeout=0):
            raise urllib.error.HTTPError(req.full_url, code, "x", {}, None)
        return opener

    def test_openrouter_auth_ok_model_404_saved(self):
        def opener(req, timeout=0):
            if "/auth/key" in req.full_url:
                return FakeResp({"data": {"label": "k"}})
            raise urllib.error.HTTPError(req.full_url, 404, "gone",
                                         {}, None)
        out = tc.probe(self.home, "openrouter", key="fake-openrouter-key-1234",
                       opener=opener)
        self.assertTrue(out["ok"], out)

    def test_nvidia_models_ok_chat_410_saved(self):
        def opener(req, timeout=0):
            if req.full_url.endswith("/models"):
                return FakeResp({"data": [
                    {"id": "meta/llama-3.1-70b-instruct"},
                    {"id": "meta/llama-guard-4-12b"}]})
            raise urllib.error.HTTPError(req.full_url, 410, "gone",
                                         {}, None)
        out = tc.probe(self.home, "nvidia", key="fake-nvidia-key-1234",
                       opener=opener)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["model"], "meta/llama-3.1-70b-instruct")

    def test_bad_key_401_not_saved_clear_message(self):
        out = tc.probe(self.home, "openrouter", key="fake-bad-key",
                       opener=self._http(401))
        self.assertFalse(out["ok"])
        self.assertIn("key rejected", out["error"])

    def test_quota_429_key_valid_saved(self):
        out = tc.probe(self.home, "groq", key="gsk-fake",
                       opener=self._http(429))
        self.assertTrue(out["ok"], out)
        self.assertIn("quota", out["note"])

    def test_all_providers_probe_paths(self):
        for prov in tc.PROVIDERS:
            if prov["group"] == "search":
                continue
            seen = []

            def opener(req, timeout=0, seen=seen):
                seen.append(req.full_url)
                return FakeResp({"data": [{"id": m} for m in
                                          prov["models"]]})
            out = tc.probe(self.home, prov["id"], key="fake-key-1234",
                           account_id="acct1", opener=opener)
            self.assertTrue(out["ok"], (prov["id"], out))
            self.assertTrue(seen, prov["id"])
            self.assertNotIn("fake-key-1234", seen[0])

    def test_training_retired_model_moves_to_next(self):
        tc.set_key(self.home, "nvidia", "fake-nvidia-key-1234")
        calls = []

        def opener(req, timeout=0):
            body = json.loads(req.data.decode())
            calls.append(body["model"])
            if body["model"] == "meta/llama-3.3-70b-instruct":
                raise urllib.error.HTTPError(req.full_url, 410,
                                             "gone", {}, None)
            return FakeResp(chat_payload("strong answer"))

        out = tc.teacher_complete(self.home, "exam", "grade",
                                  opener=opener)
        self.assertEqual(out["model"], "meta/llama-3.1-70b-instruct")
        self.assertEqual(calls[0], "meta/llama-3.3-70b-instruct")
        # Retired model is remembered and skipped next time.
        calls.clear()
        tc.teacher_complete(self.home, "exam", "grade", opener=opener)
        self.assertNotIn("meta/llama-3.3-70b-instruct", calls)
