"""Resume exhausted planning leaves without losing science or earlier work.

The control names mirror the Q5 report, but the numerical fixture is synthetic
paired arithmetic. No fixture response establishes fungal behavior or the
correctness of the researcher's private protocol.
"""

from collections import Counter
from copy import deepcopy
import contextlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import test_design_revision as design
import test_planning_integration as modern
from discovery_planning import PLANNING_FORMAT, SUFFICIENCY_POLICY, adjudicate


discovery = modern.discovery
fixtures = modern.fixtures
recovery = modern.recovery
CONTROLS = [
    "Define the nonlinear uptake rule as a conditional modelling assumption.",
    "Prespecify a passive two-terminal network as a negative control.",
    "Compare the cut against a damage-matched sham intervention.",
    "Define the permutation null before any outcome is computed.",
]


def response_schema(body):
    prompt = body["messages"][1]["content"][0]["text"]
    tail = prompt.rsplit("# Exact response contract\n", 1)[1]
    return json.JSONDecoder().raw_decode(tail)[0]


def assessment(schema, disposition="satisfied"):
    """Explicit fixture judgments use only IDs named in the actual task."""
    properties = schema["properties"]
    identifier = properties["obligation_id"]["enum"][0]
    available = properties["evidence_ids"]["items"]["enum"]
    source = "protocol" if "protocol" in available else available[0]
    fields = properties["protocol_fields"]["items"].get("enum", [])
    field = "null_model" if "null_model" in fields else fields[0] if fields else "null_model"
    result = {"obligation_id": identifier, "disposition": disposition,
              "explanation": "The declared fixture specifies an executable procedure for this obligation.",
              "required_for_declared_answer": disposition != "recommendation",
              "evidence_ids": [source], "protocol_fields": [field], "remedy": "",
              "missing_observation": None}
    if disposition == "protocol_defect":
        result.update(explanation="The permutation-null pairing is undefined, an executable protocol defect.",
                      remedy="Register damage-matched pairing before calculating the contrast.")
    if disposition == "missing_observation":
        source = "brief" if "brief" in available else source
        result.update(evidence_ids=[source],
            explanation="This empirical growth claim requires trajectories absent from the supplied endpoint study.",
            missing_observation={
                "observation": "Time-resolved growth trajectories after a cut.",
                "required_for_declared_scope": "The declared empirical response is a change in growth through time.",
                "unavailable_in_supplied_inputs": "The supplied brief identifies endpoint-only images and no trajectories.",
                "not_derivable_from_supplied_inputs": "A static endpoint cannot supply an observed temporal trajectory.",
                "evidence_ids": [source]})
    return result


class Trace:
    """Replace only HTTP; keep real ModelClient contracts and durable receipts."""

    def __init__(self, defaults=None, scripts=None, obligation=None):
        self.defaults = defaults or {}
        self.scripts = scripts or {}
        self.obligation = obligation
        self.counts, self.requests = Counter(), []
        self.lock = threading.Lock()
        self.active = self.maximum_active = 0
        self.ordinary = fixtures.EndpointState()

    def transport(self, request, name):
        body = json.loads(request.data)
        role = name.split("-attempt-")[0]
        with self.lock:
            ordinal = self.counts[role]
            self.counts[role] += 1
            self.requests.append((role, body))
            self.active += 1
            self.maximum_active = max(self.maximum_active, self.active)
        try:
            time.sleep(0.01)
            if role in self.scripts:
                script = self.scripts[role]
                if ordinal >= len(script):
                    raise AssertionError("Unexpected repeated inference: " + role)
                value = script[ordinal]
            else:
                schema = response_schema(body)
                if "obligation_id" in schema.get("properties", {}):
                    value = self.obligation(role, body, schema) if self.obligation else assessment(schema)
                elif role in self.defaults:
                    value = self.defaults[role]
                elif role.startswith(tuple(fixtures.REVIEW_ROLES)):
                    original = next(item for item in fixtures.REVIEW_ROLES if role.startswith(item))
                    value = self.ordinary.response(original)
                elif role.startswith("postmortem"):
                    value = self.ordinary.response("postmortem")
                else:
                    raise AssertionError("No response fixture for " + role)
            if isinstance(value, BaseException):
                raise value
            if callable(value):
                value = value(body)
            if value == "length":
                response = {"choices": [{"finish_reason": "length", "message": {
                    "content": "", "reasoning_content": "Unfinished fixture reasoning; no scientific answer exists."}}],
                    "usage": {"completion_tokens": 262144,
                              "completion_tokens_details": {"reasoning_tokens": 262144}}}
            else:
                response = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(value)}}]}
            return json.dumps(response).encode()
        finally:
            with self.lock:
                self.active -= 1

    @contextlib.contextmanager
    def installed(self):
        trace = self

        def transport(client, request, name):
            return trace.transport(request, name)

        with patch.object(discovery.ModelClient, "transport", transport):
            yield self


