"""PR6 review checkpoints survive citation-validation improvements.

The old path is emulated with its exact-substring validator and without the new
evidence callback. HTTP, DSH authoring, the lab ledger and numeric verification
remain real fixture operations. No private model or fungal result is implied.
"""

from contextlib import contextmanager
import hashlib
import json
import os
import unittest
from unittest.mock import patch

import discovery_review as bounded
import test_bounded_execution as execution
import test_bounded_review as review_fixtures


discovery = execution.discovery
LEGACY_FORMAT = "fdsh-bounded-review-v1"
FAILED_ROLE = "verification_reviewer_r00_inference"
FAILED_ENDPOINT_NAME = "verification_reviewer_inference"
GAP_LINE = "gap = float((observed - baseline) / len(rows))"

# Recorded once from the actual PR6 implementation at commit 6253b6c, using
# TestBoundedReview's fixed source/spec fixtures. Runtime tests do not need Git.
PR6_PROMPT_HASHES = {
    "algorithm_reviewer_derivation": "c5defb180f433d861507a2b6056639c4f5136f6e7165e1308b30327789b946ad",
    "algorithm_reviewer_reference": "63dfc40712ba33c5eef83ca33ece109f1b3b9f4411632de8455877d8b5e49ce3",
    "implementation_reviewer_decision": "e9b73c1b4c2811a55c35e760b46d38ba1b40481b107b0fe0593d59fb1d77694c",
    "implementation_reviewer_inputs": "4fcd6375bd140e985b9c0f7889f507d04127ccc2c781c32a6ed19d108076e310",
    "verification_reviewer_independence": "c73eb70937f466ea11a88bcb8b8362a08a63b02ac4ad66df629fa81db146dbf5",
    "verification_reviewer_inference": "e48fb275357b8be243114b83ea1a6758e38414185254025b0b77423bc54628e9",
}


@contextmanager
def old_exact_validation():
    """Leave the same saved semantic failure PR6 would leave, without repair."""
    structured_call = discovery.ModelClient.structured_call

    def legacy_call(client, role, prompt, validator, *args, **kwargs):
        if "# Assigned work\n" not in prompt:
            return structured_call(client, role, prompt, validator, *args, **kwargs)
        kwargs.pop("evidence_validator", None)
        task = review_fixtures.section(prompt, "# Assigned work\n")
        sources = review_fixtures.section(prompt, "# Complete named sources\n")
        spec = review_fixtures.section(prompt, "# Frozen evidence\n")["spec"]

        def old_validator(output):
            available = {key: sources[key]["content"] for key in task["sources"]}
            available["spec"] = bounded.canonical(spec)
            for item in output["checks"] + output["findings"] + output["carried_finding_checks"]:
                if item["source_file"] not in available or item["source_excerpt"] not in available[item["source_file"]]:
                    raise ValueError("bounded review evidence must be an exact excerpt of a supplied source")
            return validator(output)

        return structured_call(client, role, prompt, old_validator, *args, **kwargs)

    with patch.object(bounded, "REVIEW_FORMAT", LEGACY_FORMAT), patch.object(
            discovery.ModelClient, "structured_call", legacy_call):
        yield


class TestLegacyPromptIdentity(unittest.TestCase):
    setUp = review_fixtures.TestBoundedReview.setUp
    client = review_fixtures.TestBoundedReview.client

    def test_v1_prompt_and_schema_bytes_match_the_published_pr6_contract(self):
        state = review_fixtures.Endpoint()
        with review_fixtures.recovery.scripted_endpoint(state) as url, patch.object(
                bounded, "REVIEW_FORMAT", LEGACY_FORMAT):
            result = bounded.review(self.client(url), self.proposal, self.spec, self.record)
        self.assertEqual(result["verdict"], "aligned")
        self.assertEqual({row["name"]: hashlib.sha256(row["prompt"].encode()).hexdigest()
                          for row in state.requests}, PR6_PROMPT_HASHES)
        plan = discovery.read_json(self.round_dir / "implementation_tasks_00/plan.json")
        self.assertEqual(plan["format"], LEGACY_FORMAT)
        self.assertEqual(state.errors, [])


