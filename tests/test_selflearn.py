import json
import tempfile
import unittest
from pathlib import Path

from odin import audit, selflearn


FAKE_BLOCKS = [
    "Photosynthesis is the process by which green plants make glucose "
    "from sunlight, water and carbon dioxide in their leaves.",
    "Chlorophyll is a green pigment that absorbs sunlight for "
    "photosynthesis in plant cells.",
    "Photosynthesis causes oxygen release into the atmosphere as a "
    "by-product of splitting water molecules.",
    "Light intensity increases the rate of photosynthesis until another "
    "factor becomes limiting for the plant.",
]


def fake_search(query):
    return [("Photosynthesis", "https://en.wikipedia.org/wiki/Photosynthesis",
             "process")]


def fake_scrape(url):
    return {"title": "Photosynthesis", "url": url, "blocks": FAKE_BLOCKS}


class SelfLearnTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()

    def test_opt_in_required(self):
        summary = selflearn.run_once("demo", home=self.home,
                                     search_fn=fake_search,
                                     scrape_fn=fake_scrape)
        self.assertFalse(summary["ran"])
        self.assertIn("opt-in", summary["reason"])

    def test_run_once_learns_graph_rag_examples(self):
        selflearn.start("demo", home=self.home, threshold=1,
                        approved_topics=["photosynthesis"])
        summary = selflearn.run_once("demo", home=self.home,
                                     search_fn=fake_search,
                                     scrape_fn=fake_scrape,
                                     sleep_fn=lambda s: None)
        self.assertTrue(summary["ran"])
        self.assertIn("photosynthesis", summary["learned_topics"])
        self.assertGreater(summary["chunks_added"], 0)
        self.assertGreater(summary["examples_added"], 0)
        self.assertTrue(summary["ready_to_finetune"])
        st = selflearn.status("demo", home=self.home)
        self.assertGreater(st["graph_nodes"], 0)
        self.assertGreater(st["graph_edges"], 0)
        self.assertIsNotNone(st["last_run_at"])
        self.assertIsNotNone(st["next_run_at"])
        rag = json.loads((Path(self.home) / "topics" / "demo"
                          / "rag.json").read_text())
        self.assertTrue(any(c.get("self_learned") for c in rag["chunks"]))
        self.assertTrue(all(c.get("source", "").startswith("https://")
                            for c in rag["chunks"] if c.get("self_learned")))

    def test_dedupe_second_run_no_new_chunks(self):
        selflearn.start("demo", home=self.home,
                        approved_topics=["photosynthesis"])
        selflearn.run_once("demo", home=self.home, search_fn=fake_search,
                           scrape_fn=fake_scrape, sleep_fn=lambda s: None)
        # Re-queue same topic manually: chunks must dedupe / replace.
        state = selflearn.load_state("demo", self.home)
        state["queue"].append({"topic": "photosynthesis", "reason": "again",
                               "priority": 1, "queued_at": ""})
        selflearn.save_state(state, self.home)
        summary = selflearn.run_once("demo", home=self.home,
                                     search_fn=fake_search,
                                     scrape_fn=fake_scrape,
                                     sleep_fn=lambda s: None)
        rag = json.loads((Path(self.home) / "topics" / "demo"
                          / "rag.json").read_text())
        texts = [c["text"] for c in rag["chunks"]]
        self.assertEqual(len(texts), len(set(texts)))
        self.assertEqual(summary["examples_added"], 0)

    def test_conflict_kept_as_version(self):
        state = selflearn._default_state("demo")
        selflearn._upsert_edge(state, "Water", "is_a", "liquid", "https://a.example")
        _edge, conflict = selflearn._upsert_edge(
            state, "Water", "is_a", "gas", "https://b.example")
        self.assertTrue(conflict)
        self.assertEqual(len(state["graph"]["edges"]), 2)
        self.assertTrue(all(e["conflict"] for e in state["graph"]["edges"]))

    def test_private_url_refused(self):
        self.assertFalse(selflearn._public_http_url("http://localhost:8765/x"))
        self.assertFalse(selflearn._public_http_url("https://user:pw@example.com/"))
        self.assertFalse(selflearn._public_http_url("file:///etc/passwd"))
        self.assertTrue(selflearn._public_http_url("https://en.wikipedia.org/wiki/X"))

    def test_gap_discovery_weakest_first_and_heldout_not_queued(self):
        report = {
            "by_category": {"context": {"passed": 0, "total": 2, "pass_rate": 0},
                            "coding": {"passed": 2, "total": 2, "pass_rate": 100}},
            "metrics": {"avg_latency_seconds": 0.1, "max_latency_seconds": 0.2},
            "results": [
                {"id": "CTX-1", "category": "context", "split": "public",
                 "input": "What is the conductance of NaCl on dilution?"},
                {"id": "H-1", "category": "coding", "split": "heldout",
                 "input": "Secret heldout question about binary search trees"},
            ],
            "failures": [{"test_id": "CTX-1"}, {"test_id": "H-1"}],
        }
        state = selflearn._default_state("demo")
        queued = selflearn.discover_gaps(state, audit_report=report,
                                         syllabus=["Thermodynamics"])
        self.assertTrue(any("conductance" in q.lower() for q in queued))
        self.assertFalse(any("heldout" in q.lower() or "binary" in q.lower()
                             for q in queued))
        self.assertEqual(state["queue"][0]["priority"], 0)  # weakest area first

    def test_merge_and_accept_rollback(self):
        selflearn.start("demo", home=self.home, threshold=1,
                        approved_topics=["photosynthesis"])
        selflearn.run_once("demo", home=self.home, search_fn=fake_search,
                           scrape_fn=fake_scrape, sleep_fn=lambda s: None)
        added = selflearn.merge_into_train("demo", home=self.home)
        self.assertGreater(added, 0)
        self.assertEqual(selflearn.merge_into_train("demo", home=self.home), 0)
        before = {"summary": {"pass_rate": 80, "critical_failures": 0}}
        worse = {"summary": {"pass_rate": 70, "critical_failures": 0}}
        decision = selflearn.record_finetune_decision(
            "demo", home=self.home, before=before, after=worse)
        self.assertEqual(decision["decision"], "rollback")
        self.assertGreater(
            selflearn.status("demo", home=self.home)["examples_pending"], 0)
        better = {"summary": {"pass_rate": 90, "critical_failures": 0}}
        decision = selflearn.record_finetune_decision(
            "demo", home=self.home, before=before, after=better)
        self.assertEqual(decision["decision"], "accept")
        self.assertEqual(
            selflearn.status("demo", home=self.home)["examples_pending"], 0)

    def test_stop(self):
        selflearn.start("demo", home=self.home)
        st = selflearn.stop("demo", home=self.home)
        self.assertFalse(st["enabled"])
        self.assertIsNone(st["next_run_at"])


