"""New planning reaches executable work without weakening scientific verdicts."""

from collections import Counter
from copy import deepcopy
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_discovery_recovery as recovery
import test_design_revision as design


discovery = recovery.discovery
fixtures = recovery.fixtures


class ModernEndpoint(design.RevisionEndpoint):
    def __init__(self, proposal, initial, scripts=None):
        super().__init__(proposal, initial, scripts)
        previous = self.role_decoder.role

        def role(body):
            task = body["messages"][1]["content"][0]["text"].rsplit("# Your task\n", 1)[-1]
            if task.startswith("Pre-execution design amendment:"):
                return "protocol_reviser"
            if task.startswith("Review this bounded amendment for sufficiency:"):
                return "control_adjudicator"
            if task.startswith("Planning sufficiency and execution capabilities:"):
                if "Address ONLY these original fatal-risk IDs" in task:
                    return "adjudicator_risks"
                if "Make one sufficiency decision for this candidate" in task:
                    return "adjudicator_decision"
            return previous(body)

        self.role_decoder.role = role


def numerical_proposal(runtime=30):
    proposal = recovery.proposed()
    proposal["hypotheses"][0].update({
        "purpose": "measurement_audit", "unit_of_analysis": "Colony",
        "statement": "The registered paired contrast exceeds zero in this synthetic arithmetic fixture.",
        "falsifier": "The independently recomputed paired contrast is at or below zero.",
        "required_data": ["The registered pairs.csv synthetic numeric fixture"],
        "primary_outcome": "The arithmetic mean of observed minus baseline values in pairs.csv.",
        "baseline": "The predeclared paired baseline column of the synthetic numeric fixture.",
        "minimum_effect": "The paired mean difference must be strictly above zero.",
        "algorithm_outline": "Compute paired differences; independently recompute the difference of sums with Decimal.",
        "computational_budget": "One pass through the registered rows, without adaptive metric search.",
        "execution_parameters": {"seed": 1729, "runtime_seconds": runtime, "data_file": "pairs.csv",
                                 "observed_column": "observed", "baseline_column": "baseline"},
    })
    return proposal


