import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from odin import schema


class TestSchemaV2(unittest.TestCase):
    def test_migration_v1_to_v2(self):
        v1 = {"nodes": {"a": {"label": "Photosynthesis", "confidence": 0.7,
                              "sources": ["https://example.com"]}},
              "edges": [{"subject": "Photosynthesis", "relation": "is_a",
                         "object": "a biological process",
                         "confidence": 0.8, "evidence_count": 3}]}
        g = schema.migrate(v1)
        self.assertEqual(g["schema_version"], 2)
        node = schema.find_node(g, "prakash sanshleshan")  # Hinglish alias
        self.assertIsNotNone(node)
        self.assertIn(node["type"], schema.NODE_TYPES)
        self.assertTrue(node["vector"])
        edge = g["edges"][0]
        self.assertEqual(edge["type"], "is-a")
        self.assertGreater(edge["weight"], 0)
        # idempotent
        self.assertEqual(schema.migrate(g)["schema_version"], 2)

    def test_typed_ingest_and_path_reasoning(self):
        g = schema.empty_graph()
        text = ("Molar conductance is a measure of ion conduction. "
                "Dilution causes ion separation. "
                "Ion separation increases molar conductance.")
        g, _n, edges, _c = schema.ingest(g, text, "https://example.com",
                                         concepts=["Molar conductance"])
        self.assertGreaterEqual(edges, 2)
        path = schema.find_path(g, "Dilution", "Molar conductance")
        self.assertIsNotNone(path)
        self.assertGreaterEqual(path["hops"], 1)
        ctx = schema.reason_context(g, "dilution aur molar conductance?")
        self.assertIn("Knowledge graph", ctx)

    def test_contradiction_resolution_and_feedback(self):
        g = schema.empty_graph()
        schema.upsert_edge(g, "Water", "is-a", "a compound", "s1")
        for _ in range(4):
            schema.upsert_edge(g, "Water", "is-a", "a compound", "s2")
        _e, conflict = schema.upsert_edge(g, "Water", "is-a", "an element", "s3")
        self.assertTrue(conflict)
        statuses = {e["object"]: e["status"] for e in g["edges"]}
        self.assertEqual(statuses["a compound"], "active")
        self.assertEqual(statuses["an element"], "superseded")
        before = g["edges"][0]["weight"]
        schema.feedback(g, "Water", "is-a", "a compound", positive=False)
        self.assertLess(g["edges"][0]["weight"], before)

    def test_freshness_decay(self):
        old = {"type": "question", "confidence": 0.9, "memory": "episodic",
               "last_seen": (datetime.now(timezone.utc) -
                             timedelta(days=365)).isoformat()}
        fresh = dict(old, last_seen=datetime.now(timezone.utc).isoformat())
        self.assertLess(schema.freshness(old), 0.2)
        self.assertGreater(schema.freshness(fresh), 0.95)
        self.assertLess(schema.effective_confidence(old),
                        schema.effective_confidence(fresh))

    def test_prune_bounds_and_communities(self):
        g = schema.empty_graph()
        for i in range(60):
            schema.upsert_edge(g, f"Concept {i}", "requires",
                               f"Concept {i + 1}", "s")
        schema.prune(g, max_nodes=20, max_edges=15)
        self.assertLessEqual(len(g["nodes"]), 20)
        self.assertLessEqual(len(g["edges"]), 15)
        communities = schema.build_communities(g)
        self.assertTrue(communities)
        self.assertIn("summary", communities[0])

    def test_universal_core_same_for_two_topics_unique_graft(self):
        thor = schema.graft(schema.empty_graph(),
                            "offline-exam-doubt-solver", "Qwen3 4B")
        agri = schema.graft(schema.empty_graph(), "agri-help-desk", "Qwen3 4B")
        # Same core hash, both full coverage, different topic roots.
        self.assertEqual(thor["universal"]["hash"], agri["universal"]["hash"])
        self.assertEqual(schema.coverage(thor)["score"], 1.0)
        self.assertEqual(schema.coverage(agri)["score"], 1.0)
        self.assertIsNotNone(schema.find_node(thor, "Offline Exam Doubt Solver"))
        self.assertIsNone(schema.find_node(thor, "Agri Help Desk"))
        # Model-size adaptive depth.
        small = schema.graft(schema.empty_graph(), "agri-help-desk", "Qwen3 0.6B")
        self.assertEqual(small["universal"]["depth"], "compact")
        self.assertEqual(thor["universal"]["depth"], "deep")
        self.assertLess(len(small["nodes"]), len(thor["nodes"]))
        self.assertEqual(schema.coverage(small)["areas_covered"], 9)

    def test_schema_examples_and_merge_sync(self):
        g = schema.graft(schema.empty_graph(), "physics", "Qwen3 1.7B")
        sft, pairs = schema.schema_examples(g, "physics", limit=10)
        self.assertTrue(sft and pairs)
        self.assertEqual(sft[0]["category"], "universal-schema")
        v1_cloud = {"nodes": {}, "edges": [
            {"subject": "Gravity", "relation": "causes",
             "object": "falling objects", "confidence": 0.7}]}
        merged = schema.merge_graphs(g, v1_cloud)
        self.assertIsNotNone(schema.find_node(merged, "gurutvakarshan"))
        self.assertEqual(schema.coverage(merged)["score"], 1.0)

    def test_html_graph_self_contained(self):
        g = schema.graft(schema.empty_graph(), "physics", "Qwen3 4B")
        page = schema.render_html(g, "Physics schema")
        self.assertIn("<svg", page)
        self.assertNotIn("http://", page.replace("https://", ""))
        self.assertNotIn("cdn", page.lower())


if __name__ == "__main__":
    unittest.main()


class HashedVectorEdgeCasesTest(unittest.TestCase):
    def test_non_positive_dimension_is_a_clear_error(self):
        from odin.schema import hashed_vector
        with self.assertRaises(ValueError):
            hashed_vector("photosynthesis", dim=0)

    def test_empty_text_gives_empty_vector(self):
        from odin.schema import cosine, hashed_vector
        self.assertEqual(hashed_vector(""), {})
        self.assertEqual(cosine({}, {"1": 1.0}), 0.0)
