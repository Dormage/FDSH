"""Typed blockers route to design repair instead of inventing missing data."""

import contextlib
import io
import os
import unittest
from unittest.mock import patch

import test_scalable_planning as scalable


discovery = scalable.discovery


class TestObligationRevision(unittest.TestCase):
    setUp = scalable.TestScalablePlanning.setUp
    config = scalable.TestScalablePlanning.config
    round = scalable.TestScalablePlanning.round
    defaults = scalable.TestScalablePlanning.defaults

    def test_typed_null_defect_is_amended_then_executes_the_negative_comparison(self):
        proposal = scalable.modern.numerical_proposal()
        proposal["hypotheses"][0]["null_model"] = "Select the maximum over candidate baselines."
        revised = scalable.design.revised(proposal, ["Register the paired permutation null."])
        revised["hypotheses"][0]["null_model"] = "Use the prespecified paired baseline without candidate selection."

        def judge(role, body, schema):
            identifier = schema["properties"]["obligation_id"]["enum"][0]
            defect = role.startswith("adjudicator_") and identifier == "comparator"
            return scalable.assessment(schema, "protocol_defect" if defect else "satisfied")

        trace = scalable.Trace(defaults={**self.defaults(proposal), "protocol_reviser_01": revised},
                               obligation=judge)
        scalable.design.TestDesignRevision.freeze(self)
        agent, programs = scalable.fixtures.computation_agent(self.root)
        with trace.installed(), patch.dict(os.environ, {"DSH_BIN": str(agent), "DSH_PROMPT_TRANSPORT": "stdin",
                "FDSH_TEST_PROGRAMS": str(programs)}), contextlib.redirect_stdout(io.StringIO()):
            directory = self.round(self.config(), execute=True, timeout=20)
        record = discovery.read_json(directory / "round.json")
        execution = discovery.read_json(directory / "execution.json")
        self.assertEqual(execution["status"], "rejected")
        self.assertEqual(execution["verdict"]["result"]["metrics"]["gap"], -0.5)
        self.assertEqual(len(record["design_revisions"]), 1)
        self.assertIn("null_model", record["design_revisions"][0]["changed_fields"])
        self.assertTrue(record["adjudication"]["obligation_audits"]["H1"]["complete"])
        self.assertEqual(trace.counts["control_adjudicator_01"], 0)
        self.assertEqual(trace.counts["adjudicator"], 0)

    def test_reviser_wrong_missing_data_label_cannot_bypass_typed_control_review(self):
        proposal = scalable.modern.numerical_proposal()
        revised = scalable.design.revised(proposal, ["Specify a paired null."])
        revised["control_responses"][0].update(disposition="requires_new_data",
            justification="A permutation distribution has not yet been generated.")

        def judge(role, body, schema):
            identifier = schema["properties"]["obligation_id"]["enum"][0]
            defect = identifier == "comparator" or identifier.startswith("carried_")
            return scalable.assessment(schema, "protocol_defect" if defect else "satisfied")

        trace = scalable.Trace(defaults={**self.defaults(proposal), "protocol_reviser_01": revised},
                               obligation=judge)
        with trace.installed(), patch.object(discovery, "execute_in_lab") as execute:
            directory = self.round(self.config(revisions=1))
        record = discovery.read_json(directory / "round.json")
        self.assertEqual(record["status"], "needs_protocol_revision")
        self.assertEqual(record["design_revisions"][0]["control_responses"][0]["disposition"], "requires_new_data")
        self.assertEqual(record["adjudication"]["obligation_audits"]["H1"]["missing_observations"], [])
        self.assertTrue(any(role.startswith("control_adjudicator_01_h1_carried_") for role in trace.counts))
        execute.assert_not_called()

    def test_unsubstantiated_unavailable_boolean_is_a_definition_problem(self):
        proposal = scalable.modern.numerical_proposal()
        proposal["hypotheses"][0]["available_now"] = False
        trace = scalable.Trace(defaults=self.defaults(proposal))
        with trace.installed(), patch.object(discovery, "execute_in_lab") as execute:
            directory = self.round(self.config(revisions=0))
        record = discovery.read_json(directory / "round.json")
        self.assertEqual(record["status"], "needs_protocol_revision")
        self.assertIn("selected hypothesis explicitly needs unavailable data", record["blocking_reasons"])
        execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
