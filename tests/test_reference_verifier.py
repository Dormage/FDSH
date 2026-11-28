"""Independent numerical and failure-case tests of the reference verifier.

The exact five-cluster case has a hand-computable tail probability: of the
32 equally likely sign assignments, only all positive attain the observed sum.
"""

import copy
import csv
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
VERIFIER = ROOT / "verification" / "paired_randomization.py"
SPEC = importlib.util.spec_from_file_location("paired_reference_subject", VERIFIER)
reference = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reference)


class TestPairedReferenceVerifier(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.holdout = self.root / "holdout"
        self.holdout.mkdir()
        self.payload = {
            "holdout": str(self.holdout),
            "l0": str(self.root / "full"),
            "artifact": {"passed": True, "p_value": 0.0},
            "claim": {"scope": "rows", "evidence": ["paired.csv"]},
            "params": {"data_file": "paired.csv", "unit_column": "colony",
                       "cluster_column": "plate", "treatment_column": "treatment",
                       "baseline_column": "baseline", "minimum_effect": 0.0,
                       "alpha": 0.05, "family_size": 1, "seed": 761, "permutations": 999},
        }
        self.rows = [[f"colony{i}", f"plate{i}", 2, 1] for i in range(5)]
        self.write_rows(self.rows)

    def tearDown(self):
        self.tmp.cleanup()

    def write_rows(self, rows):
        with (self.holdout / "paired.csv").open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["colony", "plate", "treatment", "baseline"])
            writer.writerows(rows)

    def test_exact_five_cluster_tail_and_family_correction(self):
        result = reference.evaluate(self.payload)
        self.assertEqual(result["metrics"]["p_value"], 1 / 32)
        self.assertEqual(result["diagnostics"]["draws"], 32)
        self.assertEqual(result["metrics"]["n_clusters"], 5)
        self.assertTrue(result["passed"])
        corrected = copy.deepcopy(self.payload)
        corrected["params"]["family_size"] = 2
        second = reference.evaluate(corrected)
        self.assertEqual(second["metrics"]["p_value"], 1 / 32)
        self.assertEqual(second["metrics"]["alpha_per_test"], 0.025)
        self.assertFalse(second["passed"])
        self.assertFalse(second["falsifier_triggered"])

    def test_repeated_rows_do_not_create_independent_observations(self):
        original = reference.evaluate(self.payload)
        self.write_rows([self.rows[0]] * 100 + self.rows[1:])
        repeated = reference.evaluate(self.payload)
        self.assertEqual(repeated["holdout_n"], 104)
        self.assertEqual(repeated["metrics"]["n_units"], 5)
        for field in ("n_clusters", "effect", "p_value"):
            self.assertEqual(original["metrics"][field], repeated["metrics"][field])
        self.write_rows([[f"c{i}", "one_plate", 2, 1] for i in range(100)])
        with self.assertRaisesRegex(ValueError, "independent clusters"):
            reference.evaluate(self.payload)

    def test_changing_measurement_units_preserves_the_randomization_test(self):
        self.write_rows([[f"c{i}", f"p{i}", 1e-14, 0] for i in range(5)])
        tiny = reference.evaluate(self.payload)
        self.write_rows([[f"c{i}", f"p{i}", 1, 0] for i in range(5)])
        scaled = reference.evaluate(self.payload)
        self.assertEqual(tiny["metrics"]["p_value"], 1 / 32)
        self.assertEqual(tiny["metrics"]["p_value"], scaled["metrics"]["p_value"])
        self.assertEqual(tiny["passed"], scaled["passed"])
        self.assertEqual(tiny["diagnostics"]["minimum_attainable_p"], 1 / 32)
        self.assertTrue(tiny["diagnostics"]["alpha_reachable_at_this_budget"])
        self.payload["params"]["family_size"] = 2
        adjusted = reference.evaluate(self.payload)
        self.assertFalse(adjusted["diagnostics"]["alpha_reachable_at_this_budget"])

    def test_equal_unit_means_then_equal_cluster_weighting(self):
        # Cluster means are 5, 2, 3, 4, 5. Repeating one colony 50 times
        # must not reduce the first cluster mean or overweight that plate.
        rows = [["a1", "A", 0, 0]] * 50 + [["a2", "A", 10, 0]]
        rows += [[f"b{i}", "B", 2, 0] for i in range(10)]
        rows += [["c", "C", 3, 0], ["d", "D", 4, 0], ["e", "E", 5, 0]]
        self.write_rows(rows)
        result = reference.evaluate(self.payload)
        self.assertAlmostEqual(result["metrics"]["effect"], 3.8)
        self.assertEqual(result["metrics"]["n_clusters"], 5)
        self.assertEqual(result["metrics"]["n_units"], 15)

    def test_forged_artifact_cannot_reverse_negative_data(self):
        self.write_rows([[f"c{i}", f"p{i}", 99, 100] for i in range(5)])
        payload = copy.deepcopy(self.payload)
        payload["artifact"] = {"passed": True, "effect": 1000000, "p_value": 0,
                               "rows": self.rows, "holdout_n": 100000}
        result = reference.evaluate(payload)
        self.assertFalse(result["passed"])
        self.assertTrue(result["falsifier_triggered"])
        self.assertEqual(result["metrics"]["effect"], -1)
        self.assertEqual(result["metrics"]["p_value"], 1)
        self.assertFalse(result["diagnostics"]["artifact_used"])

    def test_missing_cluster_nonfinite_and_ambiguous_unit_fail_closed(self):
        mutations = [
            ([['c0', '', 2, 1]], "cluster"),
            ([['c0', 'unknown', 2, 1]], "cluster"),
            ([['c0', 'NA', 2, 1]], "cluster"),
            ([['c0', 'p0', 'NaN', 1]], "nonfinite"),
            ([['c0', 'p0', 'inf', 1]], "nonfinite"),
            ([['c0', 'p0', '', 1]], "nonnumeric"),
            ([['colony0', 'different_plate', 2, 1]], "more than one"),
        ]
        for extra, message in mutations:
            with self.subTest(extra=extra):
                self.write_rows(self.rows + extra)
                with self.assertRaisesRegex(ValueError, message):
                    reference.evaluate(self.payload)

    def test_missing_holdout_never_uses_full_data_or_parent_path(self):
        full = Path(self.payload["l0"])
        full.mkdir()
        (self.holdout / "paired.csv").replace(full / "paired.csv")
        with self.assertRaisesRegex(ValueError, "never fall back"):
            reference.evaluate(self.payload)
        payload = copy.deepcopy(self.payload)
        payload["params"]["data_file"] = "../full/paired.csv"
        payload["claim"]["evidence"] = ["../full/paired.csv"]
        with self.assertRaisesRegex(ValueError, "never fall back"):
            reference.evaluate(payload)

    def test_boolean_numeric_parameters_and_wrong_evidence_rejected(self):
        for name in ("minimum_effect", "alpha", "family_size", "seed", "permutations"):
            with self.subTest(parameter=name):
                payload = copy.deepcopy(self.payload)
                payload["params"][name] = True
                with self.assertRaises(ValueError):
                    reference.evaluate(payload)
        wrong = copy.deepcopy(self.payload)
        wrong["claim"]["scope"] = "whole"
        with self.assertRaisesRegex(ValueError, "rows-scoped"):
            reference.evaluate(wrong)
        wrong["claim"]["scope"] = "rows"
        wrong["claim"]["evidence"] = ["paired.csv", "extra.csv"]
        with self.assertRaisesRegex(ValueError, "exactly"):
            reference.evaluate(wrong)

    def test_monte_carlo_is_reproducible_and_never_reports_zero(self):
        self.write_rows([[f"c{i}", f"p{i}", 2, 1] for i in range(17)])
        first = reference.evaluate(self.payload)
        second = reference.evaluate(copy.deepcopy(self.payload))
        self.assertEqual(first, second)
        self.assertEqual(first["diagnostics"]["method"], "monte_carlo_cluster_sign_flip")
        self.assertGreaterEqual(first["metrics"]["p_value"], 1 / 1000)
        self.assertEqual(first["diagnostics"]["draws"], 999)

    def test_cli_returns_machine_readable_result_and_rejects_nan_json(self):
        good = subprocess.run([sys.executable, str(VERIFIER)], input=json.dumps(self.payload),
                              text=True, capture_output=True, timeout=10)
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertEqual(json.loads(good.stdout)["metrics"]["p_value"], 1 / 32)
        self.assertEqual(good.stderr, "")
        bad = subprocess.run([sys.executable, str(VERIFIER)], input='{"params": NaN}',
                             text=True, capture_output=True, timeout=10)
        self.assertNotEqual(bad.returncode, 0)
        self.assertEqual(bad.stdout, "")
        self.assertIn("nonfinite", bad.stderr)


if __name__ == "__main__":
    unittest.main()
