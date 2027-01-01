import unittest

from odin import curriculum


class CurriculumTests(unittest.TestCase):
    def test_reasoning_families(self):
        self.assertIn("2/3", curriculum.answer("simplify 12/18"))
        self.assertIn("3/4", curriculum.answer("what is 0.75 as fraction"))
        self.assertIn("31", curriculum.answer("next prime after 29"))
        self.assertIn("= 3", curriculum.answer("log base 10 of 1000"))
        self.assertIn("600", curriculum.answer("shirt 800 with 25 percent off price"))
        self.assertIn("1/2", curriculum.answer("probability of heads in coin toss"))

    def test_language_families(self):
        self.assertIn("joyful", curriculum.answer("synonym of happy"))
        self.assertIn("cowardly", curriculum.answer("antonym of brave"))
        self.assertIn("children", curriculum.answer("plural of child"))
        self.assertIn("went", curriculum.answer("past tense of go"))
        self.assertIn("separate", curriculum.answer("correct spelling: seperate or separate"))

    def test_training_rows_broad(self):
        rows = curriculum.training_rows()
        self.assertGreater(len(rows), 80)
        self.assertTrue(all(r["prompt"] and r["response"] for r in rows))

    def test_plan_block_domains(self):
        self.assertIn("science", curriculum.plan_block("explain gravity force"))
        self.assertIn("coding", curriculum.plan_block("python function bug"))
        self.assertEqual("", curriculum.plan_block("hello there friend"))


if __name__ == "__main__":
    unittest.main()
