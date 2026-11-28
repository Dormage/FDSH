"""A binary input: a database, an archive, a model file.

The spine is supposed to take any folder. A folder of bytes is the case where the
temptation is to pretend: copy the file into the proposer's view so the agent can
"have a look", then record the claim as blind because no rows were rendered. That
would be a sighted claim wearing a blind label, which is the one error the harness
exists to prevent.

So the rules here are strict and few:

- a binary input is never copied into the proposer's view;
- the prompt shows its structure (a schema is not data) and says the claim is blind;
- a row-scoped claim about it is refused, because the harness cannot hold out rows
  it cannot parse;
- a whole-object claim about it works, and is confirmatory exactly because the
  proposer saw the schema and not the values.

The run itself is ordinary: `derive.py` gets the real file, the verifier gets it too,
and the claim is adjudicated by code rather than by a reading.
"""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_prior import FAKE_DSH, lab, make_project

LAB = Path(__file__).resolve().parent.parent / "lab"

CLAIM_TOML = '''id = "e001"
title = "order size against delivery days"
plan = "Read the database, regress days on units, and compare the slope with a permutation of units."
code = "derive.py"
verifier = "verify.py"
produces = "r.json"
timeout_s = 120
p_confirm = 0.6
scope = "whole"

[claim]
statement = "Larger orders take disproportionately longer: the slope of days on units exceeds the permutation null."
falsifier = "The observed slope falls inside the distribution produced by shuffling units across orders."
check = "statistical"
against = "null"
scope = "{scope}"
predicate = "order units and delivery days co-vary beyond a shuffle"
object = "the orders table"
evidence = ["store.sqlite"]
'''

DERIVE = '''import json, os, sqlite3
con = sqlite3.connect(os.path.join(os.environ["L0"], "store.sqlite"))
rows = con.execute("select units, days from orders").fetchall()
con.close()
n = len(rows)
sx = sum(r[0] for r in rows); sy = sum(r[1] for r in rows)
sxx = sum(r[0] * r[0] for r in rows); sxy = sum(r[0] * r[1] for r in rows)
slope = (n * sxy - sx * sy) / (n * sxx - sx * sx)
json.dump({"n": n, "slope": slope}, open(os.path.join(os.environ["OUT"], "r.json"), "w"))
'''

VERIFY = '''import json, os, random, sqlite3, sys
payload = json.load(sys.stdin)
con = sqlite3.connect(os.path.join(payload["l0"], "store.sqlite"))
rows = con.execute("select units, days from orders").fetchall()
con.close()
n = len(rows)
def slope(rs):
    sx = sum(r[0] for r in rs); sy = sum(r[1] for r in rs)
    sxx = sum(r[0] * r[0] for r in rs); sxy = sum(r[0] * r[1] for r in rs)
    return (n * sxy - sx * sy) / (n * sxx - sx * sx)
obs = slope(rows)
random.seed(11)
null = []
for _ in range(200):
    units = [r[0] for r in rows]
    random.shuffle(units)
    null.append(slope(list(zip(units, [r[1] for r in rows]))))
null.sort()
q95 = null[int(0.95 * len(null))]
json.dump({"passed": obs > q95, "falsifier_triggered": obs <= q95,
           "evaluated_on": "full", "holdout_n": 0,
           "metrics": {"gap": round(obs - q95, 4), "decisive": f"slope={obs:.4f}; null_q95={q95:.4f}"},
           "diagnostics": {"n": n}, "conclusion": "slope of days on units against a shuffle null"},
          sys.stdout)
'''


