"""The record brief: grouped by question, and honest about contested quantities.

The prompt used to carry the last ten verdicts and nothing else. When thirty
attempts sit on one question, those ten describe only that question, and a
quantity the record has measured both ways reads as settled. That is not a
hypothetical: a critic refused a claim to resolve the mentor-credit premium's sign
as "trivial" because it believed the premium was already documented positive,
while an earlier attempt in the same record had reported the opposite sign.

So the brief groups by agenda question, shows each question's tally and its newest
verdicts, and names any measurement the record reports with both signs.
"""

import unittest

from test_prior import lab


def attempt(n, q="Q1", status="passed", metric=None):
    result = {"status": status, "claim": {"answers": q, "statement": f"claim {n}"}}
    if metric:
        result["result"] = {"metrics": {"decisive": metric}}
    return (f"exp-{n:04d}", {"finished": result})


class TestRecordBrief(unittest.TestCase):
    def setUp(self):
        self.real = lab.index
        self.rows = dict([
            attempt(1, "Q1", "passed", "exp0042_lower=1.12"),
            attempt(2, "Q1", "rejected", "exp0042_t_lower=-2.38"),
            attempt(3, "Q2", "passed", "gap=0.5"),
            attempt(4, "Q2", "rejected", "gap=-0.5"),
        ])
        lab.index = lambda: self.rows

    def tearDown(self):
        lab.index = self.real

    def test_groups_by_question_with_a_tally(self):
        text = lab.own_results_brief()
        self.assertIn("### Q1 — 2 attempt(s), 1 passed", text)
        self.assertIn("### Q2 — 2 attempt(s), 1 passed", text)

    def test_a_quantity_with_two_signs_is_called_contested(self):
        text = lab.own_results_brief()
        self.assertIn("contested: exp0042_lower: +1.12 (`exp-0001`) against -2.38 (`exp-0002`)", text)

    def test_a_generic_metric_name_is_not_called_contested(self):
        # "gap" in two designs is two different quantities wearing one word.
        text = lab.own_results_brief()
        self.assertNotIn("contested: gap", text)

    def test_the_correction_suffix_does_not_hide_the_same_quantity(self):
        text = lab.own_results_brief()
        self.assertIn("exp0042_lower", text)


if __name__ == "__main__":
    unittest.main()
