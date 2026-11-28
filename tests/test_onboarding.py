"""Tests for the first ten minutes: `init` on a folder the harness has never seen.

The harness has no idea what a problem is, so the scaffold it writes has to be a
proposal rather than a verdict: what kind each file is, which folder looks like a
corpus, and a profile whose fields are marked as guesses. The tests here are about
the guesses being *defensible* — a folder of three long documents is a corpus, one
long document is a file, a big table wants a sample and a small one does not — and
about `lab check` accepting what `lab init` wrote, which is the difference between
a scaffold and a puzzle.
"""

import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

from test_prior import FAKE_DSH, lab, make_project

LAB = Path(__file__).resolve().parent.parent / "lab"


def write_corpus(root: Path, n_docs=3, chars=2000) -> None:
    papers = root / "l0" / "papers"
    papers.mkdir(parents=True, exist_ok=True)
    for i in range(n_docs):
        (papers / f"p{i}.txt").write_text(f"# Document {i}\n\n" + ("A finding is reported here. " * (chars // 27)))


class TestOnboarding(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = Path(self.tmp)
        (self.root / "l0").mkdir()

    def tearDown(self):
        lab.configure_project(LAB.parent)

    def run_lab(self, *args, ok=True, env=None):
        e = dict(os.environ)
        e.update(env or {})
        proc = subprocess.run([sys.executable, str(LAB), "--project", str(self.root), *args],
                              capture_output=True, text=True, cwd=str(self.root), env=e)
        lab.configure_project(self.root)
        if ok and proc.returncode != 0:
            self.fail(f"lab {' '.join(args)} failed:\n{proc.stdout}\n{proc.stderr}")
        return proc

    def init(self, *args):
        return self.run_lab("init", "--l0", "l0", *args)

    def profile(self):
        return tomllib.loads((self.root / "problem.toml").read_text())

    # ---- the inventory

    def test_the_inventory_names_the_kind_of_each_file(self):
        (self.root / "l0" / "t.csv").write_text("a,b\n1,2\n3,4\n")
        write_corpus(self.root)
        out = self.init().stdout
        self.assertIn("rows          2", out)
        self.assertIn("columns: a, b", out)
        self.assertIn("papers/p0.txt", out)

    # ---- the suggestion

    def test_three_long_documents_are_a_corpus(self):
        (self.root / "l0" / "t.csv").write_text("a,b\n1,2\n")
        write_corpus(self.root, n_docs=3)
        self.init("--question", "does a follow b")
        prof = self.profile()
        self.assertEqual(prof["problem"]["question"], "does a follow b")
        self.assertEqual(prof["profile"]["prior"], "corpus")
        self.assertEqual(prof["profile"]["corpus"], "papers")

    def test_one_long_document_is_a_file_not_a_corpus(self):
        (self.root / "l0" / "t.csv").write_text("a,b\n1,2\n")
        write_corpus(self.root, n_docs=1)
        self.init()
        self.assertEqual(self.profile()["profile"]["prior"], "none")

    def test_a_big_table_suggests_a_sample_and_a_small_one_does_not(self):
        rows = "\n".join(f"{i},{i * 2}" for i in range(400))
        (self.root / "l0" / "t.csv").write_text("a,b\n" + rows + "\n")
        self.init()
        self.assertEqual(self.profile()["profile"]["exposure"], "sampled")

    def test_the_profile_it_writes_is_one_check_accepts(self):
        (self.root / "l0" / "t.csv").write_text("a,b\n1,2\n3,4\n5,6\n")
        write_corpus(self.root, n_docs=4)
        self.init()
        out = self.run_lab("check").stdout
        self.assertIn("L0 intact", out)

    def test_init_twice_refuses_without_force(self):
        (self.root / "l0" / "t.csv").write_text("a,b\n1,2\n")
        self.init()
        proc = self.run_lab("init", "--l0", "l0", ok=False)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("already initialized", proc.stderr)

    def test_the_next_steps_name_the_corpus_work_when_there_is_a_corpus(self):
        (self.root / "l0" / "t.csv").write_text("a,b\n1,2\n")
        write_corpus(self.root, n_docs=3)
        out = self.init().stdout
        self.assertIn("claims extract", out)
        self.assertIn("loop", out)

    def test_data_can_live_outside_the_project(self):
        # A shared or large dataset is the normal case, and copying it into the
        # project to satisfy a relative path would be the harness's convenience
        # paid for with the owner's disk.
        data = Path(tempfile.mkdtemp())
        (data / "x.csv").write_text("a,b\n1,2\n3,4\n")
        (data / "notes.md").write_text("# Notes\n\nSomething to say.\n")
        proj = Path(tempfile.mkdtemp())
        proc = subprocess.run([sys.executable, str(LAB), "--project", str(proj), "init",
                               "--l0", str(data)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("outside the project", proc.stdout)
        lock = json.loads((proj / ".lab" / "l0.lock").read_text())
        self.assertEqual(lock["l0"], data.as_posix())
        check = subprocess.run([sys.executable, str(LAB), "--project", str(proj), "check"],
                               capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stderr)
        self.assertIn("L0 intact", check.stdout)

    # ---- from an empty folder to a recorded attempt, with a stand-in agent

    def test_a_fresh_project_runs_a_loop_end_to_end(self):
        (self.root / "l0" / "t.csv").write_text(
            "n,v\n" + "\n".join(f"{i},{(i * 37) % 101}" for i in range(120)) + "\n")
        self.init("--question", "does v grow with n")
        # The suggestion for a small table is `full`, and a sighted claim counts only
        # on held-out rows; the stand-in agent's verifier reports the split's count.
        bin_path = self.root / "fake_dsh.py"
        bin_path.write_text(FAKE_DSH)
        bin_path.chmod(0o755)
        env = {"DSH_BIN": str(bin_path), "FAKE_MODE": "valid"}
        self.run_lab("loop", "--problem", "does v grow with n", "--rounds", "1", env=env)
        idx = lab.index()
        self.assertEqual(len(idx), 1)
        fin = idx["exp-0001"]["finished"]
        self.assertEqual(fin["status"], "passed")
        audit = self.run_lab("audit", ok=False)
        self.assertEqual(audit.returncode, 0, audit.stdout)
