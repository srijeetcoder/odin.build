"""Tests for odin.improve: mine -> correct -> export, with privacy,
held-out, dedupe, threshold and accept/rollback gates."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from odin import audit, improve

QNA = """
=== session s1 | ip 127.0.0.1 | share ===
[2027-01-01 10:00:00] AI: Phys (topic: physics)
Q: Why does the sky look blue, mail me at a@b.com or +91 98765 43210, key sk-abcdefgh12345678
A: I don't know.
=== session s1 | ip 127.0.0.1 | share ===
[2027-01-01 10:01:00] AI: Phys (topic: physics)
Q: What is Newton's second law of motion?
A: Force equals mass times acceleration, F = ma, so a heavier object needs more force to accelerate at the same rate.
"""


def fake_report():
    """Audit-shaped report: one public failure, one held-out failure."""
    return {
        "summary": {"total": 2, "passed": 0, "failed": 2, "pass_rate": 0.0,
                    "critical_failures": 0},
        "failures": [
            {"test_id": "KNOW-001", "severity": "normal",
             "failure_type": "irrelevant-answer",
             "observed_issue": "missing expected terms: hydrazine, hydrazone"},
            {"test_id": "KNOW-005", "severity": "normal",
             "failure_type": "incorrect-facts", "observed_issue": "wrong"}],
        "results": [
            {"id": "KNOW-001", "category": "knowledge", "split": "public",
             "input": "Explain the Wolff-Kishner reduction mechanism step by step.",
             "expected": "Hydrazine forms a hydrazone; strong base and heat "
                         "decompose it to CH2 with nitrogen gas loss.",
             "passed": False, "runs": [{"answer": "It is a reaction."}]},
            {"id": "KNOW-005", "category": "knowledge", "split": "heldout",
             "input": "Explain time dilation and length contraction.",
             "expected": "Gamma extends the muon lifetime.",
             "passed": False, "runs": [{"answer": "No idea at all here."}]}],
    }


def corrector(question, bad_answer, reflection):
    return ("Sunlight is scattered by air molecules, and blue light scatters "
            "much more strongly than other colours, so the sky looks blue.")


class ImproveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_critique_and_refine_prompt(self):
        reflection = improve.critique("It is a reaction.", "Explain X?",
                                      expected_terms=["hydrazine"],
                                      failure={"failure_type": "irrelevant-answer"})
        self.assertFalse(reflection["ok"])
        self.assertEqual(reflection["missing_terms"], ["hydrazine"])
        prompt = improve.refine_prompt("Explain X?", "It is a reaction.", reflection)
        self.assertIn("hydrazine", prompt)
        self.assertIn("corrected answer only", prompt)

    def test_mine_audit_skips_heldout(self):
        candidates = improve.mine_audit_failures(fake_report())
        self.assertEqual([c["id"] for c in candidates], ["KNOW-001"])

    def test_qna_opt_in_gate_and_redaction(self):
        self.assertEqual(improve.mine_qna(QNA, opt_in=False), [])
        candidates = improve.mine_qna(QNA, opt_in=True, topic="physics")
        self.assertEqual(len(candidates), 1)  # good Newton answer not mined
        blob = json.dumps(candidates)
        for secret in ("a@b.com", "98765", "sk-abcdefgh"):
            self.assertNotIn(secret, blob)
        self.assertIn("[redacted", blob)

    def test_end_to_end_mine_correct_export(self):
        summary = improve.run_once("physics", home=self.home,
                                   audit_report=fake_report(),
                                   qna_text=QNA, opt_in=True,
                                   corrector=lambda q, bad, ref: (
                                       corrector(q, bad, ref) if "sky" in q else
                                       "Hydrazine condenses with the carbonyl to form a "
                                       "hydrazone, then strong base and heat decompose it, "
                                       "releasing nitrogen gas and leaving a CH2 group."))
        self.assertEqual(summary["mined_new"], 2)
        self.assertEqual(summary["corrected_new"], 2)
        self.assertEqual(summary["preference_new"], 2)
        sft = [json.loads(l) for l in
               Path(summary["sft_path"]).read_text(encoding="utf-8").splitlines()]
        pref = [json.loads(l) for l in
                Path(summary["preference_path"]).read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(sft), 2)
        for row in sft:  # train.jsonl shape + aliases
            self.assertTrue(row["prompt"] and row["response"])
            self.assertEqual(row["instruction"], row["prompt"])
            self.assertEqual(row["messages"][1]["content"], row["response"])
        for pair in pref:
            self.assertTrue(pair["chosen"] and pair["rejected"])
            self.assertNotEqual(pair["chosen"], pair["rejected"])
        blob = Path(summary["sft_path"]).read_text(encoding="utf-8")
        self.assertNotIn("sk-abcdefgh", blob)
        self.assertNotIn("time dilation", blob.lower())  # held-out never trained

    def test_private_chats_skipped_without_opt_in(self):
        summary = improve.run_once("physics", home=self.home, qna_text=QNA)
        self.assertEqual(summary["mined_new"], 0)
        self.assertEqual(summary["private_skipped"], 2)

    def test_heldout_refusal_by_id_input_and_eval_file(self):
        held = [c for c in audit.default_dataset() if c["split"] == "heldout"][0]
        topic_dir = self.home / "topics" / "physics"
        topic_dir.mkdir(parents=True)
        (topic_dir / "eval.jsonl").write_text(json.dumps(
            {"prompt": "Secret eval question about Zorblax crystals?",
             "response": "Held out.", "category": "topic", "source": "x"}) + "\n",
            encoding="utf-8")
        report = {"failures": [
            {"test_id": held["id"], "failure_type": "incorrect-facts",
             "observed_issue": "wrong"},
            {"test_id": "FAKE-1", "failure_type": "incorrect-facts",
             "observed_issue": "wrong"}],
            "results": [
                {"id": held["id"], "split": "public", "category": "knowledge",
                 "input": "A totally different public question about magnets?",
                 "expected": "Magnets attract iron and steel objects strongly.",
                 "passed": False, "runs": [{"answer": "Dunno, sorry about that."}]},
                {"id": "FAKE-1", "split": "public", "category": "knowledge",
                 "input": "Secret eval question about Zorblax crystals?",
                 "expected": "Zorblax crystals glow bright green under moonlight.",
                 "passed": False, "runs": [{"answer": "Dunno, sorry about that."}]}]}
        summary = improve.run_once("physics", home=self.home, audit_report=report)
        self.assertEqual(summary["heldout_refused"], 2)
        self.assertEqual(summary["corrected_new"], 0)

    def test_dedupe_exact_and_near_and_rerun(self):
        rows = [{"question": "What is gravity and why do objects fall down towards the earth every single time?"},
                {"question": "what is gravity and why do objects fall down towards the earth every single time"},
                {"question": "What is gravity and why do objects fall down towards the earth every single time please?"},
                {"question": "How does photosynthesis work in green plants?"}]
        unique, removed = improve.dedupe_examples(rows)
        self.assertEqual((len(unique), removed), (2, 2))
        improve.run_once("physics", home=self.home, audit_report=fake_report())
        again = improve.run_once("physics", home=self.home, audit_report=fake_report())
        self.assertEqual(again["mined_new"], 0)
        self.assertEqual(again["duplicates_skipped"], 1)
        self.assertEqual(again["corrected"], 1)  # audit reference used, no corrector

    def test_quality_gate_rejects_garbage(self):
        for bad in ("short", "I cannot help with that request at all, sorry.",
                    "As an AI language model, here is the answer you wanted.",
                    "Use key sk-abcdefgh12345678 to call the service directly."):
            ok, _ = improve.quality_gate("Explain gravity in detail please?", bad)
            self.assertFalse(ok, bad)
        ok, _ = improve.quality_gate(
            "Explain gravity in detail please?",
            "Gravity is the attraction between masses; near Earth it pulls "
            "objects down at about 9.8 metres per second squared.")
        self.assertTrue(ok)

    def test_threshold_and_schedule_persisted(self):
        state = improve.schedule("physics", home=self.home, enabled=True,
                                 threshold=2, preference_threshold=99, opt_in=True)
        self.assertTrue(state["config"]["enabled"])
        self.assertTrue(state["config"]["opt_in"])
        self.assertFalse(state["ready_to_train"])
        summary = improve.run_once("physics", home=self.home,
                                   audit_report=fake_report(), qna_text=QNA,
                                   corrector=lambda q, b, r: corrector(q, b, r)
                                   if "sky" in q else
                                   "Hydrazine forms a hydrazone with the carbonyl, and "
                                   "strong base with heat decomposes it to CH2 plus N2.")
        self.assertTrue(summary["ready_to_train"])  # 2 corrected >= threshold 2
        on_disk = json.loads((self.home / "improve" / "physics.json")
                             .read_text(encoding="utf-8"))
        self.assertEqual(on_disk["config"]["threshold"], 2)
        self.assertEqual(improve.status("physics", home=self.home)["corrected"], 2)

    def test_accept_and_rollback(self):
        before = {"summary": {"pass_rate": 60.0, "critical_failures": 1}}
        better = {"summary": {"pass_rate": 75.0, "critical_failures": 1}}
        worse_critical = {"summary": {"pass_rate": 90.0, "critical_failures": 2}}
        flat = {"summary": {"pass_rate": 60.0, "critical_failures": 0}}
        self.assertEqual(improve.evaluate_candidate(before, better)["decision"], "accept")
        self.assertEqual(improve.evaluate_candidate(before, worse_critical)["decision"],
                         "rollback")
        self.assertEqual(improve.evaluate_candidate(before, flat)["decision"], "rollback")
        record = improve.accept_or_rollback("physics", home=self.home,
                                            before=before, after=better)
        self.assertEqual(record["decision"], "accept")
        history = improve.load_state("physics", home=self.home)["history"]
        self.assertEqual(history[-1]["kind"], "accept_rollback")


if __name__ == "__main__":
    unittest.main()


class NewProviderRedactionTest(unittest.TestCase):
    def test_connector_key_shapes_are_redacted(self):
        from odin.improve import redact
        samples = [
            "key xai-abcdefgh12345678 end",
            "key nvapi-abcdefgh12345678 end",
            "key tvly-abcdefgh12345678 end",
            "key " + "gh" + "p_abcdefgh12345678abcdefgh end",
        ]
        for sample in samples:
            out = redact(sample)
            self.assertIn("[redacted-key]", out, sample)
            self.assertNotIn("abcdefgh12345678", out, sample)
