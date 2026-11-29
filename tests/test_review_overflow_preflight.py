"""Recover honest partial reviews and reject incompatible resumes before HTTP.

The source and scientific answers are fixtures; the HTTP requests, recorded
contracts, splits, source evidence and cache reuse use the real implementation.
"""

import copy
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import discovery_review as bounded
import test_bounded_review as fixtures
import test_bounded_execution as execution


discovery = fixtures.discovery


class TestOperationalReviewAllowances(unittest.TestCase):
    def test_explicit_larger_review_allowances_are_accepted_without_changing_defaults(self):
        original = dict(bounded.DEFAULT_POLICY)
        policy = {**original, "max_tasks": 1024, "max_findings": 2048, "max_resumes": 8}
        self.assertEqual(bounded.validate_policy(policy), policy)
        self.assertEqual(bounded.DEFAULT_POLICY, original)
        self.assertEqual(original["max_resumes"], 2)

    def test_resource_allowances_reject_nonintegers_and_below_minimum_values(self):
        for key, minimum in (("max_tasks", 6), ("max_findings", 1), ("max_resumes", 0)):
            for value in (True, False, 8.0, "8", None, float("inf"), float("nan"), minimum - 1):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    bounded.validate_policy({**bounded.DEFAULT_POLICY, key: value})
            self.assertEqual(bounded.validate_policy({**bounded.DEFAULT_POLICY, key: minimum})[key], minimum)


class TestOverflowAndPreflight(unittest.TestCase):
    setUp = fixtures.TestBoundedReview.setUp
    client = fixtures.TestBoundedReview.client
    review = fixtures.TestBoundedReview.review

    def inspect(self, client):
        return bounded.inspect_checkpoints(client, self.proposal, self.spec, self.record)

    def snapshots(self):
        return {path.relative_to(self.round_dir).as_posix(): path.read_bytes()
                for path in self.round_dir.rglob("*") if path.is_file()}

    def test_atomic_overflow_preserves_all_findings_and_reaches_revision(self):
        def hook(task, sources, ordinal, reply):
            if "# corrected" in sources[task["sources"][0]]["content"]:
                return
            if task["role"] != "implementation_reviewer":
                return
            if task["name"] == "inputs":
                reply["finish_reason"] = "length"
            elif task["name"].startswith("inputs_part_"):
                reply["answer"]["checks"][0]["status"] = "defect"
                reply["answer"]["findings"] = [fixtures.blocker(
                    task, sources, f"Known concrete {task['name']} defect {index} affects the registered endpoint.")
                    for index in range(3)]
                reply["answer"]["more_findings"] = True
        state = fixtures.Endpoint(hook)
        with fixtures.recovery.scripted_endpoint(state) as url:
            client = self.client(url)
            first = self.review(client)
            self.assertEqual(first["verdict"], "revise")
            self.assertFalse(first["review_complete"])
            self.assertEqual(len(first["additional_findings_tasks"]), 2)
            self.assertEqual(len(first["carried_findings"]), 6)
            before = len(state.requests)
            self.assertEqual(self.review(client), first)
            self.assertEqual(len(state.requests), before)
            for name in ("derive.py", "verify.py"):
                with (self.proposal / name).open("a") as handle:
                    handle.write("# corrected\n")
            second = bounded.review(client, self.proposal, self.spec, self.record,
                                    revision=1, previous_reviews=[first])
        self.assertEqual(second["verdict"], "aligned")
        self.assertTrue(second["review_complete"])
        self.assertEqual(second["carried_findings"], first["carried_findings"])
        checked = [row for role in second["reviews"].values() for row in role["carried_finding_checks"]]
        self.assertEqual({row["finding_id"] for row in checked}, {row["id"] for row in first["carried_findings"]})
        self.assertTrue(all(row["status"] == "resolved" for row in checked))
        self.assertEqual(state.max_active, 3)
        self.assertEqual(state.errors, [])

    def test_no_approval_from_an_empty_overflow_disclosure(self):
        def hook(task, sources, ordinal, reply):
            if task["name"] == "inputs":
                reply["answer"]["more_findings"] = True
        state = fixtures.Endpoint(hook)
        with fixtures.recovery.scripted_endpoint(state) as url:
            with self.assertRaises(bounded.ReviewIncomplete):
                self.review(self.client(url))

    def test_read_only_inspection_rejects_late_mismatch_before_retrying_early_failure(self):
        def hook(task, sources, ordinal, reply):
            if task["name"].startswith("inputs"):
                reply["finish_reason"] = "length"
        state = fixtures.Endpoint(hook)
        with fixtures.recovery.scripted_endpoint(state) as url:
            client = self.client(url, task_continuation_limit=0)
            with self.assertRaises(bounded.ReviewIncomplete):
                self.review(client)
            receipt = self.round_dir / "calls/verification_reviewer_r00_inference.accepted.json"
            data = json.loads(receipt.read_text())
            data["context_sha256"] = "0" * 64
            receipt.write_text(json.dumps(data))
            before, before_calls = self.snapshots(), len(state.requests)
            with self.assertRaisesRegex(ValueError, "accepted task output/contract changed"):
                self.inspect(client)
            self.assertEqual(self.snapshots(), before)
            self.assertEqual(len(state.requests), before_calls)
            with self.assertRaisesRegex(bounded.ReviewIncomplete, "before inference"):
                self.review(client)
            self.assertEqual(self.snapshots(), before)
            self.assertEqual(len(state.requests), before_calls)

    def test_original_three_to_eight_instruction_and_schema_are_replayed_without_inference(self):
        original_call = discovery.ModelClient.structured_call
        for widen_schema in (False, True):
            with self.subTest(widen_schema=widen_schema):
                self.round_dir = self.root / ("schema" if widen_schema else "instruction")
                def edited_call(client, role, prompt, validator, **kwargs):
                    prompt = prompt.replace("Give at most three concrete blockers", "Give at most eight concrete blockers")
                    if widen_schema:
                        kwargs["schema"] = copy.deepcopy(kwargs["schema"])
                        kwargs["schema"]["properties"]["findings"]["maxItems"] = 8
                    return original_call(client, role, prompt, validator, **kwargs)
                state = fixtures.Endpoint()
                with fixtures.recovery.scripted_endpoint(state) as url:
                    client = self.client(url)
                    with patch.object(discovery.ModelClient, "structured_call", edited_call):
                        first = self.review(client)
                    before, calls = self.snapshots(), len(state.requests)
                    report = self.inspect(client)
                    self.assertTrue(report["compatible"])
                    self.assertEqual(len(report["accepted_tasks"]), 6)
                    self.assertEqual(len(report["replayed_original_allowance_tasks"]), 6)
                    self.assertEqual(self.snapshots(), before)
                    self.assertEqual(len(state.requests), calls)
                    self.assertEqual(self.review(client), first)
                    self.assertEqual(len(state.requests), calls)
                    for relative, raw in before.items():
                        self.assertEqual((self.round_dir / relative).read_bytes(), raw)

    def test_semantic_prompt_change_is_not_treated_as_an_allowance_edit(self):
        original_call = discovery.ModelClient.structured_call
        def altered_call(client, role, prompt, validator, **kwargs):
            prompt = prompt.replace("Do not invent measurements or test results.",
                                    "You may invent measurements or test results.")
            return original_call(client, role, prompt, validator, **kwargs)
        state = fixtures.Endpoint()
        with fixtures.recovery.scripted_endpoint(state) as url:
            client = self.client(url)
            with patch.object(discovery.ModelClient, "structured_call", altered_call):
                self.review(client)
            before, calls = self.snapshots(), len(state.requests)
            with self.assertRaisesRegex(ValueError, "different scientific contract"):
                self.inspect(client)
            self.assertEqual(self.snapshots(), before)
            self.assertEqual(len(state.requests), calls)

    def test_semantic_schema_change_is_detected_without_inference(self):
        original_call = discovery.ModelClient.structured_call
        def altered_call(client, role, prompt, validator, **kwargs):
            kwargs["schema"] = copy.deepcopy(kwargs["schema"])
            kwargs["schema"]["properties"]["checks"]["items"]["properties"]["status"]["enum"].append("waived")
            return original_call(client, role, prompt, validator, **kwargs)
        state = fixtures.Endpoint()
        with fixtures.recovery.scripted_endpoint(state) as url:
            client = self.client(url)
            with patch.object(discovery.ModelClient, "structured_call", altered_call):
                self.review(client)
            before, calls = self.snapshots(), len(state.requests)
            with self.assertRaisesRegex(ValueError, "beyond its finding allowance"):
                self.inspect(client)
            self.assertEqual(self.snapshots(), before)
            self.assertEqual(len(state.requests), calls)


