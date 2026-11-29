"""Continuation reconciliation for typed obligation assessments.

The tests cover the pristine-main comparator failure: the model re-emits the
same source references in a different order and paraphrases an earlier valid
explanation while fixing another field.
"""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from discovery_obligations import obligation_schema, validate_obligation
from discovery_tasks import (_reconcile_obligation, _preserve, structured_task,
                             inspect_structured_task, TaskContinuationError)
from test_planning_recovery import ScriptedClient


SOURCES = {"hypothesis": {"statement": "A test"},
           "brief": {"scope": "A scope"},
           "protocol": {"rule": "A fixed rule"},
           "skeptic": {"risk": "A risk"},
           "data_profile": {"count": 31}}
OBLIGATION = {"id": "comparator", "text": "Assess the declared comparator."}
FIELDS = {"null_model": "matched pairs", "baseline": "measured"}
SCHEMA = obligation_schema(OBLIGATION, SOURCES, FIELDS)
ANCHOR_TEXT = "The comparator pairing is underspecified and must be fixed before testing."


def anchor():
    return {"obligation_id": "comparator", "disposition": "protocol_defect",
            "explanation": ANCHOR_TEXT, "required_for_declared_answer": True,
            "evidence_ids": list(SOURCES),
            "protocol_fields": ["null_model", "baseline"],
            "remedy": "", "missing_observation": None}


def completed():
    row = anchor()
    row["remedy"] = "Predefine the matching rule before running the algorithm."
    return row


class TestObligationContinuationReconciliation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_reference_permutation_and_prose_rewrite_preserve_valid_anchor(self):
        first = anchor()
        second = completed()
        second["explanation"] = "Reworded by model; not an approved revision."
        second["evidence_ids"] = list(reversed(first["evidence_ids"]))
        second["protocol_fields"] = list(reversed(first["protocol_fields"]))
        prior = [{"answer": first, "issues": [
            {"path": "/remedy", "message": "A protocol defect requires a remedy"}]}]
        effective, changes = _reconcile_obligation(second, SCHEMA, prior)
        self.assertEqual(effective["explanation"], ANCHOR_TEXT)
        self.assertEqual(effective["evidence_ids"], first["evidence_ids"])
        self.assertEqual(effective["protocol_fields"], first["protocol_fields"])
        self.assertEqual(effective["remedy"], second["remedy"])
        self.assertEqual({row["kind"] for row in changes},
                         {"reference_permutation", "preserved_explanation"})
        _preserve(effective, SCHEMA, prior)
        validate_obligation(effective, OBLIGATION, SOURCES, FIELDS)
        self.assertEqual(second["explanation"], "Reworded by model; not an approved revision.")

    def test_added_or_dropped_reference_is_still_rejected(self):
        first = anchor()
        prior = [{"answer": first, "issues": [
            {"path": "/remedy", "message": "Missing remedy"}]}]
        for refs in (first["evidence_ids"][:-1], ["hypothesis"]):
            with self.subTest(refs=refs):
                second = completed()
                second["evidence_ids"] = refs
                effective, _ = _reconcile_obligation(second, SCHEMA, prior)
                with self.assertRaisesRegex(TaskContinuationError, "previously valid fields"):
                    _preserve(effective, SCHEMA, prior)

    def test_changed_disposition_and_scientific_decision_are_still_rejected(self):
        first = anchor()
        prior = [{"answer": first, "issues": [
            {"path": "/remedy", "message": "Missing remedy"}]}]
        changed = completed()
        changed["disposition"] = "satisfied"
        changed["required_for_declared_answer"] = False
        effective, _ = _reconcile_obligation(changed, SCHEMA, prior)
        with self.assertRaisesRegex(TaskContinuationError, "previously valid fields"):
            _preserve(effective, SCHEMA, prior)

    def test_non_obligation_contract_is_unmodified(self):
        first = anchor()
        candidate = completed()
        candidate["explanation"] = "different"
        schema = deepcopy(SCHEMA)
        schema.pop("x-obligation-assessment", None)
        effective, changes = _reconcile_obligation(candidate, schema, [
            {"answer": first, "issues": [{"path": "/remedy", "message": "Missing"}]}])
        self.assertEqual(effective, candidate)
        self.assertEqual(changes, [])

    def test_saved_invalid_obligation_can_finish_with_field_repair_and_replay(self):
        first = anchor()
        client = ScriptedClient(self.root / "calls", {
            "adjudicator_h1_comparator": first,
            "adjudicator_h1_comparator__repair_000000_000001": {
                "repairs": {"/disposition": "protocol_defect",
                            "/required_for_declared_answer": True,
                            "/protocol_fields": ["null_model", "baseline"],
                            "/remedy": "Predefine the matching rule before testing.",
                            "/missing_observation": None}
            },
        })
        def check(value):
            return validate_obligation(value, OBLIGATION, SOURCES, FIELDS)
        output = structured_task(client, "adjudicator_h1_comparator",
                                 "Inspect comparator.", check, SCHEMA)
        self.assertEqual(output["explanation"], ANCHOR_TEXT)
        before = {p.name: p.read_bytes() for p in (self.root / "calls").glob("*.response.json")}
        replay = structured_task(client, "adjudicator_h1_comparator",
                                 "Inspect comparator.", check, SCHEMA)
        self.assertEqual(replay, output)
        self.assertEqual({p.name: p.read_bytes() for p in (self.root / "calls").glob("*.response.json")}, before)

    def test_reconciled_result_is_digest_bound_and_raw_response_unchanged(self):
        first = anchor()
        # A first response is complete but semantically invalid; the second
        # response will be allowed to correct only the invalid fields.
        amended = completed()
        amended["explanation"] = "A paraphrase produced in the later answer."
        amended["evidence_ids"] = list(reversed(first["evidence_ids"]))
        amended["protocol_fields"] = list(reversed(first["protocol_fields"]))
        prior = [{"answer": first, "issues": [
            {"path": "/remedy", "message": "Missing remedy"}]}]
        effective, changes = _reconcile_obligation(amended, SCHEMA, prior)
        self.assertEqual(effective["explanation"], ANCHOR_TEXT)
        self.assertNotEqual(effective, amended)
        self.assertEqual(len(changes), 3)


if __name__ == "__main__":
    unittest.main()
