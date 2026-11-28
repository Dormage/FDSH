"""Offline discovery setup checks use the real lab profile and lock validators."""

import contextlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("discovery_preflight_subject", ROOT / "discovery_preflight.py")
preflight = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(preflight)


@contextlib.contextmanager
def study(initialized=False, claims=False):
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        project = root / "study"
        corpus = project / "l0" / "papers" / "fungal_networks"
        shutil.copytree(ROOT / "docs" / "corpus" / "fungal_networks", corpus)
        (project / "l0" / "numbers.csv").write_text("sample,value\na,1\n")
        (project / "problem.toml").write_text(
            '[problem]\nquestion="An exploratory graph algorithm test"\n'
            '[profile]\ncheck_kinds=["metric"]\ncomparisons=["null"]\n'
            'prior="corpus"\ncorpus="papers/fungal_networks"\n'
            'exposure="full"\nnovelty="require"\nreview="require"\n'
            '[split]\nholdout=0.0\nmode="content"\n'
            '[execution]\npython=' + json.dumps(sys.executable) + '\npackages=[]\n')
        binary = root / "bin"
        binary.mkdir()
        dsh = binary / "dsh"
        dsh.write_text("#!/bin/sh\nexit 99\n")
        dsh.chmod(0o755)
        if initialized:
            lab(project, "init", "--l0", "l0")
        if claims:
            lab(project, "claims", "add", "--file", str(corpus / "curated_claims.json"))
        with patch.dict(os.environ, {"PATH": str(binary) + os.pathsep + os.environ.get("PATH", "")}):
            yield project