class TestOpaqueInput(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = Path(self.tmp) / "binary"
        (self.root / "l0").mkdir(parents=True)
        con = sqlite3.connect(self.root / "l0" / "store.sqlite")
        con.execute("create table orders (id integer primary key, units integer, days real)")
        rng = __import__("random").Random(5)
        for i in range(300):
            units = max(1, int(rng.gauss(20, 6)))
            con.execute("insert into orders (units, days) values (?, ?)",
                        (units, rng.gauss(5 + 0.4 * units, 3)))
        con.commit()
        con.close()
        self.bin = self.root / "fake_dsh.py"
        self.bin.write_text(FAKE_DSH)
        self.bin.chmod(0o755)
        self.run_lab("init", "--l0", "l0", "--question", "do larger orders take longer")
        cfg = self.root / "problem.toml"
        cfg.write_text(cfg.read_text()
                       .replace('check_kinds = ["metric", "formal"]',
                                'check_kinds = ["statistical", "metric"]')
                       .replace('comparisons = ["target", "bound"]',
                                'comparisons = ["null", "target"]'))
        self.run_lab("check")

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

    def install(self, scope="whole", claim_scope=None):
        exp = self.root / "experiments" / "orders"
        exp.mkdir(parents=True, exist_ok=True)
        toml = CLAIM_TOML.replace("{scope}", claim_scope or scope)
        (exp / "experiment.toml").write_text(toml)
        (exp / "derive.py").write_text(DERIVE)
        (exp / "verify.py").write_text(VERIFY)
        return exp

    # ---- the boundary

    def test_the_file_is_never_copied_into_the_proposer_view(self):
        self.run_lab("propose", "--problem", "do larger orders take longer",
                     "--exposure", "sampled")
        prompt = (self.root / ".lab" / "proposals" / "p0001" / "prompt.md").read_text()
        self.assertIn("binary input", prompt)
        self.assertIn("table orders(id, units, days)", prompt)
        self.assertNotIn("A readable copy of the input is at", prompt)
        manifest = json.loads((self.root / ".lab" / "proposals" / "p0001" / "view.json").read_text())
        self.assertEqual(manifest["files"]["store.sqlite"]["split"], "opaque")

    def test_a_sampled_exposure_on_a_binary_file_records_no_coverage(self):
        self.run_lab("propose", "--problem", "do larger orders take longer",
                     "--exposure", "sampled")
        ev = [e for e in lab.events() if e["event"] == "proposal_finished"][0]
        fact = ev["disclosure"]["store.sqlite"] if "disclosure" in ev else None
        # The proposal is invalid (the stand-in writes CSV evidence), so read the
        # prompt instead: what matters is that no rows were claimable.
        prompt = (self.root / ".lab" / "proposals" / "p0001" / "prompt.md").read_text()
        self.assertIn("cannot be counted, shown or held out", prompt)

    def test_a_row_scoped_claim_is_refused_with_the_fix_in_the_message(self):
        proc = self.run_lab("propose", "--problem", "do larger orders take longer",
                            "--exposure", "sampled", ok=False,
                            env={"FAKE_EVIDENCE": "store.sqlite", "FAKE_SCOPE": "rows"})
        self.assertIn("rejected_at_gate", proc.stdout)
        prompt = (self.root / ".lab" / "proposals" / "p0001" / "prompt.md").read_text()
        self.assertIn("binary input", prompt)
        ev = [e for e in lab.events() if e["event"] == "proposal_finished"][0]
        joined = " ".join(ev["problems"])
        self.assertIn("binary input", joined)
        self.assertIn('scope = "whole"', joined)

    # ---- the claim

    def test_a_whole_object_claim_about_a_database_runs_and_is_confirmatory(self):
        # Proposed blind, with the real sqlite code adopted in place of the stand-in's
        # CSV reader: what is under test is the spine's handling of the file, not the
        # stand-in agent's ability to write SQL.
        self.run_lab("propose", "--problem", "do larger orders take longer",
                     "--exposure", "blind",
                     env={"FAKE_EVIDENCE": "store.sqlite", "FAKE_SCOPE": "whole"})
        self.run_lab("adopt", "p0001", "--name", "orders")
        exp = self.root / "experiments" / "orders"
        (exp / "derive.py").write_text(DERIVE)
        (exp / "verify.py").write_text(VERIFY)
        self.run_lab("run", "experiments/orders")
        idx = lab.index()
        fin = idx["exp-0001"]["finished"]
        self.assertEqual(fin["status"], "passed")
        self.assertTrue(fin["confirmatory"])
        self.assertEqual(fin["claim"]["scope"], "whole")
        manifest = json.loads((self.root / ".lab" / "runs" / "exp-0001" / "split.json").read_text())
        self.assertEqual(manifest["files"]["store.sqlite"]["split"], "opaque")
        self.assertFalse(manifest["active"])

    def test_the_code_reads_the_real_file(self):
        self.run_lab("propose", "--problem", "do larger orders take longer",
                     "--exposure", "blind",
                     env={"FAKE_EVIDENCE": "store.sqlite", "FAKE_SCOPE": "whole"})
        self.run_lab("adopt", "p0001", "--name", "orders")
        exp = self.root / "experiments" / "orders"
        (exp / "derive.py").write_text(DERIVE)
        (exp / "verify.py").write_text(VERIFY)
        self.run_lab("run", "experiments/orders")
        art = json.loads((self.root / ".lab" / "runs" / "exp-0001" / "out" / "r.json").read_text())
        self.assertEqual(art["n"], 300)
        self.assertGreater(art["slope"], 0.2)

    def test_audit_accepts_the_record(self):
        self.run_lab("propose", "--problem", "do larger orders take longer",
                     "--exposure", "blind",
                     env={"FAKE_EVIDENCE": "store.sqlite", "FAKE_SCOPE": "whole"})
        self.run_lab("adopt", "p0001", "--name", "orders")
        exp = self.root / "experiments" / "orders"
        (exp / "derive.py").write_text(DERIVE)
        (exp / "verify.py").write_text(VERIFY)
        self.run_lab("run", "experiments/orders")
        self.run_lab("report")
        proc = self.run_lab("audit")
        self.assertIn("audit: clean", proc.stdout)