class TestQuoteResume(unittest.TestCase):
    setUp = execution.TestBoundedExecution.setUp
    round_dir = execution.TestBoundedExecution.round_dir
    ledger = execution.TestBoundedExecution.ledger
    assert_counts = execution.TestBoundedExecution.assert_counts
    config = execution.TestBoundedExecution.config
    start = execution.TestBoundedExecution.start
    use_correct_initial_source = execution.TestBoundedExecution.use_correct_initial_source
    authors = execution.TestBoundedExecution.authors
    pending_failure = execution.TestBoundedExecution.pending_failure

    def run_migration(self, *, formatting_only):
        self.use_correct_initial_source()

        def quote_drift(task, sources, ordinal, reply):
            for group in ("checks", "findings", "carried_finding_checks"):
                for item in reply["answer"][group]:
                    item.pop("source_line", None)
            # A failure in the second wave leaves five fully accepted peers.
            if task["role"] != "verification_reviewer" or task["name"] != "inference":
                return
            line = next(line for line in sources["verifier"]["content"].splitlines() if GAP_LINE in line)
            excerpt = line
            if ordinal == 0:
                excerpt = ("    " + line + "  " if formatting_only else line.replace(
                    "observed - baseline", "observed + baseline"))
            reply["answer"]["checks"][0].update(source_file="verifier", source_excerpt=excerpt)

        state = execution.Endpoint(quote_drift)
        with execution.recovery.scripted_endpoint(state) as url, patch.dict(os.environ, self.env):
            config = self.config(url)
            with old_exact_validation():
                destination = self.pending_failure(config)
            plan_path = destination / "implementation_tasks_00/plan.json"
            self.assertEqual(discovery.read_json(plan_path)["format"], LEGACY_FORMAT)
            accepted = list((destination / "calls").glob("*reviewer*.accepted.json"))
            self.assertEqual(len(accepted), 5)
            self.assertFalse((destination / "calls" / (FAILED_ROLE + ".accepted.json")).exists())
            self.assertEqual(len(state.bounded.requests), 6)
            before = {path: path.read_bytes() for path in (destination / "calls").glob("*reviewer*.json")}
            before.update({path: path.read_bytes() for path in (destination / "implementation_tasks_00").glob("*.json")})
            pending_path = destination / "implementation_pending_00.json"
            before[pending_path] = pending_path.read_bytes()
            initial_failed = discovery.read_json(destination / "calls" / (FAILED_ROLE + ".response.json"))
            initial_answer = json.loads(initial_failed["response"]["choices"][0]["message"]["content"])
            before_authors = self.authors()
            before_review_calls, before_calls = len(state.bounded.requests), state.calls()
            before_ledger = (self.project / ".lab/ledger.jsonl").read_bytes()

            if not formatting_only:
                # This operational setting enables one citation-only repair;
                # the old semantic failure consumed no schema-repair attempt.
                config.write_text(config.read_text().replace("schema_retries = 0", "schema_retries = 1"))
            inspection = discovery.resume_review(self.project, destination.name, config, execute=False, timeout=20)
            self.assertTrue(inspection["eligible"])
            self.assertEqual(state.calls(), before_calls)
            self.assertEqual(self.authors(), before_authors)
            self.assertEqual((self.project / ".lab/ledger.jsonl").read_bytes(), before_ledger)
            self.assertEqual(list(destination.glob("review-resume-*.started.json")), [])

            result = discovery.resume_review(self.project, destination.name, config, execute=True, timeout=20)
            self.assertTrue(result["executed"])
            self.assertTrue(result["tested"])
            self.assertEqual(result["status"], "rejected")
            self.assertEqual(self.authors(), before_authors)
            for path, raw in before.items():
                self.assertEqual(path.read_bytes(), raw, str(path))
            added_reviews = 0 if formatting_only else 1
            self.assertEqual(len(state.bounded.requests), before_review_calls + added_reviews)
            self.assertEqual(state.calls(), before_calls + added_reviews + 1)  # Postmortem.
            self.assertEqual(state.bounded.counts[FAILED_ENDPOINT_NAME], 1 + added_reviews)
            self.assertTrue(all(count == 1 for name, count in state.bounded.counts.items()
                                if name != FAILED_ENDPOINT_NAME))
            accepted_receipt = discovery.read_json(destination / "calls" / (FAILED_ROLE + ".accepted.json"))
            accepted_request = destination / "calls" / accepted_receipt["request"]
            accepted_response = accepted_request.with_name(accepted_request.name.replace(".request.json", ".response.json"))
            final_answer = json.loads(discovery.read_json(accepted_response)["response"]["choices"][0]["message"]["content"])
            if formatting_only:
                self.assertEqual(final_answer, initial_answer)
                self.assertEqual(accepted_request.name, FAILED_ROLE + ".request.json")
            else:
                self.assertEqual(discovery.read_json(accepted_request)["kind"], "schema_repair")
                repaired = json.loads(json.dumps(final_answer))
                repaired["checks"][0]["source_excerpt"] = initial_answer["checks"][0]["source_excerpt"]
                self.assertEqual(repaired, initial_answer)
                repair_prompt = state.bounded.requests[-1]["prompt"]
                self.assertIn("source_excerpt", repair_prompt)
            self.assertEqual(len(list(destination.glob("review-resume-*.started.json"))), 1)
            self.assertTrue((destination / "review-resume-001.finished.json").is_file())
        outcome = discovery.read_json(destination / "execution.json")
        self.assertEqual(outcome["verdict"]["result"]["metrics"]["gap"], -0.5)
        self.assertFalse(outcome["verdict"]["confirmatory"])
        self.assert_counts(1, 1)
        self.assertEqual(state.errors + state.bounded.errors, [])

    def test_legacy_formatting_drift_is_grounded_without_repeating_any_review_inference(self):
        self.run_migration(formatting_only=True)

    def test_legacy_changed_operator_gets_only_one_citation_repair_and_preserves_peer_receipts(self):
        self.run_migration(formatting_only=False)


if __name__ == "__main__":
    unittest.main()
