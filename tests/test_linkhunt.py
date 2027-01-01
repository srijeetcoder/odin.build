import json
import tempfile
import unittest
from pathlib import Path

from odin import linkhunt as lh
from odin import powertools as pt


def big_page(url, topic="exam"):
    return {"title": f"{topic} page {url.rsplit('/', 1)[-1]}",
            "url": url,
            "blocks": [f"{topic} preparation concept explained in "
                       f"detail for {url} with examples, formulas, "
                       "common mistakes and practice questions for "
                       "students preparing seriously."]}


class TestLinkHunt(unittest.TestCase):
    def test_domain_cap_is_hard(self):
        self.assertEqual(lh.domain_cap(500), 40)
        self.assertEqual(lh.domain_cap(1000), 80)
        # One domain flooding search results can never pass the cap,
        # even when nothing else exists (the 31-from-1-domain bug).
        def search(q, limit, page):
            return [(f"Exam guide {i}", f"https://flood.example/e{i}",
                     "exam preparation") for i in range(50)]
        hunt = lh.LinkHunt(None, "exam", 500, ["exam"],
                           {"search": search}, max_rounds=1)
        rep = hunt.hunt(["exam guide"])
        self.assertEqual(rep["links"], 40)
        self.assertEqual(rep["max_per_domain"], 40)
        self.assertGreater(rep["domain_capped"], 0)

    def test_multi_source_reaches_target(self):
        def search(q, limit, page):
            return [(f"Exam notes {d}", f"https://site{d}.example/exam",
                     "exam preparation") for d in range(10)]
        def wiki(q, limit, offset):
            return [(f"Exam topic {offset + i}",
                     f"https://en.wikipedia.org/wiki/Exam_{offset + i}",
                     "exam") for i in range(limit)]
        def sitemap(domain):
            return [f"https://{domain}/exam-chapter-{i}"
                    for i in range(30)]
        def page_links(url):
            base = url.rsplit("/", 1)[0]
            return [(f"exam lesson {i}", f"{base}/exam-lesson-{i}")
                    for i in range(10)]
        hunt = lh.LinkHunt(None, "exam", 88, ["exam"],
                           {"search": search, "wiki": wiki,
                            "sitemap": sitemap,
                            "page_links": page_links})
        rep = hunt.hunt(["exam preparation"])
        self.assertEqual(rep["links"], 88)
        self.assertGreater(rep["domains"], 5)
        self.assertLessEqual(rep["max_per_domain"], rep["domain_cap"])
        self.assertGreater(rep["per_source"]["wiki"], 0)

    def test_crawl_expansion_and_junk_filter(self):
        def search(q, limit, page):
            return [("Exam hub", "https://hub.example/exam", "exam")]
        def page_links(url):
            return [("exam algebra", "https://hub.example/exam-algebra"),
                    ("exam geometry", "https://hub.example/exam-geometry"),
                    ("login", "https://hub.example/login"),
                    ("exam pdf", "https://hub.example/exam.pdf"),
                    ("gossip", "https://news.example/celebrity-party")]
        hunt = lh.LinkHunt(None, "exam", 3, ["exam"],
                           {"search": search, "page_links": page_links})
        rep = hunt.hunt(["exam"])
        self.assertEqual(rep["links"], 3)
        self.assertEqual(rep["per_source"]["crawl"], 2)
        self.assertFalse(any("login" in u or u.endswith(".pdf")
                             for u in rep["urls"]))

    def test_sitemap_parsing_via_cli_fetcher(self):
        from odin import cli
        xml = ("<urlset><url><loc>https://x.example/exam-a</loc></url>"
               "<url><loc>https://x.example/exam-b</loc></url></urlset>")
        orig = cli._hunt_fetch_text
        cli._hunt_fetch_text = lambda url, cap=0, timeout=8: (
            "" if "robots" in url else xml)
        try:
            urls = cli._hunt_sitemap("x.example")
        finally:
            cli._hunt_fetch_text = orig
        self.assertEqual(urls, ["https://x.example/exam-a",
                                "https://x.example/exam-b"])

    def test_resume_frontier_checkpoint(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            def search(q, limit, page):
                return [(f"Exam {d}", f"https://s{d}.example/exam",
                         "exam") for d in range(5)]
            hunt = lh.LinkHunt(folder, "exam", 50, ["exam"],
                               {"search": search}, max_rounds=1)
            rep1 = hunt.hunt(["exam guide"])
            self.assertEqual(rep1["links"], 5)
            st = lh.hunt_status(folder)
            self.assertEqual(st["found"], 5)
            self.assertEqual(st["status"], "hunting")
            # Resume: previous links kept, queries not repeated, new
            # sources continue from the checkpoint.
            def wiki(q, limit, offset):
                return [(f"Exam wiki {offset + i}",
                         f"https://en.wikipedia.org/wiki/Exam_w{offset + i}",
                         "exam") for i in range(limit)]
            def page_links(url):
                return [(f"exam lesson {d}",
                         f"https://lesson{d}.example/exam-lesson")
                        for d in range(60)]
            hunt2 = lh.LinkHunt(folder, "exam", 50, ["exam"],
                                {"search": search, "wiki": wiki,
                                 "page_links": page_links})
            rep2 = hunt2.hunt(["exam guide"])
            self.assertEqual(rep2["links"], 50)
            self.assertEqual(rep2["per_source"]["search"], 5)


class TestIntegrationPipeline(unittest.TestCase):
    def test_scrape_lands_in_rag_train_schema_and_status(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            (folder / "project.json").write_text(json.dumps(
                {"topic": "exam", "chunks": 0, "train_examples": 0}))
            (folder / "eval.jsonl").write_text(json.dumps(
                {"prompt": "held out?", "response": "secret answer"})
                + "\n")
            before = pt.ai_integration_status(folder)
            self.assertEqual(before["chunks"], 0)
            pages = [big_page(f"https://s{i}.example/exam-{i}")
                     for i in range(3)]
            saved = pt.save_pages_to_ai(folder, pages, make_training=True)
            self.assertGreater(saved["chunks_added"], 0)
            self.assertEqual(saved["training_rows_added"], 3)
            after = pt.ai_integration_status(folder)
            self.assertEqual(after["chunks"], saved["chunks_added"])
            self.assertEqual(after["train_rows"], 3)
            self.assertEqual(after["heldout_rows"], 1)  # untouched
            self.assertGreater(after["schema_nodes"], 0)
            self.assertEqual(after["pending_training_rows"], 3)
            self.assertFalse(after["ready_to_finetune"])
            proj = json.loads((folder / "project.json").read_text())
            self.assertEqual(proj["chunks"], after["chunks"])
            self.assertEqual(proj["train_examples"], 3)
            # Re-saving same pages adds nothing (dedupe everywhere).
            again = pt.save_pages_to_ai(folder, pages, make_training=True)
            self.assertEqual(again["chunks_added"], 0)
            self.assertEqual(again["training_rows_added"], 0)


if __name__ == "__main__":
    unittest.main()


class TestNextSteps(unittest.TestCase):
    def test_checklist_and_update_paths(self):
        from odin import nextsteps as ns
        local = ns.render_checklist("exam", "Exam AI",
                                    {"chunks": 10, "train_rows": 5})
        self.assertIn("TODO", local)
        self.assertIn("odin manual", local)
        self.assertIn("LOCAL", ns.update_path("exam", {}))
        deployed = ns.update_path("exam", {
            "has_deployment": True, "provider": "railway",
            "repo": "owner/exam.odin.build", "url": "https://x.app"})
        self.assertIn("DEPLOYED", deployed)
        self.assertIn("rollback", deployed)
        done = ns.render_checklist("exam", "Exam AI", {
            "chunks": 500, "train_rows": 200, "finetuned": True,
            "audited": True, "auto_run": True, "has_deployment": True,
            "deploy_up_to_date": True, "provider": "railway"})
        self.assertIn("Finished", done)
        self.assertIn("## Step 10 - Finished checklist", ns.MANUAL)
