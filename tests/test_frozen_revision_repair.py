"""Frozen scientific design fields are explicit and a bad citation-like edit is repairable.

Q5 fixture responses are synthetic. These tests enforce that a reviser cannot
change a falsifier, even if an earlier model response tries to do so.
"""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import test_scalable_planning as q5
import test_design_revision as design
from discovery_planning import DRAFT_AMENDMENT_POLICY, single_protocol_schema


discovery = q5.discovery
CONTROLS = q5.CONTROLS


class TestFrozenRevisionRepair(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.proposal = q5.modern.numerical_proposal()
        self.original = self.proposal["hypotheses"][0]
        self.initial = q5.recovery.adjudicated()
        self.initial["candidates"][0].update(
            decision="revise", missing_controls=CONTROLS)
        self.initial.update(next_experiment=None,
            stop_reason="Concrete, feasible protocol definitions remain.")
        self.outputs = {
            "proposer": self.proposal,
            "skeptic": q5.fixtures.audit(),
            "measurement_auditor": q5.fixtures.audit(),
        }
        self.controls = [
            {"id": f"C{index + 1}", "text": text}
            for index, text in enumerate(CONTROLS)
        ]
        self.context = "Frozen synthetic Q5 protocol, no biological data."
        self.config = {
            **q5.client_config(), "decision_strategy": "obligations",
            "max_design_revisions": 1, "max_runtime_seconds": None,
        }

    def bad_answer(self):
        answer = design.revised(self.proposal, CONTROLS)
        answer["hypotheses"][0]["falsifier"] = (
            "A softer falsifier that would permit a more favorable result.")
        return answer

    def repair(self):
        return {"repairs": {
            "/hypotheses/0/falsifier": self.original["falsifier"]}}

    def run_revision(self, client):
        return discovery.revise_design(
            client, self.root / "round", self.config, self.context,
            self.outputs, self.proposal["hypotheses"], self.initial,
            {"FNG-001"})

    def test_scientific_field_violation_is_leaf_scoped(self):
        bad = self.bad_answer()
        with self.assertRaises(discovery.ProtectedDesignFieldError) as caught:
            discovery.validate_design_revision(
                bad, self.original, {"FNG-001"}, self.controls,
                draft=True, runtime_limit=None, mutable_availability=True)
        self.assertEqual(
            [issue["path"] for issue in caught.exception.issues],
            ["/hypotheses/0/falsifier"])
        self.assertIn(self.original["falsifier"],
                      caught.exception.issues[0]["message"])

    def test_new_reviser_gets_exact_locked_schema_and_repairs_only_falsifier(self):
        trace = q5.Trace(defaults={"protocol_reviser_01": self.bad_answer()},
            scripts={"protocol_reviser_01__repair_000000_000001":
                     [self.repair()]})
        client = discovery.ModelClient(self.config, self.root / "round/calls")
        with trace.installed():
            hypotheses, adjudication, revisions, blocks = self.run_revision(client)
        self.assertEqual(blocks, [])
        self.assertEqual(hypotheses[0]["falsifier"], self.original["falsifier"])
        self.assertEqual(hypotheses[0]["prediction"], self.original["prediction"])
        self.assertEqual(hypotheses[0]["decision"], self.original["decision"])
        self.assertEqual(adjudication["next_experiment"], "H1")
        self.assertEqual(len(revisions), 1)
        self.assertEqual(trace.counts["protocol_reviser_01"], 1)
        self.assertEqual(trace.counts["protocol_reviser_01__repair_000000_000001"], 1)
        self.assertEqual(trace.counts["protocol_reviser_02"], 0)
        role, body = next((role, body) for role, body in trace.requests
                          if role == "protocol_reviser_01")
        schema = q5.response_schema(body)
        fields = schema["properties"]["hypotheses"]["items"]["properties"]
        for name in ("id", "statement", "prediction", "falsifier", "nearest_prior_ids"):
            self.assertEqual(fields[name]["enum"], [self.original[name]])
        self.assertNotIn("enum", fields["null_model"])
        prompt = body["messages"][1]["content"][0]["text"]
        self.assertIn("# Machine-enforced design edit boundary", prompt)
        self.assertIn(self.original["falsifier"], prompt)
        self.assertEqual(discovery.read_json(
            self.root / "round/protocol_reviser_01.json")["hypotheses"][0]["falsifier"],
            self.original["falsifier"])

    def test_old_v2_checkpoint_keeps_original_contract_and_resumes_field_only(self):
        """A PR9-failing response can resume without changing its prompt hashes."""
        trace = q5.Trace(defaults={"protocol_reviser_01": self.bad_answer()},
            scripts={"protocol_reviser_01__repair_000000_000001":
                     [self.repair()]})
        dest = self.root / "round"
        client = discovery.ModelClient(self.config, dest / "calls")
        evidence = {
            "nominated_hypothesis": self.original,
            "all_hypotheses": self.proposal["hypotheses"],
            "adjudication": self.initial,
            "original_role_outputs": self.outputs,
            "original_adjudication": self.initial,
            "carried_controls": self.controls,
            "prior_design_revisions": [],
            "fatal_risk_ids": [
                f"{role}:{i}" for role in ("skeptic", "measurement_auditor")
                for i, _ in enumerate(self.outputs[role].get("fatal_risks", []))
            ],
        }
        legacy_prompt = DRAFT_AMENDMENT_POLICY + (
            "\nReturn the full amended hypothesis, change_summary, "
            "and exactly one control_responses row for each carried control. "
            "Use an empty hypotheses array with abstain_reason if the question "
            "cannot be made executable with these observations.")
        prompt = (self.context + "\n# Design revision evidence\n"
                  + discovery.canonical(evidence) + "\n# Your task\n"
                  + legacy_prompt)
        schema = single_protocol_schema(discovery.role_schema(
            "protocol_reviser", source_ids={"FNG-001"},
            controls=self.controls, target=self.original, runtime_limit=None))

        def validate(value):
            return discovery.validate_design_revision(
                value, self.original, {"FNG-001"}, self.controls,
                draft=True, runtime_limit=None, mutable_availability=True)

        with trace.installed():
            with self.assertRaises(discovery.ProtectedDesignFieldError):
                client.structured_call("protocol_reviser_01", prompt, validate,
                                       schema=schema)
            request_path = dest / "calls/protocol_reviser_01.request.json"
            response_path = dest / "calls/protocol_reviser_01.response.json"
            request_before, response_before = (
                request_path.read_bytes(), response_path.read_bytes())
            hypotheses, review, revisions, blocks = self.run_revision(client)
            # Replaying a fully accepted revision never repeats inference.
            count = dict(trace.counts)
            again = self.run_revision(client)
        self.assertEqual(dict(trace.counts), count)
        self.assertEqual(again[0], hypotheses)
        self.assertEqual(blocks, [])
        self.assertEqual(hypotheses[0]["falsifier"], self.original["falsifier"])
        self.assertEqual(review["next_experiment"], "H1")
        self.assertEqual(request_path.read_bytes(), request_before)
        self.assertEqual(response_path.read_bytes(), response_before)
        self.assertEqual(trace.counts["protocol_reviser_01"], 1)
        self.assertEqual(trace.counts["protocol_reviser_01__repair_000000_000001"], 1)
        first = q5.response_schema(next(body for role, body in trace.requests
                                        if role == "protocol_reviser_01"))
        self.assertNotIn(
            "enum", first["properties"]["hypotheses"]["items"]["properties"]["falsifier"])


if __name__ == "__main__":
    unittest.main()
