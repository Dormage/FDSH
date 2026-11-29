"""Bounded review and continuation through HTTP, DSH and numerical execution.

Review replies are scripted; the arithmetic defect and verifier are executable.
These tests establish orchestration and evidence retention, not model review
quality or a biological discovery.
"""

from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch

import test_bounded_review as review_fixtures
import test_discovery as fixtures
import test_discovery_recovery as recovery
import test_implementation_revision as implementation


discovery = fixtures.discovery
ROOT = Path(__file__).resolve().parent.parent
REVERSED_SIGN = 'float(row[params["baseline_column"]]) - float(row[params["observed_column"]])'


class Endpoint(implementation.ReviewEndpoint):
    """Use planning fixtures and narrow review replies on the same HTTP server."""

    def __init__(self, hook=None):
        super().__init__()
        self.bounded = review_fixtures.Endpoint(hook)
        self.route = threading.local()

    def begin(self, body):
        prompt = body["messages"][1]["content"][0]["text"]
        self.route.bounded = "# Assigned work\n" in prompt
        if self.route.bounded:
            return self.bounded.begin(body)
        return super().begin(body)

    def finish(self):
        if self.route.bounded:
            self.bounded.finish()
        else:
            super().finish()

    def calls(self):
        return len(self.requests) + len(self.bounded.requests)


