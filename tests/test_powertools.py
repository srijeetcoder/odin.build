import json
import tempfile
import unittest
from pathlib import Path

from odin import cli, powertools as pt


def fake_fetcher(calls):
    def fetch(url, timeout):
        calls.append(url)
        if "bad" in url:
            return None
        if "mirror" in url:
            return {"title": "Mirror", "url": url,
                    "blocks": ["Photosynthesis converts sunlight water "
                               "and carbon dioxide into glucose and "
                               "oxygen inside plant leaves."]}
        return {"title": f"Page {url.rsplit('/', 1)[-1]}", "url": url,
                "blocks": [f"Unique teaching content for {url} with "
                           "enough words to become a real RAG chunk "
                           "for training and retrieval tests."]}
    return fetch


class TestPowerTools(unittest.TestCase):
    def test_every_tool_declares_effects(self):
        for t in pt.TOOLS:
            self.assertTrue(t["needs"], t["key"])
            self.assertTrue(pt.effects_line(t["key"]))

    def test_parallel_scrape_dedupe_and_cache_skip(self):
        calls = []
        cache = {}
        urls = ["https://example.com/a", "https://example.com/a",
                "https://example.com/mirror",
                "https://example.com/mirror2",
                "https://example.com/bad"]
        # mirror2 returns unique-by-url text in fake; make content dup:
        pages, report = pt.parallel_scrape(
            urls, fake_fetcher(calls), cache=cache, now=1000.0)
        self.assertEqual(report["requested"], 4)
        self.assertEqual(report["failed"], 1)
        self.assertGreaterEqual(report["fetched"], 2)
        calls.clear()
        pages2, report2 = pt.parallel_scrape(
            urls, fake_fetcher(calls), cache=cache, now=2000.0)
        self.assertEqual(report2["skipped_cached"], report["fetched"])
        self.assertEqual(calls, ["https://example.com/bad"])
        self.assertEqual(len(pages2), len(pages))

    def test_duplicate_content_counted(self):
        def fetch(url, timeout):
            return {"title": "Same", "url": url,
                    "blocks": ["Identical page body with plenty of "
                               "words so it counts as real content "
                               "for the duplicate check."]}
        pages, report = pt.parallel_scrape(
            ["https://a.example/x", "https://b.example/y"], fetch,
            cache={}, now=1.0)
        self.assertEqual(len(pages), 1)
        self.assertEqual(report["duplicate_content"], 1)

    def test_save_to_ai_chunks_and_training_dedupe(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            pages = [{"title": "Gravity", "url": "https://example.com/g",
                      "blocks": ["Gravity pulls masses toward each "
                                 "other and keeps planets in orbit "
                                 "around the Sun every single day."]}]
            first = pt.save_pages_to_ai(folder, pages, make_training=True)
            second = pt.save_pages_to_ai(folder, pages, make_training=True)
            self.assertEqual(first["chunks_added"], 1)
            self.assertEqual(first["training_rows_added"], 1)
            self.assertEqual(second["chunks_added"], 0)
            self.assertEqual(second["training_rows_added"], 0)
            rag = json.loads((folder / "rag.json").read_text())
            self.assertEqual(len(rag["chunks"]), 1)

    def test_property_checks_catch_planted_bad_rows(self):
        good = [{"prompt": "What is gravity?",
                 "response": "Gravity pulls masses together."}]
        self.assertTrue(pt.check_rows(good)["ok"])
        bad = good + [
            {"prompt": "What is gravity?",
             "response": "Duplicate prompt row here."},
            {"prompt": "Leak?", "response": "key is " + "sk-" + "x" * 24},
            {"prompt": "Held out q?", "response": "This leaked answer."},
            {"prompt": "", "response": ""},
            {"prompt": "Think?", "response": "<think>secret plan</think> ok"},
        ]
        result = pt.check_rows(
            bad, [{"prompt": "Held out q?", "response": "hidden"}])
        self.assertFalse(result["ok"])
        joined = " | ".join(result["violations"])
        for needle in ("duplicate prompt", "API-key-like",
                       "held-out", "empty", "thinking"):
            self.assertIn(needle, joined)

    def test_guide_and_blood_status(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            (folder / "rag.json").write_text(json.dumps(
                {"chunks": [{"source": "x", "text": "y" * 50}]}))
            (folder / "train.jsonl").write_text(
                json.dumps({"prompt": "q", "response": "a"}) + "\n")
            path = pt.write_agent_guide(folder, "THOR", "exam-doubts",
                                        "Qwen3 4B")
            text = path.read_text()
            self.assertIn("AGENTS.md - THOR", text)
            self.assertIn("odin power check-data exam-doubts", text)
            self.assertIn("NEVER be trained on", text)
        missing = pt.blood_status(which=lambda name: None)
        self.assertFalse(missing["installed"])
        self.assertIn("pre-alpha", missing["hint"])
        found = pt.blood_status(which=lambda name: "/usr/bin/blood",
                                runner=lambda cmd: "blood 0.0.26\n")
        self.assertTrue(found["installed"])
        self.assertEqual(found["version"], "blood 0.0.26")

    def test_blood_sdk_snippet(self):
        snippet = cli.sdk_snippet("blood")
        self.assertIsNotNone(snippet)
        label, filename, hint, code = snippet
        self.assertIn("experimental", label.lower())
        self.assertEqual(filename, "odin.blood")
        self.assertIn("ODIN_API_KEY", code)
        self.assertIn("http.ClientRequest.post", code)
        self.assertIn("127.0.0.1:8765/ask", code)
        self.assertNotIn("odin_sk_", code)


if __name__ == "__main__":
    unittest.main()
