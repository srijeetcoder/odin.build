import unittest

from odin.nextsteps import build_checklist, render_checklist


class ChecklistTest(unittest.TestCase):
    def test_junk_counts_never_crash_or_go_negative(self):
        steps = build_checklist("t", "T", {
            "chunks": "-5", "train_rows": "junk",
            "pending_training_rows": 12.9, "finetune_threshold": None})
        text = " ".join(s["title"] for s in steps)
        self.assertIn("0 RAG chunks", text)
        self.assertNotIn("-5", text)

    def test_teacher_paused_says_not_finished(self):
        out = render_checklist("t", "T", {"teacher_paused": True,
                                          "teacher_pause": {}})
        self.assertIn("NOT finished", out)
        self.assertIn("never builds a weak AI", out)

    def test_finished_ai_says_proof_command(self):
        out = render_checklist("thor", "THOR", {
            "chunks": 500, "train_rows": 200, "finetuned": True,
            "audited": True, "auto_run": True, "shared": True})
        self.assertIn("Finished. Proof any time: odin proof thor", out)


if __name__ == "__main__":
    unittest.main()