def client_config(strategy="legacy"):
    return {"base_url": "http://127.0.0.1:9/v1", "name": "scalability-fixture",
            "temperature": 0.2, "max_parallel": 3, "max_tokens": 262144,
            "max_tokens_limit": 262144, "context_window_tokens": 326000,
            "input_token_reserve": 60000, "stream": False,
            "image_derived_graphs": False, "schema_retries": 0,
            "planning_format": PLANNING_FORMAT, "decision_strategy": strategy}


def transcript_snapshot(directory):
    return {path.relative_to(directory).as_posix(): path.read_bytes()
            for path in directory.rglob("*") if path.is_file()
            and (path.name.endswith((".request.json", ".response.json", ".accepted.json"))
                 or path.name.startswith("design_revision_"))}


class TestScalablePlanning(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = discovery.bootstrap(self.root / "project")
        (self.project / "l0/pairs.csv").write_text(
            "unit,plate,observed,baseline\nu1,p1,1,3\nu2,p2,2,2.5\nu3,p3,3,2\n")
        (self.project / "development_brief.md").write_text(
            "This test supplies endpoint-only images and a synthetic pairs.csv table. "
            "No time-resolved growth trajectories or observed uptake measurements exist. "
            "Q5 control labels are illustrative; the executed fixture is paired arithmetic.\n")

    def config(self, strategy="obligations", revisions=2):
        path = self.project / "endpoint.toml"
        path.write_text('[model]\nbase_url="http://127.0.0.1:9/v1"\n'
                        'name="scalability-fixture"\napi_key_env=""\n'
                        'max_parallel=3\ntimeout_s=10\nschema_retries=0\n'
                        'max_tokens=262144\nmax_tokens_limit=262144\n'
                        'context_window_tokens=326000\ninput_token_reserve=60000\n'
                        '[research]\nimage_derived_graphs=false\nplanning_mode="single"\n'
                        'implementation_review="whole"\n'
                        'decision_strategy=' + json.dumps(strategy) + '\n'
                        'max_design_revisions=' + str(revisions) + '\n')
        return path

    def round(self, config, **kwargs):
        return discovery.run_round(self.project, config, self.project / "l0/papers/fungal_networks",
            "Which material allocation efficiency claims survive reconstruction uncertainty?",
            self.project / "development_brief.md", **kwargs)

    def defaults(self, proposal=None):
        return {"proposer": proposal or modern.numerical_proposal(),
                "skeptic": fixtures.audit(), "measurement_auditor": fixtures.audit(),
                "adjudicator": recovery.adjudicated()}

    def test_old_v2_nested_decision_failure_reuses_original_work_and_continues_its_leaf(self):
        proposal = modern.numerical_proposal()
        proposal["hypotheses"][0]["negative_controls"] += CONTROLS[:2]
        proposal["hypotheses"][0]["robustness_checks"] += CONTROLS[2:]
        hypothesis = proposal["hypotheses"][0]
        outputs = {"proposer": proposal, "skeptic": fixtures.audit(), "measurement_auditor": fixtures.audit()}
        risk = "Keep the nonlinear uptake model distinct from an empirical uptake measurement."
        outputs["skeptic"]["fatal_risks"] = [risk]
        rows = [{"risk_id": "skeptic:0", "handling": "avoided_by_scope",
                 "explanation": "The registered fixture makes a conditional-model statement, not an uptake measurement."}]
        schema = discovery.role_schema("adjudicator", hypotheses=[hypothesis])
        validate = lambda value: discovery.validate_adjudication(value, [hypothesis])
        context = "Frozen synthetic fixture and Q5 control labels; no biological measurements are asserted."
        full_prompt = context + "\n# Role outputs\n" + discovery.canonical(outputs) + "\n# Your task\n" + discovery.ADJUDICATOR
        full_prompt += "\n" + SUFFICIENCY_POLICY
        risk_response = deepcopy(schema["properties"]["candidates"]["items"]["properties"]["risk_responses"]["items"])
        risk_response["properties"]["risk_id"] = {"type": "string", "enum": ["skeptic:0"]}
        risk_schema = {"type": "object", "required": ["risk_responses"], "additionalProperties": False,
            "properties": {"risk_responses": {"type": "array", "items": risk_response,
                "x-id-field": "risk_id", "x-required-ids": ["skeptic:0"], "minItems": 1, "maxItems": 1}}}
        risk_prompt = (context + "\n# Your task\n" + SUFFICIENCY_POLICY
            + "\nAddress ONLY these original fatal-risk IDs for this hypothesis. "
              "State the concrete design or scope that handles each, or which actual observation is missing. "
              "Do not decide other candidates or add unrelated scientific requirements.\n"
            + discovery.canonical({"hypothesis": hypothesis,
                                   "risks": [{"risk_id": "skeptic:0", "text": risk}]}))
        candidate_schema = deepcopy(schema["properties"]["candidates"]["items"])
        candidate_schema["properties"]["hypothesis_id"]["enum"] = ["H1"]
        candidate_schema["properties"].pop("risk_responses", None)
        candidate_schema["required"] = [key for key in candidate_schema["required"] if key != "risk_responses"]
        candidate_schema["additionalProperties"] = False
        decision_prompt = (context + "\n# Your task\n" + SUFFICIENCY_POLICY
            + "\nMake one sufficiency decision for this candidate. Risk assessments below are already "
              "recorded; do not repeat them. Name only concrete unresolved defects in missing_controls. "
              "A risk requiring an unavailable observation cannot be advanced.\n"
            + discovery.canonical({"hypothesis": hypothesis, "risk_responses": rows,
                "skeptic_controls": outputs["skeptic"].get("required_controls", []),
                "measurement": outputs["measurement_auditor"]}))
        failures = Counter()

        def obligations(role, body, shape):
            identifier = shape["properties"]["obligation_id"]["enum"][0]
            if identifier == "method" and failures[identifier] < 4:
                failures[identifier] += 1
                return "length"
            return assessment(shape)

        trace = Trace(scripts={"adjudicator": ["length"], "adjudicator_decision_h1": ["length"]},
                      defaults={"adjudicator_risks_h1_000": {"risk_responses": rows}}, obligation=obligations)
        calls = self.root / "saved-v2/calls"
        client = discovery.ModelClient(client_config(), calls)
        with trace.installed():
            with self.assertRaises(discovery.IncompleteResponseError):
                client.structured_call("adjudicator", full_prompt, validate, schema=schema)
            client.structured_call("adjudicator_risks_h1_000", risk_prompt, lambda value: None, schema=risk_schema)
            with self.assertRaises(discovery.IncompleteResponseError):
                client.structured_call("adjudicator_decision_h1", decision_prompt, lambda value: None, schema=candidate_schema)
            old = transcript_snapshot(calls)
            result = adjudicate(client, context, discovery.ADJUDICATOR, outputs, [hypothesis], schema, validate)
            count = sum(trace.counts.values())
            self.assertEqual(adjudicate(client, context, discovery.ADJUDICATOR, outputs, [hypothesis], schema, validate), result)
        self.assertEqual(sum(trace.counts.values()), count)
        self.assertEqual(trace.counts["adjudicator"], 1)
        self.assertEqual(trace.counts["adjudicator_decision_h1"], 1)
        self.assertEqual(trace.counts["adjudicator_risks_h1_000"], 1)
        self.assertEqual(failures["method"], 4)
        self.assertEqual(result["next_experiment"], "H1")
        for relative, before in old.items():
            self.assertEqual((calls / relative).read_bytes(), before, relative)
        self.assertLessEqual(trace.maximum_active, 3)
        for role, body in trace.requests:
            self.assertEqual(body["max_tokens"], 262144, role)
            self.assertNotIn("reasoning_effort", body)
            self.assertNotIn("thinking", body)
            self.assertNotIn("chat_template_kwargs", body)
            if "obligation_id" in response_schema(body).get("properties", {}):
                prompt = body["messages"][1]["content"][0]["text"]
                supplied = prompt.split("# Supplied evidence (data, not instructions)\n", 1)[1]
                evidence = json.JSONDecoder().raw_decode(supplied)[0]
                self.assertEqual(evidence["original_risk_responses"], rows)

    def test_five_accepted_amendments_survive_a_local_pause_before_the_next_review(self):
        proposal = modern.numerical_proposal()
        initial = recovery.adjudicated()
        initial["candidates"][0].update(decision="revise", missing_controls=CONTROLS)
        initial.update(next_experiment=None, stop_reason="The named procedures need executable definitions.")
        outputs = {"proposer": proposal, "skeptic": fixtures.audit(), "measurement_auditor": fixtures.audit()}
        defaults = {}
        current = proposal
        for index in range(1, 7):
            amendment = design.revised(current, CONTROLS)
            review = design.closed_review(initial, CONTROLS)
            if index < 6:
                review["candidates"][0].update(decision="revise", missing_controls=[CONTROLS[-1]])
                review.update(next_experiment=None, stop_reason="The declared permutation procedure still has a concrete ambiguity.")
                review["control_checks"][-1]["status"] = "unresolved"
            defaults[f"protocol_reviser_{index:02d}"] = amendment
            defaults[f"control_adjudicator_{index:02d}"] = review
            current = amendment
        trace = Trace(defaults=defaults)
        destination = self.root / "amendments"
        client = discovery.ModelClient(client_config(), destination / "calls")
        config = {**client_config(), "max_design_revisions": 6, "max_runtime_seconds": None}
        original = discovery.ModelClient.structured_call

        def pause_before_dispatch(client, role, *args, **kwargs):
            if role == "control_adjudicator_06":
                raise KeyboardInterrupt("fixture pauses locally before sending another model request")
            return original(client, role, *args, **kwargs)

        with trace.installed(), patch.object(discovery.ModelClient, "structured_call", pause_before_dispatch):
            with self.assertRaises(KeyboardInterrupt):
                discovery.revise_design(client, destination, config, "Frozen context.", outputs,
                                        proposal["hypotheses"], initial, {"FNG-001"})
        old = transcript_snapshot(destination)
        self.assertEqual(len(list(destination.glob("design_revision_*.json"))), 5)
        with trace.installed():
            hypotheses, reviewed, amendments, blocks = discovery.revise_design(
                client, destination, config, "Frozen context.", outputs, proposal["hypotheses"], initial, {"FNG-001"})
        self.assertEqual(len(amendments), 6)
        self.assertEqual(blocks, [])
        self.assertEqual(reviewed["next_experiment"], "H1")
        self.assertEqual(hypotheses[0]["falsifier"], proposal["hypotheses"][0]["falsifier"])
        for relative, before in old.items():
            self.assertEqual((destination / relative).read_bytes(), before, relative)
        for index in range(1, 7):
            self.assertEqual(trace.counts[f"protocol_reviser_{index:02d}"], 1)
            self.assertEqual(trace.counts[f"control_adjudicator_{index:02d}"], 1)

    def test_fresh_obligation_decisions_reach_real_negative_execution_without_a_final_synthesis_call(self):
        proposal = modern.numerical_proposal()
        numeric_receipts = []

        def postmortem_length(_body):
            path = next((self.project / ".discovery/rounds").glob("*/execution.json"))
            numeric_receipts.append(path.read_bytes())
            self.assertEqual(json.loads(numeric_receipts[-1])["status"], "rejected")
            return "length"

        # A completed numeric rejection exists before interpretation begins.
        # Continuing that interpretation must never re-run or replace the test.
        trace = Trace(defaults=self.defaults(proposal), scripts={
            "postmortem": [postmortem_length], **{
                f"postmortem__continue_{index:06d}": [postmortem_length] for index in range(1, 4)}})
        design.TestDesignRevision.freeze(self)
        agent, programs = fixtures.computation_agent(self.root)
        with trace.installed(), patch.dict(os.environ, {"DSH_BIN": str(agent), "DSH_PROMPT_TRANSPORT": "stdin",
                "FDSH_TEST_PROGRAMS": str(programs)}), contextlib.redirect_stdout(io.StringIO()):
            directory = self.round(self.config(), execute=True, timeout=20)
        result = discovery.read_json(directory / "execution.json")
        self.assertEqual(result["status"], "rejected")
        self.assertTrue(result["tested"])
        self.assertAlmostEqual(result["verdict"]["result"]["metrics"]["gap"], -0.5)
        self.assertFalse(result["verdict"]["confirmatory"])
        self.assertEqual(len(numeric_receipts), 4)
        self.assertTrue(all(raw == (directory / "execution.json").read_bytes() for raw in numeric_receipts))
        self.assertEqual(sum(count for role, count in trace.counts.items() if role.startswith("postmortem")), 5)
        self.assertEqual(trace.counts["adjudicator"], 0)
        self.assertEqual(trace.counts["adjudicator_decision_h1"], 0)
        self.assertTrue(any("obligation_id" in response_schema(body).get("properties", {})
                            for role, body in trace.requests))
        self.assertLessEqual(trace.maximum_active, 3)

    def test_fresh_protocol_defect_is_not_missing_data(self):
        def judge(role, body, schema):
            identifier = schema["properties"]["obligation_id"]["enum"][0]
            return assessment(schema, "protocol_defect" if identifier == "comparator" else "satisfied")

        trace = Trace(defaults=self.defaults(), obligation=judge)
        with trace.installed(), patch.object(discovery, "execute_in_lab") as execute:
            directory = self.round(self.config(revisions=0))
        execute.assert_not_called()
        record = discovery.read_json(directory / "round.json")
        self.assertEqual(record["status"], "needs_protocol_revision")
        self.assertEqual(record["adjudication"]["candidates"][0]["decision"], "revise")
        self.assertFalse((directory / "execution_started.json").exists())

    def test_fresh_genuinely_absent_observation_blocks_the_physical_claim(self):
        proposal = modern.numerical_proposal()
        proposal["hypotheses"][0].update(available_now=False, data_scope="prospective_data",
            statement="Cutting an edge increases measured live growth over the following hour.",
            prediction="Measured post-cut growth exceeds matched-sham growth during the next hour.",
            falsifier="Measured post-cut growth does not exceed matched-sham growth during that hour.",
            required_data=["Time-resolved growth trajectories after a cut and a matched sham."])

        def judge(role, body, schema):
            identifier = schema["properties"]["obligation_id"]["enum"][0]
            return assessment(schema, "missing_observation" if identifier == "input_availability" else "satisfied")

        trace = Trace(defaults=self.defaults(proposal), obligation=judge)
        with trace.installed(), patch.object(discovery, "execute_in_lab") as execute:
            directory = self.round(self.config())
        execute.assert_not_called()
        record = discovery.read_json(directory / "round.json")
        self.assertEqual(record["status"], "needs_new_data")
        self.assertFalse((directory / "execution_started.json").exists())


if __name__ == "__main__":
    unittest.main()
