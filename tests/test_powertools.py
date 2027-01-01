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


def big_page(url, topic="garment"):
    return {"title": f"{topic} page {url.rsplit('/', 1)[-1]}",
            "url": url,
            "blocks": [f"This {topic} guide explains cutting stitching "
                       f"fabric sizing quality checks and finishing "
                       f"for page {url} with enough real teaching "
                       "words to pass the quality gate easily today. "
                       "Tailors measure twice, mark chalk lines, sew "
                       "seams, press garments and inspect every piece "
                       "before delivery to the customer always."]}


class TestTeacherScrapeJob(unittest.TestCase):
    def test_canonical_and_estimate(self):
        self.assertEqual(
            pt.canonical_url("http://www.Example.com/a/?utm_source=x#f"),
            "https://example.com/a")
        self.assertEqual(pt.domain_of("https://www.example.com/x"),
                         "example.com")
        e = pt.estimate_scrape(10000)
        self.assertGreater(e["minutes_high"], e["minutes_low"])
        self.assertIn("Ctrl+C", pt.estimate_text(1000))
        self.assertEqual([n for n, _ in pt.COUNT_OPTIONS],
                         [100, 500, 1000, 5000, 10000])

    def test_fallback_and_teacher_query_parsing(self):
        qs = pt.fallback_queries("Tailor AI (garment)", ["stitching"],
                                 needed=80)
        self.assertEqual(len(qs), 80)
        self.assertEqual(len({q.lower() for q in qs}), 80)
        parsed = pt.parse_queries(
            "1. garment stitching guide\n- fabric types\n"
            "https://invented.example/fake\n2) tailoring tools")
        self.assertEqual(parsed, ["garment stitching guide",
                                  "fabric types", "tailoring tools"])

    def test_collect_links_dedupe_domain_cap_relevance(self):
        def search(query, limit):
            out = []
            for i in range(8):  # one domain tries to flood
                out.append((f"Garment guide {i}",
                            f"https://flood.example/g{i}?utm_source=x",
                            "garment stitching fabric"))
            out.append(("Garment tools", "https://tools.example/t",
                        "garment tailoring tools"))
            out.append(("Garment tools dup",
                        "http://www.tools.example/t/", "garment"))
            out.append(("Celebrity gossip", "https://news.example/c",
                        "famous actor party photos"))
            out.append(("Garment video", "https://youtube.com/watch?v=1",
                        "garment"))
            return out
        urls, rep = pt.collect_links(
            ["garment guide", "garment tools"], search, 20,
            topic_terms=["garment"], sleeper=lambda s: None)
        self.assertLessEqual(
            sum(1 for u in urls if "flood.example" in u),
            rep["domain_cap"] + rep["cap_relaxed"])
        self.assertEqual(len(urls), len(set(urls)))
        self.assertGreaterEqual(rep["irrelevant"], 2)
        self.assertGreaterEqual(rep["domain_capped"], 1)
        self.assertNotIn("https://news.example/c", urls)

    def test_job_resume_without_refetch_and_quality_gate(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            urls = [f"https://site{i % 3}.example/p{i}" for i in range(30)]
            urls.append("https://site0.example/thin")
            calls = []
            def fetch(url, timeout):
                calls.append(url)
                if "thin" in url:
                    return {"title": "Thin", "url": url,
                            "blocks": ["too short"]}
                if url.endswith("/p3"):
                    return big_page("https://site0.example/p0")
                return big_page(url)
            first = pt.run_scrape_job(
                folder, "garment", fetch, urls=urls, mode="teacher",
                target=31, train=True, batch_size=10, flush_batches=1,
                max_batches=1, domain_interval=0,
                sleeper=lambda s: None)
            self.assertEqual(first["status"], "paused")
            self.assertEqual(first["pending"], 21)
            done_calls = list(calls)
            second = pt.run_scrape_job(
                folder, "garment", fetch, urls=None,
                batch_size=10, flush_batches=1, domain_interval=0,
                sleeper=lambda s: None)
            self.assertEqual(second["status"], "done")
            self.assertEqual(second["pending"], 0)
            # resume never refetched a finished page
            self.assertFalse(set(done_calls) & set(calls[len(done_calls):]))
            c = second["counts"]
            self.assertEqual(c["links_found"], 31)
            self.assertEqual(c["rejected"], 1)          # thin page
            self.assertEqual(c["duplicate_content"], 1)  # p3 == p0 body
            self.assertGreater(c["chunks_added"], 20)
            self.assertGreater(c["training_rows_added"], 20)
            st = pt.job_status(folder)
            self.assertEqual(st["status"], "done")
            self.assertEqual(st["pending"], 0)
            # second full run from cache: skipped, not refetched
            calls.clear()
            third = pt.run_scrape_job(
                folder, "garment", fetch, urls=urls[:5],
                batch_size=10, domain_interval=0,
                sleeper=lambda s: None)
            self.assertEqual(third["counts"]["skipped"], 5)
            self.assertEqual(calls, [])

    def test_job_retry_then_success(self):
        with tempfile.TemporaryDirectory() as td:
            attempts = {"n": 0}
            def flaky(url, timeout):
                attempts["n"] += 1
                return None if attempts["n"] == 1 else big_page(url)
            result = pt.run_scrape_job(
                Path(td), "garment", flaky,
                urls=["https://a.example/one"], domain_interval=0,
                sleeper=lambda s: None)
            self.assertEqual(result["counts"]["fetched"], 1)
            self.assertEqual(attempts["n"], 2)
