"""What happens when something is broken.

A research harness spends most of its life running code an agent wrote. The
interesting cases are therefore not the happy ones: a derive that exits nonzero, a
verifier that prints prose instead of JSON, a proposal that declares a file it does
not write, a run of an experiment that is not there. Each of these has to end in a
recorded verdict and a message a person can act on — not a traceback, and not a
silent pass.

The rule the tests enforce throughout: **exit 0 means the verifier ran**, and
everything else is an infrastructure failure with a name. A rejected claim and a
broken checker must never be the same event.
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


class TestFailureModes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = make_project(self.tmp, prior="none", corpus="")
        self.bin = self.root / "fake_dsh.py"
        self.bin.write_text(FAKE_DSH)
        self.bin.chmod(0o755)
        self.run_lab("init", "--l0", "l0")
        prop = self.run_lab("propose", "--problem", "does v grow with n").stdout
        self.run_lab("adopt", prop.split()[0], "--name", "base")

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

    def status(self, aid="exp-0001"):
        return lab.index()[aid]["finished"]

    # ---- the code

    def test_a_derive_that_exits_nonzero_is_recorded_as_a_crash(self):
        (self.root / "experiments" / "base" / "derive.py").write_text(
            "raise SystemExit('deliberately broken derive')\n")
        proc = self.run_lab("run", "experiments/base", ok=False)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("code exited 1", proc.stderr)
        self.assertEqual(self.status()["status"], "crashed")

    def test_a_derive_that_writes_nothing_is_recorded_as_a_crash(self):
        # Reaching the end of a script is not the same as producing the artifact it
        # declared, and only one of those is reproducible.
        derive = self.root / "experiments" / "base" / "derive.py"
        derive.write_text("print('did nothing')\n")
        proc = self.run_lab("run", "experiments/base", ok=False)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("did not write", proc.stderr)
        self.assertEqual(self.status()["status"], "crashed")

    # ---- the judge

    def test_a_verifier_that_exits_nonzero_is_verifier_error_not_rejection(self):
        (self.root / "experiments" / "base" / "verify.py").write_text(
            "import sys\nsys.exit('no verdict for you')\n")
        proc = self.run_lab("run", "experiments/base", ok=False)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(self.status()["status"], "verifier_error")

    def test_a_verifier_that_prints_prose_is_verifier_error(self):
        (self.root / "experiments" / "base" / "verify.py").write_text(
            "print('this is not json')\n")
        proc = self.run_lab("run", "experiments/base", ok=False)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(self.status()["status"], "verifier_error")

    def test_a_failed_verifier_does_not_pass_the_claim(self):
        (self.root / "experiments" / "base" / "verify.py").write_text("print('prose')\n")
        self.run_lab("run", "experiments/base", ok=False)
        self.run_lab("report")
        text = (self.root / "reports" / "report.md").read_text()
        self.assertIn("verifier_error", text)
        self.assertIn("0 passed and 1 did not", text)

    # ---- the declarations

    def test_a_missing_verifier_file_is_refused_before_anything_runs(self):
        (self.root / "experiments" / "base" / "verify.py").unlink()
        proc = self.run_lab("run", "experiments/base", ok=False)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("missing file", proc.stderr)
        self.assertNotIn("exp-0001", lab.index())

    def test_running_a_directory_that_is_not_there_says_so(self):
        proc = self.run_lab("run", "experiments/nope", ok=False)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("no experiment", proc.stderr.lower())

    def test_adopting_a_name_twice_is_refused(self):
        prop = self.run_lab("propose", "--problem", "does v grow with n").stdout
        proc = self.run_lab("adopt", prop.split()[0], "--name", "base", ok=False)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("already exists", proc.stderr)

    # ---- the profile

    def test_an_unknown_check_kind_is_named_in_the_error(self):
        cfg = self.root / "problem.toml"
        cfg.write_text(cfg.read_text().replace('"statistical"', '"astrology"'))
        proc = self.run_lab("check", ok=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("astrology", proc.stderr)
        self.assertIn("check_kinds", proc.stderr)

    def test_a_corpus_that_is_not_there_is_named_in_the_error(self):
        cfg = self.root / "problem.toml"
        cfg.write_text(cfg.read_text().replace('prior = "none"', 'prior = "corpus"')
                       .replace('corpus = ""', 'corpus = "no_such_folder"'))
        proc = self.run_lab("check", ok=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("no_such_folder", proc.stderr)

    def test_broken_toml_is_a_message_not_a_traceback(self):
        (self.root / "problem.toml").write_text("[profile\ncheck_kinds = [\n")
        proc = self.run_lab("check", ok=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("problem.toml", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    # ---- the loop survives a broken round

    def test_the_loop_records_a_crash_and_keeps_going(self):
        # Two rounds, both crashing in derive: the loop must not stop at the first
        # infrastructure failure without saying what happened.
        self.run_lab("loop", "--problem", "does v grow with n", "--rounds", "2",
                     env={"FAKE_BROKEN": "derive"}, ok=False)
        # The adoption copies whatever the proposer wrote, so the crash switch only
        # works if the agent saw it. Fall back to breaking the code it adopted.
        idx = lab.index()
        self.assertEqual(len(idx), 2)
        self.assertEqual([idx[a]["finished"]["status"] for a in sorted(idx)],
                         ["crashed", "crashed"])
        loop_events = [e for e in lab.events() if e["event"] == "loop_finished"]
        self.assertEqual(loop_events[-1]["stop"], "round limit")
