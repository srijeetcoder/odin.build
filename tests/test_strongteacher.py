"""Strong-teacher gate: no weak fallback, pause + ask + resume."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from odin import strongteacher as st  # noqa: E402


class StrongTeacherStateTests(unittest.TestCase):
    def test_pause_record_and_jobs(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td) / "topics" / "demo"
            rec = st.pause_record("demo", "making your AI",
                                  "gemini quota/rate limit (HTTP 429)",
                                  providers_tried=["gemini"],
                                  reset_at="retry after 3600")
            st.write_pause(folder, rec)
            self.assertEqual(rec["state"], "paused-teacher")
            self.assertFalse(rec["finished"])
            self.assertIn("NOT finished", rec["message"])
            self.assertIn("gemini", rec["message"])
            proj = json.loads((folder / "project.json").read_text())
            self.assertTrue(proj["teacher_paused"])
            self.assertFalse(proj["finished"])
            jobs = st.paused_jobs(td)
            self.assertEqual([j["topic"] for j in jobs], ["demo"])
            st.write_checkpoint(folder, {"chunk_texts": ["a"], "rows": []})
            self.assertEqual(st.read_checkpoint(folder)["chunk_texts"], ["a"])
            st.clear_pause(folder)
            self.assertEqual(st.paused_jobs(td), [])


class StrongTeacherGateTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.home = Path(self.td.name)
        os.environ["ODIN_HOME"] = str(self.home)
        for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY",
                  "ODIN_ALLOW_DEGRADED"):
            os.environ.pop(k, None)
        import importlib
        from odin import cli
        importlib.reload(cli)
        self.cli = cli
        cli.HOME = self.home

    def tearDown(self):
        self.td.cleanup()

    def test_no_teacher_pauses_before_making_ai(self):
        with self.assertRaises(st.TeacherPaused) as cm:
            self.cli.auto_build("demo-topic", interactive=False)
        self.assertIn("paused-teacher", str(cm.exception))
        folder = self.home / "topics" / "demo-topic"
        self.assertTrue((folder / "teacher-paused.json").exists())
        self.assertFalse((folder / "rag.json").exists())
        proj = json.loads((folder / "project.json").read_text())
        self.assertFalse(proj["finished"])

    def test_quota_mid_creation_pauses_no_degraded_data(self):
        os.environ["GEMINI_API_KEY"] = "fake-key-1"
        calls = {"n": 0}

        def fake_teacher(prompt):
            calls["n"] += 1
            if calls["n"] == 1:
                return "\n".join(
                    f"CHUNK: Concept number {i} of this topic is "
                    "explained in full detail here: the definition, "
                    "the mechanism step by step, a worked example "
                    f"using value {i * 7}, the formula or key fact, "
                    "the common mistake students make, and the exam "
                    "point that examiners test again and again."
                    for i in range(20))
            self.cli._teacher_failed("gemini",
                                     "quota/rate limit (HTTP 429)")
            self.cli._teacher_cooldown("gemini")
            return None

        with mock.patch.object(self.cli, "teacher", fake_teacher), \
                mock.patch.object(self.cli, "research_topic",
                                  return_value=("", [])):
            with self.assertRaises(st.TeacherPaused):
                self.cli.auto_build("quota-topic", interactive=False)
        folder = self.home / "topics" / "quota-topic"
        self.assertTrue((folder / "teacher-paused.json").exists())
        ckpt = st.read_checkpoint(folder)
        self.assertTrue(ckpt["chunk_texts"])  # progress checkpointed
        self.assertFalse((folder / "rag.json").exists())  # nothing degraded
        proj = json.loads((folder / "project.json").read_text())
        self.assertFalse(proj["finished"])

    def test_second_teacher_resumes_and_completes(self):
        os.environ["GEMINI_API_KEY"] = "fake-key-1"
        state = {"quota": True}

        def fake_teacher(prompt):
            if state["quota"]:
                self.cli._teacher_failed("gemini",
                                         "quota/rate limit (HTTP 429)")
                return None
            if "training pairs" in prompt:
                return "\n".join(
                    f"Q: Question {i} about the topic?\n"
                    f"A: Answer {i} explains the concept clearly with "
                    "reasoning and a concrete example for the student."
                    for i in range(30))
            return "\n".join(
                f"CHUNK: Concept number {i} of this topic is "
                "explained in full detail here: the definition, "
                "the mechanism step by step, a worked example "
                f"using value {i * 11}, the formula or key fact, "
                "the common mistake students make, and the exam "
                "point that examiners test again and again."
                for i in range(20))

        with mock.patch.object(self.cli, "teacher", fake_teacher), \
                mock.patch.object(self.cli, "research_topic",
                                  return_value=("", [])):
            with self.assertRaises(st.TeacherPaused):
                self.cli.auto_build("resume-topic", interactive=False)
            # User adds a second strong teacher; quota gone.
            state["quota"] = False
            os.environ["GROQ_API_KEY"] = "fake-key-2"
            self.cli._TEACHER_STATE["dead_until"] = {}
            chunks, rows = self.cli.auto_build("resume-topic",
                                               interactive=False)
        folder = self.home / "topics" / "resume-topic"
        self.assertGreater(chunks, 0)
        self.assertFalse((folder / "teacher-paused.json").exists())
        proj = json.loads((folder / "project.json").read_text())
        self.assertTrue(proj["finished"])

    def test_teacher_exam_pauses_without_teacher(self):
        from odin import teacherexam as tex
        report = tex.run_exam("demo", ask_fn=lambda q: "answer",
                              teacher_fn=lambda p: None,
                              home=self.home, require_teacher=True)
        self.assertTrue(report["paused_teacher"])
        self.assertEqual(report["sft_rows"], [])


if __name__ == "__main__":
    unittest.main()
