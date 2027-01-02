import json
import tempfile
import unittest
from pathlib import Path

from odin import capabilities as cap

EXAMPLES = Path(__file__).resolve().parent.parent / "examples" / "capabilities"

PAPER = """1. What does photosynthesis do? [5 marks]
2. What does gravity do? [5 marks]
3. What is the capital of France? [2 marks]
4. Name the process plants use to make food. [3 marks]"""
ANSWERS = [
    "Photosynthesis converts sunlight water and carbon dioxide into "
    "glucose and oxygen",
    "Gravity pulls objects toward Earth",
    "Paris",
]
SCRIPT = """1. Photosynthesis converts sunlight, water and carbon dioxide into glucose and oxygen.
2. Gravity pulls objects.
3. Paris"""


class TestPlanning(unittest.TestCase):
    def test_tutor_plan_has_required_capabilities(self):
        caps = cap.plan_capabilities(
            "tutor-assist AI",
            "helps a teacher, students ask doubts, check answer "
            "scripts from scans")
        ids = [c["id"] for c in caps]
        for required in ("answer-key-maker", "answer-script-checker",
                         "doubt-queue", "progress-report",
                         "scan-and-read"):
            self.assertIn(required, ids)
        for c in caps:
            for key in ("id", "name", "what_it_does", "inputs",
                        "outputs", "steps", "kind"):
                self.assertTrue(c[key], (c["id"], key))
            self.assertEqual(c["status"], "ready")
            self.assertIn(c["runner"], cap.RUNNERS)
        checker = next(c for c in caps
                       if c["id"] == "answer-script-checker")
        self.assertIn("OCR", checker["name"] + checker["what_it_does"])

    def test_erudito_topic_also_education(self):
        self.assertEqual(cap.detect_domain("Erudito tutor AI"),
                         "education")

    def test_each_domain_gets_real_tools(self):
        cases = {
            "shop billing and stock": "business",
            "clinic patient health": "health",
            "legal contract documents": "legal",
            "coding python software": "coding",
            "farming crop soil": "farming",
            "customer support helpdesk": "support",
        }
        for topic, domain in cases.items():
            caps = cap.plan_capabilities(topic)
            self.assertEqual(cap.detect_domain(topic), domain, topic)
            self.assertGreaterEqual(len(caps), 5, topic)
            self.assertTrue(all(c["runner"] in cap.RUNNERS
                                for c in caps), topic)

    def test_generic_topic_gets_generic_set(self):
        caps = cap.plan_capabilities("astronomy club companion")
        ids = {c["id"] for c in caps}
        self.assertEqual(cap.detect_domain("astronomy club companion"),
                         "generic")
        for required in ("document-reader", "field-extractor",
                         "summary-maker", "rubric-checker",
                         "question-queue", "progress-report",
                         "reminder-planner"):
            self.assertIn(required, ids)

    def test_cross_cutting_signals_add_tools(self):
        # A farming topic that mentions scanning bills + deadlines
        # picks up the generic reader/extractor on top of farm tools.
        caps = cap.plan_capabilities(
            "farming crop helper",
            "scan bill photos, extract amounts, deadline reminders")
        runners = {c["runner"] for c in caps}
        self.assertIn("extract_fields", runners)
        self.assertIn("make_reminder_plan", runners)
        ids = [c["id"] for c in caps]
        self.assertEqual(len(ids), len(set(ids)))  # no duplicates

    def test_plan_is_deterministic(self):
        self.assertEqual(cap.plan_capabilities("tutor AI"),
                         cap.plan_capabilities("tutor AI"))

    def test_teacher_enrichment_needs_strong_teacher(self):
        caps = cap.plan_capabilities("tutor AI")
        with self.assertRaises(cap.TeacherRequiredError) as ctx:
            cap.enrich_capabilities_with_teacher(caps, "tutor AI")
        self.assertIn("will not invent", str(ctx.exception))

    def test_teacher_enrichment_merges_and_marks_planned(self):
        caps = cap.plan_capabilities("tutor AI")

        def teacher(prompt):
            self.assertIn("answer-key-maker", prompt)
            return json.dumps([
                {"id": "timetable-maker", "name": "Timetable maker",
                 "what_it_does": "Builds a weekly class timetable.",
                 "inputs": ["subjects", "free slots"],
                 "outputs": ["timetable"],
                 "steps": ["Collect slots", "Fill the week"],
                 "kind": "workflow"},
                {"id": "doubt-queue", "name": "Duplicate",
                 "what_it_does": "dup", "inputs": [], "outputs": [],
                 "steps": [], "kind": "queue"},
            ])

        merged = cap.enrich_capabilities_with_teacher(
            caps, "tutor AI", teacher_fn=teacher)
        self.assertEqual(len(merged), len(caps) + 1)
        added = merged[-1]
        self.assertEqual(added["id"], "timetable-maker")
        self.assertEqual(added["source"], "teacher")
        # No local runner exists, so it must not claim to be ready.
        self.assertEqual(added["status"], "planned")
        with self.assertRaises(ValueError):
            cap.run_capability(added)


