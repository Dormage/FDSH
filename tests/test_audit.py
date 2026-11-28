"""Tests for `lab audit`: the record checked against what it claims.

Every other command trusts something. The gate trusts that L0 has not moved, the
report trusts that an asset hashes to its name, the holdout trusts that the split
recorded yesterday is the split that runs today. The audit is the command that
tests those assumptions instead of inheriting them, so the tests here are mostly
tamper tests: break one thing, and the audit has to notice and exit non-zero.

The one thing it cannot notice is an edit of the last ledger line, because nothing
inside the file can anchor the file. That is why it prints the head hash: the
anchor is a commit, and the audit says so instead of implying the chain is
complete.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_prior import FAKE_DSH, PAPER, PARAGRAPH, lab, make_project

LAB = Path(__file__).resolve().parent.parent / "lab"


class TestAudit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = make_project(self.tmp)
        self.bin = self.root / "fake_dsh.py"
        self.bin.write_text(FAKE_DSH)
        self.bin.chmod(0o755)
        self.run_lab("init", "--l0", "l0")
        payload = [{"statement": "Degree centrality of an author is associated with higher "
                                "citations per paper.",
                    "predicate": "degree centrality and citation count co-vary",
                    "object": "coauthorship networks",
                    "regime": "four fields",
                    "quote": PARAGRAPH,
                    "file": "papers/paper.txt",
                    "source": {"title": "Network effects on something", "year": "2019"}}]
        path = self.root / "prior.json"
        path.write_text(json.dumps(payload))
        self.run_lab("claims", "add", "--file", str(path))
        self.run_lab("loop", "--problem", "does v grow with n", "--rounds", "1")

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

    def audit(self):
        return self.run_lab("audit", ok=False)

    def attempt(self, aid="exp-0001"):
        return lab.index()[aid]["finished"]

    # ---- the happy path, which has to exist before the tamper tests mean anything

    def test_a_fresh_project_audits_clean(self):
        proc = self.audit()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("audit: clean", proc.stdout)

    def test_the_head_hash_is_printed_as_the_thing_to_pin(self):
        out = self.audit().stdout
        self.assertIn("ledger head", out)
        head = [ln for ln in out.splitlines() if "ledger head" in ln][0].split()[-1]
        self.assertEqual(len(head), 64)

    # ---- tamper tests: each one breaks exactly one assumption

    def test_a_missing_asset_is_caught(self):
        art = self.attempt()["artifacts"][0]
        (self.root / ".lab" / "assets" / "sha256" / art["sha256"]).unlink()
        proc = self.audit()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("asset missing", proc.stdout)

    def test_an_edited_asset_is_caught(self):
        art = self.attempt()["artifacts"][0]
        path = self.root / ".lab" / "assets" / "sha256" / art["sha256"]
        path.write_text("a different number\n")
        proc = self.audit()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("does not hash to its name", proc.stdout)

    def test_a_verifier_edited_after_the_verdict_is_caught(self):
        # The invariant is "a verifier the agent can edit is a machine for declaring
        # success". Changing one after the run must be visible, not silent.
        verify = self.root / "experiments" / "degree-against-citations" / "verify.py"
        verify.write_text(verify.read_text() + "\n# retuned after the fact\n")
        proc = self.audit()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("changed after the attempt was judged", proc.stdout)

    def test_an_interior_ledger_edit_breaks_the_seal(self):
        ledger = self.root / ".lab" / "ledger.jsonl"
        lines = ledger.read_text().splitlines()
        target = next(i for i, line in enumerate(lines) if '"status": "valid"' in line)
        self.assertLess(target, len(lines) - 1, "the tampered line needs a successor")
        lines[target] = lines[target].replace('"status": "valid"', '"status": "rejected_at_gate"')
        ledger.write_text("\n".join(lines) + "\n")
        proc = self.audit()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("broken seal", proc.stdout)

    def test_a_stale_quote_is_caught(self):
        path = self.root / ".lab" / "known_claims.jsonl"
        rec = json.loads(path.read_text().splitlines()[0])
        rec["quote"] = "A sentence this paper never wrote, not even close to one."
        path.write_text(json.dumps(rec) + "\n")
        proc = self.audit()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("prior", proc.stdout)
        self.assertIn("missing", proc.stdout)

    def test_a_moved_holdout_count_is_caught(self):
        # A split that silently changed turns every recorded holdout verdict into a
        # statement about a different set of rows.
        cfg = self.root / "problem.toml"
        cfg.write_text(cfg.read_text().replace('holdout = 0.25', 'holdout = 0.35'))
        proc = self.audit()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("split", proc.stdout)
        self.assertIn("now holds out", proc.stdout)

    def test_a_run_directory_that_is_gone_is_caught(self):
        shutil.rmtree(self.root / ".lab" / "runs" / "exp-0001")
        proc = self.audit()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("run directory missing", proc.stdout)

    def test_an_attempt_from_before_the_partition_warns_instead_of_failing(self):
        # The distinction matters: a missing split manifest in an old record is a
        # fact about history, not a mismatch between the record and the data. It is
        # reported, and it does not make the audit exit 1.
        ledger = self.root / ".lab" / "ledger.jsonl"
        lines = ledger.read_text().splitlines()
        for i, line in enumerate(lines):
            ev = json.loads(line)
            if ev["event"] == "attempt_finished":
                ev.pop("holdout", None)
            # A pre-seal ledger has no seals anywhere; a ledger with some seals
            # stripped is a different thing, and the audit treats it as tampering.
            ev.pop("seq", None)
            ev.pop("prev", None)
            lines[i] = json.dumps(ev)
        ledger.write_text("\n".join(lines) + "\n")
        (self.root / ".lab" / "runs" / "exp-0001" / "split.json").unlink()
        proc = self.audit()
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("warn  legacy", proc.stdout)
        self.assertIn("1 warning(s)", proc.stdout)

    def test_a_ledger_that_began_before_sealing_keeps_its_sequence(self):
        # A project started before the chain existed has unsealed history. The next
        # event must be numbered by its position in the file, not by how many sealed
        # events there are: restarting at one would put two events at sequence one
        # and the audit would report the project as edited when nothing was touched.
        ledger = self.root / ".lab" / "ledger.jsonl"
        lines = ledger.read_text().splitlines()
        for i, line in enumerate(lines):
            ev = json.loads(line)
            ev.pop("seq", None)
            ev.pop("prev", None)
            lines[i] = json.dumps(ev)
        ledger.write_text("\n".join(lines) + "\n")
        self.run_lab("annotate", "exp-0001", "--note", "one more note")
        ev = json.loads(ledger.read_text().splitlines()[-1])
        self.assertEqual(ev["seq"], len(lines) + 1)
        self.assertEqual(ev["prev"], __import__("hashlib").sha256(lines[-1].encode()).hexdigest())
        proc = self.audit()
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("1 sealed", proc.stdout)

    def test_l0_drift_is_caught(self):
        (self.root / "l0" / "t.csv").write_text("n,v\n1,2\n")
        proc = self.audit()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("L0 does not match the lock", proc.stdout)