class ScorecardTests(unittest.TestCase):
    def test_scorecard_areas_weakest_latency(self):
        card = audit.scorecard({
            "by_category": {
                "context": {"passed": 1, "total": 2, "pass_rate": 50},
                "instruction": {"passed": 2, "total": 2, "pass_rate": 100},
                "communication": {"passed": 1, "total": 2, "pass_rate": 50},
                "coding": {"passed": 0, "total": 1, "pass_rate": 0},
                "hallucination": {"passed": 2, "total": 2, "pass_rate": 100},
            },
            "metrics": {"avg_latency_seconds": 0.5, "max_latency_seconds": 2.0},
        })
        self.assertEqual(card["areas"]["context"]["pass_rate"], 50.0)
        self.assertEqual(card["areas"]["instruction_execution"]["pass_rate"], 75.0)
        self.assertEqual(card["weakest"][0], "coding")
        self.assertEqual(card["avg_latency_seconds"], 0.5)
        self.assertIn("does not claim", card["note"])
        self.assertIsNone(card["areas"]["tool_use"])

    def test_report_contains_scorecard_and_markdown(self):
        report = audit.run_audit(lambda t, q, history=None, web=False: "Tokyo",
                                 topic="demo", split="public",
                                 categories=["knowledge"])
        self.assertIn("scorecard", report)
        md = audit.render_markdown(report)
        self.assertIn("Assistant scorecard", md)
        self.assertIn("Weakest first", md)


if __name__ == "__main__":
    unittest.main()
