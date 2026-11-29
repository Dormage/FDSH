"""Scientific control closure before code generation, through real local HTTP.

These fixtures are plans, not observed biology. A separate bounded stage may
add a feasible control; schema repair cannot change a valid scientific claim.
"""

from collections import Counter
import contextlib
import copy
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_discovery_recovery as recovery


fixtures = recovery.fixtures
discovery = fixtures.discovery
ROOT = Path(__file__).resolve().parents[1]
CONTROLS = [
    "Prespecify an exact independent arithmetic check before interpreting an effect.",
    "Record equivalent pixel and physical-unit calculations without tuning away disagreement.",
]


def revised(proposal, controls=CONTROLS):
    hypothesis = copy.deepcopy(proposal["hypotheses"][0])
    hypothesis["robustness_checks"] += [
        "Executable design control: " + text for text in controls
    ]
    return {
        "hypotheses": [hypothesis], "abstain_reason": "",
        "change_summary": "Added explicit sensitivity operations without changing the scientific decision rule.",
        "control_responses": [
            {"control_id": f"C{i + 1}", "disposition": "addressed",
             "justification": "The robustness_checks field now specifies this procedure and retains all outcomes.",
             "protocol_fields": ["robustness_checks"]}
            for i, _ in enumerate(controls)
        ],
    }


def adjudication(count=3, controls=()):
    value = recovery.adjudicated(count)
    value["candidates"][0]["missing_controls"] = list(controls)
    return value


def closed_review(initial, controls=CONTROLS):
    value = copy.deepcopy(initial)
    value["candidates"][0]["missing_controls"] = []
    value["candidates"][0]["decision"] = "advance"
    value["next_experiment"] = "H1"
    value["control_checks"] = [
        {"control_id": f"C{i + 1}", "status": "resolved",
         "justification": "The named design field specifies an executable check; no successful result is presumed.",
         "protocol_fields": ["robustness_checks"]}
        for i, _ in enumerate(controls)
    ]
    return value


class RevisionEndpoint(recovery.ScriptedEndpoint):
    def __init__(self, proposal=None, initial=None, scripts=None):
        proposal = proposal or recovery.proposed(3)
        initial = initial or adjudication(len(proposal["hypotheses"]), CONTROLS)
        super().__init__(scripts, count=len(proposal["hypotheses"]))
        self.defaults.update({
            "proposer": proposal, "adjudicator": initial,
            "protocol_reviser": revised(proposal),
            "control_adjudicator": closed_review(initial),
        })
        base = self.role_decoder.role

        def role(body):
            prompt = body["messages"][1]["content"][0]["text"]
            task = prompt.rsplit("# Your task\n", 1)[-1]
            if task.startswith("Revise only the nominated draft protocol"):
                return "protocol_reviser"
            if task.startswith("Review the revised draft and explicitly adjudicate"):
                return "control_adjudicator"
            return base(body)

        self.role_decoder.role = role
        ordinary = fixtures.EndpointState()
        for name in (*fixtures.REVIEW_ROLES, "postmortem"):
            self.defaults[name] = ordinary.response(name)


