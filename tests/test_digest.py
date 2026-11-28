"""The digest: one page, and every line a fact that could be otherwise.

A digest that restates the report with fewer words is a summary, and summaries are
how thin work comes to look finished. The tests here are about the sentences that
are supposed to stop that: a claim asserted by three attempts is counted once, a
project with no confirmatory attempt says so, a corpus where one paper contributed
nothing says so, and a project with no derivation edges says it is a list rather
than a structure.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_prior import FAKE_DSH, lab, make_project

LAB = Path(__file__).resolve().parent.parent / "lab"


class TestDigest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = make_project(self.tmp, prior="none", corpus="")
        self.bin = self.root / "fake_dsh.py"
        self.bin.write_text(FAKE_DSH)
        self.bin.chmod(0o755)
        self.run_lab("init", "--l0", "l0")

    def tearDown(self):
        lab.configure_project(LAB.parent)

    def run_lab(self, *args, ok=True, env=None):
        e = dict(os.environ)
        e["DSH_BIN"] = str(self.bin)
        e.update(env or {})
        proc = subprocess.run([sys.executable, str(LAB), "--project", str(self.root), *args],
                              capture_output=True, text=True, cwd=str(self.root), env=e)
        lab.configure_project(self.root)
        if ok and proc.returncode != 0:
            self.fail(f"lab {' '.join(args)} failed:\n{proc.stdout}\n{proc.stderr}")
        return proc

    def loop_once(self, env=None):
        self.run_lab("loop", "--problem", "does v grow with n", "--rounds", "1", env=env)

    def digest(self):
        return self.run_lab("digest", "--stdout").stdout

    # ---- the empty and the minimal case

    def test_an_empty_project_says_so_instead_of_crashing(self):
        out = self.digest()
        self.assertIn("No attempts recorded", out)
        self.assertIn("lab loop", out)

    def test_it_writes_a_file_by_default(self):
        self.loop_once()
        self.run_lab("digest")
        text = (self.root / "reports" / "digest.md").read_text()
        self.assertIn("# Digest", text)
        self.assertIn("does v grow with n", text)

    # ---- what holds and what failed

    def test_a_pass_appears_with_its_decisive_number(self):
        self.loop_once()
        out = self.digest()
        self.assertIn("## What holds", out)
        self.assertIn("exp-0001", out)
        self.assertIn("decisive", out)

    def test_a_rejection_is_kept_and_named_as_a_failure(self):
        self.loop_once(env={"FAKE_PASS": "0"})
        out = self.digest()
        self.assertIn("## What failed", out)
        self.assertIn("rejected", out)
        self.assertIn("the falsifier", out)
        self.assertIn("Nothing passed", out)

    # ---- counting

    def test_the_same_sentence_twice_is_counted_once(self):
        # The stand-in agent writes the same claim every time, which is what a loop
        # with no memory would do: the digest must not read that as two findings.
        self.loop_once()
        self.loop_once()
        out = self.digest()
        self.assertIn("the same claim also as", out)
        self.assertIn("counted once: 2 attempts", out)
        self.assertIn("1 distinct claim(s) among the passes", out)

    def test_each_attempt_is_tagged_with_the_loop_that_ran_it(self):
        self.loop_once()
        self.assertIn("*(loop 1)*", self.digest())

    def test_a_new_input_version_is_named_not_averaged(self):
        # Extending L0 is allowed; pretending the old verdicts were computed on the
        # new bytes is not. Two versions means two input lines on the page.
        self.loop_once()
        (self.root / "l0" / "extra.csv").write_text("x\n1\n")
        self.run_lab("init", "--l0", "l0", "--force")
        self.loop_once()
        out = self.digest()
        self.assertIn("**Inputs.**", out)
        self.assertIn("attempt(s) on", out)

    def test_a_later_loop_with_its_own_question_is_not_folded_into_the_first(self):
        # A digest that names only problem.toml's question attributes a second
        # loop's results to a question it was never asked. Both must be on the page.
        self.loop_once()
        self.run_lab("loop", "--problem", "does w fall as n grows", "--rounds", "1")
        out = self.digest()
        self.assertIn("loop 2", out)
        self.assertIn("does w fall as n grows", out)

    def test_a_retracted_attempt_is_not_in_what_holds(self):
        self.loop_once()
        self.run_lab("annotate", "exp-0001", "--note", "wrong null", "--retract")
        out = self.digest()
        self.assertIn("Nothing passed", out)
        self.assertIn("retracted", out.lower())

    # ---- where it is thin

    def test_no_prior_art_is_stated_on_the_page(self):
        self.loop_once()
        self.assertIn("declares no prior art", self.digest())

    def test_a_flat_record_says_it_is_a_list(self):
        self.loop_once()
        self.assertIn("No derivation edges", self.digest())

    def test_no_confirmatory_attempt_is_stated(self):
        # The stand-in verifier reports `full` at blind exposure, which demotes the
        # attempt to exploratory: the page must not call it confirmation.
        # Sighted proposal whose verifier decided on the whole input: a reading of the
        # visible rows, not a test. (Blind is confirmatory by construction, whatever
        # the verifier says, because nothing was shown.)
        self.run_lab("loop", "--problem", "does v grow with n", "--rounds", "1",
                     "--exposure", "full", env={"FAKE_EVAL": "full"})
        idx = lab.index()
        self.assertFalse(idx["exp-0001"]["finished"]["confirmatory"])
        out = self.digest()
        self.assertIn("No attempt is confirmatory", out)

    def test_the_record_line_counts_every_verdict(self):
        self.loop_once()
        self.loop_once(env={"FAKE_PASS": "0"})
        out = self.digest()
        self.assertIn("2 attempts, 1 passed, 1 rejected", out)
