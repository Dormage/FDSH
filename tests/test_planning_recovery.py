"""Completed planning length failures become small durable jobs, not lost rounds."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest

from test_discovery_recovery import discovery, fixtures, proposed
from discovery_planning import (CLAIM_FIELDS, METHOD_FIELDS, PlanningIncomplete,
                                adjudicate, minimal_text_schema, propose_one, single_protocol_prompt,
                                single_protocol_schema)


class ScriptedClient(discovery.ModelClient):
    """Keep real request/response validation and persistence, replace only HTTP."""

    def __init__(self, directory, answers):
        super().__init__({"base_url": "http://127.0.0.1:9/v1", "name": "planning-fixture",
                          "temperature": 0.2, "max_parallel": 3, "max_tokens": 65536,
                          "reasoning_effort": "high", "stream": False,
                          "image_derived_graphs": False, "schema_retries": 0}, directory)
        self.answers = answers
        self.seen = Counter()
        self.requests = []
        self.active = 0
        self.maximum_active = 0
        self.lock = threading.Lock()

    def transport(self, request, name):
        role = name.split("-attempt-")[0]
        with self.lock:
            self.seen[role] += 1
            self.requests.append((role, json.loads(request.data)))
            self.active += 1
            self.maximum_active = max(self.maximum_active, self.active)
        try:
            time.sleep(0.01)
            value = self.answers[role]
            if isinstance(value, Exception):
                raise value
            if callable(value):
                value = value(json.loads(request.data))
            if value == "length":
                result = {"choices": [{"finish_reason": "length", "message": {
                    "content": "", "reasoning_content": "Recorded unfinished deliberation."}}],
                    "usage": {"completion_tokens": 65536,
                              "completion_tokens_details": {"reasoning_tokens": 65536}}}
            else:
                result = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(value)}}]}
            return json.dumps(result).encode()
        finally:
            with self.lock:
                self.active -= 1


class TestPlanningRecovery(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.proposal = proposed()
        self.hypothesis = self.proposal["hypotheses"][0]
        self.schema = discovery.profiled_proposer_schema({"FNG-001"})
        self.validate = lambda value: discovery.validate_profiled_hypotheses(value, {"FNG-001"})

    def proposal_parts(self):
        keys = set(self.hypothesis)
        claim = {key: self.hypothesis[key] for key in CLAIM_FIELDS if key in keys}
        method = {key: self.hypothesis[key] for key in METHOD_FIELDS if key in keys}
        other = {key: value for key, value in self.hypothesis.items()
                 if key not in CLAIM_FIELDS and key not in METHOD_FIELDS}
        return {"proposer": "length", "proposer_claim": {"hypotheses": [claim], "abstain_reason": ""},
                "proposer_method": method, "proposer_controls": other}

    def propose(self, client, context="Frozen dataset, question and environment."):
        return propose_one(client, context, discovery.PROPOSER, self.schema, self.validate)

    def test_new_proposal_requests_one_protocol_and_retains_reasoning(self):
        client = ScriptedClient(self.directory / "calls", {"proposer": self.proposal})
        self.assertEqual(self.propose(client), self.proposal)
        self.assertEqual(client.seen, {"proposer": 1})
        body = client.requests[0][1]
        self.assertEqual(body["reasoning_effort"], "high")
        self.assertEqual(body["max_tokens"], 65536)
        prompt = body["messages"][1]["content"][0]["text"]
        self.assertIn("at most ONE", prompt)
        self.assertNotIn("three complete competing protocols", prompt.split("Planning sufficiency")[0])
        self.assertNotIn("never promise a full-day", prompt)
        self.assertNotIn("1 through 7200", prompt)
        self.assertEqual(single_protocol_schema(self.schema)["properties"]["hypotheses"]["maxItems"], 1)
        self.assertEqual(self.schema["properties"]["hypotheses"]["maxItems"], 3)

    def test_zero_content_length_splits_then_resumes_without_repeating_any_call(self):
        client = ScriptedClient(self.directory / "calls", self.proposal_parts())
        result = self.propose(client)
        self.assertEqual(result, self.proposal)
        self.assertEqual(client.seen, {"proposer": 1, "proposer_claim": 1,
                                      "proposer_method": 1, "proposer_controls": 1})
        receipt = json.loads((self.directory / "planning_tasks/proposer.recovery.json").read_text())
        self.assertEqual(receipt["trigger"]["content_characters"], 0)
        self.assertEqual(receipt["trigger"]["usage"]["completion_tokens"], 65536)
        self.assertEqual(self.propose(client), result)
        self.assertEqual(sum(client.seen.values()), 4)
        for role, body in client.requests:
            self.assertEqual(body["reasoning_effort"], "high")
            self.assertEqual(body["max_tokens"], 65536)
        method = next(body for role, body in client.requests if role == "proposer_method")
        self.assertIn(self.hypothesis["falsifier"], method["messages"][1]["content"][0]["text"])

    def test_short_correct_unit_survives_complete_model_call_without_padding(self):
        proposal = deepcopy(self.proposal)
        proposal["hypotheses"][0]["unit_of_analysis"] = "Colony"
        client = ScriptedClient(self.directory / "calls", {"proposer": proposal})
        result = propose_one(client, "Frozen context.", discovery.PROPOSER, self.schema,
                             lambda value: discovery.validate_profiled_hypotheses(value, {"FNG-001"}, min_text=1))
        self.assertEqual(result["hypotheses"][0]["unit_of_analysis"], "Colony")
        self.assertEqual(client.seen, {"proposer": 1})
        changed = deepcopy(result)
        changed["hypotheses"][0]["unit_of_analysis"] = "   "
        errors = discovery.contract_issues(changed, single_protocol_schema(self.schema))
        self.assertTrue(any(row["path"].endswith("/unit_of_analysis") for row in errors))

    def test_executable_fields_are_required_before_any_authoring_stage(self):
        hypothesis = single_protocol_schema(self.schema)["properties"]["hypotheses"]["items"]
        for field in ("purpose", "data_scope", "algorithm_outline", "computational_budget",
                      "execution_parameters", "decision"):
            self.assertIn(field, hypothesis["required"])
        incomplete = deepcopy(self.proposal)
        incomplete["hypotheses"][0].pop("decision")
        client = ScriptedClient(self.directory / "calls", {"proposer": incomplete})
        with self.assertRaises(discovery.ContractError):
            self.propose(client)
        self.assertFalse((self.directory / "calls/proposer.accepted.json").exists())

    def test_minimal_text_schema_preserves_ids_counts_and_input_enums(self):
        value = {"minLength": 20, "enum": ["fixed-id"], "items": {"minLength": 10},
                 "minItems": 3, "x-empty-reason": ["hypotheses", "abstain_reason", 10]}
        result = minimal_text_schema(value)
        self.assertEqual(result["minLength"], 1)
        self.assertEqual(result["items"]["minLength"], 1)
        self.assertEqual(result["minItems"], 3)
        self.assertEqual(result["enum"], ["fixed-id"])
        self.assertEqual(value["minLength"], 20)

    def test_an_already_recorded_length_failure_is_split_without_a_second_full_call(self):
        client = ScriptedClient(self.directory / "calls", self.proposal_parts())
        prompt = "Frozen dataset, question and environment.\n# Your task\n" + single_protocol_prompt(discovery.PROPOSER)
        with self.assertRaises(discovery.IncompleteResponseError):
            client.structured_call("proposer", prompt, self.validate, schema=single_protocol_schema(self.schema))
        self.assertEqual(self.propose(client), self.proposal)
        self.assertEqual(client.seen["proposer"], 1)

    def test_completed_failure_from_different_context_cannot_authorize_decomposition(self):
        client = ScriptedClient(self.directory / "calls", self.proposal_parts())
        prompt = "Different question.\n# Your task\n" + single_protocol_prompt(discovery.PROPOSER)
        with self.assertRaises(discovery.IncompleteResponseError):
            client.structured_call("proposer", prompt, self.validate, schema=single_protocol_schema(self.schema))
        with self.assertRaisesRegex(discovery.ContractError, "different context"):
            self.propose(client)
        self.assertEqual(client.seen, {"proposer": 1})

    def test_interrupted_proposer_schema_repair_fills_only_missing_decision(self):
        partial = deepcopy(self.proposal)
        decision = partial["hypotheses"][0].pop("decision")
        client = ScriptedClient(self.directory / "calls", {
            "proposer": None, "proposer__repair_000000_000001": {
                "repairs": {"/hypotheses/0/decision": decision}}})
        client.config["schema_retries"] = 1
        client.answers["proposer"] = lambda request: deepcopy(partial) if client.seen["proposer"] == 1 else "length"
        prompt = "Frozen dataset, question and environment.\n# Your task\n" + single_protocol_prompt(discovery.PROPOSER)
        with self.assertRaises(discovery.IncompleteResponseError):
            client.structured_call("proposer", prompt, self.validate, schema=single_protocol_schema(self.schema))
        before = {name: (self.directory / "calls" / name).read_bytes() for name in (
            "proposer.request.json", "proposer.response.json", "proposer-attempt-002.request.json",
            "proposer-attempt-002.response.json")}
        self.assertEqual(self.propose(client), self.proposal)
        self.assertEqual(client.seen, {"proposer": 2, "proposer__repair_000000_000001": 1})
        self.assertFalse((self.directory / "planning_tasks/proposer.plan.json").exists())
        for name, raw in before.items():
            self.assertEqual((self.directory / "calls" / name).read_bytes(), raw)
        self.assertEqual(self.propose(client), self.proposal)
        self.assertEqual(sum(client.seen.values()), 3)

    def test_timeout_does_not_start_recovery_and_cannot_be_automatically_replayed(self):
        client = ScriptedClient(self.directory / "calls", {"proposer": TimeoutError("still computing")})
        with self.assertRaises(discovery.ContractError):
            self.propose(client)
        self.assertFalse((self.directory / "planning_tasks/proposer.recovery.json").exists())
        with self.assertRaisesRegex(PlanningIncomplete, "no automatic replay"):
            self.propose(client)
        self.assertEqual(client.seen, {"proposer": 1})

    def test_recovery_rejects_changed_transcript_before_any_new_call(self):
        client = ScriptedClient(self.directory / "calls", self.proposal_parts())
        self.propose(client)
        path = self.directory / "calls/proposer.response.json"
        path.write_text(path.read_text() + " ")
        with self.assertRaisesRegex(PlanningIncomplete, "trigger transcript changed"):
            self.propose(client)
        self.assertEqual(sum(client.seen.values()), 4)

    def test_claim_can_abstain_without_spending_method_and_control_calls(self):
        client = ScriptedClient(self.directory / "calls", {
            "proposer": "length", "proposer_claim": {"hypotheses": [],
                "abstain_reason": "The needed temporal observations have not been measured."}})
        result = self.propose(client)
        self.assertEqual(result["hypotheses"], [])
        self.assertEqual(client.seen, {"proposer": 1, "proposer_claim": 1})

    def test_split_parts_cannot_replace_claim_or_weaken_the_falsifier(self):
        answers = self.proposal_parts()
        answers["proposer_method"]["falsifier"] = "Now the experiment is allowed to succeed regardless of its result."
        client = ScriptedClient(self.directory / "calls", answers)
        with self.assertRaises(discovery.ContractError):
            self.propose(client)
        self.assertEqual(client.seen.get("proposer_controls", 0), 0)
        self.assertFalse((self.directory / "planning_tasks/proposer.merged.json").exists())

    def test_adjudication_length_splits_risks_preserves_ids_and_reuses_results(self):
        outputs = {"proposer": self.proposal, "skeptic": fixtures.audit(),
                   "measurement_auditor": fixtures.audit()}
        outputs["skeptic"]["fatal_risks"] = ["Concrete synthetic risk " + str(index) for index in range(7)]
        answers = {"adjudicator": "length", "adjudicator_decision_h1": {
            "hypothesis_id": "H1", "decision": "advance", "reasons": ["The registered numerical comparison is executable."],
            "missing_controls": []}}
        for start in range(0, 7, 3):
            answers[f"adjudicator_risks_h1_{start:03d}"] = {"risk_responses": [
                {"risk_id": f"skeptic:{index}", "handling": "tested_directly",
                 "explanation": "The declared synthetic correctness case directly tests this numerical issue."}
                for index in range(start, min(start + 3, 7))]}
        client = ScriptedClient(self.directory / "calls", answers)
        schema = discovery.role_schema("adjudicator", hypotheses=self.proposal["hypotheses"])
        validate = lambda value: discovery.validate_adjudication(value, self.proposal["hypotheses"])
        run = lambda: adjudicate(client, "Frozen context.", discovery.ADJUDICATOR, outputs,
                                 self.proposal["hypotheses"], schema, validate)
        result = run()
        self.assertEqual(result["next_experiment"], "H1")
        self.assertEqual([row["risk_id"] for row in result["candidates"][0]["risk_responses"]],
                         [f"skeptic:{index}" for index in range(7)])
        self.assertLessEqual(client.maximum_active, 3)
        count = sum(client.seen.values())
        self.assertEqual(run(), result)
        self.assertEqual(sum(client.seen.values()), count)

    def test_split_adjudicator_preserves_missing_data_for_shared_execution_gate(self):
        outputs = {"proposer": self.proposal, "skeptic": fixtures.audit(),
                   "measurement_auditor": fixtures.audit()}
        outputs["skeptic"]["fatal_risks"] = ["There are no actual time series."]
        answers = {"adjudicator": "length", "adjudicator_risks_h1_000": {"risk_responses": [{
            "risk_id": "skeptic:0", "handling": "requires_new_data",
            "explanation": "This causal growth claim requires temporal observations absent from this dataset."}]},
            "adjudicator_decision_h1": {"hypothesis_id": "H1", "decision": "advance",
                                       "reasons": ["Advance despite the recorded missing data."], "missing_controls": []}}
        client = ScriptedClient(self.directory / "calls", answers)
        run = lambda: adjudicate(client, "Frozen context.", discovery.ADJUDICATOR, outputs,
            self.proposal["hypotheses"], discovery.role_schema("adjudicator", hypotheses=self.proposal["hypotheses"]),
            lambda value: discovery.validate_adjudication(value, self.proposal["hypotheses"]))
        result = run()
        candidate = result["candidates"][0]
        self.assertEqual(candidate["decision"], "advance")  # Keep the recorded judgment, including its inconsistency.
        self.assertEqual(candidate["risk_responses"][0]["handling"], "requires_new_data")
        self.assertTrue((self.directory / "planning_tasks/adjudicator.merged.json").exists())
        count = sum(client.seen.values())
        self.assertEqual(run(), result)
        self.assertEqual(sum(client.seen.values()), count)


if __name__ == "__main__":
    unittest.main()
