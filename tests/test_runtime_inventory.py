"""The actual execution environment is evidence, not a model assumption."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from discovery_runtime import RuntimeInspectionError, inspect_runtime, runtime_compatible


class RuntimeInventoryTests(unittest.TestCase):
    def test_empty_requirements_still_inventory_installed_distribution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            metadata = root / "fdsh_runtime_fixture-1.2.3.dist-info"
            metadata.mkdir()
            (metadata / "METADATA").write_text("Metadata-Version: 2.1\nName: fdsh-runtime-fixture\nVersion: 1.2.3\n")
            # Module discovery must not execute arbitrary package initialization.
            (root / "networkx.py").write_text("raise RuntimeError('the probe must not import me')\n")
            with patch.dict(os.environ, {"PYTHONPATH": str(root)}):
                result = inspect_runtime(root, {"python": sys.executable, "packages": []})
            self.assertEqual(result["declared_packages"], [])
            self.assertEqual(result["packages"]["fdsh-runtime-fixture"], "1.2.3")
            self.assertTrue(result["available_modules"]["networkx"])
            self.assertEqual(result["missing_packages"], [])
            self.assertEqual(len(result["executable_sha256"]), 64)
            self.assertTrue(result["inventory_complete"])

    def test_required_missing_package_is_reported_separately(self):
        with tempfile.TemporaryDirectory() as directory:
            result = inspect_runtime(directory, {"packages": ["fdsh-no-such-package-92731"]})
            self.assertEqual(result["missing_packages"], ["fdsh-no-such-package-92731"])
            self.assertEqual(result["missing"], result["missing_packages"])
            self.assertIsInstance(result["packages"], dict)

    def test_relative_python_resolves_in_study(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "python").symlink_to(sys.executable)
            result = inspect_runtime(root, {"python": "./python"})
            self.assertEqual(result["executable"], str(root / "python"))

    def test_bad_interpreter_and_requirement_types(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeInspectionError, "not executable"):
                inspect_runtime(directory, {"python": str(Path(directory) / "absent")})
            with self.assertRaisesRegex(RuntimeInspectionError, "distribution names"):
                inspect_runtime(directory, {"packages": [None]})
            for value in ([], False, ""):
                with self.subTest(execution=value), self.assertRaisesRegex(RuntimeInspectionError, "table"):
                    inspect_runtime(directory, value)
            for value in (None, "", False):
                with self.subTest(python=value), self.assertRaisesRegex(RuntimeInspectionError, "Python executable"):
                    inspect_runtime(directory, {"python": value})

    def test_legacy_requirements_are_not_a_full_inventory(self):
        old = {"python": "/venv/python", "python_version": "3.14.4", "packages": {"numpy": "2.0"}}
        current = {**old, "packages": {"numpy": "2.0", "scipy": "1.2"},
                   "declared_versions": {"numpy": "2.0"}, "inventory_complete": True}
        self.assertTrue(runtime_compatible(old, current))
        self.assertFalse(runtime_compatible(old, {**current, "python_version": "3.14.5"}))
        self.assertFalse(runtime_compatible(old, {**current, "declared_versions": {"numpy": "2.1"}}))

    def test_added_distribution_does_not_strand_unexecuted_review(self):
        old = {"python": "/venv/python", "executable_sha256": "a" * 64,
               "packages": {"numpy": "2.0"}, "available_modules": {"numpy": True, "networkx": False},
               "inventory_complete": True}
        current = {**old, "packages": {"numpy": "2.0", "networkx": "3.0"},
                   "available_modules": {"numpy": True, "networkx": True}}
        self.assertTrue(runtime_compatible(old, current))
        self.assertFalse(runtime_compatible(old, {**current, "packages": {"numpy": "2.1"}}))
        self.assertFalse(runtime_compatible(old, {**current, "available_modules": {"numpy": False}}))
        self.assertFalse(runtime_compatible(old, {**current, "executable_sha256": "b" * 64}))


if __name__ == "__main__":
    unittest.main()
