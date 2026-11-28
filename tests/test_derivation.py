"""Tests for derivation: one experiment's artifact as another's input.

The interesting part is not that files get copied. It is that a derived claim is
still a claim. The parent's artifact was computed from the visible rows, so a
child that reuses the number has confirmed nothing; the child's verifier has to
recompute the chain on rows nobody saw. The harness cannot check that the verifier
did the work, so what it can do is refuse the declaration when the parent is not
real — no such experiment, never passed, retracted, or the experiment itself — and
report the depth so a reader can see how far the claim stands from the data.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_prior import FAKE_DSH, lab, make_project

LAB = Path(__file__).resolve().parent.parent / "lab"


class TestDerivation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        # Derivation does not need prior art, and a declared-but-empty table is
        # refused before the proposal is even read.
        # No prior-art arm here: it is not what this file tests, and a declared table
        # that is empty is refused before a proposal is read.
        self.root = make_project(self.tmp, prior="none", corpus="")
        self.bin = self.root / "fake_dsh.py"
        self.bin.write_text(FAKE_DSH)
        self.bin.chmod(0o755)
        self.run_lab("init", "--l0", "l0")
        self.first = self.propose("valid")
        self.run_lab("adopt", self.first, "--name", "base")
        self.run_lab("run", "experiments/base")

    def tearDown(self):
        lab.configure_project(LAB.parent)

    def run_lab(self, *args, ok=True, mode="valid", env=None):
        e = dict(os.environ)
        e["DSH_BIN"] = str(self.bin)
        e["FAKE_MODE"] = mode
        e.update(env or {})
        proc = subprocess.run([sys.executable, str(LAB), "--project", str(self.root), *args],
                              capture_output=True, text=True, cwd=str(self.root), env=e)
        lab.configure_project(self.root)
        if ok and proc.returncode != 0:
            self.fail(f"lab {' '.join(args)} failed:\n{proc.stdout}\n{proc.stderr}")
        return proc

    def propose(self, mode):
        proc = self.run_lab("propose", "--problem", "does v grow with n", mode=mode, ok=False)
        self.assertIn("status: valid", proc.stdout, proc.stdout + proc.stderr)
        return re.search(r"p\d{4}", proc.stdout).group(0)

    def finished(self, aid):
        return lab.index()[aid]["finished"]

    def asset(self, sha):
        return (self.root / ".lab" / "assets" / "sha256" / sha).read_text()

    # ---- the happy path

    def test_a_second_experiment_can_build_on_the_first(self):
        prop = self.propose("derive")
        self.run_lab("adopt", prop, "--name", "child")
        self.run_lab("run", "experiments/child")
        fin = self.finished("exp-0002")
        self.assertEqual(fin["status"], "passed")
        self.assertEqual(fin["depth"], 1)
        self.assertEqual(list(fin["depends_on"]), ["e001"])
        parent = fin["depends_on"]["e001"]
        self.assertEqual(parent["attempt"], "exp-0001")
        self.assertEqual(parent["name"], "r.json")
        # The child read the parent's artifact, not a copy of its source: the number
        # in the child's output is the number in the parent's output.
        base = json.loads(self.asset(self.finished("exp-0001")["artifacts"][0]["sha256"]))
        child = json.loads(self.asset(fin["artifacts"][0]["sha256"]))
        self.assertEqual(child["parent_mean"], base["mean"])

    def test_the_prompt_offers_the_earlier_artifact_and_the_mechanism(self):
        prop = self.propose("derive")
        prompt = (self.root / ".lab" / "proposals" / prop / "prompt.md").read_text()
        self.assertIn("# Results you may build on", prompt)
        self.assertIn("e001 [exp-0001, depth 0]", prompt)
        self.assertIn('depends_on = ["e001"]', prompt)
        self.assertIn("`IN` environment variable", prompt)
        # The rule that matters: an artifact is not evidence.
        self.assertIn("not a finding about the data", prompt)

    def test_the_dag_shows_what_stands_on_what(self):
        prop = self.propose("derive")
        self.run_lab("adopt", prop, "--name", "child")
        self.run_lab("run", "experiments/child")
        out = self.run_lab("dag").stdout
        self.assertIn("after e001 (exp-0001)", out)
        self.assertIn("1 derivation(s), deepest chain 1", out)
        tree = self.run_lab("dag", "--tree").stdout
        self.assertIn("`- exp-0002", tree)

    def test_audit_accepts_a_derivation(self):
        prop = self.propose("derive")
        self.run_lab("adopt", prop, "--name", "child")
        self.run_lab("run", "experiments/child")
        proc = self.run_lab("audit", ok=False)
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("ok    derivation", proc.stdout)

    # ---- refusals, at the gate rather than at run time

    def test_a_dependency_that_does_not_exist_is_refused_at_the_gate(self):
        proc = self.run_lab("propose", "--problem", "does v grow with n",
                            mode="derive_bad", ok=False)
        self.assertIn("status: rejected_at_gate", proc.stdout, proc.stdout + proc.stderr)
        self.assertIn("no experiment e999 in this project", proc.stdout)

    def test_an_experiment_cannot_depend_on_itself(self):
        proc = self.run_lab("propose", "--problem", "does v grow with n",
                            mode="derive_self", ok=False)
        self.assertIn("status: rejected_at_gate", proc.stdout, proc.stdout + proc.stderr)
        self.assertIn("depends on itself", proc.stdout)

    def test_a_parent_that_never_passed_is_refused(self):
        # Adopted but not run: the experiment exists, so "no such experiment" would
        # be the wrong message, and running it anyway would invent an input.
        prop = self.propose("derive")
        self.run_lab("adopt", prop, "--name", "unrun")
        prompt = self.run_lab("propose", "--problem", "does v grow with n",
                              mode="derive", env={"FAKE_DEP": "e002", "FAKE_ID": "e003"},
                              ok=False)
        self.assertIn("status: rejected_at_gate", prompt.stdout, prompt.stdout + prompt.stderr)
        self.assertIn("exists but has no passed, unretracted attempt", prompt.stdout)
        self.assertNotIn("no experiment e002", prompt.stdout)
        # And the prompt never offered it as an input.
        self.assertEqual([r["experiment_id"] for r in lab.available_inputs()], ["e001"])
