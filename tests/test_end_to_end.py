"""End-to-end generality test.

Builds a project from nothing in a temporary directory: a different profile, a
different claim kind, a different comparison, evidence of a different shape, and
a verifier I write inline. It runs `lab` as a subprocess. Nothing in the spine is
patched for it.

If this test passes, adding a kind of problem costs a directory, not a code
change. That is the property the user asked for, so it is asserted here rather
than described in prose.
"""

import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

LAB = Path(__file__).resolve().parent.parent / "lab"
PY = sys.executable


def run(args, cwd):
    # --project is the whole point: the spine is told where the problem is,
    # rather than inferring it from where the script lives.
    return subprocess.run([PY, str(LAB), "--project", str(cwd)] + args, cwd=cwd,
                          capture_output=True, text=True, timeout=120)


class TestNewProblemNeedsNoCode(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def config(self, **over):
        text = textwrap.dedent("""
            [problem]
            question = "Is the bound attainable?"

            [profile]
            check_kinds = ["formal"]
            comparisons = ["derivation"]
            prior = "none"
            exposure = "blind"
        """)
        for key, value in over.items():
            text = text.replace(f'{key} = ', f'{key} = {value} # ')
        (self.root / "problem.toml").write_text(text)

    def test_a_formal_claim_runs_without_claiming_independent_confirmation(self):
        self.config()
        l0 = self.root / "l0"
        l0.mkdir()
        (l0 / "premises.md").write_text("Every element of S is a positive integer.\n")

        exp = self.root / "experiments" / "e001"
        exp.mkdir(parents=True)
        (exp / "experiment.toml").write_text(textwrap.dedent("""
            id = "e001"
            title = "Greedy bound on S"
            plan = "For every positive integer n up to 40, the constructed value stays within the bound."
            code = "derive.py"
            verifier = "verify.py"
            produces = "results.csv"
            timeout_s = 30
            p_confirm = 0.5

            [claim]
            statement = "The constructed quantity stays within the derived bound for all n up to 40."
            falsifier = "Any n up to 40 where the constructed quantity exceeds the bound."
            check = "formal"
            against = "derivation"
            predicate = "constructed quantity within derived bound"
            object = "n in 1..40"
            regime = ""
            evidence = []

            [prior]
            nearest = []
            difference = ""

            [novelty]
            queries = []
            sources = []
        """))
        (exp / "derive.py").write_text(textwrap.dedent("""
            import os
            out = os.environ["OUT"]
            rows = []
            worst = 0.0
            for n in range(1, 41):
                value = sum(1 for k in range(1, n + 1) if n % k == 0)
                bound = 2 * (n ** 0.5)
                rows.append(f"{n},{value},{bound:.6f}")
                worst = max(worst, value - bound)
            with open(os.path.join(out, "results.csv"), "w") as fh:
                fh.write("n,value,bound\\n" + "\\n".join(rows) + "\\n")
            print(f"max excess {worst:.4f}")
        """))
        (exp / "verify.py").write_text(textwrap.dedent("""
            import csv, json, sys
            payload = json.load(sys.stdin)
            worst = None
            n_at = None
            with open(payload["artifact"]) as fh:
                for row in csv.DictReader(fh):
                    excess = float(row["value"]) - float(row["bound"])
                    if worst is None or excess > worst:
                        worst, n_at = excess, row["n"]
            passed = worst <= 0
            print(json.dumps({
                "passed": passed,
                "falsifier_triggered": not passed,
                "metrics": {"gap": round(worst, 6), "decisive": f"max_excess_at_n={n_at}"},
                "diagnostics": {},
                "conclusion": ("The divisor count never exceeded twice the square root of n; "
                               "the maximum excess was %.4f at n=%s." % (worst, n_at)),
            }))
        """))

        init = run(["init", "--l0", "l0"], self.root)
        self.assertEqual(init.returncode, 0, init.stderr)

        result = run(["run", "experiments/e001"], self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("passed", result.stdout)
        self.assertIn("mode manual", result.stdout)  # no proposal: the author saw it

        report = run(["report"], self.root)
        self.assertEqual(report.returncode, 0, report.stderr)
        text = (self.root / "reports" / "report.md").read_text()
        self.assertIn("- attempts: 1", text)
        self.assertIn("confirmatory, held out: 0", text)
        self.assertIn("exploratory: 1", text)
        self.assertIn("check kinds: formal", text)
        self.assertIn("comparisons: derivation", text)

    def test_an_unknown_axis_stops_the_spine_instead_of_guessing(self):
        self.config(check_kinds='["metric"]')
        text = (self.root / "problem.toml").read_text().replace(
            'check_kinds = ["metric"]', 'check_kinds = ["vibes"]')
        (self.root / "problem.toml").write_text(text)
        (self.root / "l0").mkdir()
        (self.root / "l0" / "x.txt").write_text("x\n")
        run(["init", "--l0", "l0"], self.root)
        result = run(["propose", "--problem", "x"], self.root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unknown check_kinds", result.stderr)

    def test_a_missing_profile_stops_the_spine(self):
        (self.root / "l0").mkdir()
        (self.root / "l0" / "x.txt").write_text("x\n")
        run(["init", "--l0", "l0"], self.root)
        (self.root / "problem.toml").unlink()
        result = run(["propose", "--problem", "x"], self.root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no problem.toml", result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
