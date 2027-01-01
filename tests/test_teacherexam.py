import json
import tempfile
import unittest
from pathlib import Path

from odin import schema, teacherexam as tex

PILLARS = ["Soil health", "Seed selection", "Irrigation", "Fertilizer use",
           "Pest management", "Crop rotation", "Weather risk",
           "Harvest timing", "Storage", "Market price", "Water saving",
           "Organic methods"]


def fake_teacher(prompt):
    if "major pillars" in prompt:
        return "\n".join(PILLARS)
    if "hard exam questions" in prompt:
        return ("Why does this pillar fail when conditions change in "
                "farming, and what should a farmer check first?\n"
                "Ek kisan ko is pillar me dikkat aayi, Hinglish me "
                "example deke samjhao kya galti hui.")
    if "Teach the concept" in prompt:
        return ("Why: the condition decides the result in farming. "
                "Mechanism: check soil and water first, then act step "
                "by step because cause leads to effect. Example: a "
                "farmer tests moisture before irrigation and saves the "
                "crop. Common mistake: copying a memorised dose "
                "without checking the field condition. Answer format: "
                "direct answer, why, mechanism, example, mistake.")
    return ""


class FakeAI:
    """Weak first (hallucinates), learns after lessons are in memory."""

    def __init__(self):
        self.calls = 0

    def __call__(self, question):
        self.calls += 1
        if self.calls <= 40:  # held-out before + first exam rounds weak
            return "I don't know, not in my notes."
        return ("Direct answer: check the condition first because in "
                "farming soil, water and weather decide the result. "
                "Step by step: first observe, then measure, then act, "
                "so the mechanism works. Example: irrigation after "
                "checking moisture saves water and crop. Common "
                "mistake: memorised dose without checking conditions. "
                + question)