class TestPlanningIntegration(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = discovery.bootstrap(self.root / "project")
        (self.project / "l0/pairs.csv").write_text(
            "unit,plate,observed,baseline\nu1,p1,1,3\nu2,p2,2,2.5\nu3,p3,3,2\n")

    def config(self, url, *, planning_mode="single", revisions=2, runtime_limit=None):
        path = self.project / "endpoint.toml"
        text = ("[model]\nbase_url = " + json.dumps(url) + '\nname = "planning-integration-fixture"\n'
                'api_key_env = "FDSH_TEST_KEY"\nmax_parallel = 3\ntimeout_s = 10\n'
                'schema_retries = 0\n[research]\nimage_derived_graphs = false\n'
                'implementation_review = "whole"\n'  # Numerical fixture uses original three reviewers.
                'decision_strategy = "legacy"\n'  # Preserve the v2 adjudicator fixture; new obligation tests are separate.
                + "planning_mode = " + json.dumps(planning_mode) + "\n"
                + "max_design_revisions = " + str(revisions) + "\n")
        if runtime_limit is not None:
            text += "max_runtime_seconds = " + str(runtime_limit) + "\n"
        path.write_text(text)
        return path

    def run_round(self, config, **kwargs):
        with patch.dict(os.environ, {"FDSH_TEST_KEY": "planning-integration-fixture-secret"}):
            return discovery.run_round(self.project, config,
                self.project / "l0/papers/fungal_networks",
                "Which material allocation efficiency claims survive reconstruction uncertainty?",
                self.project / "development_brief.md", **kwargs)

    def only_round(self):
        directories = list((self.project / ".discovery/rounds").iterdir())
        self.assertEqual(len(directories), 1)
        return directories[0]

    def execute_fixture(self, state, **config_options):
        design.TestDesignRevision.freeze(self)
        agent, programs = fixtures.computation_agent(self.root)
        with recovery.scripted_endpoint(state) as url, patch.dict(os.environ, {
                "DSH_BIN": str(agent), "DSH_PROMPT_TRANSPORT": "stdin",
                "FDSH_TEST_PROGRAMS": str(programs)}), contextlib.redirect_stdout(io.StringIO()):
            return self.run_round(self.config(url, **config_options), execute=True, timeout=20)

    def test_short_unit_and_eighteen_thousand_second_budget_reach_real_negative_verdict(self):
        proposal = numerical_proposal(runtime=18000)
        state = ModernEndpoint(proposal, recovery.adjudicated())
        directory = self.execute_fixture(state)
        record = discovery.read_json(directory / "round.json")
        result = discovery.read_json(directory / "execution.json")
        self.assertEqual(record["status"], "candidate_not_tested")
        self.assertEqual(record["selected_hypothesis"]["unit_of_analysis"], "Colony")
        self.assertEqual(record["selected_hypothesis"]["execution_parameters"]["runtime_seconds"], 18000)
        self.assertTrue(result["tested"])
        self.assertEqual(result["status"], "rejected")
        self.assertAlmostEqual(result["verdict"]["result"]["metrics"]["gap"], -0.5)
        self.assertFalse(result["verdict"]["confirmatory"])
        self.assertEqual(state.counts["proposer"], 1)
        self.assertEqual(state.counts["adjudicator"], 1)
        self.assertEqual(state.counts["protocol_reviser"], 0)
        self.assertLessEqual(state.max_active, 3)
        self.assertEqual(state.errors, [])

    def test_flawed_null_is_corrected_before_freeze_and_runs_after_one_amendment(self):
        proposal = numerical_proposal()
        proposal["hypotheses"][0]["baseline"] = "Choose the maximum baseline across all candidate rows."
        proposal["hypotheses"][0]["null_model"] = "Use the candidate maximum as the allegedly matched null."
        proposal["hypotheses"][0]["execution_parameters"]["pairing"] = "candidate_maximum"
        control = "Replace the selected candidate maximum with the registered matched paired baseline."
        initial = recovery.adjudicated()
        initial["candidates"][0].update(decision="revise", missing_controls=[control])
        initial.update(next_experiment=None, stop_reason="The candidate maximum introduces selection bias.")
        amended = deepcopy(proposal)
        amended["hypotheses"][0]["baseline"] = "Use the predeclared baseline value in each paired row."
        amended["hypotheses"][0]["null_model"] = "The registered paired baseline defines a fixed arithmetic comparison."
        amended["hypotheses"][0]["execution_parameters"].update(pairing="registered_pair", runtime_seconds=18000)
        amended.update(change_summary="Correct selection bias before any outcome is computed; preserve the question and falsifier.",
            control_responses=[{"control_id": "C1", "disposition": "addressed",
                "justification": "The baseline is now selected by the registered row pairing without a candidate maximum.",
                "protocol_fields": ["baseline", "null_model", "execution_parameters"]}])
        final = design.closed_review(initial, [control])
        final["control_checks"][0]["protocol_fields"] = ["baseline", "null_model", "execution_parameters"]
        state = ModernEndpoint(proposal, initial, scripts={
            "protocol_reviser": [{"answer": amended}], "control_adjudicator": [{"answer": final}]})
        directory = self.execute_fixture(state)
        record = discovery.read_json(directory / "round.json")
        self.assertEqual(record["blocking_reasons"], [])
        self.assertEqual(len(record["design_revisions"]), 1)
        changes = record["design_revisions"][0]["changed_fields"]
        self.assertEqual(changes["null_model"]["before"], proposal["hypotheses"][0]["null_model"])
        self.assertEqual(changes["null_model"]["after"], amended["hypotheses"][0]["null_model"])
        self.assertEqual(changes["execution_parameters"]["before"]["pairing"], "candidate_maximum")
        self.assertEqual(changes["execution_parameters"]["after"]["pairing"], "registered_pair")
        self.assertEqual(record["selected_hypothesis"], amended["hypotheses"][0])
        self.assertEqual(discovery.read_json(directory / "proposer.json"), proposal)
        self.assertEqual(record["protocol_sha256"], discovery.digest(amended["hypotheses"][0]))
        self.assertEqual(state.counts["protocol_reviser"], 1)
        self.assertEqual(state.counts["control_adjudicator"], 1)
        self.assertFalse((directory / "calls/protocol_reviser_02.request.json").exists())
        result = discovery.read_json(directory / "execution.json")
        self.assertTrue(result["tested"])
        self.assertAlmostEqual(result["verdict"]["result"]["metrics"]["gap"], -0.5)
        self.assertEqual(state.errors, [])

    def test_real_missing_observations_remain_needs_new_data_without_authoring(self):
        proposal = numerical_proposal()
        proposal["hypotheses"][0].update(available_now=False, data_scope="prospective_data",
                                        required_data=["New time-resolved observations of growth."])
        initial = recovery.adjudicated()
        initial["candidates"][0].update(decision="needs_new_data", reasons=["No growth trajectories exist."])
        initial.update(next_experiment=None, stop_reason="This question requires new observations.")
        state = ModernEndpoint(proposal, initial)
        with recovery.scripted_endpoint(state) as url, patch.object(discovery, "execute_in_lab") as execute:
            directory = self.run_round(self.config(url))
        execute.assert_not_called()
        record = discovery.read_json(directory / "round.json")
        self.assertEqual(record["status"], "needs_new_data")
        self.assertIsNone(record["selected_hypothesis"])
        self.assertFalse((directory / "lab_question.txt").exists())
        self.assertEqual(state.counts, Counter(proposer=1, skeptic=1, measurement=1, adjudicator=1))

    def test_control_review_missing_observation_is_not_a_protocol_definition_failure(self):
        proposal = numerical_proposal()
        control = "Check whether the required time-resolved growth observations were collected."
        initial = recovery.adjudicated()
        initial["candidates"][0].update(decision="revise", missing_controls=[control])
        initial.update(next_experiment=None, stop_reason="Clarify the required observation.")
        amended = design.revised(proposal, [control])
        reviewed = design.closed_review(initial, [control])
        reviewed["candidates"][0].update(decision="revise", missing_controls=[control])
        reviewed["control_checks"][0].update(status="needs_new_data",
            justification="The required growth trajectories were never collected; a definition cannot supply them.")
        reviewed.update(next_experiment=None, stop_reason="The required observation was never collected.")
        state = ModernEndpoint(proposal, initial, scripts={
            "protocol_reviser": [{"answer": amended}], "control_adjudicator": [{"answer": reviewed}]})
        with recovery.scripted_endpoint(state) as url, patch.object(discovery, "execute_in_lab") as execute:
            directory = self.run_round(self.config(url))
        execute.assert_not_called()
        record = discovery.read_json(directory / "round.json")
        self.assertEqual(record["status"], "needs_new_data")
        self.assertEqual(record["design_revisions"][0]["control_checks"][0]["status"], "needs_new_data")
        self.assertEqual(state.counts["protocol_reviser"], 1)
        self.assertEqual(state.counts["control_adjudicator"], 1)

    def test_amendment_abstention_preserves_explicit_missing_data_disposition(self):
        proposal = numerical_proposal()
        control = "Determine whether a prospective growth trajectory can answer the claim."
        initial = recovery.adjudicated()
        initial["candidates"][0].update(decision="revise", missing_controls=[control])
        initial.update(next_experiment=None, stop_reason="Resolve the observation requirement.")
        amended = {"hypotheses": [], "abstain_reason": "The required trajectories were not collected.",
            "change_summary": "The claim requires new observations; no executable substitute answers it.",
            "control_responses": [{"control_id": "C1", "disposition": "requires_new_data",
                "justification": "Static observations cannot supply the missing temporal measurements.",
                "protocol_fields": ["required_data"]}]}
        state = ModernEndpoint(proposal, initial, scripts={"protocol_reviser": [{"answer": amended}]})
        with recovery.scripted_endpoint(state) as url, patch.object(discovery, "execute_in_lab") as execute:
            directory = self.run_round(self.config(url))
        execute.assert_not_called()
        record = discovery.read_json(directory / "round.json")
        self.assertEqual(record["status"], "needs_new_data")
        self.assertEqual(state.counts["protocol_reviser"], 1)
        self.assertEqual(state.counts["control_adjudicator"], 0)

    def test_unavailable_proposal_cannot_be_advanced_by_reviewer_or_mislabeled(self):
        proposal = numerical_proposal()
        proposal["hypotheses"][0].update(available_now=False, data_scope="prospective_data",
            required_data=["A prospective time-resolved growth observation that has not been collected."])
        state = ModernEndpoint(proposal, recovery.adjudicated())
        with recovery.scripted_endpoint(state) as url, patch.object(discovery, "execute_in_lab") as execute:
            directory = self.run_round(self.config(url))
        execute.assert_not_called()
        record = discovery.read_json(directory / "round.json")
        self.assertEqual(record["status"], "needs_new_data")
        self.assertIn("selected hypothesis explicitly needs unavailable data", record["blocking_reasons"])
        self.assertFalse((directory / "lab_question.txt").exists())

    def test_campaign_stops_after_one_round_that_requires_new_observations(self):
        proposal = numerical_proposal()
        proposal["hypotheses"][0].update(available_now=False, data_scope="prospective_data",
            required_data=["A prospective time-resolved growth observation that has not been collected."])
        initial = recovery.adjudicated()
        initial["candidates"][0].update(decision="needs_new_data", reasons=["No growth trajectories exist."])
        initial.update(next_experiment=None, stop_reason="This question requires new observations.")
        state = ModernEndpoint(proposal, initial)
        with recovery.scripted_endpoint(state) as url, patch.dict(os.environ, {
                "FDSH_TEST_KEY": "planning-integration-fixture-secret"}), contextlib.redirect_stdout(io.StringIO()):
            directory = discovery.run_campaign(self.project, self.config(url),
                self.project / "l0/papers/fungal_networks",
                "Which material allocation efficiency claims survive reconstruction uncertainty?",
                self.project / "development_brief.md", cycles=3, max_stalled=2)
        campaign = discovery.read_json(directory / "finished.json")
        self.assertEqual(campaign["status"], "needs_new_data")
        self.assertEqual(len(campaign["rounds"]), 1)
        self.assertEqual(campaign["rounds"][0]["status"], "needs_new_data")
        self.assertEqual(state.counts, Counter(proposer=1, skeptic=1, measurement=1, adjudicator=1))

    def test_split_adjudication_missing_observation_has_durable_status_and_never_authors(self):
        proposal = numerical_proposal()
        initial = recovery.adjudicated()
        risk = {"risk_id": "skeptic:0", "handling": "requires_new_data",
            "explanation": "This claimed temporal interpretation requires observations that were never collected."}
        state = ModernEndpoint(proposal, initial, scripts={
            "adjudicator": [{"finish_reason": "length", "content": ""}],
            "adjudicator_risks": [{"answer": {"risk_responses": [risk]}}],
            "adjudicator_decision": [{"answer": initial["candidates"][0]}]})
        state.defaults["skeptic"]["fatal_risks"] = ["The temporal observations required by this claim were not collected."]
        with patch.object(discovery, "execute_in_lab", side_effect=AssertionError("Blocked study must not author code")) as execute:
            directory = self.execute_fixture(state)
        execute.assert_not_called()
        record = discovery.read_json(directory / "round.json")
        self.assertEqual(record["status"], "needs_new_data")
        candidate = record["adjudication"]["candidates"][0]
        self.assertEqual(candidate["decision"], "advance")  # The inconsistent model label is retained as evidence.
        self.assertEqual(candidate["risk_responses"], [risk])
        self.assertTrue(record["blocking_reasons"])
        self.assertTrue((directory / "planning_tasks/adjudicator.merged.json").exists())
        self.assertTrue((directory / "calls/adjudicator_decision_h1.accepted.json").exists())
        self.assertFalse((directory / "lab_question.txt").exists())
        self.assertFalse((directory / "execution_started.json").exists())
        self.assertEqual(state.counts["adjudicator"], 1)
        self.assertEqual(state.counts["adjudicator_risks"], 1)
        self.assertEqual(state.counts["adjudicator_decision"], 1)
        self.assertEqual(state.errors, [])

    def test_split_adjudication_missing_control_can_be_amended_before_real_execution(self):
        proposal = numerical_proposal()
        control = "Prespecify an exact independent arithmetic check of the registered paired contrast."
        initial = recovery.adjudicated()
        initial["candidates"][0]["missing_controls"] = [control]
        amended = design.revised(proposal, [control])
        reviewed = design.closed_review(initial, [control])
        state = ModernEndpoint(proposal, initial, scripts={
            "adjudicator": [{"finish_reason": "length", "content": ""}],
            "adjudicator_decision": [{"answer": initial["candidates"][0]}],
            "protocol_reviser": [{"answer": amended}], "control_adjudicator": [{"answer": reviewed}]})
        directory = self.execute_fixture(state)
        record = discovery.read_json(directory / "round.json")
        self.assertEqual(record["blocking_reasons"], [])
        self.assertEqual(len(record["design_revisions"]), 1)
        merged = discovery.read_json(directory / "planning_tasks/adjudicator.merged.json")
        self.assertEqual(merged["candidates"][0]["missing_controls"], [control])
        self.assertEqual(record["adjudication"]["candidates"][0]["missing_controls"], [])
        self.assertEqual(state.counts["adjudicator"], 1)
        self.assertEqual(state.counts["adjudicator_decision"], 1)
        self.assertEqual(state.counts["protocol_reviser"], 1)
        self.assertEqual(state.counts["control_adjudicator"], 1)
        result = discovery.read_json(directory / "execution.json")
        self.assertTrue(result["tested"])
        self.assertEqual(result["status"], "rejected")
        self.assertAlmostEqual(result["verdict"]["result"]["metrics"]["gap"], -0.5)
        self.assertEqual(state.errors, [])

    def test_unresolved_definition_stops_after_two_amendments_as_protocol_revision(self):
        proposal = numerical_proposal()
        control = "Define which registered baseline column is the actual comparator."
        initial = recovery.adjudicated()
        initial["candidates"][0].update(decision="revise", missing_controls=[control])
        initial.update(next_experiment=None, stop_reason="A computable definition remains ambiguous.")
        amended = design.revised(proposal, [control])
        reviewed = design.closed_review(initial, [control])
        reviewed["candidates"][0].update(decision="revise", missing_controls=[control])
        reviewed["control_checks"][0]["status"] = "unresolved"
        reviewed.update(next_experiment=None, stop_reason="The baseline definition is still ambiguous.")
        state = ModernEndpoint(proposal, initial, scripts={
            "protocol_reviser": [{"answer": amended}], "control_adjudicator": [{"answer": reviewed}]})
        with recovery.scripted_endpoint(state) as url, patch.object(discovery, "execute_in_lab") as execute:
            directory = self.run_round(self.config(url, revisions=2))
        execute.assert_not_called()
        record = discovery.read_json(directory / "round.json")
        self.assertEqual(record["status"], "needs_protocol_revision")
        self.assertEqual(len(record["design_revisions"]), 2)
        self.assertEqual(state.counts["protocol_reviser"], 2)
        self.assertEqual(state.counts["control_adjudicator"], 2)
        self.assertFalse((directory / "calls/protocol_reviser_03.request.json").exists())
        self.assertTrue(any("baseline column" in reason for reason in record["blocking_reasons"]))

    def test_explicit_operator_runtime_ceiling_is_still_enforced(self):
        proposal = numerical_proposal(runtime=18000)
        state = ModernEndpoint(proposal, recovery.adjudicated())
        with recovery.scripted_endpoint(state) as url, patch.object(discovery, "execute_in_lab") as execute:
            with self.assertRaisesRegex(discovery.ContractError, "at most 60"):
                self.run_round(self.config(url, runtime_limit=60))
        execute.assert_not_called()
        self.assertEqual(state.counts["proposer"], 1)
        self.assertEqual(state.counts["adjudicator"], 0)
        self.assertFalse((self.only_round() / "calls/proposer.accepted.json").exists())

    def test_legacy_checkpoint_resumes_under_new_config_without_changing_old_outputs(self):
        original = recovery.proposed(3)
        state = ModernEndpoint(original, recovery.adjudicated(3), scripts={"adjudicator": [
            {"finish_reason": "length", "content": ""}, {"answer": recovery.adjudicated(3)}]})
        old_environment = {"interpreter": sys.executable, "packages": [], "execution_requested": False}
        with recovery.scripted_endpoint(state) as url, patch.object(discovery, "setup_check", return_value=old_environment):
            with self.assertRaises(discovery.ContractError):
                self.run_round(self.config(url, planning_mode="legacy", revisions=0))
            directory = self.only_round()
            snapshots = {name: (directory / name).read_bytes() for name in (
                "proposer.json", "skeptic.json", "measurement_auditor.json", "calls/proposer.request.json",
                "calls/proposer.response.json", "calls/proposer.accepted.json")}
            settings = discovery.read_json(directory / "settings.json")
            settings.pop("planning_format", None)
            settings.pop("max_runtime_seconds", None)
            fixtures.write_json(directory / "settings.json", settings)
            inputs = discovery.read_json(directory / "inputs.json")
            inputs["files"]["settings.json"] = discovery.file_hash(directory / "settings.json")
            fixtures.write_json(directory / "inputs.json", inputs)
            before_context = inputs["context_sha256"]
            resumed = self.run_round(self.config(url, planning_mode="single", revisions=2), resume=directory.name)
        self.assertEqual(resumed, directory)
        for name, before in snapshots.items():
            self.assertEqual((directory / name).read_bytes(), before, name)
        self.assertEqual(discovery.read_json(directory / "inputs.json")["context_sha256"], before_context)
        record = discovery.read_json(directory / "round.json")
        self.assertEqual(len(record["hypotheses"]), 3)
        self.assertEqual(record["status"], "candidate_not_tested")
        self.assertEqual(state.counts, Counter(proposer=1, skeptic=1, measurement=1, adjudicator=2))
        self.assertEqual(state.errors, [])


if __name__ == "__main__":
    unittest.main()
