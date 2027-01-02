import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from odin import proof


class TestProof(unittest.TestCase):
    def test_scan_finds_teacher_key_and_endpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "deploy.env"
            bad.write_text("GEMINI_API_KEY=AIza" + "x" * 24)
            dirty = proof.scan_paths([tmp])
            self.assertTrue(dirty)

    def test_clean_export_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            z = Path(tmp) / "ai.odin"
            with zipfile.ZipFile(z, "w") as zf:
                zf.writestr("project.json", json.dumps({"model": "Qwen3 4B"}))
                zf.writestr("rag.json", '{"chunks": []}')
            self.assertEqual(proof.scan_paths([z]), {})

    def test_judge_proof_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            folder = home / "topics" / "thor"
            folder.mkdir(parents=True)
            (folder / "project.json").write_text(
                json.dumps({"model": "Qwen3 4B", "finetuned": True}))
            (folder / "knowledge-graph.json").write_text(json.dumps(
                {"nodes": {"a": {}}, "universal": {"hash": "abc123"}}))
            (folder / "teacher-exam.json").write_text(json.dumps(
                {"pillars_total": 50, "pillar_cap": 200,
                 "concepts_covered": 80, "score_before": 0.4,
                 "score_after": 0.9, "hallucination_before": 0.6,
                 "hallucination_after": 0.05, "passed": True}))
            p = proof.judge_proof(
                "thor", home,
                audit_report={"summary": {"passed": 27, "total": 27,
                                          "pass_rate": 100.0}})
            self.assertEqual(p["runtime_dependencies"], [])
            self.assertTrue(p["clean"])
            self.assertEqual(p["schema_core_hash"], "abc123")
            md = proof.render_markdown(p)
            self.assertIn("no teacher key", md)
            self.assertIn("0.6 -> 0.05", md)

    def test_offline_env_strips_teacher_keys(self):
        import os
        os.environ["GEMINI_API_KEY"] = "x"
        try:
            env = proof.offline_env()
            self.assertNotIn("GEMINI_API_KEY", env)
            self.assertEqual(env["ODIN_WEB"], "0")
        finally:
            os.environ.pop("GEMINI_API_KEY", None)


if __name__ == "__main__":
    unittest.main()


class NewProviderMarkersTest(unittest.TestCase):
    def test_connector_providers_are_scanned(self):
        from odin.proof import scan_text
        for marker in ("api.x.ai", "integrate.api.nvidia.com",
                       "api.cerebras.ai", "api.cohere.com",
                       "api.tavily.com", "api.exa.ai",
                       "CEREBRAS_API_KEY", "TAVILY_API_KEY"):
            self.assertIn(marker, scan_text("x " + marker + " y"))

    def test_offline_env_strips_new_provider_keys(self):
        import os
        from unittest import mock
        from odin.proof import offline_env
        with mock.patch.dict(os.environ, {"CEREBRAS_API_KEY": "x",
                                          "TAVILY_API_KEY": "y",
                                          "PATH": os.environ.get("PATH", "")}):
            env = offline_env()
        self.assertNotIn("CEREBRAS_API_KEY", env)
        self.assertNotIn("TAVILY_API_KEY", env)
        self.assertEqual(env["ODIN_WEB"], "0")
