"""Recover a real legacy-shaped authoring trace without replaying planning.

Only the historical size check is simulated. Planning/review requests use a
local HTTP server, authoring uses subprocesses and the recovered verifier
computes its negative result from CSV.
"""

from contextlib import contextmanager
import os
import unittest
from unittest.mock import patch

import test_implementation_size as size_fixtures


discovery = size_fixtures.discovery
fixtures = size_fixtures.fixtures
recovery = size_fixtures.recovery
ROLES = size_fixtures.ROLES
LEGACY_ERROR = "generated script exceeds the implementation-review budget"


class TestSizeRecovery(unittest.TestCase):
    setUp = size_fixtures.TestImplementationSize.setUp
    round_dir = size_fixtures.TestImplementationSize.round_dir
    ledger = size_fixtures.TestImplementationSize.ledger
    assert_counts = size_fixtures.TestImplementationSize.assert_counts
    author_kinds = size_fixtures.TestImplementationSize.author_kinds
    assert_compact_reviews_are_complete = size_fixtures.TestImplementationSize.assert_compact_reviews_are_complete

    @contextmanager
    def legacy_round(self):
        state = size_fixtures.review_endpoint(revise=True)
        environment = {**self.env, "FDSH_TEST_SIZE_MODE": "revision"}
        with recovery.scripted_endpoint(state) as url, patch.dict(os.environ, environment):
            config = fixtures.config(self.project, url, require_graphs=False)
            with config.open("a") as handle:
                handle.write("max_implementation_revisions = 1\n")
            config.write_text(config.read_text().replace("[research]", "schema_retries = 0\n[research]"))
            directory = discovery.run_round(
                self.project, config, self.project / "l0/papers/fungal_networks",
                "Which material allocation efficiency comparisons survive a numerical reconstruction audit?",
                self.project / "development_brief.md", execute=False, timeout=20)
            # Model the old round format before any authoring/reviewer requests,
            # so the recorded reviewer evidence genuinely binds this record.
            for name in ("round.json", "settings.json"):
                value = discovery.read_json(directory / name)
                value.pop("max_implementation_compactions", None)
                fixtures.write_json(directory / name, value)
            inputs = discovery.read_json(directory / "inputs.json")
            inputs["files"]["settings.json"] = discovery.file_hash(directory / "settings.json")
            fixtures.write_json(directory / "inputs.json", inputs)
            record = discovery.read_json(directory / "round.json")
            discovery.write_new(directory / "execution_started.json", {
                "created_at": discovery.stamp(), "protocol_sha256": record["protocol_sha256"]})
            client = discovery.ModelClient(discovery.model_config(config), directory / "calls")
            inspect_sources = discovery.inspect_sources
            review_implementation = discovery.review_implementation

            def no_early_size_check(*args, **kwargs):
                return {**inspect_sources(*args, **kwargs), "within_budget": True}

            def historical_review(client, proposal_dir, spec, record, **kwargs):
                if not inspect_sources(proposal_dir, spec)["within_budget"]:
                    raise discovery.ContractError(LEGACY_ERROR)
                return review_implementation(client, proposal_dir, spec, record, **kwargs)

            with patch.object(discovery, "inspect_sources", side_effect=no_early_size_check), \
                    patch.object(discovery, "review_implementation", side_effect=historical_review):
                try:
                    discovery.execute_in_lab(self.project, directory, record, "headless", 20, client)
                except discovery.ContractError as exc:
                    self.assertEqual(str(exc), LEGACY_ERROR)
                    discovery.record_round_failure(self.project, directory, exc)
                else:
                    self.fail("the fixture did not reproduce the historical pre-review size failure")
            # These reports did not exist in the historical release. Only test
            # fixture scaffolding is removed; old proposals/reviews stay intact.
            for path in directory.glob("implementation_size_*.json"):
                path.unlink()
            self.assert_counts(2, 0)
            self.assertTrue((directory / "implementation_review_00.json").is_file())
            self.assertFalse((directory / "implementation_review_01.json").exists())
            self.assertFalse((directory / "execution.json").exists())
            yield state, config, directory

    def recover(self, config, directory, *, execute=False, profile="headless"):
        return discovery.recover_implementation(self.project, directory.name, config,
                                                execute=execute, dsh_profile=profile, timeout=20)

    def test_legacy_round_recovers_once_without_replanning_or_reauthoring_completed_stages(self):
        with self.legacy_round() as (state, config, directory):
            original_paths = [path for path in directory.rglob("*") if path.is_file()]
            original_paths += [path for path in (self.project / ".lab/proposals").rglob("*")
                               if path.is_file()]
            originals = {path: discovery.file_hash(path) for path in original_paths}
            old_counts = dict(state.counts)
            ledger_before = (self.project / ".lab/ledger.jsonl").read_bytes()
            inspection = self.recover(config, directory)
            self.assertTrue(inspection["eligible"])
            self.assertFalse(inspection["executed"])
            self.assertEqual(inspection["correctness_revision"], 1)
            self.assertEqual(inspection["correctness_revision_limit"], 1)
            self.assertEqual(inspection["granted_compactions"], 1)
            self.assertFalse(inspection["source_budget"]["within_budget"])
            self.assertEqual(dict(state.counts), old_counts)
            self.assertEqual((self.project / ".lab/ledger.jsonl").read_bytes(), ledger_before)
            self.assertFalse((directory / "implementation_recovery_started.json").exists())
            self.assert_counts(2, 0)

            outcome = self.recover(config, directory, execute=True)
            self.assertTrue(outcome["executed"])
            self.assertTrue(outcome["tested"])
            result = discovery.read_json(directory / "execution.json")
            self.assertEqual(result["status"], "rejected")
            self.assertEqual(result["verdict"]["result"]["metrics"]["gap"], -0.5)
            self.assert_counts(3, 1)
            self.assertEqual(self.author_kinds(), ["initial", "implementation_revision", "implementation_compaction"])
            self.assert_compact_reviews_are_complete(state, result["proposal"], ordinal=1)
            for role in ("proposer", "skeptic", "measurement", "adjudicator"):
                self.assertEqual(state.counts[role], old_counts[role])
            for role in ROLES:
                self.assertEqual(state.counts[role], 2)
            final = discovery.read_json(directory / "implementation_review_01.json")
            self.assertEqual(final["carried_findings"][0]["id"], "F1")
            self.assertTrue((directory / "implementation_recovery_started.json").is_file())
            self.assertTrue((directory / "implementation_recovery_finished.json").is_file())
            self.assertEqual(discovery.read_json(directory / "error.json")["message"], LEGACY_ERROR)
            self.assertEqual({path: discovery.file_hash(path) for path in originals}, originals)
            self.assertTrue((self.project / ".lab/ledger.jsonl").read_bytes().startswith(ledger_before))
            finished_counts = dict(state.counts)
            with self.assertRaises(ValueError):
                self.recover(config, directory, execute=True)
            self.assertEqual(dict(state.counts), finished_counts)
            self.assert_counts(3, 1)

    def test_recovery_refuses_changed_data_or_problem_profile_before_spending_calls(self):
        with self.legacy_round() as (state, config, directory):
            counts = dict(state.counts)
            data = self.project / "l0/pairs.csv"
            original = data.read_bytes()
            data.chmod(0o600)
            data.write_bytes(original + b"u4,p4,8,1\n")
            with self.assertRaisesRegex(ValueError, "unchanged frozen lab inputs"):
                self.recover(config, directory, execute=True)
            data.write_bytes(original)
            problem = self.project / "problem.toml"
            original_profile = problem.read_text()
            problem.write_text(original_profile.replace('exposure = "full"', 'exposure = "sampled"'))
            with self.assertRaisesRegex(ValueError, "problem profile changed"):
                self.recover(config, directory, execute=True)
            self.assertEqual(dict(state.counts), counts)
            self.assert_counts(2, 0)
            self.assertFalse((directory / "implementation_recovery_started.json").exists())

    def test_recovery_refuses_partial_target_review_and_missing_original_input_binding(self):
        with self.legacy_round() as (state, config, directory):
            counts = dict(state.counts)
            partial = directory / "calls/algorithm_reviewer_revision_01.request.json"
            partial.write_text('{}\n')
            with self.assertRaisesRegex(ValueError, "already has reviewer activity"):
                self.recover(config, directory, execute=True)
            partial.unlink()
            latest = self.project / ".lab/proposals/p0002/input_manifest.json"
            latest.unlink()
            with self.assertRaises(ValueError):
                self.recover(config, directory, execute=True)
            self.assertEqual(dict(state.counts), counts)
            self.assert_counts(2, 0)
            self.assertFalse((directory / "implementation_recovery_started.json").exists())


if __name__ == "__main__":
    unittest.main()
