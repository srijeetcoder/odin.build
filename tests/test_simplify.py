import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

from odin import cli, nextsteps

ROOT = pathlib.Path(__file__).resolve().parent.parent


class TestSimpleMenu(unittest.TestCase):
    def test_all_features_still_reachable_plain_labels(self):
        nums = sorted(int(n) for n, _l, _c in cli.MENU_ITEMS)
        self.assertEqual(nums, list(range(0, 17)))
        labels = " ".join(l for _n, l, _c in cli.MENU_ITEMS).lower()
        for jargon in ("chunks", "schema", "qlora", "rag", "mcp",
                       "integrate", "fine-tuned status"):
            self.assertNotIn(jargon, labels)

    def test_next_step_hint_no_ai(self):
        with tempfile.TemporaryDirectory() as td:
            old = cli.HOME
            cli.HOME = pathlib.Path(td)
            try:
                self.assertIn("Press 1", cli._next_step_hint())
            finally:
                cli.HOME = old

    def test_manual_simple_steps(self):
        for needle in ("Next step:", "Done when:", "If stuck:",
                       "Use your AI's tools", "answer key",
                       "Type a number", "exit"):
            self.assertIn(needle, nextsteps.MANUAL)
        self.assertNotIn("neural schema", nextsteps.MANUAL)
        self.assertNotIn("LoRA adapter", nextsteps.MANUAL)


class TestToolsMenuWalkthrough(unittest.TestCase):
    def test_unknown_user_makes_answer_key(self):
        home = pathlib.Path(tempfile.mkdtemp(prefix="odin-tools-"))
        (home / "account.json").write_text(
            json.dumps({"email": "guest@odin.local"}), encoding="utf-8")
        ai = home / "topics" / "tutor-assist-ai"
        ai.mkdir(parents=True)
        (ai / "project.json").write_text(json.dumps({
            "name": "Erudito AI", "model": "Qwen3 4B",
            "finetuned": False,
            "description": "tuition teacher help, student doubts, "
                           "answer key, check answer sheets, OCR"}),
            encoding="utf-8")
        (home / "config.json").write_text(json.dumps(
            {"topic": "tutor-assist-ai", "model": "Qwen3 4B"}),
            encoding="utf-8")
        env = dict(os.environ, ODIN_HOME=str(home),
                   ODIN_NO_AUTO_SETUP="1", ODIN_NO_AUTO="1")
        r = subprocess.run(
            [sys.executable, "-m", "odin"],
            input="14\n\n1\nQ1. What is 2+2?\nAnswer: 4\nEND\n12\n",
            capture_output=True, text=True, timeout=60,
            cwd=ROOT, env=env)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        self.assertIn("Next step:", r.stdout)
        self.assertIn("Use your AI's tools", r.stdout)
        self.assertTrue((ai / "capabilities.json").is_file())
        self.assertIn("Answer: 4",
                      (ai / "answer-key.md").read_text(encoding="utf-8"))
        self.assertTrue((ai / "train.jsonl").is_file())


if __name__ == "__main__":
    unittest.main()