class TestRegistry(unittest.TestCase):
    def test_registry_roundtrip_add_remove_status(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            caps = cap.plan_capabilities("tutor-assist AI")
            path = cap.save_capabilities(folder, caps,
                                         topic="tutor-assist AI",
                                         ai_name="Erudito")
            self.assertTrue(path.is_file())
            loaded = cap.load_capabilities(folder)
            self.assertEqual([c["id"] for c in loaded],
                             [c["id"] for c in caps])
            self.assertEqual(cap.list_capabilities(folder), loaded)

            status = cap.capability_status(folder)
            self.assertEqual(status["total"], len(caps))
            self.assertEqual(status["ready"], len(caps))
            self.assertIn("Erudito has", cap.capability_status_text(folder))

            extra = {"id": "timetable-maker", "name": "Timetable maker",
                     "what_it_does": "Builds a timetable.",
                     "inputs": ["slots"], "outputs": ["timetable"],
                     "steps": ["Fill slots"], "kind": "workflow"}
            cap.add_capability(folder, extra)
            self.assertIn("timetable-maker",
                          cap.capability_status(folder)["ids"])
            self.assertEqual(
                cap.capability_status(folder)["planned"], 1)

            self.assertTrue(cap.set_capability_status(
                folder, "timetable-maker", "disabled"))
            self.assertEqual(
                cap.capability_status(folder)["disabled"], 1)

            self.assertTrue(cap.remove_capability(folder,
                                                  "timetable-maker"))
            self.assertFalse(cap.remove_capability(folder,
                                                   "timetable-maker"))
            self.assertNotIn("timetable-maker",
                             cap.capability_status(folder)["ids"])

    def test_empty_folder_registry(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(cap.load_capabilities(td), [])
            self.assertEqual(cap.capability_status(td)["total"], 0)
            self.assertIn("No capabilities saved yet",
                          cap.capability_status_text(td))


class TestAnswerKeyAndScriptCheck(unittest.TestCase):
    def test_end_to_end_exact_scores(self):
        key = cap.make_answer_key(PAPER, ANSWERS,
                                  title="Class 7 Science - Answer Key")
        self.assertEqual(key["total_marks"], 15)
        self.assertEqual(key["missing_answers"], [4])
        self.assertFalse(key["complete"])
        self.assertIn("TEACHER TO PROVIDE", key["markdown"])

        result = cap.check_answer_script(key, SCRIPT,
                                         student_name="Asha")
        by_number = {r["number"]: r for r in result["results"]}
        self.assertEqual(by_number[1]["score"], 5)   # full match
        self.assertEqual(by_number[1]["fraction"], 1.0)
        # 3 of 5 key points (gravity, pull, object) of 5 marks = 3.
        self.assertEqual(by_number[2]["score"], 3)
        self.assertEqual(by_number[2]["fraction"], 0.6)
        self.assertEqual(by_number[2]["missing_points"],
                         ["toward", "earth"])
        self.assertEqual(by_number[3]["score"], 2)   # exact short answer
        self.assertIsNone(by_number[4]["score"])     # never guessed
        self.assertEqual(result["unscored"], [4])
        self.assertEqual(result["total_score"], 10)
        self.assertEqual(result["total_marks"], 12)
        self.assertEqual(result["percent"], 83.3)
        self.assertIn("Score: 10 / 12 (83.3%)", result["report"])
        self.assertIn("Missing key points: toward, earth",
                      result["report"])

    def test_fixture_files_end_to_end(self):
        questions = (EXAMPLES / "sample-questions.txt").read_text()
        answers = (EXAMPLES / "sample-teacher-answers.txt").read_text()
        script = (EXAMPLES / "sample-answer-script.txt").read_text()
        key = cap.make_answer_key(questions, answers)
        self.assertEqual(key["missing_answers"], [4])
        result = cap.check_answer_script(key, script)
        self.assertEqual((result["total_score"], result["total_marks"]),
                         (10, 12))

    def test_structured_qa_text_and_dict_answers(self):
        key = cap.make_answer_key(
            "Q1. What is 2 + 2? [1 marks]\nA1. 4\n"
            "Q2. Colour of the sky?\nA2. Blue")
        self.assertTrue(key["complete"])
        result = cap.check_answer_script(key, "A1. 4\nA2. Green")
        self.assertEqual(result["total_score"], 1)
        self.assertEqual(result["total_marks"], 2)

        key2 = cap.make_answer_key(PAPER, {1: ANSWERS[0], 2: ANSWERS[1],
                                           3: ANSWERS[2], 4: "Photosynthesis"})
        self.assertTrue(key2["complete"])

    def test_wrong_and_blank_answers_score_zero(self):
        key = cap.make_answer_key(PAPER, ANSWERS)
        result = cap.check_answer_script(key, "1. I do not know.\n3. London")
        by_number = {r["number"]: r for r in result["results"]}
        self.assertEqual(by_number[1]["score"], 0)
        self.assertEqual(by_number[2]["score"], 0)
        self.assertEqual(by_number[2]["verdict"], "no answer written")
        self.assertEqual(by_number[3]["score"], 0)


class TestExtractTextOCR(unittest.TestCase):
    def test_text_and_markdown_files(self):
        with tempfile.TemporaryDirectory() as td:
            for name in ("notes.txt", "notes.md"):
                path = Path(td) / name
                path.write_text("Hello Odin\nSecond line",
                                encoding="utf-8")
                out = cap.extract_text(path)
                self.assertEqual(out["text"], "Hello Odin\nSecond line")
                self.assertEqual(out["method"], "text file")

    def test_ocr_missing_is_honest_error_never_fake(self):
        with tempfile.TemporaryDirectory() as td:
            image = Path(td) / "script.png"
            image.write_bytes(b"\x89PNG not really an image")
            with self.assertRaises(cap.OCRUnavailableError) as ctx:
                cap.extract_text(image, which=lambda name: None)
            message = str(ctx.exception)
            self.assertIn("not installed", message)
            self.assertIn("tesseract", message)
            self.assertIn("will not fake", message)
            status = cap.ocr_status(which=lambda name: None)
            self.assertFalse(status["available"])

    def test_ocr_with_tesseract_binary_mocked(self):
        with tempfile.TemporaryDirectory() as td:
            image = Path(td) / "script.jpg"
            image.write_bytes(b"fake jpeg bytes")
            calls = []

            def runner(cmd):
                calls.append(cmd)
                return "1. Paris\n2. Gravity pulls objects\n"

            out = cap.extract_text(
                image, which=lambda name: "/usr/bin/tesseract",
                ocr_runner=runner)
            self.assertIn("Paris", out["text"])
            self.assertEqual(out["method"], "tesseract OCR")
            self.assertEqual(calls[0][0], "/usr/bin/tesseract")
            self.assertEqual(calls[0][2], "stdout")

    def test_unsupported_and_missing_files(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "paper.pdf"
            path.write_bytes(b"%PDF")
            with self.assertRaises(ValueError):
                cap.extract_text(path)
            with self.assertRaises(FileNotFoundError):
                cap.extract_text(Path(td) / "nope.txt")


class TestQueueAndHelpers(unittest.TestCase):
    def test_doubt_queue_add_list_resolve(self):
        with tempfile.TemporaryDirectory() as td:
            first = cap.add_doubt(td, "Why is the sky blue?",
                                  asked_by="Asha", subject="Science")
            second = cap.add_doubt(td, "What is 7 x 8?",
                                   asked_by="Ravi", subject="Maths")
            self.assertEqual((first["id"], second["id"]), ("D1", "D2"))
            self.assertEqual(cap.doubt_queue_status(td),
                             {"total": 2, "open": 2, "resolved": 0})

            resolved = cap.resolve_doubt(td, "D2", "56")
            self.assertEqual(resolved["status"], "resolved")
            open_doubts = cap.list_doubts(td, status="open")
            self.assertEqual([d["id"] for d in open_doubts], ["D1"])
            # Open first in the full list too.
            self.assertEqual(cap.list_doubts(td)[0]["id"], "D1")
            text = cap.format_doubts(cap.list_doubts(td))
            self.assertIn("1 open, 1 resolved", text)
            self.assertIn("Answer: 56", text)
            with self.assertRaises(ValueError):
                cap.resolve_doubt(td, "D99", "nope")
            with self.assertRaises(ValueError):
                cap.add_doubt(td, "   ")

    def test_extract_fields(self):
        text = ("Name: Ravi Kumar\nTotal: Rs 1,500\n"
                "Email ravi@example.com, phone +91 98765 43210\n"
                "Date: 2027-01-05, due 10/01/2027")
        fields = cap.extract_fields(text, fields=["Name", "Total",
                                                  "Missing"])
        self.assertEqual(fields["Name"], "Ravi Kumar")
        self.assertEqual(fields["Missing"], "")  # never guessed
        self.assertEqual(fields["emails"], ["ravi@example.com"])
        self.assertTrue(fields["phones"])
        self.assertIn("2027-01-05", fields["dates"])
        self.assertTrue(fields["amounts"])

    def test_summarize_and_rubric(self):
        text = ("Plants make food by photosynthesis. Photosynthesis "
                "uses sunlight and water. The school bell rang loudly "
                "in the morning. Photosynthesis gives plants glucose "
                "and releases oxygen.")
        summary = cap.summarize_text(text, max_sentences=2)
        self.assertIn("photosynthesis", summary.lower())
        self.assertLessEqual(summary.count(". "), 1)

        result = cap.score_against_rubric(
            "Dear customer, your order is ready. Please collect it "
            "tomorrow.",
            [{"criterion": "Greeting", "keywords": ["dear"], "marks": 1},
             {"criterion": "Clear next step",
              "keywords": ["collect", "tomorrow"], "marks": 2},
             {"criterion": "Apology", "keywords": ["sorry"], "marks": 1}])
        self.assertEqual(result["total_score"], 3)
        self.assertEqual(result["total_marks"], 4)
        self.assertIn("missing: sorry", result["report"])

    def test_progress_report_and_reminders(self):
        report = cap.progress_report(
            {"name": "Asha", "period": "December",
             "scores": [6, 8, 10], "total": 20, "completed": 15,
             "strong_topics": ["Algebra"], "weak_topics": ["Geometry"],
             "open_items": 2, "resolved_items": 5},
            title="Asha - Progress Report")
        self.assertIn("Average score: 8.0", report)
        self.assertIn("Completed: 15 of 20 (75.0%)", report)
        self.assertIn("Trend: improving (6 -> 10)", report)
        self.assertIn("practise Geometry first", report)

        plan = cap.make_reminder_plan([
            {"title": "Maths test", "date": "2027-01-10"},
            {"title": "Fees due", "date": "05/01/2027"},
            {"title": "Science project"},
        ])
        self.assertEqual([r["title"] for r in plan["reminders"]],
                         ["Fees due", "Maths test", "Science project"])
        self.assertIn("date not set: Science project", plan["text"])


class TestTrainingExamplesAndDispatch(unittest.TestCase):
    def test_training_examples_teach_the_tools(self):
        caps = cap.plan_capabilities("tutor-assist AI")
        rows = cap.training_examples(caps, ai_name="Erudito")
        self.assertEqual(len(rows), 2 + 2 * len(caps))
        for row in rows:
            self.assertTrue(row["question"])
            self.assertTrue(row["answer"])
        joined = "\n".join(r["question"] + r["answer"] for r in rows)
        for name in ("Answer-key maker", "Answer-script checker",
                     "Doubt queue", "Progress report"):
            self.assertIn(name, joined)
        self.assertIn("not just a chatbot", rows[0]["answer"])

    def test_format_capabilities_plain_language(self):
        text = cap.format_capabilities(
            cap.plan_capabilities("tutor AI"), ai_name="Erudito")
        self.assertIn("Erudito can do real work, not just chat", text)
        self.assertIn("1. Answer-key maker (ready to use)", text)
        self.assertIn("You give:", text)
        self.assertIn("You get:", text)

    def test_run_capability_dispatch(self):
        key = cap.run_capability("answer-key-maker",
                                 questions_text=PAPER, answers=ANSWERS)
        self.assertEqual(key["total_marks"], 15)
        with tempfile.TemporaryDirectory() as td:
            entry = cap.run_capability("doubt-queue", folder=td,
                                       question="Why is the sky blue?")
            self.assertEqual(entry["id"], "D1")
        with self.assertRaises(ValueError):
            cap.run_capability("no-such-capability")


if __name__ == "__main__":
    unittest.main()
