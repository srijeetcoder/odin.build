import json
import tempfile
import unittest
from pathlib import Path

from odin import cli, lab


class TestLab(unittest.TestCase):
    def test_hardware_fit_weak_and_strong_pc(self):
        weak = lab.hardware_fit(cli.MODELS, ram_gb=4, free_disk_gb=20)
        verdicts = {r["model"]: r["verdict"] for r in weak["models"]}
        self.assertEqual(verdicts["Qwen3 8B"], "does-not-fit")
        self.assertIn(weak["recommended"],
                      ("Qwen3 0.6B", "Llama 3.2 1B Instruct",
                       "Gemma 3 1B"))
        strong = lab.hardware_fit(cli.MODELS, ram_gb=34, free_disk_gb=100)
        self.assertEqual(strong["recommended"], "Qwen3 4B")
        nodisk = lab.hardware_fit(cli.MODELS, ram_gb=34, free_disk_gb=0.1)
        self.assertTrue(all(r["disk_ok"] is False
                            for r in nodisk["models"]))

    def _folder_with_rows(self, tmp):
        folder = Path(tmp)
        rows = [{"question": f"q{i}", "answer": f"a{i}"}
                for i in range(3)]
        (folder / "train.jsonl").write_text(
            "\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        return folder, rows

    def test_review_queue_decisions_persist_and_exclude_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder, rows = self._folder_with_rows(tmp)
            self.assertEqual(lab.review_state(folder)["counts"],
                             {"total": 3, "pending": 3, "approved": 0,
                              "rejected": 0})
            lab.review_decide(folder, rows[0], "approved")
            lab.review_decide(folder, rows[1], "rejected")
            counts = lab.review_state(folder)["counts"]
            self.assertEqual(counts["approved"], 1)
            self.assertEqual(counts["rejected"], 1)
            self.assertEqual(counts["pending"], 1)
            kept, rejected = lab.approved_rows(folder)
            self.assertEqual(len(kept), 2)
            self.assertEqual(rejected, 1)
            with self.assertRaises(ValueError):
                lab.review_decide(folder, rows[2], "maybe")

    def test_adapter_registry_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            adapter = folder / "adapter"
            adapter.mkdir()
            (adapter / "adapter_config.json").write_text("{}")
            (adapter / "weights.bin").write_bytes(b"v1-weights")
            e1 = lab.registry_register(folder, adapter, base_model="Qwen3 4B")
            self.assertEqual(e1["version"], 1)
            (adapter / "weights.bin").write_bytes(b"v2-weights-longer")
            e2 = lab.registry_register(folder, adapter, note="second")
            self.assertEqual(e2["version"], 2)
            self.assertNotEqual(e1["sha256"], e2["sha256"])
            reg = lab.registry_rollback(folder, 1)
            self.assertEqual(reg["active"], 1)
            self.assertEqual((folder / "adapter" / "weights.bin")
                             .read_bytes(), b"v1-weights")
            with self.assertRaises(ValueError):
                lab.registry_rollback(folder, 99)

    def test_ollama_modelfile_no_secrets(self):
        name, content = lab.ollama_modelfile(
            "THOR AI!", "offline-exam-doubt-solver", "/models/thor.gguf")
        self.assertEqual(name, "thor-ai")
        self.assertIn("FROM /models/thor.gguf", content)
        self.assertIn("ollama create thor-ai", content)
        self.assertNotIn("sk-", content)

    def test_flywheel_queues_only_weak_and_dedupes(self):
        log = (
            "\n=== session s1 | ip 1.2.3.4 | share ===\n"
            "[2027-01-02 10:00:00] AI: THOR (topic: thor)\n"
            "Q: What is entropy?\n"
            "A: I don't know yet.\n"
            "\n=== session s2 | ip 1.2.3.4 | share ===\n"
            "[2027-01-02 10:01:00] AI: THOR (topic: thor)\n"
            "Q: What is gravity?\n"
            "A: Gravity pulls objects toward each other; on Earth "
            "acceleration is about 9.8 metres per second squared.\n")
        entries = lab.parse_qna_log(log)
        self.assertEqual(len(entries), 2)
        with tempfile.TemporaryDirectory() as tmp:
            first = lab.flywheel_queue(Path(tmp), entries)
            second = lab.flywheel_queue(Path(tmp), entries)
            self.assertEqual(first, {"queued_total": 1, "added": 1})
            self.assertEqual(second, {"queued_total": 1, "added": 0})

    def test_menu_has_lab_16(self):
        items = {n: label for n, label, _c in cli.MENU_ITEMS}
        self.assertIn("Odin Lab", items["16"])
        self.assertIn("tools", items["14"])
        self.assertIn("Website", items["15"])


if __name__ == "__main__":
    unittest.main()