class TestBoundedExecution(unittest.TestCase):
    # Compose the real lab/DSH fixture without inheriting its legacy test cases.
    setUp = implementation.TestImplementationRevision.setUp
    round_dir = implementation.TestImplementationRevision.round_dir
    ledger = implementation.TestImplementationRevision.ledger
    assert_counts = implementation.TestImplementationRevision.assert_counts

    def config(self, url):
        path = fixtures.config(self.project, url, require_graphs=False)
        text = path.read_text().replace('implementation_review = "whole"',
                                        'implementation_review = "bounded"')
        text = text.replace("[research]", "schema_retries = 0\nhttp_retries = 0\n[research]")
        path.write_text(text + "max_implementation_revisions = 1\n"
                        "task_continuation_limit = 1\n", encoding="utf-8")
        return path

    def start(self, config):
        return discovery.run_round(
            self.project, config, self.project / "l0/papers/fungal_networks",
            "Which material allocation efficiency comparisons survive a numerical reconstruction audit?",
            self.project / "development_brief.md", execute=True, timeout=20)

    def use_correct_initial_source(self):
        programs = discovery.read_json(self.programs_path)
        programs["derive_bad"] = programs["derive_good"]
        fixtures.write_json(self.programs_path, programs)

    def authors(self):
        return [json.loads(line) for line in self.author_log.read_text().splitlines()]

    def pending_failure(self, config):
        # Deliberately pause this historical recovery fixture after its first
        # terminal leaf response. Production defaults continue automatically.
        current = config.read_text()
        config.write_text(current.replace("task_continuation_limit = 1", "task_continuation_limit = 0"))
        try:
            with self.assertRaisesRegex(discovery.ContractError, "bounded implementation review incomplete"):
                self.start(config)
        finally:
            config.write_text(current)
        destination = self.round_dir()
        self.assertTrue((destination / "implementation_pending_00.json").is_file())
        self.assertFalse((destination / "implementation_review.json").exists())
        self.assertFalse((destination / "execution.json").exists())
        self.assertFalse((destination / "lab-adopt.json").exists())
        self.assert_counts(1, 0)
        return destination

    @staticmethod
    def atomic_length(task, sources, ordinal, reply):
        # The two-check scope is split once; one atomic child fails, while its
        # peer and all other scopes finish and retain their accepted receipts.
        if task["name"] == "inputs" or (task["name"] == "inputs_part_00" and ordinal == 0):
            reply["finish_reason"] = "length"

    def test_sign_error_is_vetoed_repaired_and_all_carried_findings_have_one_owner(self):
        def hook(task, sources, ordinal, reply):
            if (task["role"] == "algorithm_reviewer" and task["name"] == "derivation"
                    and REVERSED_SIGN in sources["code"]["content"]):
                reply["answer"]["checks"][0]["status"] = "defect"
                line_number, source_line = next((index, line) for index, line in
                                               enumerate(sources["code"]["content"].splitlines(), 1)
                                               if REVERSED_SIGN in line)
                reply["answer"]["findings"] = [{
                    "category": "correctness_risks",
                    "description": "derive.py reverses observed and baseline, changing the registered endpoint's sign.",
                    "source_file": "code", "source_excerpt": source_line, "source_line": line_number,
                }]
            if task["carried"]:
                line_number, source_line = next((index, line) for index, line in
                                               enumerate(sources["code"]["content"].splitlines(), 1)
                                               if implementation.SIGN_EXCERPT in line)
                for check in reply["answer"]["carried_finding_checks"]:
                    check.update(source_file="code", source_excerpt=source_line, source_line=line_number,
                                 justification="The current expression subtracts the registered baseline from the observation.")

        state = Endpoint(hook)
        with recovery.scripted_endpoint(state) as url, patch.dict(os.environ, self.env):
            destination = self.start(self.config(url))
        execution = discovery.read_json(destination / "execution.json")
        self.assertTrue(execution["tested"])
        self.assertEqual(execution["status"], "rejected")
        self.assertEqual(execution["verdict"]["result"]["metrics"]["gap"], -0.5)
        self.assertFalse(execution["verdict"]["confirmatory"])
        self.assert_counts(2, 1)
        self.assertEqual([row["revision"] for row in self.authors()], [0, 1])
        first = discovery.read_json(destination / "implementation_review_00.json")
        final = discovery.read_json(destination / "implementation_review_01.json")
        self.assertEqual(first["verdict"], "revise")
        self.assertEqual(final["verdict"], "aligned")
        self.assertEqual(final["carried_findings"], first["carried_findings"])
        self.assertEqual(final["carried_findings"][0]["id"], "F1")
        owner = {finding["id"]: finding["role"] for finding in final["carried_findings"]}
        seen = []
        for role, result in final["reviews"].items():
            for check in result["carried_finding_checks"]:
                self.assertEqual(role, owner[check["finding_id"]])
                self.assertEqual(check["status"], "resolved")
                seen.append(check["finding_id"])
        self.assertEqual(Counter(seen), Counter(owner.keys()))
        self.assertEqual(len(state.bounded.requests), 13)
        self.assertEqual(state.bounded.max_active, 3)
        self.assertEqual(state.errors + state.bounded.errors, [])
        old, new = execution["implementation_history"]
        self.assertNotEqual(old["reviewed_sources"]["code"], new["reviewed_sources"]["code"])
        proposal_root = self.project / ".lab/proposals"
        self.assertEqual((proposal_root / old["proposal"] / "experiment.toml").read_bytes(),
                         (proposal_root / new["proposal"] / "experiment.toml").read_bytes())

    def test_resume_inspects_without_calls_then_reuses_accepted_tasks_and_current_proposal(self):
        self.use_correct_initial_source()
        state = Endpoint(self.atomic_length)
        with recovery.scripted_endpoint(state) as url, patch.dict(os.environ, self.env):
            config = self.config(url)
            destination = self.pending_failure(config)
            record = discovery.read_json(destination / "round.json")
            self.assertEqual(record["implementation_review_policy"]["max_resumes"], 2)
            pending = destination / "implementation_pending_00.json"
            pending_bytes = pending.read_bytes()
            accepted = {path: path.read_bytes() for path in (destination / "calls").glob("*reviewer*.accepted.json")}
            self.assertEqual(len(accepted), 6)
            progress_paths = sorted((destination / "implementation_tasks_00").glob("progress-*.json"))
            progress = discovery.read_json(progress_paths[-1])
            self.assertFalse(progress["complete"])
            self.assertEqual(len(progress["failed_tasks"]), 1)
            self.assertEqual(len(progress["accepted_tasks"]), 6)
            before_calls, before_authors = state.calls(), self.authors()
            before_ledger = (self.project / ".lab/ledger.jsonl").read_bytes()
            inspection = discovery.resume_review(self.project, destination.name, config, execute=False, timeout=20)
            self.assertTrue(inspection["eligible"])
            self.assertFalse(inspection["executed"])
            self.assertEqual(inspection["resumes_remaining"], 2)
            cli = subprocess.run([
                sys.executable, str(ROOT / "discovery.py"), "resume-review",
                "--project", str(self.project), "--round", destination.name,
                "--config", str(config), "--timeout", "20"],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(cli.returncode, 0, cli.stdout + cli.stderr)
            self.assertEqual(json.loads(cli.stdout), inspection)
            self.assertEqual(state.calls(), before_calls)
            self.assertEqual(self.authors(), before_authors)
            self.assertEqual((self.project / ".lab/ledger.jsonl").read_bytes(), before_ledger)
            self.assertEqual(list(destination.glob("review-resume-*.started.json")), [])
            result = discovery.resume_review(self.project, destination.name, config, execute=True, timeout=20)
            self.assertTrue(result["executed"])
            self.assertTrue(result["tested"])
            self.assertEqual(result["status"], "rejected")
            self.assertEqual(self.authors(), before_authors)
            self.assertEqual(pending.read_bytes(), pending_bytes)
            for path, raw in accepted.items():
                self.assertEqual(path.read_bytes(), raw)
            self.assertEqual(state.calls(), before_calls + 2)  # One unfinished task and the postmortem.
            self.assertEqual(state.bounded.counts["implementation_reviewer_inputs_part_00"], 2)
            self.assertTrue(all(count == 1 for name, count in state.bounded.counts.items()
                                if name != "implementation_reviewer_inputs_part_00"))
            final_calls = state.calls()
            with self.assertRaisesRegex((ValueError, discovery.ContractError), "completed review|adoption|execution"):
                discovery.resume_review(self.project, destination.name, config, execute=True, timeout=20)
            self.assertEqual(state.calls(), final_calls)
        execution = discovery.read_json(destination / "execution.json")
        self.assertEqual(execution["verdict"]["result"]["metrics"]["gap"], -0.5)
        self.assertEqual(len(execution["implementation_history"]), 1)
        self.assert_counts(1, 1)
        self.assertEqual(len(list(destination.glob("review-resume-*.started.json"))), 1)
        self.assertTrue((destination / "review-resume-001.finished.json").is_file())
        self.assertEqual(state.errors + state.bounded.errors, [])

    def test_failed_resumes_consume_frozen_grants_without_reauthoring_or_numerical_attempt(self):
        self.use_correct_initial_source()

        def always_incomplete(task, sources, ordinal, reply):
            if task["name"] in ("inputs", "inputs_part_00"):
                reply["finish_reason"] = "length"

        state = Endpoint(always_incomplete)
        with recovery.scripted_endpoint(state) as url, patch.dict(os.environ, self.env):
            config = self.config(url)
            destination = self.pending_failure(config)
            accepted = {path: path.read_bytes() for path in (destination / "calls").glob("*reviewer*.accepted.json")}
            for used in (1, 2):
                before_calls = state.calls()
                with self.assertRaisesRegex(discovery.ContractError, "review continuation stopped"):
                    discovery.resume_review(self.project, destination.name, config, execute=True, timeout=20)
                self.assertEqual(state.calls(), before_calls + 1)
                self.assertEqual(len(list(destination.glob("review-resume-*.started.json"))), used)
                receipt = discovery.read_json(destination / f"review-resume-{used:03d}.finished.json")
                self.assertEqual(receipt["status"], "interrupted")
                self.assertIsNone(receipt["scientific_verdict"])
            before_calls = state.calls()
            with self.assertRaisesRegex(discovery.ContractError, "review-resume budget exhausted"):
                discovery.resume_review(self.project, destination.name, config, execute=True, timeout=20)
            self.assertEqual(state.calls(), before_calls)
            for path, raw in accepted.items():
                self.assertEqual(path.read_bytes(), raw)
        self.assertEqual([row["revision"] for row in self.authors()], [0])
        self.assert_counts(1, 0)
        self.assertFalse((destination / "lab-adopt.json").exists())
        self.assertFalse((destination / "execution.json").exists())
        self.assertEqual(state.errors + state.bounded.errors, [])


if __name__ == "__main__":
    unittest.main()
