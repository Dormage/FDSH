"""Classify the reason for blocking research without another global decision."""

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from discovery_contracts import issues
from discovery_obligations import (ObligationError, aggregate, legacy_obligations,
                                   obligation_schema, validate_obligation)


SOURCES = {
    "hypothesis": {"statement": "A conditional nonlinear uptake model can improve after a cut.",
                   "null_model": "The damage-matched sham must still be defined."},
    "data_brief": "Only static fungal images and extracted graphs are available. No trajectories were collected.",
    "carried_control": "Specify a damage-matched sham and its candidate-selection rule.",
}
FIELDS = ("statement", "data_scope", "null_model", "negative_controls", "required_data")


def assessment(identifier="O1", disposition="satisfied", **changes):
    result = {"obligation_id": identifier, "disposition": disposition,
              "explanation": "The supplied protocol defines this operation before any outcome exists.",
              "required_for_declared_answer": disposition != "recommendation",
              "evidence_ids": ["hypothesis", "data_brief"],
              "protocol_fields": ["null_model"], "remedy": "", "missing_observation": None}
    if disposition == "protocol_defect":
        result.update(explanation="The damage-matched sham is undefined for the registered conditional comparison.",
                      remedy="Freeze the sham matching variables and candidate-selection algorithm before running.")
    if disposition == "missing_observation":
        result.update(explanation="The declared empirical growth response requires temporal measurements.",
            protocol_fields=["required_data"], missing_observation={
                "observation": "Time-resolved growth trajectories after a physical cut.",
                "required_for_declared_scope": "The declared physical growth-response claim compares observed change over time.",
                "unavailable_in_supplied_inputs": "The data brief states that no trajectories were collected.",
                "not_derivable_from_supplied_inputs": "A single static image cannot measure elapsed growth or a response to intervention.",
                "evidence_ids": ["data_brief"]})
    result.update(changes)
    return result