class TestTeacherExam(unittest.TestCase):
    def test_agriculture_loop_teaches_and_retests_unseen(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            graph = schema.graft({}, "farming-agriculture", "Qwen3 4B")
            ai = FakeAI()
            report = tex.run_exam(
                "farming-agriculture", ask_fn=ai,
                teacher_fn=fake_teacher, graph=graph, home=home,
                rounds=3, per_pillar=2)
            self.assertEqual(len(report["pillars"]), 12)
            self.assertEqual(report["pillar_source"], "teacher")
            self.assertGreater(report["hallucination_before"],
                               report["hallucination_after"])
            self.assertGreater(report["score_after"],
                               report["score_before"])
            self.assertTrue(report["lessons"])
            self.assertGreater(report["sft_examples"], 0)
            self.assertGreater(report["dpo_pairs"], 0)
            folder = home / "topics" / "farming-agriculture"
            self.assertTrue((folder / "teacher-exam.json").is_file())
            self.assertTrue((folder / "teacher-exam.md").is_file())
            train = (folder / "train.jsonl").read_text()
            for held in report["heldout_questions"]:
                self.assertNotIn(held, train)  # held-out never trained
            self.assertTrue((folder / "preference.jsonl").is_file())
            st = tex.status("farming-agriculture", home)
            self.assertTrue(st["ran"])
            self.assertEqual(st["pillars"], 12)

    def test_teacher_rate_limit_fallback(self):
        def dead_teacher(prompt):
            raise RuntimeError("429 rate limited")
        pillars, source = tex.extract_pillars(
            "farming-agriculture", teacher_fn=dead_teacher)
        self.assertTrue(10 <= len(pillars) <= 15)
        qs = tex.generate_questions("farming-agriculture", pillars,
                                    teacher_fn=dead_teacher)
        self.assertEqual(len(qs), len(pillars) * 2)
        kinds = {q["kind"] for q in qs}
        self.assertTrue(kinds <= set(tex.QUESTION_KINDS))
        lesson, src = tex.teach_concept(
            "farming-agriculture", pillars[0], qs[0]["question"],
            "wrong", teacher_fn=dead_teacher)
        self.assertEqual(src, "fallback")
        self.assertIn("Common mistake", lesson)

    def test_grading_hallucination(self):
        bad = tex.grade_answer("Why does irrigation timing matter?",
                               "The capital of France is Paris and "
                               "football is popular.", "Irrigation")
        good = tex.grade_answer(
            "Why does irrigation timing matter?",
            "Irrigation timing matters because soil moisture decides "
            "whether roots can take water. First check moisture, then "
            "water, so the crop does not stress. Example: watering "
            "before a hot day. Common mistake: fixed schedule.",
            "Irrigation")
        self.assertGreater(bad["hallucination"], good["hallucination"])
        self.assertGreater(good["score"], bad["score"])

    def test_retest_wording_unseen(self):
        pillars = PILLARS[:10]
        first = {q["question"] for q in tex.generate_questions(
            "farming", pillars)}
        retest = {q["question"] for q in tex.generate_questions(
            "farming", pillars, round_no=1)}
        self.assertFalse(first & retest)


if __name__ == "__main__":
    unittest.main()


class TestBatchResumeAndProgress(unittest.TestCase):
    def test_200_pillars_batch_checkpoint_resume(self):
        calls = {"n": 0}

        def big_teacher(prompt):
            if "major pillars" in prompt:
                calls["n"] += 1
                start = (calls["n"] - 1) * 50
                if start >= 200:
                    return "DONE"
                lines = ["Pillar %03d" % i for i in range(start, start + 50)]
                if start + 50 >= 200:
                    lines.append("DONE")
                return "\n".join(lines)
            return fake_teacher(prompt)

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            good = lambda q: ("Direct answer because condition decides, "
                              "first check then act step by step, "
                              "example given, common mistake avoided. " + q)
            r1 = tex.run_exam("big-topic", ask_fn=good,
                              teacher_fn=big_teacher, home=home, model="Qwen3 8B",
                              batch_pillars=15, per_pillar=1, rounds=1)
            self.assertEqual(r1["pillars_total"], 200)
            self.assertEqual(r1["pillars_done"], 15)
            self.assertEqual(r1["pillars_remaining"], 185)
            self.assertFalse(r1["complete"])
            r2 = tex.run_exam("big-topic", ask_fn=good,
                              teacher_fn=big_teacher, home=home, model="Qwen3 8B",
                              batch_pillars=15, per_pillar=1, rounds=1)
            self.assertEqual(r2["pillars_done"], 30)  # resumed, not restart
            self.assertEqual(r2["passes"], 2)

    def test_progress_bar_eta_single_colour(self):
        import io
        from odin.progress import ProgressBar
        stream = io.StringIO()
        bar = ProgressBar(10, stage="Training", stream=stream)
        bar.update(done=5)
        line = bar.line()
        self.assertIn("50%", line)
        self.assertIn("ETA", line)
        self.assertIn("elapsed", line)
        self.assertEqual(line.count("\033[38;5;"), 1)  # one colour only
        bar.finish()
        self.assertIn("100%", stream.getvalue())


class TestModelCaps(unittest.TestCase):
    def test_all_8_catalogue_caps(self):
        expected = {"Qwen3 0.6B": 50, "Llama 3.2 1B Instruct": 75,
                    "Gemma 3 1B": 75, "Qwen3 1.7B": 100,
                    "Llama 3.2 3B Instruct": 150,
                    "Phi-4 Mini 3.8B": 200, "Qwen3 4B": 200,
                    "Qwen3 8B": 300}
        for name, cap in expected.items():
            self.assertEqual(tex.cap_for_model(name), cap, name)

    def test_compaction_covers_all_concepts(self):
        pillars = ["Concept %03d" % i for i in range(100)]
        dense, coverage = tex.compact_pillars(pillars, 50)
        self.assertEqual(len(dense), 50)
        covered = [c for group in coverage.values() for c in group]
        self.assertEqual(sorted(covered), sorted(pillars))

    def test_small_model_no_overkill(self):
        with tempfile.TemporaryDirectory() as tmp:
            def teacher(prompt):
                if "major pillars" in prompt:
                    return "\n".join("Pillar %03d" % i
                                     for i in range(100)) + "\nDONE"
                return fake_teacher(prompt)
            good = lambda q: ("Direct answer because condition decides, "
                              "first check then act step by step, "
                              "example, common mistake. " + q)
            report = tex.run_exam("big", ask_fn=good, teacher_fn=teacher,
                                  home=Path(tmp), model="Qwen3 0.6B",
                                  batch_pillars=500, per_pillar=1,
                                  rounds=1)
            self.assertEqual(report["pillar_cap"], 50)
            self.assertEqual(report["pillars_total"], 50)
            self.assertEqual(report["pillars_before_compaction"], 100)
            self.assertEqual(report["concepts_covered"], 100)
