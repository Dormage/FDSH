"""Tests for the declared split.

The claim being tested here is narrow and mechanical: the rows a claim is
checked against are not the rows the proposer could read. Everything else in
this file exists to show that the mechanism refuses to lie when it cannot
deliver, and that it does not know what the rows mean.
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

LAB = Path(__file__).resolve().parent.parent / "lab"
_spec = importlib.util.spec_from_loader("labmod", loader=None)
lab = importlib.util.module_from_spec(_spec)
lab.__dict__["__file__"] = str(LAB)
exec(compile(LAB.read_text(), str(LAB), "exec"), lab.__dict__)  # noqa: S102


def split_of(holdout=0.25, mode="content", salt="", key=""):
    return {"holdout": holdout, "mode": mode, "salt": salt, "key": key}


def table(rows, header="x,y", name="t.csv"):
    d = tempfile.mkdtemp()
    path = Path(d) / name
    path.write_text(header + "\n" + "\n".join(rows) + "\n")
    return path


class TestKeyedSplit(unittest.TestCase):
    def ids_on(self, path, sp, which="holdout"):
        return sorted(b.split(",")[0] for b in
                      lab.iter_partition(path, "t.csv", sp, which, True))

    def test_adding_a_column_later_does_not_move_rows(self):
        # A panel grows columns. Hashing the whole row would re-split every row
        # and make holdout counts already in the record unreproducible; hashing
        # the identity column keeps the same rows on the same sides.
        before = table([f"{i},{i * i}" for i in range(200)])
        after = table([f"{i},{i * i},{i % 7}" for i in range(200)], header="x,y,z")
        keyed = split_of(key="x")
        self.assertEqual(self.ids_on(before, keyed), self.ids_on(after, keyed))
        self.assertTrue(20 <= len(self.ids_on(before, keyed)) <= 80)
        # ... and without a key it does move, which is why the option exists.
        self.assertNotEqual(self.ids_on(before, split_of()),
                            self.ids_on(after, split_of()))

    def test_a_table_without_the_key_column_is_split_by_content(self):
        # L0 holds tables that are not paper-level (project membership, author
        # attributes). The declaration names one identity column; a table that
        # does not carry it is still split, by content, and the record says so
        # instead of pretending the partition is identity-keyed.
        path = table([f"{i},{i}" for i in range(100)])
        res = lab.part_counts(path, "t.csv", split_of(key="paper_id"))
        self.assertEqual(res["split"], "content (no key column)")
        self.assertEqual(res["visible"] + res["holdout"], res["total"])
        self.assertTrue(0 < res["holdout"] < res["total"])


class TestPartition(unittest.TestCase):
    def test_the_two_sides_are_disjoint_and_complete(self):
        path = table([f"{i},{i * i}" for i in range(200)])
        sp = split_of()
        counts = lab.part_counts(path, "t.csv", sp)
        visible = list(lab.iter_partition(path, "t.csv", sp, "visible", True))
        held = list(lab.iter_partition(path, "t.csv", sp, "holdout", True))
        self.assertEqual(counts["split"], "ok")
        self.assertEqual(len(visible) + len(held), counts["total"])
        self.assertEqual(len(visible), counts["visible"])
        self.assertEqual(len(held), counts["holdout"])
        self.assertEqual(set(visible) & set(held), set())
        self.assertEqual(sorted(visible + held),
                         sorted(f"{i},{i * i}" for i in range(200)))

    def test_the_split_is_the_same_on_every_machine_and_every_run(self):
        path = table([f"{i},{i * i}" for i in range(120)])
        first = list(lab.iter_partition(path, "t.csv", split_of(), "holdout", True))
        second = list(lab.iter_partition(path, "t.csv", split_of(), "holdout", True))
        self.assertEqual(first, second)
        self.assertTrue(first)

    def test_content_mode_does_not_move_when_the_file_is_reordered(self):
        rows = [f"{i},{i * i}" for i in range(120)]
        a = table(rows)
        b = table(sorted(rows, reverse=True), name="t.csv")
        held_a = set(lab.iter_partition(a, "t.csv", split_of(), "holdout", True))
        held_b = set(lab.iter_partition(b, "t.csv", split_of(), "holdout", True))
        self.assertEqual(held_a, held_b)

    def test_a_different_salt_is_a_different_split(self):
        path = table([f"{i},{i * i}" for i in range(120)])
        a = set(lab.iter_partition(path, "t.csv", split_of(salt="a"), "holdout", True))
        b = set(lab.iter_partition(path, "t.csv", split_of(salt="b"), "holdout", True))
        self.assertNotEqual(a, b)

    def test_a_file_too_small_to_split_is_refused_not_faked(self):
        path = table(["1,1", "2,4", "3,9", "4,16"])
        sp = split_of()
        counts = lab.part_counts(path, "t.csv", sp)
        self.assertEqual(counts["split"], "too_small")
        self.assertEqual(counts["holdout"], 0)
        self.assertEqual(counts["visible"], counts["total"])
        # and the iterators agree with the counts, so nothing is held back
        held = list(lab.iter_partition(path, "t.csv", sp, "holdout", False))
        self.assertEqual(held, [])

    def test_no_declared_holdout_means_everything_is_visible(self):
        path = table([f"{i},{i * i}" for i in range(50)])
        counts = lab.part_counts(path, "t.csv", split_of(holdout=0))
        self.assertEqual(counts["split"], "none")
        self.assertEqual(counts["visible"], 50)
        self.assertEqual(counts["holdout"], 0)

    def test_the_line_adapters_work_for_a_corpus_as_well_as_a_table(self):
        # The split must not be a table trick: a text file is partitioned by the
        # same rule, so a corpus gets a held-out set of passages too.
        d = tempfile.mkdtemp()
        path = Path(d) / "corpus.md"
        path.write_text("\n".join(f"passage {i}" for i in range(200)) + "\n")
        counts = lab.part_counts(path, "corpus.md", split_of())
        self.assertEqual(counts["kind"], "lines")
        self.assertEqual(counts["split"], "ok")
        held = list(lab.iter_partition(path, "corpus.md", split_of(), "holdout", True))
        self.assertEqual(len(held), counts["holdout"])
        self.assertTrue(all(line.startswith("passage ") for line in held))


class TestDisclosure(unittest.TestCase):
    def setUp(self):
        rows = [f"{i},{i * 3 + 1}" for i in range(200)]
        self.dir = tempfile.mkdtemp()
        self.root = Path(self.dir)
        (self.root / "l0").mkdir()
        (self.root / "l0" / "t.csv").write_text("x,y\n" + "\n".join(rows) + "\n")
        lab.configure_project(self.root)
        (self.root / "problem.toml").write_text(
            "[problem]\nquestion = \"q\"\n[profile]\ncheck_kinds = [\"metric\"]\n"
            "comparisons = [\"null\"]\nprior = \"none\"\nexposure = \"full\"\n"
            "[split]\nholdout = 0.3\nmode = \"content\"\nsalt = \"\"\n")
        self.lock = {"l0": "l0", "files": lab.hash_tree(self.root / "l0")}
        self.split = {"holdout": 0.3, "mode": "content", "salt": ""}

    def tearDown(self):
        lab.configure_project(LAB.parent)

    def test_no_exposure_ever_renders_a_held_out_row(self):
        path = self.root / "l0" / "t.csv"
        held = set(lab.iter_partition(path, "t.csv", self.split, "holdout", True))
        self.assertTrue(held)
        for exposure in lab.EXPOSURES:
            with self.subTest(exposure=exposure):
                text, _ = lab.disclose(self.lock, exposure, 1000, self.split)
                rendered = set(text.splitlines())
                self.assertEqual(rendered & held, set())

    def test_full_exposure_still_shows_less_than_the_whole_file(self):
        text, facts = lab.disclose(self.lock, "full", 1000, self.split)
        fact = facts["t.csv"]
        self.assertLess(fact["shown"], fact["total"])
        self.assertGreater(fact["holdout"], 0)
        self.assertRegex(text, r"held out and never shown")

    def test_the_gate_reads_the_split_from_the_disclosure_not_from_the_profile(self):
        _, facts = lab.disclose(self.lock, "full", 1000, self.split)
        prof = {"check_kinds": ["metric"], "comparisons": ["null"],
                "prior": "none", "exposure": "full", "question": ""}
        problems, out = lab.gate_claim(
            {"p_confirm": 0.6,
             "claim": {"statement": "x predicts y better than a shuffled y, by a margin",
                       "falsifier": "the shuffled null gap exceeds the observed gap",
                       "check": "metric", "against": "null", "predicate": "p",
                       "object": "o", "scope": "rows", "evidence": ["t.csv"]},
             "prior": {"nearest": [], "difference": ""},
             "novelty": {"queries": [], "sources": []}}, facts, prof, [])
        lab.gate_claim.has_web = False
        self.assertEqual(problems, [])
        self.assertEqual(out["holdout"], "required")
        self.assertFalse(out["confirmatory"])
        self.assertEqual(out["mode"], "sighted")


class TestHoldoutVerdict(unittest.TestCase):
    def required(self):
        return {"t.csv": 60}

    def test_a_verdict_that_ignores_the_holdout_is_recorded_as_such(self):
        out = lab.holdout_verdict({"passed": True, "falsifier_triggered": False, "evaluated_on": "full"}, self.required())
        self.assertEqual(out["state"], "not_used")
        self.assertEqual(out["expected"], 60)

    def test_claiming_a_holdout_without_a_count_is_not_honoured(self):
        out = lab.holdout_verdict({"evaluated_on": "holdout"}, self.required())
        self.assertEqual(out["state"], "unreported")

    def test_a_count_that_does_not_match_the_split_is_not_honoured(self):
        out = lab.holdout_verdict({"evaluated_on": "holdout", "holdout_n": 3},
                                  self.required())
        self.assertEqual(out["state"], "partial")

    def test_a_matching_count_is_honoured(self):
        out = lab.holdout_verdict({"evaluated_on": "holdout", "holdout_n": 60},
                                  self.required())
        self.assertEqual(out["state"], "honoured")

    def test_no_holdout_is_required_when_nothing_was_held_out(self):
        out = lab.holdout_verdict({"evaluated_on": "full"}, {})
        self.assertNotEqual(out["state"], "honoured")
        self.assertFalse(out["required"])
        self.assertEqual(out["state"], "not_declared")
        whole = lab.holdout_verdict({"evaluated_on": "full"}, {}, "not_applicable")
        self.assertEqual(whole["state"], "not_applicable")


# --------------------------------------------------------------- end to end




class TestEndToEnd(unittest.TestCase):
    """A project big enough to split, driven through propose-free runs."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.root = Path(self.dir)
        (self.root / "l0").mkdir()
        rows = [f"{i},{(i * 37) % 101}" for i in range(300)]
        (self.root / "l0" / "t.csv").write_text("n,v\n" + "\n".join(rows) + "\n")
        (self.root / "problem.toml").write_text(
            "[problem]\nquestion = \"does v grow with n\"\n[profile]\n"
            "check_kinds = [\"metric\", \"statistical\"]\ncomparisons = [\"null\"]\n"
            "prior = \"none\"\nexposure = \"full\"\n"
            "[split]\nholdout = 0.25\nmode = \"content\"\nsalt = \"\"\n")
        self.lab = self.run_lab

    def tearDown(self):
        lab.configure_project(LAB.parent)

    def run_lab(self, *args, ok=True):
        proc = subprocess.run([sys.executable, str(LAB), "--project", str(self.root), *args],
                              capture_output=True, text=True, cwd=str(self.root))
        lab.configure_project(self.root)  # so lab.index() reads this project
        if ok and proc.returncode != 0:
            self.fail(f"lab {' '.join(args)} failed:\n{proc.stdout}\n{proc.stderr}")
        return proc

    def make_experiment(self, name, verifier_body):
        exp = self.root / "experiments" / name
        exp.mkdir(parents=True)
        (exp / "experiment.toml").write_text(textwrap.dedent("""
            id = "%s"
            title = "v against n"
            plan = "Recompute the mean of v on the held-out rows and compare it to the visible mean."
            code = "derive.py"
            verifier = "verify.py"
            produces = "r.json"
            timeout_s = 60
            p_confirm = 0.6

            [claim]
            statement = "The mean of v is higher on the held-out rows than on the visible rows."
            falsifier = "The held-out mean is not higher than the visible mean by any margin."
            check = "metric"
            against = "null"
            scope = "rows"
            predicate = "mean v higher held out than visible"
            object = "column v"
            evidence = ["t.csv"]
        """) % name)
        (exp / "derive.py").write_text(textwrap.dedent("""
            import json, os
            rows = open(os.path.join(os.environ["L0"], "t.csv")).read().splitlines()[1:]
            vs = [float(r.split(",")[1]) for r in rows]
            json.dump({"n": len(vs), "mean": sum(vs) / len(vs)},
                      open(os.path.join(os.environ["OUT"], "r.json"), "w"))
            print("visible rows", len(vs))
        """))
        (exp / "verify.py").write_text(verifier_body)
        return f"experiments/{name}"

    def test_holdout_self_report_without_independent_checker_is_exploratory(self):
        self.run_lab("init", "--l0", "l0")
        verifier = textwrap.dedent("""
            import json, os, sys
            p = json.load(sys.stdin)
            rows = open(os.path.join(p["holdout"], "t.csv")).read().splitlines()[1:]
            vert = open(os.path.join(p["l0"], "t.csv")).read().splitlines()[1:]

            def mean(rs):
                return sum(float(r.split(",")[1]) for r in rs) / max(len(rs), 1)

            gap = mean(rows) - mean(vert)
            json.dump({"passed": gap > 0, "falsifier_triggered": gap <= 0,
                       "evaluated_on": "holdout", "holdout_n": len(rows),
                       "metrics": {"gap": round(gap, 4), "decisive": "mean_v"},
                       "diagnostics": {}, "conclusion": "held-out mean compared"},
                      sys.stdout)
        """)
        path = self.make_experiment("e001_holdout", verifier)
        out = self.run_lab("run", path).stdout
        self.assertIn("holdout: honoured", out)
        rec = lab.index()["exp-0001"]["finished"]
        self.assertEqual(rec["holdout"]["state"], "honoured")
        self.assertEqual(rec["claim"]["evaluated_on"], "holdout")
        self.assertFalse(rec["confirmatory"])
        self.assertIn("verifier_not_independently_pinned", rec["confirmation_limits"])

    def test_a_verifier_that_ignores_the_holdout_leaves_the_run_exploratory(self):
        self.run_lab("init", "--l0", "l0")
        verifier = textwrap.dedent("""
            import json, sys
            p = json.load(sys.stdin)
            json.dump({"passed": True, "falsifier_triggered": False,
                       "evaluated_on": "full",
                       "metrics": {"gap": 1.0, "decisive": "mean_v"},
                       "diagnostics": {}, "conclusion": "read the whole file"},
                      sys.stdout)
        """)
        path = self.make_experiment("e002_full", verifier)
        out = self.run_lab("run", path).stdout
        self.assertIn("holdout: not_used", out)
        rec = lab.index()["exp-0001"]["finished"]
        self.assertFalse(rec["confirmatory"])
        self.assertEqual(rec["claim"]["evaluated_on"], "full")

    def test_the_code_cannot_read_the_held_out_rows_through_its_own_l0(self):
        self.run_lab("init", "--l0", "l0")
        verifier = textwrap.dedent("""
            import json, os, sys
            p = json.load(sys.stdin)
            rows = open(os.path.join(p["holdout"], "t.csv")).read().splitlines()[1:]
            json.dump({"passed": True, "falsifier_triggered": False, "evaluated_on": "holdout", "holdout_n": len(rows),
                       "metrics": {"gap": 0.1}, "diagnostics": {},
                       "conclusion": "ok"}, sys.stdout)
        """)
        path = self.make_experiment("e003_restricted", verifier)
        # derive.py records what it can see, so the manifest can be checked
        derive = (self.root / path / "derive.py")
        derive.write_text(textwrap.dedent("""
            import json, os
            rows = open(os.path.join(os.environ["L0"], "t.csv")).read().splitlines()[1:]
            json.dump({"seen": len(rows)}, open(os.path.join(os.environ["OUT"], "r.json"), "w"))
        """))
        self.run_lab("run", path)
        run_dir = self.root / ".lab" / "runs" / "exp-0001"
        seen = json.loads((run_dir / "out" / "r.json").read_text())["seen"]
        manifest = json.loads((run_dir / "split.json").read_text())
        self.assertEqual(seen, manifest["files"]["t.csv"]["visible"])
        self.assertLess(seen, manifest["files"]["t.csv"]["total"])
        self.assertTrue((self.root / ".lab" / "holdout" / "exp-0001" / "t.csv").is_file())

    def test_an_input_that_moves_under_the_run_is_not_evidence(self):
        self.run_lab("init", "--l0", "l0")
        verifier = textwrap.dedent("""
            import json, sys
            json.dump({"passed": True, "falsifier_triggered": False, "evaluated_on": "full",
                       "metrics": {"gap": 1.0}, "diagnostics": {},
                       "conclusion": "ok"}, sys.stdout)
        """)
        path = self.make_experiment("e005_drift", verifier)
        spec = (self.root / path / "experiment.toml")
        spec.write_text(spec.read_text().replace('scope = "rows"', 'scope = "whole"'))
        (self.root / path / "derive.py").write_text(textwrap.dedent("""
            import os, json
            with open(os.path.join(os.environ["L0"], "t.csv"), "a") as fh:
                fh.write("999,0\\n")
            json.dump({"n": 1}, open(os.path.join(os.environ["OUT"], "r.json"), "w"))
        """))
        out = self.run_lab("run", path, ok=False)
        self.assertIn("L0 changed during the run", out.stdout + out.stderr)
        rec = lab.index()["exp-0001"]["finished"]
        self.assertEqual(rec["status"], "crashed")
        self.assertFalse(rec["l0_intact"])
        self.assertFalse(rec["confirmatory"])

    def test_a_project_without_a_split_still_runs(self):
        # The split is opt-in: holdout = 0 is the old behaviour, and it must
        # stay a working configuration rather than a special case that rots.
        (self.root / "problem.toml").write_text(
            "[problem]\nquestion = \"q\"\n[profile]\ncheck_kinds = [\"metric\"]\n"
            "comparisons = [\"null\"]\nprior = \"none\"\nexposure = \"blind\"\n"
            "[split]\nholdout = 0.0\n")
        self.run_lab("init", "--l0", "l0")
        verifier = textwrap.dedent("""
            import json, sys
            json.dump({"passed": True, "falsifier_triggered": False, "evaluated_on": "full",
                       "metrics": {"gap": 0.1}, "diagnostics": {},
                       "conclusion": "read everything"}, sys.stdout)
        """)
        path = self.make_experiment("e006_nosplit", verifier)
        out = self.run_lab("run", path).stdout
        self.assertIn("holdout: not_declared", out)
        rec = lab.index()["exp-0001"]["finished"]
        self.assertEqual(rec["status"], "passed")
        self.assertFalse(rec["holdout"]["required"])

    def test_the_split_is_reproduced_and_so_is_the_verdict(self):
        self.run_lab("init", "--l0", "l0")
        verifier = textwrap.dedent("""
            import json, os, sys
            p = json.load(sys.stdin)
            rows = open(os.path.join(p["holdout"], "t.csv")).read().splitlines()[1:]
            json.dump({"passed": True, "falsifier_triggered": False, "evaluated_on": "holdout", "holdout_n": len(rows),
                       "metrics": {"gap": 0.5}, "diagnostics": {},
                       "conclusion": "ok"}, sys.stdout)
        """)
        path = self.make_experiment("e004_repro", verifier)
        self.run_lab("run", path)
        proc = self.run_lab("reproduce", "exp-0001")
        self.assertIn("reproduced: yes", proc.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