class ObligationTests(unittest.TestCase):
    def validate(self, result, identifier="O1"):
        return validate_obligation(result, {"id": identifier, "text": "The named requirement."}, SOURCES, FIELDS)

    def test_schema_names_only_actual_sources_and_protocol_fields(self):
        schema = obligation_schema({"id": "O1"}, SOURCES, FIELDS)
        self.assertEqual(schema["properties"]["obligation_id"]["enum"], ["O1"])
        self.assertEqual(schema["properties"]["evidence_ids"]["items"]["enum"], sorted(SOURCES))
        self.assertEqual(schema["properties"]["protocol_fields"]["items"]["enum"], sorted(FIELDS))
        self.assertFalse(schema["additionalProperties"])
        self.assertNotIn("source_excerpt", schema["properties"])

    def test_computable_protocol_defect_routes_to_revision(self):
        row = assessment(disposition="protocol_defect")
        self.validate(row)
        result = aggregate("H1", [{"id": "O1"}], [row])
        self.assertEqual(result["candidate"]["decision"], "revise")
        self.assertEqual(result["audit"]["missing_observations"], [])
        self.assertIn("candidate-selection", result["candidate"]["missing_controls"][0])

    def test_missing_observation_needs_concrete_grounded_record(self):
        row = assessment(disposition="missing_observation")
        self.validate(row)
        result = aggregate("H1", [{"id": "O1"}], [row])
        self.assertEqual(result["candidate"]["decision"], "needs_new_data")
        self.assertEqual(result["audit"]["missing_observations"], [row["missing_observation"]])
        row["missing_observation"] = None
        with self.assertRaisesRegex(ObligationError, "concrete absent-observation"):
            self.validate(row)
        with self.assertRaisesRegex(ObligationError, "concrete absent-observation"):
            aggregate("H1", [{"id": "O1"}], [row])

    def test_absence_not_established_by_label_or_unknown_source(self):
        row = assessment(disposition="missing_observation")
        row["missing_observation"]["evidence_ids"] = ["invented_measurement_log"]
        with self.assertRaisesRegex(ObligationError, "must be one of"):
            self.validate(row)
        row = assessment(disposition="missing_observation", evidence_ids=["hypothesis"])
        with self.assertRaisesRegex(ObligationError, "evidence used by this assessment"):
            self.validate(row)
        for field in ("observation", "required_for_declared_scope", "unavailable_in_supplied_inputs",
                      "not_derivable_from_supplied_inputs"):
            row = assessment(disposition="missing_observation")
            row["missing_observation"][field] = " "
            with self.subTest(field=field), self.assertRaisesRegex(ObligationError, "nonempty"):
                self.validate(row)

    def test_optional_improvements_cannot_block(self):
        row = assessment(disposition="recommendation",
                         explanation="A later physical intervention could validate this conditional simulation.")
        self.validate(row)
        result = aggregate("H1", [{"id": "O1"}], [row])
        self.assertEqual(result["candidate"]["decision"], "advance")
        self.assertEqual(result["candidate"]["missing_controls"], [])
        self.assertEqual(result["audit"]["recommendation_ids"], ["O1"])
        self.assertEqual(result["audit"]["blocking_obligation_ids"], [])
        for disposition in ("protocol_defect", "missing_observation", "reject_claim"):
            row = assessment(disposition=disposition, required_for_declared_answer=False)
            with self.subTest(disposition=disposition), self.assertRaisesRegex(ObligationError, "optional issue"):
                self.validate(row)
        row = assessment(disposition="recommendation", required_for_declared_answer=True)
        with self.assertRaisesRegex(ObligationError, "required blocker"):
            self.validate(row)

    def test_protocol_defect_requires_named_fields_and_a_repair(self):
        for change in ({"remedy": ""}, {"protocol_fields": []}):
            with self.subTest(change=change), self.assertRaisesRegex(ObligationError, "repair procedure"):
                self.validate(assessment(disposition="protocol_defect", **change))
        with self.assertRaisesRegex(ObligationError, "must be one of"):
            self.validate(assessment(disposition="protocol_defect", protocol_fields=["fabricated_field"]))
        row = assessment(disposition="protocol_defect",
                         missing_observation=assessment(disposition="missing_observation")["missing_observation"])
        with self.assertRaisesRegex(ObligationError, "only missing_observation"):
            self.validate(row)

    def test_every_obligation_and_original_risk_is_accounted_once(self):
        plan = [{"id": "O1", "risk_id": "skeptic:0"}, {"id": "O2", "control_id": "C1"}]
        responses = [{"risk_id": "skeptic:0", "handling": "requires_new_data", "explanation": "Define the null."}]
        rows = [assessment("O1", "protocol_defect"), assessment("O2")]
        result = aggregate("H1", plan, list(reversed(rows)), responses)
        self.assertEqual(result["audit"]["obligation_ids"], ["O1", "O2"])
        self.assertEqual(result["audit"]["risk_dispositions"], {"skeptic:0": "protocol_defect"})
        self.assertEqual(result["audit"]["control_dispositions"], {"C1": "satisfied"})
        self.assertEqual(result["candidate"]["risk_responses"], responses)
        for bad in ([rows[0]], rows + [rows[0]], [rows[0], assessment("O3")]):
            with self.subTest(rows=bad), self.assertRaises(ObligationError):
                aggregate("H1", plan, bad, responses)
        with self.assertRaisesRegex(ObligationError, "lack obligation assessments"):
            aggregate("H1", [{"id": "O1"}, {"id": "O2"}], rows, responses)

    def test_reduction_is_deterministic_and_retains_all_findings(self):
        plan = [{"id": "O" + str(i)} for i in range(4)]
        rows = [assessment("O0", "recommendation"), assessment("O1", "protocol_defect"),
                assessment("O2", "missing_observation"), assessment("O3", "satisfied")]
        result = aggregate("H1", plan, rows)
        self.assertEqual(result["candidate"]["decision"], "needs_new_data")
        self.assertEqual(result, aggregate("H1", plan, list(reversed(rows))))
        self.assertEqual(result["audit"]["assessments"], rows)
        self.assertEqual(len(result["candidate"]["missing_controls"]), 1)
        rows[-1] = assessment("O3", "reject_claim",
                              explanation="The fixed estimand is identically zero by its declared definition.")
        rejected = aggregate("H1", plan, rows)
        self.assertEqual(rejected["candidate"]["decision"], "reject")
        self.assertEqual(len(rejected["audit"]["missing_observations"]), 1)
        self.assertIn("no numerical verdict", rejected["audit"]["decision_basis"])

    def test_legacy_labels_are_retained_but_not_used_as_a_classifier(self):
        candidate = {"hypothesis_id": "H1", "decision": "needs_new_data",
            "reasons": ["The passive two-terminal negative control needs a precise definition."],
            "missing_controls": ["Specify the damage-matched sham."],
            "risk_responses": [{"risk_id": "skeptic:0", "handling": "requires_new_data",
                                "explanation": "Specify the permutation-null matching rule."}]}
        before = deepcopy(candidate)
        plan = legacy_obligations(candidate, [{"id": "C1", "text": "Define the nonlinear uptake model."}])
        rows = [assessment(item["id"], "protocol_defect") for item in plan]
        for item, row in zip(plan, rows):
            validate_obligation(row, item, SOURCES, FIELDS)
        result = aggregate("H1", plan, rows, candidate["risk_responses"])
        self.assertEqual(candidate, before)
        self.assertEqual(result["candidate"]["decision"], "revise")
        self.assertEqual(result["candidate"]["risk_responses"], before["risk_responses"])
        self.assertEqual(result["audit"]["risk_dispositions"], {"skeptic:0": "protocol_defect"})
        self.assertEqual(len(plan), 4)
        self.assertEqual({row["origin"] for row in plan},
                         {"risk_responses", "missing_controls", "carried_controls", "decision_reason"})

    def test_unknown_duplicate_or_empty_references_are_rejected(self):
        for changes in ({"evidence_ids": []}, {"evidence_ids": ["hypothesis", "hypothesis"]},
                        {"evidence_ids": ["fabricated_source"]}, {"obligation_id": "another-task"},
                        {"protocol_fields": ["null_model", "null_model"]}):
            with self.subTest(changes=changes), self.assertRaises(ObligationError):
                self.validate(assessment(**changes))
        with self.assertRaisesRegex(ObligationError, "supplied evidence"):
            obligation_schema({"id": "O1"}, {})
        with self.assertRaisesRegex(ObligationError, "at least one"):
            aggregate("H1", [], [])

    def test_conditional_schema_issues_match_validator_and_name_both_contradictory_fields(self):
        plan = {"id": "O1"}
        schema = obligation_schema(plan, SOURCES, FIELDS)
        self.assertTrue(schema["x-obligation-assessment"])
        invalid = assessment(disposition="missing_observation", missing_observation=None)
        expected = issues(invalid, schema)
        classification_tuple = {"/disposition", "/required_for_declared_answer", "/remedy",
                                "/protocol_fields", "/missing_observation"}
        self.assertEqual({row["path"] for row in expected}, classification_tuple)
        with self.assertRaises(ObligationError) as raised:
            self.validate(invalid)
        self.assertEqual(raised.exception.issues, expected)
        optional = assessment(disposition="protocol_defect", required_for_declared_answer=False)
        self.assertEqual({row["path"] for row in issues(optional, schema)}, classification_tuple)
        for malformed in (None, [], {"bad": "type"}, 3):
            with self.subTest(disposition=malformed):
                result = assessment(disposition="satisfied")
                result["disposition"] = malformed
                self.assertTrue(issues(result, schema))

    def test_normal_schema_repair_can_correct_label_without_inventing_an_observation(self):
        import test_planning_recovery as fixtures
        initial = assessment(disposition="protocol_defect")
        initial.update(disposition="missing_observation", remedy="", protocol_fields=[])
        fixed = {**initial, "disposition": "protocol_defect", "protocol_fields": ["null_model"],
                 "remedy": "Define the sham matching variables and candidate-selection algorithm."}
        responses = [initial, fixed]
        with tempfile.TemporaryDirectory() as directory:
            client = fixtures.ScriptedClient(Path(directory) / "calls", {"obligation": lambda _: responses.pop(0)})
            client.config["schema_retries"] = 2
            result = client.structured_call("obligation", "Assess the supplied damage-matched sham definition.",
                lambda row: self.validate(row), schema=obligation_schema({"id": "O1"}, SOURCES, FIELDS))
            self.assertEqual(result, fixed)
            self.assertEqual(client.seen["obligation"], 2)
            self.assertIsNone(result["missing_observation"])
            self.assertEqual(result["remedy"], fixed["remedy"])
            self.assertEqual(result["explanation"], initial["explanation"])
            replay = client.structured_call("obligation", "Assess the supplied damage-matched sham definition.",
                lambda row: self.validate(row), schema=obligation_schema({"id": "O1"}, SOURCES, FIELDS))
            self.assertEqual(replay, fixed)
            self.assertEqual(client.seen["obligation"], 2)

    def test_conditional_repair_cannot_rewrite_an_unrelated_valid_explanation(self):
        import test_planning_recovery as fixtures
        initial = assessment(disposition="protocol_defect")
        initial["disposition"] = "missing_observation"
        changed = {**initial, "disposition": "protocol_defect", "explanation": "A completely different scientific objection."}
        responses = [initial, changed]
        with tempfile.TemporaryDirectory() as directory:
            client = fixtures.ScriptedClient(Path(directory) / "calls", {"obligation": lambda _: responses.pop(0)})
            client.config["schema_retries"] = 2
            with self.assertRaisesRegex(fixtures.discovery.ContractError, "changed previously valid fields"):
                client.structured_call("obligation", "Assess the supplied sham definition.", lambda row: self.validate(row),
                    schema=obligation_schema({"id": "O1"}, SOURCES, FIELDS))
            self.assertFalse((Path(directory) / "calls/obligation.accepted.json").exists())


if __name__ == "__main__":
    unittest.main()
