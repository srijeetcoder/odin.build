import unittest

from odin import audit, curriculum, layers, schema


class TestAiLayers(unittest.TestCase):
    def test_order(self):
        self.assertEqual(layers.LAYER_NAMES,
                         ["Backend", "LLM", "RAG", "AI Agents", "Evals",
                          "AI System Design", "AI Security", "Deployment"])

    def test_every_depth_has_all_layers_chained(self):
        for depth in ("compact", "standard", "deep"):
            cov = schema.coverage(schema.universal_core(depth))
            self.assertEqual(cov["ai_layers"]["layers_present"], 8, depth)
            self.assertEqual(cov["ai_layers"]["order_links"], 7, depth)
            self.assertEqual(cov["ai_layers"]["score"], 1.0, depth)

    def test_graft_teaches_existing_ai(self):
        g = schema.graft(schema.empty_graph(), "agri-help", "Qwen3 0.6B")
        self.assertEqual(layers.coverage(g)["score"], 1.0)
        path = schema.find_path(g, "Layer 8 Deployment", "Layer 1 Backend")
        self.assertIsNotNone(path)

    def test_training_rows_in_curriculum(self):
        rows = [r for r in curriculum.training_rows()
                if r["category"] == "ai-building layers"]
        self.assertEqual(len(rows), 10)
        self.assertIn("Backend -> LLM", rows[0]["response"])
        for name in layers.LAYER_NAMES:
            self.assertTrue(any(name in r["response"] for r in rows), name)

    def test_each_layer_maps_to_odin_and_gap(self):
        for name, basics, component, gap in layers.LAYERS:
            self.assertTrue(basics and component and gap, name)
        self.assertEqual(len(layers.overview_steps()), 8)

    def test_audit_case_exists(self):
        ids = [c["id"] for c in audit.default_dataset()]
        self.assertIn("KNOW-007", ids)


if __name__ == "__main__":
    unittest.main()


class LayerEdgeCasesTest(unittest.TestCase):
    def test_layer_label_rejects_out_of_range(self):
        from odin.layers import layer_label
        with self.assertRaises(IndexError):
            layer_label(-1)
        with self.assertRaises(IndexError):
            layer_label(99)

    def test_coverage_of_missing_graph_is_zero_not_crash(self):
        from odin.layers import coverage
        result = coverage(None)
        self.assertEqual(result["layers_present"], 0)
        self.assertEqual(result["score"], 0.0)