def lab(project, *args):
    result = subprocess.run([sys.executable, str(ROOT / "lab"), "--project", str(project), *args],
                            capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise AssertionError(result.stdout + result.stderr)
    return result


class PreflightTests(unittest.TestCase):
    def test_planning_reports_setup_limits_without_initializing(self):
        with study() as project:
            result = preflight.check(project, {"image_derived_graphs": True})
            self.assertTrue(result["ready"])
            self.assertEqual(result["mode"], "planning")
            self.assertFalse(result["checks"]["l0_initialized"])
            self.assertEqual(result["execution"]["python"], sys.executable)
            self.assertIn("not initialized", "\n".join(result["warnings"]))
            self.assertIn("no prior-art claims", "\n".join(result["warnings"]))
            self.assertIn("no image packet", "\n".join(result["warnings"]))
            self.assertFalse((project / ".lab").exists())
            self.assertFalse((project / ".discovery").exists())

    def test_execute_refuses_missing_lock_and_missing_dsh(self):
        with study() as project:
            with self.assertRaisesRegex(preflight.PreflightError, "not initialized"):
                preflight.check(project, {}, execute=True)
        with study(initialized=True, claims=True) as project:
            with patch.object(preflight.shutil, "which", return_value=None):
                with self.assertRaisesRegex(preflight.PreflightError, "coding agent is missing"):
                    preflight.check(project, {}, execute=True)

    def test_dsh_bin_override_matches_the_lab_executor(self):
        with study(initialized=True, claims=True) as project:
            with patch.dict(os.environ, {"DSH_BIN": sys.executable, "PATH": ""}):
                result = preflight.check(project, {}, execute=True)
                self.assertEqual(result["dsh"], sys.executable)

    def test_execute_requires_imported_claims_not_only_a_copied_corpus(self):
        with study(initialized=True) as project:
            # lab check itself only warns for this condition; preflight must block.
            self.assertEqual(lab(project, "check").returncode, 0)
            with self.assertRaisesRegex(preflight.PreflightError, "no prior-art claims"):
                preflight.check(project, {}, execute=True)

    def test_initialized_study_uses_real_checks_without_mutation(self):
        with study(initialized=True, claims=True) as project:
            before = {str(path.relative_to(project)): path.read_bytes()
                      for path in project.rglob("*") if path.is_file()}
            result = preflight.check(project, {}, execute=True)
            after = {str(path.relative_to(project)): path.read_bytes()
                     for path in project.rglob("*") if path.is_file()}
            self.assertEqual(before, after)
            self.assertTrue(result["checks"]["lab_check"])
            self.assertTrue(result["checks"]["claims_verified"])
            self.assertEqual(result["claims"]["imported_count"], 21)
            self.assertEqual(result["execution"]["declared_packages"], [])
            self.assertEqual(result["execution"]["missing_packages"], [])
            self.assertFalse((project / ".discovery").exists())

    def test_missing_declared_distribution_is_an_execution_blocker(self):
        with study(initialized=True, claims=True) as project:
            profile = project / "problem.toml"
            profile.write_text(profile.read_text().replace("packages=[]", 'packages=["fdsh-missing-regression-distribution-92731"]'))
            with self.assertRaisesRegex(preflight.PreflightError, "lacks declared distributions"):
                preflight.check(project, {}, execute=True)
            planning = preflight.check(project, {})
            self.assertIn("fdsh-missing-regression-distribution-92731",
                          planning["execution"]["missing_packages"])
            self.assertIn("lacks declared distributions", "\n".join(planning["warnings"]))

    def test_l0_drift_is_detected_before_execution(self):
        with study(initialized=True, claims=True) as project:
            (project / "l0" / "numbers.csv").write_text("sample,value\na,999\n")
            with self.assertRaisesRegex(preflight.PreflightError, "L0 drift detected"):
                preflight.check(project, {}, execute=True)

    def test_partial_claim_import_cannot_leave_sources_unmapped(self):
        with study(initialized=True, claims=True) as project:
            path = project / ".lab" / "known_claims.jsonl"
            original = path.read_text().splitlines()
            omitted = json.loads(original[-1])["source"]["id"]
            path.write_text("\n".join(original[:-1]) + "\n")
            with self.assertRaisesRegex(preflight.PreflightError, omitted):
                preflight.check(project, {}, execute=True)

    def test_packet_gaps_warn_without_disallowing_synthetic_experiments(self):
        with study(initialized=True, claims=True) as project:
            packet = project / "packet.json"
            packet.write_text(json.dumps({"samples": [{"sample_id": "c1", "sources": {"raw": {}},
                                                      "graph_binding": "graph_hashed_overlay_unverified",
                                                      "graph_source": {"sha256": "a" * 64}}]}))
            result = preflight.check(project, {"image_derived_graphs": True}, packet, execute=True)
            warnings = "\n".join(result["warnings"])
            self.assertTrue(result["ready"])
            self.assertIn("lacks image layers: mask, overlay", warnings)
            self.assertIn("graph_hashed_overlay_unverified", warnings)
            self.assertEqual(result["packet"]["samples"][0]["layers"], ["raw"])

    def test_hard_links_are_reported_without_changing_them(self):
        with study(initialized=True, claims=True) as project:
            original = project / "l0" / "numbers.csv"
            linked = project / "numbers-original.csv"
            os.link(original, linked)
            inode = original.stat().st_ino
            result = preflight.check(project, {}, execute=True)
            self.assertEqual(result["hardlinked_l0_files"], 1)
            self.assertIn("multiple hard links", "\n".join(result["warnings"]))
            self.assertEqual(original.stat().st_ino, inode)
            self.assertEqual(linked.stat().st_ino, inode)
            self.assertEqual(original.read_bytes(), linked.read_bytes())

    def test_missing_key_reports_only_variable_name(self):
        with study() as project:
            with patch.dict(os.environ, {}, clear=True):
                with self.assertRaisesRegex(preflight.PreflightError, "FDSH_ABSENT_TEST_KEY"):
                    preflight.check(project, {"api_key_env": "FDSH_ABSENT_TEST_KEY"})


if __name__ == "__main__":
    unittest.main()
