"""Review resume preflight and explicit operational grants through real fixtures.

The endpoint's scientific answers are scripted. Authoring, ledger operations,
checkpoint verification, command-line inspection and numerical verification are
real fixture operations. These tests do not claim private-endpoint validation.
"""

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_bounded_execution as fixtures


discovery = fixtures.discovery
ROOT = Path(__file__).resolve().parent.parent


class TestReviewResumeBudget(unittest.TestCase):
    setUp = fixtures.TestBoundedExecution.setUp
    round_dir = fixtures.TestBoundedExecution.round_dir
    ledger = fixtures.TestBoundedExecution.ledger
    assert_counts = fixtures.TestBoundedExecution.assert_counts
    config = fixtures.TestBoundedExecution.config
    start = fixtures.TestBoundedExecution.start
    authors = fixtures.TestBoundedExecution.authors
    use_correct_initial_source = fixtures.TestBoundedExecution.use_correct_initial_source
    pending_failure = fixtures.TestBoundedExecution.pending_failure

    def snapshots(self):
        # Acquiring the existing project lock refreshes its process-owner text;
        # no study, transcript, grant, evidence or ledger artifact may change.
        return {path.relative_to(self.project).as_posix(): path.read_bytes()
                for path in self.project.rglob("*")
                if path.is_file() and path != self.project / ".discovery/lock"}

    def resume(self, config, destination, **kwargs):
        return discovery.resume_review(self.project, destination.name, config, timeout=20, **kwargs)

    def test_incompatible_late_checkpoint_stops_before_inference_or_budget_grant(self):
        self.use_correct_initial_source()
        state = fixtures.Endpoint(fixtures.TestBoundedExecution.atomic_length)
        with fixtures.recovery.scripted_endpoint(state) as url, patch.dict(os.environ, self.env):
            config = self.config(url)
            destination = self.pending_failure(config)
            path = destination / "calls/verification_reviewer_r00_inference.accepted.json"
            value = discovery.read_json(path)
            value["context_sha256"] = "0" * 64
            path.write_text(json.dumps(value))
            before, calls, authors = self.snapshots(), state.calls(), self.authors()
            for execute in (False, True):
                with self.subTest(execute=execute), self.assertRaisesRegex(
                        discovery.ContractError, "compatibility failed before inference"):
                    self.resume(config, destination, execute=execute, additional_resumes=3)
                self.assertEqual(self.snapshots(), before)
                self.assertEqual(state.calls(), calls)
                self.assertEqual(self.authors(), authors)
            self.assertEqual(list(destination.glob("review-resume-*.started.json")), [])
            self.assertEqual(list(destination.glob("review-budget-extension-*.json")), [])
        self.assert_counts(1, 0)

    def test_local_three_to_eight_allowance_resume_keeps_original_frozen_work(self):
        self.use_correct_initial_source()
        original = discovery.ModelClient.structured_call
        def edited_call(client, role, prompt, validator, *args, **kwargs):
            if "# Assigned work\n" in prompt:
                prompt = prompt.replace("Give at most three concrete blockers", "Give at most eight concrete blockers")
                kwargs["schema"] = copy.deepcopy(kwargs["schema"])
                kwargs["schema"]["properties"]["findings"]["maxItems"] = 8
            return original(client, role, prompt, validator, *args, **kwargs)
        state = fixtures.Endpoint(fixtures.TestBoundedExecution.atomic_length)
        with fixtures.recovery.scripted_endpoint(state) as url, patch.dict(os.environ, self.env):
            config = self.config(url)
            with patch.object(discovery.ModelClient, "structured_call", edited_call):
                destination = self.pending_failure(config)
            before, calls, authors = self.snapshots(), state.calls(), self.authors()
            accepted = {path: path.read_bytes() for path in (destination / "calls").glob("*reviewer*.accepted.json")}
            frozen_round = (destination / "round.json").read_bytes()
            report = self.resume(config, destination)
            self.assertTrue(report["eligible"])
            self.assertTrue(report["checkpoint_compatibility"]["compatible"])
            self.assertEqual(len(report["checkpoint_compatibility"]["accepted_tasks"]), 6)
            self.assertEqual(len(report["checkpoint_compatibility"]["replayed_original_allowance_tasks"]), 8)
            self.assertEqual(self.snapshots(), before)
            self.assertEqual(state.calls(), calls)
            result = self.resume(config, destination, execute=True)
            self.assertTrue(result["tested"])
            self.assertEqual(result["status"], "rejected")
            self.assertEqual(state.calls(), calls + 2)  # One unfinished item and the postmortem.
            self.assertEqual(self.authors(), authors)
            self.assertEqual((destination / "round.json").read_bytes(), frozen_round)
            for path, raw in accepted.items():
                self.assertEqual(path.read_bytes(), raw)
        self.assert_counts(1, 1)
        result = discovery.read_json(destination / "execution.json")
        self.assertEqual(result["verdict"]["result"]["metrics"]["gap"], -0.5)

    def test_explicit_extension_is_read_only_until_execution_and_survives_interruption(self):
        self.use_correct_initial_source()
        def incomplete_until_fourth_resume(task, sources, ordinal, reply):
            if task["name"] == "inputs" or task["name"] == "inputs_part_00" and ordinal < 4:
                reply["finish_reason"] = "length"
        state = fixtures.Endpoint(incomplete_until_fourth_resume)
        with fixtures.recovery.scripted_endpoint(state) as url, patch.dict(os.environ, self.env):
            config = self.config(url)
            destination = self.pending_failure(config)
            frozen_round = (destination / "round.json").read_bytes()
            frozen_pending = (destination / "implementation_pending_00.json").read_bytes()
            authors = self.authors()
            for _ in range(2):
                with self.assertRaisesRegex(discovery.ContractError, "review continuation stopped"):
                    self.resume(config, destination, execute=True)
            before, calls = self.snapshots(), state.calls()
            with self.assertRaisesRegex(discovery.ContractError, "additional-resumes"):
                self.resume(config, destination)
            inspection = self.resume(config, destination, additional_resumes=2)
            self.assertEqual(inspection["resumes_used"], 2)
            self.assertEqual(inspection["effective_resume_budget"], 4)
            self.assertEqual(inspection["resumes_remaining"], 2)
            self.assertEqual(inspection["review_policy"]["max_resumes"], 2)
            cli = subprocess.run([
                sys.executable, str(ROOT / "discovery.py"), "resume-review",
                "--project", str(self.project), "--round", destination.name,
                "--config", str(config), "--timeout", "20", "--additional-resumes", "2"],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(cli.returncode, 0, cli.stdout + cli.stderr)
            self.assertEqual(json.loads(cli.stdout), inspection)
            self.assertEqual(self.snapshots(), before)
            self.assertEqual(state.calls(), calls)
            self.assertEqual(list(destination.glob("review-budget-extension-*.json")), [])

            with self.assertRaisesRegex(discovery.ContractError, "review continuation stopped"):
                self.resume(config, destination, execute=True, additional_resumes=2)
            self.assertEqual(state.calls(), calls + 1)
            extension_paths = list(destination.glob("review-budget-extension-*.json"))
            self.assertEqual(len(extension_paths), 1)
            extension = discovery.read_json(extension_paths[0])
            self.assertEqual(extension["additional_resumes"], 2)
            self.assertEqual(extension["previous_effective_budget"], 2)
            self.assertEqual(extension["protocol_sha256"], json.loads(frozen_round)["protocol_sha256"])
            self.assertEqual(discovery.read_json(destination / "review-resume-003.finished.json")["status"], "interrupted")
            before, calls = self.snapshots(), state.calls()
            persisted = self.resume(config, destination)
            self.assertEqual(persisted["effective_resume_budget"], 4)
            self.assertEqual(persisted["resumes_remaining"], 1)
            self.assertEqual(persisted["additional_resumes_requested"], 0)
            self.assertEqual(self.snapshots(), before)
            self.assertEqual(state.calls(), calls)
            result = self.resume(config, destination, execute=True)
            self.assertTrue(result["tested"])
            self.assertEqual(result["status"], "rejected")
            self.assertEqual(state.calls(), calls + 2)
            self.assertEqual(len(list(destination.glob("review-budget-extension-*.json"))), 1)
            self.assertEqual(len(list(destination.glob("review-resume-*.started.json"))), 4)
            self.assertEqual((destination / "round.json").read_bytes(), frozen_round)
            self.assertEqual((destination / "implementation_pending_00.json").read_bytes(), frozen_pending)
            self.assertEqual(self.authors(), authors)
        self.assert_counts(1, 1)
        self.assertEqual(state.errors + state.bounded.errors, [])

    def test_legacy_declared_package_manifest_accepts_richer_modern_inventory(self):
        self.use_correct_initial_source()
        actual_setup = discovery.setup_check
        def legacy_setup(*args, **kwargs):
            result = actual_setup(*args, **kwargs)
            observed = result["execution"]
            result["execution"] = {key: observed[key] for key in (
                "python", "python_version", "declared_packages", "missing_packages")}
            result["execution"]["packages"] = observed["declared_versions"]
            return result
        state = fixtures.Endpoint(fixtures.TestBoundedExecution.atomic_length)
        with fixtures.recovery.scripted_endpoint(state) as url, patch.dict(os.environ, self.env):
            config = self.config(url)
            with patch.object(discovery, "setup_check", legacy_setup):
                destination = self.pending_failure(config)
            frozen = discovery.read_json(destination / "preflight.json")["execution"]
            self.assertNotIn("inventory_complete", frozen)
            current = actual_setup(self.project, discovery.model_config(config), execute=False)["execution"]
            self.assertTrue(current["inventory_complete"])
            self.assertGreater(len(current["packages"]), len(frozen["packages"]))
            before, calls = self.snapshots(), state.calls()
            self.assertTrue(self.resume(config, destination)["eligible"])
            self.assertEqual(self.snapshots(), before)
            self.assertEqual(state.calls(), calls)

            def changed_interpreter(*args, **kwargs):
                result = actual_setup(*args, **kwargs)
                result["execution"]["python_version"] = "999.0"
                return result
            with patch.object(discovery, "setup_check", changed_interpreter), self.assertRaisesRegex(
                    discovery.ContractError, "execution environment changed"):
                self.resume(config, destination, execute=True, additional_resumes=1)
            self.assertEqual(self.snapshots(), before)
            self.assertEqual(state.calls(), calls)
            self.assertEqual(list(destination.glob("review-budget-extension-*.json")), [])
            result = self.resume(config, destination, execute=True)
            self.assertTrue(result["tested"])
            self.assertEqual(result["status"], "rejected")
        self.assert_counts(1, 1)

    def test_invalid_additional_resume_values_fail_before_work(self):
        for value in (True, -1, 1.0, "1", None):
            with self.subTest(value=value), self.assertRaisesRegex(
                    discovery.ContractError, "nonnegative integer"):
                discovery.resume_review(self.project, "not-needed", additional_resumes=value)

    def test_added_package_does_not_strand_review_but_changed_existing_version_does(self):
        self.use_correct_initial_source()
        actual_setup = discovery.setup_check
        state = fixtures.Endpoint(fixtures.TestBoundedExecution.atomic_length)
        with fixtures.recovery.scripted_endpoint(state) as url, patch.dict(os.environ, self.env):
            config = self.config(url)
            destination = self.pending_failure(config)
            frozen = discovery.read_json(destination / "preflight.json")["execution"]
            self.assertIn("inventory_complete", frozen)
            self.assertTrue(frozen["packages"])
            def extra_package(*args, **kwargs):
                result = actual_setup(*args, **kwargs)
                result["execution"]["packages"]["fdsh-fixture-extra-package"] = "1.0"
                return result
            before, calls = self.snapshots(), state.calls()
            with patch.object(discovery, "setup_check", extra_package):
                inspection = self.resume(config, destination)
            self.assertTrue(inspection["eligible"])
            self.assertEqual(inspection["execution_environment"]["packages"]["fdsh-fixture-extra-package"], "1.0")
            self.assertNotIn("fdsh-fixture-extra-package", frozen["packages"])
            self.assertEqual(self.snapshots(), before)
            self.assertEqual(state.calls(), calls)

            def changed_version(*args, **kwargs):
                result = actual_setup(*args, **kwargs)
                name = next(iter(frozen["packages"]))
                result["execution"]["packages"][name] = "0.0-fixture-incompatible"
                return result
            with patch.object(discovery, "setup_check", changed_version), self.assertRaisesRegex(
                    discovery.ContractError, "execution environment changed"):
                self.resume(config, destination, execute=True, additional_resumes=1)
            self.assertEqual(self.snapshots(), before)
            self.assertEqual(state.calls(), calls)
            self.assertEqual(list(destination.glob("review-budget-extension-*.json")), [])


if __name__ == "__main__":
    unittest.main()