class TestOverflowExecution(unittest.TestCase):
    setUp = execution.TestBoundedExecution.setUp
    round_dir = execution.TestBoundedExecution.round_dir
    ledger = execution.TestBoundedExecution.ledger
    assert_counts = execution.TestBoundedExecution.assert_counts
    config = execution.TestBoundedExecution.config
    start = execution.TestBoundedExecution.start
    authors = execution.TestBoundedExecution.authors

    def test_honest_overflow_gets_rewritten_and_negative_numeric_result_is_retained(self):
        def hook(task, sources, ordinal, reply):
            if task["role"] != "algorithm_reviewer" or execution.REVERSED_SIGN not in sources[task["sources"][0]]["content"]:
                return
            if task["name"] == "derivation":
                reply["finish_reason"] = "length"
            elif task["name"] == "derivation_part_00":
                line_number, source_line = next((index, line) for index, line in
                    enumerate(sources["code"]["content"].splitlines(), 1) if execution.REVERSED_SIGN in line)
                reply["answer"]["checks"][0]["status"] = "defect"
                reply["answer"]["findings"] = [{
                    "category": "correctness_risks", "source_file": "code",
                    "source_excerpt": source_line, "source_line": line_number,
                    "description": "derive.py reverses the endpoint subtraction and changes the sign of the registered result."}]
                reply["answer"]["more_findings"] = True
        state = execution.Endpoint(hook)
        with execution.recovery.scripted_endpoint(state) as url, patch.dict(os.environ, self.env):
            destination = self.start(self.config(url))
        first = discovery.read_json(destination / "implementation_review_00.json")
        final = discovery.read_json(destination / "implementation_review_01.json")
        result = discovery.read_json(destination / "execution.json")
        self.assertEqual(first["verdict"], "revise")
        self.assertFalse(first["review_complete"])
        self.assertEqual(final["verdict"], "aligned")
        self.assertTrue(final["review_complete"])
        self.assertEqual(final["carried_findings"], first["carried_findings"])
        self.assertTrue(result["tested"])
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(result["verdict"]["result"]["metrics"]["gap"], -0.5)
        self.assert_counts(2, 1)
        self.assertEqual([row["revision"] for row in self.authors()], [0, 1])
        self.assertEqual(state.errors + state.bounded.errors, [])


if __name__ == "__main__":
    unittest.main()
