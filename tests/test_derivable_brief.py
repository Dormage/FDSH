"""The passed-artifact brief: complete index, newest previews, bounded size.

The prompt is handed to the agent as a single command-line argument, and Linux caps
one argument at 128 KiB. The brief used to print every passed experiment's claim and
its artifact head, so a successful record grew the prompt until the launch failed
with E2BIG after two hundred verdicts — a rich record made the harness unrunnable.
These tests pin the two properties that keep it runnable: the index stays complete,
and only the newest artifacts keep their rows.
"""

import unittest
from pathlib import Path

from test_prior import lab


def row(n, head="col\n1\n2", claim="A claim."):
    return {
        "experiment_id": f"e{n:03d}",
        "attempt": f"exp-{n:04d}",
        "depth": 0,
        "title": f"title {n}",
        "claim": claim,
        "artifacts": [{"name": "results.csv", "size": 10, "head": head}],
    }


class TestDerivableBrief(unittest.TestCase):
    def setUp(self):
        self.real = lab.available_inputs
        self.rows = [row(n) for n in range(1, 31)]
        lab.available_inputs = lambda: self.rows

    def tearDown(self):
        lab.available_inputs = self.real

    def test_every_passed_artifact_is_indexed(self):
        text = lab.derivable_brief(preview=3)
        for n in range(1, 31):
            self.assertIn(f"e{n:03d} [exp-{n:04d}", text)

    def test_only_the_newest_keep_their_rows(self):
        text = lab.derivable_brief(preview=3)
        self.assertEqual(text.count("  results.csv:"), 3)
        # The three newest are e028, e029, e030.
        tail = text.split("- e028")[1]
        self.assertIn("results.csv:", tail)
        self.assertNotIn("results.csv:", text.split("- e026")[1].split("- e027")[0])

    def test_the_omitted_previews_are_counted(self):
        text = lab.derivable_brief(preview=3)
        self.assertIn("27 older artifact preview(s) omitted", text)

    def test_a_long_claim_is_cut_and_marked(self):
        self.rows = [row(1, claim="x" * 900)]
        text = lab.derivable_brief(preview=1, claim_chars=100)
        line = [l for l in text.splitlines() if l.strip().startswith("claim:")][0]
        self.assertLess(len(line), 130)
        self.assertTrue(line.endswith("…"))
        self.assertIn("results.csv:", text)   # the newest still shows its rows


if __name__ == "__main__":
    unittest.main()