class TestDesignRevision(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.project = discovery.bootstrap(self.root / "project")
        (self.project / "l0/pairs.csv").write_text(
            "unit,plate,observed,baseline\nu1,p1,1,3\nu2,p2,2,2.5\nu3,p3,3,2\n")

    def config(self, url, budget=1):
        path = self.project / "endpoint.toml"
        path.write_text(
            "[model]\nbase_url = " + json.dumps(url) + '\nname = "design-revision-fixture"\n'
            'api_key_env = "FDSH_TEST_KEY"\nmax_parallel = 3\ntimeout_s = 10\n'
            "schema_retries = 0\n[research]\nimage_derived_graphs = false\n"
            'planning_mode = "legacy"\n'  # Preserve the original draft-amendment contract.
            'implementation_review = "whole"\n'  # retain this legacy three-review fixture
            + "max_design_revisions = " + str(budget).lower() + "\n")
        return path

    def run_round(self, config, **kwargs):
        with patch.dict(os.environ, {"FDSH_TEST_KEY": "design-revision-fixture-secret"}):
            return discovery.run_round(
                self.project, config, self.project / "l0/papers/fungal_networks",
                "Which material allocation efficiency claims survive reconstruction uncertainty?",
                self.project / "development_brief.md", **kwargs)

    def only_round(self):
        paths = list((self.project / ".discovery/rounds").iterdir())
        self.assertEqual(len(paths), 1)
        return paths[0]

    def freeze(self):
        for args in (("init", "--l0", "l0"),
                     ("claims", "add", "--file",
                      str(self.project / "l0/papers/fungal_networks/curated_claims.json"))):
            proc = subprocess.run(
                [sys.executable, str(ROOT / "lab"), "--project", str(self.project), *args],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_one_revision_closes_controls_before_freezing_and_preserves_other_candidates(self):
        original = recovery.proposed(3)
        first_review = adjudication(3, CONTROLS)
        state = RevisionEndpoint(original, first_review)
        with recovery.scripted_endpoint(state) as url:
            directory = self.run_round(self.config(url))
        record = discovery.read_json(directory / "round.json")
        selected = record["selected_hypothesis"]
        self.assertEqual(record["status"], "candidate_not_tested")
        self.assertEqual(record["blocking_reasons"], [])
        self.assertEqual(selected, revised(original)["hypotheses"][0])
        self.assertEqual(record["hypotheses"][1:], original["hypotheses"][1:])
        self.assertEqual(record["protocol_sha256"], discovery.digest(selected))
        self.assertNotEqual(record["protocol_sha256"], discovery.digest(original["hypotheses"][0]))
        self.assertEqual(discovery.read_json(directory / "proposer.json"), original)
        self.assertEqual(discovery.read_json(directory / "adjudication.json"), first_review)
        self.assertEqual(len(record["design_revisions"]), 1)
        self.assertIn(discovery.canonical(selected), (directory / "lab_question.txt").read_text())
        for key in ("statement", "falsifier", "decision", "execution_parameters", "stopping_rule", "baseline"):
            self.assertEqual(selected[key], original["hypotheses"][0][key])
        self.assertEqual(state.counts, Counter(
            proposer=1, skeptic=1, measurement=1, adjudicator=1,
            protocol_reviser=1, control_adjudicator=1))
        self.assertEqual(state.errors, [])
        self.assertLessEqual(state.max_active, 3)
        requests = [discovery.read_json(path) for path in (directory / "calls").glob("*.request.json")]
        self.assertFalse(any(row.get("kind") == "schema_repair" for row in requests))

    def test_unresolved_control_blocks_even_if_reviewer_clears_missing_controls_and_says_advance(self):
        self.freeze()
        agent, _ = fixtures.computation_agent(self.root)
        initial = adjudication(3, CONTROLS)
        review = closed_review(initial)
        review["control_checks"][0]["status"] = "unresolved"
        state = RevisionEndpoint(initial=initial, scripts={"control_adjudicator": [{"answer": review}]})
        with recovery.scripted_endpoint(state) as url, patch.dict(os.environ, {"DSH_BIN": str(agent)}), \
                patch.object(discovery, "execute_in_lab") as execute:
            directory = self.run_round(self.config(url), execute=True)
        execute.assert_not_called()
        record = discovery.read_json(directory / "round.json")
        self.assertEqual(record["status"], "needs_revision_or_data")
        self.assertTrue(record["blocking_reasons"])
        self.assertFalse((directory / "lab_question.txt").exists())
        self.assertEqual(state.counts["protocol_reviser"], 1)
        self.assertEqual(state.counts["control_adjudicator"], 1)

    def test_missing_control_disposition_or_fabricated_field_is_never_accepted(self):
        for case in ("missing_id", "unknown_field"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                self.project = discovery.bootstrap(Path(directory) / "project")
                proposal = recovery.proposed(3)
                output = revised(proposal)
                if case == "missing_id":
                    output["control_responses"].pop()
                else:
                    output["control_responses"][0]["protocol_fields"] = ["imaginary_validation_results"]
                state = RevisionEndpoint(proposal, scripts={"protocol_reviser": [{"answer": output}]})
                with recovery.scripted_endpoint(state) as url, patch.object(discovery, "execute_in_lab") as execute:
                    with self.assertRaises(discovery.ContractError):
                        self.run_round(self.config(url))
                execute.assert_not_called()
                self.assertEqual(state.counts["protocol_reviser"], 1)
                self.assertEqual(state.counts["control_adjudicator"], 0)
                self.assertFalse((self.only_round() / "round.json").exists())

    def test_resolved_controls_cannot_erase_an_unhandled_original_fatal_risk(self):
        self.freeze()
        agent, _ = fixtures.computation_agent(self.root)
        state = RevisionEndpoint()
        state.defaults["skeptic"]["fatal_risks"] = [
            "The selected biological inference requires independent observations absent from the study."
        ]
        # Both control checks say resolved, but neither review answers skeptic:0.
        with recovery.scripted_endpoint(state) as url, patch.dict(os.environ, {"DSH_BIN": str(agent)}), \
                patch.object(discovery, "execute_in_lab") as execute:
            destination = self.run_round(self.config(url), execute=True)
        execute.assert_not_called()
        record = discovery.read_json(destination / "round.json")
        self.assertEqual(record["status"], "needs_revision_or_data")
        self.assertTrue(any("skeptic identified unresolved fatal risk 0" in reason
                            for reason in record["blocking_reasons"]))
        self.assertFalse((destination / "lab_question.txt").exists())
        self.assertEqual(state.counts["control_adjudicator"], 1)

    def test_design_amendment_cannot_change_frozen_science_or_delete_existing_controls(self):
        for case in ("threshold", "falsifier", "runtime", "source", "delete_control"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                self.project = discovery.bootstrap(Path(directory) / "project")
                proposal = recovery.proposed(3)
                output = revised(proposal)
                hyp = output["hypotheses"][0]
                if case == "threshold":
                    hyp["decision"]["threshold"] = -999
                elif case == "falsifier":
                    hyp["falsifier"] = "A different and easier condition would now count as refutation."
                elif case == "runtime":
                    hyp["execution_parameters"]["runtime_seconds"] += 1
                elif case == "source":
                    hyp["difference"] = "Reword the novelty claim to avoid its original limitation."
                else:
                    hyp["robustness_checks"].pop(0)
                state = RevisionEndpoint(proposal, scripts={"protocol_reviser": [{"answer": output}]})
                with recovery.scripted_endpoint(state) as url, patch.object(discovery, "execute_in_lab") as execute:
                    with self.assertRaises(discovery.ContractError):
                        self.run_round(self.config(url))
                execute.assert_not_called()
                self.assertEqual(state.counts["protocol_reviser"], 1)
                self.assertEqual(state.counts["control_adjudicator"], 0)

    def test_control_review_cannot_switch_candidates_or_erase_another_disposition(self):
        for case in ("switch", "rewrite_other"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                self.project = discovery.bootstrap(Path(directory) / "project")
                initial = adjudication(3, CONTROLS)
                final = closed_review(initial)
                if case == "switch":
                    final["candidates"][1]["decision"] = "advance"
                    final["next_experiment"] = "H2"
                else:
                    final["candidates"][1]["reasons"] = ["Silently erase the original reason for rejection."]
                state = RevisionEndpoint(initial=initial, scripts={"control_adjudicator": [{"answer": final}]})
                with recovery.scripted_endpoint(state) as url, patch.object(discovery, "execute_in_lab") as execute:
                    with self.assertRaises(discovery.ContractError):
                        self.run_round(self.config(url))
                execute.assert_not_called()
                self.assertEqual(state.counts["control_adjudicator"], 1)

    def test_abstention_requests_new_evidence_without_another_review_or_execution(self):
        output = {
            "hypotheses": [], "abstain_reason": "The required independent reference observations do not exist.",
            "change_summary": "No permissible design amendment can supply the missing observations.",
            "control_responses": [
                {"control_id": f"C{i + 1}", "disposition": "requires_new_data",
                 "justification": "The required independent reference is unavailable in the registered data.",
                 "protocol_fields": ["required_data"]} for i, _ in enumerate(CONTROLS)
            ],
        }
        state = RevisionEndpoint(scripts={"protocol_reviser": [{"answer": output}]})
        with recovery.scripted_endpoint(state) as url, patch.object(discovery, "execute_in_lab") as execute:
            directory = self.run_round(self.config(url))
        execute.assert_not_called()
        record = discovery.read_json(directory / "round.json")
        self.assertEqual(record["status"], "needs_revision_or_data")
        self.assertTrue(record["blocking_reasons"])
        self.assertEqual(state.counts["protocol_reviser"], 1)
        self.assertEqual(state.counts["control_adjudicator"], 0)
        self.assertFalse((directory / "lab_question.txt").exists())

    def test_zero_budget_preserves_the_gate_and_rejected_or_new_data_candidates_are_not_revised(self):
        for case in ("disabled", "reject", "needs_new_data"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                self.project = discovery.bootstrap(Path(directory) / "project")
                initial = adjudication(3, CONTROLS)
                if case != "disabled":
                    initial["candidates"][0]["decision"] = case
                    initial["next_experiment"] = None
                    initial["stop_reason"] = "The target is not eligible for a limited design revision."
                state = RevisionEndpoint(initial=initial)
                with recovery.scripted_endpoint(state) as url:
                    destination = self.run_round(self.config(url, budget=0 if case == "disabled" else 1))
                record = discovery.read_json(destination / "round.json")
                self.assertEqual(record["status"], "needs_revision_or_data")
                self.assertEqual(state.counts["protocol_reviser"], 0)
                self.assertEqual(state.counts["control_adjudicator"], 0)
                self.assertEqual(sum(state.counts.values()), 4)

    def test_second_revision_keeps_old_control_ids_and_adds_new_blockers(self):
        proposal = recovery.proposed(3)
        initial = adjudication(3, CONTROLS)
        first = revised(proposal)
        more = [*CONTROLS, "Prespecify exact handling of the newly identified degenerate input case."]
        after_first = closed_review(initial)
        after_first["candidates"][0].update(decision="revise", missing_controls=[more[-1]])
        after_first["next_experiment"] = None
        after_first["stop_reason"] = "One concrete design omission remains before implementation."
        second = revised({"hypotheses": first["hypotheses"]}, more)
        after_second = closed_review(initial, more)
        state = RevisionEndpoint(proposal, initial, scripts={
            "protocol_reviser": [{"answer": first}, {"answer": second}],
            "control_adjudicator": [{"answer": after_first}, {"answer": after_second}],
        })
        with recovery.scripted_endpoint(state) as url:
            destination = self.run_round(self.config(url, budget=2))
        record = discovery.read_json(destination / "round.json")
        self.assertEqual(record["status"], "candidate_not_tested")
        self.assertEqual(len(record["design_revisions"]), 2)
        self.assertEqual(state.counts["protocol_reviser"], 2)
        self.assertEqual(state.counts["control_adjudicator"], 2)
        prompt = [row for row in state.requests if row["role"] == "protocol_reviser"][1]["body"]["messages"][1]["content"][0]["text"]
        for identifier, control in zip(("C1", "C2", "C3"), more):
            self.assertIn(identifier, prompt)
            self.assertIn(control, prompt)

    def test_resume_reuses_accepted_revision_and_does_not_increase_its_frozen_budget(self):
        initial = adjudication(3, CONTROLS)
        final = closed_review(initial)
        final["control_checks"][0]["status"] = "unresolved"
        state = RevisionEndpoint(initial=initial, scripts={"control_adjudicator": [
            {"answer": final, "finish_reason": "length"}, {"answer": final}]})
        with recovery.scripted_endpoint(state) as url:
            cfg = self.config(url, budget=1)
            with self.assertRaises(discovery.ContractError):
                self.run_round(cfg)
            directory = self.only_round()
            proposal_bytes = (directory / "proposer.json").read_bytes()
            revised_bytes = (directory / "protocol_reviser_01.json").read_bytes()
            cfg = self.config(url, budget=2)
            resumed = self.run_round(cfg, resume=directory.name)
        self.assertEqual(resumed, directory)
        self.assertEqual((directory / "proposer.json").read_bytes(), proposal_bytes)
        self.assertEqual((directory / "protocol_reviser_01.json").read_bytes(), revised_bytes)
        self.assertEqual(state.counts, Counter(
            proposer=1, skeptic=1, measurement=1, adjudicator=1,
            protocol_reviser=1, control_adjudicator=2))
        self.assertEqual(discovery.read_json(directory / "round.json")["status"], "needs_revision_or_data")
        self.assertFalse((directory / "calls/protocol_reviser_02.request.json").exists())

    def test_detailed_prior_controls_are_supplied_to_the_next_proposer(self):
        state = RevisionEndpoint()
        with recovery.scripted_endpoint(state) as url:
            first = self.run_round(self.config(url, budget=0))
            before = (first / "adjudication.json").read_bytes()
            second = self.run_round(self.config(url, budget=0))
        next_prompt = [row for row in state.requests if row["role"] == "proposer"][-1]["body"]["messages"][1]["content"][0]["text"]
        for control in CONTROLS:
            self.assertIn(control, next_prompt)
        self.assertIn("H1", next_prompt)
        self.assertEqual((first / "adjudication.json").read_bytes(), before)
        self.assertNotEqual(first, second)

    def test_budget_bounds_are_explicit_and_boolean_is_not_an_integer_budget(self):
        for budget in (0, 1, 2, 3):
            self.assertEqual(discovery.model_config(self.config("http://127.0.0.1:1/v1", budget))["max_design_revisions"], budget)
        for budget in (-1, True):
            with self.subTest(budget=budget), self.assertRaises(discovery.ContractError):
                discovery.model_config(self.config("http://127.0.0.1:1/v1", budget))

    def test_revised_protocol_reaches_three_reviews_and_a_real_negative_numeric_verdict(self):
        self.freeze()
        proposal = recovery.proposed(1)
        hyp = proposal["hypotheses"][0]
        hyp.update({
            "purpose": "measurement_audit",
            "statement": "The registered paired material allocation efficiency exceeds its numerical baseline in this synthetic fixture.",
            "falsifier": "The independently recomputed paired mean difference is at or below the fixed zero threshold.",
            "required_data": ["The registered pairs.csv synthetic numeric fixture"],
            "primary_outcome": "The arithmetic mean of observed minus baseline values in pairs.csv.",
            "baseline": "The predeclared paired baseline column of the synthetic numeric fixture.",
            "minimum_effect": "The paired mean difference must be strictly above zero.",
            "algorithm_outline": "Compute paired differences and independently recompute the difference of sums using decimal arithmetic.",
            "computational_budget": "One pass through the three registered rows and no parameter search.",
            "execution_parameters": {"seed": 1729, "runtime_seconds": 30,
                                     "data_file": "pairs.csv", "observed_column": "observed",
                                     "baseline_column": "baseline"},
        })
        numeric_controls = [
            "Prespecify independent Decimal arithmetic recomputation from the original paired rows."
        ]
        initial = adjudication(1, numeric_controls)
        state = RevisionEndpoint(proposal, initial, scripts={
            "protocol_reviser": [{"answer": revised(proposal, numeric_controls)}],
            "control_adjudicator": [{"answer": closed_review(initial, numeric_controls)}],
        })
        agent, programs = fixtures.computation_agent(self.root)
        with recovery.scripted_endpoint(state) as url, patch.dict(os.environ, {
                "DSH_BIN": str(agent), "DSH_PROMPT_TRANSPORT": "stdin",
                "FDSH_TEST_PROGRAMS": str(programs)}), contextlib.redirect_stdout(io.StringIO()):
            destination = self.run_round(self.config(url), execute=True, timeout=20)
        record = discovery.read_json(destination / "round.json")
        execution = discovery.read_json(destination / "execution.json")
        self.assertTrue(execution["tested"])
        self.assertEqual(execution["status"], "rejected")
        self.assertAlmostEqual(execution["verdict"]["result"]["metrics"]["gap"], -0.5)
        self.assertFalse(execution["verdict"]["confirmatory"])
        self.assertEqual(record["selected_hypothesis"]["decision"], hyp["decision"])
        self.assertEqual(record["protocol_sha256"], discovery.digest(record["selected_hypothesis"]))
        review = discovery.read_json(destination / "implementation_review.json")
        self.assertEqual(set(review["reviews"]), set(fixtures.REVIEW_ROLES))
        for role in fixtures.REVIEW_ROLES:
            self.assertEqual(state.counts[role], 1)
        self.assertEqual(state.counts["protocol_reviser"], 1)
        self.assertEqual(state.counts["control_adjudicator"], 1)
        self.assertEqual(state.errors, [])
        self.assertLessEqual(state.max_active, 3)


if __name__ == "__main__":
    unittest.main()
